# Kostenloser Markt-Bot über FreeLLMAPI – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Alle KI-Schritte laufen über eine in der GitHub-Cloud gestartete FreeLLMAPI statt über Claude, Kosten 0 $.

**Architecture:** `ki._aufruf` bekommt einen zweiten Weg: Ist der Client ein `FreiKI`, geht der Aufruf als OpenAI-kompatibles `chat.completions` mit `response_format=json_schema` an FreeLLMAPI; die Antwort wird mit pydantic geprüft. Der Workflow startet den Container, holt den Sammel-Schlüssel und gibt ihn als `FREI_BASIS_URL`/`FREI_SCHLUESSEL` an den Bot.

**Tech Stack:** Python 3.12, `openai`-Paket, pydantic 2, GitHub Actions, Docker-Abbild `ghcr.io/tashfeenahmed/freellmapi:v0.16.72`.

**Spec:** `docs/superpowers/specs/2026-12-13-kostenlos-freellmapi-design.md`

## Global Constraints
- Keine Schlüssel im Code, in Logs oder im Repository; im Workflow jeden Schlüssel/Token mit `::add-mask::` maskieren.
- Abbild fest auf `v0.16.72`, nie `latest`.
- Fällt die KI aus, kommt die Mail trotzdem (regelbasierter Bericht).
- Claude bleibt per `[ki] anbieter = "claude"` nutzbar.

## Review Focus
1. Freies Modell liefert JSON in ```json-Zäunen oder mit Text davor → trotzdem lesen (Test in Task 1).
2. Freies Modell liefert ungültiges JSON → einmal wiederholen, dann Fehler (Test in Task 1).
3. FREI-Variablen fehlen (Secrets nicht gesetzt) → klare Meldung, regelbasierter Bericht, kein Absturz (Test in Task 1).
4. Antwort abgeschnitten (`finish_reason == "length"`) → KiFehler, damit der Rückfall greift (Test in Task 1).
5. Fehlt ein einzelnes Anbieter-Secret, wird es aus der Konfiguration weggelassen statt als leerer Schlüssel eingetragen (Task 2, jq-Filter).

---

### Task 1: Kostenloser Weg im Bot

**Files:** Modify `marktbot/ki.py`, `marktbot/ablauf.py`, `marktbot/kosten.py`, `marktbot/bericht.py`, `einstellungen.toml`, `requirements.txt`; Test `tests/test_basis.py`

**Interfaces – Produces:**
- `class FreiKI` mit `openai: openai.OpenAI`, `klug: str`, `schnell: str`.
- `ki.neuer_client(cfg: dict) -> anthropic.Anthropic | FreiKI` (cfg = `[ki]`-Abschnitt; `anbieter` Standard `"frei"`).
- `ki.verfuegbar(cfg: dict) -> tuple[bool, str]` – frei: `FREI_BASIS_URL` und `FREI_SCHLUESSEL` gesetzt; claude: `ANTHROPIC_API_KEY`.
- `_aufruf(...)` unverändert in der Signatur; bei `FreiKI` Modell = `schnell` für Schritte, die mit „Vorsortierung“ beginnen, sonst `klug`; Kosten-Eintrag `modell = "frei:<X-Routed-Via>"`, `kosten_usd = 0`.
- `tag["ki_modelle"]: list[str]` – genutzte Modelle, im Anhang der Webseite angezeigt.

- [ ] Tests schreiben: `test_frei_liest_json_in_zaeunen_und_notiert_modell`, `test_frei_wiederholt_bei_kaputtem_json`, `test_frei_abgeschnitten_ist_fehler`, `test_frei_vorsortierung_nimmt_schnelles_modell`, `test_ki_verfuegbar_frei_und_claude` (Fake-OpenAI-Client mit `chat.completions.with_raw_response.create`).
- [ ] Tests laufen lassen → FAIL.
- [ ] Implementieren; alle `anthropic.Anthropic()` in ki.py durch `neuer_client(cfg)` ersetzen; `ablauf.erstellen` nutzt `ki.verfuegbar`; `kosten.schaetzen` meldet bei `frei` 0 $ ohne API-Aufruf; Bericht-Rückfall bei `frei` mit halb so vielen Meldungen.
- [ ] Alle Tests → PASS.

### Task 2: Cloud-Ablauf

**Files:** Modify `.github/workflows/taeglich.yml`; Test `tests/test_basis.py::test_workflow_feste_version_und_maskiert`

- [ ] Test: Workflow enthält `freellmapi:v0.16.72`, nicht `freellmapi:latest`, enthält `::add-mask::`, `FREI_SCHLUESSEL`, `docker rm -f freellmapi` und eine `workflow_dispatch`-Auswahl `modus` mit `test`.
- [ ] Schritt „Kostenlose KI starten“: zufälliges Passwort und `ENCRYPTION_KEY` (openssl), `FREEAPI_CONFIG_JSON` per jq aus `FREI_GOOGLE/GROQ/OPENROUTER/MISTRAL/CEREBRAS` (leere weglassen), `docker run`, warten auf `/api/ping` (max. 2 min), `POST /api/auth/login` → `token`, `GET /api/settings/api-key` → `apiKey`, beides maskiert, nach `$GITHUB_ENV`.
- [ ] Bot-Schritt: Modus `test` → `python run.py --ohne-mail`, sonst `--zeitplan`.
- [ ] Aufräumschritt `if: always()`: `docker rm -f freellmapi`.
- [ ] Alle Tests → PASS.

### Task 3: Anleitung für die Schlüssel
- [ ] PowerShell-Befehl, der `FREI_*` und die Mail-Werte aus `.env.txt` als GitHub-Secrets einträgt (Nutzer führt ihn selbst aus).
