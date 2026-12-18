"""Detection pipeline: rules -> flags (idempotent upsert) -> cases -> reconciliation.

Re-running any evaluation is safe: flags are keyed by dedupe_key. Reviewed flags are never touched.
When re-evaluation finds that an open contextual flag no longer holds (late data arrived), the system
annotates it and lowers its confidence; only a human can close it (decision D2).
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from backend.core.dbtypes import upsert
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import fmt_local, local_date, now
from backend.detection import rules as R
from backend.detection.context import load_day
from backend.detection.types import (
    CONTEXTUAL_RULES, RULE_LABELS, SEV_RANK, SUPPORTING_RULES, Collector, FlagDraft,
)
from backend.models import Case, Flag, Person, Suppression
from backend.reconcile import attendance_record


def noisy_or(confs) -> float:
    p = 1.0
    for c in confs:
        p *= (1 - c)
    return round(1 - p, 3)


def _case_key(f: FlagDraft) -> str:
    persons = "+".join(sorted(f.person_ids)) or "none"
    if f.scope == "pattern":
        return f"{f.rule}:{f.period or f.day}:{persons}"
    if f.rule == "T1":
        return f"T1:{f.session_id}"
    return f"day:{f.day}:{persons}"


def _drop_lonely_supporting(drafts: list[FlagDraft]) -> list[FlagDraft]:
    strong_days = {(pid, f.day) for f in drafts if f.rule not in SUPPORTING_RULES for pid in f.person_ids}
    return [f for f in drafts if f.rule not in SUPPORTING_RULES or
            any((pid, f.day) in strong_days for pid in f.person_ids)]


def persist(db: DbSession, tenant_id: str, out: Collector, *, stale_scope: tuple[str, set[str]] | None = None
            ) -> dict:
    """Upsert flags/suppressions. stale_scope=(day, rules) marks open flags of those rules for that day
    that were not re-produced as stale (annotation only)."""
    drafts = _drop_lonely_supporting(out.flags)
    # supporting flags whose partner flag was raised earlier (another run) still count
    lonely = [f for f in out.flags if f.rule in SUPPORTING_RULES and f not in drafts]
    if lonely:
        days = {f.day for f in lonely}
        existing_days = {(pid, fl.day) for fl in db.execute(select(Flag).where(
            Flag.tenant_id == tenant_id, Flag.day.in_(days), Flag.rule_or_model.not_in(SUPPORTING_RULES)
        )).scalars() for pid in fl.person_ids}
        drafts += [f for f in lonely if any((pid, f.day) in existing_days for pid in f.person_ids)]

    keys = [f.dedupe_key for f in drafts]
    existing = {}
    for i in range(0, len(keys), 1000):
        for fl in db.execute(select(Flag).where(Flag.dedupe_key.in_(keys[i:i + 1000]))).scalars():
            existing[fl.dedupe_key] = fl
    persons = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id)).scalars()}
    touched_cases: set[str] = set()
    case_cache: dict[str, Case] = {}
    created = updated = 0
    t = now()
    for f in drafts:
        ck = _case_key(f)
        case = case_cache.get(ck) or db.execute(select(Case).where(Case.pattern_key == ck)).scalar()
        if case is None:
            dept = next((persons[p].department for p in f.person_ids if p in persons), None)
            case = Case(tenant_id=tenant_id, pattern_key=ck, title="", person_ids=sorted(f.person_ids),
                        day=f.day, assigned_role=f.assigned_role, department=dept)
            db.add(case)
            db.flush()
        case_cache[ck] = case
        fl = existing.get(f.dedupe_key)
        if fl is None:
            fl = Flag(tenant_id=tenant_id, case_id=case.id, dedupe_key=f.dedupe_key, event_ids=f.event_ids,
                      person_ids=f.person_ids, session_id=f.session_id, day=f.day, anomaly_type=f.anomaly_type,
                      rule_or_model=f.rule, reason=f.reason, confidence=f.confidence, severity=f.severity,
                      evidence={**f.evidence, "rule_label": RULE_LABELS.get(f.rule, f.rule)})
            db.add(fl)
            created += 1
        elif fl.status == "open":
            was_stale = (fl.evidence or {}).get("stale")
            fl.reason, fl.confidence, fl.severity = f.reason, f.confidence, f.severity
            fl.evidence = {**f.evidence, "rule_label": RULE_LABELS.get(f.rule, f.rule)}
            fl.event_ids, fl.person_ids = f.event_ids, f.person_ids
            if was_stale:
                fl.notes = (fl.notes or []) + [{"by": "system", "type": "evidence_update", "at": t.isoformat(),
                                                "text": "Re-evaluated: the conditions hold again."}]
            fl.updated_at = t
            updated += 1
        touched_cases.add(case.id)
    db.flush()

    # Stale detection (late data cleared the basis of an open flag)
    stale = 0
    if stale_scope:
        day, rule_set = stale_scope
        produced = set(keys)
        for fl in db.execute(select(Flag).where(Flag.tenant_id == tenant_id, Flag.day == day, Flag.status == "open",
                                                Flag.rule_or_model.in_(rule_set))).scalars():
            if fl.dedupe_key in produced or (fl.evidence or {}).get("stale"):
                continue
            fl.evidence = {**(fl.evidence or {}), "stale": True}
            fl.confidence = round(fl.confidence * 0.3, 3)
            fl.severity = "low"
            fl.notes = (fl.notes or []) + [{
                "by": "system", "type": "evidence_update", "at": t.isoformat(),
                "text": f"Re-evaluated at {fmt_local(t, True)}: new data means this rule no longer fires "
                        f"(for example a late gate upload). Confidence lowered; a reviewer still decides."}]
            fl.updated_at = t
            touched_cases.add(fl.case_id)
            stale += 1
        db.flush()

    if out.suppressions:
        rows = [{"tenant_id": tenant_id, "dedupe_key": s.dedupe_key, "rule": s.rule, "reason": s.reason,
                 "detail": s.detail, "person_ids": s.person_ids, "day": s.day, "created_at": t}
                for s in out.suppressions]
        for i in range(0, len(rows), 500):
            upsert(db, Suppression, rows[i:i + 500], ["dedupe_key"])

    refresh_cases(db, touched_cases, persons)
    return {"created": created, "updated": updated, "stale": stale, "suppressed": len(out.suppressions)}


def refresh_cases(db: DbSession, case_ids, persons: dict | None = None):
    if not case_ids:
        return
    persons = persons or {}
    flags_by_case = defaultdict(list)
    for fl in db.execute(select(Flag).where(Flag.case_id.in_(list(case_ids)))).scalars():
        flags_by_case[fl.case_id].append(fl)
    for case in db.execute(select(Case).where(Case.id.in_(list(case_ids)))).scalars():
        fls = flags_by_case.get(case.id, [])
        if not fls:
            continue
        live = [f for f in fls if f.status != "dismissed"]
        conf = noisy_or(f.confidence for f in live) if live else 0.0
        sev = max((f.severity for f in live), key=lambda s: SEV_RANK[s], default="low")
        if conf >= 0.8:
            sev = "high"
        elif conf >= 0.5 and SEV_RANK[sev] < 2:
            sev = "med"
        statuses = {f.status for f in fls}
        case.status = "open" if "open" in statuses else (statuses.pop() if len(statuses) == 1 else "mixed")
        case.confidence, case.max_severity, case.severity_rank = conf, sev, SEV_RANK[sev]
        case.flag_count = len(fls)
        case.assigned_role = "oversight" if any(f.rule_or_model == "T1" for f in fls) else case.assigned_role
        names = [persons[p].name if p in persons else (db.get(Person, p).name if db.get(Person, p) else p)
                 for p in case.person_ids]
        rules = sorted({f.rule_or_model for f in fls}, key=lambda r: -max(SEV_RANK[f.severity] for f in fls if f.rule_or_model == r))
        head = RULE_LABELS.get(rules[0], rules[0])
        who = " & ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")
        case.title = f"{who} — {head}" + (f" (+{len(rules) - 1} more signal{'s' if len(rules) > 2 else ''})" if len(rules) > 1 else "")
        case.updated_at = max(f.updated_at or f.created_at for f in fls)
    db.flush()
    try:
        from backend.detection import risk_model
        risk_model.score_cases(db, list(db.execute(select(Case).where(Case.id.in_(list(case_ids)))).scalars()))
    except Exception as exc:  # the model is an add-on: never block detection
        print("risk model scoring skipped:", exc)


def evaluate_day(db: DbSession, tenant_id: str, day: date, mode: str = "full",
                 only_sessions: set | None = None) -> dict:
    ctx = load_day(db, tenant_id, day)
    out = R.run(ctx, mode=mode, only_sessions=only_sessions)
    stale_scope = (str(day), CONTEXTUAL_RULES | set(R.POINT)) if mode == "full" else None
    res = persist(db, tenant_id, out, stale_scope=stale_scope)
    res["records"] = attendance_record.compute(ctx, db, only_sessions if mode == "realtime" else None)
    return res


def evaluate_events(db: DbSession, tenant_id: str, events) -> dict:
    """Real-time path after ingest: point rules on the affected sessions."""
    by_day = defaultdict(set)
    for e in events:
        if e is None:
            continue
        by_day[local_date(e.ts)].add(e.session_id)
    res = {}
    for d, sids in by_day.items():
        res[str(d)] = evaluate_day(db, tenant_id, d, mode="realtime", only_sessions={s for s in sids if s})
    return res


def evaluate_range(db: DbSession, tenant_id: str, start: date, end: date, log=print) -> None:
    d = start
    while d <= end:
        r = evaluate_day(db, tenant_id, d, mode="full")
        db.commit()
        log(f"  {d}: {r}")
        d += timedelta(days=1)
