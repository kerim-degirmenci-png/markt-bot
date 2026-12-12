# Datenquellen

Getestet am 12.12.2026 mit einem echten Lauf. Alle Quellen sind kostenlos und brauchen keinen Schlüssel.

| Bereich | Quelle | Funktioniert | Einschränkungen |
|---|---|---|---|
| Kurse, Indizes, Rohstoffe, Zinsen | Yahoo Finance (yfinance) | ja | inoffiziell; Felder ändern sich manchmal; blockt gelegentlich Cloud-Server (dann 1 Wiederholung, sonst Lücke im Bericht) |
| Kennzahlen (Cashflow, Margen, Schulden) | Yahoo Finance | ja | einzelne Werte können fehlen, werden dann als „–“ gezeigt und nie geschätzt |
| Krypto-Kurse, Bitcoin-Dominanz | CoinGecko | ja | ohne Schlüssel ca. 30 Abrufe/Minute; reicht für 1 Lauf/Tag |
| Stimmung Krypto | Fear & Greed (alternative.me) | ja | – |
| Unternehmensberichte (8-K, 10-Q, 10-K, 6-K, 20-F), Insider-Meldungen | SEC EDGAR | ja | nur US-gelistete Firmen (inkl. ASML, TSM, NVO als ADR); europäische/asiatische Berichte nicht |
| Depots großer Investoren | SEC 13F | ja | nur vierteljährlich, bis zu 45 Tage verzögert; Scion (Burry) meldet nicht mehr |
| Trump-Posts | trumpstruth.org (Archiv von Truth Social) | ja | inoffizielles Archiv; Truth Social selbst hat keine offene Schnittstelle |
| Weißes Haus, SEC-Presse, Fed, Bundesbank, BIZ | offizielle RSS-Feeds | ja | EZB-Feed hat oft keine Meldungen der letzten 30 h (normal) |
| Wirtschaftsnachrichten | Tagesschau, Handelsblatt, FAZ, Spiegel, CNBC, WSJ, FT, MarketWatch, BBC, Guardian, NYT, Investing.com, Seeking Alpha | ja | nur Überschrift und Anreißer; Volltexte hinter Bezahlschranken werden nicht gelesen |
| Krypto-Nachrichten | Cointelegraph, Bitcoin Magazine, The Block, Decrypt | ja (Decrypt zeitweise langsam) | – |
| Aussagen von Politikern und Investoren | Google-News-Suchen (12 Suchen, z. B. „Trump Bitcoin“, „Saylor“, „Buffett“) | ja | zeigt, was Medien berichten, nicht die Originalposts |
| Firmen-Schlagzeilen | Yahoo-RSS je Aktie | ja | für Aktien aus Hongkong, Tokio und Saudi-Arabien meist leer |

## Nicht möglich (oder nicht kostenlos)

| Quelle | Warum nicht |
|---|---|
| **X / Twitter** | Lesezugriff kostet ca. 200 $/Monat. Automatisches Abgrasen verstößt gegen die Regeln und bricht ständig. Ersatz: Google-News-Suchen. |
| **Instagram** | Keine Schnittstelle zum Lesen fremder Profile. Abgrasen verstößt gegen die Regeln. |
| **CoinDesk-RSS** | blockt automatische Abrufe (Fehler 429) |
| **Reddit, IWF** | Feeds liefern 404 |

## Neue Quelle hinzufügen

In `einstellungen.toml` einen Block anhängen:

```toml
[[feeds]]
name = "Name der Quelle"
url = "https://…/rss"
gruppe = "maerkte"   # maerkte | krypto | politik | notenbank | unternehmen | gurus
```

oder eine Google-News-Suche:

```toml
[[google_news]]
name = "Lagarde"
suche = "Lagarde EZB"
sprache = "de"
gruppe = "notenbank"
```
