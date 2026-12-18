"""Attendance planner for students: where they stand against the minimum, and what it takes to stay off the
defaulter list.

The arithmetic is pure (see `plan_numbers`) so it can be unit-tested; `build_plan` collects the inputs.
Upcoming classes come from the timetable when it is loaded ahead; otherwise they are projected from the
last two weeks of that course's timetable, repeated until the end of term, and marked as expected.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import day_bounds_utc, local, local_date, now
from backend.models import AttendanceRecord, Course, Enrollment, Session

ATTENDED = ("present", "late", "disputed")


def plan_numbers(attended: int, total: int, remaining: int, p: float) -> dict:
    """p is the minimum share (0.75). Returns what the student can skip or must attend."""
    pct = 100 * attended / total if total else None
    out = {"attended": attended, "total": total, "remaining": remaining,
           "percent": round(pct, 1) if pct is not None else None}
    # right now: how many in a row can be missed, or must be attended, to sit at the line
    if total == 0 or attended >= p * total:
        out["can_miss_now"] = math.floor((attended - p * total) / p + 1e-9) if total else 0
        out["must_attend_in_row"] = 0
    else:
        out["can_miss_now"] = 0
        out["must_attend_in_row"] = math.ceil((p * total - attended) / (1 - p) - 1e-9)
    # end of term
    need = max(0, math.ceil(p * (total + remaining) - attended - 1e-9))
    out["need_of_remaining"] = need
    out["can_miss_of_remaining"] = max(0, remaining - need)
    out["reachable"] = need <= remaining
    out["best_possible"] = round(100 * (attended + remaining) / (total + remaining), 1) if total + remaining else None
    out["if_attend_all"] = out["best_possible"]
    out["if_miss_all"] = round(100 * attended / (total + remaining), 1) if total + remaining else None
    return out


def status_of(n: dict, p: float) -> str:
    if n["total"] == 0:
        return "no_data"
    if not n["reachable"]:
        return "defaulter"
    if n["percent"] < 100 * p:
        return "at_risk"
    if n["percent"] < 100 * p + 5 or n["can_miss_of_remaining"] <= 1:
        return "borderline"
    return "safe"


def _hours(s: Session) -> float:
    return max(0.0, (s.end_ts - s.start_ts).total_seconds() / 3600)


def term_end(cfg: dict, today: date) -> date:
    v = cfg.get("term_end_date")
    if v:
        try:
            return date.fromisoformat(v)
        except ValueError:
            pass
    # not set: assume the term runs to the end of next month
    first_next = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    return (first_next + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _upcoming(db: DbSession, course_ids: list[str], t: datetime, end: date) -> dict[str, list[dict]]:
    """Upcoming classes per course: real future sessions, else a projection of the last 14 days."""
    _, end_b = day_bounds_utc(end)
    out: dict[str, list[dict]] = defaultdict(list)
    real = db.execute(select(Session).where(Session.course_id.in_(course_ids), Session.start_ts > t,
                                            Session.start_ts < end_b, Session.status != "cancelled")
                      .order_by(Session.start_ts)).scalars().all()
    for s in real:
        out[s.course_id].append({"start": s.start_ts, "end": s.end_ts, "kind": s.kind, "expected": False})
    missing = [c for c in course_ids if c not in out]
    if missing:
        latest = dict(db.execute(select(Session.course_id, Session.start_ts).where(Session.course_id.in_(missing))
                                 .order_by(Session.course_id, Session.start_ts.desc())
                                 .distinct(Session.course_id)).all())
        for cid, last in latest.items():
            tmpl = db.execute(select(Session).where(Session.course_id == cid, Session.status != "cancelled",
                                                    Session.start_ts > last - timedelta(days=14),
                                                    Session.start_ts <= last)).scalars().all()
            for s in tmpl:
                k = 1
                while True:
                    st = s.start_ts + timedelta(days=14 * k)
                    if st >= end_b:
                        break
                    if st > t:
                        out[cid].append({"start": st, "end": s.end_ts + timedelta(days=14 * k), "kind": s.kind,
                                         "expected": True})
                    k += 1
            out[cid].sort(key=lambda x: x["start"])
    return out


def build_plan(db: DbSession, person_id: str, cfg: dict) -> dict:
    p = float(cfg.get("min_attendance_percent", 75)) / 100
    t = now()
    today = local_date(t)
    end = term_end(cfg, today)
    course_ids = [c for (c,) in db.execute(select(Enrollment.course_id).where(Enrollment.person_id == person_id))]
    courses = {c.id: c for c in db.execute(select(Course).where(Course.id.in_(course_ids))).scalars()}
    past = defaultdict(lambda: {"attended": 0, "total": 0, "h_att": 0.0, "h_total": 0.0, "late": 0, "excused": 0,
                                "left_early": 0})
    for r, s in db.execute(select(AttendanceRecord, Session).join(Session, Session.id == AttendanceRecord.session_id)
                           .where(AttendanceRecord.person_id == person_id)):
        x = past[s.course_id]
        if r.status == "excused":
            x["excused"] += 1
            continue
        x["total"] += 1
        x["h_total"] += _hours(s)
        if r.status in ATTENDED:
            x["attended"] += 1
            x["h_att"] += _hours(s)
            x["late"] += r.status == "late"
            x["left_early"] += bool((r.signals or {}).get("left_early"))
    upcoming = _upcoming(db, list(courses), t, end)

    rows = []
    for cid, c in sorted(courses.items(), key=lambda kv: kv[1].code):
        x, up = past[cid], upcoming.get(cid, [])
        n = plan_numbers(x["attended"], x["total"], len(up), p)
        up_h = sum((u["end"] - u["start"]).total_seconds() / 3600 for u in up)
        need_h = max(0.0, p * (x["h_total"] + up_h) - x["h_att"])
        st = status_of(n, p)
        # which classes to attend next: enough to get back above the line now, else the next few
        k = n["must_attend_in_row"] if st == "at_risk" else min(n["need_of_remaining"], 3) if st == "defaulter" else 3
        nxt = [{"date": str(local_date(u["start"])), "day": local(u["start"]).strftime("%a %d %b"),
                "time": local(u["start"]).strftime("%H:%M"), "kind": u["kind"], "expected": u["expected"]}
               for u in up[:min(max(k, 1), 6) if up else 0]]
        rows.append({"course_id": cid, "code": c.code, "name": c.name, "status": st, **n,
                     "late": x["late"], "excused": x["excused"], "left_early": x["left_early"],
                     "hours_attended": round(x["h_att"], 1), "hours_total": round(x["h_total"], 1),
                     "hours_remaining": round(up_h, 1), "hours_needed": round(need_h, 1),
                     "projected": any(u["expected"] for u in up), "next_classes": nxt,
                     "advice": advice(c.code, st, n, nxt, p, need_h)})
    att = sum(r["attended"] for r in rows)
    tot = sum(r["total"] for r in rows)
    rem = sum(r["remaining"] for r in rows)
    overall = plan_numbers(att, tot, rem, p)
    overall_status = status_of(overall, p)
    worst = [r for r in rows if r["status"] in ("defaulter", "at_risk")]
    return {"threshold": round(100 * p), "term_end": str(end), "term_end_set": bool(cfg.get("term_end_date")),
            "today": str(today), "overall": {**overall, "status": overall_status,
                                             "hours_attended": round(sum(r["hours_attended"] for r in rows), 1),
                                             "hours_total": round(sum(r["hours_total"] for r in rows), 1),
                                             "hours_needed": round(sum(r["hours_needed"] for r in rows), 1)},
            "headline": headline(overall_status, overall, worst, p), "courses": rows}


def _cls(n: int) -> str:
    return f"{n} class" if n == 1 else f"{n} classes"


def advice(code: str, st: str, n: dict, nxt: list[dict], p: float, need_h: float) -> str:
    line = round(100 * p)
    when = f" (next: {nxt[0]['day']} {nxt[0]['time']})" if nxt else ""
    if st == "no_data":
        return f"No {code} classes recorded yet."
    if st == "defaulter":
        return (f"Even if you attend every remaining {code} class you reach {n['best_possible']}%, below {line}%. "
                "Talk to your class teacher or HOD now about medical/OD leave or condonation.")
    if st == "at_risk":
        return (f"Attend the next {_cls(n['must_attend_in_row'])} of {code} in a row to get back to {line}%{when}. "
                f"By end of term you need {n['need_of_remaining']} of the {n['remaining']} left "
                f"(about {need_h:.0f} h).")
    if n["can_miss_now"] == 0:
        return (f"No room to miss: skipping the next {code} class takes you below {line}%{when}. "
                f"Attend at least {n['need_of_remaining']} of the {n['remaining']} left.")
    return (f"You can miss {_cls(n['can_miss_now'])} of {code} right now and still stay at {line}%. "
            f"Over the rest of term, attend at least {n['need_of_remaining']} of the {n['remaining']} left "
            f"(you can miss {n['can_miss_of_remaining']}).")


def headline(st: str, n: dict, worst: list[dict], p: float) -> str:
    line = round(100 * p)
    if st == "no_data":
        return "No classes recorded yet."
    if worst:
        names = ", ".join(r["code"] for r in worst[:3]) + (" and more" if len(worst) > 3 else "")
        d = [r for r in worst if r["status"] == "defaulter"]
        if d:
            return (f"You are below {line}% in {len(worst)} course(s) ({names}); "
                    f"{len(d)} can no longer reach {line}% this term without leave or condonation.")
        return f"You are below {line}% in {names}. The plan below shows the classes to attend to get back."
    if st == "borderline":
        return f"You're just above {line}% overall. Keep attending: there is little room to miss classes."
    return f"You're on track: {n['percent']}% overall, above the {line}% minimum in every course."
