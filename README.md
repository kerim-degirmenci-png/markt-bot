# Markt-Bot

Jeden Morgen um **07:30 Uhr** eine Mail in einfacher Sprache: Was ist an den Märkten passiert, welche **Risiken** und
welche **Chancen** gibt es? Mit Link auf eine Webseite, auf der du alles ausführlich nachlesen kannst (mit Quellen und Archiv).

Der Bot liest täglich etwa **600–800 Meldungen aus über 60 Quellen**: Kurse, Kennzahlen, Krypto, offizielle
Unternehmensberichte (SEC), Depots großer Investoren, Notenbanken, Weißes Haus, Trump-Posts und Wirtschaftsnachrichten.
Welche Quellen genau: [DATENQUELLEN.md](DATENQUELLEN.md).

> Es ist ein Analyse-Werkzeug. Es kauft und verkauft nichts und ist keine Anlageberatung.

## So funktioniert es

1. **Sammeln:** Kurse, Krypto, Nachrichten, SEC-Meldungen, Investoren-Depots (ca. 30 Sekunden)
2. **Regeln:** Warnsignale und Chancen nach deinen Kriterien in `criteria.md` (Schwellen in `einstellungen.toml`)
3. **KI, Schritt 1:** Claude Haiku liest *alle* Meldungen und wirft Unwichtiges raus
4. **KI, Schritt 2:** Claude schreibt den Tagesbericht: einfach für die Mail, ausführlich für die Webseite
5. **Webseite** (`site/`) und **Mail** um 07:30

Fällt die KI aus (z. B. kein Guthaben mehr), kommt die Mail trotzdem: mit den Zahlen, den regelbasierten
Warnsignalen und einem deutlichen Hinweis oben.

## Kosten

| Teil | Kosten |
|---|---|
| Alle Datenquellen | kostenlos |
| GitHub (Cloud-Lauf + Webseite) | kostenlos (öffentliches Repository) |
| Gmail-Versand | kostenlos |
| Claude (Standard: Haiku) | ca. **4–5 Cent pro Tag**, also ca. **1,50 $ im Monat** |
| Claude mit Opus für den Bericht | ca. 65 Cent pro Tag, ca. 20 $ im Monat |

Jeder Lauf trägt seine Kosten in `daten/kosten.csv` ein. Das Modell stellst du in `einstellungen.toml` um.

---

## Einrichtung in der Cloud (läuft auch, wenn dein PC aus ist)

Einmalig, ca. 20 Minuten:

1. **GitHub-Konto** anlegen auf github.com (kostenlos).
2. **Neues Repository** anlegen, z. B. `markt-bot`, Sichtbarkeit **Public**.
   *Public ist nötig, damit die Webseite kostenlos ist. Im Repository stehen nur Code und Marktberichte,
   keine Zugangsdaten und keine Mail-Adresse.*
3. **Dateien hochladen** (alles außer `.env.txt`, `.venv`, `alt`, `logs`; die `.gitignore` regelt das automatisch,
   wenn du mit Git hochlädst).
4. **Zugangsdaten als Secrets eintragen:** im Repository *Settings → Secrets and variables → Actions → New repository secret*.
   Je ein Secret mit dem Namen links und dem Wert aus deiner `.env.txt`:
   `ANTHROPIC_API_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORT`, `MAIL_EMPFAENGER`
5. **Webseite einschalten:** *Settings → Pages → Source: GitHub Actions*.
6. **Link zur Webseite eintragen:** *Settings → Secrets and variables → Actions → Tab „Variables“ → New variable*:
   Name `SITE_URL`, Wert `https://DEIN-NAME.github.io/markt-bot`
7. **Testen:** Tab *Actions → Täglicher Marktbericht → Run workflow*. Nach ca. 5 Minuten liegt der Bericht
   auf der Webseite. Vor 06:00 Uhr passiert absichtlich nichts. Zwischen 06:00 und 07:30 wartet der Lauf bis 07:30.
   Danach wird sofort gesendet, mit dem Hinweis „verspätet zugestellt“.

Ab dann läuft alles jeden Morgen von selbst.

## Lokal auf dem PC

```powershell
.venv\Scripts\python.exe run.py --ohne-mail
```
Erstellt den Bericht, ohne eine Mail zu senden. Danach `site\index.html` im Browser öffnen.

| Befehl | Was passiert |
|---|---|
| `run.py --testmail` | kurze Testmail an `MAIL_EMPFAENGER` |
| `run.py --ohne-mail` | Bericht + Webseite, keine Mail |
| `run.py --ohne-ki` | ohne Claude (kostenlos, nur Zahlen und Regeln) |
| `run.py` | Bericht erstellen und sofort mailen |
| `run.py --zeitplan` | wie in der Cloud: Mail um 07:30, genau einmal pro Tag |

Die Zugangsdaten liest der Bot aus `.env` oder `.env.txt` im Projektordner.

**Automatisch auf dem PC statt in der Cloud** (nur wenn der PC morgens an ist): In der Windows-Aufgabenplanung eine
Aufgabe anlegen, die täglich um 06:45 und bei der Anmeldung
`C:\Users\…\markt-bot\.venv\Scripts\pythonw.exe run.py --zeitplan` im Ordner `markt-bot` startet.
Nicht beides gleichzeitig nutzen (Cloud *und* PC), sonst kommen zwei Mails.

## Anpassen

- `watchlist.txt`: welche Aktien beobachtet werden (Yahoo-Kürzel)
- `criteria.md`: deine Prüfkriterien (die KI liest sie jeden Tag)
- `einstellungen.toml`: Uhrzeit, KI-Modell, Schwellen, Nachrichtenquellen, Investoren

## Tests

```powershell
.venv\Scripts\python.exe -m pytest tests
```

## Fehlersuche

- **Keine Mail:** `daten/status.json` zeigt den letzten Fehler. In der Cloud: Tab *Actions* → letzter Lauf → Protokoll.
- **Gmail lehnt ab:** Gmail braucht ein *App-Passwort* (Google-Konto → Sicherheit → App-Passwörter), nicht dein normales Passwort.
- **„ohne KI“ im Betreff:** Claude-Guthaben in der Anthropic Console prüfen.
- **Werte mit „–“:** Die Quelle hat den Wert nicht geliefert. Der Bot schätzt nie.
