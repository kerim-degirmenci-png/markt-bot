"""Gedächtnis des Bots.

1. `gesehen.json`: welche Meldungen schon gelesen wurden, damit täglich nur Neues gelesen wird.
2. `lagebild.json`: das Gesamtbild (laufende Themen, Profile, Termine), das die KI jeden Tag fortschreibt.
   Jede Fassung wird zusätzlich in `lagebild_archiv/` abgelegt, damit nichts verloren geht.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from . import config
from .quellen.news import titel_schluessel

log = logging.getLogger(__name__)
GESEHEN = config.DATEN / "gesehen.json"
LAGEBILD = config.DATEN / "lagebild.json"
ARCHIV = config.DATEN / "lagebild_archiv"
AUSWIRKUNGEN = config.DATEN / "auswirkungen.json"
AUSWIRKUNGEN_TAGE = 14       # so lange bleibt eine Auswirkung im Gedächtnis, wenn nichts Neues dazukommt
GESEHEN_TAGE = 10            # so lange merkt sich der Bot gelesene Meldungen
ERLEDIGT_BEHALTEN_TAGE = 7   # erledigte Themen bleiben noch so lange sichtbar


def _laden(pfad, leer):
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return leer


# ---------- Gelesene Meldungen ----------
def _schluessel(m: dict) -> list[str]:
    return [m["id"], "t:" + titel_schluessel(m["titel"])]


def nur_neue(meldungen: list[dict], heute: dt.date) -> tuple[list[dict], int]:
    """Entfernt Meldungen, die an FRÜHEREN Tagen schon gelesen wurden (ein zweiter Lauf am selben Tag sieht alles)."""
    gesehen = _laden(GESEHEN, {})
    tag = heute.isoformat()
    neu = [m for m in meldungen if not any(gesehen.get(k, tag) < tag for k in _schluessel(m))]
    return neu, len(meldungen) - len(neu)


def merken(meldungen: list[dict], heute: dt.date) -> None:
    gesehen = _laden(GESEHEN, {})
    for m in meldungen:
        for k in _schluessel(m):
            gesehen.setdefault(k, heute.isoformat())  # Datum des ersten Lesens behalten
    grenze = (heute - dt.timedelta(days=GESEHEN_TAGE)).isoformat()
    gesehen = {k: v for k, v in gesehen.items() if v >= grenze}
    config.DATEN.mkdir(exist_ok=True)
    GESEHEN.write_text(json.dumps(gesehen, separators=(",", ":")), encoding="utf-8")


# ---------- Lagebild ----------
def lagebild_laden() -> dict | None:
    return _laden(LAGEBILD, None)


def aufraeumen(lb: dict, heute: dt.date) -> dict:
    """Erledigte Themen nach einer Woche entfernen, vergangene Termine streichen."""
    grenze = (heute - dt.timedelta(days=ERLEDIGT_BEHALTEN_TAGE)).isoformat()
    lb["themen"] = [t for t in lb.get("themen", [])
                    if not (t.get("status") == "erledigt" and (t.get("letzte_aenderung") or "") < grenze)]
    lb["termine"] = [t for t in lb.get("termine", []) if (t.get("datum") or "9999") >= heute.isoformat()]
    return lb


def lagebild_speichern(lb: dict, heute: dt.date) -> None:
    lb = aufraeumen(lb, heute)
    lb["stand"] = heute.isoformat()
    ARCHIV.mkdir(parents=True, exist_ok=True)
    text = json.dumps(lb, ensure_ascii=False, indent=1)
    LAGEBILD.write_text(text, encoding="utf-8")
    (ARCHIV / f"{heute.isoformat()}.json").write_text(text, encoding="utf-8")
    log.info("Lagebild gespeichert: %d Themen, %d Profile, %d Termine",
             len(lb.get("themen", [])), len(lb.get("profile", [])), len(lb.get("termine", [])))


# ---------- Was das auslöst ----------
def auswirkungen_laden(heute: dt.date) -> list[dict]:
    """Auswirkungen der letzten 14 Tage, damit sie fortgeschrieben statt neu erfunden werden."""
    grenze = (heute - dt.timedelta(days=AUSWIRKUNGEN_TAGE)).isoformat()
    return [a for a in _laden(AUSWIRKUNGEN, []) if (a.get("zuletzt") or "") > grenze]


def auswirkungen_speichern(neue: list[dict], heute: dt.date) -> list[dict]:
    """Heutige Auswirkungen merken. Fortgeschriebene behalten ihr Startdatum. Gibt die heutigen mit 'seit' zurück."""
    tag = heute.isoformat()
    alle = {a["titel"]: a for a in auswirkungen_laden(heute)}
    heutige = []
    for a in neue:
        alt = alle.get(a["titel"])
        eintrag = {**a, "seit": alt["seit"] if alt else tag, "zuletzt": tag}
        alle[a["titel"]] = eintrag
        heutige.append(eintrag)
    config.DATEN.mkdir(parents=True, exist_ok=True)
    AUSWIRKUNGEN.write_text(json.dumps(list(alle.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    return heutige
