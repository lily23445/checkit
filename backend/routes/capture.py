from uuid import uuid4
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.adapters import erp_csv
from backend.core import audit
from backend.core.db import get_db
from backend.core.security import current_user, require
from backend.core.tenancy import tenant_config
from backend.core.timeutil import now
from backend.models import AttendanceEvent, Enrollment, Person, QrSession, Session, User
from backend.schemas import ManualMarkIn, PortalCheckinIn, QrScanIn
from backend.services import capture, qr
from backend.services.geo import client_ip
from backend.services.pipeline import after_ingest

router = APIRouter(prefix="/api/capture", tags=["capture"])


def _own_session(db, user: User, sid: str) -> Session:
    s = db.get(Session, sid)
    if not s:
        raise HTTPException(404, "Unknown session")
    if user.role == "capturer" and s.capturer_id and s.capturer_id != user.person_id:
        # substitutes must be registered via a SessionChange first
        raise HTTPException(403, "This session belongs to another teacher. File a substitute change first.")
    return s


@router.post("/qr/{sid}/start")
def qr_start(sid: str, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    s = _own_session(db, user, sid)
    cfg = tenant_config(db, user.tenant_id)
    q = qr.start(db, sid, cfg["qr_rotation_s"], user.id)
    s.status = "live"
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="qr.start",
                 target_type="session", target_id=sid)
    db.commit()
    return {"ok": True, **qr.current(q)}


@router.post("/qr/{sid}/stop")
def qr_stop(sid: str, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    s = _own_session(db, user, sid)
    q = db.get(QrSession, sid)
    if q:
        q.ended_at = now()
    s.status = "ended"
    if s.end_ts > now():
        s.end_ts = now()
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="qr.stop",
                 target_type="session", target_id=sid)
    from backend.detection import engine
    from backend.core.timeutil import local_date
    engine.evaluate_day(db, user.tenant_id, local_date(s.start_ts), mode="full")
    db.commit()
    return {"ok": True}


