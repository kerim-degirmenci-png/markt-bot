"""KI-Einordnung mit Claude.

Schritt 1 (Vorsortierung, günstiges Modell): liest alle Meldungen, bewertet Relevanz, Richtung (Risiko/Chance)
und schreibt je Meldung einen deutschen Kurzsatz.
Schritt 2 (Bericht): schreibt aus Daten, Regel-Signalen und den wichtigsten Meldungen den Tagesbericht
in einfacher Sprache, mit Quellenangaben.

Fällt die KI aus (kein Guthaben, Netzwerk, ...), erstellt `regel_bericht` einen Bericht nur aus Zahlen und Regeln.
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import anthropic
from pydantic import BaseModel

log = logging.getLogger(__name__)

# US-Dollar je 1 Mio. Tokens (Eingabe, Ausgabe), Stand 11/2026. Nur für die Kostenübersicht.
PREISE = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


# ---------- Antwort-Formate ----------
class Einordnung(BaseModel):
    id: str
    relevanz: int
    richtung: Literal["risiko", "chance", "neutral"]
    betrifft: list[str]
    kurz: str


class Vorsortierung(BaseModel):
    meldungen: list[Einordnung]


class Punkt(BaseModel):
    titel: str
    einfach: str
    details: str
    dagegen: str
    betrifft: list[str]
    staerke: Literal["hoch", "mittel", "niedrig"]
    quellen: list[str]


class Abschnitt(BaseModel):
    einfach: str
    details: str
    quellen: list[str]


class WatchlistZeile(BaseModel):
    ticker: str
    ampel: Literal["gruen", "gelb", "rot"]
    satz: str


class Bericht(BaseModel):
    schlagzeile: str
    stimmung: Literal["sehr negativ", "negativ", "neutral", "positiv", "sehr positiv"]
    kurzfassung: list[str]
    neu_seit_gestern: list[str]
    risiken: list[Punkt]
    chancen: list[Punkt]
    bitcoin: Abschnitt
    maerkte: Abschnitt
    politik: list[Punkt]
    gurus: list[Punkt]
    unternehmen: list[Punkt]
    watchlist: list[WatchlistZeile]
    heute_beachten: list[str]
    datenluecken: list[str]


def _schema(model: type[BaseModel]) -> dict:
    """Pydantic-Schema für Structured Outputs: jedes Objekt ohne Zusatzfelder."""
    s = model.model_json_schema()

    def streng(knoten):
        if isinstance(knoten, dict):
            if knoten.get("type") == "object" or "properties" in knoten:
                knoten["additionalProperties"] = False
            for v in knoten.values():
                streng(v)
        elif isinstance(knoten, list):
            for v in knoten:
                streng(v)
    streng(s)
    return s


class KiFehler(RuntimeError):
    pass


def _aufruf(client: anthropic.Anthropic, modell: str, system: str, inhalt: str, model: type[BaseModel],
            denktiefe: str, max_tokens: int, kosten: list[dict], schritt: str) -> BaseModel:
    with client.messages.stream(
        model=modell,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": inhalt}],
        output_config={"effort": denktiefe, "format": {"type": "json_schema", "schema": _schema(model)}},
    ) as stream:
        antwort = stream.get_final_message()

    u = antwort.usage
    ein = (u.input_tokens or 0) + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
    preis_ein, preis_aus = PREISE.get(modell, (0, 0))
    kosten.append({
        "schritt": schritt, "modell": modell, "eingabe_tokens": ein, "ausgabe_tokens": u.output_tokens,
        "kosten_usd": round(ein / 1e6 * preis_ein + u.output_tokens / 1e6 * preis_aus, 5),
    })
    if antwort.stop_reason == "refusal":
        raise KiFehler(f"{schritt}: Anfrage abgelehnt")
    if antwort.stop_reason == "max_tokens":
        raise KiFehler(f"{schritt}: Antwort zu lang abgeschnitten")
    text = next((b.text for b in antwort.content if b.type == "text"), "")
    return model.model_validate_json(text)


# ---------- Schritt 1: Vorsortierung ----------
SYSTEM_VORSORTIERUNG = """Du sortierst Finanz- und Wirtschaftsmeldungen für einen privaten Anleger vor.
Sein Schwerpunkt: Bitcoin und Krypto, die größten Unternehmen der Welt, Makro (Zinsen, Inflation, Dollar,
Rohstoffe), Politik mit Marktwirkung (z. B. Trump, Zölle, Regulierung), Notenbanken und Aussagen großer Investoren.

