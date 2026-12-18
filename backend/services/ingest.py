"""Source-agnostic ingestion: resolve identities, enforce idempotency, store facts.

Adapters only record facts. Flags are raised later by the detection engine.
"""
import hashlib
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import now, to_utc
from backend.models import (
    AttendanceEvent, CardAssignment, Enrollment, EntryLog, Gate, IngestError, Person, Session,
)
from backend.schemas import EntryLogIn, EventIn


class IngestRejected(Exception):
    pass


def _key(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:40]


def resolve_person(db: DbSession, tenant_id: str, *, person_id=None, external_id=None,
                   card_id=None, at=None) -> Person | None:
    if person_id:
        p = db.get(Person, person_id)
        if p and p.tenant_id == tenant_id:
            return p
    if external_id:
        p = db.execute(select(Person).where(Person.tenant_id == tenant_id,
                                            Person.external_id == external_id)).scalar()
        if p:
            return p
    if card_id:
        at = at or now()
        ca = db.execute(select(CardAssignment).join(Person, Person.id == CardAssignment.person_id).where(
            Person.tenant_id == tenant_id, CardAssignment.card_id == card_id,
            or_(CardAssignment.valid_from.is_(None), CardAssignment.valid_from <= at),
            or_(CardAssignment.valid_to.is_(None), CardAssignment.valid_to > at),
        )).scalar()
        if ca:
            return db.get(Person, ca.person_id)
    return None


def match_session(db: DbSession, person: Person, ts) -> Session | None:
    """Find the session this person is expected in at time ts (timetable auto-match)."""
    q = (select(Session).join(Enrollment, Enrollment.course_id == Session.course_id)
         .where(Enrollment.person_id == person.id,
                Session.start_ts - timedelta(minutes=20) <= ts,
                Session.end_ts >= ts, Session.status != "cancelled")
         .order_by(Session.start_ts))
    return db.execute(q).scalars().first()


def log_error(db: DbSession, tenant_id: str, source: str, raw: dict, error: str, batch_id=None):
    db.add(IngestError(tenant_id=tenant_id, source=source, raw=raw, error=error, batch_id=batch_id))


def ingest_event(db: DbSession, tenant_id: str, ev: EventIn, batch_id: str | None = None
                 ) -> tuple[AttendanceEvent | None, str]:
    """Returns (event, outcome) with outcome in created|duplicate|error."""
    ts = to_utc(ev.ts)
    person = resolve_person(db, tenant_id, person_id=ev.person_id, external_id=ev.external_id,
                            card_id=ev.card_id, at=ts)
    if person is None:
        log_error(db, tenant_id, ev.source, ev.model_dump(mode="json"), "Unknown person / card", batch_id)
        return None, "error"
    session = db.get(Session, ev.session_id) if ev.session_id else match_session(db, person, ts)
    if ev.session_id and session is None:
        log_error(db, tenant_id, ev.source, ev.model_dump(mode="json"), "Unknown session", batch_id)
        return None, "error"

    key = ev.idempotency_key or (
        _key(ev.source, ev.source_event_id) if ev.source_event_id
        else _key(ev.source, person.id, session.id if session else "-", ts.isoformat(), ev.device_fp or "")
    )
    existing = db.execute(select(AttendanceEvent).where(AttendanceEvent.idempotency_key == key)).scalar()
    if existing:
        return existing, "duplicate"

    e = AttendanceEvent(
        tenant_id=tenant_id, person_id=person.id, session_id=session.id if session else None, ts=ts,
        source=ev.source, source_event_id=ev.source_event_id, idempotency_key=key,
        source_metadata=ev.source_metadata, device_fp=ev.device_fp, raw_confidence=ev.raw_confidence,
        accepted=ev.accepted, reject_reason=ev.reject_reason, captured_by_user=ev.captured_by_user,
        captured_offline=ev.captured_offline, batch_id=batch_id, received_at=now(),
    )
    db.add(e)
    db.flush()
    return e, "created"


def ingest_entry(db: DbSession, tenant_id: str, ent: EntryLogIn, bounce_s: int = 10
                 ) -> tuple[EntryLog | None, str]:
    ts = to_utc(ent.ts)
    gate = db.get(Gate, ent.gate_id)
    if gate is None or gate.tenant_id != tenant_id:
        log_error(db, tenant_id, ent.source, ent.model_dump(mode="json"), "Unknown gate")
        return None, "error"
    person = resolve_person(db, tenant_id, person_id=ent.person_id, card_id=ent.card_id, at=ts)
    if person is None and ent.card_id:
        # Revoked / unknown card: keep the fact (it is evidence) but note it.
        log_error(db, tenant_id, ent.source, ent.model_dump(mode="json"), "Card not assigned / revoked")
    key = _key("entry", ent.source, ent.source_event_id) if ent.source_event_id else \
        _key("entry", ent.card_id or ent.person_id, ent.gate_id, ent.direction, ts.isoformat())
    if db.execute(select(EntryLog.id).where(EntryLog.idempotency_key == key)).scalar():
        return None, "duplicate"
    # Bounce: the same card at the same gate within a few seconds is one physical swipe.
    who = EntryLog.card_id == ent.card_id if ent.card_id else EntryLog.person_id == (person.id if person else None)
    bounce = db.execute(select(EntryLog.id).where(and_(
        who, EntryLog.gate_id == ent.gate_id, EntryLog.direction == ent.direction,
        EntryLog.ts >= ts - timedelta(seconds=bounce_s), EntryLog.ts <= ts + timedelta(seconds=bounce_s),
    ))).scalar()
    if bounce:
        return None, "duplicate"
    e = EntryLog(tenant_id=tenant_id, person_id=person.id if person else None, card_id=ent.card_id,
                 gate_id=ent.gate_id, direction=ent.direction, ts=ts, source=ent.source,
                 idempotency_key=key, received_at=now())
    db.add(e)
    gate.last_seen = max(gate.last_seen or ts, ts)
    db.flush()
    return e, "created"
