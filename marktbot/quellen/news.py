"""Nachrichten aus RSS-Feeds und Google-News-Suchen (alles kostenlos)."""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import html
import logging
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import feedparser
import requests

log = logging.getLogger(__name__)
UA = {"User-Agent": "Mozilla/5.0 (compatible; MarktBot/1.0; private research)"}


def text_saeubern(roh: str | None, max_len: int = 600) -> str:
    t = re.sub(r"<[^>]+>", " ", roh or "")
    t = html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[: max_len - 1] + "…" if len(t) > max_len else t


def titel_schluessel(titel: str) -> str:
    t = re.sub(r"\s+-\s+[^-]{2,40}$", "", titel or "")  # " - Reuters" bei Google News entfernen
    return re.sub(r"[^a-z0-9äöüß]", "", t.lower())[:90]


def google_news_url(suche: str, sprache: str, zeitraum: str = "1d") -> str:
    q = urllib.parse.quote(f"{suche} when:{zeitraum}")
    if sprache == "de":
        return f"https://news.google.com/rss/search?q={q}&hl=de&gl=DE&ceid=DE:de"
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


def _ein_feed(quelle: dict, pro_feed: int, grenze: dt.datetime) -> tuple[list[dict], str | None]:
    try:
        r = requests.get(quelle["url"], headers=UA, timeout=25)
        r.raise_for_status()
        f = feedparser.parse(r.content)
    except Exception as e:  # noqa: BLE001
        return [], f"Feed {quelle['name']}: {e}"
    if not f.entries:
        return [], f"Feed {quelle['name']}: keine Einträge"

    items = []
    for e in f.entries[:pro_feed]:
        zeit = None
        zt = e.get("published_parsed") or e.get("updated_parsed")
        if zt:
            zeit = dt.datetime.fromtimestamp(calendar.timegm(zt), dt.timezone.utc)
            if zeit < grenze:
                continue
        titel = text_saeubern(e.get("title"), 300)
        text = text_saeubern(e.get("summary") or e.get("description"), 600)
        if not titel and text:  # z. B. Truth-Social-Posts ohne Titel
            titel = text[:140]
        if not titel:
            continue
        link = e.get("link") or ""
        items.append({
            "id": hashlib.sha1((link or titel).encode("utf-8")).hexdigest()[:8],
            "quelle": quelle["name"],
            "gruppe": quelle.get("gruppe", "maerkte"),
            "betrifft": quelle.get("betrifft", []),
            "titel": titel,
            "text": text if text != titel else "",
            "link": link,
            "zeit": zeit.isoformat(timespec="minutes") if zeit else None,
        })
    return items, None


def nachrichten(cfg: dict, tickers: list[str], jetzt: dt.datetime | None = None, zeitraum: str = "1d",
                extra_suchen: list[dict] | None = None) -> tuple[list[dict], dict, list[str]]:
    """Holt alle Quellen parallel. Gibt (Meldungen, Statistik je Quelle, Fehler) zurück.

    zeitraum: Google-News-Zeitraum ("1d" täglich, "30d" für die Startanalyse).
    extra_suchen: zusätzliche Google-News-Suchen (z. B. je Watchlist-Firma in der Startanalyse).
    """
    jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
    ncfg = cfg.get("news", {})
    grenze = jetzt - dt.timedelta(hours=ncfg.get("max_alter_stunden", 30))
    pro_feed = ncfg.get("pro_feed", 25)

    quellen = [dict(q) for q in cfg.get("feeds", [])]
    for g in cfg.get("google_news", []) + (extra_suchen or []):
        quellen.append({"name": f"Google News: {g['name']}", "url": google_news_url(g["suche"], g.get("sprache", "en"), zeitraum),
                        "gruppe": g.get("gruppe", "maerkte"), "betrifft": g.get("betrifft", [])})
    if ncfg.get("ticker_news", True):
        for t in tickers:
            quellen.append({"name": f"Yahoo: {t}", "gruppe": "unternehmen", "betrifft": [t],
                            "url": f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={urllib.parse.quote(t)}&region=US&lang=en-US"})

    alle: list[dict] = []
    fehler: list[str] = []
    statistik: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        for q, (items, err) in zip(quellen, pool.map(lambda q: _ein_feed(q, pro_feed, grenze), quellen)):
            statistik[q["name"]] = len(items)
            if err:
                fehler.append(err)
            alle.extend(items)

    # Doppelte Meldungen (gleiche Schlagzeile in mehreren Quellen) zusammenfassen
    gesehen: dict[str, dict] = {}
    for it in alle:
        k = titel_schluessel(it["titel"])
        if k in gesehen:
            gesehen[k].setdefault("auch_bei", []).append(it["quelle"])
            gesehen[k]["betrifft"] = sorted(set(gesehen[k]["betrifft"]) | set(it["betrifft"]))
            continue
        gesehen[k] = it
    eindeutig = list(gesehen.values())
    # IDs eindeutig machen
    ids: set[str] = set()
    for it in eindeutig:
        while it["id"] in ids:
            it["id"] = hashlib.sha1(it["id"].encode()).hexdigest()[:8]
        ids.add(it["id"])
    eindeutig.sort(key=lambda i: i["zeit"] or "", reverse=True)
    log.info("Nachrichten: %d Quellen, %d Meldungen (%d nach Duplikaten)", len(quellen), len(alle), len(eindeutig))
    return eindeutig, statistik, fehler
