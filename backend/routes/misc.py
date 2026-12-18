"""Exceptions (leave / OD), subject self-service (/me), audit log."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import REVIEWERS, current_user, require
from backend.core.timeutil import local_date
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
