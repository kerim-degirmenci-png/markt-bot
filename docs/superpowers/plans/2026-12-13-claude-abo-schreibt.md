# Claude (Abo) schreibt den Bericht – Plan

> **Für ausführende Agenten:** superpowers:executing-plans (nativ). Schritte mit `- [ ]`.

**Ziel:** Bericht und „Was das auslöst“ schreibt Claude Sonnet über das Claude-Pro-Abo des Nutzers (Claude Code in der GitHub-Cloud, `CLAUDE_CODE_OAUTH_TOKEN`). Vorsortierung und Lagebild bleiben bei FreeLLMAPI. Fällt Claude aus, schreibt FreeLLMAPI wie bisher. Es kostet 0 €.

**Aufbau:** Neuer Client `ClaudeAbo` in `ki.py` ruft `claude -p` als Unterprozess auf. Er nutzt eine eigene Systemanweisung, hat keine Werkzeuge und liefert JSON nach Schema. `bericht_erstellen` und `auswirkungen_erstellen` versuchen zuerst das Abo, dann den freien Weg. Im Workflow wird Claude Code mit fester Version installiert.

**Technik:** Claude Code CLI 2.1.346 (npm `@anthropic-ai/claude-code`). Die Flags `-p --model sonnet --output-format json --json-schema --system-prompt --tools "" --strict-mcp-config --no-session-persistence --max-turns 3` sind laut Doku vorhanden. Kein `--bare`, weil es den Abo-Login überspringen kann.

**Design (vom Nutzer gewählt: „Weg 2“):**
- Kosten 0 €: Abo-Kontingent statt API-Guthaben. Die Zusatznutzung („Extra usage“) ist im Konto aus, deshalb kann nie etwas berechnet werden.
- Ist das Kontingent voll, das Token falsch oder `claude` nicht da, schreibt FreeLLMAPI. Die Mail kommt immer.
- Die Webseite zeigt im Anhang, wer geschrieben hat: „Claude (Abo)“ oder das freie Modell.
- Ein Lauf braucht etwa 85.000 Tokens Abo-Kontingent: Bericht ca. 57k Eingabe + 15k Ausgabe, Auswirkungen ca. 9k + 2k.

## Feste Vorgaben
- Keine Schlüssel im Code, nie loggen. Das Token kommt nur aus dem Secret `CLAUDE_CODE_OAUTH_TOKEN`.
- Keine Daten erfinden. Ausfälle stoppen nichts. Deutsche Texte.
- `einstellungen.toml [ki]`: `schreiber = "claude-abo"` (oder `"frei"`), `abo_modell = "sonnet"`.

## Prüfschwerpunkte
1. `claude` liefert `is_error: true` (z. B. Limit erreicht), dann Rückfall auf frei, mit Fehlertext im Log und ohne Token darin.
2. `structured_output` fehlt oder passt nicht zum Schema, dann Rückfall auf frei.
3. Zeitüberschreitung (15 min), dann Rückfall auf frei.
4. `claude` nicht installiert oder kein Token, dann gar kein Versuch, sofort frei.
5. Kostenzeile: `modell = "abo:sonnet"`, `kosten_usd = 0`.

---

### Aufgabe 1: `ClaudeAbo` in ki.py
**Dateien:** `marktbot/ki.py`, `marktbot/bericht.py` (Anzeige), `einstellungen.toml`, `tests/test_basis.py`
**Schnittstellen:** `abo_verfuegbar(cfg) -> bool` (Schreiber `claude-abo`, `shutil.which("claude")`, Env `CLAUDE_CODE_OAUTH_TOKEN`); `_aufruf_abo(cfg, system, inhalt, model, schritt, kosten, ausfuehren=subprocess.run) -> BaseModel`; Helfer `_schreiben(cfg, system, inhalt, model, schritt, kosten, frei_weg)`, der Abo versucht und bei `KiFehler` `frei_weg()` aufruft.

- [ ] Tests mit Fake-`ausfuehren`:
  - `test_abo_liest_structured_output`: Kostenzeile `abo:sonnet` mit 0 $; Aufruf enthält `--json-schema`, `--tools`, `""`, `--system-prompt`; Inhalt geht über stdin.
  - `test_abo_fehler_faellt_auf_frei_zurueck`: `is_error` → `frei_weg` wird benutzt.
  - `test_abo_timeout_faellt_zurueck`: `TimeoutExpired` → frei.
  - `test_abo_nicht_verfuegbar_ohne_token`.
- [ ] Tests laufen lassen, sie schlagen fehl.
- [ ] Umsetzen. `bericht_erstellen` und `auswirkungen_erstellen` nutzen `_schreiben`; der bisherige freie Ablauf samt Rückfall wird zu `frei_weg`. Anhang: `abo:` wird zu „Claude (Abo)“.
- [ ] `pytest -q tests` ist komplett grün.

### Aufgabe 2: Workflow
**Datei:** `.github/workflows/taeglich.yml`, Test `test_workflow_*`
- [ ] Test: Der Workflow enthält `@anthropic-ai/claude-code@2.1.346` und `CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` im Bericht-Schritt.
- [ ] Schritt „Claude Code installieren“ (`npm install -g …@2.1.346`), Token-Env im Bericht-Schritt.
- [ ] Tests grün, YAML gültig.

### Aufgabe 3: Einrichtung durch den Nutzer
- [ ] Anleitung: `npm install -g @anthropic-ai/claude-code`, dann `claude setup-token` (Browser-Login mit Pro). Das ausgegebene Token als Secret `CLAUDE_CODE_OAUTH_TOKEN` eintragen; das macht der Nutzer selbst, ich sehe es nie.
- [ ] Nach dem Hochladen (nur mit Zustimmung) einen Testlauf `modus: test` machen und den Wochen-Prozentwert vorher und nachher vergleichen.
