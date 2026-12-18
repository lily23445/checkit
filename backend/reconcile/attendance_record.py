"""Reconcile raw events into one AttendanceRecord per (person, session) with an evidence-strength score.

corroboration = best capture source weight
              + gate entry that day before the session ended
              + campus network / inside geofence
A mark with only one weak source is 'weak'; independent sources agreeing make it 'strong'.
"""
from datetime import timedelta

from sqlalchemy import select
from backend.core.dbtypes import upsert
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import now
from backend.detection.context import DayContext
from backend.models import AttendanceRecord, Flag

SOURCE_WEIGHT = {"qr": 0.4, "portal": 0.3, "manual": 0.4, "csv": 0.3, "ocr": 0.35, "biometric": 0.6, "face": 0.6}
W_GATE, W_HOSTEL, W_NET, W_GEO, P_GEO_OUT = 0.35, 0.15, 0.15, 0.1, 0.2
W_PASSKEY = 0.2  # phone's fingerprint/face lock confirmed at check-in


def strength_of(score: float) -> str:
    if score >= 0.7:
        return "strong"
    if score >= 0.45:
        return "moderate"
    if score > 0:
        return "weak"
    return "none"


def left_early_at(ctx: DayContext, pid: str, s, first):
    """Time of a gate exit during class (after they marked, more than N minutes before the end) with no
    re-entry before the class ended; None if they stayed."""
    margin = timedelta(minutes=ctx.cfg.get("early_leave_minutes", 10))
    out_at = None
    for x in getattr(ctx, "ent_by_person", {}).get(pid, []):
        if x.ts <= max(first, s.start_ts) or x.ts >= s.end_ts:
            continue
        if x.direction == "out" and x.ts < s.end_ts - margin:
            out_at = out_at or x.ts
        elif x.direction == "in" and out_at:
            out_at = None
    return out_at


def compute(ctx: DayContext, db: DbSession, only_sessions: set | None = None) -> int:
    t = now()
    grace = timedelta(minutes=ctx.cfg["grace_minutes"])
    hostel_unwired = any((not g.wired) and g.serves_residence == "hostel" for g in ctx.gates.values())
    # people under an open high-severity flag for a session are 'disputed'
    disputed = set()
    for f in db.execute(select(Flag).where(Flag.tenant_id == ctx.tenant_id, Flag.day == str(ctx.day),
                                           Flag.status == "open", Flag.severity == "high")).scalars():
        if f.session_id:
            for pid in f.person_ids:
                disputed.add((pid, f.session_id))
            for ev in (f.evidence or {}).get("events", []):
                disputed.add((ev.get("person_id"), ev.get("session_id")))
    existing_override = {}
    sids = [s for s in ctx.sessions if only_sessions is None or s in only_sessions]
    if sids:
        for r in db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id.in_(sids),
                                                           AttendanceRecord.manual_override.is_not(None))).scalars():
            existing_override[(r.person_id, r.session_id)] = r.manual_override
    rows = []
    for sid in sids:
        s = ctx.sessions[sid]
        if s.status == "cancelled" or s.start_ts > t:
            continue
        ended = s.end_ts <= t
        enrolled = set(ctx.enrolled.get(s.course_id, set())) if s.course_id else set()
        evs = [e for e in ctx.ev_by_session.get(sid, []) if e.accepted]
        by_person: dict[str, list] = {}
        for e in evs:
            by_person.setdefault(e.person_id, []).append(e)
        for pid in enrolled | set(by_person):
            pe = by_person.get(pid, [])
            person = ctx.persons.get(pid)
            exc = ctx.exception_for(pid, s.start_ts, s.end_ts)
            signals = {"gate": False, "network": None, "geo": None, "device_bound": None, "identity_verified": False}
            score = 0.0
            if pe:
                best = 0.0
                for e in pe:
                    w = SOURCE_WEIGHT.get(e.source, 0.3)
                    if e.source in ("biometric", "face") and e.raw_confidence is not None:
                        w *= e.raw_confidence
                    if e.source in ("qr", "portal"):
                        bound = e.device_fp in ctx.person_bindings.get(pid, set())
                        signals["device_bound"] = bound
                        if not bound:
                            w *= 0.6
                    best = max(best, w)
                    m = e.source_metadata or {}
                    if (m.get("passkey") or {}).get("verified"):
                        signals["identity_verified"] = True
                    if m.get("on_campus_network") is not None:
                        signals["network"] = bool(signals["network"]) or m["on_campus_network"]
                    if m.get("inside_geofence") is not None and m.get("geo_usable", True):
                        signals["geo"] = m["inside_geofence"] if signals["geo"] is None else (signals["geo"] or m["inside_geofence"])
                score = best
                if ctx.gate_in_before(pid, s.end_ts):
                    score += W_GATE
                    signals["gate"] = True
                elif person and person.residence == "hostel" and hostel_unwired:
                    score += W_HOSTEL
                    signals["gate"] = None
                if signals["network"]:
                    score += W_NET
                if signals["identity_verified"]:
                    score += W_PASSKEY
                if signals["geo"] is True:
                    score += W_GEO
                elif signals["geo"] is False:
                    score -= P_GEO_OUT
                score = max(0.05, min(1.0, score))
                first = min(e.ts for e in pe)
                subject_captured = any(e.source in ("qr", "portal", "face", "biometric") for e in pe)
                status = "late" if subject_captured and first > s.start_ts + grace else "present"
                left = left_early_at(ctx, pid, s, first)
                if left:
                    signals["left_early"] = True
                    signals["left_at"] = left.isoformat()
                if (pid, sid) in disputed:
                    status = "disputed"
            else:
                first = None
                if exc or ctx.calendar_for(s):
                    status = "excused"
                elif ended:
                    status = "absent"
                else:
                    continue
            if (pid, sid) in existing_override:
                status = existing_override[(pid, sid)]
            rows.append({"person_id": pid, "session_id": sid, "status": status,
                         "corroboration_score": round(score, 3), "strength": strength_of(score),
                         "sources": sorted({e.source for e in pe}), "signals": signals, "first_seen": first,
                         "event_ids": [e.id for e in pe], "derived_at": t})
    for i in range(0, len(rows), 500):
        upsert(db, AttendanceRecord, rows[i:i + 500], ["person_id", "session_id"],
               ["status", "corroboration_score", "strength", "sources", "signals", "first_seen", "event_ids", "derived_at"])
    return len(rows)
