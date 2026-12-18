"""Setup: roster + timetable CSV, source config (IP ranges, geofence, thresholds), CSV/ERP import,
data quality, demo tools."""
import csv
import io
import json
import threading
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.adapters import erp_csv
from backend.core import audit
from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.security import current_user, hash_password, require
from backend.core.tenancy import deep_merge, get_tenant, tenant_config
from backend.core.timeutil import local_date, now, to_utc
from backend.detection import engine, ml
from backend.models import (
    CardAssignment, Course, Enrollment, Gate, IngestBatch, IngestError, Person, Room, Session, User, new_id,
)
from backend.routes.events import sign
from backend.services.geo import client_ip
from backend.services.ingest import ingest_event
from backend.services.pipeline import after_ingest

router = APIRouter(prefix="/api/setup", tags=["setup"])
STATE = {"reseed": "idle", "detect": "idle"}


def _rows(content: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig", errors="replace"))))


@router.post("/roster")
async def upload_roster(file: UploadFile = File(...), db: DbSession = Depends(get_db),
                        user: User = Depends(require("admin"))):
    """CSV: person_id,name,department,role,group_id,residence,card_id,email"""
    rows = _rows(await file.read())
    ok, errs = 0, []
    pw = hash_password(get_settings().demo_password)
    for i, r in enumerate(rows, start=2):
        try:
            ext = r["person_id"].strip()
            p = db.execute(select(Person).where(Person.tenant_id == user.tenant_id, Person.external_id == ext)).scalar()
            if p is None:
                p = Person(id=new_id("per"), tenant_id=user.tenant_id, external_id=ext, name=r["name"].strip(),
                           role=r.get("role", "student").strip() or "student")
                db.add(p)
            p.name = r["name"].strip()
            p.department = r.get("department") or p.department
            p.group_id = r.get("group_id") or p.group_id
            p.residence = r.get("residence") or p.residence or "day"
            db.flush()
            if r.get("card_id"):
                if not db.execute(select(CardAssignment).where(CardAssignment.card_id == r["card_id"].strip(),
                                                               CardAssignment.person_id == p.id)).scalar():
                    # no start date: the roster states who holds the card, and gate history for that card
                    # (often imported afterwards) must still find its holder
                    db.add(CardAssignment(card_id=r["card_id"].strip(), person_id=p.id, valid_from=None))
            email = (r.get("email") or f"{ext.lower()}@demo.local").strip().lower()
            if not db.execute(select(User).where(User.email == email)).scalar():
                db.add(User(id=new_id("usr"), tenant_id=user.tenant_id, person_id=p.id, email=email, name=p.name,
                            role="subject" if p.role in ("student", "employee") else "capturer",
                            department=p.department, password_hash=pw))
            ok += 1
        except KeyError as exc:
            errs.append({"row": i, "error": f"missing column {exc}"})
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="setup.roster",
                 target_type="tenant", target_id=user.tenant_id, after={"rows": ok, "errors": len(errs)})
    db.commit()
    return {"ok": ok, "errors": errs[:50]}


@router.post("/timetable")
async def upload_timetable(file: UploadFile = File(...), db: DbSession = Depends(get_db),
                           user: User = Depends(require("admin"))):
    """CSV: session_id,kind,course_code,room,start,end,capturer_id,enrolled_person_ids (space-separated, optional)"""
    rows = _rows(await file.read())
    ok, errs = 0, []
    for i, r in enumerate(rows, start=2):
        try:
            course = db.execute(select(Course).where(Course.tenant_id == user.tenant_id,
                                                     Course.code == r["course_code"].strip())).scalar()
            if course is None:
                course = Course(id=new_id("crs"), tenant_id=user.tenant_id, code=r["course_code"].strip(),
                                name=r.get("course_name") or r["course_code"].strip())
                db.add(course)
                db.flush()
            room = db.execute(select(Room).where(Room.tenant_id == user.tenant_id, Room.name == r["room"].strip())).scalar()
            cap = db.execute(select(Person).where(Person.tenant_id == user.tenant_id,
                                                  Person.external_id == (r.get("capturer_id") or "").strip())).scalar()
            from datetime import datetime
            sid = r.get("session_id") or new_id("ses")
            s = db.get(Session, sid)
            if s is not None and s.tenant_id != user.tenant_id:
                raise ValueError(f"session_id {sid} is already used by another institution")
            s = s or Session(id=sid, tenant_id=user.tenant_id)
            s.kind = r.get("kind") or "class"
            s.course_id, s.room_id = course.id, room.id if room else None
            s.capturer_id = cap.id if cap else None
            s.start_ts, s.end_ts = to_utc(datetime.fromisoformat(r["start"])), to_utc(datetime.fromisoformat(r["end"]))
            s.title = f"{course.code} {course.name}"
            db.merge(s)
            for ext in (r.get("enrolled_person_ids") or "").split():
                p = db.execute(select(Person).where(Person.tenant_id == user.tenant_id, Person.external_id == ext)).scalar()
                if p and not db.execute(select(Enrollment).where(Enrollment.person_id == p.id,
                                                                 Enrollment.course_id == course.id)).scalar():
                    db.add(Enrollment(person_id=p.id, course_id=course.id))
            ok += 1
        except (KeyError, ValueError) as exc:
            errs.append({"row": i, "error": f"{type(exc).__name__}: {exc}"})
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="setup.timetable",
                 target_type="tenant", target_id=user.tenant_id, after={"rows": ok, "errors": len(errs)})
    db.commit()
    return {"ok": ok, "errors": errs[:50]}


