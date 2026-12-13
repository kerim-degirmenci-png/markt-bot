"""HTML für die Webseite (aufgeräumt, mit Details zum Aufklappen und Archiv) und die Morgenmail (ca. 5 Minuten Lesezeit)."""
from __future__ import annotations

import datetime as dt
import html
import json
import re
from pathlib import Path

from . import glossar

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
HINWEIS = ("Automatisch erstellte Analyse aus öffentlichen Quellen. Keine Anlageberatung. "
           "Zahlen können fehlerhaft oder verspätet sein; vor Entscheidungen die Quelle prüfen.")
AMPEL = {"gruen": ("gut", "Grün"), "gelb": ("warn", "Gelb"), "rot": ("schlecht", "Rot")}
STIMMUNG = {"sehr negativ": "schlecht", "negativ": "schlecht", "neutral": "", "positiv": "gut", "sehr positiv": "gut"}
STATUS = {"neu": "akzent", "wächst": "schlecht", "stabil": "", "schwächt ab": "gut", "erledigt": ""}
ANGST_GIER = {"Extreme Fear": "extreme Angst", "Fear": "Angst", "Neutral": "neutral", "Greed": "Gier", "Extreme Greed": "extreme Gier"}
# Zahlenleiste oben: (Anzeigename, Schlüssel in "maerkte" oder @krypto-id, Einheit)
KACHELN = [("S&P 500", "S&P 500", ""), ("Nasdaq", "Nasdaq", ""), ("DAX", "DAX", ""), ("Bitcoin", "@bitcoin", " €"),
           ("Gold", "Gold", " $"), ("Öl (Brent)", "Öl (Brent)", " $"), ("EUR/USD", "EUR/USD", ""),
           ("US 10J-Rendite", "US 10J-Rendite", " %"), ("VIX", "VIX (Angstbarometer)", ""), ("Angst & Gier", "@fng", "")]


# ---------- Formatierung ----------
def e(x) -> str:
    return html.escape(str(x)) if x is not None else ""


def zahl(x, stellen: int = 2) -> str:
    """Deutsches Zahlenformat; fehlende Werte als –."""
    if x is None:
        return "–"
    return f"{x:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def gross(x) -> str:
    """Große Beträge lesbar: 1,2 Bio. / 345 Mrd. / 12 Mio."""
    if x is None:
        return "–"
    for grenze, name in ((1e12, "Bio."), (1e9, "Mrd."), (1e6, "Mio.")):
        if abs(x) >= grenze:
            return f"{zahl(x / grenze, 1)} {name}"
    return zahl(x, 0)


def pct(x, stellen: int = 1, farbe: bool = True) -> str:
    if x is None:
        return "–"
    t = ("+" if x > 0 else "") + zahl(x, stellen) + " %"
    if not farbe:
        return t
    klasse = "gut" if x > 0 else "schlecht" if x < 0 else ""
    return f'<span class="{klasse}">{t}</span>'


def anteil(x) -> str:
    return "–" if x is None else zahl(x * 100, 1) + " %"


def kurswert(x) -> str:
    if x is None:
        return "–"
    return zahl(x, 0) if abs(x) >= 10000 else zahl(x, 2)


def datum_lang(d: str) -> str:
    t = dt.date.fromisoformat(d)
    return f"{WOCHENTAGE[t.weekday()]}, {t.day}. {MONATE[t.month - 1]} {t.year}"


def kennzahlen_kacheln(d: dict) -> list[dict]:
    """Daten für die Zahlenleiste (Webseite und Mail)."""
    k = d.get("krypto", {})
    out = []
    for name, schluessel, einheit in KACHELN:
        if schluessel == "@fng":
            ag = k.get("angst_gier") or {}
            if ag.get("wert") is not None:
                vorher = ag.get("vor_7_tagen")
                out.append({"name": name, "wert": str(ag["wert"]), "zusatz": ANGST_GIER.get(ag.get("stimmung"), ag.get("stimmung", "")),
                            "delta": None, "woche": (ag["wert"] - vorher) if vorher is not None else None, "punkte": True})
            continue
        if schluessel.startswith("@"):
            c = next((c for c in k.get("coins", []) if c.get("id") == schluessel[1:]), None)
            if c:
                out.append({"name": name, "wert": kurswert(c.get("preis_eur")) + einheit, "zusatz": "",
                            "delta": c.get("aenderung_24h_pct"), "woche": c.get("aenderung_7d_pct")})
            continue
        m = (d.get("maerkte") or {}).get(schluessel)
        if m and m.get("kurs") is not None:
            out.append({"name": name, "wert": kurswert(m["kurs"]) + einheit, "zusatz": "",
                        "delta": m.get("tag_pct"), "woche": m.get("woche_pct")})
    return out


