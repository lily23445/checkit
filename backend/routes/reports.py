import csv
import io
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.db import get_db
from backend.core.security import STAFF, require
from backend.core.timeutil import day_bounds_utc, local_date, now
from backend.detection.types import RULE_LABELS
from backend.models import AttendanceRecord, Course, Flag, Person, Session, User

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _range(period: str, start: str | None, end: str | None):
    e = date.fromisoformat(end) if end else local_date(now())
    s = date.fromisoformat(start) if start else e - timedelta(days=6 if period == "weekly" else 29)
    return s, e


def _csv(rows: list[dict], name: str):
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={name}.csv"})


@router.get("/attendance")
def attendance_report(period: str = "monthly", start: str | None = None, end: str | None = None,
                      group_id: str | None = None, department: str | None = None, threshold: float = 75,
                      format: str = "json", db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    s, e = _range(period, start, end)
    a, _ = day_bounds_utc(s)
    _, b = day_bounds_utc(e)
    q = (select(AttendanceRecord.person_id, AttendanceRecord.status, AttendanceRecord.strength, Session.course_id)
         .join(Session, Session.id == AttendanceRecord.session_id)
         .where(Session.start_ts >= a, Session.start_ts < b))
    persons = {p.id: p for p in db.execute(select(Person)).scalars()}
    courses = {c.id: c for c in db.execute(select(Course)).scalars()}
    agg = defaultdict(lambda: {"total": 0, "attended": 0, "late": 0, "excused": 0, "weak": 0, "disputed": 0})
    for r in db.execute(q):
        p = persons.get(r.person_id)
        if not p or p.role not in ("student", "employee"):
            continue
        if group_id and p.group_id != group_id:
            continue
        if department and p.department != department:
            continue
        x = agg[r.person_id]
        if r.status == "excused":
            x["excused"] += 1
            continue
        x["total"] += 1
        if r.status in ("present", "late", "disputed"):
            x["attended"] += 1
            x["late"] += r.status == "late"
            x["disputed"] += r.status == "disputed"
            x["weak"] += r.strength == "weak"
    rows = []
    for pid, x in agg.items():
        p = persons[pid]
        pct = round(100 * x["attended"] / x["total"], 1) if x["total"] else None
        rows.append({"person_id": p.external_id, "name": p.name, "department": p.department, "group": p.group_id,
                     "sessions": x["total"], "attended": x["attended"], "percent": pct, "late": x["late"],
                     "excused": x["excused"], "weak_evidence_marks": x["weak"], "disputed": x["disputed"],
                     "below_threshold": pct is not None and pct < threshold})
    rows.sort(key=lambda r: (r["group"] or "", r["name"]))
    if format == "csv":
        return _csv(rows, f"attendance_{s}_{e}")
    total = sum(r["sessions"] for r in rows)
    att = sum(r["attended"] for r in rows)
    return {"start": str(s), "end": str(e), "threshold": threshold, "people": len(rows),
            "overall_percent": round(100 * att / total, 1) if total else None,
            "below_threshold": sum(r["below_threshold"] for r in rows), "rows": rows}


@router.get("/flags")
def flags_report(period: str = "monthly", start: str | None = None, end: str | None = None, format: str = "json",
                 db: DbSession = Depends(get_db), user: User = Depends(require("reviewer", "oversight"))):
    s, e = _range(period, start, end)
    persons = {p.id: p for p in db.execute(select(Person)).scalars()}
    rows = []
    for f in db.execute(select(Flag).order_by(Flag.created_at)).scalars():
        if f.day and not (str(s) <= f.day <= str(e)):
            continue
        rows.append({"flag_id": f.id, "day": f.day, "rule": f.rule_or_model, "rule_label": RULE_LABELS.get(f.rule_or_model),
                     "people": "; ".join(persons[p].name for p in f.person_ids if p in persons),
                     "severity": f.severity, "confidence": f.confidence, "status": f.status,
                     "dismiss_reason": f.dismiss_reason_code, "reason": f.reason})
    if format == "csv":
        return _csv(rows, f"irregularities_{s}_{e}")
    by_rule = defaultdict(lambda: defaultdict(int))
    for r in rows:
        by_rule[r["rule"]][r["status"]] += 1
    return {"start": str(s), "end": str(e), "total": len(rows),
            "by_rule": [{"rule": k, "label": RULE_LABELS.get(k, k), **v} for k, v in sorted(by_rule.items())],
            "rows": rows[-500:]}
