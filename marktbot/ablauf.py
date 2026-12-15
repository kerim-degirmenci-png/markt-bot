"""Der tägliche Ablauf: sammeln -> Regeln -> KI -> Webseite -> Mail."""
from __future__ import annotations

import csv
import datetime as dt
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import copy

from . import bericht, config, gedaechtnis, ki, mail, signale
from .quellen import krypto, kurse, news, sec

log = logging.getLogger("marktbot.ablauf")
TAGE = config.DATEN / "tage"
STATUS = config.DATEN / "status.json"
KOSTEN = config.DATEN / "kosten.csv"


def jetzt_lokal(cfg: dict) -> dt.datetime:
    return dt.datetime.now(ZoneInfo(cfg["zeitplan"]["zeitzone"]))


def _uhrzeit(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def status_lesen() -> dict:
    try:
        return json.loads(STATUS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def status_schreiben(st: dict) -> None:
    config.DATEN.mkdir(exist_ok=True)
    STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 1. Sammeln ----------
def sammeln(cfg: dict, tickers: list[str], heute: dt.date, zeitraum: str = "1d",
            mit_geschaeftszahlen: bool = False) -> dict:
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_kurse = pool.submit(kurse.maerkte_und_aktien, cfg["maerkte"], tickers)
        f_krypto = pool.submit(krypto.krypto, cfg["krypto"]["coingecko_ids"])
        f_news = pool.submit(news.nachrichten, cfg, tickers, None, zeitraum)
        f_zahlen = pool.submit(sec.geschaeftszahlen, tickers) if mit_geschaeftszahlen else None
        f_sec = pool.submit(sec.unternehmensmeldungen, tickers, cfg["sec"]["meldungen_tage"], heute)
        f_gurus = pool.submit(sec.guru_depots, cfg.get("gurus", []), cfg["sec"]["guru_neu_tage"], heute)

    fehler: list[str] = []

    def ergebnis(fut, leer, name):
        try:
            *werte, err = fut.result()
            fehler.extend(err)
            return werte
        except Exception as e:  # noqa: BLE001 - eine Quelle darf den Lauf nie stoppen
            fehler.append(f"{name} komplett ausgefallen: {e}")
            return leer

    maerkte, aktien, btc = ergebnis(f_kurse, ({}, [], {}), "Kurse")
    (krypto_daten,) = ergebnis(f_krypto, ({},), "Krypto")
    meldungen, statistik = ergebnis(f_news, ([], {}), "Nachrichten")
    (sec_meldungen,) = ergebnis(f_sec, ([],), "SEC")
    (gurus,) = ergebnis(f_gurus, ([],), "Investoren-Depots")
    (zahlen,) = ergebnis(f_zahlen, ({},), "Geschäftszahlen") if f_zahlen else ({},)

    daten = {
        "datum": heute.isoformat(),
        "maerkte": maerkte, "aktien": aktien, "bitcoin_kurse": btc, "krypto": krypto_daten,
        "meldungen": meldungen, "sec_meldungen": sec_meldungen, "gurus": gurus, "fehler": fehler,
        "quellen_statistik": statistik,
    }
    if zahlen:
        daten["geschaeftszahlen"] = zahlen
    daten["signale"] = signale.alle_signale(daten, cfg["schwellen"])
    log.info("Daten gesammelt in %.0fs: %d Aktien, %d Meldungen, %d SEC-Meldungen, %d Signale, %d Fehler",
             time.time() - t0, len(aktien), len(meldungen), len(sec_meldungen), len(daten["signale"]), len(fehler))
    return daten


# ---------- 2. Bericht ----------
def kosten_speichern(datum: str, kosten: list[dict]) -> float:
    if not kosten:
        return 0.0
    neu = not KOSTEN.exists()
    with KOSTEN.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if neu:
            w.writerow(["datum", "schritt", "modell", "eingabe_tokens", "ausgabe_tokens", "kosten_usd"])
        for k in kosten:
            w.writerow([datum, k["schritt"], k["modell"], k["eingabe_tokens"], k["ausgabe_tokens"], k["kosten_usd"]])
    return sum(k["kosten_usd"] for k in kosten)


def erstellen(cfg: dict, heute: dt.date, mit_ki: bool = True, verspaetet: bool = False) -> dict:
    daten = sammeln(cfg, config.watchlist(), heute)
    alle_meldungen = daten["meldungen"]
    daten["meldungen"], schon = gedaechtnis.nur_neue(alle_meldungen, heute)
    daten["anzahl_bereits_gelesen"] = schon
    log.info("Gedächtnis: %d Meldungen schon bekannt, %d neu", schon, len(daten["meldungen"]))
    lagebild = gedaechtnis.lagebild_laden()
    kosten: list[dict] = []
    tag = {"datum": heute.isoformat(), "erstellt": jetzt_lokal(cfg).strftime("%d.%m.%Y %H:%M"),
           "verspaetet": verspaetet, "ki_ok": False, "ki_fehler": "", "ausgewaehlt": []}
    if not mit_ki:
        tag["ki_fehler"] = "KI wurde für diesen Lauf abgeschaltet."
    elif not ki.verfuegbar(cfg["ki"])[0]:
        tag["ki_fehler"] = ki.verfuegbar(cfg["ki"])[1]
    else:
        try:
            b, ausgewaehlt, fehler = ki.bericht_erstellen(daten, cfg["ki"], config.kriterien(), kosten, lagebild)
            tag.update(bericht=b, ausgewaehlt=ausgewaehlt, ki_ok=True)
            daten["fehler"].extend(fehler)
        except Exception as e:  # noqa: BLE001 - z. B. Guthaben leer: Mail kommt trotzdem
            log.exception("KI-Einordnung fehlgeschlagen")
            tag["ki_fehler"] = f"Die KI war nicht erreichbar ({type(e).__name__})."
    if not tag["ki_ok"]:
        tag["bericht"] = ki.regel_bericht(daten)
        # Ohne Vorsortierung: Meldungen aus Politik, Notenbanken und Krypto zeigen
        tag["ausgewaehlt"] = [m for m in daten["meldungen"] if m["gruppe"] in ("politik", "notenbank", "krypto")][:80]

    if tag["ki_ok"]:
        gedaechtnis.merken(alle_meldungen, heute)  # gelesen -> morgen nicht noch einmal
        auswirkungen_ergaenzen(tag, daten, lagebild, cfg, kosten, heute)
        try:  # Dazulernen: Lagebild fortschreiben
            lagebild = ki.lagebild_fortschreiben(lagebild or {}, {**tag, "daten": daten}, cfg["ki"], kosten, heute.isoformat())
            gedaechtnis.lagebild_speichern(lagebild, heute)
            lagebild = gedaechtnis.lagebild_laden()
        except Exception as e:  # noqa: BLE001 - altes Lagebild bleibt erhalten
            log.exception("Lagebild konnte nicht fortgeschrieben werden")
            daten["fehler"].append(f"Lagebild nicht aktualisiert: {type(e).__name__}")
    tag["lagebild"] = lagebild

    tag["kosten_usd"] = round(kosten_speichern(tag["datum"], kosten), 4)
    tag["ki_modelle"] = sorted({k["modell"] for k in kosten})
    tag["quellen_statistik"] = daten.pop("quellen_statistik", {})
    daten["anzahl_meldungen"] = len(daten.pop("meldungen"))  # Rohmeldungen nicht dauerhaft speichern
    tag["daten"] = daten

    TAGE.mkdir(parents=True, exist_ok=True)
    (TAGE / f"{tag['datum']}.json").write_text(json.dumps(tag, ensure_ascii=False, default=str), encoding="utf-8")
    seite = bericht.seite_schreiben(config.SITE, TAGE, tag)
    log.info("Bericht fertig: %s (KI: %s, Kosten ca. %.3f USD)", seite, "ja" if tag["ki_ok"] else "nein", tag["kosten_usd"])
    return tag


def auswirkungen_ergaenzen(tag: dict, daten: dict, lagebild: dict | None, cfg: dict, kosten: list[dict],
                           heute: dt.date) -> None:
    """'Was das auslöst': die Folgen der Neuigkeiten, fortgeschrieben aus dem Gedächtnis."""
    try:
        neue = ki.auswirkungen_erstellen({**tag, "daten": daten, "lagebild": lagebild},
                                         gedaechtnis.auswirkungen_laden(heute), cfg["ki"], kosten)
        tag["auswirkungen"] = gedaechtnis.auswirkungen_speichern(neue, heute)
    except Exception as e:  # noqa: BLE001 - Bericht kommt trotzdem
        log.exception("Auswirkungen konnten nicht erstellt werden")
        daten["fehler"].append(f"'Was das auslöst' fehlt heute: {type(e).__name__}")


# ---------- 3. Mail ----------
def link_fuer(datum: str) -> str | None:
    basis = (os.getenv("SITE_URL", "").strip()
             or config.einstellungen().get("webseite", {}).get("url", "")).rstrip("/")
    return f"{basis}/berichte/{datum}.html" if basis else None


def verschicken(tag: dict) -> list[str]:
    link = link_fuer(tag["datum"])
    d = dt.date.fromisoformat(tag["datum"])
    betreff = f"Marktbericht {d.strftime('%d.%m.')}: {tag['bericht'].get('schlagzeile', '')}"
    if not tag.get("ki_ok"):
        betreff += " [ohne KI]"
    if tag.get("verspaetet"):
        betreff += " (verspätet zugestellt)"
    # Kein HTML-Anhang: Firmen-Mailserver (z. B. ver.di) halten solche Anhänge oft als Phishing zurück.
    return mail.senden(betreff[:200], bericht.mail(tag, link), bericht.mail_text(tag, link))


def heute_laden(heute: dt.date) -> dict | None:
    p = TAGE / f"{heute.isoformat()}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def _warten_bis(cfg: dict, ziel: dt.datetime, zweck: str) -> None:
    sekunden = (ziel - jetzt_lokal(cfg)).total_seconds()
    if sekunden > 0:
        log.info("Warte %.0f Minuten bis %s Uhr (%s).", sekunden / 60, ziel.strftime("%H:%M"), zweck)
        time.sleep(sekunden)


def zeitplan_lauf(cfg: dict, mit_ki: bool = True) -> int:
    """Für Cloud und Windows-Aufgabenplanung: genau eine Mail pro Tag, um 07:30, sonst nachholen.

    Startet der Lauf früh, wartet er erst bis `erstellung_uhrzeit`, damit der Bericht frische Nachrichten enthält.
    """
    jetzt = jetzt_lokal(cfg)
    heute = jetzt.date()
    st = status_lesen()
    if st.get("letzte_mail") == heute.isoformat():
        log.info("Mail für heute (%s) wurde schon verschickt. Nichts zu tun.", heute)
        return 0
    frueh = _uhrzeit(cfg["zeitplan"]["frueheste_erstellung"])
    mail_zeit = _uhrzeit(cfg["zeitplan"]["mail_uhrzeit"])
    if jetzt.time() < frueh:
        log.info("Zu früh (%s, frühestens %s). Nichts zu tun.", jetzt.strftime("%H:%M"), frueh.strftime("%H:%M"))
        return 0

    ziel = jetzt.replace(hour=mail_zeit.hour, minute=mail_zeit.minute, second=0, microsecond=0)
    verspaetet = jetzt > ziel + dt.timedelta(minutes=30)
    tag = heute_laden(heute)
    if not tag:
        start = _uhrzeit(cfg["zeitplan"].get("erstellung_uhrzeit", "07:00"))
        _warten_bis(cfg, jetzt.replace(hour=start.hour, minute=start.minute, second=0, microsecond=0), "Bericht erstellen")
        tag = erstellen(cfg, heute, mit_ki, verspaetet)
    elif verspaetet:
        tag["verspaetet"] = True

    _warten_bis(cfg, ziel, "Mail senden")

    fehler = verschicken(tag)
    if fehler:
        for f in fehler:
            log.error(f)
        st["letzter_fehler"] = {"zeit": jetzt_lokal(cfg).isoformat(timespec="minutes"), "fehler": fehler}
        status_schreiben(st)
        return 1
    st.update(letzte_mail=heute.isoformat(), gesendet_um=jetzt_lokal(cfg).isoformat(timespec="minutes"))
    st.pop("letzter_fehler", None)
    status_schreiben(st)
    return 0


# ---------- Einmalige Startanalyse ----------
START_THEMEN = [
    {"name": "Bitcoin Monat", "suche": "Bitcoin price", "sprache": "en", "gruppe": "krypto"},
    {"name": "Aktienmarkt Monat", "suche": "stock market week", "sprache": "en", "gruppe": "maerkte"},
    {"name": "Inflation", "suche": "inflation CPI", "sprache": "en", "gruppe": "maerkte"},
    {"name": "Ölpreis", "suche": "oil prices OPEC", "sprache": "en", "gruppe": "maerkte"},
    {"name": "KI-Aktien", "suche": "AI stocks bubble", "sprache": "en", "gruppe": "unternehmen"},
    {"name": "Konjunktur Deutschland", "suche": "Konjunktur Wirtschaft Deutschland", "sprache": "de", "gruppe": "maerkte"},
]


def startanalyse(cfg: dict, heute: dt.date) -> dict:
    """Verschafft sich einen Überblick über die letzten 30 Tage und legt das erste Lagebild an."""
    t0 = time.time()
    scfg = copy.deepcopy(cfg)
    scfg["news"].update(max_alter_stunden=24 * 31, pro_feed=100)
    scfg["google_news"] = scfg.get("google_news", []) + START_THEMEN
    tickers = config.watchlist()
    daten = sammeln(scfg, tickers, heute, zeitraum="30d", mit_geschaeftszahlen=True)

    # Zusätzlich je Firma der Watchlist: Nachrichten des Monats
    firmen = [{"name": f"{a.get('name') or a['ticker']}", "suche": f"\"{(a.get('name') or a['ticker']).split(',')[0]}\" stock",
               "sprache": "en", "gruppe": "unternehmen", "betrifft": [a["ticker"]]} for a in daten["aktien"]]
    nur_firmen = {**scfg, "feeds": [], "google_news": []}
    nur_firmen["news"] = {**scfg["news"], "ticker_news": False}
    extra, _, fehler = news.nachrichten(nur_firmen, tickers, None, "30d", firmen)
    bekannt = {m["id"] for m in daten["meldungen"]}
    daten["meldungen"] += [m for m in extra if m["id"] not in bekannt]
    daten["fehler"] += fehler
    log.info("Startanalyse: %d Meldungen der letzten 30 Tage gesammelt", len(daten["meldungen"]))

    kosten: list[dict] = []
    try:
        lb, ausgewaehlt, fehler = ki.startanalyse(daten, scfg["ki"], config.kriterien(), kosten)
    finally:
        summe = kosten_speichern(heute.isoformat(), kosten)
    gedaechtnis.lagebild_speichern(lb, heute)
    gedaechtnis.merken(daten["meldungen"], heute)
    bericht.lagebild_schreiben(config.SITE, gedaechtnis.lagebild_laden())
    log.info("Startanalyse fertig in %.0f Minuten: %d Meldungen gelesen, %d relevant, Kosten ca. %.2f USD",
             (time.time() - t0) / 60, len(daten["meldungen"]), len(ausgewaehlt), summe)
    return {"lagebild": lb, "gelesen": len(daten["meldungen"]), "relevant": len(ausgewaehlt), "kosten_usd": summe}
