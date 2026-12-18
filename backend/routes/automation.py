"""Outbox for an external scheduler (n8n): which emails are due now, and confirming they were sent.

n8n's workflow (n8n/checkit-scheduled-outbox.json) runs on a schedule, asks GET /api/automation/outbox,
sends each email (e.g. through Brevo SMTP) and reports back with POST /api/automation/outbox/ack. CheckIt keeps
the rules (digest at the configured hour, last month's wrap-up on the 1st) and records each send in the audit
log, so an email is never sent twice, whether n8n or CheckIt's own scheduler got there first.

Machine-to-machine: authenticated with the X-CheckIt-Secret header (MAIL_WEBHOOK_SECRET in .env).
"""
import base64
import hmac
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.tenancy import tenant_config
from backend.core.timeutil import local, local_date, now
from backend.models import AuditLog, Tenant
from backend.services import digest as D
from backend.services import monthly_report as M

router = APIRouter(prefix="/api/automation", tags=["automation"])
DIGEST, MONTHLY = "digest.daily", "report.monthly.auto"


def _machine(x_checkit_secret: str | None = Header(default=None)):
    secret = get_settings().mail_webhook_secret
    if not secret:
        raise HTTPException(503, "Automation is off: set MAIL_WEBHOOK_SECRET in CheckIt's .env and restart.")
    if not x_checkit_secret or not hmac.compare_digest(x_checkit_secret, secret):
        raise HTTPException(401, "Wrong or missing X-CheckIt-Secret header.")


def _already(db, tenant_id, action, key) -> bool:
    return db.execute(select(AuditLog.id).where(AuditLog.tenant_id == tenant_id, AuditLog.action == action,
                                                AuditLog.target_id == key)).first() is not None


def _att(name, data, mime):
    return {"filename": name, "mime": mime, "content_base64": base64.b64encode(data).decode()}


def _digest_mail(db, tenant_id, day, to, url, key):
    d = D.build_digest(db, tenant_id, day)
    flag = " · ⚠ system alarm" if d["alarms"] else ""
    return {"key": key, "kind": "digest", "to": to, "attachments": [],
            "subject": f"CheckIt digest · {d['day_label']} · {d['new_cases']['high']} high{flag}",
            "html": D.render_html(d, url), "text": D.render_text(d, url)}


def _monthly_mails(db, tenant_id, y, m, recipients, url, key):
    scopes: dict = {}
    for r in recipients:
        scopes.setdefault(r.get("department") or None, []).append(r["email"])
    out = []
    for dep, emails in scopes.items():
        rep = M.build_month(db, tenant_id, y, m, dep)
        out.append({"key": f"{key}|{dep or 'all'}", "kind": "monthly", "to": emails,
                    "subject": f"Attendance wrap-up · {dep + ' · ' if dep else ''}{rep['month_label']}",
                    "html": M.render_html(rep, url), "text": M.render_text(rep, url),
                    "attachments": [_att(f"below_{int(rep['threshold'])}pct_{rep['month']}{'_' + dep if dep else ''}.csv",
                                         M.defaulters_csv(rep), "text/csv")]})
    return out


@router.get("/outbox", dependencies=[Depends(_machine)])
def outbox(test_to: str | None = Query(None, description="Send yesterday's digest to this address now, as a test"),
           db: DbSession = Depends(get_db)):
    t = now()
    today = local_date(t)
    mails = []
    for tn in db.execute(select(Tenant)).scalars():
        cfg = tenant_config(db, tn.id)
        url = (cfg.get("public_base_url") or "").rstrip("/")
        if test_to:
            m = _digest_mail(db, tn.id, today - timedelta(days=1), [test_to], url, f"test|{tn.id}|{t.isoformat()}")
            m["subject"] = "[Test] " + m["subject"]
            mails.append(m)
            continue
        mr = cfg.get("monthly_report") or {}
        rec = [r for r in mr.get("recipients", []) if r.get("email")]
        if mr.get("auto") and rec and today.day == 1 and local(t).hour >= 7:
            y, mo = M.prev_month(today.year, today.month)
            key = f"{y:04d}-{mo:02d}"
            if not _already(db, tn.id, MONTHLY, key):
                mails += _monthly_mails(db, tn.id, y, mo, rec, url, f"monthly|{tn.id}|{key}")
        dg = cfg.get("daily_digest") or {}
        emails = [r.get("email") for r in dg.get("recipients", []) if r.get("email")]
        if dg.get("auto") and emails and local(t).hour >= int(dg.get("hour", 8)) and not _already(db, tn.id, DIGEST, str(today)):
            mails.append(_digest_mail(db, tn.id, today - timedelta(days=1), emails, url, f"digest|{tn.id}|{today}"))
    return {"count": len(mails), "emails": mails}


class AckIn(BaseModel):
    key: str
    ok: bool
    error: str | None = None


@router.post("/outbox/ack", dependencies=[Depends(_machine)])
def ack(body: AckIn, db: DbSession = Depends(get_db)):
    parts = body.key.split("|")
    kind, tenant_id = parts[0], parts[1] if len(parts) > 1 else None
    if kind == "test" or not tenant_id:
        return {"recorded": False}
    action, target = (DIGEST, parts[2]) if kind == "digest" else (MONTHLY, parts[2])
    after = {"via": "n8n", "ok": body.ok, "error": body.error, "scope": parts[3] if len(parts) > 3 else None}
    audit.record(db, tenant_id=tenant_id, actor_id="system", actor_name="n8n scheduler", action=action,
                 target_type="report", target_id=target, after=after)
    db.commit()
    return {"recorded": True}
