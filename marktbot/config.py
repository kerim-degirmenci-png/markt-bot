"""Einstellungen, Pfade und Zugangsdaten laden."""
from __future__ import annotations

import logging
import os
import tomllib
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATEN = BASE / "daten"          # Rohdaten, Status, Kosten (wird in der Cloud mitgespeichert)
SITE = BASE / "site"            # die fertige Webseite (index.html + berichte/)
LOGS = BASE / "logs"

log = logging.getLogger("marktbot")


def env_laden() -> None:
    """Liest Zugangsdaten aus .env (oder .env.txt) im Projektordner.

    Bereits gesetzte Umgebungsvariablen (z. B. GitHub-Secrets) haben Vorrang.
    """
    for name in (".env", ".env.txt"):
        pfad = BASE / name
        if not pfad.exists():
            continue
        for zeile in pfad.read_text(encoding="utf-8-sig").splitlines():
            zeile = zeile.strip()
            if not zeile or zeile.startswith("#") or "=" not in zeile:
                continue
            k, v = zeile.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        return


def einstellungen() -> dict:
    return tomllib.loads((BASE / "einstellungen.toml").read_text(encoding="utf-8"))


def watchlist() -> list[str]:
    zeilen = (BASE / "watchlist.txt").read_text(encoding="utf-8").splitlines()
    return [z.strip() for z in zeilen if z.strip() and not z.strip().startswith("#")]


def kriterien() -> str:
    return (BASE / "criteria.md").read_text(encoding="utf-8")


def logging_einrichten() -> None:
    LOGS.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not root.handlers:
        konsole = logging.StreamHandler()
        konsole.setFormatter(fmt)
        root.addHandler(konsole)
        datei = logging.FileHandler(LOGS / "marktbot.log", encoding="utf-8")
        datei.setFormatter(fmt)
        root.addHandler(datei)
    # Fremde Bibliotheken leiser stellen (und keine Anfrage-Details mit Schlüsseln loggen)
    for laut in ("httpx", "httpx2", "anthropic", "yfinance", "urllib3", "peewee"):
        logging.getLogger(laut).setLevel(logging.WARNING)
