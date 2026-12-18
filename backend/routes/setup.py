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


def _rows(content: bytes, filename: str | None = None) -> list[dict]:
    """CSV or Excel (.xlsx) rows as dicts; header names are trimmed and lower-cased."""
    if (filename or "").lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise HTTPException(422, "Could not read this Excel file.") from exc
        try:
            it = wb.active.iter_rows(values_only=True)
            header = [str(h or "").strip().lower() for h in next(it, [])]
            out = []
            for vals in it:
                if not any(v not in (None, "") for v in vals):
                    continue
                cell = lambda v: "" if v is None else (v.isoformat() if hasattr(v, "isoformat") else
                                                       str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
                out.append({h: cell(v).strip() for h, v in zip(header, vals) if h})
            return out
        finally:
            wb.close()
    rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig", errors="replace")))
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in rows]


def _scope(department: str | None, division: str | None) -> tuple[str | None, str | None]:
    """Department code (e.g. CS) and division id. A division is stored with its department in front
    (CS-SE-A), so "SE-A" in two departments never becomes one class."""
    dept = (department or "").strip().upper() or None
    div = (division or "").strip().upper().replace(" ", "-") or None
    if dept and div and not div.startswith(dept + "-"):
        div = f"{dept}-{div}"
    if div and not dept:
        raise HTTPException(422, "Pick the department this division belongs to.")
    return dept, div


@router.get("/structure")
def structure(db: DbSession = Depends(get_db), user: User = Depends(require("admin", "reviewer", "oversight"))):
    """What is uploaded, per department and division: students, subjects, upcoming classes."""
    t = user.tenant_id
    students = db.execute(select(Person.department, Person.group_id, func.count())
                          .where(Person.tenant_id == t, Person.role == "student", Person.active.is_(True))
                          .group_by(Person.department, Person.group_id)).all()
    staff = db.execute(select(Person.department, func.count())
                       .where(Person.tenant_id == t, Person.role.in_(("teacher", "staff")))
                       .group_by(Person.department)).all()
    courses = db.execute(select(Course.department, Course.group_id, func.count())
                         .where(Course.tenant_id == t).group_by(Course.department, Course.group_id)).all()
    upcoming = db.execute(select(Course.department, Course.group_id, func.count(Session.id))
                          .join(Session, Session.course_id == Course.id)
                          .where(Course.tenant_id == t, Session.start_ts >= now())
                          .group_by(Course.department, Course.group_id)).all()
    depts: dict = {}

    def div(d, g):
        dd = depts.setdefault(d or "", {"department": d, "teachers": 0, "divisions": {}})
        return dd["divisions"].setdefault(g or "", {"division": g, "students": 0, "subjects": 0, "upcoming_classes": 0})
    for d, g, n in students:
        div(d, g)["students"] = n
    for d, g, n in courses:
        div(d, g)["subjects"] = n
    for d, g, n in upcoming:
        div(d, g)["upcoming_classes"] = n
    for d, n in staff:
        depts.setdefault(d or "", {"department": d, "teachers": 0, "divisions": {}})["teachers"] = n
    out = []
    for key in sorted(depts, key=lambda k: (k == "", k)):
        dd = depts[key]
        dd["divisions"] = [dd["divisions"][g] for g in sorted(dd["divisions"], key=lambda g: (g == "", g))]
        out.append(dd)
    return {"departments": out}


@router.post("/roster")
async def upload_roster(file: UploadFile = File(...), department: str = Form(""), division: str = Form(""),
                        db: DbSession = Depends(get_db), user: User = Depends(require("admin"))):
    """CSV/Excel: person_id,name,role,residence,card_id,email (+ optional department, group_id per row).
    The department/division picked in Setup applies to every row that does not name its own."""
    dept, div = _scope(department, division)
    rows = _rows(await file.read(), file.filename)
    ok, errs = 0, []
    pw = hash_password(get_settings().demo_password)
    for i, r in enumerate(rows, start=2):
        try:
            ext = (r.get("person_id") or r.get("roll_no") or r["person_id"]).strip()
            if not ext or not (r.get("name") or "").strip():
                errs.append({"row": i, "error": "person_id and name are required"})
                continue
            p = db.execute(select(Person).where(Person.tenant_id == user.tenant_id, Person.external_id == ext)).scalar()
            if p is None:
                p = Person(id=new_id("per"), tenant_id=user.tenant_id, external_id=ext, name=r["name"].strip(),
                           role=r.get("role", "student").strip() or "student")
                db.add(p)
            p.name = r["name"].strip()
            row_dept, row_div = _scope(r.get("department") or dept, r.get("group_id") or r.get("division") or
                                       (div if p.role == "student" else None))
            p.department = row_dept or p.department
            if p.role == "student":
                p.group_id = row_div or p.group_id
            p.residence = r.get("residence") or p.residence or "day"
            db.flush()
            if r.get("card_id"):
                if not db.execute(select(CardAssignment).where(CardAssignment.card_id == r["card_id"],
                                                               CardAssignment.person_id == p.id)).scalar():
                    db.add(CardAssignment(card_id=r["card_id"].strip(), person_id=p.id, valid_from=now()))
            email = (r.get("email") or f"{ext.lower()}@demo.local").strip().lower()
            if not db.execute(select(User).where(User.email == email)).scalar():
                db.add(User(id=new_id("usr"), tenant_id=user.tenant_id, person_id=p.id, email=email, name=p.name,
                            role="subject" if p.role in ("student", "employee") else "capturer",
                            department=p.department, password_hash=pw))
            ok += 1
        except KeyError as exc:
            errs.append({"row": i, "error": f"missing column {exc}"})
        except HTTPException as exc:
            errs.append({"row": i, "error": exc.detail})
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="setup.roster",
                 target_type="tenant", target_id=user.tenant_id,
                 after={"rows": ok, "errors": len(errs), "department": dept, "division": div})
    db.commit()
    return {"ok": ok, "errors": errs[:50], "department": dept, "division": div}


