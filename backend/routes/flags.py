from backend.core.dbtypes import json_has
"""Review workflow: prioritized case queue, evidence, confirm / dismiss / reopen, bulk actions, audit."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import REVIEWERS, STAFF, current_user, require
from backend.core.timeutil import now
from backend.detection import engine
from backend.detection.context import load_day
from backend.models import Case, Flag, LeaveException, Person, Session, Suppression, User
from backend.reconcile import attendance_record
from backend.routes.common import case_out, flag_out
from backend.schemas import BulkReviewIn, ReviewIn

router = APIRouter(prefix="/api", tags=["flags"])

DISMISS_REASONS = {"legit_exception": "Legitimate exception (leave / OD / permission)",
                   "device_issue": "Device or gate issue", "data_error": "Data error / wrong import",
                   "false_positive_rule": "Rule fired wrongly", "other": "Other (see note)"}


def _visible(q, user: User):
    q = q.where(Case.tenant_id == user.tenant_id)
    if user.role in ("admin", "oversight"):
        return q
    # reviewers: their department, never capturer-implicating cases (those go to oversight)
    return q.where(Case.assigned_role == "reviewer",
                   or_(Case.department == user.department, Case.department.is_(None)))


def _check_conflict(user: User, person_ids: list[str]):
    if user.person_id and user.person_id in person_ids:
        raise HTTPException(403, "Conflict of interest: you cannot review a case that involves you.")


@router.get("/cases")
def list_cases(status: str = "open", severity: str | None = None, rule: str | None = None,
               department: str | None = None, person_id: str | None = None, day: str | None = None,
               q: str | None = None, limit: int = Query(50, le=500), offset: int = 0,
               db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    stmt = _visible(select(Case), user)
    if status != "all":
        stmt = stmt.where(Case.status == status)
    if severity:
        stmt = stmt.where(Case.max_severity.in_(severity.split(",")))
    if department:
        stmt = stmt.where(Case.department == department)
    if day:
        stmt = stmt.where(Case.day == day)
    if person_id:
        stmt = stmt.where(json_has(Case.person_ids, person_id))
    if rule:
        sub = select(Flag.case_id).where(Flag.rule_or_model.in_(rule.split(",")))
        stmt = stmt.where(Case.id.in_(sub))
    if q:
        stmt = stmt.where(Case.title.ilike(f"%{q}%"))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar()
    order = [Case.severity_rank.desc(), Case.ml_score.desc().nulls_last(), Case.confidence.desc(), Case.updated_at.desc()]
    rows = db.execute(stmt.order_by(*order)
                      .limit(limit).offset(offset)).scalars().all()
    flags = {}
    for f in db.execute(select(Flag).where(Flag.tenant_id == user.tenant_id,
                                          Flag.case_id.in_([c.id for c in rows] or ["-"]))).scalars():
        flags.setdefault(f.case_id, []).append(f)
    pids = {p for c in rows for p in c.person_ids}
    persons = {p.id: p for p in db.execute(select(Person).where(
        Person.tenant_id == user.tenant_id, Person.id.in_(pids or ["-"]))).scalars()}
    out = []
    for c in rows:
        d = case_out(c, persons)
        fl = flags.get(c.id, [])
        d["rules"] = sorted({f.rule_or_model for f in fl})
        top = max(fl, key=lambda f: (f.confidence, f.severity == "high"), default=None)
        d["headline"] = top.reason if top else c.title
        d["stale"] = all((f.evidence or {}).get("stale") for f in fl) if fl else False
        out.append(d)
    return {"total": total, "items": out}


@router.get("/cases/summary")
def cases_summary(db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    stmt = _visible(select(Case.max_severity, Case.status, func.count()), user).group_by(Case.max_severity, Case.status)
    res = {"open": {"high": 0, "med": 0, "low": 0}, "confirmed": 0, "dismissed": 0}
    for sev, st, n in db.execute(stmt):
        if st == "open":
            res["open"][sev] = n
        elif st in ("confirmed", "dismissed"):
            res[st] += n
    return res


@router.get("/cases/{case_id}")
def get_case(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    c = db.get(Case, case_id)
    if not c or c.tenant_id != user.tenant_id:
        raise HTTPException(404)
    flags = list(db.execute(select(Flag).where(
        Flag.tenant_id == user.tenant_id, Flag.case_id == c.id).order_by(Flag.confidence.desc())).scalars())
    persons = {p.id: p for p in db.execute(select(Person).where(
        Person.tenant_id == user.tenant_id, Person.id.in_(c.person_ids or ["-"]))).scalars()}
    d = case_out(c, persons, flags)
    d["dismiss_reasons"] = DISMISS_REASONS
    d["conflict_of_interest"] = bool(user.person_id and user.person_id in c.person_ids)
    sids = {f.session_id for f in flags if f.session_id}
    d["sessions"] = {s.id: {"start_ts": s.start_ts.isoformat(), "end_ts": s.end_ts.isoformat(), "title": s.title}
                     for s in db.execute(select(Session).where(
                         Session.tenant_id == user.tenant_id, Session.id.in_(sids or ["-"]))).scalars()}
    try:
        from backend.detection import risk_model
        d["ml_explanation"] = risk_model.explain(db, c)
    except Exception:
        d["ml_explanation"] = []
    return d


@router.get("/cases/{case_id}/summary")
def case_summary(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    """Plain-language summary + suggested next step. Wording only: detection and scores are unchanged."""
    from backend.services.case_summary import summarize
    c = db.get(Case, case_id)
    if not c or c.tenant_id != user.tenant_id:
        raise HTTPException(404, "That case doesn't exist.")
    d = get_case(case_id, db, user)
    return summarize(d)


@router.get("/cases/{case_id}/evidence-pack")
def evidence_pack(case_id: str, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    """Zip of the case: printable summary, evidence CSV, flags, audit trail and a SHA-256 manifest."""
    from fastapi.responses import Response
    from backend.services.evidence_pack import build_pack
    c = db.get(Case, case_id)
    if not c or c.tenant_id != user.tenant_id:
        raise HTTPException(404, "That case doesn't exist.")
    data, digest = build_pack(db, c, user)
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="case.evidence_export",
                 target_type="case", target_id=c.id, after={"summary_sha256": digest})
    db.commit()
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename=evidence_{c.id}.zip"})


def _recompute_days(db, tenant_id: str, days: set[str]):
    for d in days:
        if d:
            ctx = load_day(db, tenant_id, date.fromisoformat(d))
            attendance_record.compute(ctx, db)


def _apply(db, user: User, f: Flag, action: str, reason_code=None, note=None):
    _check_conflict(user, f.person_ids)
    before = {"status": f.status, "dismiss_reason_code": f.dismiss_reason_code}
    if action == "confirm":
        f.status, f.dismiss_reason_code = "confirmed", None
    elif action == "dismiss":
        if not reason_code:
            raise HTTPException(422, "A dismiss reason is required")
        f.status, f.dismiss_reason_code = "dismissed", reason_code
    elif action == "reopen":
        f.status, f.dismiss_reason_code = "open", None
    f.reviewer_id, f.reviewed_at, f.updated_at = user.id, now(), now()
    f.version += 1
    if note:
        f.notes = (f.notes or []) + [{"by": user.name, "type": "review_note", "at": now().isoformat(), "text": note}]
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action=f"flag.{action}",
                 target_type="flag", target_id=f.id, before=before,
                 after={"status": f.status, "dismiss_reason_code": f.dismiss_reason_code}, note=note)


class NoteIn(BaseModel):
    text: str


@router.post("/flags/{flag_id}/note")
def add_note(flag_id: str, body: NoteIn, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    f = db.get(Flag, flag_id)
    if not f:
        raise HTTPException(404)
    if user.role == "subject" and user.person_id not in f.person_ids:
        raise HTTPException(403)
    kind = "appeal" if user.role == "subject" else "review_note"
    f.notes = (f.notes or []) + [{"by": user.name, "type": kind, "at": now().isoformat(), "text": body.text[:2000]}]
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action=f"flag.{kind}",
                 target_type="flag", target_id=f.id, note=body.text[:500])
    db.commit()
    return flag_out(f)


@router.post("/flags/{flag_id}/{action}")
def review_flag(flag_id: str, action: str, body: ReviewIn, db: DbSession = Depends(get_db),
                user: User = Depends(require(*REVIEWERS))):
    if action not in ("confirm", "dismiss", "reopen"):
        raise HTTPException(404)
    f = db.get(Flag, flag_id)
    if not f:
        raise HTTPException(404)
    if body.version is not None and body.version != f.version:
        raise HTTPException(409, "This flag was changed by someone else. Reload and try again.")
    _apply(db, user, f, action, body.reason_code, body.note)
    if action == "dismiss" and body.create_exception:
        _exception_from_review(db, user, f, body.create_exception)
    engine.refresh_cases(db, {f.case_id})
    _recompute_days(db, user.tenant_id, {f.day})
    db.commit()
    return flag_out(f)


def _exception_from_review(db, user, f: Flag, spec: dict):
    for pid in f.person_ids:
        x = LeaveException(tenant_id=user.tenant_id, person_id=pid, type=spec.get("type", "other"),
                           start_ts=spec["start_ts"], end_ts=spec["end_ts"], status="approved",
                           note=spec.get("note") or f"Created while reviewing {f.id}", requested_by=user.id,
                           approved_by=user.id)
        db.add(x)
        db.flush()
        audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="exception.create",
                     target_type="exception", target_id=x.id, after={"type": x.type, "person_id": pid})


@router.post("/cases/{case_id}/{action}")
def review_case(case_id: str, action: str, body: ReviewIn, db: DbSession = Depends(get_db),
                user: User = Depends(require(*REVIEWERS))):
    return bulk(BulkReviewIn(case_ids=[case_id], action=action, reason_code=body.reason_code, note=body.note), db, user)


@router.post("/flags/bulk-action")
def bulk(body: BulkReviewIn, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    flags = []
    if body.case_ids:
        flags += list(db.execute(select(Flag).where(Flag.case_id.in_(body.case_ids))).scalars())
    if body.flag_ids:
        flags += list(db.execute(select(Flag).where(Flag.id.in_(body.flag_ids))).scalars())
    if not flags:
        raise HTTPException(404, "Nothing to update")
    for f in flags:
        if body.action != "reopen" and f.status != "open":
            continue
        _apply(db, user, f, body.action, body.reason_code, body.note)
    engine.refresh_cases(db, {f.case_id for f in flags})
    _recompute_days(db, user.tenant_id, {f.day for f in flags})
    db.commit()
    return {"updated": len(flags)}


@router.get("/flags")
def list_flags(severity: str | None = None, status: str | None = None, rule: str | None = None,
               limit: int = 100, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    stmt = select(Flag)
    if severity:
        stmt = stmt.where(Flag.severity == severity)
    if status:
        stmt = stmt.where(Flag.status == status)
    if rule:
        stmt = stmt.where(Flag.rule_or_model == rule)
    return [flag_out(f) for f in db.execute(stmt.order_by(Flag.created_at.desc()).limit(limit)).scalars()]


@router.get("/suppressions")
def list_suppressions(day: str | None = None, rule: str | None = None, limit: int = 100, offset: int = 0,
                      db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    stmt = select(Suppression)
    if day:
        stmt = stmt.where(Suppression.day == day)
    if rule:
        stmt = stmt.where(Suppression.rule == rule)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar()
    by_reason = dict(db.execute(select(Suppression.reason, func.count()).group_by(Suppression.reason)).all())
    rows = db.execute(stmt.order_by(Suppression.id.desc()).limit(limit).offset(offset)).scalars()
    return {"total": total, "by_reason": by_reason,
            "items": [{"id": s.id, "rule": s.rule, "reason": s.reason, "detail": s.detail, "day": s.day,
                       "person_ids": s.person_ids} for s in rows]}
