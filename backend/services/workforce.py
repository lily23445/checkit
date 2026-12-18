"""Workforce timesheets for organization tenants.

Colleges count classes against a minimum share (see planner.py). Companies work differently: an employee
works a shift, and what matters is when they punched in and out, how many hours that makes, whether they were
late or left early, overtime, approved leave, and how many days are unpaid (loss of pay, LOP).

`classify_day` is pure so it can be unit-tested; `build_timesheet` collects the inputs for one month.
Every number comes from the tenant's `workforce` policy (editable in Setup).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.config import DEFAULT_TENANT_CONFIG
from backend.core.timeutil import day_bounds_utc, local_date, now, tz
from backend.models import AttendanceRecord, EntryLog, LeaveException, Person, Session

PAID_LEAVE = {"sick", "casual", "earned", "comp_off", "medical"}
ON_DUTY = {"od", "wfh"}  # working, just not on site: paid and counted as present
DEFAULT_POLICY = DEFAULT_TENANT_CONFIG["workforce"]


def policy_of(cfg: dict) -> dict:
    return {**DEFAULT_POLICY, **(cfg.get("workforce") or {})}


def _hm(s: str) -> time:
    h, m = (int(x) for x in str(s).split(":"))
    return time(h, m)


def classify_day(first_in: datetime | None, last_out: datetime | None, shift_start: datetime,
                 shift_end: datetime, pol: dict, leave: str | None = None, weekly_off: bool = False,
                 seen_in_session: bool = False) -> dict:
    """One employee, one day. Returns status, hours, late/early minutes, overtime and LOP (0, 0.5 or 1)."""
    out = {"status": "absent", "in": first_in, "out": last_out, "hours": None, "late_min": 0, "early_min": 0,
           "overtime_h": 0.0, "lop": 0.0, "late": False, "early": False, "missing_punch": False, "leave": leave}
    if leave in ON_DUTY:
        return {**out, "status": "on_duty"}
    if leave:
        return {**out, "status": "leave", "lop": 0.0 if leave in PAID_LEAVE else 1.0}
    if first_in is None:
        if seen_in_session:  # housing residents etc.: marked at work but no gate wired
            return {**out, "status": "present_no_punch"}
        if weekly_off:
            return {**out, "status": "weekly_off"}
        return {**out, "lop": 1.0}
    grace = timedelta(minutes=pol["grace_minutes"])
    if first_in > shift_start + grace:
        out["late"], out["late_min"] = True, round((first_in - shift_start).total_seconds() / 60)
    if last_out is None or last_out <= first_in:
        # punched in, never out: count the day, ask for regularization
        return {**out, "status": "missing_punch", "missing_punch": True, "out": None}
    hours = (last_out - first_in).total_seconds() / 3600
    out["hours"] = round(hours, 2)
    if last_out < shift_end - timedelta(minutes=pol["early_leave_minutes"]):
        out["early"], out["early_min"] = True, round((shift_end - last_out).total_seconds() / 60)
    out["overtime_h"] = round(max(0.0, hours - pol["overtime_after_hours"]), 2)
    if weekly_off:
        out["overtime_h"] = round(hours, 2)  # all hours on an off day are overtime
        return {**out, "status": "weekly_off_worked"}
    if hours < pol["half_day_hours"]:
        return {**out, "status": "short_hours", "lop": 1.0}
    if hours < pol["full_day_hours"]:
        return {**out, "status": "half_day", "lop": 0.5}
    return {**out, "status": "late" if out["late"] else "present"}


def summarize(days: list[dict], pol: dict) -> dict:
    """Month totals for one employee from their classified days."""
    working = [d for d in days if d["status"] not in ("weekly_off", "weekly_off_worked")]
    lates = sum(d["late"] for d in days)
    late_lop = 0.5 * (lates // max(1, int(pol["late_marks_per_half_day"])))
    lop = sum(d["lop"] for d in days) + late_lop
    count = lambda *st: sum(d["status"] in st for d in days)
    hours = [d["hours"] for d in days if d["hours"] is not None]
    s = {
        "working_days": len(working),
        "present": count("present", "late", "missing_punch", "present_no_punch", "on_duty"),
        "half_days": count("half_day"), "absent": count("absent", "short_hours"),
        "leave": count("leave"), "on_duty": count("on_duty"), "weekly_off_worked": count("weekly_off_worked"),
        "late_marks": lates, "early_leaves": sum(d["early"] for d in days),
        "missing_punches": sum(d["missing_punch"] for d in days),
        "hours": round(sum(hours), 1), "avg_hours": round(sum(hours) / len(hours), 2) if hours else None,
        "overtime_h": round(sum(d["overtime_h"] for d in days), 1),
        "late_lop": late_lop, "lop_days": lop,
    }
    s["payable_days"] = max(0.0, len(working) - lop)
    s["attendance_percent"] = round(100 * (len(working) - lop) / len(working), 1) if working else None
    alerts = []
    if lates >= pol["habitual_late_alert"]:
        alerts.append({"kind": "habitual_late", "text": f"{lates} late marks this month ({late_lop:g} day LOP)"})
    if s["overtime_h"] >= pol["overtime_alert_hours"]:
        alerts.append({"kind": "overtime", "text": f"{s['overtime_h']:g} h overtime this month — check workload or padded hours"})
    if s["missing_punches"] >= pol["missing_punch_alert"]:
        alerts.append({"kind": "missing_punch", "text": f"{s['missing_punches']} days without an exit punch — needs regularization"})
    if s["absent"] >= 3:
        alerts.append({"kind": "absent", "text": f"{s['absent']} unpaid absences"})
    s["alerts"] = alerts
    return s


def _month_bounds(y: int, m: int) -> tuple[date, date]:
    first = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def build_timesheet(db: DbSession, tenant_id: str, cfg: dict, y: int, m: int, department: str | None = None,
                    person_id: str | None = None, with_days: bool = False) -> dict:
    pol = policy_of(cfg)
    first, last = _month_bounds(y, m)
    today = local_date(now())
    last_eff = min(last, today - timedelta(days=1)) if last >= today else last
    lo, _ = day_bounds_utc(first)
    _, hi = day_bounds_utc(max(first, last_eff))

    q = select(Person).where(Person.tenant_id == tenant_id, Person.role == "employee")
    if department:
        q = q.where(Person.department == department)
    if person_id:
        q = q.where(Person.id == person_id)
    people = list(db.execute(q.order_by(Person.department, Person.name)).scalars())
    pids = [p.id for p in people]

    punches: dict = defaultdict(lambda: defaultdict(list))
    data_days: set[date] = set()
    for e in db.execute(select(EntryLog).where(EntryLog.tenant_id == tenant_id, EntryLog.ts >= lo, EntryLog.ts < hi)).scalars():
        d = local_date(e.ts)
        data_days.add(d)
        if e.person_id in pids or not pids:
            punches[e.person_id][d].append(e)
    seen: dict = defaultdict(set)
    if pids:
        rows = db.execute(select(AttendanceRecord.person_id, Session.start_ts).join(Session, Session.id == AttendanceRecord.session_id)
                          .where(Session.tenant_id == tenant_id, Session.start_ts >= lo, Session.start_ts < hi,
                                 AttendanceRecord.status.in_(("present", "late", "disputed")))).all()
        for pid, st in rows:
            seen[pid].add(local_date(st))
            data_days.add(local_date(st))
    leaves: dict = defaultdict(list)
    for x in db.execute(select(LeaveException).where(LeaveException.tenant_id == tenant_id, LeaveException.status == "approved",
                                                     LeaveException.end_ts >= lo, LeaveException.start_ts < hi)).scalars():
        leaves[x.person_id].append(x)

    # Only days the system has data for (the deployment may have started mid-month); off days are always listed.
    days, d = [], first
    while d <= last_eff:
        if d in data_days or d.weekday() in pol["weekly_off"]:
            days.append(d)
        d += timedelta(days=1)
    s_t, e_t = _hm(pol["shift_start"]), _hm(pol["shift_end"])

    rows, totals = [], defaultdict(float)
    alert_count = defaultdict(int)
    for p in people:
        per_day = []
        for d in days:
            ss = _local_dt(d, s_t)
            se = _local_dt(d, e_t)
            ev = sorted(punches[p.id].get(d, []), key=lambda e: e.ts)
            ins = [e.ts for e in ev if e.direction == "in"]
            outs = [e.ts for e in ev if e.direction == "out"]
            lv = next((x.type for x in leaves.get(p.id, []) if x.type != "late_permitted"
                       and x.start_ts <= se and x.end_ts >= ss), None)
            late_ok = any(x.type == "late_permitted" and x.start_ts <= se and x.end_ts >= ss for x in leaves.get(p.id, []))
            c = classify_day(ins[0] if ins else None, outs[-1] if outs else None, ss, se, pol, leave=lv,
                             weekly_off=d.weekday() in pol["weekly_off"], seen_in_session=d in seen[p.id])
            if late_ok and c["late"]:
                c = {**c, "late": False, "late_min": 0, "late_excused": True}
                if c["status"] == "late":
                    c["status"] = "present"
            per_day.append({**c, "day": str(d)})
        s = summarize(per_day, pol)
        row = {"person_id": p.id, "employee_id": p.external_id, "name": p.name, "department": p.department,
               "team": p.group_id, **s}
        if with_days:
            row["days"] = [{**x, "in": _iso(x["in"]), "out": _iso(x["out"])} for x in per_day]
        rows.append(row)
        for k in ("present", "half_days", "absent", "leave", "late_marks", "early_leaves", "missing_punches",
                  "overtime_h", "lop_days", "payable_days", "working_days"):
            totals[k] += s[k]
        for a in s["alerts"]:
            alert_count[a["kind"]] += 1
    wd = totals["working_days"]
    return {
        "month": f"{y:04d}-{m:02d}", "from": str(first), "to": str(last_eff), "partial": last_eff < last,
        "days_counted": len([d for d in days if d.weekday() not in pol["weekly_off"]]),
        "policy": pol, "department": department, "employees": len(rows),
        "totals": {k: round(v, 1) for k, v in totals.items()},
        "attendance_percent": round(100 * (wd - totals["lop_days"]) / wd, 1) if wd else None,
        "alerts": dict(alert_count), "rows": rows,
    }


def _local_dt(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=tz())


def _iso(ts):
    return ts.isoformat() if ts else None


PAYROLL_COLUMNS = ["employee_id", "name", "department", "team", "working_days", "present", "half_days", "absent",
                   "leave", "on_duty", "late_marks", "late_lop", "early_leaves", "missing_punches", "hours",
                   "overtime_h", "lop_days", "payable_days", "attendance_percent"]
