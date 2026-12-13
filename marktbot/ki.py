"""KI-Einordnung: kostenlos über FreeLLMAPI (Standard) oder mit Claude.

Schritt 1 (Vorsortierung, günstiges Modell): liest alle Meldungen, bewertet Relevanz, Richtung (Risiko/Chance)
und schreibt je Meldung einen deutschen Kurzsatz.
Schritt 2 (Bericht): schreibt aus Daten, Regel-Signalen und den wichtigsten Meldungen den Tagesbericht
in einfacher Sprache, mit Quellenangaben.

Fällt die KI aus (kein Guthaben, Netzwerk, ...), erstellt `regel_bericht` einen Bericht nur aus Zahlen und Regeln.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import anthropic
from pydantic import BaseModel, ValidationError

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
    warum: str
    dagegen: str
    verbunden_mit: list[str]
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


# ---------- Anbieter: kostenlos (FreeLLMAPI) oder Claude ----------
class FreiKI:
    """Verbindung zu FreeLLMAPI (OpenAI-kompatibel). klug = Modell für Bericht & Co., schnell = für die Vorsortierung."""

    def __init__(self, openai_client, klug: str = "auto:smart", schnell: str = "auto:fast"):
        self.openai, self.klug, self.schnell = openai_client, klug, schnell


def verfuegbar(cfg: dict) -> tuple[bool, str]:
    """Ist der gewählte KI-Anbieter eingerichtet? (ok, Grund falls nicht)"""
    if cfg.get("anbieter", "frei") == "claude":
        return (True, "") if os.getenv("ANTHROPIC_API_KEY") else (False, "Kein ANTHROPIC_API_KEY eingerichtet.")
    if os.getenv("FREI_BASIS_URL") and os.getenv("FREI_SCHLUESSEL"):
        return True, ""
    return False, "Kostenlose KI nicht erreichbar: FREI_BASIS_URL/FREI_SCHLUESSEL fehlen (FreeLLMAPI nicht gestartet)."


def neuer_client(cfg: dict):
    if cfg.get("anbieter", "frei") == "claude":
        return anthropic.Anthropic()  # Schlüssel aus ANTHROPIC_API_KEY
    import openai
    oc = openai.OpenAI(base_url=os.environ["FREI_BASIS_URL"], api_key=os.environ["FREI_SCHLUESSEL"],
                       timeout=600, max_retries=2)
    return FreiKI(oc, cfg.get("frei_modell_klug", "auto:smart"), cfg.get("frei_modell_schnell", "auto:fast"))


# ---------- Claude über das Abo (Claude Code mit CLAUDE_CODE_OAUTH_TOKEN, kein API-Guthaben) ----------
ABO_PRUEFUNG = ("\n\nGEGENPRÜFUNG VOR DER ABGABE: Prüfe jede Zahl, jedes Datum, jeden Namen und jede Quellen-ID "
                "gegen DATEN. Was dort nicht belegt ist, streichst du oder lässt das Feld leer. Nichts erfinden.")


def abo_verfuegbar(cfg: dict) -> bool:
    """Soll und kann Claude über das Abo schreiben? Sonst schreibt die kostenlose KI."""
    return (cfg.get("schreiber", "frei") == "claude-abo" and bool(os.getenv("CLAUDE_CODE_OAUTH_TOKEN"))
            and shutil.which("claude") is not None)


def _aufruf_abo(cfg: dict, system: str, inhalt: str, model: type[BaseModel], schritt: str,
                kosten: list[dict], ausfuehren=None) -> BaseModel:
    """Ein Aufruf über Claude Code im Druckmodus: eigene Systemanweisung, keine Werkzeuge, Antwort nach Schema."""
    modell = cfg.get("abo_modell", "sonnet")
    befehl = [shutil.which("claude") or "claude", "-p", "--model", modell, "--output-format", "json",
              "--json-schema", json.dumps(_schema(model), ensure_ascii=False), "--system-prompt", system + ABO_PRUEFUNG,
              "--tools", "", "--strict-mcp-config", "--no-session-persistence", "--max-turns", "3"]
    try:
        # API-Schlüssel ausblenden: sonst würde Claude Code ihn vor dem Abo nehmen und Guthaben verbrauchen
        umgebung = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        r = (ausfuehren or subprocess.run)(befehl, input=inhalt, capture_output=True, text=True, encoding="utf-8",
                                           timeout=cfg.get("abo_zeitlimit_s", 900), env=umgebung)
    except subprocess.TimeoutExpired:
        raise KiFehler(f"{schritt}: Claude (Abo) hat nicht rechtzeitig geantwortet") from None
    except OSError as ex:
        raise KiFehler(f"{schritt}: Claude Code ließ sich nicht starten ({ex.__class__.__name__})") from None
    try:
        antwort = json.loads(r.stdout)
    except (json.JSONDecodeError, TypeError):
        raise KiFehler(f"{schritt}: Claude (Abo) lieferte keine lesbare Antwort (Code {r.returncode})") from None
    u = antwort.get("usage") or {}
    kosten.append({"schritt": schritt, "modell": f"abo:{modell}",
                   "eingabe_tokens": sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                                                       "cache_read_input_tokens")),
                   "ausgabe_tokens": int(u.get("output_tokens") or 0), "kosten_usd": 0.0})
    if antwort.get("is_error") or r.returncode:
        raise KiFehler(f"{schritt}: Claude (Abo) meldet: {str(antwort.get('result') or antwort.get('subtype'))[:200]}")
    ergebnis = antwort.get("structured_output")
    try:
        if ergebnis is None:
            return model.model_validate_json(_json_text(str(antwort.get("result") or "")))
        return model.model_validate(ergebnis)
    except ValidationError as ex:
        raise KiFehler(f"{schritt}: Claude (Abo) lieferte kein gültiges Format ({ex.error_count()} Fehler)") from None


def _schreiben(cfg: dict, system: str, inhalt: str, model: type[BaseModel], schritt: str,
               kosten: list[dict], fehler: list[str] | None, frei_weg):
    """Erst Claude über das Abo; klappt das nicht (Kontingent voll, kein Token, Fehler), schreibt die kostenlose KI."""
    if abo_verfuegbar(cfg):
        try:
            return _aufruf_abo(cfg, system, inhalt, model, schritt, kosten)
        except KiFehler as ex:
            log.warning("%s – die kostenlose KI übernimmt", ex)
            if fehler is not None:
                fehler.append(f"{ex}. Die kostenlose KI hat diesen Teil geschrieben.")
    return frei_weg()


def _json_text(text: str) -> str:
    """JSON aus einer Antwort holen, auch wenn ein freies Modell es in ```json-Zäune oder Text einpackt."""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        return m.group(1)
    start, ende = text.find("{"), text.rfind("}")
    return text[start:ende + 1] if start != -1 and ende > start else text


def _aufruf_frei(client: FreiKI, system: str, inhalt: str, model: type[BaseModel], max_tokens: int,
                 kosten: list[dict], schritt: str) -> BaseModel:
    modell = client.schnell if schritt.startswith("Vorsortierung") else client.klug
    letzter = None
    for versuch in (1, 2):  # freie Modelle halten das Format nicht immer ein: einmal wiederholen
        roh = client.openai.chat.completions.with_raw_response.create(
            model=modell, max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": inhalt}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": model.__name__, "schema": _schema(model), "strict": True}},
        )
        antwort = roh.parse()
        genutzt = roh.headers.get("x-routed-via") or modell
        u = antwort.usage
        kosten.append({"schritt": schritt, "modell": f"frei:{genutzt}", "eingabe_tokens": getattr(u, "prompt_tokens", 0) or 0,
                       "ausgabe_tokens": getattr(u, "completion_tokens", 0) or 0, "kosten_usd": 0.0})
        wahl = antwort.choices[0]
        if wahl.finish_reason == "length":
            letzter = KiFehler(f"{schritt}: Antwort von {genutzt} abgeschnitten")
        else:
            try:
                return model.model_validate_json(_json_text(wahl.message.content or ""))
            except ValidationError as ex:
                letzter = KiFehler(f"{schritt}: {genutzt} lieferte kein gültiges Format ({ex.error_count()} Fehler)")
        log.warning("%s (Versuch %d)", letzter, versuch)
    raise letzter


def _aufruf(client: anthropic.Anthropic, modell: str, system: str, inhalt: str, model: type[BaseModel],
            denktiefe: str, max_tokens: int, kosten: list[dict], schritt: str) -> BaseModel:
    if isinstance(client, FreiKI):
        return _aufruf_frei(client, system, inhalt, model, max_tokens, kosten, schritt)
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
    with ThreadPoolExecutor(max_workers=2 if isinstance(client, FreiKI) else 6) as pool:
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
- Felder je Punkt:
  "einfach" = 2-3 Sätze mit Zahlen für die Morgenmail (der Bericht soll in etwa 5 Minuten lesbar sein).
  "details" = 3-6 Sätze für die Webseite: was ist genau passiert, welche Zahlen, was ist unsicher.
  "warum" = die Ursache-Wirkungs-Kette, wie ein guter Lehrer sie einem Anfänger erklärt, 4-7 Sätze:
    der wirtschaftliche Mechanismus Schritt für Schritt (z. B. höhere Leitzinsen -> Kredite teurer ->
    Firmen investieren weniger, Verbraucher kaufen weniger -> künftige Gewinne sind heute weniger wert, weil
    sichere Anleihen mehr Zins bringen -> Aktien mit Gewinnen weit in der Zukunft, z. B. Tech, fallen stärker;
    Bitcoin bringt keine Zinsen und verliert gegenüber Anleihen an Reiz). Ende mit einem Satz: "Für dich als
    Anleger heißt das: ...". Erkläre Mechanismen allgemein gültig; Zahlen nur aus den Daten.
  "verbunden_mit" = Titel ANDERER Punkte dieses Berichts (wörtlich), die mit diesem Punkt zusammenhängen.
    Leere Liste nur, wenn es wirklich keinen Zusammenhang gibt.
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
    client = neuer_client(cfg)
    ausgewaehlt, fehler = vorsortieren(client, daten.get("meldungen", []), cfg, kosten)
    inhalt = (f"PRÜFKRITERIEN:\n{kriterien}\n\nDATEN:\n"
              f"{_kompakt(daten, ausgewaehlt, cfg.get('max_meldungen_bericht', 80), lagebild or {'hinweis': 'noch kein Lagebild vorhanden'})}")
    def frei_weg():
        nonlocal inhalt
        try:
            bericht = _aufruf(client, cfg["modell_bericht"], SYSTEM_BERICHT, inhalt, Bericht,
                              cfg.get("denktiefe_bericht", "medium"), cfg.get("max_ausgabe_bericht", 24000), kosten, "Bericht")
        except Exception as ex:  # noqa: BLE001 - Kostendeckel erreicht oder Modell nicht erreichbar
            reserve = cfg.get("modell_reserve")
            if not isinstance(client, FreiKI) and (not reserve or reserve == cfg["modell_bericht"]):
                raise
            log.warning("Bericht mit %s fehlgeschlagen (%s), Reserve %s übernimmt", cfg["modell_bericht"], ex, reserve)
            fehler.append(f"Hauptmodell fehlgeschlagen ({ex}); Reserve-Modell {reserve} hat den Bericht geschrieben.")
            if isinstance(client, FreiKI):  # zweiter Versuch mit halb so vielen Meldungen (kleineres Paket)
                inhalt = (f"PRÜFKRITERIEN:\n{kriterien}\n\nDATEN:\n"
                          f"{_kompakt(daten, ausgewaehlt, cfg.get('max_meldungen_bericht', 80) // 2, lagebild or {})}")
            bericht = _aufruf(client, reserve, SYSTEM_BERICHT, inhalt, Bericht, "medium", 32000, kosten, "Bericht (Reserve)")
        return bericht

    bericht = _schreiben(cfg, SYSTEM_BERICHT, inhalt, Bericht, "Bericht", kosten, fehler, frei_weg)
    erlaubt = {m["id"] for m in ausgewaehlt}
    b = bericht.model_dump()
    # Quellen-IDs prüfen: nur echte IDs behalten (keine erfundenen Verweise)
    for teil in ("risiken", "chancen", "politik", "gurus", "unternehmen"):
        for p in b[teil]:
            p["quellen"] = [q for q in p["quellen"] if q in erlaubt]
    for teil in ("bitcoin", "maerkte"):
        b[teil]["quellen"] = [q for q in b[teil]["quellen"] if q in erlaubt]
    return b, ausgewaehlt, fehler


# ---------- Schritt 3: Was das auslöst (Folgen der Neuigkeiten) ----------
class Auswirkung(BaseModel):
    titel: str
    status: Literal["neu", "fortgeschrieben"]
    ausloeser: str
    was_sich_geaendert_hat: str
    kette: str
    alltag: str
    geldanlage: str
    beobachten: str
    wahrscheinlichkeit: Literal["wahrscheinlich", "möglich", "eher unwahrscheinlich"]


class Auswirkungen(BaseModel):
    punkte: list[Auswirkung]


SYSTEM_AUSWIRKUNGEN = """Du bist ein erfahrener Volkswirt und Markt-Analyst. Du erklärst einem privaten Anleger in Deutschland
(Anfänger, Schwerpunkt Bitcoin und große Unternehmen), was die NEUEN Ereignisse seit gestern auslösen können.
Politik und Wirtschaft hängen zusammen: Denke jede wichtige Neuigkeit bis zu ihren spürbaren Folgen durch.

Du bekommst: NEU_SEIT_GESTERN, die Punkte des heutigen Berichts, aktuelle Kennzahlen und BISHERIGE_AUSWIRKUNGEN
(was du an den Vortagen schon beschrieben hast).

Aufgabe: 0-4 Auswirkungen, die wichtigste zuerst.
- Nur Neuigkeiten mit echten, nicht offensichtlichen Folgen. Eine leere Liste ist richtig, wenn nichts Neues
  etwas auslöst. Nichts aufblähen, nichts erfinden.
- Hat eine Neuigkeit mit einer BISHERIGEN Auswirkung zu tun, schreibe diese fort: gleicher "titel" wörtlich,
  status "fortgeschrieben", und in "was_sich_geaendert_hat" 1 Satz, was sich gegenüber vorher geändert hat
  (z. B. "Tanker fahren wieder, der Ölpreis gibt nach"). Sonst status "neu" und "was_sich_geaendert_hat" leer.
- "titel": kurz und konkret, z. B. "Iran-Israel: Straße von Hormus in Gefahr".
- "ausloeser": die Neuigkeit in einem kurzen Satz.
- "kette": 3-5 kurze Sätze. Der Wirkungsweg Schritt für Schritt, jeder Schritt folgt aus dem vorherigen, mit
  konkreten Zahlen aus den Daten. Keine Allgemeinplätze wie "Höhere Zinsen machen Kredite teurer" ohne Bezug zum
  heutigen Ereignis. Unsicheres im Konjunktiv ("könnte"). Stelle dir die Frage: Was passiert als Nächstes, und dann?
- "alltag": 1-2 Sätze, was das für Menschen in Deutschland bedeuten kann (z. B. Sprit, Heizöl, Strom, Lebensmittel,
  Kreditzinsen, Baufinanzierung, Tagesgeld, Arbeitsplätze, Urlaub).
- "geldanlage": 1-2 Sätze, welche Anlagen eher profitieren und welche leiden (Bitcoin, Aktien der Watchlist
  mit Namen, Gold, Anleihen). Keine Kauf- oder Verkaufsempfehlung.
- "beobachten": 1 Satz mit einer konkreten Schwelle oder einem Termin, an dem man sieht, ob es eintritt.
- "wahrscheinlichkeit": wie wahrscheinlich die beschriebene Folge ist.
- Aktuelle Kurse, Daten und Ereignisse nur aus den gelieferten Daten. Allgemein bekannte, feste Strukturfakten
  (z. B. dass etwa ein Fünftel des weltweit gehandelten Öls durch die Straße von Hormus fährt) darfst du nennen,
  wenn du sie sicher weißt, immer mit "etwa".
- Deutsch, einfach, kurze Sätze, Zahlen im deutschen Format."""


def auswirkungen_inhalt(tag: dict, bisher: list[dict]) -> str:
    """Kleines Datenpaket für 'Was das auslöst' (deutlich kleiner als der ganze Bericht)."""
    b, d = tag["bericht"], tag.get("daten", {})
    punkte = [{"bereich": teil, "titel": p["titel"], "einfach": p["einfach"], "details": p.get("details", "")}
              for teil in ("risiken", "chancen", "politik", "unternehmen", "gurus") for p in b.get(teil, [])]
    maerkte = {n: {k: m.get(k) for k in ("kurs", "tag_pct", "woche_pct")} for n, m in (d.get("maerkte") or {}).items() if m}
    btc = next((c for c in (d.get("krypto") or {}).get("coins", []) if c.get("id") == "bitcoin"), {})
    return json.dumps({
        "datum": tag["datum"],
        "NEU_SEIT_GESTERN": b.get("neu_seit_gestern") or b.get("kurzfassung", []),
        "kurzfassung": b.get("kurzfassung", []),
        "berichtspunkte": punkte,
        "kennzahlen": {"maerkte": maerkte, "bitcoin": {k: btc.get(k) for k in ("preis_eur", "aenderung_24h_pct", "aenderung_7d_pct")}},
        "termine": (tag.get("lagebild") or {}).get("termine", []),
        "BISHERIGE_AUSWIRKUNGEN": [{k: a.get(k) for k in ("titel", "seit", "zuletzt", "kette", "alltag", "geldanlage")} for a in bisher],
    }, ensure_ascii=False, default=str)


def auswirkungen_erstellen(tag: dict, bisher: list[dict], cfg: dict, kosten: list[dict]) -> list[dict]:
    """Was die Neuigkeiten seit gestern auslösen: Wirkungsweg, Alltag in Deutschland, Geldanlage."""
    client = neuer_client(cfg)
    inhalt = auswirkungen_inhalt(tag, bisher)
    modell = cfg.get("modell_auswirkungen", cfg["modell_bericht"])
    def frei_weg():
        try:
            r = _aufruf(client, modell, SYSTEM_AUSWIRKUNGEN, inhalt, Auswirkungen,
                        cfg.get("denktiefe_auswirkungen", "medium"), cfg.get("max_ausgabe_auswirkungen", 8000), kosten, "Auswirkungen")
        except Exception as ex:  # noqa: BLE001
            reserve = cfg.get("modell_reserve")
            if not isinstance(client, FreiKI) and (not reserve or reserve == modell):
                raise
            log.warning("Auswirkungen mit %s fehlgeschlagen (%s), Reserve %s übernimmt", modell, ex, reserve)
            r = _aufruf(client, reserve, SYSTEM_AUSWIRKUNGEN, inhalt, Auswirkungen, "medium", 12000, kosten, "Auswirkungen (Reserve)")
        return r

    r = _schreiben(cfg, SYSTEM_AUSWIRKUNGEN, inhalt, Auswirkungen, "Auswirkungen", kosten, None, frei_weg)
    return [a.model_dump() for a in r.punkte[:4]]


# ---------- Rückfall ohne KI ----------
def regel_bericht(daten: dict) -> dict:
    """Bericht nur aus Zahlen und Regeln, wenn Claude nicht erreichbar ist."""
    def punkt(s):
        return {"titel": f"{s['bereich']}: {s['titel']}", "einfach": s["text"], "details": s["text"],
                "warum": "", "verbunden_mit": [], "dagegen": s.get("dagegen", ""), "betrifft": [s["bereich"]], "staerke": s["staerke"], "quellen": []}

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
    client = neuer_client(cfg)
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
    lb = _aufruf(neuer_client(cfg), cfg.get("modell_lernen", cfg["modell_bericht"]),
                 SYSTEM_LERNEN.replace("{heute}", heute), json.dumps(paket, ensure_ascii=False, default=str),
                 Lagebild, cfg.get("denktiefe_lernen", "medium"), 48000, kosten, "Lagebild")
    return lb.model_dump()
