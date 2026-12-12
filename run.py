#!/usr/bin/env python3
"""Markt-Bot starten.

    python run.py                # Bericht jetzt erstellen und Mail sofort senden
    python run.py --zeitplan     # für Cloud/Aufgabenplanung: Mail um 07:30, genau einmal pro Tag, sonst nachholen
    python run.py --ohne-mail    # nur Bericht und Webseite erstellen (zum Ausprobieren)
    python run.py --ohne-ki      # ohne Claude (kostenlos, nur Zahlen und Regeln)
    python run.py --testmail     # kurze Testmail an MAIL_EMPFAENGER
    python run.py --startanalyse # einmalig: Überblick über die letzten 30 Tage, legt das Gedächtnis (Lagebild) an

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
