#!/usr/bin/env python3
"""Claude Code PostToolUse hook: scan freshly cloned repos for agent skills.

After a Bash call that runs `git clone` or `gh repo clone`, this hook looks in
the cloned folder for agent skills (SKILL.md files). If it finds any, it runs
NVIDIA SkillSpector (static scan, no LLM, no API key) and hands a short summary
back to Claude, plus a one-line notice for the user.

Repos without SKILL.md files are ignored silently.

SkillSpector is used from PATH if installed; otherwise it is installed once
with `uv tool install` from GitHub (takes about a minute). Skills are scanned
one by one, four at a time, within a time budget of about nine minutes.
Full JSON reports (one per skill) are kept in ~/.cache/skillspector-reports/
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

SKILLSPECTOR_GIT = "git+https://github.com/NVIDIA/skillspector.git"
REPORT_DIR = os.path.expanduser("~/.cache/skillspector-reports")
TIME_BUDGET = 540  # seconds; the hook timeout in settings.json is 600
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}

# git clone options that take a separate value
GIT_OPTS_WITH_VALUE = {
    "--depth", "-b", "--branch", "-o", "--origin", "--filter", "--reference",
    "--reference-if-able", "-c", "--config", "-j", "--jobs", "--template",
    "--separate-git-dir", "-u", "--upload-pack", "--shallow-since",
    "--shallow-exclude", "--server-option", "--bundle-uri", "--ref-format",
}
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

START = time.monotonic()


def time_left():
    return TIME_BUDGET - (time.monotonic() - START)


def repo_basename(src):
    src = src.rstrip("/")
    name = re.split(r"[/:]", src)[-1]
    return name[:-4] if name.endswith(".git") else name


def find_clone_targets(command, cwd):
    """Return the folders that the clone commands in `command` wrote to."""
    targets = []
    for segment in re.split(r"&&|\|\||;|\||\n", command):
        segment = segment.strip().strip("()").strip()
        if not segment:
            continue
        try:
            tokens = shlex.split(segment)
        except ValueError:
            continue
        while tokens and ENV_ASSIGN.match(tokens[0]):
            tokens = tokens[1:]
        if not tokens:
            continue
        if tokens[0] == "cd" and len(tokens) > 1:
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(tokens[1])))
            continue

        positional = None
        if tokens[0] == "git":
            rest = tokens[1:]
            # skip global git options such as -C <dir> or -c k=v
            while rest and rest[0].startswith("-"):
                opt = rest.pop(0)
                if opt in ("-C", "-c") and rest:
                    val = rest.pop(0)
                    if opt == "-C":
                        cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(val)))
            if not rest or rest[0] != "clone":
                continue
            positional, args = [], rest[1:]
            while args:
                a = args.pop(0)
                if a == "--":
                    positional.extend(args)
                    break
                if a.startswith("-"):
                    if a in GIT_OPTS_WITH_VALUE and args:
                        args.pop(0)
                    continue
                positional.append(a)
        elif tokens[:3] == ["gh", "repo", "clone"]:
            positional = []
            for a in tokens[3:]:
                if a == "--":
                    break
                if not a.startswith("-"):
                    positional.append(a)
        if not positional:
            continue
        dest = positional[1] if len(positional) > 1 else repo_basename(positional[0])
        dest = os.path.normpath(os.path.join(cwd, os.path.expanduser(dest)))
        if os.path.isdir(dest):
            targets.append(dest)
    return targets


def find_skill_dirs(root):
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if dirpath[len(root):].count(os.sep) > 8:
            dirnames[:] = []
        if any(f.lower() == "skill.md" for f in filenames):
            found.append(dirpath)
    return found


def _local(path):
    path = os.path.expanduser(path)
    return path if os.path.exists(path) else None


def scanner_command():
    """Find SkillSpector; install it once with uv if it is missing."""
    exe = shutil.which("skillspector") or _local("~/.local/bin/skillspector")
    if exe:
        return [exe]
    uv = shutil.which("uv") or _local("~/.local/bin/uv")
    if not uv:
        return None
    try:
        subprocess.run([uv, "tool", "install", "--quiet", "--python", "3.13", SKILLSPECTOR_GIT],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, check=False)
    except subprocess.TimeoutExpired:
        return None
    exe = shutil.which("skillspector") or _local("~/.local/bin/skillspector")
    return [exe] if exe else None


def run_scan(base_cmd, path, out_file, recursive):
    cmd = base_cmd + ["scan", path, "--no-llm", "--format", "json", "--output", out_file]
    if recursive:
        cmd.append("--recursive")
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       timeout=max(30, time_left()), cwd=REPORT_DIR, check=False)
    except subprocess.TimeoutExpired:
        return None
    try:
        with open(out_file) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def normalize(entry, fallback_name):
    ra = entry.get("risk_assessment") or {}
    return {
        "name": entry.get("name") or fallback_name,
        "score": ra.get("score", entry.get("risk_score")),
        "severity": ra.get("severity", entry.get("risk_severity")),
        "recommendation": ra.get("recommendation"),
        "issues": entry.get("issues") or [],
    }


def scan_repo(root, skill_dirs, base_cmd, stamp):
    """Scan every skill on its own, 4 at a time, real skills before docs copies.

    Returns (results keyed by path relative to root, unscanned names, report dir).
    """
    slug = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(root))
    out_dir = os.path.join(REPORT_DIR, f"{slug}-{stamp}")
    os.makedirs(out_dir, exist_ok=True)

    def rel(d):
        return os.path.relpath(d, root) if d != root else os.path.basename(root)

    def priority(d):
        parts = rel(d).lower().split(os.sep)
        return (any(p in ("docs", "doc", "i18n", "translations", "locales") for p in parts), rel(d))

    # exact copies of a skill (same files, same content) are scanned only once
    seen, ordered, copies = {}, [], {}
    for d in sorted(skill_dirs, key=priority):
        key = content_hash(d)
        if key in seen:
            copies[rel(d)] = rel(seen[key])
        else:
            seen[key] = d
            ordered.append(d)
    results, unscanned = {}, []

    def one(i, d):
        if time_left() < 30:
            return d, None
        data = run_scan(base_cmd, d, os.path.join(out_dir, f"{i:04d}.json"), False)
        if data and "skills" in data:  # a skill folder that holds several skills
            data = next((e for e in data["skills"] if e.get("name")), None)
        return d, data

    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        for d, data in pool.map(lambda x: one(*x), enumerate(ordered)):
            name = rel(d)
            if data is None:
                unscanned.append(name)
            else:
                results[name] = normalize(data, name)
    for copy, original in copies.items():
        if original in results:
            results[copy] = dict(results[original], name=f"{copy} (copy of {original})")
        else:
            unscanned.append(copy)
    return results, unscanned, out_dir


def content_hash(d):
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(d):
        dirnames[:] = sorted(x for x in dirnames if x not in SKIP_DIRS)
        for f in sorted(filenames):
            p = os.path.join(dirpath, f)
            digest.update(os.path.relpath(p, d).encode())
            try:
                with open(p, "rb") as fh:
                    digest.update(fh.read())
            except OSError:
                pass
    return digest.hexdigest()


def summarize(root, skill_dirs, results, unscanned, report):
    recs = {}
    for r in results.values():
        recs[r["recommendation"] or r["severity"] or "?"] = recs.get(r["recommendation"] or r["severity"] or "?", 0) + 1
    flagged = sorted((r for r in results.values() if r["recommendation"] in ("DO_NOT_INSTALL", "CAUTION")
                      and "(copy of" not in r["name"]),
                     key=lambda r: -(r["score"] or 0))
    lines = [f"SkillSpector scan of {root} ({len(skill_dirs)} skills found, {len(results)} scanned, static only, no LLM):",
             "  " + ", ".join(f"{k}: {v}" for k, v in sorted(recs.items()))]
    if unscanned:
        more = f" (+{len(unscanned) - 30} more)" if len(unscanned) > 30 else ""
        lines.append(f"  NOT scanned (time limit): {', '.join(unscanned[:30])}{more}")
    for r in flagged[:15]:
        lines.append(f"- {r['name']}: {r['score']}/100 {r['severity']} -> {r['recommendation']}")
        top = [i for i in r["issues"] if i.get("severity") in ("CRITICAL", "HIGH")][:4]
        for i in top:
            loc = i.get("location") or {}
            snippet = str(i.get("finding", ""))[:70].replace("\n", " ")
            lines.append(f"    {i.get('severity')} {i.get('pattern')} @ {loc.get('file')}:{loc.get('start_line')} | {snippet!r}")
    lines.append(f"Full JSON reports (one per skill): {report}")
    lines.append("Static findings are keyword-based and often false positives. Before telling the user whether "
                 "a skill is safe, open the flagged lines in context, also read any scripts the flagged skills "
                 "contain, and give the user a short verdict in their language.")
    bad = sum(1 for r in flagged if r["recommendation"] == "DO_NOT_INSTALL")
    notice = (f"SkillSpector: {len(results)} Skills geprüft, {bad} mit DO_NOT_INSTALL, "
              f"{len(flagged) - bad} mit CAUTION" + (f", {len(unscanned)} nicht geprüft" if unscanned else ""))
    return "\n".join(lines), notice


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    command = (data.get("tool_input") or {}).get("command") or ""
    if "clone" not in command:
        return
    cwd = data.get("cwd") or os.getcwd()
    targets = find_clone_targets(command, cwd)
    with_skills = [(t, find_skill_dirs(t)) for t in targets]
    with_skills = [(t, s) for t, s in with_skills if s]
    if not with_skills:
        return

    base_cmd = scanner_command()
    if base_cmd is None:
        msg = ("The cloned repo contains agent skills, but SkillSpector could not run: neither `skillspector` "
               "nor `uv` is installed. Tell the user the skills were NOT security-scanned.")
        print(json.dumps({"systemMessage": "SkillSpector nicht installiert: Skills wurden nicht geprüft.",
                          "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))
        return

    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    contexts, notices = [], []
    for root, skill_dirs in with_skills:
        results, unscanned, report = scan_repo(root, skill_dirs, base_cmd, stamp)
        if not results:
            contexts.append(f"SkillSpector could not scan {root} (failed or timed out). "
                            "Tell the user the skills there were NOT security-scanned.")
            notices.append("SkillSpector: Scan fehlgeschlagen")
            continue
        ctx, notice = summarize(root, skill_dirs, results, unscanned, report)
        contexts.append(ctx)
        notices.append(notice)
    print(json.dumps({
        "systemMessage": " | ".join(notices),
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n\n".join(contexts)},
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # never break the user's Bash call
        print(json.dumps({"systemMessage": f"SkillSpector-Hook Fehler: {exc}"}))