Bewerte jede Meldung:
- relevanz 1-5: 5 = kann Märkte oder Bitcoin heute spürbar bewegen; 3 = für das Gesamtbild nützlich;
  1 = Klatsch, Werbung, Verbrauchertipps, Sport, reine Wiederholung.
- richtung: "risiko", "chance" oder "neutral" aus Sicht eines Anlegers.
- betrifft: betroffene Werte oder Bereiche, kurz (z. B. "Bitcoin", "NVDA", "Öl", "Anleihen", "DAX").
- kurz: ein einfacher deutscher Satz, was passiert ist. Keine Zahlen erfinden, nur was in der Meldung steht.

Gib nur Meldungen mit relevanz >= {min_relevanz} zurück. Die id übernimmst du unverändert."""


def vorsortieren(client, meldungen: list[dict], cfg: dict, kosten: list[dict]) -> tuple[list[dict], list[str]]:
    paket = cfg.get("meldungen_pro_paket", 60)
    min_rel = cfg.get("min_relevanz", 3)
    system = SYSTEM_VORSORTIERUNG.replace("{min_relevanz}", str(min_rel))
    pakete = [meldungen[i:i + paket] for i in range(0, len(meldungen), paket)]
    fehler: list[str] = []

    def ein_paket(p):
        zeilen = [f"[{m['id']}] ({m['quelle']}) {m['titel']} — {m['text'][:350]}" for m in p]
        return _aufruf(client, cfg["modell_vorsortierung"], system, "\n".join(zeilen), Vorsortierung,
                       "low", 16000, kosten, "Vorsortierung")

    nach_id = {m["id"]: m for m in meldungen}
    ausgewaehlt: list[dict] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for p, fut in zip(pakete, [pool.submit(ein_paket, p) for p in pakete]):
            try:
                for e in fut.result().meldungen:
                    m = nach_id.get(e.id)
                    if m and e.relevanz >= min_rel:
                        ausgewaehlt.append({**m, "relevanz": e.relevanz, "richtung": e.richtung,
                                            "betrifft": sorted(set(m.get("betrifft", [])) | set(e.betrifft)), "kurz": e.kurz})
            except Exception as ex:  # noqa: BLE001
                fehler.append(f"Vorsortierung eines Pakets fehlgeschlagen: {ex}")
                # Ohne Bewertung: Meldungen aus Politik/Notenbank/Krypto trotzdem mitnehmen
                for m in p:
                    if m["gruppe"] in ("politik", "notenbank", "krypto"):
                        ausgewaehlt.append({**m, "relevanz": 3, "richtung": "neutral", "kurz": m["titel"]})
    ausgewaehlt.sort(key=lambda m: (m["relevanz"], m.get("zeit") or ""), reverse=True)
    return ausgewaehlt, fehler


# ---------- Schritt 2: Tagesbericht ----------
SYSTEM_BERICHT = """Du bist ein nüchterner, erfahrener Markt-Analyst. Du schreibst den täglichen Morgenbericht für einen
privaten Anleger, der Anfänger ist. Sein Schwerpunkt: Bitcoin, die größten Unternehmen der Welt und Chancen aus allen
Richtungen. Er will Risiken früh sehen.

Du bekommst: Marktdaten, Krypto-Daten, Kennzahlen der Watchlist, regelbasierte Signale, offizielle Pflichtmeldungen
(SEC), Depotänderungen großer Investoren und vorsortierte Nachrichten mit ID. Dazu seine Prüfkriterien.

