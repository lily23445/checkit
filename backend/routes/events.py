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
from backend.models import Person, User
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
    return _process(db, items, DEFAULT_TENANT_ID)
