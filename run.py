#!/usr/bin/env python3
"""Markt-Bot starten.

    python run.py                # Bericht jetzt erstellen und Mail sofort senden
    python run.py --zeitplan     # für Cloud/Aufgabenplanung: Mail um 07:30, genau einmal pro Tag, sonst nachholen
    python run.py --ohne-mail    # nur Bericht und Webseite erstellen (zum Ausprobieren)
    python run.py --ohne-ki      # ohne KI (nur Zahlen und Regeln)
    python run.py --testmail     # kurze Testmail an MAIL_EMPFAENGER
    python run.py --startanalyse # einmalig: Überblick über die letzten 30 Tage, legt das Gedächtnis (Lagebild) an
    python run.py --kosten       # rechnet aus, was ein Lauf heute kosten würde (kostenlos, nichts wird bezahlt)

Die Webseite liegt danach in site/index.html.
"""
import argparse
import sys

from marktbot import ablauf, config, mail


def main() -> int:
    p = argparse.ArgumentParser(description="Markt-Bot: tägliche Marktanalyse mit Morgenmail")
    p.add_argument("--zeitplan", action="store_true", help="Mail um die eingestellte Uhrzeit, einmal pro Tag")
    p.add_argument("--ohne-mail", action="store_true", help="keine Mail senden")
    p.add_argument("--ohne-ki", action="store_true", help="ohne KI-Einordnung")
    p.add_argument("--testmail", action="store_true", help="nur eine Testmail senden")
    p.add_argument("--kosten", action="store_true", help="Kosten eines Laufs vorab berechnen (kostenlos)")
    p.add_argument("--startanalyse", action="store_true", help="einmalig 30 Tage lesen und das Lagebild anlegen")
    args = p.parse_args()

    config.env_laden()
    config.logging_einrichten()
    cfg = config.einstellungen()

    if args.testmail:
        fehler = mail.senden("Markt-Bot: Testmail", "<p>Die Mail-Einrichtung funktioniert. ✅</p>",
                             "Die Mail-Einrichtung funktioniert.")
        for f in fehler:
            print("FEHLER:", f)
        return 1 if fehler else 0

    if args.kosten:
        from marktbot import kosten
        r = kosten.schaetzen(cfg, ablauf.jetzt_lokal(cfg).date())
        if r.get("hinweis"):
            print(r["hinweis"])
            return 0
        print(f"\n{r['meldungen_neu']} neue Meldungen heute.\n")
        print(f"{'Schritt':<15}{'Modell':<20}{'Eingabe':>9}{'Ausgabe':>9}{'typisch $':>11}{'maximal $':>11}")
        for z in r["posten"]:
            print(f"{z['schritt']:<15}{z['modell']:<20}{z['eingabe']:>9,}{z['ausgabe_typisch']:>9,}"
                  f"{z['usd_typisch']:>11.3f}{z['usd_max']:>11.3f}")
        print(f"\nTypisch pro Lauf: {r['typisch']:.2f} $   Schlechtester Fall (inkl. Reserve): {r['maximal']:.2f} $")
        print(f"Pro Monat (30 Läufe): ca. {r['typisch'] * 30:.0f} $")
        return 0

    if args.startanalyse:
        ergebnis = ablauf.startanalyse(cfg, ablauf.jetzt_lokal(cfg).date())
        print(f"\nStartanalyse fertig: {ergebnis['gelesen']} Meldungen gelesen, {ergebnis['relevant']} relevant, "
              f"Kosten ca. {ergebnis['kosten_usd']:.2f} USD.\nLagebild: {config.SITE / 'lagebild.html'}")
        return 0

    if args.zeitplan:
        return ablauf.zeitplan_lauf(cfg, mit_ki=not args.ohne_ki)

    heute = ablauf.jetzt_lokal(cfg).date()
    tag = ablauf.erstellen(cfg, heute, mit_ki=not args.ohne_ki)
    print(f"\nWebseite: {config.SITE / 'index.html'}")
    if args.ohne_mail:
        return 0
    fehler = ablauf.verschicken(tag)
    for f in fehler:
        print("FEHLER:", f)
    if not fehler:
        st = ablauf.status_lesen()
        st["letzte_mail"] = heute.isoformat()
        ablauf.status_schreiben(st)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
