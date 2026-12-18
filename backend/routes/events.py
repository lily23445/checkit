"""Universal ingest + per-source webhooks (HMAC signed)."""
import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session as DbSession

from backend.adapters import WEBHOOK_ADAPTERS
from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.security import STAFF, require
from backend.core.tenancy import DEFAULT_TENANT_ID
from backend.models import AttendanceEvent, EntryLog, Gate, Person, Session, User
from backend.schemas import EntryLogIn, EventIn
from backend.services.ingest import ingest_entry, ingest_event, log_error, resolve_person
from backend.services.pipeline import after_ingest

router = APIRouter(tags=["ingest"])


def _process(db, items: list, tenant_id: str) -> dict:
    counts = {"created": 0, "duplicate": 0, "error": 0}
    created_events = []
    for it in items:
        if isinstance(it, EntryLogIn):
            _, outcome = ingest_entry(db, tenant_id, it)
        else:
            if it.source == "face":
                p = resolve_person(db, tenant_id, person_id=it.person_id, external_id=it.external_id)
                if p and not (p.biometric_consent and (not p.is_minor or p.guardian_consent)):
                    log_error(db, tenant_id, "face", it.model_dump(mode="json"), "No biometric consent on file; dropped")
                    counts["error"] += 1
                    continue
            e, outcome = ingest_event(db, tenant_id, it)
            if outcome == "created":
                created_events.append(e)
        counts[outcome] += 1
    db.flush()
    counts["detection"] = after_ingest(db, tenant_id, created_events)
    db.commit()
    return counts


@router.post("/api/events")
def post_events(body: EventIn | list[EventIn], db: DbSession = Depends(get_db),
                user: User = Depends(require(*STAFF))):
    items = body if isinstance(body, list) else [body]
    return _process(db, items, user.tenant_id)


@router.get("/api/evidence/{kind}/{record_id}")
def evidence_record(kind: str, record_id: str, db: DbSession = Depends(get_db),
                    user: User = Depends(require(*STAFF))):
    if kind == "event":
        row = db.get(AttendanceEvent, record_id)
    elif kind == "entry":
        row = db.get(EntryLog, record_id)
    else:
        raise HTTPException(404, "Evidence record not found.")
    if not row or row.tenant_id != user.tenant_id:
        raise HTTPException(404, "Evidence record not found.")

    person = db.get(Person, row.person_id) if row.person_id else None
    if person and person.tenant_id != user.tenant_id:
        person = None
    person_out = {"id": person.id, "name": person.name, "external_id": person.external_id} if person else None

    if kind == "event":
        session = db.get(Session, row.session_id) if row.session_id else None
        if session and session.tenant_id != user.tenant_id:
            session = None
        return {
            "kind": kind,
            "person": person_out,
            "session": {"id": session.id, "title": session.title, "start_ts": session.start_ts.isoformat(),
                        "end_ts": session.end_ts.isoformat()} if session else None,
            "record": {
                "id": row.id, "tenant_id": row.tenant_id, "person_id": row.person_id,
                "session_id": row.session_id, "ts": row.ts.isoformat(), "received_at": row.received_at.isoformat(),
                "source": row.source, "source_event_id": row.source_event_id, "idempotency_key": row.idempotency_key,
                "source_metadata": row.source_metadata, "device_fp": row.device_fp,
                "raw_confidence": row.raw_confidence, "accepted": row.accepted, "reject_reason": row.reject_reason,
                "captured_by_user": row.captured_by_user, "captured_offline": row.captured_offline,
                "batch_id": row.batch_id, "processed_at": row.processed_at.isoformat() if row.processed_at else None,
                "created_at": row.created_at.isoformat(),
            },
        }

    gate = db.get(Gate, row.gate_id)
    if gate and gate.tenant_id != user.tenant_id:
        gate = None
    return {
        "kind": kind,
        "person": person_out,
        "gate": {"id": gate.id, "name": gate.name} if gate else None,
        "session": None,
        "record": {
            "id": row.id, "tenant_id": row.tenant_id, "person_id": row.person_id, "card_id": row.card_id,
            "gate_id": row.gate_id, "direction": row.direction, "ts": row.ts.isoformat(),
            "received_at": row.received_at.isoformat(), "source": row.source, "idempotency_key": row.idempotency_key,
        },
    }


def verify_signature(source: str, body: bytes, sig: str | None, ts: str | None):
    s = get_settings()
    key = {"rfid": s.webhook_key_rfid, "biometric": s.webhook_key_biometric, "face": s.webhook_key_face}.get(source)
    if not key:
        raise HTTPException(404, "Unknown source")
    if not sig or not ts:
        raise HTTPException(401, "Missing X-Signature / X-Timestamp")
    try:
        if abs(time.time() - int(ts)) > 300:
            raise HTTPException(401, "Stale timestamp")
    except ValueError:
        raise HTTPException(401, "Bad timestamp")
    expect = "sha256=" + hmac.new(key.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, sig):
        raise HTTPException(401, "Bad signature")


def sign(source_key: str, body: bytes) -> dict:
    ts = str(int(time.time()))
    return {"X-Timestamp": ts,
            "X-Signature": "sha256=" + hmac.new(source_key.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()}


@router.post("/webhooks/{source}")
async def webhook(source: str, request: Request, db: DbSession = Depends(get_db),
                  x_signature: str | None = Header(None), x_timestamp: str | None = Header(None)):
    raw = await request.body()
    verify_signature(source, raw, x_signature, x_timestamp)
    adapter = WEBHOOK_ADAPTERS[source]
    try:
        items = adapter.parse(json.loads(raw))
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, f"Cannot parse payload: {exc}")
    # A gate belongs to one institution, so a scan is filed under its gate's tenant; scans from a company's
    # gate must not land in (and be rejected by) the college. Other webhook items keep the default tenant.
    by_tenant: dict[str, list] = {}
    for it in items:
        gate = db.get(Gate, it.gate_id) if isinstance(it, EntryLogIn) else None
        by_tenant.setdefault(gate.tenant_id if gate else DEFAULT_TENANT_ID, []).append(it)
    if len(by_tenant) <= 1:
        return _process(db, items, next(iter(by_tenant), DEFAULT_TENANT_ID))
    total = {"created": 0, "duplicate": 0, "error": 0}
    for tenant_id, group in by_tenant.items():
        part = _process(db, group, tenant_id)
        for k in total:
            total[k] += part[k]
    return total
