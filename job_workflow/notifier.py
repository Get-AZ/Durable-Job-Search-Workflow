from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


def _send_via_host_port(
    msg: EmailMessage,
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_password: str,
) -> None:
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_password)
            server.send_message(msg)


def send_approved_digest_email(
    subject: str,
    body_markdown: str,
    recipient: str,
) -> None:
    smtp_host = (os.environ.get("SMTP_HOST") or "smtp.gmail.com").strip()
    raw_port = (os.environ.get("SMTP_PORT") or "465").strip()
    smtp_port = int(raw_port) if raw_port else 465
    smtp_user = os.environ["SMTP_USER"].strip()
    smtp_password = os.environ["SMTP_APP_PASSWORD"].strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = recipient.strip()
    msg.set_content(body_markdown)

    try:
        _send_via_host_port(msg, smtp_host, smtp_port, smtp_user, smtp_password)
    except (smtplib.SMTPServerDisconnected, OSError):
        fallback_port = 587 if smtp_port == 465 else 465
        _send_via_host_port(msg, smtp_host, fallback_port, smtp_user, smtp_password)
