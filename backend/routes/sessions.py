from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import STAFF, current_user, require
from backend.core.timeutil import day_bounds_utc, local_date, now
from backend.detection import engine
from backend.models import (
    AttendanceEvent, AttendanceRecord, Course, Enrollment, Flag, Person, QrSession, Room, Session, SessionChange,
    User, new_id,
)
from backend.routes.common import flag_out, iso, prefetch_session_refs, session_out
from backend.schemas import AdhocSessionIn, SessionChangeIn

router = APIRouter(prefix="/api", tags=["sessions"])


@router.get("/sessions")
def list_sessions(day: str | None = None, mine: bool = False, group_id: str | None = None,
                  db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    d = date.fromisoformat(day) if day else local_date(now())
    a, b = day_bounds_utc(d)
    stmt = select(Session).where(Session.start_ts >= a, Session.start_ts < b)
    if mine and user.person_id:
        stmt = stmt.where(Session.capturer_id == user.person_id)
    if group_id:
        stmt = stmt.join(Course, Course.id == Session.course_id).where(Course.group_id == group_id)
    sessions = db.execute(stmt.order_by(Session.start_ts).limit(400)).scalars().all()
    counts = {}
    if sessions:
        for sid, st, n in db.execute(select(AttendanceRecord.session_id, AttendanceRecord.status, func.count())
                                     .where(AttendanceRecord.session_id.in_([s.id for s in sessions]))
                                     .group_by(AttendanceRecord.session_id, AttendanceRecord.status)):
            counts.setdefault(sid, {})[st] = n
        open_flags = dict(db.execute(select(Flag.session_id, func.count()).where(
            Flag.session_id.in_([s.id for s in sessions]), Flag.status == "open").group_by(Flag.session_id)).all())
    else:
        open_flags = {}
    _refs = prefetch_session_refs(db, sessions)  # noqa: F841
    out = []
    for s in sessions:
        o = session_out(db, s)
        o["counts"] = counts.get(s.id, {})
        o["open_flags"] = open_flags.get(s.id, 0)
        out.append(o)
    return out


@router.get("/sessions/{sid}/audit")
def session_audit(sid: str, db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    s = db.get(Session, sid)
    if not s or s.tenant_id != user.tenant_id:
        raise HTTPException(404)
    persons = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == user.tenant_id)).scalars()}
    recs = {r.person_id: r for r in db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id == sid)).scalars()}
    enrolled = [e.person_id for e in db.execute(select(Enrollment).where(Enrollment.course_id == s.course_id)).scalars()] \
        if s.course_id else []
    evs = list(db.execute(select(AttendanceEvent).where(AttendanceEvent.session_id == sid)
                          .order_by(AttendanceEvent.ts)).scalars())
    flags = list(db.execute(select(Flag).where(Flag.session_id == sid)).scalars())
    flagged = {p for f in flags if f.status == "open" for p in f.person_ids}
    roster = []
    for pid in sorted(set(enrolled) | set(recs), key=lambda p: persons[p].name if p in persons else p):
        r = recs.get(pid)
        roster.append({"person_id": pid, "name": persons[pid].name if pid in persons else pid,
                       "external_id": persons[pid].external_id if pid in persons else None,
                       "status": r.status if r else "pending", "strength": r.strength if r else None,
                       "score": r.corroboration_score if r else None, "sources": r.sources if r else [],
                       "signals": r.signals if r else {}, "first_seen": iso(r.first_seen) if r else None,
                       "flagged": pid in flagged})
    changes = [{"type": c.type, "payload": c.payload, "at": iso(c.at), "by": c.by_user}
               for c in db.execute(select(SessionChange).where(SessionChange.session_id == sid)).scalars()]
    return {"session": session_out(db, s), "roster": roster, "changes": changes,
            "flags": [flag_out(f) for f in flags],
            "events": [{"id": e.id, "person_id": e.person_id, "name": persons[e.person_id].name if e.person_id in persons else e.person_id,
                        "ts": iso(e.ts), "source": e.source, "device": e.device_fp, "accepted": e.accepted,
                        "reject_reason": e.reject_reason, "ip": (e.source_metadata or {}).get("ip"),
                        "on_campus_network": (e.source_metadata or {}).get("on_campus_network"),
                        "geo_distance_m": (e.source_metadata or {}).get("geo_distance_m"),
                        "code_age_s": (e.source_metadata or {}).get("code_age_s"),
                        "captured_by": e.captured_by_user} for e in evs],
            "qr_active": bool((q := db.get(QrSession, sid)) and q.ended_at is None)}


@router.post("/sessions/adhoc")
def adhoc(body: AdhocSessionIn, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    c = db.get(Course, body.course_id)
    if not c or not db.get(Room, body.room_id):
        raise HTTPException(404, "Unknown course or room")
    t = now().replace(second=0, microsecond=0)
    s = Session(id=new_id("ses"), tenant_id=user.tenant_id, kind="class", course_id=c.id, room_id=body.room_id,
                capturer_id=user.person_id, start_ts=t, end_ts=t + timedelta(minutes=body.minutes),
                capture_mode=body.capture_mode, status="scheduled", title=f"{c.code} (ad-hoc)")
    db.add(s)
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="session.create_adhoc",
                 target_type="session", target_id=s.id, after={"course": c.code, "room": body.room_id})
    db.commit()
    return session_out(db, s)


@router.post("/sessions/{sid}/changes")
def session_change(sid: str, body: SessionChangeIn, db: DbSession = Depends(get_db),
                   user: User = Depends(require("capturer", "reviewer", "oversight"))):
    s = db.get(Session, sid)
    if not s:
        raise HTTPException(404)
    payload = {"note": body.note}
    if body.type == "room" and body.room_id:
        payload.update(old=s.room_id, new=body.room_id)
        s.room_id = body.room_id
    elif body.type == "time":
        payload.update(old=[iso(s.start_ts), iso(s.end_ts)], new=[iso(body.start_ts), iso(body.end_ts)])
        s.start_ts, s.end_ts = body.start_ts or s.start_ts, body.end_ts or s.end_ts
    elif body.type == "cancel":
        s.status = "cancelled"
    elif body.type == "substitute" and body.substitute_person_id:
        payload.update(old=s.capturer_id, new=body.substitute_person_id)
        s.capturer_id = body.substitute_person_id
    db.add(SessionChange(session_id=sid, type=body.type, payload=payload, by_user=user.id))
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action=f"session.{body.type}",
                 target_type="session", target_id=sid, after=payload)
    db.flush()
    engine.evaluate_day(db, user.tenant_id, local_date(s.start_ts), mode="full")
    db.commit()
    return session_out(db, s)


@router.get("/catalog")
def catalog(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    courses = db.execute(select(Course).order_by(Course.code)).scalars().all()
    rooms = db.execute(select(Room).order_by(Room.name)).scalars().all()
    return {"courses": [{"id": c.id, "code": c.code, "name": c.name, "group_id": c.group_id,
                         "department": c.department} for c in courses],
            "rooms": [{"id": r.id, "name": r.name, "building": r.building} for r in rooms]}