Regeln:
- Nutze ausschließlich die gelieferten Daten. Erfinde keine Zahlen, Kurse, Zitate oder Ereignisse. Fehlt etwas,
  nenne es in "datenluecken".
- Sprache: Deutsch, einfach und klar. Kurze Sätze. Fachwörter beim ersten Auftreten kurz erklären
  (z. B. "RSI (zeigt, ob ein Kurs zu schnell gestiegen ist)"). Zahlen im deutschen Format (1.234,5).
- Konkret statt vage: Jeder Punkt nennt die passenden Fakten aus den Daten (Kurs, Veränderung in Prozent,
  Datum, Betrag, Quartalszahl, Name). "Bitcoin fiel in 7 Tagen um 8,2 % auf 74.300 €" statt "Bitcoin fiel deutlich".
- Umfang: Der Morgenbericht soll in etwa 5 Minuten lesbar sein. "einfach" = 2-3 Sätze mit Zahlen,
  "details" = 3-5 Sätze Hintergrund und Einordnung.
- "einfach" = 1-2 Sätze für die Morgenmail. "details" = ausführliche Einordnung für die Webseite (3-8 Sätze):
  was ist passiert, warum ist es wichtig, wie hängt es mit anderem zusammen, was ist unsicher.
- Trenne Fakten von Meinungen. Bei Aussagen von Politikern (z. B. Trump-Posts) und Investoren: was wurde gesagt,
  welche Wirkung auf Märkte ist möglich, wie verlässlich ist das bisher gewesen.
- Risiken: die wichtigsten 3-6, die stärksten zuerst. Chancen: 2-5, jede mit "dagegen" (was spricht dagegen).
  Eine Chance braucht mindestens zwei zusammenpassende Hinweise (siehe Prüfkriterien C).
- "quellen" enthält die IDs der Meldungen, auf die du dich stützt (nur IDs aus den Daten). Für reine
  Zahlen aus den Marktdaten darf die Liste leer sein.
- politik: Politik und Notenbanken mit Marktwirkung. gurus: Aussagen und Depotänderungen großer Investoren.
  unternehmen: Quartalszahlen, Pflichtmeldungen, wichtige Firmennachrichten. Leere Listen sind erlaubt.
- watchlist: eine Zeile je Aktie der Watchlist, Ampel gruen/gelb/rot nach den Prüfkriterien, ein Satz Begründung.
- kurzfassung: 3-6 Sätze, das Wichtigste des Tages, verständlich für jemanden ohne Vorwissen.
- Du bekommst das bisherige LAGEBILD (dein Gedächtnis der letzten Wochen: laufende Themen mit "seit", Profile, Termine).
  Die Meldungen sind nur NEUE Meldungen seit dem letzten Bericht. Ordne sie in das Lagebild ein: Ist es ein neues
  Thema, verschärft oder entspannt sich ein laufendes? Nenne bei laufenden Themen, seit wann sie bestehen.
  Wiederhole nichts als Neuigkeit, was schon im Lagebild steht und sich nicht verändert hat.
