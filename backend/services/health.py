"""System self-checks.

spike_alarms: when a rule suddenly fires far more than usual, or attendance collapses for everyone, the
likely cause is the system or the calendar (wrong campus location, Wi-Fi range changed, a gate reader down,
a strike or rain day), not hundreds of people cheating at once. These alarms say so.

whatif: re-run the rules over recent days with proposed thresholds, without saving anything, and compare
the number of flags with the current settings.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core.tenancy import deep_merge
from backend.core.timeutil import day_bounds_utc, local_date
from backend.detection import rules as R
from backend.detection.context import load_day
from backend.detection.types import RULE_LABELS
from backend.models import AttendanceRecord, Flag, Session

LIKELY_CAUSE = {
    "P3": "the campus network list is probably out of date (new Wi-Fi range or ISP). Check Settings → Campus networks.",
    "C4": "the campus location or radius is probably wrong. Check Settings → Campus geofence.",
    "C1": "a gate reader is probably down or its data feed stopped. Check the gate status on the dashboard.",
    "C5": "a gate reader is probably down or its data feed stopped.",
    "Q1": "the classroom QR display may be lagging or the server clock drifting (many expired codes).",
    "Q2": "the classroom QR display may be lagging or the network slow (many late codes).",
    "P4": "a device fingerprint change (browser update) can make many phones look new at once.",
    "T1": "registers may have been imported twice or for the wrong class.",
}


def spike_alarms(db: DbSession, tenant_id: str, day: date, lookback: int = 14) -> list[dict]:
    start = day - timedelta(days=lookback)
    rows = db.execute(select(Flag.day, Flag.rule_or_model, func.count())
                      .where(Flag.tenant_id == tenant_id, Flag.day >= str(start), Flag.day <= str(day))
                      .group_by(Flag.day, Flag.rule_or_model)).all()
    by_rule = defaultdict(dict)
    for d, r, n in rows:
        by_rule[r][d] = n
    alarms = []
    for rule, series in by_rule.items():
        today = series.get(str(day), 0)
        hist = [series.get(str(start + timedelta(days=i)), 0) for i in range(lookback)]
        active = [h for h in hist if h] or [0]
        mean = statistics.mean(hist)
        sd = statistics.pstdev(hist)
        if today >= 10 and today >= mean + 3 * sd and today >= 3 * max(mean, 1):
            alarms.append({
                "kind": "rule_spike", "rule": rule, "label": RULE_LABELS.get(rule, rule), "count": today,
                "usual": round(mean, 1), "times": round(today / max(mean, 1), 1), "severity": "high",
                "message": (f"\"{RULE_LABELS.get(rule, rule)}\" fired {today} times on {day:%d %b}, "
                            f"about {round(today / max(mean, 1))}× the usual {round(mean, 1)} a day."),
                "likely_cause": "When this many people trip the same check at once, " +
                                LIKELY_CAUSE.get(rule, "a data feed or setting probably changed. Check before reviewing "
                                                       "these cases one by one."),
                "_active_days": len(active)})
    # attendance collapse for everybody: likely a strike, rain day, holiday or a feed failure
    a, _ = day_bounds_utc(start)
    _, b = day_bounds_utc(day)
    daily = defaultdict(lambda: [0, 0])
    for ts, st in db.execute(select(Session.start_ts, AttendanceRecord.status)
                             .join(AttendanceRecord, AttendanceRecord.session_id == Session.id)
                             .where(Session.tenant_id == tenant_id, Session.start_ts >= a, Session.start_ts < b)):
        if st == "excused":
            continue
        k = str(local_date(ts))
        daily[k][1] += 1
        daily[k][0] += st in ("present", "late", "disputed")
    from backend.models import CalendarEvent
    on_calendar = db.execute(select(CalendarEvent.id).where(
        CalendarEvent.tenant_id == tenant_id, CalendarEvent.active.is_(True),
        CalendarEvent.start_date <= str(day), CalendarEvent.end_date >= str(day))).first()
    today = daily.get(str(day))
    hist = [v[0] / v[1] for k, v in daily.items() if k != str(day) and v[1] >= 20]
    if today and today[1] >= 20 and len(hist) >= 3 and not on_calendar:
        pct, base = today[0] / today[1], statistics.mean(hist)
        if base - pct >= 0.15:
            alarms.append({
                "kind": "attendance_drop", "severity": "med", "count": round(100 * pct, 1), "usual": round(100 * base, 1),
                "message": f"Attendance on {day:%d %b} was {round(100 * pct)}%, against a usual {round(100 * base)}%.",
                "likely_cause": "A drop this broad is usually a strike, rain or transport day, a festival, or a "
                                "capture device that failed, not individual absence. Add it to the event calendar "
                                "so it isn't held against students."})
    for x in alarms:
        x.pop("_active_days", None)
    return sorted(alarms, key=lambda x: x["severity"] != "high")


def whatif(db: DbSession, tenant_id: str, proposed: dict, end: date, days: int = 7) -> dict:
    """proposed is a partial tenant config, e.g. {"rules": {"Q2": {"late_code_age_s": 40}}}."""
    now_counts, new_counts = defaultdict(int), defaultdict(int)
    now_people, new_people = defaultdict(set), defaultdict(set)
    per_day = []
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        ctx = load_day(db, tenant_id, d)
        if not ctx.sessions:
            continue
        base_cfg = ctx.cfg
        cur = R.run(ctx, mode="full")
        ctx.cfg = deep_merge(base_cfg, proposed)
        new = R.run(ctx, mode="full")
        ctx.cfg = base_cfg
        a, b = defaultdict(int), defaultdict(int)
        for f in cur.flags:
            now_counts[f.rule] += 1
            a[f.rule] += 1
            now_people[f.rule].update(f.person_ids)
        for f in new.flags:
            new_counts[f.rule] += 1
            b[f.rule] += 1
            new_people[f.rule].update(f.person_ids)
        per_day.append({"day": str(d), "current": sum(a.values()), "proposed": sum(b.values())})
    rules = sorted(set(now_counts) | set(new_counts))
    return {"days": len(per_day), "from": per_day[0]["day"] if per_day else None, "to": str(end),
            "current_total": sum(now_counts.values()), "proposed_total": sum(new_counts.values()),
            "per_day": per_day,
            "rules": [{"rule": r, "label": RULE_LABELS.get(r, r), "current": now_counts[r], "proposed": new_counts[r],
                       "change": new_counts[r] - now_counts[r], "people_current": len(now_people[r]),
                       "people_proposed": len(new_people[r])} for r in rules
                      if now_counts[r] or new_counts[r]]}
