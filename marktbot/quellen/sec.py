"""Offizielle Pflichtmitteilungen der US-Börsenaufsicht SEC (EDGAR, kostenlos).

- Neue Unternehmensberichte der Watchlist (Quartals-/Jahresberichte, Ad-hoc-Meldungen 8-K)
- Depotmeldungen großer Investoren (Formular 13F, vierteljährlich)
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time
import xml.etree.ElementTree as ET

import requests

log = logging.getLogger(__name__)

FORMULARE = {
    "8-K": "Ad-hoc-Meldung",
    "10-Q": "Quartalsbericht",
    "10-K": "Jahresbericht",
    "6-K": "Meldung (ausländisches Unternehmen)",
    "20-F": "Jahresbericht (ausländisches Unternehmen)",
    "40-F": "Jahresbericht (Kanada)",
}

ITEMS_8K = {
    "1.01": "wichtiger Vertrag abgeschlossen",
    "1.02": "wichtiger Vertrag beendet",
    "1.03": "Insolvenz",
    "1.05": "Cybersicherheits-Vorfall",
    "2.01": "Übernahme oder Verkauf abgeschlossen",
    "2.02": "Geschäftszahlen veröffentlicht",
    "2.03": "neue Schulden aufgenommen",
    "2.04": "Schulden vorzeitig fällig",
    "2.05": "Umbau / Stellenabbau",
    "2.06": "Abschreibung",
    "3.01": "Börsennotierung gefährdet",
    "3.02": "neue Aktien ausgegeben",
    "4.01": "Wirtschaftsprüfer gewechselt",
    "4.02": "frühere Abschlüsse nicht verlässlich",
    "5.01": "Kontrollwechsel",
    "5.02": "Wechsel im Management",
    "5.03": "Satzungsänderung",
    "5.07": "Abstimmung der Hauptversammlung",
    "7.01": "Information an Investoren",
    "8.01": "sonstige wichtige Ereignisse",
}
# Diese 8-K-Punkte sind fast immer ein Warnsignal
ITEMS_WARNUNG = {"1.03", "1.05", "2.04", "2.06", "3.01", "4.01", "4.02"}


def _ua() -> dict:
    kontakt = os.getenv("SEC_KONTAKT") or "marktbot@example.org"
    return {"User-Agent": f"MarktBot/1.0 (private research; {kontakt})"}


def _get_json(url: str):
    for versuch in range(2):
        try:
            r = requests.get(url, headers=_ua(), timeout=30)
            r.raise_for_status()
            time.sleep(0.15)  # SEC erlaubt max. 10 Abrufe pro Sekunde
            return r.json()
        except Exception:  # noqa: BLE001
            if versuch == 1:
                raise
            time.sleep(3)


def _cik_tabelle() -> dict[str, int]:
    daten = _get_json("https://www.sec.gov/files/company_tickers.json")
    return {v["ticker"].upper(): int(v["cik_str"]) for v in daten.values()}


def unternehmensmeldungen(tickers: list[str], tage: int, heute: dt.date | None = None) -> tuple[list[dict], list[str]]:
    heute = heute or dt.date.today()
    grenze = (heute - dt.timedelta(days=tage)).isoformat()
    fehler: list[str] = []
    try:
        ciks = _cik_tabelle()
    except Exception as e:  # noqa: BLE001
        return [], [f"SEC-Tickerliste: {e}"]

    meldungen: list[dict] = []
    for t in tickers:
        cik = ciks.get(t.upper()) or ciks.get(t.upper().replace(".", "-"))
        if not cik:
            continue  # kein US-gelistetes Unternehmen
        try:
            r = _get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
        except Exception as e:  # noqa: BLE001
            fehler.append(f"SEC {t}: {e}")
            continue
        insider = 0
        for i, form in enumerate(r["form"]):
            datum = r["filingDate"][i]
            if datum < grenze:
                break
            if form == "4":
                insider += 1
                continue
            if form not in FORMULARE:
                continue
            items = [x.strip() for x in (r.get("items", [""] * len(r["form"]))[i] or "").split(",") if x.strip()]
            acc = r["accessionNumber"][i].replace("-", "")
            meldungen.append({
                "ticker": t,
                "datum": datum,
                "formular": form,
                "art": FORMULARE[form],
                "punkte": [ITEMS_8K.get(x, x) for x in items if x != "9.01"],
                "warnsignal": any(x in ITEMS_WARNUNG for x in items),
                "beschreibung": r.get("primaryDocDescription", [""] * len(r["form"]))[i] or "",
                "link": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{r['primaryDocument'][i]}",
            })
        if insider:
            meldungen.append({
                "ticker": t, "datum": heute.isoformat(), "formular": "4", "art": "Insider-Geschäfte",
                "punkte": [f"{insider} Meldung(en) über Käufe/Verkäufe von Managern oder Großaktionären"],
                "warnsignal": False, "beschreibung": "",
                "link": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=4",
            })
    return meldungen, fehler


def _infotable(cik: int, accession: str) -> dict[str, dict]:
    acc = accession.replace("-", "")
    idx = _get_json(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/index.json")
    namen = [i["name"] for i in idx["directory"]["item"]]
    xml_datei = next((n for n in namen if n.lower().endswith(".xml") and n.lower() != "primary_doc.xml"), None)
    if not xml_datei:
        raise ValueError("keine Positionsliste gefunden")
    r = requests.get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{xml_datei}", headers=_ua(), timeout=60)
    r.raise_for_status()
    wurzel = ET.fromstring(r.content)

    def kind(el, name):
        for c in el.iter():
            if c.tag.split("}")[-1] == name:
                return c.text
        return None

    positionen: dict[str, dict] = {}
    for el in wurzel.iter():
        if el.tag.split("}")[-1] != "infoTable":
            continue
        if (kind(el, "putCall") or "").strip():
            continue  # Optionen auslassen
        cusip = kind(el, "cusip") or ""
        p = positionen.setdefault(cusip, {"name": (kind(el, "nameOfIssuer") or "").title(), "wert": 0.0, "stueck": 0.0})
        p["wert"] += float(kind(el, "value") or 0)
        p["stueck"] += float(kind(el, "sshPrnamt") or 0)
    return positionen


def guru_depots(gurus: list[dict], neu_tage: int, heute: dt.date | None = None) -> tuple[list[dict], list[str]]:
    """Vergleicht die letzten zwei 13F-Meldungen je Investor: Käufe, Verkäufe, neue und aufgelöste Positionen."""
    heute = heute or dt.date.today()
    out: list[dict] = []
    fehler: list[str] = []
    for g in gurus:
        try:
            r = _get_json(f"https://data.sec.gov/submissions/CIK{g['cik']:010d}.json")["filings"]["recent"]
            idx = [i for i, f in enumerate(r["form"]) if f == "13F-HR"][:2]
            if not idx:
                continue
            jetzt_pos = _infotable(g["cik"], r["accessionNumber"][idx[0]])
            vorher_pos = _infotable(g["cik"], r["accessionNumber"][idx[1]]) if len(idx) > 1 else {}
            gesamt = sum(p["wert"] for p in jetzt_pos.values()) or 1.0

            aenderungen = []
            for cusip in set(jetzt_pos) | set(vorher_pos):
                a, b = vorher_pos.get(cusip), jetzt_pos.get(cusip)
                name = (b or a)["name"]
                if a and not b:
                    aenderungen.append({"name": name, "art": "komplett verkauft", "anteil_pct": 0.0, "aenderung_pct": -100.0, "wert": a["wert"]})
                elif b and not a:
                    aenderungen.append({"name": name, "art": "neu gekauft", "anteil_pct": round(b["wert"] / gesamt * 100, 2), "aenderung_pct": None, "wert": b["wert"]})
                elif a["stueck"] and abs(b["stueck"] / a["stueck"] - 1) >= 0.1:
                    pct = (b["stueck"] / a["stueck"] - 1) * 100
                    aenderungen.append({"name": name, "art": "aufgestockt" if pct > 0 else "reduziert",
                                        "anteil_pct": round(b["wert"] / gesamt * 100, 2), "aenderung_pct": round(pct, 1), "wert": b["wert"]})
            aenderungen.sort(key=lambda x: x["wert"], reverse=True)
            groesste = sorted(jetzt_pos.values(), key=lambda p: p["wert"], reverse=True)[:5]
            eingereicht = r["filingDate"][idx[0]]
            out.append({
                "investor": g["name"],
                "eingereicht": eingereicht,
                "stichtag": r["reportDate"][idx[0]],
                "neu": (heute - dt.date.fromisoformat(eingereicht)).days <= neu_tage,
                "depotwert_usd": gesamt,
                "groesste_positionen": [{"name": p["name"], "anteil_pct": round(p["wert"] / gesamt * 100, 1)} for p in groesste],
                "aenderungen": aenderungen[:10],
                "link": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={g['cik']}&type=13F-HR",
            })
        except Exception as e:  # noqa: BLE001
            fehler.append(f"Depot {g['name']}: {e}")
    return out, fehler


# ---------- Geschäftszahlen aus den offiziellen Berichten (XBRL "companyfacts") ----------
KENNZAHLEN = {
    "umsatz": [("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"), ("us-gaap", "Revenues"),
               ("us-gaap", "SalesRevenueNet"), ("ifrs-full", "Revenue"), ("ifrs-full", "RevenueFromContractsWithCustomers")],
    "nettogewinn": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLossAttributableToOwnersOfParent"), ("ifrs-full", "ProfitLoss")],
    "operativer_cashflow": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"), ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")],
    "investitionen": [("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),
                      ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")],
}


def _reihe(facts: dict, kandidaten: list[tuple[str, str]]) -> tuple[str | None, dict[str, float], dict[str, float]]:
    """Wählt die Kennzahl mit den aktuellsten Daten. Gibt (Währung, Quartale, Jahre) nach Zeitraum zurück."""
    bester = (None, {}, {}, "")
    for tax, tag in kandidaten:
        eintrag = facts.get(tax, {}).get(tag)
        if not eintrag:
            continue
        for waehrung, werte in eintrag.get("units", {}).items():
            quartale, jahre, letztes = {}, {}, ""
            for w in werte:
                fr = w.get("frame") or ""
                if fr.startswith("CY") and fr.endswith("I"):
                    continue  # Stichtagswerte
                if "Q" in fr:
                    quartale[fr[2:]] = w["val"]
                elif len(fr) == 6:
                    jahre[fr[2:]] = w["val"]
                letztes = max(letztes, w.get("end", ""))
            if letztes > bester[3]:
                bester = (waehrung, quartale, jahre, letztes)
    return bester[0], bester[1], bester[2]


def geschaeftszahlen(tickers: list[str]) -> tuple[dict, list[str]]:
    """Umsatz, Gewinn, Cashflow und Investitionen der letzten Quartale und Jahre (nur SEC-meldepflichtige Firmen)."""
    fehler: list[str] = []
    try:
        ciks = _cik_tabelle()
    except Exception as e:  # noqa: BLE001
        return {}, [f"SEC-Tickerliste: {e}"]
    out: dict = {}
    for t in tickers:
        cik = ciks.get(t.upper()) or ciks.get(t.upper().replace(".", "-"))
        if not cik:
            continue
        try:
            facts = _get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"]
        except Exception as e:  # noqa: BLE001
            fehler.append(f"Geschäftszahlen {t}: {e}")
            continue
        firma: dict = {"quartale": {}, "jahre": {}}
        for name, kandidaten in KENNZAHLEN.items():
            waehrung, q, j = _reihe(facts, kandidaten)
            if waehrung:
                firma["waehrung"] = waehrung
            for k in sorted(q)[-5:]:
                firma["quartale"].setdefault(k, {})[name] = q[k]
            for k in sorted(j)[-3:]:
                firma["jahre"].setdefault(k, {})[name] = j[k]
        # nur die letzten 5 Quartale / 3 Jahre insgesamt behalten
        firma["quartale"] = dict(sorted(firma["quartale"].items())[-5:])
        firma["jahre"] = dict(sorted(firma["jahre"].items())[-3:])
        if firma["quartale"] or firma["jahre"]:
            out[t] = firma
    return out, fehler
