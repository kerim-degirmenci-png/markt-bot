"""Mailversand über SMTP (z. B. Gmail mit App-Passwort). Zugangsdaten nur aus der Umgebung/.env."""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

log = logging.getLogger(__name__)


def empfaenger() -> list[str]:
    return [a.strip() for a in os.getenv("MAIL_EMPFAENGER", "").split(",") if a.strip()]


def konfiguriert() -> bool:
    return all(os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORT")) and bool(empfaenger())


def senden(betreff: str, html_text: str, text: str, anhang: Path | None = None) -> list[str]:
    """Sendet an jede Adresse einzeln. Gibt eine Liste von Fehlern zurück (leer = alles gut)."""
    if not konfiguriert():
        return ["Mail nicht eingerichtet: SMTP_HOST, SMTP_USER, SMTP_PASSWORT und MAIL_EMPFAENGER fehlen."]
    host, port = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT") or "587")
    user, passwort = os.environ["SMTP_USER"], os.environ["SMTP_PASSWORT"]
    fehler: list[str] = []
    kontext = ssl.create_default_context()
    try:
        server = smtplib.SMTP_SSL(host, port, context=kontext, timeout=60) if port == 465 else smtplib.SMTP(host, port, timeout=60)
        with server:
            if port != 465:
                server.starttls(context=kontext)
            server.login(user, passwort)
            for an in empfaenger():
                msg = EmailMessage()
                msg["Subject"], msg["From"], msg["To"] = betreff, f"Markt-Bot <{user}>", an
                msg["Date"] = formatdate(localtime=True)
                msg["Reply-To"] = user
                msg.set_content(text)
                msg.add_alternative(html_text, subtype="html")
                if anhang and anhang.exists():
                    msg.add_attachment(anhang.read_bytes(), maintype="text", subtype="html", filename=anhang.name)
                try:
                    abgelehnt = server.send_message(msg)
                    if abgelehnt:
                        fehler.append(f"Versand an {an[:3]}*** abgelehnt: {abgelehnt}")
                    else:
                        log.info("Mail an %s*** vom Mailserver angenommen", an[:3])
                except Exception as e:  # noqa: BLE001
                    fehler.append(f"Versand an {an[:3]}*** fehlgeschlagen: {e}")
    except Exception as e:  # noqa: BLE001
        fehler.append(f"SMTP-Verbindung fehlgeschlagen: {type(e).__name__}: {e}")
    return fehler
