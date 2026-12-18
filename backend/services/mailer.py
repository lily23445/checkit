"""Outgoing mail over SMTP (Gmail app password, Outlook, SES, Brevo… any SMTP server).

Configure in .env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM (and SMTP_STARTTLS).
Without SMTP_HOST nothing is sent; callers get MailNotConfigured with a clear message.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from backend.core.config import get_settings


class MailNotConfigured(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(get_settings().smtp_host)


def status() -> dict:
    s = get_settings()
    return {"configured": bool(s.smtp_host), "host": s.smtp_host or None,
            "sender": s.smtp_from or s.smtp_user or None}


def send(to: list[str], subject: str, html: str, text: str,
         attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    """attachments: (filename, bytes, mime type such as 'text/csv')."""
    s = get_settings()
    if not s.smtp_host:
        raise MailNotConfigured("Email is not set up. Add SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and "
                                "SMTP_FROM to .env (for Gmail: smtp.gmail.com, port 587 and an app password), "
                                "then restart the backend.")
    to = [x.strip() for x in to if x and x.strip()]
    if not to:
        raise ValueError("No recipients.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("CheckIt", s.smtp_from or s.smtp_user))
    msg["To"] = ", ".join(to)
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments or []:
        main, _, sub = mime.partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=30) as c:
            if s.smtp_user:
                c.login(s.smtp_user, s.smtp_password)
            c.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as c:
            if s.smtp_starttls:
                c.starttls(context=ctx)
            if s.smtp_user:
                c.login(s.smtp_user, s.smtp_password)
            c.send_message(msg)