@router.get("/qr/{sid}/code")
def qr_code(sid: str, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    q = db.get(QrSession, sid)
    if not q or q.ended_at:
        raise HTTPException(409, "QR not running for this session")
    s = db.get(Session, sid)
    enrolled = db.execute(select(func.count()).select_from(Enrollment).where(Enrollment.course_id == s.course_id)).scalar()
    marked = db.execute(select(func.count(func.distinct(AttendanceEvent.person_id))).where(
        AttendanceEvent.session_id == sid, AttendanceEvent.accepted.is_(True))).scalar()
    rejected = db.execute(select(func.count()).select_from(AttendanceEvent).where(
        AttendanceEvent.session_id == sid, AttendanceEvent.accepted.is_(False))).scalar()
    return {**qr.current(q), "marked": marked, "enrolled": enrolled, "rejected": rejected}


@router.post("/qr/scan")
def qr_scan(body: QrScanIn, request: Request, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    res = capture.qr_scan(db, user, body, client_ip(request), request.headers.get("user-agent"),
                          request.headers.get("origin"))
    db.flush()
    if res.get("event_id") and not res.get("duplicate"):
        e = db.get(AttendanceEvent, res["event_id"])
        after_ingest(db, user.tenant_id, [e])
    db.commit()
    return res


@router.post("/qr/{sid}/scan")
def qr_scan_spec(sid: str, body: QrScanIn, request: Request, db: DbSession = Depends(get_db),
                 user: User = Depends(current_user)):
    return qr_scan(body, request, db, user)


@router.post("/portal/checkin")
def portal(body: PortalCheckinIn, request: Request, db: DbSession = Depends(get_db),
           user: User = Depends(current_user)):
    res = capture.portal_checkin(db, user, body, client_ip(request), request.headers.get("user-agent"),
                                 request.headers.get("origin"))
    db.flush()
    if res.get("event_id"):
        after_ingest(db, user.tenant_id, [db.get(AttendanceEvent, res["event_id"])])
    db.commit()
    return res


@router.post("/manual")
def manual(body: ManualMarkIn, request: Request, db: DbSession = Depends(get_db),
           user: User = Depends(require("capturer"))):
    _own_session(db, user, body.session_id)
    res = capture.manual_mark(db, user, body, client_ip(request), request.headers.get("user-agent"))
    db.flush()
    evs = list(db.execute(select(AttendanceEvent).where(AttendanceEvent.session_id == body.session_id,
                                                        AttendanceEvent.source == "manual",
                                                        AttendanceEvent.processed_at.is_(None))).scalars())
    after_ingest(db, user.tenant_id, evs)
    db.commit()
    return res


def _roster(db, s: Session) -> list[dict]:
    from backend.models import Person
    rows = db.execute(select(Person).join(Enrollment, Enrollment.person_id == Person.id)
                      .where(Enrollment.course_id == s.course_id)).scalars()
    return [{"person_id": p.id, "external_id": p.external_id, "name": p.name} for p in rows]


@router.post("/sessions/{sid}/attendance-sheet")
async def attendance_sheet(sid: str, file: UploadFile = File(...), db: DbSession = Depends(get_db),
                           user: User = Depends(require("capturer"))):
    s = _own_session(db, user, sid)
    if s.tenant_id != user.tenant_id:
        raise HTTPException(404, "Unknown session")
    try:
        parsed = erp_csv.parse_session_sheet(await file.read(), file.filename or "", s.id, _roster(db, s))
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    from backend.services.ingest import ingest_event

    created_events, errors = [], parsed["errors"]
    counts = {"created": 0, "duplicate": 0, "error": 0}
    for event in parsed["events"]:
        attendance_event, outcome = ingest_event(db, user.tenant_id, event)
        counts[outcome] += 1
        if outcome == "created":
            created_events.append(attendance_event)

    detection = after_ingest(db, user.tenant_id, created_events)
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name,
                 action="capture.attendance_sheet", target_type="session", target_id=s.id,
                 after={**counts, "skipped_absent": parsed["skipped_absent"],
                        "unmatched": len(parsed["unmatched"]), "row_errors": len(errors)})
    db.commit()
    return {"ok": True, "session_id": s.id, **counts, "skipped_absent": parsed["skipped_absent"],
            "unmatched": parsed["unmatched"], "errors": errors, "detection": detection}


@router.post("/register/upload")
async def register_upload(session_id: str, file: UploadFile = File(...), db: DbSession = Depends(get_db),
                          user: User = Depends(require("capturer"))):
    """OCR a photo of the paper register and return a preview for the teacher. Nothing is saved yet;
    the photo itself is deleted as soon as it has been read."""
    from backend.adapters import ocr_register
    s = _own_session(db, user, session_id)
    data = await file.read()
    if not ocr_register.AVAILABLE:
        return {"ok": False, "status": "ocr_not_available", "message": "No OCR engine on this server."}
    suffix = "." + (file.filename or "x.jpg").rsplit(".", 1)[-1].lower()[:5]
    try:
        res = ocr_register.parse(data, _roster(db, s), suffix=suffix)
    except Exception as exc:
        raise HTTPException(422, f"Could not read the photo: {exc}")
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="register.ocr",
                 target_type="session", target_id=session_id, after=res["summary"],
                 note=f"engine={res['engine']}; image discarded after reading")
    db.commit()
    return {"ok": True, "session_id": session_id, "session_title": s.title, **res}


