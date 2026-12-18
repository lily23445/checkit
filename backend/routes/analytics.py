"""Dashboard, rule precision (reviewer feedback loop), ground-truth evaluation, buddy-pair graph."""
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core.db import get_db
from backend.core.security import REVIEWERS, STAFF, require
from backend.core.timeutil import day_bounds_utc, local, local_date, now
from backend.detection import ml
from backend.detection.types import RULE_LABELS
from backend.models import (
    AttendanceRecord, Case, Course, EntryLog, Flag, Gate, Person, SeedLabel, Session, Suppression, User,
)

router = APIRouter(prefix="/api", tags=["analytics"])


def _latest_day_with_data(db) -> date:
    t = now()
    d = db.execute(select(func.max(Session.start_ts)).join(AttendanceRecord, AttendanceRecord.session_id == Session.id)
                   .where(Session.start_ts <= t)).scalar()
    return local_date(d) if d else local_date(t)


@router.get("/dashboard")
def dashboard(day: str | None = None, db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    d = date.fromisoformat(day) if day else local_date(now())
    a, b = day_bounds_utc(d)
    if not day and not db.execute(select(func.count()).select_from(Session).join(
            AttendanceRecord, AttendanceRecord.session_id == Session.id).where(Session.start_ts >= a, Session.start_ts < b)).scalar():
        d = _latest_day_with_data(db)
        a, b = day_bounds_utc(d)
    rows = db.execute(select(AttendanceRecord.status, AttendanceRecord.strength, func.count())
                      .join(Session, Session.id == AttendanceRecord.session_id)
                      .where(Session.start_ts >= a, Session.start_ts < b)
                      .group_by(AttendanceRecord.status, AttendanceRecord.strength)).all()
    status = defaultdict(int)
    strength = defaultdict(int)
    for st, sg, n in rows:
        status[st] += n
        if st in ("present", "late", "disputed"):
            strength[sg] += n
    counted = sum(v for k, v in status.items() if k != "excused")
    attended = status["present"] + status["late"] + status["disputed"]
    # 30-day trend
    start = d - timedelta(days=29)
    sa, _ = day_bounds_utc(start)
    trend_rows = db.execute(select(Session.start_ts, AttendanceRecord.status, AttendanceRecord.strength)
                            .join(AttendanceRecord, AttendanceRecord.session_id == Session.id)
                            .where(Session.start_ts >= sa, Session.start_ts < b)).all()
    trend = defaultdict(lambda: {"total": 0, "attended": 0, "weak": 0})
    for ts, st, sg in trend_rows:
        k = str(local_date(ts))
        if st == "excused":
            continue
        trend[k]["total"] += 1
        if st in ("present", "late", "disputed"):
            trend[k]["attended"] += 1
            if sg == "weak":
                trend[k]["weak"] += 1
    flags_today = dict(db.execute(select(Flag.rule_or_model, func.count()).where(Flag.day == str(d))
                                  .group_by(Flag.rule_or_model)).all())
    open_cases = dict(db.execute(select(Case.max_severity, func.count()).where(Case.status == "open")
                                 .group_by(Case.max_severity)).all())
    sup_today = db.execute(select(func.count()).select_from(Suppression).where(Suppression.day == str(d))).scalar()
    sessions_today = db.execute(select(Session.status, func.count()).where(Session.start_ts >= a, Session.start_ts < b)
                                .group_by(Session.status)).all()
    live = db.execute(select(func.count()).select_from(Session).where(Session.status == "live")).scalar()
    gates = []
    for g in db.execute(select(Gate)).scalars():
        n = db.execute(select(func.count()).select_from(EntryLog).where(EntryLog.gate_id == g.id, EntryLog.ts >= a,
                                                                        EntryLog.ts < b)).scalar()
        gates.append({"id": g.id, "name": g.name, "wired": g.wired, "status": g.status, "scans": n})
    # per-department attendance
    dept = defaultdict(lambda: {"total": 0, "attended": 0})
    for dep, st, n in db.execute(select(Course.department, AttendanceRecord.status, func.count())
                                 .join(Session, Session.id == AttendanceRecord.session_id)
                                 .join(Course, Course.id == Session.course_id)
                                 .where(Session.start_ts >= a, Session.start_ts < b)
                                 .group_by(Course.department, AttendanceRecord.status)).all():
        if st == "excused":
            continue
        dept[dep]["total"] += n
        if st in ("present", "late", "disputed"):
            dept[dep]["attended"] += n
    return {"day": str(d), "attendance_pct": round(100 * attended / counted, 1) if counted else None,
            "status": dict(status), "strength": dict(strength),
            "trend": [{"day": k, **v, "pct": round(100 * v["attended"] / v["total"], 1) if v["total"] else None,
                       "weak_pct": round(100 * v["weak"] / v["attended"], 1) if v["attended"] else None}
                      for k, v in sorted(trend.items())],
            "flags_by_rule": [{"rule": r, "label": RULE_LABELS.get(r, r), "count": n}
                              for r, n in sorted(flags_today.items(), key=lambda x: -x[1])],
            "open_cases": {"high": open_cases.get("high", 0), "med": open_cases.get("med", 0), "low": open_cases.get("low", 0)},
            "suppressed_today": sup_today, "sessions": dict(sessions_today), "live_sessions": live, "gates": gates,
            "departments": [{"department": k, **v, "pct": round(100 * v["attended"] / v["total"], 1) if v["total"] else None}
                            for k, v in sorted(dept.items(), key=lambda x: str(x[0]))]}


@router.get("/analytics/rules")
def rules_analytics(db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    rows = db.execute(select(Flag.rule_or_model, Flag.status, Flag.dismiss_reason_code, func.count())
                      .group_by(Flag.rule_or_model, Flag.status, Flag.dismiss_reason_code)).all()
    agg = defaultdict(lambda: {"raised": 0, "open": 0, "confirmed": 0, "dismissed": 0, "dismiss_reasons": {}})
    for r, st, reason, n in rows:
        a = agg[r]
        a["raised"] += n
        a[st] = a.get(st, 0) + n
        if st == "dismissed":
            a["dismiss_reasons"][reason or "unspecified"] = n
    sup = dict(db.execute(select(Suppression.rule, func.count()).group_by(Suppression.rule)).all())
    out = []
    for r in RULE_LABELS:
        a = agg.get(r, {"raised": 0, "open": 0, "confirmed": 0, "dismissed": 0, "dismiss_reasons": {}})
        reviewed = a["confirmed"] + a["dismissed"]
        prec = round(a["confirmed"] / reviewed, 3) if reviewed else None
        out.append({"rule": r, "label": RULE_LABELS[r], **a, "suppressed": sup.get(r, 0),
                    "reviewed_precision": prec, "needs_tuning": prec is not None and reviewed >= 5 and prec < 0.2})
    return out


@router.get("/analytics/eval")
def evaluate(db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    """Precision / recall of each rule against the planted ground truth in the synthetic dataset."""
    labels = list(db.execute(select(SeedLabel).where(SeedLabel.tenant_id == user.tenant_id)).scalars())
    if not labels:
        return {"available": False}
    flags = list(db.execute(select(Flag.rule_or_model, Flag.person_ids, Flag.day, Flag.evidence)
                            .where(Flag.tenant_id == user.tenant_id)).all())
    proxy = [l for l in labels if l.kind == "proxy"]
    legit = [l for l in labels if l.kind == "legit"]
    proxy_keys = defaultdict(set)  # person -> days (None = any)
    for l in proxy:
        for p in l.person_ids:
            proxy_keys[p] |= set(l.days) if l.days else {"*"}

    def hits_label(pids, day, l):
        if not set(pids) & set(l.person_ids):
            return False
        return not l.days or day is None or day in l.days

    scen = []
    for l in proxy:
        caught_by = sorted({r for r, pids, day, ev in flags if hits_label(pids, day, l)})
        expected_hit = bool(set(caught_by) & set(l.expected_rules))
        scen.append({"scenario": l.scenario, "description": l.description, "people": len(l.person_ids),
                     "expected_rules": l.expected_rules, "caught_by": caught_by, "caught": expected_hit})
    legit_out = []
    for l in legit:
        raised = sorted({r for r, pids, day, ev in flags if hits_label(pids, day, l) and r in l.expected_rules})
        legit_out.append({"scenario": l.scenario, "description": l.description, "people": len(l.person_ids),
                          "rules_that_should_stay_quiet": l.expected_rules, "false_alarms_from": raised,
                          "ok": not raised})
    per_rule = defaultdict(lambda: {"flags": 0, "true": 0})
    for r, pids, day, ev in flags:
        pr = per_rule[r]
        pr["flags"] += 1
        if any(p in proxy_keys and ("*" in proxy_keys[p] or day is None or day in proxy_keys[p]) for p in pids):
            pr["true"] += 1
    rules = [{"rule": r, "label": RULE_LABELS.get(r, r), "flags": v["flags"], "true_positives": v["true"],
              "precision": round(v["true"] / v["flags"], 3) if v["flags"] else None}
             for r, v in sorted(per_rule.items())]
    caught = sum(1 for s in scen if s["caught"])
    return {"available": True, "recall": round(caught / len(scen), 3) if scen else None, "scenarios_caught": caught,
            "scenarios_total": len(scen), "scenarios": scen, "legit": legit_out, "rules": rules}


@router.get("/buddy-pairs")
def buddy_pairs(days: int = 35, db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    end = local_date(now())
    g = ml.buddy_graph(db, user.tenant_id, end - timedelta(days=days), end)
    flagged = {tuple(sorted(f.person_ids)): {"status": f.status, "case_id": f.case_id}
               for f in db.execute(select(Flag).where(Flag.rule_or_model == "B1")).scalars()}
    for e in g["edges"]:
        e["flag"] = flagged.get(tuple(sorted([e["a"], e["b"]])))
    persons = {p.id: p for p in db.execute(select(Person).where(
        Person.id.in_({x for e in g["edges"] for x in (e["a"], e["b"])} or {"-"}))).scalars()}
    g["nodes"] = [{"id": p.id, "name": p.name, "group": p.group_id} for p in persons.values()]
    return g


# ---------------------------------------------------------------- trained case-risk model
_train_state = {"running": False, "error": None}


@router.get("/ml/status")
def ml_status(user: User = Depends(require(*REVIEWERS))):
    from backend.detection import risk_model
    return {**risk_model.status(), "training": _train_state["running"], "last_error": _train_state["error"]}


@router.post("/ml/train")
def ml_train(user: User = Depends(require("admin", "oversight"))):
    """Retrain on ground truth + every reviewer decision so far, then re-score all cases (runs in background)."""
    import threading
    from backend.core.db import SessionLocal
    from backend.detection import risk_model
    if _train_state["running"]:
        return {"started": False, "reason": "already training"}

    def job():
        _train_state.update(running=True, error=None)
        db = SessionLocal()
        try:
            risk_model.train(db)
        except Exception as exc:
            _train_state["error"] = str(exc)
        finally:
            db.close()
            _train_state["running"] = False
    threading.Thread(target=job, daemon=True).start()
    return {"started": True}


@router.get("/alarms")
def alarms(day: str | None = None, db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF))):
    """System self-check: sudden rule spikes or attendance collapses that point to a broken feed or setting."""
    from backend.services.health import spike_alarms
    d = date.fromisoformat(day) if day else _latest_day_with_data(db)
    return {"day": str(d), "alarms": spike_alarms(db, user.tenant_id, d)}


class WhatIfIn(BaseModel):
    config: dict  # partial tenant config, e.g. {"rules": {"Q2": {"late_code_age_s": 40}}}
    days: int = 7


@router.post("/whatif")
def whatif(body: WhatIfIn, db: DbSession = Depends(get_db), user: User = Depends(require("admin", "oversight"))):
    """Preview how many flags proposed thresholds would raise over recent days. Nothing is saved."""
    from backend.services.health import whatif as run
    return run(db, user.tenant_id, body.config, _latest_day_with_data(db), max(1, min(body.days, 14)))


@router.get("/identity-check")
def identity_check(days: int = 30, db: DbSession = Depends(get_db),
                   user: User = Depends(require("admin", "reviewer", "oversight"))):
    from backend.services.identity import identity_check as run
    return run(db, user.tenant_id, max(7, min(days, 120)))