# ---------- Webseite ----------
CSS = """
:root{--bg:#f5f6f8;--flaeche:#fff;--flaeche2:#f9fafb;--rand:#e6e8ec;--text:#14171c;--leise:#5f6875;--akzent:#c46a00;
--gut:#0a7d1f;--gut-bg:#e8f5ea;--schlecht:#c62828;--schlecht-bg:#fdecec;--warn:#8a5300;--warn-bg:#fff4e0;--neutral-bg:#eef0f3;--link:#1d5fd1}
@media (prefers-color-scheme:dark){:root{--bg:#0e1014;--flaeche:#171a20;--flaeche2:#1c2027;--rand:#2a2f39;--text:#e8ebf0;--leise:#9aa3b2;
--akzent:#f7a13a;--gut:#4cc764;--gut-bg:#16301c;--schlecht:#f27474;--schlecht-bg:#3a1b1b;--warn:#f0b24a;--warn-bg:#352812;--neutral-bg:#232831;--link:#7fb0ff}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:110px}
body{margin:0;background:var(--bg);color:var(--text);font:15.5px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
.leiste{position:sticky;top:0;z-index:10;background:var(--bg);background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(10px);border-bottom:1px solid var(--rand)}
.leiste-innen{max-width:1120px;margin:0 auto;padding:10px 20px 0}
.marke-kopf{display:flex;justify-content:space-between;align-items:center;gap:12px}
.logo{font-weight:700;letter-spacing:-.01em;color:var(--text)}.logo span{color:var(--akzent)}.logo:hover{text-decoration:none}
.kopf-links a{font-size:14px;margin-left:16px;color:var(--leise)}
nav.abschnitte{display:flex;gap:6px;overflow-x:auto;padding:8px 0 10px;scrollbar-width:none}nav.abschnitte::-webkit-scrollbar{display:none}
nav.abschnitte a{flex:none;font-size:13.5px;padding:5px 12px;border-radius:99px;color:var(--leise);background:var(--flaeche);border:1px solid var(--rand)}
nav.abschnitte a:hover{color:var(--text);text-decoration:none}
main{max-width:1120px;margin:0 auto;padding:24px 20px 40px}
section{margin-top:44px}h2{font-size:21px;letter-spacing:-.01em;margin:0 0 2px}.unter{color:var(--leise);font-size:14px;margin:0 0 14px}
h3{font-size:16px;margin:0;line-height:1.35}
.karte{background:var(--flaeche);border:1px solid var(--rand);border-radius:14px;padding:16px 18px}
.held{padding:26px 28px}.held h1{font-size:clamp(23px,3.2vw,32px);line-height:1.2;letter-spacing:-.02em;margin:10px 0 16px}
.datum{color:var(--leise);font-size:14px}
.chip{display:inline-flex;align-items:center;gap:5px;font-size:12.5px;font-weight:600;padding:2px 10px;border-radius:99px;background:var(--neutral-bg);color:var(--leise);white-space:nowrap}
.chip.gut{background:var(--gut-bg);color:var(--gut)}.chip.schlecht{background:var(--schlecht-bg);color:var(--schlecht)}
.chip.warn{background:var(--warn-bg);color:var(--warn)}.chip.akzent{background:var(--warn-bg);color:var(--akzent)}
.chip.leicht{background:transparent;border:1px solid var(--rand);font-weight:500}
.chips{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:6px 0}
.gut{color:var(--gut)}.schlecht{color:var(--schlecht)}
.wichtig{margin:0;padding-left:20px}.wichtig li{margin:6px 0}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:28px}.drei{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.box{border-radius:12px;padding:14px 16px;margin-top:16px;background:var(--flaeche2);border:1px solid var(--rand)}
.box b{display:block;margin-bottom:4px}.box ul{margin:0;padding-left:20px}
.kacheln{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin-top:16px}
.kachel{background:var(--flaeche);border:1px solid var(--rand);border-radius:12px;padding:12px 14px}
.kachel .name{font-size:13px;color:var(--leise)}.kachel .wert{font-size:21px;font-weight:650;letter-spacing:-.01em;margin:2px 0;font-variant-numeric:tabular-nums}
.kachel .delta{font-size:13px;color:var(--leise);font-variant-numeric:tabular-nums}
.punkt{display:flex;flex-direction:column;gap:6px;border-left:4px solid var(--rand)}
.punkt.risiko{border-left-color:var(--schlecht)}.punkt.chance{border-left-color:var(--gut)}.punkt.info{border-left-color:var(--link)}
.punkt p{margin:0}.liste{display:grid;gap:12px}
details.mehr summary{cursor:pointer;color:var(--link);font-size:14px;list-style:none;margin-top:2px}
details.mehr summary::-webkit-details-marker{display:none}details.mehr summary::after{content:" ▾"}details.mehr[open] summary::after{content:" ▴"}
details.mehr[open] summary{margin-bottom:8px}details.mehr p{margin:0 0 8px}
.dagegen{font-size:14px;color:var(--leise)}.quellen{font-size:13px;display:flex;flex-wrap:wrap;gap:4px 12px}
.tabelle{overflow-x:auto;border:1px solid var(--rand);border-radius:12px;background:var(--flaeche)}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:9px 12px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--rand)}tr:last-child td{border-bottom:0}
th{font-weight:600;color:var(--leise);font-size:12.5px;background:var(--flaeche2)}td:first-child,th:first-child{text-align:left}
.aktie{display:grid;grid-template-columns:auto 1fr auto;gap:2px 12px;align-items:center;padding:12px 16px;border-bottom:1px solid var(--rand)}
.aktie:last-child{border-bottom:0}.aktie .satz{grid-column:2/4;font-size:14px;color:var(--leise)}
.ampel{font-size:11.5px;font-weight:700;padding:1px 8px;border-radius:99px;background:var(--neutral-bg);color:var(--leise)}
.ampel.gut{background:var(--gut-bg);color:var(--gut)}.ampel.warn{background:var(--warn-bg);color:var(--warn)}.ampel.schlecht{background:var(--schlecht-bg);color:var(--schlecht)}
.rechts{text-align:right;font-variant-numeric:tabular-nums}.klein{font-size:13px;color:var(--leise)}
details.block{background:var(--flaeche);border:1px solid var(--rand);border-radius:12px;padding:12px 16px;margin-top:10px}
details.block summary{cursor:pointer;font-weight:600}details.block ul{padding-left:20px}details.block p{margin:8px 0}
.warnung{background:var(--schlecht-bg);color:var(--text);border:1px solid var(--schlecht);border-radius:12px;padding:12px 16px;margin-bottom:16px}
.archiv{display:grid;gap:8px}.archiv a{display:flex;justify-content:space-between;gap:12px;padding:12px 16px;background:var(--flaeche);border:1px solid var(--rand);border-radius:12px;color:var(--text)}
footer{max-width:1120px;margin:0 auto;padding:24px 20px 40px;color:var(--leise);font-size:13px;border-top:1px solid var(--rand)}
.begriff{border-bottom:1.5px dotted var(--link);cursor:pointer;outline:none}
.begriff:hover{background:var(--neutral-bg)}
.begriff .erkl{display:none}
.begriff:focus .erkl{display:block}
.erkl{margin:6px 0;padding:10px 12px;background:var(--flaeche2);border:1px solid var(--rand);border-left:3px solid var(--link);
border-radius:8px;font-size:14px;font-weight:400;color:var(--text);line-height:1.5;white-space:normal;text-align:left}
.kette{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:10px 0}
.glied{background:var(--flaeche2);border:1px solid var(--rand);border-radius:10px;padding:6px 10px;font-size:14px}
.pfeil{color:var(--leise);font-weight:700}
.verbunden{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:13px}
.verbunden a.chip{color:var(--link)}.verbunden a.chip:hover{text-decoration:none;border-color:var(--link)}
details.warum summary{color:var(--akzent)}
.grundlagen{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}.grundlagen p{margin:6px 0 0}
@media(max-width:760px){.zwei{grid-template-columns:1fr;gap:36px}.held{padding:20px}main{padding:16px 14px 30px}.leiste-innen{padding:10px 14px 0}
.kacheln{grid-template-columns:repeat(2,1fr)}.kopf-links a{margin-left:10px}section{margin-top:36px}}
"""


