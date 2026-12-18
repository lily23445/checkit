from celery import Celery
from celery.schedules import crontab

from backend.core.config import get_settings

s = get_settings()
celery = Celery("checkit", broker=s.redis_url, backend=s.redis_url, include=["backend.workers.tasks"])
celery.conf.update(
    timezone=s.tenant_timezone,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        # contextual rules for sessions that ended (gate data may arrive late, so re-run is safe)
        "evaluate-today": {"task": "backend.workers.tasks.evaluate_today", "schedule": 300.0},
        # late uploads: re-check yesterday once more in the evening
        "evaluate-yesterday": {"task": "backend.workers.tasks.evaluate_yesterday", "schedule": crontab(hour=20, minute=0)},
        "nightly": {"task": "backend.workers.tasks.nightly", "schedule": crontab(hour=2, minute=0)},
        "sweep-unprocessed": {"task": "backend.workers.tasks.sweep_unprocessed", "schedule": 60.0},
    },
)
app = celery