@router.post("/timetable")
async def upload_timetable(file: UploadFile = File(...), department: str = Form(""), division: str = Form(""),
                           db: DbSession = Depends(get_db), user: User = Depends(require("admin"))):
    """CSV/Excel: session_id,kind,course_code,course_name,room,start,end,capturer_id,enrolled_person_ids (optional).
    With a division picked, each subject belongs to that division and all its students are enrolled,
    so the sheet does not need to list them."""
    dept, div = _scope(department, division)
    rows = _rows(await file.read(), file.filename)
    ok, errs, enrolled_new = 0, [], 0
    division_students = (db.execute(select(Person.id).where(Person.tenant_id == user.tenant_id, Person.group_id == div,
                                                            Person.role == "student", Person.active.is_(True)))
                         .scalars().all() if div else [])
    for i, r in enumerate(rows, start=2):
        try:
            row_dept, row_div = _scope(r.get("department") or dept, r.get("group_id") or r.get("division") or div)
            code = r["course_code"].strip()
            from datetime import datetime
            try:  # check the times before creating anything, so a bad row leaves no empty subject behind
                start, end = to_utc(datetime.fromisoformat(r["start"])), to_utc(datetime.fromisoformat(r["end"]))
            except ValueError:
                raise ValueError("start and end must be a date and time, like 2027-01-05T09:00") from None
            if end <= start:
                raise ValueError("end must be after start")
            if not code:
                raise ValueError("course_code is empty")
            q = select(Course).where(Course.tenant_id == user.tenant_id, Course.code == code)
            if row_div:
                q = q.where(Course.group_id == row_div)
            course = db.execute(q).scalars().first()
            if course is None:
                course = Course(id=new_id("crs"), tenant_id=user.tenant_id, code=code,
                                name=r.get("course_name") or code, department=row_dept, group_id=row_div)
                db.add(course)
                db.flush()
            course.department = course.department or row_dept
            course.group_id = course.group_id or row_div
            room = db.execute(select(Room).where(Room.tenant_id == user.tenant_id,
                                                 Room.name == (r.get("room") or "").strip())).scalar()
            cap = db.execute(select(Person).where(Person.tenant_id == user.tenant_id,
                                                  Person.external_id == (r.get("capturer_id") or "").strip())).scalar()
            sid = r.get("session_id") or new_id("ses")
            s = db.get(Session, sid) or Session(id=sid, tenant_id=user.tenant_id)
            if s.tenant_id != user.tenant_id:
                raise ValueError(f"session_id {sid} belongs to another institution")
            s.kind = r.get("kind") or "class"
            s.course_id, s.room_id = course.id, room.id if room else None
            s.capturer_id = cap.id if cap else None
            s.start_ts, s.end_ts = start, end
            s.title = f"{course.code} {course.name}"
            db.merge(s)
            listed = [p.id for ext in (r.get("enrolled_person_ids") or "").split()
                      if (p := db.execute(select(Person).where(Person.tenant_id == user.tenant_id,
                                                               Person.external_id == ext)).scalar())]
            whole_div = division_students if row_div == div else (
                db.execute(select(Person.id).where(Person.tenant_id == user.tenant_id, Person.group_id == row_div,
                                                   Person.role == "student")).scalars().all() if row_div else [])
            have = set(db.execute(select(Enrollment.person_id).where(Enrollment.course_id == course.id)).scalars())
            for pid in (listed or whole_div):
                if pid not in have:
                    db.add(Enrollment(person_id=pid, course_id=course.id))
                    have.add(pid)
                    enrolled_new += 1
            db.flush()
            ok += 1
        except (KeyError, ValueError) as exc:
            errs.append({"row": i, "error": f"missing column {exc}" if isinstance(exc, KeyError) else str(exc)})
        except HTTPException as exc:
            errs.append({"row": i, "error": exc.detail})
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="setup.timetable",
                 target_type="tenant", target_id=user.tenant_id,
                 after={"rows": ok, "errors": len(errs), "department": dept, "division": div, "enrolled": enrolled_new})
    db.commit()
    return {"ok": ok, "errors": errs[:50], "department": dept, "division": div, "enrolled": enrolled_new}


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
    gate = db.get(Gate, body.gate_id) if body.gate_id else db.execute(select(Gate).where(Gate.wired.is_(True))).scalars().first()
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