- neu_seit_gestern: 2-5 kurze Sätze, was sich seit dem letzten Bericht konkret verändert hat.
- heute_beachten: höchstens 3 konkrete Punkte (z. B. Termine, Schwellen, die man im Blick behalten sollte).
- Das ist Analyse, keine Anlageberatung. Keine Kauf- oder Verkaufsaufforderungen."""


def _kompakt(daten: dict, meldungen: list[dict], max_meldungen: int, lagebild: dict | None = None) -> str:
    aktien_felder = ["ticker", "name", "kurs", "waehrung", "tag_pct", "monat_pct", "jahr_pct", "rsi14",
                     "abstand_52w_hoch_pct", "volumen_vs_50t", "kgv", "kgv_erwartet", "umsatzwachstum",
                     "gewinnwachstum", "operative_marge", "nettomarge", "cashflow_zu_gewinn", "free_cashflow",
                     "debt_to_equity", "insider_anteil", "marktkapitalisierung"]
    paket = {
        "datum": daten["datum"],
        "maerkte": daten.get("maerkte"),
        "krypto": daten.get("krypto"),
        "bitcoin_kurssignale": daten.get("bitcoin_kurse"),
        "watchlist": [{k: a.get(k) for k in aktien_felder} for a in daten.get("aktien", [])],
        "regel_signale": daten.get("signale"),
        "sec_pflichtmeldungen": daten.get("sec_meldungen"),
        "investoren_depots": [
            {k: g[k] for k in ("investor", "eingereicht", "stichtag", "neu", "groesste_positionen", "aenderungen")}
            for g in daten.get("gurus", [])
        ],
        "meldungen": [
            {"id": m["id"], "quelle": m["quelle"], "zeit": m.get("zeit"), "relevanz": m.get("relevanz"),
             "richtung": m.get("richtung"), "titel": m["titel"], "kurz": m.get("kurz"), "text": m["text"][:400]}
            for m in meldungen[:max_meldungen]
        ],
        "fehlende_quellen": daten.get("fehler", [])[:30],
    }
    if daten.get("geschaeftszahlen"):
        paket["geschaeftszahlen_sec"] = daten["geschaeftszahlen"]
    if lagebild is not None:
        paket = {"LAGEBILD": lagebild, **paket}
    return json.dumps(paket, ensure_ascii=False, default=str)


def bericht_erstellen(daten: dict, cfg: dict, kriterien: str, kosten: list[dict],
                      lagebild: dict | None = None) -> tuple[dict, list[dict], list[str]]:
    """Gibt (Bericht, ausgewählte Meldungen, Fehler) zurück. Wirft KiFehler, wenn gar nichts geht."""
    client = anthropic.Anthropic()  # Schlüssel aus ANTHROPIC_API_KEY
    ausgewaehlt, fehler = vorsortieren(client, daten.get("meldungen", []), cfg, kosten)
    inhalt = (f"PRÜFKRITERIEN:\n{kriterien}\n\nDATEN:\n"
              f"{_kompakt(daten, ausgewaehlt, cfg.get('max_meldungen_bericht', 80), lagebild or {'hinweis': 'noch kein Lagebild vorhanden'})}")
    bericht = _aufruf(client, cfg["modell_bericht"], SYSTEM_BERICHT, inhalt, Bericht,
                      cfg.get("denktiefe_bericht", "medium"), 48000, kosten, "Bericht")
    erlaubt = {m["id"] for m in ausgewaehlt}
    b = bericht.model_dump()
    # Quellen-IDs prüfen: nur echte IDs behalten (keine erfundenen Verweise)
    for teil in ("risiken", "chancen", "politik", "gurus", "unternehmen"):
        for p in b[teil]:
            p["quellen"] = [q for q in p["quellen"] if q in erlaubt]
    for teil in ("bitcoin", "maerkte"):
        b[teil]["quellen"] = [q for q in b[teil]["quellen"] if q in erlaubt]
    return b, ausgewaehlt, fehler


# ---------- Rückfall ohne KI ----------
def regel_bericht(daten: dict) -> dict:
    """Bericht nur aus Zahlen und Regeln, wenn Claude nicht erreichbar ist."""
    def punkt(s):
        return {"titel": f"{s['bereich']}: {s['titel']}", "einfach": s["text"], "details": s["text"],
                "dagegen": s.get("dagegen", ""), "betrifft": [s["bereich"]], "staerke": s["staerke"], "quellen": []}

    signale = daten.get("signale", [])
    risiken = [punkt(s) for s in signale if s["art"] == "risiko"][:8]
    chancen = [punkt(s) for s in signale if s["art"] == "chance"][:6]
    k = daten.get("krypto", {})
    btc = next((c for c in k.get("coins", []) if c.get("id") == "bitcoin"), {})
    ag = k.get("angst_gier") or {}

    def z(x, st=1):
        return "–" if x is None else f"{x:,.{st}f}".replace(",", "X").replace(".", ",").replace("X", ".")

    btc_text = (f"Bitcoin steht bei {z(btc.get('preis_eur'), 0)} € ({z(btc.get('aenderung_24h_pct'))} % in 24 Stunden, "
                f"{z(btc.get('aenderung_7d_pct'))} % in 7 Tagen). Fear & Greed: {ag.get('wert', '–')} ({ag.get('stimmung', '–')}). "
                f"Bitcoin-Dominanz: {z(k.get('bitcoin_dominanz_pct'))} %.")
    return {
        "schlagzeile": "Tagesbericht ohne KI-Einordnung (nur Zahlen und Regeln)",
        "stimmung": "neutral",
        "kurzfassung": [btc_text] + [f"{s['bereich']}: {s['titel']}." for s in signale[:4]],
        "neu_seit_gestern": [],
        "risiken": risiken,
        "chancen": chancen,
        "bitcoin": {"einfach": btc_text, "details": btc_text, "quellen": []},
        "maerkte": {"einfach": "Siehe Markttabelle.", "details": "Die KI-Einordnung fehlt heute. Die Zahlen stehen in der Tabelle.", "quellen": []},
        "politik": [], "gurus": [], "unternehmen": [],
        "watchlist": [],
        "heute_beachten": [],
        "datenluecken": ["KI-Einordnung fehlt heute (siehe Hinweis oben)."],
    }


# ---------- Gedächtnis: Lagebild ----------
class Thema(BaseModel):
    name: str
    seit: str
    status: Literal["neu", "wächst", "stabil", "schwächt ab", "erledigt"]
    zusammenfassung: str
    bedeutung: str
    beobachten: str
    betrifft: list[str]
    letzte_aenderung: str


class Profil(BaseModel):
    wert: str
    trend: str
    geschichte: str
    risiken: str
    chancen: str


class Termin(BaseModel):
    datum: str
    was: str


class Lagebild(BaseModel):
    grosswetterlage: str
    themen: list[Thema]
    profile: list[Profil]
    termine: list[Termin]
    lernnotizen: list[str]


LAGEBILD_REGELN = """Das LAGEBILD ist das Gedächtnis eines täglichen Markt-Analyse-Systems für einen privaten Anleger
(Schwerpunkt Bitcoin, größte Unternehmen der Welt, Chancen aus allen Richtungen; Anfänger, einfache Sprache, Deutsch).

