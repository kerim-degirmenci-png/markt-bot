# Mehr Tiefe, Finanz-ABC und Zusammenhänge – Kurzdesign

**Stand:** 13.12.2026 · vom Nutzer freigegeben („Probier es mal mit Sonnet“)

## Warum
Der Nutzer (Anfänger, will Märkte mit der Zeit selbst verstehen) findet den Bericht zu oberflächlich:
Aussagen wie „Fed hebt Zinsen, schlecht für Märkte“ ohne das Warum, Fachwörter ohne Erklärung,
Punkte isoliert nebeneinander. Die Struktur (Aufklappen auf der Webseite) gefällt ihm und bleibt.

## Ziele
- Jeder Punkt erklärt die Ursache-Wirkungs-Kette in einfachen Schritten und was sie für einen Anleger heißt.
- Fachbegriffe sind auf der Webseite anklickbar und erklärt; eigene Seite „Grundlagen“.
- Ein Abschnitt zeigt, wie die Ereignisse des Tages zusammenhängen (Ketten aus Schritten).
- Jeder Punkt verweist auf verwandte Punkte.
- Tagesbericht mit Sonnet 5.5; Kosten pro Lauf vorher berechnet und hart gedeckelt.
- Mail kommt um 07:30, obwohl GitHub zeitgesteuerte Läufe oft 1–2 h verspätet startet.

## Nicht-Ziele / Anti-Ziele
- Keine längere Mail (bleibt ca. 5 Minuten); die Tiefe lebt auf der Webseite.
- Keine von der KI täglich neu erfundenen Begriffserklärungen (Gefahr von Fehlern) – das ABC ist fest geschrieben.
- Kein Aufladen nach einem Lauf nötig: ein Lauf darf das Guthaben (3,24 $) nicht sprengen.

## Ansätze
1. **Gewählt:** KI liefert pro Punkt ein Feld `warum` (Kette) und `verbunden_mit`, dazu eine Liste
   `zusammenhaenge`; Begriffe kommen aus einem festen, handgeschriebenen Glossar, das die Webseite automatisch
   im Text markiert. Günstig, verlässlich, keine Zusatzaufrufe.
2. KI schreibt auch die Begriffserklärungen täglich – teurer, schwankende Qualität, Fehlerrisiko. Verworfen.
3. Separater KI-Aufruf nur für Zusammenhänge – doppelte Eingabekosten. Verworfen.

## Festgelegt
- Modell Tagesbericht: `claude-sonnet-5-5`, Denktiefe medium. Vorsortierung und Lagebild bleiben auf Haiku.
- Kostendeckel: `max_tokens` des Berichts begrenzt, so dass der schlechteste Fall pro Lauf feststeht; wird der
  Deckel erreicht oder Sonnet fällt aus, schreibt Haiku den Bericht (Reserve), nicht der KI-lose Notbericht.
- Kosten werden vor dem ersten bezahlten Lauf mit der kostenlosen Token-Zählung auf echten Daten berechnet.
- Cloud-Start auf ca. 03:00 Uhr deutscher Zeit vorgezogen; der Bot wartet mit dem Versand bis 07:30.
- Mail: pro Risiko ein „Warum“-Satz, die Zusammenhänge als Textkette; Aufklappen nur auf der Webseite.

## Dem Umsetzer überlassen
Darstellung der Ketten (Kästchen mit Pfeilen), Auswahl und Wortlaut der ca. 40 Begriffe, Markierungslogik im Text.
