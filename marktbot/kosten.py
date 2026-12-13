"""Kosten eines Tageslaufs vorab berechnen, ohne etwas zu bezahlen.

Die Eingabe-Tokens werden mit der kostenlosen Token-Zählung der Claude-API auf den echten Daten von heute
gezählt. Die Ausgabe-Tokens sind Erfahrungswerte aus bisherigen Läufen; für den Bericht gilt der
Kostendeckel (max_ausgabe_bericht) als schlechtester Fall.
"""
from __future__ import annotations

import datetime as dt

import anthropic

from . import ablauf, config, gedaechtnis, ki

# Erfahrungswerte (gemessen am 12.12.2026)
VORSORTIERUNG_AUSGABE_ANTEIL = 0.45   # Haiku gibt ca. 45 % der Eingabe-Tokens wieder aus
BERICHT_AUSGABE_TYPISCH = 14_500      # Sonnet mit "warum"-Feldern, Denktiefe medium (gemessen 13.12.)
LAGEBILD_TOKENS = (45_000, 18_000)    # Haiku, Eingabe/Ausgabe
AUSWIRKUNGEN_TOKENS = (12_000, 3_500, 8_000)  # Eingabe, Ausgabe typisch, Deckel


def usd(modell: str, eingabe: int, ausgabe: int) -> float:
    preis_ein, preis_aus = ki.PREISE.get(modell, (0, 0))
    return round(eingabe / 1e6 * preis_ein + ausgabe / 1e6 * preis_aus, 4)


def _zaehlen(client, modell: str, system: str, inhalt: str) -> int:
    r = client.messages.count_tokens(model=modell, system=system, messages=[{"role": "user", "content": inhalt}])
    return r.input_tokens


def schaetzen(cfg: dict, heute: dt.date) -> dict:
    """Sammelt die heutigen Daten (kostenlos) und rechnet die Kosten eines Laufs aus."""
    kcfg = cfg["ki"]
    if kcfg.get("anbieter", "frei") != "claude":
        return {"meldungen_neu": 0, "posten": [], "typisch": 0.0, "maximal": 0.0,
                "hinweis": "Kostenloser Betrieb über FreeLLMAPI: 0 $."}
    daten = ablauf.sammeln(cfg, config.watchlist(), heute)
    neu, _ = gedaechtnis.nur_neue(daten["meldungen"], heute)
    client = anthropic.Anthropic()

    # 1) Vorsortierung (Haiku), paketweise
    paket = kcfg.get("meldungen_pro_paket", 60)
    system_v = ki.SYSTEM_VORSORTIERUNG.replace("{min_relevanz}", str(kcfg.get("min_relevanz", 3)))
    ein_v = 0
    for i in range(0, len(neu), paket):
        zeilen = [f"[{m['id']}] ({m['quelle']}) {m['titel']} — {m['text'][:350]}" for m in neu[i:i + paket]]
        ein_v += _zaehlen(client, kcfg["modell_vorsortierung"], system_v, "\n".join(zeilen))
    aus_v = int(ein_v * VORSORTIERUNG_AUSGABE_ANTEIL)

    # 2) Bericht: so viele Meldungen, wie der Bericht höchstens bekommt (nach Vorsortierung sind es eher weniger)
    max_m = kcfg.get("max_meldungen_bericht", 80)
    inhalt = (f"PRÜFKRITERIEN:\n{config.kriterien()}\n\nDATEN:\n"
              f"{ki._kompakt(daten, neu[:max_m], max_m, gedaechtnis.lagebild_laden() or {})}")
    ein_b = _zaehlen(client, kcfg["modell_bericht"], ki.SYSTEM_BERICHT, inhalt) + 2_000  # + Antwort-Schema
    deckel = kcfg.get("max_ausgabe_bericht", 24_000)

    posten = [
        ("Vorsortierung", kcfg["modell_vorsortierung"], ein_v, aus_v, aus_v),
        ("Bericht", kcfg["modell_bericht"], ein_b, BERICHT_AUSGABE_TYPISCH, deckel),
        ("Auswirkungen", kcfg.get("modell_auswirkungen", kcfg["modell_bericht"]), *AUSWIRKUNGEN_TOKENS),
        ("Lagebild", kcfg.get("modell_lernen", "claude-haiku-5-5"), LAGEBILD_TOKENS[0], LAGEBILD_TOKENS[1], LAGEBILD_TOKENS[1]),
    ]
    zeilen = [{"schritt": s, "modell": m, "eingabe": e, "ausgabe_typisch": a, "ausgabe_max": amax,
               "usd_typisch": usd(m, e, a), "usd_max": usd(m, e, amax)} for s, m, e, a, amax in posten]
    # schlechtester Fall: Bericht erreicht den Deckel UND das Reserve-Modell muss neu schreiben
    reserve = kcfg.get("modell_reserve")
    reserve_usd = usd(reserve, ein_b, 32_000) if reserve else 0.0
    return {
        "meldungen_neu": len(neu),
        "posten": zeilen,
        "typisch": round(sum(z["usd_typisch"] for z in zeilen), 3),
        "maximal": round(sum(z["usd_max"] for z in zeilen) + reserve_usd, 3),
    }
