from backend.core.dbtypes import json_has
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import STAFF, current_user, require
from backend.core.timeutil import local
from backend.models import (
    AttendanceEvent, AttendanceRecord, CardAssignment, Case, Course, DeviceBinding, EntryLog, Flag, Gate,
    LeaveException, Person, Session, User,
)
from backend.routes.common import case_out, iso, person_out

router = APIRouter(prefix="/api", tags=["people"])


@router.get("/people")
def list_people(q: str = "", role: str | None = None, group_id: str | None = None, limit: int = 50,
                db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    stmt = select(Person)
    # Teachers (capturers) see only their own department; reviewers/oversight/admins keep their wider scope.
    if user.role == "capturer" and user.department:
        stmt = stmt.where(Person.department == user.department)
    if q:
        stmt = stmt.where(or_(Person.name.ilike(f"%{q}%"), Person.external_id.ilike(f"%{q}%")))
    if role:
        stmt = stmt.where(Person.role == role)
    if group_id:
        stmt = stmt.where(Person.group_id == group_id)
    return [person_out(p) for p in db.execute(stmt.order_by(Person.name).limit(limit)).scalars()]


def person_attendance(db: DbSession, pid: str, include_flags: bool = True, subject_view: bool = False) -> dict:
    p = db.get(Person, pid)
    if not p:
        raise HTTPException(404)
    recs = db.execute(select(AttendanceRecord, Session).join(Session, Session.id == AttendanceRecord.session_id)
                      .where(AttendanceRecord.person_id == pid).order_by(Session.start_ts)).all()
    courses = {c.id: c for c in db.execute(select(Course)).scalars()}
    by_course = defaultdict(lambda: {"total": 0, "attended": 0, "excused": 0})
    days = defaultdict(lambda: {"total": 0, "attended": 0, "weak": 0})
    sessions = []
    for r, s in recs:
        c = courses.get(s.course_id)
        k = c.code if c else "Other"
        d = str(local(s.start_ts).date())
        if r.status == "excused":
            by_course[k]["excused"] += 1
        else:
            by_course[k]["total"] += 1
            days[d]["total"] += 1
            if r.status in ("present", "late", "disputed"):
                by_course[k]["attended"] += 1
                days[d]["attended"] += 1
                if r.strength == "weak":
                    days[d]["weak"] += 1
        sessions.append({"session_id": s.id, "course": k, "start_ts": iso(s.start_ts), "end_ts": iso(s.end_ts),
                         "status": r.status, "strength": r.strength, "score": r.corroboration_score,
                         "sources": r.sources, "signals": r.signals, "first_seen": iso(r.first_seen),
                         "manual_override": r.manual_override})
    total = sum(v["total"] for v in by_course.values())
    att = sum(v["attended"] for v in by_course.values())
    out = {"person": person_out(p), "summary": {"sessions": total, "attended": att,
                                                "percent": round(100 * att / total, 1) if total else None},
           "by_course": [{"course": k, **v, "percent": round(100 * v["attended"] / v["total"], 1) if v["total"] else None}
                         for k, v in sorted(by_course.items())],
           "calendar": [{"day": d, **v} for d, v in sorted(days.items())],
           "sessions": sessions[-200:]}
    if include_flags:
        flags = list(db.execute(select(Flag).where(json_has(Flag.person_ids, pid)).order_by(Flag.created_at.desc())
                                .limit(200)).scalars())
        out["flags"] = [{"id": f.id, "case_id": f.case_id, "rule": f.rule_or_model, "reason": f.reason,
                         "severity": f.severity, "status": f.status, "day": f.day, "notes": f.notes or [],
                         **({} if subject_view else {"confidence": f.confidence, "evidence": f.evidence})}
                        for f in flags]
    out["exceptions"] = [{"id": x.id, "type": x.type, "start_ts": iso(x.start_ts), "end_ts": iso(x.end_ts),
                          "status": x.status, "note": x.note}
                         for x in db.execute(select(LeaveException).where(LeaveException.person_id == pid)
                                             .order_by(LeaveException.start_ts.desc())).scalars()]
    return out


@router.get("/people/{pid}/attendance")
def get_person(pid: str, db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    # A teacher may only open people in their own department.
    if user.role == "capturer" and user.department:
        p = db.get(Person, pid)
        if p and p.department and p.department != user.department:
            raise HTTPException(403, "You can only view people in your own department.")
    out = person_attendance(db, pid)
    out["devices"] = [{"device_fp": b.device_fp, "bound_at": iso(b.bound_at), "unbound_at": iso(b.unbound_at),
                       "reason": b.reason}
                      for b in db.execute(select(DeviceBinding).where(DeviceBinding.person_id == pid)
                                          .order_by(DeviceBinding.bound_at)).scalars()]
    out["cards"] = [{"card_id": c.card_id, "valid_from": iso(c.valid_from), "valid_to": iso(c.valid_to),
                     "revoked_reason": c.revoked_reason}
                    for c in db.execute(select(CardAssignment).where(CardAssignment.person_id == pid)).scalars()]
    gates = {g.id: g.name for g in db.execute(select(Gate)).scalars()}
    out["recent_entries"] = [{"ts": iso(x.ts), "gate": gates.get(x.gate_id), "direction": x.direction}
                             for x in db.execute(select(EntryLog).where(EntryLog.person_id == pid)
                                                 .order_by(EntryLog.ts.desc()).limit(40)).scalars()]
    out["recent_events"] = [{"id": e.id, "ts": iso(e.ts), "source": e.source, "session_id": e.session_id,
                             "accepted": e.accepted, "reject_reason": e.reject_reason, "device": e.device_fp,
                             "ip": (e.source_metadata or {}).get("ip"),
                             "on_campus_network": (e.source_metadata or {}).get("on_campus_network")}
                            for e in db.execute(select(AttendanceEvent).where(AttendanceEvent.person_id == pid)
                                                .order_by(AttendanceEvent.ts.desc()).limit(60)).scalars()]
    cases = list(db.execute(select(Case).where(json_has(Case.person_ids, pid)).order_by(Case.updated_at.desc())
                            .limit(50)).scalars())
    out["cases"] = [case_out(c) for c in cases]
    return out


class OverrideIn(BaseModel):
    status: str  # present|absent|excused|late|null to clear
    note: str | None = None


@router.post("/records/{pid}/{sid}/override")
def override_record(pid: str, sid: str, body: OverrideIn, db: DbSession = Depends(get_db),
                    user: User = Depends(require("reviewer", "oversight"))):
    """Decision D3: confirming a flag never changes attendance by itself; a reviewer does it explicitly here."""
    r = db.get(AttendanceRecord, (pid, sid))
    if not r:
        raise HTTPException(404)
    if user.person_id == pid:
        raise HTTPException(403, "Conflict of interest")
    before = {"status": r.status, "manual_override": r.manual_override}
    r.manual_override = None if body.status in ("", "null", "clear") else body.status
    if r.manual_override:
        r.status = r.manual_override
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="record.override",
                 target_type="attendance_record", target_id=f"{pid}:{sid}", before=before,
                 after={"status": r.status, "manual_override": r.manual_override}, note=body.note)
    db.commit()
    return {"ok": True, "status": r.status}


@router.get("/groups")
def groups(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    rows = db.execute(select(Person.group_id, Person.department, func.count()).where(Person.role == "student")
                      .group_by(Person.group_id, Person.department).order_by(Person.group_id)).all()
    return [{"group_id": g, "department": d, "students": n} for g, d, n in rows if g]


# ---------------------------------------------------------------- add a user (admin, faculty)

APP_ROLES = {  # app role -> person role stored on the Person record
    "subject": "student", "capturer": "teacher", "reviewer": "staff", "oversight": "staff", "admin": "staff",
}


class NewUserIn(BaseModel):
    name: str
    external_id: str  # roll number / employee ID
    email: str
    role: str = "subject"
    department: str | None = None
    group_id: str | None = None
    residence: str | None = None
    password: str | None = None  # blank -> a temporary password is generated and shown once
    course_ids: list[str] = []


def _my_course_ids(db, user: User) -> set[str]:
    if not user.person_id:
        return set()
    return {c for (c,) in db.execute(select(Session.course_id).where(
        Session.capturer_id == user.person_id, Session.course_id.is_not(None)).distinct())}


@router.get("/people/new-options")
def new_user_options(db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    """What the add-user form may offer this user: faculty add students to their own classes only."""
    if user.role == "admin":
        courses = db.execute(select(Course).order_by(Course.code)).scalars().all()
        roles = list(APP_ROLES)
    else:
        ids = _my_course_ids(db, user)
        courses = db.execute(select(Course).where(Course.id.in_(ids)).order_by(Course.code)).scalars().all() if ids else []
        roles = ["subject"]
    groups = sorted({g for (g,) in db.execute(select(Person.group_id).where(Person.group_id.is_not(None)).distinct())})
    depts = sorted({d for (d,) in db.execute(select(Person.department).where(Person.department.is_not(None)).distinct())})
    return {"roles": roles, "departments": depts, "groups": groups,
            "default_department": user.department,
            "courses": [{"id": c.id, "code": c.code, "name": c.name, "group_id": c.group_id} for c in courses]}


@router.post("/people")
def create_user(body: NewUserIn, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    import re
    import secrets

    from backend.core.security import hash_password
    from backend.models import Enrollment
    from backend.models.entities import new_id

    name, ext, email = body.name.strip(), body.external_id.strip(), body.email.strip().lower()
    if not name or not ext:
        raise HTTPException(422, "Name and ID are required.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    if body.role not in APP_ROLES:
        raise HTTPException(422, f"Unknown role '{body.role}'.")
    if user.role != "admin" and body.role != "subject":
        raise HTTPException(403, "Faculty can add students only. Ask an administrator to add staff accounts.")
    if body.password and len(body.password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters.")
    if db.execute(select(User.id).where(User.email == email)).first():
        raise HTTPException(409, f"An account with the email {email} already exists.")
    if db.execute(select(Person.id).where(Person.tenant_id == user.tenant_id, Person.external_id == ext)).first():
        raise HTTPException(409, f"Someone with the ID {ext} already exists.")
    courses = set(body.course_ids)
    if user.role != "admin":
        not_mine = courses - _my_course_ids(db, user)
        if not_mine:
            raise HTTPException(403, "You can only enrol students in classes you teach.")
    dept = (body.department or user.department or "").strip() or None
    is_student = body.role == "subject"

    p = Person(id=new_id("per"), tenant_id=user.tenant_id, external_id=ext, name=name, role=APP_ROLES[body.role],
               department=dept, group_id=((body.group_id or "").strip() or None) if is_student else None,
               residence=(body.residence if body.residence in ("day", "hostel") else "day") if is_student else None)
    db.add(p)
    db.flush()
    temp = None
    pw = body.password
    if not pw:
        temp = pw = secrets.token_urlsafe(9)
    u = User(id=new_id("usr"), tenant_id=user.tenant_id, person_id=p.id, email=email, name=name, role=body.role,
             department=dept, password_hash=hash_password(pw))
    db.add(u)
    for cid in courses:
        db.add(Enrollment(person_id=p.id, course_id=cid))
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="person.create",
                 target_type="person", target_id=p.id,
                 after={"name": name, "external_id": ext, "email": email, "role": body.role, "courses": sorted(courses)})
    db.commit()
    return {"person": person_out(p), "user": {"id": u.id, "email": email, "role": u.role},
            "temporary_password": temp, "enrolled_in": len(courses)}
