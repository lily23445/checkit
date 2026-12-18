"""Append-only, hash-chained audit log. Every row stores sha256(prev_hash + canonical row)."""
import hashlib
import json
from datetime import timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import now
from backend.models import AuditLog

GENESIS = "0" * 64


def _canonical(row: dict) -> str:
    return json.dumps(row, sort_keys=True, default=str, separators=(",", ":"))


def _row_dict(a: AuditLog) -> dict:
    return {"tenant_id": a.tenant_id, "actor_id": a.actor_id, "action": a.action,
            "target_type": a.target_type, "target_id": a.target_id, "before": a.before,
            "after": a.after, "note": a.note, "at": a.at.astimezone(timezone.utc).isoformat()}


def record(db: DbSession, *, tenant_id: str, actor_id: str, actor_name: str | None, action: str,
           target_type: str, target_id: str, before: dict | None = None, after: dict | None = None,
           note: str | None = None) -> AuditLog:
    # Serialise writers so the chain has a single order.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(424242)"))
    last = db.execute(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1)).scalar()
    prev = last or GENESIS
    a = AuditLog(tenant_id=tenant_id, actor_id=actor_id, actor_name=actor_name, action=action,
                 target_type=target_type, target_id=target_id, before=before, after=after,
                 note=note, at=now().replace(microsecond=0), prev_hash=prev, hash="")
    a.hash = hashlib.sha256((prev + _canonical(_row_dict(a))).encode()).hexdigest()
    db.add(a)
    db.flush()
    return a


def verify_chain(db: DbSession) -> dict:
    prev = GENESIS
    n = 0
    for a in db.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        expect = hashlib.sha256((prev + _canonical(_row_dict(a))).encode()).hexdigest()
        if a.prev_hash != prev or a.hash != expect:
            return {"ok": False, "checked": n, "broken_at": a.id}
        prev = a.hash
        n += 1
    return {"ok": True, "checked": n, "head": prev}
