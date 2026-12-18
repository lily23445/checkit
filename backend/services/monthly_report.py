"""Monthly wrap-up for the HOD / HR (and the daily digest for reviewers).

`build_month` gathers the month's dashboard numbers (optionally for one department); `render_html` turns
them into an email that renders in Gmail/Outlook (inline styles, tables only, no images or scripts).
`send_monthly` sends one email per recipient scope and writes an audit entry for each.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.tenancy import get_tenant, tenant_config
from backend.core.timeutil import day_bounds_utc, local_date, now
from backend.detection.types import RULE_LABELS
from backend.models import AttendanceRecord, Case, Course, Flag, LeaveException, Person, Session
from backend.services import mailer

ATTENDED = ("present", "late", "disputed")
BRAND, AMBER, ROSE, GREEN, INK, MUTED = "#4f46e5", "#b45309", "#be123c", "#047857", "#18181b", "#71717a"


def month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return first, last


def prev_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _pct(a, t):
    return round(100 * a / t, 1) if t else None


def _overall(db, a, b, department):
    q = (select(AttendanceRecord.status, func.count()).join(Session, Session.id == AttendanceRecord.session_id)
         .where(Session.start_ts >= a, Session.start_ts < b))
    if department:
        q = q.join(Course, Course.id == Session.course_id).where(Course.department == department)
    st = dict(db.execute(q.group_by(AttendanceRecord.status)).all())
    total = sum(v for k, v in st.items() if k != "excused")
    return _pct(sum(st.get(k, 0) for k in ATTENDED), total), total


def build_month(db: DbSession, tenant_id: str, year: int, month: int, department: str | None = None) -> dict:
    cfg = tenant_config(db, tenant_id)
    line = float(cfg.get("min_attendance_percent", 75))
    first, last = month_bounds(year, month)
    today = local_date(now())
    partial = last >= today
    last_eff = min(last, today)
    a, _ = day_bounds_utc(first)
    _, b = day_bounds_utc(last_eff)

    q = (select(AttendanceRecord.person_id, AttendanceRecord.status, AttendanceRecord.strength,
                Session.start_ts, Course.department, Course.group_id)
         .join(Session, Session.id == AttendanceRecord.session_id)
         .join(Course, Course.id == Session.course_id)
         .where(Session.start_ts >= a, Session.start_ts < b))
    if department:
        q = q.where(Course.department == department)
    people = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id)).scalars()}
    tot = defaultdict(int)
    weeks = defaultdict(lambda: [0, 0])
    units = defaultdict(lambda: [0, 0])
    per = defaultdict(lambda: [0, 0, 0])
    for pid, st, strength, ts, dep, grp in db.execute(q):
        if st == "excused":
            tot["excused"] += 1
            continue
        hit = st in ATTENDED
        tot["total"] += 1
        tot["attended"] += hit
        tot["late"] += st == "late"
        tot["weak"] += hit and strength == "weak"
        d = local_date(ts)
        wk = d - timedelta(days=d.weekday())
        weeks[wk][0] += hit
        weeks[wk][1] += 1
        k = (grp or "—") if department else (dep or "Other")
        units[k][0] += hit
        units[k][1] += 1
        per[pid][0] += hit
        per[pid][1] += 1
        per[pid][2] += st == "late"

    defaulters = []
    for pid, (att, n, late) in per.items():
        p = people.get(pid)
        if not p or p.role not in ("student", "employee") or n < 4:
            continue
        pc = _pct(att, n)
        if pc < line:
            defaulters.append({"name": p.name, "id": p.external_id, "group": p.group_id, "department": p.department,
                               "attended": att, "sessions": n, "percent": pc, "late": late})
    defaulters.sort(key=lambda r: (r["percent"], r["name"]))
    counted_people = sum(1 for pid, v in per.items() if v[1] >= 4 and people.get(pid) and
                         people[pid].role in ("student", "employee"))

    py, pm = prev_month(year, month)
    pa, _ = day_bounds_utc(month_bounds(py, pm)[0])
    prev_pct, prev_total = _overall(db, pa, a, department)

    sq = select(Session.status, func.count()).where(Session.start_ts >= a, Session.start_ts < b)
    if department:
        sq = sq.join(Course, Course.id == Session.course_id).where(Course.department == department)
    sessions = dict(db.execute(sq.group_by(Session.status)).all())

    cq = select(Case.max_severity, Case.status, func.count()).where(Case.created_at >= a, Case.created_at < b)
    if department:
        cq = cq.where(Case.department == department)
    cases = defaultdict(int)
    for sev, st, n in db.execute(cq.group_by(Case.max_severity, Case.status)).all():
        cases[f"sev_{sev}"] += n
        cases[st] += n
        cases["new"] += n
    oq = select(Case.max_severity, func.count()).where(Case.status == "open")
    if department:
        oq = oq.where(Case.department == department)
    open_now = dict(db.execute(oq.group_by(Case.max_severity)).all())

    fq = (select(Flag.rule_or_model, func.count()).where(Flag.day >= str(first), Flag.day <= str(last_eff)))
    if department:
        fq = fq.join(Case, Case.id == Flag.case_id).where(Case.department == department)
    rules = [{"rule": r, "label": RULE_LABELS.get(r, r), "count": n}
             for r, n in sorted(db.execute(fq.group_by(Flag.rule_or_model)).all(), key=lambda x: -x[1])[:5]]

    lq = select(func.count()).select_from(LeaveException).where(
        LeaveException.status == "approved", LeaveException.start_ts < b, LeaveException.end_ts >= a)
    if department:
        lq = lq.join(Person, Person.id == LeaveException.person_id).where(Person.department == department)
    leaves = db.execute(lq).scalar() or 0

    eq = (select(func.count()).select_from(AttendanceRecord).join(Session, Session.id == AttendanceRecord.session_id)
          .where(Session.start_ts >= a, Session.start_ts < b, AttendanceRecord.signals["left_early"].as_boolean().is_(True)))
    if department:
        eq = eq.join(Course, Course.id == Session.course_id).where(Course.department == department)
    left_early = db.execute(eq).scalar() or 0

    overall = _pct(tot["attended"], tot["total"])
    out = {
        "tenant": get_tenant(db, tenant_id).name, "department": department,
        "month": f"{year:04d}-{month:02d}", "month_label": first.strftime("%B %Y"),
        "from": str(first), "to": str(last_eff), "partial": partial, "threshold": line,
        "attendance": {"percent": overall, "attended": tot["attended"], "total": tot["total"],
                       "late": tot["late"], "late_pct": _pct(tot["late"], tot["attended"]), "left_early": left_early,
                       "weak_pct": _pct(tot["weak"], tot["attended"]), "excused": tot["excused"],
                       "prev_percent": prev_pct, "prev_label": date(py, pm, 1).strftime("%B"),
                       "delta": round(overall - prev_pct, 1) if overall is not None and prev_pct is not None else None},
        "weeks": [{"week": str(k), "label": f"Week of {k.strftime('%d %b')}", "percent": _pct(v[0], v[1]),
                   "sessions": v[1]} for k, v in sorted(weeks.items())],
        "units_label": "Class" if department else "Department",
        "units": sorted([{"name": k, "percent": _pct(v[0], v[1]), "marks": v[1]} for k, v in units.items()],
                        key=lambda r: (r["percent"] is None, r["percent"])),
        "defaulters": defaulters, "defaulter_count": len(defaulters), "people_counted": counted_people,
        "sessions": {"held": sum(n for s, n in sessions.items() if s != "cancelled"),
                     "cancelled": sessions.get("cancelled", 0)},
        "cases": {"new": cases["new"], "high": cases["sev_high"], "med": cases["sev_med"], "low": cases["sev_low"],
                  "confirmed": cases["confirmed"], "dismissed": cases["dismissed"], "still_open": cases["open"],
                  "open_now": {"high": open_now.get("high", 0), "med": open_now.get("med", 0),
                               "low": open_now.get("low", 0)}},
        "top_rules": rules, "leaves_approved": leaves,
    }
    out["highlights"] = highlights(out)
    return out


def highlights(m: dict) -> list[str]:
    h, at, line = [], m["attendance"], m["threshold"]
    if at["percent"] is None:
        return ["No attendance was recorded in this period."]
    if at["delta"] is not None and abs(at["delta"]) >= 0.5:
        h.append(f"Attendance {'rose' if at['delta'] > 0 else 'fell'} {abs(at['delta'])} points to {at['percent']}% "
                 f"compared with {at['prev_label']}.")
    else:
        h.append(f"Attendance was {at['percent']}%" + (f", about the same as {at['prev_label']}." if at["delta"] is not None else "."))
    if m["units"]:
        lo = m["units"][0]
        if lo["percent"] is not None and lo["percent"] < line:
            h.append(f"{lo['name']} has the lowest attendance at {lo['percent']}%, below the {line:g}% minimum.")
    if m["defaulter_count"]:
        h.append(f"{m['defaulter_count']} of {m['people_counted']} students are below {line:g}% this month "
                 f"(list attached).")
    o = m["cases"]["open_now"]
    if o["high"]:
        h.append(f"{o['high']} high-priority irregularity case(s) are still waiting for a decision.")
    if at["weak_pct"] and at["weak_pct"] >= 10:
        h.append(f"{at['weak_pct']}% of present marks had weak evidence (no second source such as a gate scan).")
    return h


# ---------- rendering ----------

def _bar(pct, line, width=180):
    if pct is None:
        return "—"
    w = max(2, round(width * pct / 100))
    color = GREEN if pct >= line + 5 else AMBER if pct >= line else ROSE
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse"><tr>'
            f'<td style="width:{w}px;height:10px;background:{color};border-radius:5px"></td>'
            f'<td style="width:{width - w}px;height:10px;background:#f4f4f5;border-radius:5px"></td>'
            f'<td style="padding-left:8px;font:600 13px/1 Arial,sans-serif;color:{INK}">{pct}%</td></tr></table>')


def _stat(label, value, sub=""):
    return (f'<td style="padding:12px 14px;background:#fafafa;border-radius:10px;vertical-align:top;width:25%">'
            f'<div style="font:12px Arial,sans-serif;color:{MUTED}">{escape(label)}</div>'
            f'<div style="font:700 22px Arial,sans-serif;color:{INK};margin-top:4px">{value}</div>'
            f'<div style="font:12px Arial,sans-serif;color:{MUTED};margin-top:2px">{sub}</div></td>')


def render_html(m: dict, dashboard_url: str = "") -> str:
    at, line, c = m["attendance"], m["threshold"], m["cases"]
    scope = f"{m['department']} department" if m["department"] else m["tenant"]
    delta = ""
    if at["delta"] is not None:
        col = GREEN if at["delta"] >= 0 else ROSE
        delta = f'<span style="color:{col}">{"▲" if at["delta"] >= 0 else "▼"} {abs(at["delta"])} pts</span> vs {at["prev_label"]}'
    th = f'style="text-align:left;font:600 12px Arial,sans-serif;color:{MUTED};padding:6px 8px;border-bottom:1px solid #e4e4e7"'
    td = f'style="font:13px Arial,sans-serif;color:{INK};padding:6px 8px;border-bottom:1px solid #f4f4f5"'
    tdl = td[:-1] + ';width:38%"'
    weeks = "".join(f"<tr><td {tdl}>{escape(w['label'])}</td><td {td}>{_bar(w['percent'], line)}</td></tr>" for w in m["weeks"])
    units = "".join(f"<tr><td {tdl}>{escape(str(u['name']))}</td><td {td}>{_bar(u['percent'], line)}</td></tr>" for u in m["units"])
    dl = "".join(f"<tr><td {td}>{escape(r['name'])}</td><td {td}>{escape(r['id'])}</td><td {td}>{escape(r['group'] or '')}</td>"
                 f"<td {td}>{r['attended']}/{r['sessions']}</td><td {td}><b style='color:{ROSE}'>{r['percent']}%</b></td></tr>"
                 for r in m["defaulters"][:15])
    more = (f'<p style="font:12px Arial,sans-serif;color:{MUTED}">+ {m["defaulter_count"] - 15} more in the attached CSV.</p>'
            if m["defaulter_count"] > 15 else "")
    rules = "".join(f"<li style='margin:2px 0'>{escape(r['label'])}: <b>{r['count']}</b></li>" for r in m["top_rules"])
    hl = "".join(f"<li style='margin:4px 0'>{escape(x)}</li>" for x in m["highlights"])
    link = (f'<p style="margin:24px 0 0"><a href="{escape(dashboard_url)}/dashboard" style="background:{BRAND};color:#fff;'
            f'text-decoration:none;font:600 14px Arial,sans-serif;padding:10px 16px;border-radius:8px;display:inline-block">'
            f'Open the dashboard</a></p>' if dashboard_url else "")
    so_far = " (month to date)" if m["partial"] else ""
    return f"""<!doctype html><html><body style="margin:0;background:#f4f4f5;padding:24px 0">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%;background:#fff;border-radius:14px;padding:28px">