@router.post("/events-csv/preview")
async def csv_preview(file: UploadFile = File(...), user: User = Depends(require("admin", "capturer"))):
    return erp_csv.preview(await file.read())


@router.post("/events-csv")
async def csv_import(file: UploadFile = File(...), mapping: str = Form("{}"), db: DbSession = Depends(get_db),
                     user: User = Depends(require("admin", "capturer"))):
    content = await file.read()
    events, errors = erp_csv.parse(content, json.loads(mapping or "{}"))
    batch = IngestBatch(tenant_id=user.tenant_id, source="csv", filename=file.filename, created_by=user.id,
                        rows_total=len(events) + len(errors))
    db.add(batch)
    db.flush()
    created = []
    for ev in events:
        e, outcome = ingest_event(db, user.tenant_id, ev, batch_id=batch.id)
        if outcome == "created":
            created.append(e)
            batch.rows_ok += 1
        elif outcome == "duplicate":
            batch.rows_dup += 1
        else:
            batch.rows_err += 1
    for er in errors:
        db.add(IngestError(tenant_id=user.tenant_id, batch_id=batch.id, source="csv", raw=er.get("raw") or {},
                           error=er["error"]))
    batch.rows_err += len(errors)
    db.flush()
    det = after_ingest(db, user.tenant_id, created)
    # contextual rules too, for every affected day
    for d in {local_date(e.ts) for e in created}:
        engine.evaluate_day(db, user.tenant_id, d, mode="full")
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="ingest.csv",
                 target_type="batch", target_id=batch.id,
                 after={"ok": batch.rows_ok, "dup": batch.rows_dup, "err": batch.rows_err})
    db.commit()
    return {"batch_id": batch.id, "created": batch.rows_ok, "duplicates": batch.rows_dup, "errors": batch.rows_err,
            "error_rows": errors[:20], "detection": det}


class SourceConfigIn(BaseModel):
    config: dict
    mode: str | None = None
    name: str | None = None


@router.get("/source-config")
def get_config(db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    t = get_tenant(db, user.tenant_id)
    from backend.services.capture import campus_is_demo_default
    cfg = tenant_config(db, user.tenant_id)
    return {"tenant": {"id": t.id, "name": t.name, "mode": t.mode, "timezone": t.timezone},
            "config": cfg, "campus_is_demo": campus_is_demo_default(cfg),
            "sources": {"qr": True, "portal": True, "erp_csv": True, "rfid": True, "biometric": True,
                        "face": "optional add-on (consent required)", "ocr_register": "roadmap"}}


@router.post("/source-config")
def set_config(body: SourceConfigIn, db: DbSession = Depends(get_db), user: User = Depends(require("admin"))):
    t = get_tenant(db, user.tenant_id)
    before = {"config": t.config, "mode": t.mode}
    t.config = deep_merge(t.config or {}, body.config)
    if body.mode in ("education", "organization"):
        t.mode = body.mode
    if body.name:
        t.name = body.name
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="setup.config",
                 target_type="tenant", target_id=t.id, before=before, after={"config": t.config, "mode": t.mode})
    db.commit()
    return get_config(db, user)


@router.post("/trust-my-network")
def trust_network(request: Request, db: DbSession = Depends(get_db), user: User = Depends(require("admin"))):
    ip = client_ip(request)
    if not ip:
        raise HTTPException(400, "Cannot determine your IP")
    cidr = f"{ip}/32" if ":" in ip else ".".join(ip.split(".")[:3]) + ".0/24"
    cfg = tenant_config(db, user.tenant_id)
    if cidr not in cfg["campus_cidrs"]:
        set_config(SourceConfigIn(config={"campus_cidrs": cfg["campus_cidrs"] + [cidr]}), db, user)
    return {"added": cidr}


