"""Outgoing mail, two ways:

1. n8n (MAIL_WEBHOOK_URL + MAIL_WEBHOOK_SECRET): each email is POSTed as JSON to an n8n webhook, and the workflow
   in n8n/checkit-email-sender.json sends it (for example through Brevo SMTP). The SMTP password lives only in n8n.
2. Direct SMTP (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_STARTTLS): Gmail, Outlook, Brevo, SES...

SMTP_FROM is the sender address either way. With neither set nothing is sent; callers get MailNotConfigured.
"""
from __future__ import annotations

import base64
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from backend.core.config import get_settings


class MailNotConfigured(RuntimeError):
    pass


def is_configured() -> bool:
    s = get_settings()
    return bool(s.mail_webhook_url or s.smtp_host)


def status() -> dict:
    s = get_settings()
    via = "n8n" if s.mail_webhook_url else ("smtp" if s.smtp_host else None)
    return {"configured": via is not None, "via": via, "host": "n8n workflow" if via == "n8n" else (s.smtp_host or None),
            "sender": s.smtp_from or s.smtp_user or None}


def _send_via_n8n(s, to, subject, html, text, attachments) -> None:
    import httpx

    from backend.services.case_summary import _verify
    if not s.smtp_from:
        raise MailNotConfigured("Set SMTP_FROM in .env to a sender address verified in Brevo (for example "
                                "attendance@yourcollege.edu), then restart the backend.")
    body = {"from": formataddr(("CheckIt", s.smtp_from)), "to": to, "subject": subject, "html": html, "text": text,
            "attachments": [{"filename": n, "mime": m, "content_base64": base64.b64encode(d).decode()}
                            for n, d, m in attachments or []]}
    headers = {"X-CheckIt-Secret": s.mail_webhook_secret} if s.mail_webhook_secret else {}
    verify = _verify() if s.mail_webhook_url.startswith("https") else True
    try:
        r = httpx.post(s.mail_webhook_url, json=body, headers=headers, timeout=45, verify=verify)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Couldn't reach the n8n mail workflow ({e.__class__.__name__}). Is n8n running and the "
                           "workflow active?") from e
    if r.status_code in (401, 403):
        raise RuntimeError("n8n refused the request: MAIL_WEBHOOK_SECRET doesn't match the workflow's header secret.")
    if r.status_code == 404:
        raise RuntimeError("n8n has no active workflow at MAIL_WEBHOOK_URL. Activate the CheckIt mail workflow and "
                           "use its Production URL.")
    try:
        res = r.json()
    except ValueError:
        res = {}
    if r.status_code >= 400 or res.get("ok") is False:
        raise RuntimeError(f"n8n couldn't send the email: {res.get('error') or r.text[:200]}")


def send(to: list[str], subject: str, html: str, text: str,
         attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    """attachments: (filename, bytes, mime type such as 'text/csv')."""
    s = get_settings()
    if not (s.mail_webhook_url or s.smtp_host):
        raise MailNotConfigured("Email is not set up. Either set MAIL_WEBHOOK_URL, MAIL_WEBHOOK_SECRET and SMTP_FROM "
                                "to use the n8n workflow, or SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and "
                                "SMTP_FROM for direct SMTP, in .env; then restart the backend.")
    to = [x.strip() for x in to if x and x.strip()]
    if not to:
        raise ValueError("No recipients.")
    if s.mail_webhook_url:
        return _send_via_n8n(s, to, subject, html, text, attachments)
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
