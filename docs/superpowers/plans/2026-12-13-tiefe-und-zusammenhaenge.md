# Mehr Tiefe, Finanz-ABC und Zusammenhänge – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Tagesbericht erklärt Ursache-Wirkungs-Ketten, verknüpft Punkte untereinander, markiert Fachwörter mit festen Erklärungen und läuft mit Sonnet unter einem festen Kostendeckel.

**Architecture:** Das Pydantic-Schema `Bericht` in `marktbot/ki.py` bekommt neue Felder; ein neues Modul `marktbot/glossar.py` hält die festen Begriffe und markiert sie in HTML; `marktbot/bericht.py` rendert die neuen Felder; `marktbot/kosten.py` rechnet Kosten vorab mit der kostenlosen Token-Zählung.

**Tech Stack:** Python 3.12, anthropic SDK (`messages.stream`, `messages.count_tokens`), pydantic 2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-tiefe-und-zusammenhaenge-design.md`

## Global Constraints
- Tagesbericht: `claude-sonnet-5-5`, Denktiefe `medium`; Vorsortierung und Lagebild bleiben `claude-haiku-5-5`.
- Preise (USD je 1 Mio. Tokens): Haiku 0,10/0,50 · Sonnet 2/10 · Opus 4/20.
- Kostendeckel: schlechtester Fall eines Tageslaufs ≤ 0,50 USD.
- Mail bleibt bei ca. 5 Minuten Lesezeit; Aufklappen nur auf der Webseite.
- Deutsche Sprache und Zahlenformat; keine erfundenen Zahlen.

## Review Focus
- Alte Tages-JSONs ohne neue Felder (`warum`, `verbunden_mit`, `zusammenhaenge`) müssen weiter rendern.
- `verbunden_mit` verweist auf einen Titel, den es nicht gibt → kein Link, kein Absturz.
- Glossarwort innerhalb eines Links/HTML-Attributs darf nicht markiert werden; jedes Wort nur einmal je Absatz.
- Sonnet bricht mit `max_tokens` ab oder ist nicht erreichbar → Haiku-Reserve schreibt den Bericht.
- Kein API-Schlüssel → Kostenrechnung meldet das verständlich statt abzustürzen.

---

### Task 1: Neue Felder im KI-Bericht + Haiku-Reserve
**Files:** Modify `marktbot/ki.py`, `einstellungen.toml`; Test `tests/test_basis.py`
**Produces:** `Punkt.warum: str`, `Punkt.verbunden_mit: list[str]` (Titel anderer Punkte), `Kette(titel: str, schritte: list[str], bedeutung: str)`, `Bericht.zusammenhaenge: list[Kette]`; `bericht_erstellen` fällt bei `KiFehler`/API-Fehler auf `cfg["modell_reserve"]` zurück; Bericht-`max_tokens` aus `cfg["max_ausgabe_bericht"]` (Standard 24000).
- [ ] Test: `test_schema_hat_neue_felder` – `_schema(Bericht)` enthält `zusammenhaenge`, Punkt enthält `warum`, `verbunden_mit`.
- [ ] Test: `test_reserve_modell_bei_abbruch` – `_aufruf` gemonkeypatcht: erster Aufruf wirft `KiFehler`, zweiter liefert Bericht; Ergebnis vorhanden, zweiter Aufruf nutzte `modell_reserve`.
- [ ] Implementieren, Prompt um Regeln für `warum`/`verbunden_mit`/`zusammenhaenge` ergänzen, Widerspruch „einfach 1-2 vs. 2-3 Sätze“ beseitigen; `regel_bericht` liefert leere Felder.
- [ ] pytest grün.

### Task 2: Finanz-ABC
**Files:** Create `marktbot/glossar.py`; Test `tests/test_basis.py`
**Produces:** `BEGRIFFE: dict[str, dict]` (Schlüssel = Anzeigename; Felder `muster: list[str]`, `kurz: str`, `warum_wichtig: str`), `markieren(text_html: str, schon: set[str]) -> str`, `grundlagen_seite() -> str` (über `bericht._seite`).
- [ ] Tests: `test_glossar_markiert_einmal` (zwei Vorkommen „Leitzins“ → ein `<details class="begriff">`), `test_glossar_nicht_in_links`, `test_glossar_mindestens_40`.
- [ ] Implementieren (ca. 40 Begriffe, Regex mit Wortgrenzen, Text außerhalb von Tags).
- [ ] pytest grün.

### Task 3: Webseite und Mail
**Files:** Modify `marktbot/bericht.py`; Test `tests/test_basis.py`
**Consumes:** Task 1 Felder, Task 2 `markieren`, `grundlagen_seite`.
- [ ] Tests: `test_webseite_zeigt_warum_und_ketten`, `test_alte_tagesdatei_ohne_neue_felder`, `test_verbunden_mit_unbekannter_titel`, Mail enthält „Warum:“.
- [ ] Implementieren: aufklappbares „Warum ist das so?“, Chips „hängt zusammen mit“ (Anker-Links), Abschnitt „Wie alles zusammenhängt“ mit Schritt-Kästchen und Pfeilen, Nav-Link „Grundlagen“, `site/grundlagen.html` schreiben; Mail: ein Warum-Satz je Risiko, Ketten als „A → B → C“.
- [ ] pytest grün, Seite im Browser ansehen.

### Task 4: Kosten vorab und früherer Cloud-Start
**Files:** Create `marktbot/kosten.py`; Modify `run.py`, `marktbot/ablauf.py`, `einstellungen.toml`, `.github/workflows/taeglich.yml`
**Produces:** `schaetzen(cfg, daten, lagebild) -> dict` (Eingabe-Tokens gezählt, Ausgabe typisch/maximal, USD typisch/maximal); CLI `run.py --kosten`.
- [ ] Test: `test_zeitplan_frueher_start_wartet` (03:10 Uhr → wartet bis 07:30 und sendet), `test_kosten_rechnung` (Formel mit festen Token-Zahlen).
- [ ] Implementieren: `frueheste_erstellung = "03:00"`, Cron `0 2 * * *` und `0 3 * * *` UTC plus bestehende, Job-Timeout 330 min.
- [ ] pytest grün; `run.py --kosten` auf echten Daten ausführen (kostenlos).