<tr><td>
<div style="font:600 12px Arial,sans-serif;color:{BRAND};letter-spacing:.04em;text-transform:uppercase">CheckIt · Monthly wrap-up</div>
<h1 style="font:700 22px Arial,sans-serif;color:{INK};margin:6px 0 2px">{escape(scope)}: {escape(m['month_label'])}{so_far}</h1>
<div style="font:13px Arial,sans-serif;color:{MUTED}">{m['from']} to {m['to']} · minimum attendance {line:g}%</div>
<ul style="font:14px/1.5 Arial,sans-serif;color:{INK};padding-left:18px;margin:18px 0">{hl}</ul>
<table role="presentation" width="100%" cellpadding="0" cellspacing="6" style="border-collapse:separate"><tr>
{_stat('Attendance', f"{at['percent']}%" if at['percent'] is not None else '—', delta)}
{_stat(f'Below {line:g}%', m['defaulter_count'], f"of {m['people_counted']} students")}
{_stat('New cases', c['new'], f"{c['high']} high · {c['med']} medium")}
{_stat('Classes held', m['sessions']['held'], f"{m['sessions']['cancelled']} cancelled")}
</tr></table>
<h2 style="font:700 15px Arial,sans-serif;color:{INK};margin:24px 0 6px">Attendance by week</h2>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{weeks}</table>
<h2 style="font:700 15px Arial,sans-serif;color:{INK};margin:24px 0 6px">By {m['units_label'].lower()} (lowest first)</h2>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{units}</table>
<h2 style="font:700 15px Arial,sans-serif;color:{INK};margin:24px 0 6px">Students below {line:g}%</h2>
{('<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
  f'<th {th}>Name</th><th {th}>Roll no.</th><th {th}>Class</th><th {th}>Attended</th><th {th}>%</th></tr>{dl}</table>{more}')
 if m['defaulters'] else f'<p style="font:13px Arial,sans-serif;color:{MUTED}">Nobody is below the minimum this month.</p>'}