Felder:
- grosswetterlage: 6-12 Sätze. Wo stehen Konjunktur, Zinsen, Inflation, Aktienmärkte, Bitcoin, Rohstoffe, Politik?
  Wie ist es dazu gekommen (Entwicklung der letzten Wochen)?
- themen: die laufenden Themen mit Marktwirkung (8-15 Stück), z. B. Notenbank-Kurs, Konflikte, Regulierung,
  Branchentrends, Unternehmensskandale, Trump-Politik. seit = Datum JJJJ-MM-TT, ab dem das Thema läuft (so genau
  wie aus den Daten ableitbar). letzte_aenderung = Datum der letzten neuen Entwicklung. status: neu | wächst |
  stabil | schwächt ab | erledigt. beobachten = woran man merkt, dass es kippt.
- profile: je ein Profil für "Bitcoin" und für jede Aktie der Watchlist (wert = Ticker). trend = 1 Satz zur
  Kursentwicklung. geschichte = 2-4 Sätze: was treibt die Firma gerade (Geschäftszahlen, Nachrichten).
  risiken / chancen = je 1-2 Sätze.
- termine: bekannte kommende Termine (Notenbank-Sitzungen, Quartalszahlen, Wahlen) mit Datum JJJJ-MM-TT.
- lernnotizen: höchstens 10 Erfahrungen, die beim Einordnen helfen (z. B. "Trump-Posts zu Krypto bewegten den
  Bitcoin-Kurs zuletzt kaum", "Markt reagiert stark auf Fed-Reden von X"). Nur aus den Daten belegbar.

Regeln: Nur gelieferte Daten verwenden, nichts erfinden. Zahlen im deutschen Format. Kompakt bleiben."""

SYSTEM_START = LAGEBILD_REGELN + """

AUFGABE: Erstelle das erste LAGEBILD. Du bekommst Nachrichten der letzten 30 Tage (vorsortiert), ein Jahr
Kursdaten (als Kennzahlen), offizielle Geschäftszahlen der letzten Quartale und Jahre (SEC, Kalenderquartale),
Pflichtmeldungen, Depots großer Investoren und die Prüfkriterien des Anlegers. Verschaffe dir einen gründlichen
Überblick über den ganzen Monat und halte fest, was man wissen muss, um ab morgen jeden Tag nur neue Meldungen
richtig einzuordnen."""

SYSTEM_LERNEN = LAGEBILD_REGELN + """

AUFGABE: Schreibe das LAGEBILD fort. Du bekommst das bisherige Lagebild, den heutigen Tagesbericht und die
heutigen Daten. Übernimm alles, was weiter gilt. Aktualisiere Themen (status, letzte_aenderung, zusammenfassung),
nimm neue Themen auf (seit = heute oder das Datum aus den Meldungen), setze Themen ohne neue Entwicklung seit
etwa 14 Tagen auf "erledigt". Passe Profile an, wenn sich etwas geändert hat. Ergänze lernnotizen nur, wenn
der heutige Tag etwas Neues gezeigt hat. Heute ist {heute}."""


def startanalyse(daten: dict, cfg: dict, kriterien: str, kosten: list[dict]) -> tuple[dict, list[dict], list[str]]:
    """Erstes Lagebild aus 30 Tagen. Gibt (Lagebild, ausgewählte Meldungen, Fehler) zurück."""
    client = anthropic.Anthropic()
    ausgewaehlt, fehler = vorsortieren(client, daten.get("meldungen", []), cfg, kosten)
    inhalt = (f"PRÜFKRITERIEN:\n{kriterien}\n\nDATEN:\n"
              f"{_kompakt(daten, ausgewaehlt, cfg.get('max_meldungen_start', 300))}")
    lb = _aufruf(client, cfg.get("modell_startanalyse", "claude-opus-5-5"), SYSTEM_START, inhalt, Lagebild,
                 cfg.get("denktiefe_startanalyse", "high"), 64000, kosten, "Startanalyse")
    return lb.model_dump(), ausgewaehlt, fehler


def lagebild_fortschreiben(lagebild: dict, tag: dict, cfg: dict, kosten: list[dict], heute: str) -> dict:
    """Tägliches Dazulernen: altes Lagebild + heutiger Bericht -> neues Lagebild."""
    d = tag["daten"]
    paket = {
        "BISHERIGES_LAGEBILD": lagebild,
        "HEUTIGER_BERICHT": tag["bericht"],
        "heutige_meldungen": [{"zeit": m.get("zeit"), "quelle": m["quelle"], "kurz": m.get("kurz") or m["titel"],
                               "richtung": m.get("richtung"), "relevanz": m.get("relevanz")}
                              for m in tag.get("ausgewaehlt", [])[:60]],
        "maerkte": d.get("maerkte"), "krypto": d.get("krypto"), "bitcoin_kurse": d.get("bitcoin_kurse"),
        "sec_pflichtmeldungen": d.get("sec_meldungen"),
        "watchlist_kurse": [{k: a.get(k) for k in ("ticker", "kurs", "tag_pct", "monat_pct", "rsi14", "abstand_52w_hoch_pct")}
                            for a in d.get("aktien", [])],
    }
    lb = _aufruf(anthropic.Anthropic(), cfg.get("modell_lernen", cfg["modell_bericht"]),
                 SYSTEM_LERNEN.replace("{heute}", heute), json.dumps(paket, ensure_ascii=False, default=str),
                 Lagebild, cfg.get("denktiefe_lernen", "medium"), 48000, kosten, "Lagebild")
    return lb.model_dump()
