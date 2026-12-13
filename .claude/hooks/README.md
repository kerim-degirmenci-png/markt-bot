# SkillSpector-Hook

Nach jedem `git clone` oder `gh repo clone`, den Claude ausführt, sucht `skillspector_scan.py`
im geklonten Ordner nach Agent-Skills (`SKILL.md`). Findet es welche, prüft
[NVIDIA SkillSpector](https://github.com/NVIDIA/skillspector) sie auf Sicherheitsrisiken.
Claude bekommt das Ergebnis und prüft die markierten Stellen selbst nach.

- Repos ohne Skills: passiert nichts.
- Nur statischer Scan, kein API-Key nötig. Viele Treffer sind Fehlalarme, deshalb die Nachprüfung durch Claude.
- Fehlt SkillSpector, wird es beim ersten Mal mit `uv` installiert (ca. 1 Minute).
- Zeitlimit ca. 9 Minuten; bei riesigen Sammlungen werden zuerst die echten Skills geprüft,
  Übersetzungen unter `docs/` zuletzt. Was nicht mehr geschafft wird, steht im Ergebnis.
- Berichte: `~/.cache/skillspector-reports/`

## Wo der Hook gilt

| Wo | Gilt er? |
|---|---|
| Cloud-Sitzungen mit diesem Repo (markt-bot) | ja, über `.claude/settings.json` (sobald auf dem Standard-Branch) |
| Andere Repos in der Cloud | nein, dort müssten `settings.json` und Skript mit hinein |
| Claude Code auf deinem Rechner, alle Projekte | ja, wenn du ihn einmal global einrichtest (unten) |

## Auf deinem Rechner für alle Projekte einrichten

Voraussetzung: Python 3 und [uv](https://docs.astral.sh/uv/).

1. Skript kopieren:
   ```bash
   mkdir -p ~/.claude/hooks
   cp .claude/hooks/skillspector_scan.py ~/.claude/hooks/
   ```
2. In `~/.claude/settings.json` ergänzen (vorhandene Einträge behalten):
   ```json
   {
     "hooks": {
       "PostToolUse": [
         {
           "matcher": "Bash",
           "hooks": [
             {
               "type": "command",
               "command": "python3 ~/.claude/hooks/skillspector_scan.py",
               "timeout": 600,
               "statusMessage": "SkillSpector prüft geklonte Skills..."
             }
           ]
         }
       ]
     }
   }
   ```
3. In Claude Code `/hooks` öffnen, um zu prüfen, dass der Hook geladen ist.

Abschalten: den Eintrag wieder aus der `settings.json` löschen.