<h2 style="font:700 15px Arial,sans-serif;color:{INK};margin:24px 0 6px">Irregularities and reviews</h2>
<p style="font:13px/1.6 Arial,sans-serif;color:{INK};margin:0">{c['new']} new cases this month: {c['confirmed']} confirmed,
{c['dismissed']} dismissed, {c['still_open']} still open. Waiting now: <b>{c['open_now']['high']} high</b>,
{c['open_now']['med']} medium, {c['open_now']['low']} low. {m['leaves_approved']} leave/OD requests approved.
Late arrivals: {at['late']} ({at['late_pct'] or 0}% of attended classes). Left class early (gate exit
during class): {at['left_early']}.</p>
{f'<p style="font:13px Arial,sans-serif;color:{MUTED};margin:10px 0 2px">Most frequent checks that fired:</p><ul style="font:13px Arial,sans-serif;color:{INK};padding-left:18px;margin:0">{rules}</ul>' if rules else ''}
{link}
<p style="font:11px/1.5 Arial,sans-serif;color:{MUTED};margin-top:24px">Flags are prompts for human review, not findings of misconduct.
Sent by CheckIt. Recipients are managed by your administrator in Reports → Monthly wrap-up.</p>
</td></tr></table></td></tr></table></body></html>"""


def render_text(m: dict, dashboard_url: str = "") -> str:
    at = m["attendance"]
    lines = [f"CheckIt monthly wrap-up: {m['department'] or m['tenant']}, {m['month_label']}", ""]
    lines += [f"- {x}" for x in m["highlights"]]
    lines += ["", f"Attendance: {at['percent']}%  |  Below {m['threshold']:g}%: {m['defaulter_count']}  |  "
                  f"New cases: {m['cases']['new']}", ""]
    lines += [f"{w['label']}: {w['percent']}%" for w in m["weeks"]]
    if dashboard_url:
        lines += ["", f"Dashboard: {dashboard_url}/dashboard"]
    return "\n".join(lines)


def defaulters_csv(m: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "roll_no", "class", "department", "attended", "sessions", "percent", "late"])
    for r in m["defaulters"]:
        w.writerow([r["name"], r["id"], r["group"], r["department"], r["attended"], r["sessions"], r["percent"], r["late"]])
    return buf.getvalue().encode("utf-8-sig")


def send_monthly(db: DbSession, tenant_id: str, year: int, month: int, recipients: list[dict],
                 actor_id: str, actor_name: str, action: str = "report.monthly.sent") -> list[dict]:
    """recipients: [{email, name?, department?}]. One email per department scope."""
    cfg = tenant_config(db, tenant_id)
    url = (cfg.get("public_base_url") or "").rstrip("/")
    scopes: dict[str | None, list[str]] = defaultdict(list)
    for r in recipients:
        if r.get("email"):
            scopes[r.get("department") or None].append(r["email"])
    results = []
    for dep, emails in scopes.items():
        m = build_month(db, tenant_id, year, month, dep)
        subject = f"Attendance wrap-up · {dep + ' · ' if dep else ''}{m['month_label']}"
        try:
            mailer.send(emails, subject, render_html(m, url), render_text(m, url),
                        [(f"below_{int(m['threshold'])}pct_{m['month']}{'_' + dep if dep else ''}.csv",
                          defaulters_csv(m), "text/csv")])
            ok, err = True, None
        except Exception as e:  # noqa: BLE001 — report every failure back to the caller
            ok, err = False, str(e)
        audit.record(db, tenant_id=tenant_id, actor_id=actor_id, actor_name=actor_name, action=action,
                     target_type="report", target_id=m["month"],
                     after={"department": dep, "to": emails, "ok": ok, "error": err})
        results.append({"department": dep, "to": emails, "ok": ok, "error": err})
    db.commit()
    return results
