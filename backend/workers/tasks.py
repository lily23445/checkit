from datetime import timedelta

from sqlalchemy import select

from backend.core.db import session_scope
from backend.core.tenancy import DEFAULT_TENANT_ID
from backend.core.timeutil import local_date, now
from backend.detection import engine, ml
from backend.models import AttendanceEvent
from backend.workers.celery_app import celery


@celery.task(name="backend.workers.tasks.process_events")
def process_events(event_ids: list[str], tenant_id: str = DEFAULT_TENANT_ID):
    with session_scope() as db:
        evs = list(db.execute(select(AttendanceEvent).where(AttendanceEvent.id.in_(event_ids))).scalars())
        res = engine.evaluate_events(db, tenant_id, evs)
        for e in evs:
            e.processed_at = now()
        return res


@celery.task(name="backend.workers.tasks.evaluate_today")
def evaluate_today(tenant_id: str = DEFAULT_TENANT_ID):
    with session_scope() as db:
        return engine.evaluate_day(db, tenant_id, local_date(now()), mode="full")


@celery.task(name="backend.workers.tasks.evaluate_yesterday")
def evaluate_yesterday(tenant_id: str = DEFAULT_TENANT_ID):
    with session_scope() as db:
        return engine.evaluate_day(db, tenant_id, local_date(now()) - timedelta(days=1), mode="full")


@celery.task(name="backend.workers.tasks.nightly")
def nightly(tenant_id: str = DEFAULT_TENANT_ID, days: int = 35):
    end = local_date(now())
    with session_scope() as db:
        engine.evaluate_day(db, tenant_id, end - timedelta(days=1), mode="full")
        return ml.run_nightly(db, tenant_id, end - timedelta(days=days), end)


@celery.task(name="backend.workers.tasks.sweep_unprocessed")
def sweep_unprocessed(tenant_id: str = DEFAULT_TENANT_ID):
    """If a worker was down, events are still stored; pick up anything not yet processed."""
    with session_scope() as db:
        evs = list(db.execute(select(AttendanceEvent).where(
            AttendanceEvent.processed_at.is_(None),
            AttendanceEvent.received_at >= now() - timedelta(days=2)).limit(2000)).scalars())
        if not evs:
            return {"swept": 0}
        engine.evaluate_events(db, tenant_id, evs)
        for e in evs:
            e.processed_at = now()
        return {"swept": len(evs)}


@celery.task(name="backend.workers.tasks.reseed")
def reseed():
    from seed.synthetic_data import main
    main(reset=True)
    return {"ok": True}