@router.post("/register/confirm")
def register_confirm(body: dict, db: DbSession = Depends(get_db), user: User = Depends(require("capturer"))):
    """Teacher-checked register rows -> attendance events (source=ocr). Body:
    {"session_id": str, "rows": [{"person_id": str, "status": "present"|"absent", "match_score": float}]}"""
    from backend.schemas import EventIn
    from backend.services.ingest import ingest_event
    s = _own_session(db, user, body.get("session_id", ""))
    enrolled = {r["person_id"] for r in _roster(db, s)}
    rows = list(body.get("rows", []))
    added = 0
    for ns in body.get("new_students", []):
        ext_id = (ns.get("external_id") or "").strip()[:80]
        name = (ns.get("name") or ext_id).strip()[:200]
        if not ext_id or ext_id.upper().startswith("NEW-"):
            # No roll number on the sheet: give a unique id, so two "NEW-1"s are never merged into one person.
            ext_id = f"NEW-{uuid4().hex[:8].upper()}"
        if not name:
            continue
        person = db.execute(select(Person).where(Person.tenant_id == user.tenant_id, Person.external_id == ext_id)).scalar_one_or_none()
        if not person:
            person = Person(id=f"per_{uuid4().hex[:10]}", tenant_id=user.tenant_id, external_id=ext_id, name=name, role="student", active=True)
            db.add(person)
            db.flush()
            added += 1
        if person.id not in enrolled and s.course_id:
            exists_enr = db.execute(select(Enrollment).where(Enrollment.person_id == person.id, Enrollment.course_id == s.course_id)).scalar_one_or_none()
            if not exists_enr:
                db.add(Enrollment(person_id=person.id, course_id=s.course_id))
                db.flush()
        enrolled.add(person.id)
        if ns.get("status") == "present":
            rows.append({"person_id": person.id, "status": "present", "match_score": 1.0, "edited": True})
    created = 0
    for r in rows:
        if r.get("status") != "present" or r.get("person_id") not in enrolled:
            continue
        ev = EventIn(person_id=r["person_id"], session_id=s.id, ts=now(), source="ocr",
                     raw_confidence=float(r.get("match_score") or 1.0), captured_by_user=user.id,
                     device_fp=f"capturer-{user.id}",
                     source_metadata={"capturer": user.person_id, "edited_by_teacher": bool(r.get("edited"))},
                     idempotency_key=f"ocr:{s.id}:{r['person_id']}")
        _, out = ingest_event(db, user.tenant_id, ev)
        created += out == "created"
    db.flush()
    evs = list(db.execute(select(AttendanceEvent).where(AttendanceEvent.session_id == s.id, AttendanceEvent.source == "ocr",
                                                        AttendanceEvent.processed_at.is_(None))).scalars())
    after_ingest(db, user.tenant_id, evs)
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="register.confirm",
                 target_type="session", target_id=s.id, after={"present_rows": created, "students_added": added})
    db.commit()
    return {"ok": True, "created": created, "added": added}


@router.get("/live-sessions")
def live_sessions(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    """Sessions a subject can check in to right now (portal check-in)."""
    from backend.core.timeutil import local
    t = now()
    stmt = select(Session).where(Session.status != "cancelled", Session.end_ts >= t)
    if user.person_id and user.role == "subject":
        stmt = stmt.join(Enrollment, Enrollment.course_id == Session.course_id).where(Enrollment.person_id == user.person_id)
    from backend.core.tenancy import tenant_config
    from backend.services.capture import portal_window
    cfg = tenant_config(db, user.tenant_id)
    out = []
    for s in db.execute(stmt.order_by(Session.start_ts).limit(10)).scalars():
        if s.status == "live" or s.start_ts.timestamp() - 15 * 60 <= t.timestamp():
            win = portal_window(s, cfg)
            out.append({"id": s.id, "title": s.title, "start": local(s.start_ts).strftime("%H:%M"),
                        "end": local(s.end_ts).strftime("%H:%M"), "status": s.status, "remote_allowed": s.remote_allowed,
                        "portal_opens": local(win[0]).strftime("%H:%M") if win else None,
                        "portal_open_now": bool(win and win[0] <= t <= win[1]),
                        "needs_location": not s.remote_allowed and cfg.get("portal_require_location", True)})
    return out
