"""Daily digest for reviewers: yesterday in one email, so the review queue is a once-a-day task.

What happened (attendance, new cases by priority), what is waiting (open queue, oldest high case), and any
system alarms (a rule spiking or attendance collapsing usually means a broken feed or setting).
"""
from __future__ import annotations

from datetime import date
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core.tenancy import get_tenant, tenant_config
from backend.core.timeutil import day_bounds_utc, local_date, now
from backend.detection.types import RULE_LABELS
from backend.models import AttendanceRecord, Case, Flag, Session
from backend.services.health import spike_alarms
from backend.services.monthly_report import AMBER, BRAND, INK, MUTED, ROSE

ATTENDED = ("present", "late", "disputed")


def build_digest(db: DbSession, tenant_id: str, day: date) -> dict:
    from backend.core.tenant_filter import tenant_scope
    with tenant_scope(db, tenant_id):  # scheduled sends run with no signed-in user: never mix tenants
        return _build_digest(db, tenant_id, day)


def _build_digest(db: DbSession, tenant_id: str, day: date) -> dict:
    a, b = day_bounds_utc(day)
    st = dict(db.execute(select(AttendanceRecord.status, func.count()).join(Session, Session.id == AttendanceRecord.session_id)
                         .where(Session.tenant_id == tenant_id, Session.start_ts >= a, Session.start_ts < b)
                         .group_by(AttendanceRecord.status)).all())
    total = sum(v for k, v in st.items() if k != "excused")
    att = sum(st.get(k, 0) for k in ATTENDED)
    new = dict(db.execute(select(Case.max_severity, func.count()).where(Case.tenant_id == tenant_id, Case.day == str(day))
                          .group_by(Case.max_severity)).all())
    open_ = dict(db.execute(select(Case.max_severity, func.count()).where(Case.tenant_id == tenant_id, Case.status == "open")
                            .group_by(Case.max_severity)).all())
    oldest = db.execute(select(func.min(Case.created_at)).where(Case.tenant_id == tenant_id, Case.status == "open",
                                                                Case.max_severity == "high")).scalar()
    rules = db.execute(select(Flag.rule_or_model, func.count()).where(Flag.tenant_id == tenant_id, Flag.day == str(day))
                       .group_by(Flag.rule_or_model).order_by(func.count().desc()).limit(5)).all()
    return {"tenant": get_tenant(db, tenant_id).name, "day": str(day), "day_label": day.strftime("%A %d %B"),
            "attendance": round(100 * att / total, 1) if total else None, "marks": total, "late": st.get("late", 0),
            "new_cases": {k: new.get(k, 0) for k in ("high", "med", "low")},
            "open_cases": {k: open_.get(k, 0) for k in ("high", "med", "low")},
            "oldest_high_days": (now() - oldest).days if oldest else None,
            "top_rules": [{"label": RULE_LABELS.get(r, r), "count": n} for r, n in rules],
            "alarms": spike_alarms(db, tenant_id, day)}


def render_html(d: dict, url: str = "") -> str:
    n, o = d["new_cases"], d["open_cases"]
    alarms = "".join(f'<div style="border-left:4px solid {ROSE};background:#fff1f2;padding:10px 12px;margin:8px 0;'
                     f'font:13px/1.5 Arial,sans-serif;color:{INK}"><b>{escape(x["message"])}</b><br>{escape(x["likely_cause"])}</div>'
                     for x in d["alarms"])
    rules = "".join(f"<li>{escape(r['label'])}: <b>{r['count']}</b></li>" for r in d["top_rules"])
    old = (f" The oldest high-priority case has waited <b style='color:{AMBER}'>{d['oldest_high_days']} days</b>."
           if d["oldest_high_days"] else "")
    link = (f'<p><a href="{escape(url)}/flags" style="background:{BRAND};color:#fff;text-decoration:none;'
            f'font:600 14px Arial,sans-serif;padding:10px 16px;border-radius:8px;display:inline-block">Open the review queue</a></p>'
            if url else "")
    return f"""<!doctype html><html><body style="margin:0;background:#f4f4f5;padding:24px 0">
<table role="presentation" width="100%"><tr><td align="center"><table role="presentation" width="600" style="max-width:600px;width:100%;background:#fff;border-radius:14px;padding:24px"><tr><td>
<div style="font:600 12px Arial,sans-serif;color:{BRAND};text-transform:uppercase;letter-spacing:.04em">CheckIt · Daily digest</div>
<h1 style="font:700 20px Arial,sans-serif;color:{INK};margin:6px 0 12px">{escape(d['day_label'])}</h1>
{alarms}
<p style="font:14px/1.6 Arial,sans-serif;color:{INK}">Attendance <b>{d['attendance'] if d['attendance'] is not None else '—'}%</b>
across {d['marks']} marks ({d['late']} late).<br>New cases: <b style="color:{ROSE}">{n['high']} high</b>, {n['med']} medium,
{n['low']} low.<br>Waiting for review: <b>{o['high']} high</b>, {o['med']} medium, {o['low']} low.{old}</p>
{f'<p style="font:13px Arial,sans-serif;color:{MUTED};margin:0">What fired most:</p><ul style="font:13px Arial,sans-serif;color:{INK}">{rules}</ul>' if rules else ''}
{link}<p style="font:11px Arial,sans-serif;color:{MUTED}">Flags are prompts for human review, not findings of misconduct.</p>
</td></tr></table></td></tr></table></body></html>"""


def render_text(d: dict, url: str = "") -> str:
    n, o = d["new_cases"], d["open_cases"]
    lines = [f"CheckIt daily digest, {d['day_label']}"] + [f"ALARM: {x['message']} {x['likely_cause']}" for x in d["alarms"]]
    lines += [f"Attendance {d['attendance']}% ({d['marks']} marks)", f"New cases: {n['high']} high, {n['med']} med, {n['low']} low",
              f"Waiting: {o['high']} high, {o['med']} med, {o['low']} low"]
    return "\n".join(lines + ([f"Review queue: {url}/flags"] if url else []))


def send_digest(db: DbSession, tenant_id: str, day: date, emails: list[str]) -> None:
    from backend.services import mailer
    url = (tenant_config(db, tenant_id).get("public_base_url") or "").rstrip("/")
    d = build_digest(db, tenant_id, day)
    flag = " · ⚠ system alarm" if d["alarms"] else ""
    mailer.send(emails, f"CheckIt digest · {d['day_label']} · {d['new_cases']['high']} high{flag}",
                render_html(d, url), render_text(d, url))
