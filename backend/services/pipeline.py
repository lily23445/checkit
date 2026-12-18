"""After ingest: run detection inline (instant flags for the demo) or hand off to Celery."""
import logging

from sqlalchemy.orm import Session as DbSession

from backend.core.config import get_settings
from backend.core.timeutil import now
from backend.detection import engine

log = logging.getLogger("pipeline")


def after_ingest(db: DbSession, tenant_id: str, events: list) -> dict:
    events = [e for e in events if e is not None]
    if not events:
        return {}
    if get_settings().processing_mode == "celery":
        try:
            from backend.workers.tasks import process_events
            db.commit()
            process_events.delay([e.id for e in events], tenant_id)
            return {"queued": len(events)}
        except Exception as exc:  # broker down: fall back to inline so nothing is lost
            log.warning("celery unavailable, processing inline: %s", exc)
    res = engine.evaluate_events(db, tenant_id, events)
    for e in events:
        e.processed_at = now()
    return res