def _seite(titel: str, leiste: str, inhalt: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{e(titel)}</title><style>{CSS}</style></head>
<body><header class="leiste"><div class="leiste-innen">{leiste}</div></header>
<main>{inhalt}</main><footer>{HINWEIS}</footer></body></html>"""


def _kopf(wurzel: str, nav: list[tuple[str, str]] | None = None) -> str:
    links = "".join(f'<a href="#{a}">{e(t)}</a>' for a, t in (nav or []))
    return (f'<div class="marke-kopf"><a class="logo" href="{wurzel}index.html">Markt<span>bericht</span></a>'
            f'<div class="kopf-links"><a href="{wurzel}grundlagen.html">Grundlagen</a><a href="{wurzel}lagebild.html">Lagebild</a><a href="{wurzel}index.html#archiv">Archiv</a></div></div>'
            + (f'<nav class="abschnitte">{links}</nav>' if links else '<div style="height:10px"></div>'))


def _quellen_links(ids: list[str], meldungen: dict[str, dict]) -> str:
    links = [f'<a href="{e(m["link"])}" target="_blank" rel="noopener" title="{e(m["titel"])}">{e(m["quelle"])}</a>'
             for i in ids if (m := meldungen.get(i)) and m.get("link")]
    return f'<div class="quellen"><span class="klein">Quellen:</span>{"".join(links)}</div>' if links else ""


def _staerke_chip(s: str | None, art: str) -> str:
    klasse = {"hoch": "schlecht" if art == "risiko" else "gut", "mittel": "warn"}.get(s or "", "")
    return f'<span class="chip {klasse}">Stärke {e(s)}</span>' if s else ""


def anker(titel: str) -> str:
    """Sprungmarke aus einem Titel: 'Bitcoin unter Druck' -> 'p-bitcoin-unter-druck'."""
    t = titel.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return "p-" + (re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "punkt")


def _g(text, schon: set[str]) -> str:
    """Text HTML-sicher machen und Fachwörter aus dem Finanz-ABC markieren."""
    return glossar.markieren(e(text), schon)


def _punkte(punkte: list[dict], art: str, meldungen: dict, leer: str = "Heute nichts Auffälliges.",
            titel_anker: dict[str, str] | None = None) -> str:
    if not punkte:
        return f'<p class="klein">{leer}</p>'
    titel_anker = titel_anker or {}
    karten = []
    for p in punkte:
        schon: set[str] = set()
        dagegen = ""
        if p.get("dagegen"):
            label = "Was dagegen spricht" if art == "chance" else "Was es relativiert"
            dagegen = f'<p class="dagegen"><b>{label}:</b> {_g(p["dagegen"], schon)}</p>'
        betrifft = "".join(f'<span class="chip leicht">{e(b)}</span>' for b in p.get("betrifft", [])[:4])
        warum = (f'<details class="mehr warum"><summary>Warum ist das so?</summary><p>{_g(p["warum"], schon)}</p></details>'
                 if p.get("warum") else "")
        links = [f'<a class="chip leicht" href="#{titel_anker[t]}">{e(t)}</a>'
                 for t in p.get("verbunden_mit", []) if t in titel_anker and t != p["titel"]]
        verbunden = f'<div class="verbunden"><span class="klein">Hängt zusammen mit:</span>{"".join(links)}</div>' if links else ""
        karten.append(
            f'<article class="karte punkt {art}" id="{anker(p["titel"])}"><h3>{e(p["titel"])}</h3>'
            f'<div class="chips">{_staerke_chip(p.get("staerke"), art)}{betrifft}</div>'
            f'<p>{_g(p["einfach"], schon)}</p>{warum}'
            f'<details class="mehr"><summary>Mehr lesen</summary><p>{_g(p["details"], schon)}</p>{dagegen}'
            f'{_quellen_links(p.get("quellen", []), meldungen)}</details>{verbunden}</article>'
        )
    return f'<div class="liste">{"".join(karten)}</div>'


WAHRSCHEINLICH = {"wahrscheinlich": "schlecht", "möglich": "warn", "eher unwahrscheinlich": "leicht"}


def _seit(a: dict) -> str:
    if a.get("status") != "fortgeschrieben" or not a.get("seit"):
        return "neu"
    j, m, t = a["seit"].split("-")
    return f"fortgeschrieben, seit {t}.{m}."


def _auswirkung_karte(a: dict) -> str:
    schon: set[str] = set()
    geaendert = (f'<div class="box" style="margin:8px 0"><b>Neu dazu:</b> {_g(a["was_sich_geaendert_hat"], schon)}</div>'
                 if a.get("was_sich_geaendert_hat") else "")
    return (f'<article class="karte punkt info"><h3>{e(a["titel"])}</h3>'
            f'<div class="chips"><span class="chip {"leicht" if a.get("status") != "fortgeschrieben" else "warn"}">{e(_seit(a))}</span>'
            f'<span class="chip {WAHRSCHEINLICH.get(a.get("wahrscheinlichkeit"), "")}">{e(a.get("wahrscheinlichkeit"))}</span></div>'
            f'<p class="klein" style="margin:0 0 6px">Auslöser: {e(a.get("ausloeser"))}</p>{geaendert}'
            f'<p>{_g(a.get("kette"), schon)}</p>'
            f'<p><b>🏠 Im Alltag:</b> {_g(a.get("alltag"), schon)}</p>'
            f'<p><b>📈 Bei der Geldanlage:</b> {_g(a.get("geldanlage"), schon)}</p>'
            f'<p class="dagegen" style="margin:0"><b>👀 Worauf achten:</b> {_g(a.get("beobachten"), schon)}</p></article>')


def _kacheln_html(d: dict) -> str:
    teile = []
    for k in kennzahlen_kacheln(d):
        if k.get("punkte"):
            delta = e(k["zusatz"]) + (f' · 7 T: {"+" if k["woche"] > 0 else ""}{k["woche"]}' if k.get("woche") is not None else "")
        else:
            delta = f'{pct(k["delta"], 2)} · 7 T {pct(k["woche"], 1)}'
        teile.append(f'<div class="kachel"><div class="name">{e(k["name"])}</div><div class="wert">{e(k["wert"])}</div>'
                     f'<div class="delta">{delta}</div></div>')
    return f'<div class="kacheln">{"".join(teile)}</div>' if teile else ""


def _markt_tabelle(maerkte: dict) -> str:
    zeilen = "".join(
        f"<tr><td>{e(name)}</td><td>{kurswert(m.get('kurs'))}</td><td>{pct(m.get('tag_pct'), 2)}</td>"
        f"<td>{pct(m.get('woche_pct'))}</td><td>{pct(m.get('monat_pct'))}</td><td>{pct(m.get('jahr_pct'))}</td></tr>"
        if m else f"<tr><td>{e(name)}</td><td colspan=5 class=klein>keine Daten</td></tr>"
        for name, m in maerkte.items()
    )
    return ('<div class="tabelle"><table><tr><th>Markt</th><th>Stand</th><th>Tag</th><th>Woche</th><th>Monat</th><th>Jahr</th></tr>'
            + zeilen + "</table></div>")


def _krypto_tabelle(k: dict, btc: dict) -> str:
    zeilen = "".join(
        f"<tr><td>{e(c['name'])}</td><td>{kurswert(c.get('preis_eur'))} €</td><td>{pct(c.get('aenderung_24h_pct'))}</td>"
        f"<td>{pct(c.get('aenderung_7d_pct'))}</td><td>{pct(c.get('aenderung_30d_pct'))}</td><td>{pct(c.get('abstand_allzeithoch_pct'), 1, False)}</td></tr>"
        for c in k.get("coins", [])
    )
    ag = k.get("angst_gier") or {}
    chips = (f'<div class="chips"><span class="chip leicht">Angst &amp; Gier {e(ag.get("wert", "–"))} ({e(ANGST_GIER.get(ag.get("stimmung"), ag.get("stimmung", "–")))})</span>'
             f'<span class="chip leicht">BTC-Dominanz {zahl(k.get("bitcoin_dominanz_pct"), 1)} %</span>'
             f'<span class="chip leicht">RSI {zahl(btc.get("rsi14"), 0)}</span>'
             f'<span class="chip leicht">vom 52-W-Hoch {pct(btc.get("abstand_52w_hoch_pct"), 1, False)}</span>'
             f'<span class="chip leicht">Volumen {zahl(btc.get("volumen_vs_50t"), 2)}× Schnitt</span></div>')
    return (chips + '<div class="tabelle" style="margin-top:8px"><table><tr><th>Coin</th><th>Preis</th><th>24 h</th><th>7 Tage</th><th>30 Tage</th>'
            '<th>vom Allzeithoch</th></tr>' + zeilen + "</table></div>")


def _watchlist(aktien: list[dict], ampeln: dict[str, dict]) -> str:
    reihenfolge = {"rot": 0, "gelb": 1, "gruen": 2}
    sortiert = sorted(aktien, key=lambda a: reihenfolge.get(ampeln.get(a["ticker"], {}).get("ampel"), 3))
    zeilen = []
    for a in sortiert:
        amp = ampeln.get(a["ticker"], {})
        klasse, label = AMPEL.get(amp.get("ampel"), ("", "–"))
        zeilen.append(
            f'<div class="aktie"><span class="ampel {klasse}">{label}</span>'
            f'<div><b>{e(a["ticker"])}</b> <span class="klein">{e((a.get("name") or "")[:32])}</span></div>'
            f'<div class="rechts">{kurswert(a.get("kurs"))} {e(a.get("waehrung") or "")}<br><span class="klein">{pct(a.get("tag_pct"), 2)} · Jahr {pct(a.get("jahr_pct"))}</span></div>'
            + (f'<div class="satz">{e(amp["satz"])}</div>' if amp.get("satz") else "") + "</div>"
        )
    tabelle = "".join(
        f"<tr><td><b>{e(a['ticker'])}</b></td><td>{pct(a.get('monat_pct'))}</td><td>{zahl(a.get('rsi14'), 0)}</td>"
        f"<td>{pct(a.get('abstand_52w_hoch_pct'), 1, False)}</td><td>{zahl(a.get('kgv'), 1)}</td><td>{anteil(a.get('umsatzwachstum'))}</td>"
        f"<td>{anteil(a.get('operative_marge'))}</td><td>{zahl(a.get('cashflow_zu_gewinn'), 2)}</td><td>{gross(a.get('free_cashflow'))}</td>"
        f"<td>{zahl(a.get('debt_to_equity'), 0)}</td><td>{gross(a.get('marktkapitalisierung'))}</td></tr>"
        for a in aktien
    )
    return (f'<div class="karte" style="padding:0">{"".join(zeilen)}</div>'
            '<details class="block"><summary>Alle Kennzahlen als Tabelle</summary><div class="tabelle" style="margin-top:10px"><table>'
            '<tr><th>Aktie</th><th>Monat</th><th>RSI</th><th>vom Hoch</th><th>KGV</th><th>Umsatz-Wachstum</th><th>Op. Marge</th>'
            '<th>Cashflow/Gewinn</th><th>Free Cashflow</th><th>Schulden/EK %</th><th>Börsenwert</th></tr>'
            + tabelle + "</table></div></details>")


def _sec_liste(meldungen: list[dict]) -> str:
    if not meldungen:
        return '<p class="klein">Keine neuen Pflichtmeldungen der Watchlist-Unternehmen.</p>'
    li = "".join(
        f'<li>{e(m["datum"])} · <b>{e(m["ticker"])}</b> · {e(m["art"])}'
        + (' <span class="chip schlecht">Warnsignal</span>' if m.get("warnsignal") else "")
        + f': {e(", ".join(m.get("punkte", [])) or m.get("beschreibung", ""))} <a href="{e(m["link"])}" target="_blank" rel="noopener">öffnen</a></li>'
        for m in sorted(meldungen, key=lambda x: x["datum"], reverse=True)
    )
    return f"<ul>{li}</ul>"


def _gurus(gurus: list[dict]) -> str:
    teile = []
    for g in gurus:
        aend = "".join(
            f"<li>{e(a['name'])}: {e(a['art'])}"
            + (f" ({pct(a['aenderung_pct'], 0, False)})" if a.get("aenderung_pct") is not None and a["art"] in ("aufgestockt", "reduziert") else "")
            + (f", jetzt {zahl(a['anteil_pct'], 1)} % des Depots" if a.get("anteil_pct") else "") + "</li>"
            for a in g.get("aenderungen", [])[:8]
        ) or "<li>keine größeren Änderungen</li>"
        top = ", ".join(f"{e(p['name'])} {zahl(p['anteil_pct'], 1)} %" for p in g.get("groesste_positionen", []))
        neu = ' <span class="chip akzent">neu</span>' if g.get("neu") else ""
        teile.append(f'<details class="block"><summary>{e(g["investor"])}{neu} <span class="klein">· Stand {e(g["stichtag"])}</span></summary>'
                     f'<p class="klein">Größte Positionen: {top}</p><ul>{aend}</ul>'
                     f'<a href="{e(g["link"])}" target="_blank" rel="noopener">Meldungen bei der SEC</a></details>')
    return "".join(teile)


def _alle_meldungen(meldungen: list[dict]) -> str:
    namen = {"krypto": "Krypto", "politik": "Politik", "notenbank": "Notenbanken", "maerkte": "Märkte & Wirtschaft",
             "unternehmen": "Unternehmen", "gurus": "Investoren"}
    gruppen: dict[str, list] = {}
    for m in meldungen:
        gruppen.setdefault(m["gruppe"], []).append(m)
    return "".join(
        f'<details class="block"><summary>Meldungen: {e(namen.get(g, g))} <span class="klein">({len(liste)})</span></summary><ul>'
        + "".join(
            f'<li><a href="{e(m["link"])}" target="_blank" rel="noopener">{e(m["titel"])}</a> <span class="klein">– {e(m["quelle"])}</span>'
            + (f'<br><span class="klein">{e(m["kurz"])}</span>' if m.get("kurz") and m.get("kurz") != m["titel"] else "") + "</li>"
            for m in liste
        ) + "</ul></details>"
        for g, liste in gruppen.items()
    )


def lagebild_html(lb: dict | None, kurz: bool = False) -> str:
    """Das Gedächtnis des Bots: laufende Themen, Profile, Termine."""
    if not lb:
        return '<p class="klein">Noch kein Lagebild vorhanden (Startanalyse noch nicht gelaufen).</p>'
    themen = sorted(lb.get("themen", []), key=lambda t: (t.get("status") == "erledigt", t.get("seit") or ""))
    karten = "".join(
        f'<article class="karte punkt info"><h3>{e(t["name"])}</h3>'
        f'<div class="chips"><span class="chip {STATUS.get(t.get("status"), "")}">{e(t.get("status"))}</span>'
        f'<span class="chip leicht">seit {e(t.get("seit"))}</span></div>'
        f'<p>{_g(t.get("zusammenfassung"), (schon := set()))}</p>'
        f'<details class="mehr"><summary>Bedeutung &amp; worauf achten</summary><p>{_g(t.get("bedeutung"), schon)}</p>'
        f'<p class="dagegen"><b>Beobachten:</b> {e(t.get("beobachten"))} <span class="klein">(zuletzt {e(t.get("letzte_aenderung"))})</span></p></details></article>'
        for t in themen
    )
    if kurz:
        return f'<div class="drei">{karten}</div>'
    profile = "".join(
        f'<details class="block"><summary>{e(p["wert"])} <span class="klein">– {e(p.get("trend"))}</span></summary>'
        f'<p>{e(p.get("geschichte"))}</p><p><b>Risiken:</b> {e(p.get("risiken"))}</p><p><b>Chancen:</b> {e(p.get("chancen"))}</p></details>'
        for p in lb.get("profile", [])
    )
    termine = "".join(f"<tr><td>{e(t['datum'])}</td><td style='text-align:left;white-space:normal'>{e(t['was'])}</td></tr>"
                      for t in sorted(lb.get("termine", []), key=lambda t: t.get("datum") or ""))
    notizen = "".join(f"<li>{e(n)}</li>" for n in lb.get("lernnotizen", []))
    return (f'<section><h2>Großwetterlage</h2><div class="karte"><p style="margin:0">{e(lb.get("grosswetterlage"))}</p></div></section>'
            f'<section><h2>Laufende Themen</h2><p class="unter">Was die Märkte gerade bewegt, mit Startdatum und Entwicklung.</p><div class="drei">{karten}</div></section>'
            f'<section><h2>Termine</h2><div class="tabelle"><table><tr><th>Datum</th><th style="text-align:left">Was</th></tr>'
            f'{termine or "<tr><td colspan=2>keine</td></tr>"}</table></div></section>'
            f'<section><h2>Profile</h2><p class="unter">Bitcoin und jede Aktie der Watchlist.</p>{profile}</section>'
            f'<section><h2>Was der Bot gelernt hat</h2><div class="karte"><ul class="wichtig">{notizen or "<li>noch nichts</li>"}</ul></div></section>')


def lagebild_seite(lb: dict | None) -> str:
    stand = datum_lang(lb["stand"]) if lb and lb.get("stand") else "–"
    inhalt = (f'<div class="karte held"><div class="datum">Stand: {e(stand)}</div><h1>Lagebild</h1>'
              '<p style="margin:0" class="klein">Das Gedächtnis des Bots. Entstanden aus einer Startanalyse der letzten 30 Tage, '
              'jeden Morgen mit den neuen Meldungen fortgeschrieben.</p></div>' + lagebild_html(lb))
    return _seite("Lagebild", _kopf(""), inhalt)


def _modell_name(m: str) -> str:
    """Kostenzeilen-Modell lesbar machen: abo:sonnet -> Claude sonnet (Abo), frei:x -> x."""
    if m.startswith("abo:"):
        return f"Claude {m[4:]} (Abo)"
    return m.removeprefix("frei:")


def grundlagen_seite() -> str:
    """Finanz-ABC: alle Begriffe mit Erklärung, alphabetisch."""
    karten = "".join(
        f'<article class="karte punkt info" id="g-{anker(name)[2:]}"><h3>{e(name)}</h3><p>{e(b["kurz"])}</p>'
        f'<p class="dagegen"><b>Warum wichtig:</b> {e(b["warum_wichtig"])}</p></article>'
        for name, b in sorted(glossar.BEGRIFFE.items(), key=lambda x: x[0].casefold())
    )
    inhalt = ('<div class="karte held"><h1>Grundlagen</h1><p class="klein" style="margin:0">Die wichtigsten Begriffe aus den '
              'Berichten, einfach erklärt. Im Bericht sind sie gepunktet unterstrichen: einfach antippen oder anklicken.'
              f'</p></div><section><div class="grundlagen">{karten}</div></section>')
    return _seite("Grundlagen", _kopf(""), inhalt)


def lagebild_schreiben(site: Path, lb: dict | None) -> None:
    site.mkdir(parents=True, exist_ok=True)
    (site / "lagebild.html").write_text(lagebild_seite(lb), encoding="utf-8")


def webseite(tag: dict, archiv: list[dict] | None = None, ist_index: bool = False) -> str:
    """Eine Tagesseite. `tag` = gespeicherter Tageslauf (daten/tage/JJJJ-MM-TT.json)."""
    b, d = tag["bericht"], tag["daten"]
    meldungen = {m["id"]: m for m in tag.get("ausgewaehlt", [])}
    wurzel = "" if ist_index else "../"
    stimmung = b.get("stimmung", "neutral")
    ampeln = {w["ticker"]: w for w in b.get("watchlist", [])}

    hinweise = ""
    if not tag.get("ki_ok"):
        hinweise += (f'<div class="warnung"><b>Heute ohne KI-Einordnung.</b> {e(tag.get("ki_fehler", ""))} '
                     "Zahlen und regelbasierte Warnsignale sind trotzdem aktuell.</div>")
    if tag.get("verspaetet"):
        hinweise += '<div class="warnung">Dieser Bericht wurde verspätet erstellt.</div>'

    schon_held: set[str] = set()
    kurz = "".join(f"<li>{_g(s, schon_held)}</li>" for s in b.get("kurzfassung", []))
    neu = "".join(f"<li>{_g(s, schon_held)}</li>" for s in b.get("neu_seit_gestern", []))
    beachten = "".join(f"<li>{e(s)}</li>" for s in b.get("heute_beachten", []))
    held = (f'<div class="karte held"><div class="chips" style="margin:0"><span class="datum">{e(datum_lang(tag["datum"]))}</span>'
            f'<span class="chip {STIMMUNG.get(stimmung, "")}">Stimmung: {e(stimmung)}</span></div>'
            f'<h1>{e(b.get("schlagzeile"))}</h1><ul class="wichtig">{kurz}</ul>'
            + (f'<div class="box"><b>🆕 Neu seit dem letzten Bericht</b><ul>{neu}</ul></div>' if neu else "")
            + (f'<div class="box"><b>📌 Heute beachten</b><ul>{beachten}</ul></div>' if beachten else "") + "</div>")

    def abschnitt_text(a: dict) -> str:
        if not a:
            return ""
        schon: set[str] = set()
        return (f'<div class="karte punkt info"><p>{_g(a.get("einfach"), schon)}</p><details class="mehr"><summary>Mehr lesen</summary>'
                f'<p>{_g(a.get("details"), schon)}</p>{_quellen_links(a.get("quellen", []), meldungen)}</details></div>')

    titel_anker = {p["titel"]: anker(p["titel"]) for teil in ("risiken", "chancen", "politik", "unternehmen", "gurus")
                   for p in b.get(teil, [])}

    def punkte(teil: str, art: str) -> str:
        return _punkte(b.get(teil, []), art, meldungen, titel_anker=titel_anker)

    ketten = []
    for k in b.get("zusammenhaenge") or []:
        schon_k: set[str] = set()
        glieder = '<span class="pfeil" aria-hidden="true">→</span>'.join(
            f'<span class="glied">{e(s)}</span>' for s in k.get("schritte", []))
        ketten.append(f'<article class="karte punkt info"><h3>{e(k.get("titel"))}</h3><div class="kette">{glieder}</div>'
                      f'<p class="dagegen" style="margin:0"><b>Was man daraus lernt:</b> {_g(k.get("bedeutung"), schon_k)}</p></article>')
    zusammenhang = ('<section id="zusammenhang"><h2>🔗 Wie alles zusammenhängt</h2><p class="unter">Ursache und Wirkung: '
                    'wie die Ereignisse des Tages aufeinander wirken.</p><div class="liste">' + "".join(ketten) + "</div></section>"
                    if ketten else "")
    if "auswirkungen" in tag:
        zusammenhang = ('<section id="zusammenhang"><h2>🔗 Was das auslöst</h2><p class="unter">Was die Neuigkeiten seit gestern '
                        'bewirken können: im Alltag in Deutschland und bei der Geldanlage.</p>'
                        + (f'<div class="liste">{"".join(_auswirkung_karte(x) for x in tag["auswirkungen"])}</div>'
                           if tag["auswirkungen"] else '<p class="klein">Heute gibt es nichts, was neue Folgen auslöst.</p>')
                        + "</section>")

    signale = "".join(
        f'<li><span class="chip {"schlecht" if s["art"] == "risiko" else "gut"}">{"Risiko" if s["art"] == "risiko" else "Chance"}</span> '
        f'<b>{e(s["bereich"])}</b>: {e(s["titel"])} – {e(s["text"])}</li>' for s in d.get("signale", [])
    ) or "<li>keine</li>"
    luecken = "".join(f"<li>{e(s)}</li>" for s in b.get("datenluecken", []) + d.get("fehler", [])) or "<li>keine</li>"
    statistik = tag.get("quellen_statistik", {})

    archiv_html = ""
    if archiv:
        archiv_html = ('<section id="archiv"><h2>Archiv</h2><p class="unter">Alle bisherigen Berichte.</p><div class="archiv">' + "".join(
            f'<a href="berichte/{e(t["datum"])}.html"><span>{e(t["schlagzeile"])}</span><span class="klein">{e(datum_lang(t["datum"]))}</span></a>'
            for t in archiv) + "</div></section>")

    nav = ([("zusammenhang", "Was das auslöst" if "auswirkungen" in tag else "Zusammenhänge")] if zusammenhang else []) + [("risiken", "Risiken & Chancen"), ("bitcoin", "Bitcoin"), ("maerkte", "Märkte"), ("politik", "Politik"),
           ("unternehmen", "Unternehmen"), ("gurus", "Investoren"), ("watchlist", "Watchlist"), ("themen", "Themen"), ("anhang", "Anhang")]
    if archiv:
        nav.append(("archiv", "Archiv"))

    inhalt = f"""{hinweise}{held}
{_kacheln_html(d)}
{zusammenhang}
<section id="risiken"><div class="zwei">
<div><h2>⚠️ Risiken</h2><p class="unter">Was gerade gefährlich werden kann.</p>{punkte('risiken', 'risiko')}</div>
<div><h2>💡 Chancen</h2><p class="unter">Jeweils mit dem, was dagegen spricht.</p>{punkte('chancen', 'chance')}</div>
</div></section>
<section id="bitcoin"><h2>₿ Bitcoin &amp; Krypto</h2><p class="unter">Kurse von CoinGecko, Stimmung von alternative.me.</p>
{abschnitt_text(b.get('bitcoin', {}))}<div style="margin-top:12px">{_krypto_tabelle(d.get('krypto', {}), d.get('bitcoin_kurse', {}))}</div></section>
<section id="maerkte"><h2>📈 Märkte</h2><p class="unter">Schlusskurse des letzten vollständigen Handelstags (Yahoo Finance).</p>
{abschnitt_text(b.get('maerkte', {}))}<div style="margin-top:12px">{_markt_tabelle(d.get('maerkte', {}))}</div></section>
<section id="politik"><h2>🏛️ Politik &amp; Notenbanken</h2><p class="unter">Regierungen, Notenbanken, Regulierung.</p>{punkte('politik', 'info')}</section>
<section id="unternehmen"><h2>🏢 Unternehmen</h2><p class="unter">Zahlen, Pflichtmeldungen und Firmennachrichten.</p>{punkte('unternehmen', 'info')}
<details class="block"><summary>Neue Pflichtmeldungen bei der US-Börsenaufsicht ({len(d.get('sec_meldungen', []))})</summary>{_sec_liste(d.get('sec_meldungen', []))}</details></section>
<section id="gurus"><h2>🧭 Große Investoren</h2><p class="unter">Aussagen und Depotänderungen (Quartalsmeldungen, bis zu 45 Tage verzögert).</p>
{punkte('gurus', 'info')}{_gurus(d.get('gurus', []))}</section>
<section id="watchlist"><h2>📋 Watchlist</h2><p class="unter">Ampel nach deinen Prüfkriterien, Rot zuerst.</p>{_watchlist(d.get('aktien', []), ampeln)}</section>
<section id="themen"><h2>🧠 Laufende Themen</h2><p class="unter">Aus dem Gedächtnis des Bots. <a href="{wurzel}lagebild.html">Vollständiges Lagebild mit Profilen und Terminen</a></p>
{lagebild_html(tag.get('lagebild'), kurz=True)}</section>
<section id="anhang"><h2>Anhang</h2><p class="unter">{d.get('anzahl_meldungen', len(d.get('meldungen', [])))} neue Meldungen aus {sum(1 for v in statistik.values() if v)} Quellen gelesen
({d.get('anzahl_bereits_gelesen', 0)} schon von früheren Tagen bekannt), {len(tag.get('ausgewaehlt', []))} als relevant eingestuft.</p>
<details class="block"><summary>Regelbasierte Signale nach criteria.md ({len(d.get('signale', []))})</summary><ul>{signale}</ul></details>
{_alle_meldungen(tag.get('ausgewaehlt', []))}
<details class="block"><summary>Datenlücken &amp; Fehler</summary><ul>{luecken}</ul></details>
<p class="klein">Erstellt {e(tag.get('erstellt', ''))}.{(' KI-Modelle: ' + e(', '.join(_modell_name(m) for m in tag['ki_modelle'])) + '.') if tag.get('ki_modelle') else ''}</p></section>
{archiv_html}"""
    return _seite(f"Marktbericht {tag['datum']}", _kopf(wurzel, nav), inhalt)


# ---------- Mail (ca. 5 Minuten Lesezeit) ----------
FARBE = {"gut": "#0a7d1f", "schlecht": "#c62828", "leise": "#5f6875", "rand": "#e6e8ec", "akzent": "#c46a00", "link": "#1d5fd1"}


def _m_pct(x, stellen: int = 1) -> str:
    if x is None:
        return "–"
    farbe = FARBE["gut"] if x > 0 else FARBE["schlecht"] if x < 0 else FARBE["leise"]
    return f'<span style="color:{farbe}">{pct(x, stellen, False)}</span>'


def _m_h2(text: str, anker: str, link: str | None) -> str:
    mehr = (f' <a href="{e(link)}#{anker}" style="color:{FARBE["link"]};font-size:13px;font-weight:400;text-decoration:none">mehr ›</a>'
            if link else "")
    return f'<h2 style="font-size:18px;margin:28px 0 8px;padding-top:18px;border-top:1px solid {FARBE["rand"]}">{text}{mehr}</h2>'


def _m_punkte(punkte: list[dict], farbe: str, n: int, mit_details: int = 0, dagegen: bool = False,
              warum: bool = False) -> str:
    if not punkte:
        return f'<p style="color:{FARBE["leise"]};margin:4px 0">Heute nichts Auffälliges.</p>'
    out = []
    for i, p in enumerate(punkte[:n]):
        text = e(p["einfach"]) + (f' {e(p["details"])}' if i < mit_details else "")
        gegen = (f'<div style="color:{FARBE["leise"]};font-size:14px;margin-top:4px">Dagegen spricht: {e(p["dagegen"])}</div>'
                 if dagegen and p.get("dagegen") else "")
        grund = (f'<div style="margin-top:4px;font-size:14.5px"><b>Warum:</b> {e(erster_satz(p["warum"]))}</div>'
                 if warum and p.get("warum") else "")
        out.append(f'<div style="border-left:3px solid {farbe};padding:2px 0 2px 12px;margin:12px 0">'
                   f'<div style="font-weight:600">{e(p["titel"])}</div><div>{text}</div>{grund}{gegen}</div>')
    return "".join(out)


def _m_auswirkung(a: dict) -> str:
    leise = FARBE["leise"]
    geaendert = (f'<div style="background:#fff7e6;border-radius:6px;padding:6px 10px;margin:6px 0"><b>Neu dazu:</b> '
                 f'{e(a["was_sich_geaendert_hat"])}</div>' if a.get("was_sich_geaendert_hat") else "")
    return (f'<div style="border-left:3px solid {FARBE["akzent"]};padding:2px 0 2px 12px;margin:14px 0">'
            f'<div style="font-weight:600">{e(a["titel"])}</div>'
            f'<div style="color:{leise};font-size:13px">{e(_seit(a))} · {e(a.get("wahrscheinlichkeit"))}</div>{geaendert}'
            f'<div style="margin:4px 0">{e(a.get("kette"))}</div>'
            f'<div style="margin:4px 0">🏠 <b>Im Alltag:</b> {e(a.get("alltag"))}</div>'
            f'<div style="margin:4px 0">📈 <b>Geldanlage:</b> {e(a.get("geldanlage"))}</div>'
            f'<div style="margin:4px 0;color:{leise};font-size:14px">👀 Worauf achten: {e(a.get("beobachten"))}</div></div>')


def erster_satz(text: str | None) -> str:
    """Erster Satz eines Textes. Abkürzungen (Mrd., Mio., z. B., 09.12.) beenden keinen Satz."""
    if not text:
        return ""
    import re
    abk = {"mrd", "mio", "bio", "ca", "bzw", "nr", "dr", "z", "b", "u", "a", "usw", "inkl", "evtl", "jan", "feb",
           "mär", "apr", "jun", "jul", "aug", "sep", "sept", "okt", "nov", "dez", "st", "vs", "etc"}
    for m in re.finditer(r"([\wäöüÄÖÜß]+)?([.!?])\s+(?=[A-ZÄÖÜ])", text):
        wort = (m.group(1) or "").lower()
        if m.group(2) == "." and (wort in abk or wort.isdigit()):
            continue
        return text[:m.start(2) + 1]
    return text.strip()


def _m_liste(punkte: list[str]) -> str:
    return '<ul style="padding-left:20px;margin:6px 0">' + "".join(f'<li style="margin:5px 0">{e(s)}</li>' for s in punkte) + "</ul>"


def mail(tag: dict, link: str | None) -> str:
    b, d = tag["bericht"], tag["daten"]
    lb = tag.get("lagebild") or {}
    rand = f'border-bottom:1px solid {FARBE["rand"]}'

    warnung = ""
    if not tag.get("ki_ok"):
        warnung = ('<div style="background:#fdecec;border:1px solid #f5c2c2;padding:10px 14px;border-radius:8px;margin:12px 0">'
                   f'<b>Heute ohne KI-Einordnung.</b> {e(tag.get("ki_fehler", ""))} Zahlen und Warnsignale sind trotzdem aktuell.</div>')

    # Zahlenblock
    zeilen = []
    for k in kennzahlen_kacheln(d):
        if k.get("punkte"):
            tag_txt = e(k["zusatz"])
            woche_txt = (("+" if k["woche"] > 0 else "") + str(k["woche"])) if k.get("woche") is not None else ""
        else:
            tag_txt, woche_txt = _m_pct(k["delta"], 2), _m_pct(k["woche"])
        zeilen.append(f'<tr><td style="padding:6px 0;{rand}">{e(k["name"])}</td>'
                      f'<td style="padding:6px 8px;text-align:right;{rand};font-weight:600">{e(k["wert"])}</td>'
                      f'<td style="padding:6px 0;text-align:right;{rand}">{tag_txt}</td>'
                      f'<td style="padding:6px 0 6px 10px;text-align:right;{rand}">{woche_txt}</td></tr>')
    zahlen = (f'<table style="width:100%;border-collapse:collapse;font-size:14px;margin:8px 0">'
              f'<tr style="color:{FARBE["leise"]};font-size:12px"><td></td><td style="text-align:right;padding:0 8px">Stand</td>'
              f'<td style="text-align:right">Tag</td><td style="text-align:right;padding-left:10px">7 Tage</td></tr>{"".join(zeilen)}</table>')

    # Watchlist: Bewegungen und rote Ampeln
    aktien = [a for a in d.get("aktien", []) if a.get("tag_pct") is not None]
    gewinner = sorted(aktien, key=lambda a: a["tag_pct"], reverse=True)[:3]
    verlierer = sorted(aktien, key=lambda a: a["tag_pct"])[:3]
    bewegung = ""
    if aktien:
        bewegung = ('<p style="margin:6px 0"><b>Stärkste:</b> ' + ", ".join(f'{e(a["ticker"])} {_m_pct(a["tag_pct"])}' for a in gewinner)
                    + '<br><b>Schwächste:</b> ' + ", ".join(f'{e(a["ticker"])} {_m_pct(a["tag_pct"])}' for a in verlierer) + "</p>")
    rote = [w for w in b.get("watchlist", []) if w.get("ampel") == "rot"]
    rote_html = "".join(f'<div style="margin:6px 0">🔴 <b>{e(w["ticker"])}</b>: {e(w["satz"])}</div>' for w in rote)

    # nur die aktivsten Themen, je ein Satz (Details stehen auf der Webseite)
    rang = {"wächst": 0, "neu": 1, "stabil": 2, "schwächt ab": 3}
    themen = sorted([t for t in lb.get("themen", []) if t.get("status") != "erledigt"],
                    key=lambda t: (rang.get(t.get("status"), 4), -(int((t.get("letzte_aenderung") or "0").replace("-", "") or 0))))[:4]
    themen_html = "".join(
        f'<div style="margin:8px 0"><b>{e(t["name"])}</b> <span style="color:{FARBE["leise"]};font-size:13px">'
        f'({e(t.get("status"))}, seit {e(t.get("seit"))})</span><br>{e(erster_satz(t.get("zusammenfassung")))}</div>' for t in themen
    )
    termine = sorted(lb.get("termine", []), key=lambda t: t.get("datum") or "")[:5]
    termine_html = "".join(f'<li style="margin:4px 0">{e(t["datum"])}: {e(t["was"])}</li>' for t in termine)
    bitcoin = b.get("bitcoin", {}) or {}
    maerkte = b.get("maerkte", {}) or {}
    stimmung = b.get("stimmung", "")
    st_farbe = FARBE["schlecht"] if "negativ" in stimmung else FARBE["gut"] if "positiv" in stimmung else FARBE["leise"]

    knopf = (f'<p style="margin:28px 0 8px"><a href="{e(link)}" style="background:{FARBE["akzent"]};color:#fff;padding:12px 20px;'
             'border-radius:8px;text-decoration:none;font-weight:600;display:inline-block">Ganzen Bericht lesen</a></p>') if link else \
        f'<p style="color:{FARBE["leise"]}">Den ausführlichen Bericht findest du im Anhang.</p>'

    teile = [
        f'<div style="color:{FARBE["leise"]};font-size:13px">{e(datum_lang(tag["datum"]))} · Morgenbericht · ca. 5 Min. Lesezeit</div>',
        f'<h1 style="font-size:23px;line-height:1.25;margin:8px 0 6px">{e(b.get("schlagzeile"))}</h1>',
        f'<div style="font-size:13px;color:{st_farbe}">Stimmung: {e(stimmung)}</div>',
        warnung,
    ]
    # Oben steht nur, was neu ist; das Neue ist automatisch das Wichtigste.
    if b.get("neu_seit_gestern"):
        teile.append(f'<h2 style="font-size:18px;margin:22px 0 6px">🆕 Neu seit gestern</h2>{_m_liste(b["neu_seit_gestern"])}')
    else:
        teile.append(f'<h2 style="font-size:18px;margin:22px 0 6px">Das Wichtigste</h2>{_m_liste(b.get("kurzfassung", []))}')
    if "auswirkungen" in tag:
        teile.append(_m_h2("🔗 Was das auslöst", "zusammenhang", link) + (
            "".join(_m_auswirkung(x) for x in tag["auswirkungen"]) or
            f'<p style="color:{FARBE["leise"]};margin:4px 0">Heute gibt es nichts, was neue Folgen auslöst.</p>'))
    elif b.get("zusammenhaenge"):
        teile.append(_m_h2("🔗 Wie alles zusammenhängt", "zusammenhang", link) + "".join(
            f'<div style="margin:10px 0"><b>{e(k.get("titel"))}</b><br>'
            f'<span style="color:#333">{" → ".join(e(s) for s in k.get("schritte", []))}</span></div>'
            for k in b["zusammenhaenge"][:3]))
    teile += [
        _m_h2("📊 Die Zahlen", "maerkte", link), zahlen,
        f'<p style="margin:8px 0">{e(maerkte.get("einfach"))}</p>' if maerkte.get("einfach") else "",
        _m_h2("⚠️ Risiken", "risiken", link), _m_punkte(b.get("risiken", []), FARBE["schlecht"], 4),
        _m_h2("💡 Chancen", "risiken", link), _m_punkte(b.get("chancen", []), FARBE["gut"], 3, dagegen=True),
        _m_h2("₿ Bitcoin &amp; Krypto", "bitcoin", link),
        f'<p style="margin:6px 0">{e(bitcoin.get("einfach"))} {e(bitcoin.get("details"))}</p>',
        _m_h2("🏛️ Politik &amp; Notenbanken", "politik", link), _m_punkte(b.get("politik", []), FARBE["link"], 3),
        _m_h2("🏢 Unternehmen", "unternehmen", link), _m_punkte(b.get("unternehmen", []), FARBE["link"], 2),
        _m_h2("🧭 Große Investoren", "gurus", link), _m_punkte(b.get("gurus", []), FARBE["link"], 1),
        _m_h2("📋 Watchlist", "watchlist", link), bewegung, rote_html,
    ]
    if themen_html:
        teile += [_m_h2("🧠 Laufende Themen", "themen", link), themen_html]
    if termine_html:
        teile += [_m_h2("📅 Termine", "themen", link), f'<ul style="padding-left:20px;margin:6px 0">{termine_html}</ul>']
    if b.get("heute_beachten"):
        teile += [_m_h2("📌 Heute beachten", "risiken", link), _m_liste(b["heute_beachten"])]
    teile += [knopf, f'<p style="color:#8a94a3;font-size:12px;border-top:1px solid {FARBE["rand"]};padding-top:12px;margin-top:20px">{HINWEIS}</p>']

    return ('<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>'
            '<body style="margin:0;background:#f5f6f8;font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Arial,sans-serif;color:#14171c">'
            '<div style="max-width:660px;margin:0 auto;background:#ffffff;padding:26px 24px 20px;line-height:1.6;font-size:15.5px">'
            + "\n".join(t for t in teile if t) + "</div></body></html>")


def mail_text(tag: dict, link: str | None) -> str:
    """Reine Text-Version für Mailprogramme ohne HTML."""
    b = tag["bericht"]
    zeilen = [b.get("schlagzeile", ""), ""]
    if b.get("neu_seit_gestern"):
        zeilen += ["NEU SEIT GESTERN"] + [f"- {s}" for s in b["neu_seit_gestern"]]
    else:
        zeilen += ["DAS WICHTIGSTE"] + [f"- {s}" for s in b.get("kurzfassung", [])]
    if tag.get("auswirkungen"):
        zeilen += ["", "WAS DAS AUSLÖST"]
        for a in tag["auswirkungen"]:
            zeilen += [f"* {a['titel']} ({_seit(a)})", a.get("kette", ""), f"Alltag: {a.get('alltag', '')}",
                       f"Geldanlage: {a.get('geldanlage', '')}", f"Worauf achten: {a.get('beobachten', '')}", ""]
    zeilen += ["", "RISIKEN"] + [f"- {p['titel']}: {p['einfach']}" for p in b.get("risiken", [])[:4]]
    zeilen += ["", "CHANCEN"] + [f"- {p['titel']}: {p['einfach']}" for p in b.get("chancen", [])[:3]]
    zeilen += ["", "BITCOIN", (b.get("bitcoin") or {}).get("einfach", "")]
    if link:
        zeilen += ["", f"Ganzer Bericht: {link}"]
    zeilen += ["", HINWEIS]
    return "\n".join(zeilen)


# ---------- Dateien schreiben ----------
def seite_schreiben(site: Path, tage_ordner: Path, tag: dict) -> Path:
    """Schreibt die Tagesseite, erneuert index.html mit Archiv und das Lagebild."""
    (site / "berichte").mkdir(parents=True, exist_ok=True)
    archiv = []
    for p in sorted(tage_ordner.glob("*.json"), reverse=True):
        try:
            t = json.loads(p.read_text(encoding="utf-8"))
            archiv.append({"datum": t["datum"], "schlagzeile": t["bericht"].get("schlagzeile", "")})
        except Exception:  # noqa: BLE001
            continue
    tagesseite = site / "berichte" / f"{tag['datum']}.html"
    tagesseite.write_text(webseite(tag), encoding="utf-8")
    (site / "index.html").write_text(webseite(tag, archiv, ist_index=True), encoding="utf-8")
    (site / ".nojekyll").write_text("", encoding="utf-8")
    (site / "grundlagen.html").write_text(grundlagen_seite(), encoding="utf-8")
    if tag.get("lagebild"):
        lagebild_schreiben(site, tag["lagebild"])
    return tagesseite
