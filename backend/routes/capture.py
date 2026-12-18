from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import current_user, require
from backend.core.tenancy import tenant_config
from backend.core.timeutil import now
from backend.models import AttendanceEvent, Enrollment, QrSession, Session, User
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
    res = capture.qr_scan(db, user, body, client_ip(request), request.headers.get("user-agent"))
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
    res = capture.portal_checkin(db, user, body, client_ip(request), request.headers.get("user-agent"))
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


@router.post("/register/upload")
async def register_upload(session_id: str, file: UploadFile = File(...), db: DbSession = Depends(get_db),
                          user: User = Depends(require("capturer"))):
    """Roadmap: OCR + signature verification. The photo is not kept (privacy default); we record the attempt."""
    size = len(await file.read())
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="register.upload",
                 target_type="session", target_id=session_id, after={"bytes": size, "filename": file.filename},
                 note="OCR pipeline not enabled in this build; image discarded.")
    db.commit()
    return {"ok": False, "status": "ocr_not_enabled",
            "message": "Register OCR + signature verification is on the roadmap. Use QR or manual roll call."}


@router.get("/live-sessions")
def live_sessions(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    """Sessions a subject can check in to right now (portal check-in)."""
    from backend.core.timeutil import local
    t = now()
    stmt = select(Session).where(Session.status != "cancelled", Session.end_ts >= t)
    if user.person_id and user.role == "subject":
        stmt = stmt.join(Enrollment, Enrollment.course_id == Session.course_id).where(Enrollment.person_id == user.person_id)
    out = []
    for s in db.execute(stmt.order_by(Session.start_ts).limit(10)).scalars():
        if s.status == "live" or s.start_ts.timestamp() - 15 * 60 <= t.timestamp():
            out.append({"id": s.id, "title": s.title, "start": local(s.start_ts).strftime("%H:%M"),
                        "end": local(s.end_ts).strftime("%H:%M"), "status": s.status, "remote_allowed": s.remote_allowed})
    return out
