"""Exceptions (leave / OD), subject self-service (/me), audit log."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import REVIEWERS, current_user, require
from backend.core.timeutil import local_date, now
from backend.detection import engine
from backend.models import AuditLog, LeaveException, Person, User
from backend.routes.common import iso
from backend.routes.people import person_attendance
from backend.schemas import ExceptionIn

router = APIRouter(prefix="/api", tags=["exceptions", "me", "audit"])


def exc_out(db, x: LeaveException) -> dict:
    p = db.get(Person, x.person_id)
    return {"id": x.id, "person_id": x.person_id, "person": p.name if p else x.person_id, "type": x.type,
            "start_ts": iso(x.start_ts), "end_ts": iso(x.end_ts), "status": x.status, "note": x.note,
            "approved_by": x.approved_by, "created_at": iso(x.created_at)}


@router.get("/exceptions")
def list_exceptions(status: str | None = None, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    stmt = select(LeaveException)
    if status:
        stmt = stmt.where(LeaveException.status == status)
    return [exc_out(db, x) for x in db.execute(stmt.order_by(LeaveException.created_at.desc()).limit(200)).scalars()]


@router.post("/exceptions")
def create_exception(body: ExceptionIn, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    pid = user.person_id if user.role == "subject" else (body.person_id or user.person_id)
    if not pid:
        raise HTTPException(422, "person_id required")
    if body.end_ts <= body.start_ts:
        raise HTTPException(422, "End must be after start")
    auto = user.role in ("reviewer", "oversight", "admin")
    x = LeaveException(tenant_id=user.tenant_id, person_id=pid, type=body.type, start_ts=body.start_ts,
                       end_ts=body.end_ts, note=body.note, requested_by=user.id,
                       status="approved" if auto else "pending", approved_by=user.id if auto else None)
    db.add(x)
    db.flush()
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="exception.request",
                 target_type="exception", target_id=x.id, after={"type": x.type, "status": x.status})
    if auto:
        _reevaluate(db, user, x)
    db.commit()
    return exc_out(db, x)


def _reevaluate(db, user, x: LeaveException):
    d = local_date(x.start_ts)
    while d <= local_date(x.end_ts) and d <= local_date(x.start_ts) + timedelta(days=14):
        engine.evaluate_day(db, user.tenant_id, d, mode="full")
        d += timedelta(days=1)


@router.post("/exceptions/{xid}/{action}")
def decide_exception(xid: str, action: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    x = db.get(LeaveException, xid)
    if not x or action not in ("approve", "reject"):
        raise HTTPException(404)
    if user.person_id == x.person_id:
        raise HTTPException(403, "Conflict of interest")
    before = {"status": x.status}
    x.status = "approved" if action == "approve" else "rejected"
    x.approved_by = user.id
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action=f"exception.{action}",
                 target_type="exception", target_id=x.id, before=before, after={"status": x.status})
    if x.status == "approved":
        _reevaluate(db, user, x)
    db.commit()
    return exc_out(db, x)


@router.get("/me/attendance")
def my_attendance(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    if not user.person_id:
        raise HTTPException(404, "No person record")
    return person_attendance(db, user.person_id, include_flags=True, subject_view=True)


@router.get("/me/planner")
def my_planner(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    """What the student must attend (or can miss) to stay above the minimum, per course."""
    from backend.core.tenancy import tenant_config
    from backend.services.planner import build_plan
    if not user.person_id:
        raise HTTPException(404, "Your account is not linked to a student record.")
    return build_plan(db, user.person_id, tenant_config(db, user.tenant_id))


@router.get("/people/{pid}/planner")
def person_planner(pid: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS, "capturer"))):
    from backend.core.tenancy import tenant_config
    from backend.services.planner import build_plan
    return build_plan(db, pid, tenant_config(db, user.tenant_id))


@router.get("/audit")
def audit_log(target_id: str | None = None, limit: int = 100, db: DbSession = Depends(get_db),
              user: User = Depends(require("oversight", "reviewer"))):
    stmt = select(AuditLog)
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    rows = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit)).scalars()
    return [{"id": a.id, "actor": a.actor_name, "action": a.action, "target_type": a.target_type,
             "target_id": a.target_id, "before": a.before, "after": a.after, "note": a.note, "at": iso(a.at),
             "hash": a.hash[:12]} for a in rows]


@router.get("/audit/verify")
def audit_verify(db: DbSession = Depends(get_db), user: User = Depends(require("oversight", "reviewer"))):
    return audit.verify_chain(db)


# ---------- institution event calendar (strike, rain day, festival, holiday) ----------

CAL_KINDS = ("holiday", "strike", "weather", "festival", "exam", "event", "other")


class CalendarIn(BaseModel):
    start_date: date
    end_date: date
    kind: str = "other"
    title: str
    department: str | None = None
    effect: str = "excuse_absences"  # excuse_absences | no_classes
    note: str | None = None


def cal_out(c) -> dict:
    return {"id": c.id, "start_date": c.start_date, "end_date": c.end_date, "kind": c.kind, "title": c.title,
            "department": c.department, "effect": c.effect, "note": c.note, "active": c.active,
            "cancelled_sessions": len(c.cancelled_session_ids or []), "created_at": iso(c.created_at)}


def _cal_sessions(db, c):
    from backend.core.timeutil import day_bounds_utc
    from backend.models import Course, Session
    a, _ = day_bounds_utc(date.fromisoformat(c.start_date))
    _, b = day_bounds_utc(date.fromisoformat(c.end_date))
    q = select(Session).where(Session.tenant_id == c.tenant_id, Session.start_ts >= a, Session.start_ts < b)
    if c.department:
        q = q.join(Course, Course.id == Session.course_id).where(Course.department == c.department)
    return list(db.execute(q).scalars())


def _cal_reevaluate(db, user, c):
    d, end = date.fromisoformat(c.start_date), date.fromisoformat(c.end_date)
    today = local_date(now())
    n = 0
    while d <= min(end, today) and n < 31:
        engine.evaluate_day(db, user.tenant_id, d, mode="full")
        d += timedelta(days=1)
        n += 1


@router.get("/calendar")
def list_calendar(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    from backend.models import CalendarEvent
    return [cal_out(c) for c in db.execute(select(CalendarEvent).where(
        CalendarEvent.tenant_id == user.tenant_id, CalendarEvent.active.is_(True))
        .order_by(CalendarEvent.start_date.desc()).limit(200)).scalars()]


@router.post("/calendar")
def create_calendar(body: CalendarIn, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    from backend.models import AttendanceRecord, CalendarEvent
    if body.end_date < body.start_date:
        raise HTTPException(422, "The end date must be on or after the start date.")
    if (body.end_date - body.start_date).days > 60:
        raise HTTPException(422, "One calendar entry can cover at most 60 days.")
    if body.kind not in CAL_KINDS:
        raise HTTPException(422, f"Kind must be one of: {', '.join(CAL_KINDS)}.")
    if body.effect not in ("excuse_absences", "no_classes"):
        raise HTTPException(422, "Effect must be excuse_absences or no_classes.")
    if not body.title.strip():
        raise HTTPException(422, "Give the day a name, for example 'Transport strike'.")
    c = CalendarEvent(tenant_id=user.tenant_id, start_date=str(body.start_date), end_date=str(body.end_date),
                      kind=body.kind, title=body.title.strip(), department=body.department or None,
                      effect=body.effect, note=body.note, created_by=user.id)
    db.add(c)
    db.flush()
    if c.effect == "no_classes":
        ids = []
        for s in _cal_sessions(db, c):
            if s.status != "cancelled":
                s.status = "cancelled"
                ids.append(s.id)
        c.cancelled_session_ids = ids
        if ids:  # derived rows for classes that did not happen
            db.execute(AttendanceRecord.__table__.delete().where(AttendanceRecord.session_id.in_(ids)))
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="calendar.create",
                 target_type="calendar", target_id=c.id, after=cal_out(c))
    _cal_reevaluate(db, user, c)
    db.commit()
    return cal_out(c)


@router.delete("/calendar/{cid}")
def delete_calendar(cid: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    from backend.models import CalendarEvent, Session
    c = db.get(CalendarEvent, cid)
    if not c or c.tenant_id != user.tenant_id or not c.active:
        raise HTTPException(404, "That calendar entry doesn't exist.")
    c.active = False
    t = now()
    for sid in c.cancelled_session_ids or []:
        s = db.get(Session, sid)
        if s and s.status == "cancelled":
            s.status = "ended" if s.end_ts <= t else "scheduled"
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="calendar.remove",
                 target_type="calendar", target_id=c.id, before=cal_out(c))
    db.flush()
    _cal_reevaluate(db, user, c)
    db.commit()
    return {"ok": True}
