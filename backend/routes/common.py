from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import local
from backend.detection.types import RULE_LABELS
from backend.models import Case, Course, Flag, Person, Room, Session, User


def iso(ts):
    return ts.isoformat() if ts else None


def person_out(p: Person) -> dict:
    return {"id": p.id, "external_id": p.external_id, "name": p.name, "role": p.role, "department": p.department,
            "group_id": p.group_id, "residence": p.residence, "work_mode": p.work_mode, "is_minor": p.is_minor,
            "guardian_consent": p.guardian_consent, "biometric_consent": p.biometric_consent}


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "department": u.department,
            "person_id": u.person_id}


def prefetch_session_refs(db: DbSession, sessions) -> list:
    """Load the courses, rooms and capturers of many sessions in 3 queries, so session_out's db.get calls
    hit the identity map instead of making one network round trip each (matters on hosted Postgres)."""
    from sqlalchemy import select
    keep = []  # the identity map holds objects weakly: the caller keeps this list alive
    for model, ids in ((Course, {s.course_id for s in sessions}), (Room, {s.room_id for s in sessions}),
                       (Person, {s.capturer_id for s in sessions})):
        ids.discard(None)
        if ids:
            keep += db.execute(select(model).where(model.id.in_(ids))).scalars().all()
    return keep


def session_out(db: DbSession, s: Session) -> dict:
    c = db.get(Course, s.course_id) if s.course_id else None
    r = db.get(Room, s.room_id) if s.room_id else None
    cap = db.get(Person, s.capturer_id) if s.capturer_id else None
    return {"id": s.id, "kind": s.kind, "course_id": s.course_id, "course_code": c.code if c else None,
            "course_name": c.name if c else s.title, "group_id": c.group_id if c else None,
            "department": c.department if c else None, "room_id": s.room_id, "room": r.name if r else None,
            "building": r.building if r else None, "capturer_id": s.capturer_id,
            "capturer": cap.name if cap else None, "start_ts": iso(s.start_ts), "end_ts": iso(s.end_ts),
            "local_date": str(local(s.start_ts).date()), "remote_allowed": s.remote_allowed,
            "capture_mode": s.capture_mode, "status": s.status, "title": s.title}


def flag_out(f: Flag) -> dict:
    return {"id": f.id, "case_id": f.case_id, "rule": f.rule_or_model, "rule_label": RULE_LABELS.get(f.rule_or_model),
            "rule_version": f.rule_version, "anomaly_type": f.anomaly_type, "reason": f.reason,
            "evidence": f.evidence, "confidence": f.confidence, "severity": f.severity, "status": f.status,
            "dismiss_reason_code": f.dismiss_reason_code, "reviewer_id": f.reviewer_id,
            "reviewed_at": iso(f.reviewed_at), "person_ids": f.person_ids, "session_id": f.session_id, "day": f.day,
            "event_ids": f.event_ids, "notes": f.notes or [], "created_at": iso(f.created_at),
            "updated_at": iso(f.updated_at), "version": f.version}


def case_out(c: Case, persons: dict | None = None, flags: list | None = None) -> dict:
    d = {"id": c.id, "title": c.title, "person_ids": c.person_ids, "day": c.day, "severity": c.max_severity,
         "confidence": c.confidence, "ml_score": c.ml_score, "flag_count": c.flag_count, "status": c.status,
         "assigned_role": c.assigned_role, "department": c.department, "pattern_key": c.pattern_key,
         "created_at": iso(c.created_at), "updated_at": iso(c.updated_at)}
    if persons is not None:
        d["people"] = [{"id": p, "name": persons[p].name if p in persons else p,
                        "external_id": persons[p].external_id if p in persons else None} for p in c.person_ids]
    if flags is not None:
        d["flags"] = [flag_out(f) for f in flags]
        d["rules"] = sorted({f.rule_or_model for f in flags})
    return d
