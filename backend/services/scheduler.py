"""Sends the scheduled emails: last month's wrap-up on the 1st, and the daily digest at the set hour.

Runs as a background thread in the API process. Every instance may run it (teammates often each run a
backend against the same Supabase database); a Postgres advisory lock plus an audit-log check ensures
each email goes out once.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import select, text

from backend.core import audit
from backend.core.db import SessionLocal
from backend.core.timeutil import local, local_date, now
from backend.models import AuditLog, Tenant

log = logging.getLogger("checkit.scheduler")
LOCK_KEY = 470118  # arbitrary constant for pg_try_advisory_xact_lock
_started = False


def _already(db, tenant_id: str, action: str, key: str) -> bool:
    return db.execute(select(AuditLog.id).where(AuditLog.tenant_id == tenant_id, AuditLog.action == action,
                                                AuditLog.target_id == key)).first() is not None


def tick() -> list[str]:
    from backend.core.tenancy import tenant_config
    from backend.services import mailer
    from backend.services.digest import send_digest
    from backend.services.monthly_report import prev_month, send_monthly
    done = []
    if not mailer.is_configured():
        return done
    db = SessionLocal()
    try:
        if not db.execute(text("select pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}).scalar():
            return done
        t = now()
        today = local_date(t)
        for tn in db.execute(select(Tenant)).scalars():
            cfg = tenant_config(db, tn.id)
            mr = cfg.get("monthly_report") or {}
            rec = [r for r in mr.get("recipients", []) if r.get("email")]
            if mr.get("auto") and rec and today.day == 1 and local(t).hour >= 7:
                y, m = prev_month(today.year, today.month)
                key = f"{y:04d}-{m:02d}"
                if not _already(db, tn.id, "report.monthly.auto", key):
                    send_monthly(db, tn.id, y, m, rec, "system", "Scheduler", action="report.monthly.auto")
                    done.append(f"monthly {key}")
            dg = cfg.get("daily_digest") or {}
            emails = [r.get("email") for r in dg.get("recipients", []) if r.get("email")]
            if dg.get("auto") and emails and local(t).hour >= int(dg.get("hour", 8)):
                key = str(today)
                if not _already(db, tn.id, "digest.daily", key):
                    err = None
                    try:
                        send_digest(db, tn.id, today - timedelta(days=1), emails)
                    except Exception as e:  # noqa: BLE001
                        err = str(e)
                    audit.record(db, tenant_id=tn.id, actor_id="system", actor_name="Scheduler", action="digest.daily",
                                 target_type="report", target_id=key, after={"to": emails, "ok": err is None, "error": err})
                    done.append(f"digest {key}")
        db.commit()  # also releases the advisory lock
    except Exception:  # noqa: BLE001
        log.exception("scheduler tick failed")
        db.rollback()
    finally:
        db.close()
    return done


def start(interval_s: int = 600) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop():
        time.sleep(30)
        while True:
            tick()
            time.sleep(interval_s)

    threading.Thread(target=loop, name="checkit-scheduler", daemon=True).start()
