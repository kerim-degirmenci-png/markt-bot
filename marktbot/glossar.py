"""Finanz-ABC: feste, sorgfältig geschriebene Erklärungen für Grundbegriffe.

Die Webseite markiert diese Wörter im Text; ein Klick (oder Tippen) zeigt die Erklärung.
Die Texte sind bewusst fest und nicht von der KI erzeugt: verlässlich, kostenlos, jeden Tag gleich.
"""
from __future__ import annotations

import html
import re

# name -> muster (genaue Schreibweisen im Text), kurz (was ist das), warum_wichtig (warum es Märkte bewegt)
BEGRIFFE: dict[str, dict] = {
    # --- Notenbanken, Zinsen, Geld ---
    "Leitzins": {
        "muster": ["Leitzins", "Leitzinsen", "Zinserhöhung", "Zinserhöhungen", "Zinssenkung", "Zinssenkungen"],
        "kurz": "Der Zins, zu dem sich Banken Geld bei der Notenbank leihen. Er bestimmt, wie teuer Kredite und wie "
                "attraktiv Sparzinsen im ganzen Land sind.",
        "warum_wichtig": "Steigt er, werden Kredite teurer: Firmen investieren weniger, Verbraucher kaufen weniger, und "
                         "sichere Zinsanlagen konkurrieren mit Aktien und Bitcoin. Sinkt er, passiert das Gegenteil.",
    },
    "Fed": {
        "muster": ["Fed", "US-Notenbank", "Federal Reserve"],
        "kurz": "Die Notenbank der USA. Sie legt den Leitzins für den Dollar fest und soll Preise stabil halten und "
                "für Beschäftigung sorgen.",
        "warum_wichtig": "Weil der Dollar die wichtigste Währung der Welt ist, bewegen Entscheidungen der Fed Aktien, "
                         "Anleihen, Gold und Bitcoin weltweit, oft stärker als jede Firmennachricht.",
    },
    "EZB": {
        "muster": ["EZB", "Europäische Zentralbank"],
        "kurz": "Die Notenbank der Euro-Länder mit Sitz in Frankfurt. Sie legt den Leitzins für den Euro fest.",
        "warum_wichtig": "Ihre Zinsen bestimmen Kredit- und Sparzinsen in Europa und beeinflussen den Euro-Kurs zum Dollar.",
    },
    "Inflation": {
        "muster": ["Inflation", "Inflationsrate", "Teuerung"],
        "kurz": "Wie stark die Preise im Durchschnitt steigen, meist im Vergleich zum Vorjahr. 3 % Inflation heißt: "
                "Was letztes Jahr 100 € kostete, kostet jetzt 103 €.",
        "warum_wichtig": "Hohe Inflation zwingt Notenbanken, die Zinsen zu erhöhen. Das bremst die Wirtschaft und "
                         "drückt meist auf Aktien und Bitcoin.",
    },
    "Kerninflation": {
        "muster": ["Kerninflation", "Kernrate"],
        "kurz": "Die Inflation ohne die stark schwankenden Preise für Energie und Lebensmittel.",
        "warum_wichtig": "Notenbanken schauen besonders auf diese Zahl, weil sie zeigt, ob die Teuerung sich dauerhaft "
                         "festsetzt oder nur ein kurzer Ausreißer ist.",
    },
    "Anleihe": {
        "muster": ["Anleihe", "Anleihen", "Staatsanleihe", "Staatsanleihen"],
        "kurz": "Ein Schuldschein: Du leihst einem Staat oder einer Firma Geld und bekommst dafür feste Zinsen und am "
                "Ende das Geld zurück.",
        "warum_wichtig": "Anleihen sind die sichere Konkurrenz zu Aktien. Bringen sie viel Zins, wandert Geld aus "
                         "Aktien und Krypto in Anleihen.",
    },
    "Rendite": {
        "muster": ["Rendite", "Renditen", "Anleiherendite", "Anleiherenditen"],
        "kurz": "Der Ertrag einer Anlage pro Jahr in Prozent. Bei Anleihen: wie viel Zins man beim heutigen Kurs bekommt.",
        "warum_wichtig": "Die Rendite zehnjähriger US-Staatsanleihen gilt als Maßstab für die ganze Welt. Steigt sie, "
                         "werden künftige Firmengewinne heute weniger wert gerechnet und Aktien fallen oft.",
    },
    "Liquidität": {
        "muster": ["Liquidität"],
        "kurz": "Wie viel Geld im Umlauf ist und wie leicht man sich welches leihen kann.",
        "warum_wichtig": "Viel billiges Geld treibt die Kurse riskanter Anlagen wie Tech-Aktien und Bitcoin. Wird Geld "
                         "knapp, fallen sie oft zuerst.",
    },
    "Rezession": {
        "muster": ["Rezession", "Rezessionen"],
        "kurz": "Eine Phase, in der die Wirtschaftsleistung schrumpft. Faustregel: zwei Quartale in Folge mit Minus.",
        "warum_wichtig": "In einer Rezession sinken Firmengewinne und Jobs gehen verloren. Börsen fallen oft schon "
                         "vorher, weil Anleger die Rezession vorwegnehmen.",
    },
    "Konjunktur": {
        "muster": ["Konjunktur"],
        "kurz": "Die allgemeine Lage der Wirtschaft: ob sie gerade wächst, stagniert oder schrumpft.",
        "warum_wichtig": "Läuft die Konjunktur gut, verdienen Firmen mehr und Aktien steigen eher; schwächelt sie, "
                         "leiden vor allem Industrie, Autos und Rohstoffe.",
    },
    "Dollar-Index": {
        "muster": ["Dollar-Index", "US-Dollar-Index", "starker Dollar", "starke Dollar"],
        "kurz": "Misst, wie stark der US-Dollar gegenüber sechs wichtigen Währungen ist, vor allem dem Euro.",
        "warum_wichtig": "Ein starker Dollar macht Rohstoffe und Bitcoin (in Dollar gerechnet) oft schwächer und "
                         "belastet US-Firmen, die viel im Ausland verkaufen.",
    },
    "Wechselkurs": {
        "muster": ["Wechselkurs", "Wechselkurse"],
        "kurz": "Der Preis einer Währung in einer anderen, z. B. wie viele Dollar man für einen Euro bekommt.",
        "warum_wichtig": "Für dich als Euro-Anleger zählt er doppelt: Steigt eine US-Aktie um 5 %, der Dollar fällt "
                         "aber um 5 %, hast du in Euro nichts verdient.",
    },
    "Carry-Trade": {
        "muster": ["Carry-Trade", "Carry-Trades"],
        "kurz": "Man leiht sich Geld in einer Währung mit sehr niedrigen Zinsen (oft Yen) und legt es dort an, wo "
                "es mehr bringt.",
        "warum_wichtig": "Kippt der Wechselkurs plötzlich, müssen viele solche Geschäfte gleichzeitig aufgelöst werden. "
                         "Das kann weltweit Aktien und Krypto abstürzen lassen.",
    },
    # --- Märkte und Stimmung ---
    "Aktienindex": {
        "muster": ["S&amp;P 500", "Nasdaq", "DAX", "Euro Stoxx 50", "Nikkei", "Dow Jones"],
        "kurz": "Ein Korb vieler Aktien, der zeigt, wie es einem Markt insgesamt geht. Der S&P 500 enthält die 500 "
                "größten US-Firmen, der Nasdaq vor allem Tech, der DAX die 40 größten deutschen Firmen.",
        "warum_wichtig": "Indizes sind das Fieberthermometer der Börse. Viele ETFs bilden sie direkt nach.",
    },
    "Korrektur": {
        "muster": ["Korrektur", "Marktkorrektur"],
        "kurz": "Ein Kursrückgang von etwa 10 bis 20 % vom letzten Hoch.",
        "warum_wichtig": "Korrekturen kommen im Schnitt etwa einmal im Jahr vor und sind normal. Ab 20 % Minus spricht "
                         "man von einem Bärenmarkt.",
    },
    "Bärenmarkt": {
        "muster": ["Bärenmarkt", "Bullenmarkt"],
        "kurz": "Bärenmarkt: Kurse fallen über längere Zeit, mindestens 20 % vom Hoch. Bullenmarkt: Kurse steigen "
                "über längere Zeit.",
        "warum_wichtig": "In Bärenmärkten sind Erholungen oft nur kurz. Wer das weiß, lässt sich von einzelnen "
                         "Plus-Tagen nicht täuschen.",
    },
    "Volatilität": {
        "muster": ["Volatilität", "volatil"],
        "kurz": "Wie stark und schnell ein Kurs schwankt.",
        "warum_wichtig": "Hohe Volatilität heißt größere Chancen, aber auch größere Verluste in kurzer Zeit.",
    },
    "VIX": {
        "muster": ["VIX", "Angstbarometer"],
        "kurz": "Misst, wie starke Schwankungen Profis beim S&P 500 in den nächsten 30 Tagen erwarten. Unter 15 ist "
                "ruhig, über 25 nervös, über 40 Panik.",
        "warum_wichtig": "Ein schnell steigender VIX zeigt, dass große Anleger sich gegen Verluste absichern, oft ein "
                         "frühes Warnsignal.",
    },
    "Angst-&-Gier-Index": {
        "muster": ["Angst-Index", "Angst-&amp;-Gier-Index", "Angst &amp; Gier", "Fear &amp; Greed"],
        "kurz": "Ein Stimmungsbarometer für Krypto von 0 (extreme Angst) bis 100 (extreme Gier).",
        "warum_wichtig": "Extreme Werte sind oft Wendepunkte: Bei extremer Gier ist viel schon eingepreist, bei "
                         "extremer Angst verkaufen viele zu Tiefstkursen. Es ist aber kein sicheres Kaufsignal.",
    },
    "Risikoscheu": {
        "muster": ["Risikoscheu", "Risk-off", "Risk-On", "Risk-on", "Flucht in sichere Häfen"],
        "kurz": "Risk-off: Anleger verkaufen riskante Anlagen (Tech, Krypto) und kaufen sichere (Anleihen, Gold, "
                "Dollar). Risk-on ist das Gegenteil.",
        "warum_wichtig": "In Risk-off-Phasen fallen oft alle riskanten Anlagen gleichzeitig, egal wie gut die "
                         "einzelne Firma ist.",
    },
    "Sicherer Hafen": {
        "muster": ["sicherer Hafen", "sichere Hafen", "sicheren Hafen"],
        "kurz": "Eine Anlage, in die Anleger in Krisen flüchten, z. B. Gold, US-Staatsanleihen oder der Schweizer Franken.",
        "warum_wichtig": "Steigt Gold, während Aktien fallen, ist das ein Zeichen für wachsende Angst. Fällt auch Gold, "
                         "verkaufen Anleger alles, um an Geld zu kommen.",
    },
    "Ölpreis": {
        "muster": ["Ölpreis", "Ölpreise", "Brent"],
        "kurz": "Der Preis für ein Fass (159 Liter) Rohöl. Brent ist die wichtigste Sorte für Europa.",
        "warum_wichtig": "Teures Öl macht Transport, Heizen und Produktion teurer, treibt die Inflation und damit die "
                         "Zinsen. Er reagiert stark auf Kriege im Nahen Osten.",
    },
    "Zölle": {
        "muster": ["Zoll", "Zölle", "Zöllen", "Strafzölle", "Handelskrieg"],
        "kurz": "Abgaben auf eingeführte Waren. Die zahlt zunächst der Importeur, meist landen sie im Preis.",
        "warum_wichtig": "Zölle verteuern Waren (mehr Inflation), schmälern Gewinne von Firmen mit weltweiten "
                         "Lieferketten und können Gegenzölle auslösen.",
    },
    # --- Unternehmenszahlen ---
    "Marktkapitalisierung": {
        "muster": ["Marktkapitalisierung", "Börsenwert"],
        "kurz": "Was eine Firma an der Börse wert ist: Aktienkurs mal Anzahl aller Aktien.",
        "warum_wichtig": "Zeigt die Größe einer Firma. Die größten Firmen bewegen ganze Indizes mit.",
    },
    "Umsatz": {
        "muster": ["Umsatz", "Umsätze", "Umsatzwachstum"],
        "kurz": "Alles Geld, das eine Firma mit dem Verkauf ihrer Produkte einnimmt, bevor Kosten abgezogen werden.",
        "warum_wichtig": "Wächst der Umsatz nicht, kann der Gewinn auf Dauer auch nicht wachsen.",
    },
    "Gewinn": {
        "muster": ["Gewinn", "Gewinne", "Nettogewinn", "Gewinnwachstum"],
        "kurz": "Was nach Abzug aller Kosten, Zinsen und Steuern vom Umsatz übrig bleibt.",
        "warum_wichtig": "Auf lange Sicht folgen Aktienkurse den Gewinnen. Aber Gewinne lassen sich buchhalterisch "
                         "gestalten, deshalb prüft man auch den Cashflow.",
    },
    "Marge": {
        "muster": ["Marge", "Margen", "operative Marge", "Nettomarge"],
        "kurz": "Wie viel Prozent vom Umsatz als Gewinn übrig bleibt. 20 % Marge: Von 100 € Umsatz bleiben 20 € Gewinn.",
        "warum_wichtig": "Hohe, stabile Margen zeigen Preismacht. Sinkende Margen sind oft ein frühes Warnzeichen.",
    },
    "Cashflow": {
        "muster": ["Cashflow", "operativer Cashflow", "operativen Cashflow"],
        "kurz": "Das Geld, das tatsächlich in die Kasse geflossen ist, nicht nur auf dem Papier verbuchter Gewinn.",
        "warum_wichtig": "Liegt der Cashflow dauerhaft deutlich unter dem Gewinn, ist der Gewinn vielleicht nur "
                         "buchhalterisch schön gerechnet. Deshalb prüft der Bot das Verhältnis.",
    },
    "Free Cashflow": {
        "muster": ["Free Cashflow", "freier Cashflow", "Free-Cashflow"],
        "kurz": "Das Geld, das nach allen Investitionen (Fabriken, Rechenzentren) übrig bleibt.",
        "warum_wichtig": "Nur daraus kann eine Firma Dividenden zahlen, Aktien zurückkaufen oder Schulden tilgen. "
                         "Negativ heißt: Sie verbrennt gerade Geld.",
    },
    "KGV": {
        "muster": ["KGV", "Kurs-Gewinn-Verhältnis"],
        "kurz": "Aktienkurs geteilt durch Gewinn pro Aktie. KGV 25 heißt: Man zahlt das 25-Fache des Jahresgewinns.",
        "warum_wichtig": "Ein hohes KGV heißt, der Markt erwartet viel Wachstum. Enttäuscht die Firma, fällt die "
                         "Aktie dann besonders stark.",
    },
    "Verschuldung": {
        "muster": ["Verschuldung", "Verschuldungsgrad", "Debt-to-Equity"],
        "kurz": "Wie viele Schulden eine Firma im Verhältnis zu ihrem Eigenkapital hat.",
        "warum_wichtig": "Bei steigenden Zinsen werden hohe Schulden teuer. Hoch verschuldete Firmen leiden in "
                         "Krisen zuerst.",
    },
    "Dividende": {
        "muster": ["Dividende", "Dividenden"],
        "kurz": "Der Teil des Gewinns, den eine Firma an ihre Aktionäre ausschüttet.",
        "warum_wichtig": "Eine Kürzung der Dividende ist oft ein Warnsignal für Geldprobleme.",
    },
    "Aktienrückkauf": {
        "muster": ["Aktienrückkauf", "Aktienrückkäufe", "Rückkaufprogramm"],
        "kurz": "Die Firma kauft eigene Aktien an der Börse zurück. Dadurch gibt es weniger Aktien, und jede ist ein "
                "größeres Stück vom Gewinn.",
        "warum_wichtig": "Rückkäufe stützen den Kurs, aber nur sinnvoll, wenn sie aus echtem freien Cashflow bezahlt werden.",
    },
    "Quartalszahlen": {
        "muster": ["Quartalszahlen", "Quartalsbericht", "Quartalsberichte"],
        "kurz": "Der Bericht über Umsatz, Gewinn und Ausblick einer Firma für die letzten drei Monate.",
        "warum_wichtig": "Entscheidend ist nicht, ob die Zahlen gut sind, sondern ob sie besser oder schlechter als "
                         "erwartet ausfallen, und was die Firma für die Zukunft sagt.",
    },
    "Ausblick": {
        "muster": ["Ausblick", "Prognose", "Prognosen"],
        "kurz": "Was die Firma selbst für die nächsten Monate an Umsatz und Gewinn erwartet.",
        "warum_wichtig": "Börsen handeln die Zukunft. Ein schwacher Ausblick drückt den Kurs oft mehr als schlechte "
                         "Zahlen der Vergangenheit.",
    },
    "Insider": {
        "muster": ["Insider", "Insiderverkäufe", "Insiderkäufe", "Insider-Verkäufe", "Insider-Käufe"],
        "kurz": "Vorstände und Großaktionäre einer Firma. Ihre Aktienkäufe und -verkäufe müssen sie melden.",
        "warum_wichtig": "Kaufen Insider eigene Aktien mit ihrem Geld, glauben sie an die Firma. Verkäufe haben oft "
                         "private Gründe und sind weniger aussagekräftig.",
    },
    # --- Charttechnik ---
    "RSI": {
        "muster": ["RSI"],
        "kurz": "Relative-Stärke-Index von 0 bis 100: zeigt, ob ein Kurs in den letzten 14 Tagen zu schnell "
                "gestiegen (über 70) oder gefallen (unter 30) ist.",
        "warum_wichtig": "Extreme Werte deuten auf eine mögliche Gegenbewegung hin. Allein ist er aber kein Kaufsignal.",
    },
    "Überkauft / überverkauft": {
        "muster": ["überkauft", "Überkauft", "überverkauft", "Überverkauft"],
        "kurz": "Überkauft: Kurs ist sehr schnell gestiegen (RSI über 70). Überverkauft: sehr schnell gefallen (RSI unter 30).",
        "warum_wichtig": "Nach solchen Übertreibungen kommt oft eine Gegenbewegung, nach unten oder nach oben.",
    },
    "52-Wochen-Hoch": {
        "muster": ["52-Wochen-Hoch", "52-W-Hoch", "Allzeithoch"],
        "kurz": "Der höchste Kurs der letzten 12 Monate. Allzeithoch: der höchste Kurs überhaupt.",
        "warum_wichtig": "Der Abstand dazu zeigt, wie weit ein Wert schon gefallen ist. Ein Ausbruch über das Hoch "
                         "gilt als Stärkezeichen.",
    },
    "Handelsvolumen": {
        "muster": ["Handelsvolumen", "Volumen"],
        "kurz": "Wie viele Aktien oder Coins an einem Tag gehandelt wurden.",
        "warum_wichtig": "Kursbewegungen mit hohem Volumen sind glaubwürdiger, weil viele Anleger mitmachen.",
    },
    # --- Fonds und Börsenaufsicht ---
    "ETF": {
        "muster": ["ETF", "ETFs", "Bitcoin-ETF", "Bitcoin-ETFs"],
        "kurz": "Ein börsengehandelter Fonds, der einen Index oder einen Wert (z. B. Bitcoin) nachbildet. Man kauft "
                "viele Werte mit einem Kauf.",
        "warum_wichtig": "Zuflüsse in Bitcoin-ETFs zeigen, ob große Anleger und Fonds Bitcoin kaufen oder verkaufen.",
    },
    "13F-Meldung": {
        "muster": ["13F", "13F-Meldung", "13F-Meldungen"],
        "kurz": "Pflichtmeldung großer US-Investoren über ihre Aktienpositionen, einmal pro Quartal.",
        "warum_wichtig": "So sieht man, was Buffett & Co. kaufen. Achtung: bis zu 45 Tage verzögert.",
    },
    "Pflichtmeldung (8-K)": {
        "muster": ["8-K", "Pflichtmeldung", "Pflichtmeldungen", "Ad-hoc-Meldung"],
        "kurz": "Meldung an die US-Börsenaufsicht SEC über wichtige Ereignisse, z. B. Chefwechsel, Übernahmen oder "
                "Bilanzkorrekturen.",
        "warum_wichtig": "Hier stehen Fakten direkt von der Firma, oft bevor die Presse darüber schreibt.",
    },
    "SEC": {
        "muster": ["SEC", "Börsenaufsicht"],
        "kurz": "Die US-Börsenaufsicht. Sie überwacht Firmen und Märkte und entscheidet z. B. über Krypto-ETFs.",
        "warum_wichtig": "Ihre Entscheidungen zu Krypto-Regeln können Bitcoin und Krypto-Aktien stark bewegen.",
    },
    "Leerverkauf": {
        "muster": ["Leerverkauf", "Leerverkäufe", "Leerverkäufer", "Short-Seller"],
        "kurz": "Eine Wette auf fallende Kurse: Man verkauft geliehene Aktien und kauft sie später hoffentlich billiger zurück.",
        "warum_wichtig": "Kritische Berichte von Leerverkäufern können Kurse stark drücken; steigen die Kurse "
                         "stattdessen, müssen sie zurückkaufen und treiben den Kurs weiter.",
    },
    # --- Krypto ---
    "Bitcoin-Dominanz": {
        "muster": ["Bitcoin-Dominanz", "BTC-Dominanz"],
        "kurz": "Welchen Anteil Bitcoin am Wert aller Kryptowährungen hat.",
        "warum_wichtig": "Steigt sie, flüchten Anleger aus kleineren Coins in Bitcoin, meist ein Zeichen von Vorsicht.",
    },
    "Stablecoin": {
        "muster": ["Stablecoin", "Stablecoins"],
        "kurz": "Eine Kryptowährung, die fest an den Dollar gekoppelt ist, z. B. USDT oder USDC.",
        "warum_wichtig": "Sie sind das Geld des Kryptomarkts. Wächst ihr Bestand, steht mehr Kaufkraft bereit.",
    },
    "Bitcoin-Treasury-Firma": {
        "muster": ["Treasury-Firma", "Treasury-Firmen", "Bitcoin-Treasury"],
        "kurz": "Eine Firma, die Bitcoin als Hauptanlage hält, oft mit geliehenem Geld gekauft, z. B. Strategy (MSTR).",
        "warum_wichtig": "Fällt Bitcoin stark, geraten diese Firmen unter Druck und müssen eventuell verkaufen. Das "
                         "kann den Bitcoin-Kurs zusätzlich drücken.",
    },
}