class CampusIn(BaseModel):
    lat: float
    lng: float
    radius_m: int = 600


@router.post("/campus-location")
def campus_location(body: CampusIn, db: DbSession = Depends(get_db), user: User = Depends(require("admin"))):
    return set_config(SourceConfigIn(config={"campus": body.model_dump()}), db, user)


@router.get("/data-quality")
def data_quality(db: DbSession = Depends(get_db), user: User = Depends(require("admin", "reviewer", "oversight"))):
    errs = db.execute(select(IngestError).order_by(IngestError.id.desc()).limit(50)).scalars().all()
    by_err = db.execute(select(IngestError.error, func.count()).group_by(IngestError.error)).all()
    batches = db.execute(select(IngestBatch).order_by(IngestBatch.created_at.desc()).limit(20)).scalars().all()
    gates = db.execute(select(Gate)).scalars().all()
    return {"errors": [{"id": e.id, "source": e.source, "error": e.error, "raw": e.raw, "at": e.at.isoformat()} for e in errs],
            "by_error": [{"error": e, "count": n} for e, n in by_err],
            "batches": [{"id": b.id, "source": b.source, "filename": b.filename, "ok": b.rows_ok, "dup": b.rows_dup,
                         "err": b.rows_err, "at": b.created_at.isoformat()} for b in batches],
            "gates": [{"id": g.id, "name": g.name, "wired": g.wired, "status": g.status,
                       "last_seen": g.last_seen.isoformat() if g.last_seen else None} for g in gates]}


# ---------------- demo tools ---------------------------------------------------------------------------
def _bg(name: str, fn):
    if STATE[name] == "running":
        raise HTTPException(409, f"{name} already running")
    STATE[name] = "running"

    def run():
        try:
            fn()
            STATE[name] = "done"
        except Exception as exc:  # surfaced in /status
            STATE[name] = f"error: {exc}"
    threading.Thread(target=run, daemon=True).start()


@router.post("/reseed")
def reseed(user: User = Depends(require("admin"))):
    if not get_settings().demo_mode:
        raise HTTPException(404)
    from seed.synthetic_data import main
    _bg("reseed", lambda: main(reset=True))
    return {"started": True}


@router.post("/run-detection")
def run_detection(days: int = 1, user: User = Depends(require("admin", "reviewer", "oversight"))):
    from backend.core.db import session_scope

    def job():
        end = local_date(now())
        with session_scope() as db:
            for i in range(days, -1, -1):
                engine.evaluate_day(db, user.tenant_id, end - timedelta(days=i), mode="full")
                db.commit()
            ml.run_nightly(db, user.tenant_id, end - timedelta(days=35), end)
    _bg("detect", job)
    return {"started": True}


@router.get("/status")
def status(user: User = Depends(current_user)):
    return STATE


class SimGateIn(BaseModel):
    person_ids: list[str]
    gate_id: str | None = None
    direction: str = "in"
    minutes_ago: int = 5


@router.post("/simulate-gate")
def simulate_gate(body: SimGateIn, request: Request, db: DbSession = Depends(get_db),
                  user: User = Depends(require("admin"))):
    """Demo: push signed RFID webhook calls as if the gate controller sent them (goes through the real webhook)."""
    gate = db.get(Gate, body.gate_id) if body.gate_id else db.execute(select(Gate).where(
        Gate.tenant_id == user.tenant_id, Gate.wired.is_(True))).scalars().first()
    if gate is None or gate.tenant_id != user.tenant_id:
        raise HTTPException(404, "No wired gate found for your institution.")
    scans = []
    for pid in body.person_ids:
        card = db.execute(select(CardAssignment).where(CardAssignment.person_id == pid,
                                                       CardAssignment.valid_to.is_(None))).scalars().first()
        if card:
            scans.append({"card_id": card.card_id, "gate_id": gate.id, "direction": body.direction,
                          "ts": (now() - timedelta(minutes=body.minutes_ago)).isoformat()})
    raw = json.dumps({"scans": scans}).encode()
    headers = {"content-type": "application/json", **sign(get_settings().webhook_key_rfid, raw)}
    r = httpx.post("http://127.0.0.1:8000/webhooks/rfid", content=raw, headers=headers, timeout=30)
    return {"sent": len(scans), "gate": gate.name, "response": r.json()}
