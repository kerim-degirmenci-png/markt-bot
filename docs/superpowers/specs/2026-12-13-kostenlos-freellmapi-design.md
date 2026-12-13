# Markt-Bot kostenlos über FreeLLMAPI – Design (kurz)

## Absicht
Der Markt-Bot soll ab sofort **0 $** kosten. Statt Claude (ca. 0,33 $/Tag) nutzt er die kostenlosen
Kontingente mehrerer KI-Anbieter, gebündelt durch FreeLLMAPI (github.com/tashfeenahmed/freellmapi, MIT).
Erst ausprobieren, dann entscheiden, ob die Qualität reicht.

## Ziele
- Täglicher Bericht, „Was das auslöst“ und Lagebild ohne Kosten.
- Läuft weiter vollständig in der GitHub-Cloud; der PC kann aus sein; Mail um 07:30 wie bisher.
- Claude bleibt per Schalter erhalten (`[ki] anbieter = "frei" | "claude"`).

## Nicht-Ziele / Anti-Ziele
- Kein dauerhaft laufender Server, kein Bezahl-Abo (auch nicht FreeLLMAPI Premium).
- Keine Schlüssel im Code, in Logs oder im Repository. Keine erfundenen Zahlen, auch nicht durch schwächere Modelle.
- Ein Ausfall der kostenlosen Modelle darf die Mail nicht verhindern (dann regelbasierter Bericht wie heute).

## Vorgehen (gewählt: B, FreeLLMAPI in der GitHub-Cloud)
Verworfen: A (Gemini direkt; vom Nutzer nicht gewählt), FreeLLMAPI auf dem PC (PC müsste morgens laufen).

1. **Workflow** (`.github/workflows/taeglich.yml`): vor dem Bot startet ein Docker-Container
   `ghcr.io/tashfeenahmed/freellmapi:v0.16.72` (feste Version, nicht `latest`).
   - `ENCRYPTION_KEY` und ein Admin-Passwort werden pro Lauf zufällig erzeugt.
   - `FREEAPI_CONFIG_JSON` wird aus GitHub-Secrets gebaut: `admin` + `keys` für
     `google`, `groq`, `openrouter`, `mistral`, `cerebras` (fehlende Secrets werden weggelassen).
   - Warten, bis der Container antwortet; danach meldet sich ein Schritt mit `POST /api/auth/login` an und liest
     den Sammel-Schlüssel über `GET /api/settings/api-key`. Er wird nur als maskierte Umgebungsvariable an den Bot
     gegeben (`FREI_BASIS_URL`, `FREI_SCHLUESSEL`).
   - Nach dem Lauf wird der Container entfernt.
2. **Bot** (`marktbot/ki.py`): `_aufruf` bekommt einen zweiten Weg für `anbieter = "frei"`:
   OpenAI-kompatibler Aufruf (`openai`-Paket, `chat.completions`) an FreeLLMAPI mit
   `response_format = json_schema` (das vorhandene strenge Schema), Antwort mit pydantic geprüft.
   - Modelle: Vorsortierung `auto:fast`, Bericht/Auswirkungen/Lagebild `auto:smart`.
   - Ungültiges JSON oder Abbruch: einmal wiederholen; dann Bericht mit halb so vielen Meldungen; dann regelbasiert.
   - Kosten 0 $, aber Tokens und das tatsächlich genutzte Modell (`X-Routed-Via`) werden in `kosten.csv` notiert
     und im Anhang der Webseite angezeigt.
3. **Testlauf**: `workflow_dispatch` mit Auswahl „Test (ohne Mail)“ → `run.py --ohne-mail`, Webseite wird trotzdem
   veröffentlicht. So lässt sich die Qualität prüfen, ohne dass Mails rausgehen.

## Was der Nutzer tut
- Kostenlose Schlüssel anlegen (Gemini Pflicht; Groq, OpenRouter, Mistral, Cerebras empfohlen).
- Sie als GitHub-Secrets eintragen: `FREI_GOOGLE`, `FREI_GROQ`, `FREI_OPENROUTER`, `FREI_MISTRAL`, `FREI_CEREBRAS`,
  dazu die bisherigen Mail-Secrets. Er erhält dafür einen fertigen PowerShell-Befehl, der aus `.env.txt` liest.

## Offene Risiken (dem Builder überlassen, beim Test beobachten)
- Kostenlose Modelle halten das strenge JSON-Schema eventuell nicht immer ein → Wiederholung/Rückfall s. o.
- Großer Bericht (ca. 57.000 Tokens Eingabe) braucht ein Modell mit großem Kontext (Gemini) → bei Fehlern kleineres Paket.
- Qualität schwankt je nach verfügbarem Modell.