_GRENZE_L = r"(?<![\wÄÖÜäöüß&-])"
_GRENZE_R = r"(?![\wÄÖÜäöüß-])"


def _regex() -> tuple[re.Pattern, dict[str, str]]:
    wort_zu_name = {m: name for name, b in BEGRIFFE.items() for m in b["muster"]}
    alle = sorted(wort_zu_name, key=len, reverse=True)
    muster = _GRENZE_L + "(" + "|".join(re.escape(w) for w in alle) + ")" + _GRENZE_R
    return re.compile(muster), wort_zu_name


_MUSTER, _WORT_ZU_NAME = _regex()
_TAG = re.compile(r"(<[^>]+>)")


def erklaerung_html(name: str) -> str:
    b = BEGRIFFE[name]
    return (f'<b>{html.escape(name)}:</b> {html.escape(b["kurz"])} '
            f'<i>Warum wichtig:</i> {html.escape(b["warum_wichtig"])}')


def markieren(text_html: str, schon: set[str]) -> str:
    """Markiert Fachwörter in bereits HTML-sicherem Text. Jeder Begriff nur einmal (über `schon` gemerkt);
    nichts innerhalb von Tags oder Links."""
    teile = _TAG.split(text_html)
    in_link = 0
    for i, teil in enumerate(teile):
        if i % 2 == 1:  # Tag
            if re.match(r"<a[\s>]", teil):
                in_link += 1
            elif teil.startswith("</a"):
                in_link = max(0, in_link - 1)
            continue
        if in_link or not teil:
            continue

        def ersetzen(m: re.Match) -> str:
            name = _WORT_ZU_NAME[m.group(1)]
            if name in schon:
                return m.group(0)
            schon.add(name)
            return (f'<span class="begriff" tabindex="0">{m.group(1)}'
                    f'<span class="erkl">{erklaerung_html(name)}</span></span>')

        teile[i] = _MUSTER.sub(ersetzen, teil)
    return "".join(teile)
