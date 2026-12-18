"""Deterministic rules. Each rule reads a DayContext and writes FlagDrafts / SuppressionDrafts.

Every flag carries: a one-sentence reason, evidence (the clashing facts), confidence, severity and the
suppressions that were checked. Nothing here decides guilt; humans review.
"""
from collections import defaultdict
from datetime import timedelta

from backend.core.tenancy import rule_cfg
from backend.core.timeutil import fmt_local
from backend.detection.context import DayContext
from backend.detection.types import Collector

SUBJECT_SOURCES = {"qr", "portal"}


# ---------- helpers ------------------------------------------------------------------------
def pname(ctx: DayContext, pid: str | None) -> str:
    p = ctx.persons.get(pid) if pid else None
    return p.name if p else (pid or "Unknown")


def stitle(ctx: DayContext, s) -> str:
    c = ctx.courses.get(s.course_id) if s.course_id else None
    r = ctx.room_of(s)
    name = c.code if c else (s.title or "Session")
    return f"{name} ({r.name if r else 'no room'}, {fmt_local(s.start_ts)})"


def ev_json(ctx: DayContext, e) -> dict:
    m = e.source_metadata or {}
    return {"id": e.id, "kind": "event", "person_id": e.person_id, "person": pname(ctx, e.person_id),
            "session_id": e.session_id, "ts": e.ts.isoformat(), "source": e.source,
            "device": e.device_fp, "accepted": e.accepted, "reject_reason": e.reject_reason,
            "ip": m.get("ip"), "on_campus_network": m.get("on_campus_network"),
            "geo_distance_m": m.get("geo_distance_m"), "code_age_s": m.get("code_age_s"),
            "room": (ctx.room_of(ctx.sessions[e.session_id]).name
                     if e.session_id in ctx.sessions and ctx.room_of(ctx.sessions[e.session_id]) else None)}


def ent_json(ctx: DayContext, x) -> dict:
    g = ctx.gates.get(x.gate_id)
    return {"id": x.id, "kind": "entry", "person_id": x.person_id, "person": pname(ctx, x.person_id),
            "card_id": x.card_id, "gate": g.name if g else x.gate_id, "direction": x.direction,
            "ts": x.ts.isoformat()}


def short_fp(fp: str | None) -> str:
    return f"…{fp[-6:]}" if fp else "unknown"


def enabled(ctx, rid):
    return rule_cfg(ctx.cfg, rid).get("enabled", True)


def _in_scope(e, only_sessions):
    return only_sessions is None or e.session_id in only_sessions


# ---------- point rules -------------------------------------------------------------------------
def p1_duplicates(ctx: DayContext, out: Collector, only_sessions=None):
    groups = defaultdict(list)
    for e in ctx.events:
        if e.session_id and _in_scope(e, only_sessions):
            groups[(e.person_id, e.session_id)].append(e)
    for (pid, sid), evs in groups.items():
        acc = [e for e in evs if e.accepted]
        s = ctx.sessions.get(sid)
        if s is None:
            continue
        by_src = defaultdict(list)
        for e in acc:
            by_src[e.source].append(e)
        dup_src = [src for src, v in by_src.items() if len(v) >= 2]
        acc_devices = {e.device_fp for e in acc}
        retries = [e for e in evs if e.reject_reason == "already_marked" and e.device_fp not in acc_devices]
        if not dup_src and not retries:
            continue
        if retries:
            reason = (f"{pname(ctx, pid)} was already marked in {stitle(ctx, s)}, then someone tried to mark "
                      f"them again from a different device ({short_fp(retries[0].device_fp)}).")
            conf, sev = 0.5, "med"
        else:
            reason = f"{pname(ctx, pid)} has {len(by_src[dup_src[0]])} separate '{dup_src[0]}' marks for {stitle(ctx, s)}."
            conf, sev = 0.25, "low"
        evid = acc + retries
        out.flag(rule="P1", dedupe_key=f"P1:{sid}:{pid}", person_ids=[pid], session_id=sid, day=str(ctx.day),
                 reason=reason, confidence=conf, severity=sev, event_ids=[e.id for e in evid],
                 evidence={"events": [ev_json(ctx, e) for e in evid]})


def p2_shared_device(ctx: DayContext, out: Collector, only_sessions=None):
    for sid, evs in ctx.ev_by_session.items():
        if only_sessions is not None and sid not in only_sessions:
            continue
        s = ctx.sessions.get(sid)
        if s is None:
            continue
        by_dev = defaultdict(list)
        for e in evs:
            if not e.device_fp or e.source not in SUBJECT_SOURCES | {"manual"}:
                continue
            if e.accepted or e.reject_reason in ("device_bound_other", "already_marked"):
                by_dev[e.device_fp].append(e)
        for fp, devs in by_dev.items():
            persons = sorted({e.person_id for e in devs})
            if len(persons) < 2:
                continue
            if fp in ctx.capturer_devices:
                out.suppress(rule="P2", dedupe_key=f"P2:{sid}:{fp}", reason="capturer_device",
                             detail=f"Device {short_fp(fp)} marked {len(persons)} people in {stitle(ctx, s)}, "
                                    f"but it is a teacher/HR capture device (roll call).",
                             person_ids=persons, day=str(ctx.day))
                continue
            owner = ctx.bindings.get(fp)
            names = ", ".join(pname(ctx, p) for p in persons)
            span = (max(e.ts for e in devs) - min(e.ts for e in devs)).total_seconds()
            owner_txt = f", registered to {pname(ctx, owner)}" if owner else ""
            out.flag(rule="P2", dedupe_key=f"P2:{sid}:{fp}", person_ids=persons, session_id=sid, day=str(ctx.day),
                     reason=(f"One phone ({short_fp(fp)}{owner_txt}) was used to mark {len(persons)} people "
                             f"in {stitle(ctx, s)} within {int(span)} s: {names}."),
                     confidence=0.75, severity="high", event_ids=[e.id for e in devs],
                     evidence={"events": [ev_json(ctx, e) for e in devs],
                               "computed": {"device": fp, "device_owner": owner, "persons": len(persons),
                                            "span_s": int(span)}})


def p3_off_network(ctx: DayContext, out: Collector, only_sessions=None):
    for e in ctx.events:
        if not (e.accepted and e.source in SUBJECT_SOURCES and _in_scope(e, only_sessions)):
            continue
        s = ctx.sessions.get(e.session_id)
        m = e.source_metadata or {}
        if s is None or s.remote_allowed or m.get("on_campus_network") is not False:
            continue
        if m.get("inside_geofence") is True:
            continue
        out.flag(rule="P3", dedupe_key=f"P3:{e.id}", person_ids=[e.person_id], session_id=s.id, day=str(ctx.day),
                 reason=f"{pname(ctx, e.person_id)} checked in to {stitle(ctx, s)} from a non-campus network ({m.get('ip')}).",
                 confidence=0.15, severity="low", event_ids=[e.id], evidence={"events": [ev_json(ctx, e)]})


def p4_low_confidence(ctx: DayContext, out: Collector, only_sessions=None):
    thr = rule_cfg(ctx.cfg, "P4").get("min_confidence", 0.8)
    for e in ctx.events:
        if e.accepted and e.source in ("face", "biometric", "ocr") and e.raw_confidence is not None \
                and e.raw_confidence < thr and _in_scope(e, only_sessions):
            out.flag(rule="P4", dedupe_key=f"P4:{e.id}", person_ids=[e.person_id], session_id=e.session_id,
                     day=str(ctx.day),
                     reason=(f"{pname(ctx, e.person_id)}'s {e.source} match score was {e.raw_confidence:.2f}, "
                             f"below the {thr:.2f} threshold."),
                     confidence=0.45, severity="med", event_ids=[e.id],
                     evidence={"events": [ev_json(ctx, e)], "computed": {"threshold": thr}})


def p5_outside_window(ctx: DayContext, out: Collector, only_sessions=None):
    early = timedelta(minutes=ctx.cfg["early_minutes"])
    tol = timedelta(seconds=ctx.cfg["clock_tolerance_s"])
    for e in ctx.events:
        s = ctx.sessions.get(e.session_id)
        if not (e.accepted and s and _in_scope(e, only_sessions)) or e.source == "csv":
            continue
        if s.start_ts - early - tol <= e.ts <= s.end_ts + tol:
            continue
        if ctx.exception_for(e.person_id, s.start_ts, s.end_ts, {"late_permitted"}):
            out.suppress(rule="P5", dedupe_key=f"P5:{e.id}", reason="late_permitted",
                         detail=f"{pname(ctx, e.person_id)} marked outside the window but had approved late entry.",
                         person_ids=[e.person_id], day=str(ctx.day))
            continue
        out.flag(rule="P5", dedupe_key=f"P5:{e.id}", person_ids=[e.person_id], session_id=s.id, day=str(ctx.day),
                 reason=(f"{pname(ctx, e.person_id)} was marked at {fmt_local(e.ts)}, outside {stitle(ctx, s)} "
                         f"({fmt_local(s.start_ts)}–{fmt_local(s.end_ts)})."),
                 confidence=0.2, severity="low", event_ids=[e.id], evidence={"events": [ev_json(ctx, e)]})


def q1_invalid_qr(ctx: DayContext, out: Collector, only_sessions=None):
    need = rule_cfg(ctx.cfg, "Q1").get("min_expired_attempts", 2)
    groups = defaultdict(list)
    for e in ctx.events:
        if e.source == "qr" and not e.accepted and e.reject_reason in ("invalid_signature", "expired", "future") \
                and _in_scope(e, only_sessions) and not e.captured_offline:
            groups[(e.person_id, e.session_id)].append(e)
    for (pid, sid), evs in groups.items():
        s = ctx.sessions.get(sid)
        bad = [e for e in evs if e.reject_reason == "invalid_signature"]
        if bad:
            reason = f"{pname(ctx, pid)} submitted a forged/altered QR code for {stitle(ctx, s) if s else sid}."
            conf, sev = 0.8, "high"
        elif len(evs) >= need:
            reason = (f"{pname(ctx, pid)} tried {len(evs)} expired QR codes for {stitle(ctx, s) if s else sid} "
                      f"(codes up to {max((e.source_metadata or {}).get('code_age_s') or 0 for e in evs):.0f} s old) — "
                      f"consistent with a forwarded screenshot.")
            conf, sev = 0.45, "med"
        else:
            continue
        out.flag(rule="Q1", dedupe_key=f"Q1:{sid}:{pid}", person_ids=[pid], session_id=sid, day=str(ctx.day),
                 reason=reason, confidence=conf, severity=sev, event_ids=[e.id for e in evs],
                 evidence={"events": [ev_json(ctx, e) for e in evs]})


def q2_relay_latency(ctx: DayContext, out: Collector, only_sessions=None):
    late = rule_cfg(ctx.cfg, "Q2").get("late_code_age_s", 25)
    for e in ctx.events:
        m = e.source_metadata or {}
        if not (e.accepted and e.source == "qr" and _in_scope(e, only_sessions)):
            continue
        age = m.get("code_age_s")
        offsite = m.get("on_campus_network") is False or m.get("inside_geofence") is False
        if age is None or age < late or not offsite:
            continue
        s = ctx.sessions.get(e.session_id)
        out.flag(rule="Q2", dedupe_key=f"Q2:{e.id}", person_ids=[e.person_id], session_id=e.session_id,
                 day=str(ctx.day),
                 reason=(f"{pname(ctx, e.person_id)} used a QR code {age:.0f} s after it appeared, from off campus "
                         f"(network {m.get('ip')}{', %s m away' % m.get('geo_distance_m') if m.get('geo_distance_m') else ''}) "
                         f"for {stitle(ctx, s) if s else ''} — the pattern of a forwarded code."),
                 confidence=0.55, severity="med", event_ids=[e.id],
                 evidence={"events": [ev_json(ctx, e)], "computed": {"code_age_s": age, "threshold_s": late}})


def db1_unregistered_device(ctx: DayContext, out: Collector, only_sessions=None):
    for e in ctx.events:
        if not (e.accepted and e.source in SUBJECT_SOURCES and e.device_fp and _in_scope(e, only_sessions)):
            continue
        m = e.source_metadata or {}
        mine = ctx.person_bindings.get(e.person_id, set())
        flagged = (m.get("binding") or {}).get("unapproved_device") or (
            mine and e.device_fp not in mine and ctx.bindings.get(e.device_fp) is None)
        if not flagged:
            continue
        out.flag(rule="DB1", dedupe_key=f"DB1:{e.id}", person_ids=[e.person_id], session_id=e.session_id,
                 day=str(ctx.day),
                 reason=(f"{pname(ctx, e.person_id)} checked in from a new device ({short_fp(e.device_fp)}) "
                         f"and has already used this month's free device change."),
                 confidence=0.4, severity="med", event_ids=[e.id],
                 evidence={"events": [ev_json(ctx, e)], "computed": {"registered_devices": sorted(mine)}})


def i1_retroactive(ctx: DayContext, out: Collector, only_sessions=None):
    hours = rule_cfg(ctx.cfg, "I1").get("late_hours", 24)
    for e in ctx.events:
        s = ctx.sessions.get(e.session_id)
        if not (e.accepted and s and e.source in ("csv", "manual", "ocr") and _in_scope(e, only_sessions)):
            continue
        lag = e.received_at - s.end_ts
        if lag < timedelta(hours=hours):
            continue
        if ctx.exception_for(e.person_id, s.start_ts, s.end_ts):
            out.suppress(rule="I1", dedupe_key=f"I1:{e.id}", reason="approved_exception",
                         detail=f"Late change for {pname(ctx, e.person_id)} is backed by an approved exception.",
                         person_ids=[e.person_id], day=str(ctx.day))
            continue
        out.flag(rule="I1", dedupe_key=f"I1:{e.id}", person_ids=[e.person_id], session_id=s.id, day=str(ctx.day),
                 reason=(f"{pname(ctx, e.person_id)} was marked present for {stitle(ctx, s)} by a {e.source} import "
                         f"{lag.days} days {lag.seconds // 3600} h after the session ended."),
                 confidence=0.5, severity="med", event_ids=[e.id],
                 evidence={"events": [ev_json(ctx, e)],
                           "computed": {"received_at": e.received_at.isoformat(), "lag_hours": round(lag.total_seconds() / 3600, 1),
                                        "batch_id": e.batch_id}})


def c3_overlap(ctx: DayContext, out: Collector, only_sessions=None):
    minimum = timedelta(minutes=rule_cfg(ctx.cfg, "C3").get("overlap_min", 5))
    for pid, evs in ctx.ev_by_person.items():
        acc = [e for e in evs if e.accepted and e.session_id in ctx.sessions]
        sids = sorted({e.session_id for e in acc})
        for i, a in enumerate(sids):
            for b in sids[i + 1:]:
                if only_sessions is not None and a not in only_sessions and b not in only_sessions:
                    continue
                sa, sb = ctx.sessions[a], ctx.sessions[b]
                ov = min(sa.end_ts, sb.end_ts) - max(sa.start_ts, sb.start_ts)
                if ov <= minimum:
                    continue
                if any(c.type == "merge" for c in ctx.changes.get(a, []) + ctx.changes.get(b, [])):
                    continue
                evid = [e for e in acc if e.session_id in (a, b)]
                out.flag(rule="C3", dedupe_key=f"C3:{pid}:{min(a, b)}:{max(a, b)}", person_ids=[pid], day=str(ctx.day),
                         session_id=a,
                         reason=(f"{pname(ctx, pid)} is marked present in both {stitle(ctx, sa)} and "
                                 f"{stitle(ctx, sb)}, which overlap by {int(ov.total_seconds() // 60)} min."),
                         confidence=0.75, severity="high", event_ids=[e.id for e in evid], anomaly_type="contextual",
                         evidence={"events": [ev_json(ctx, e) for e in evid],
                                   "computed": {"overlap_min": int(ov.total_seconds() // 60)}})


def c4_geofence(ctx: DayContext, out: Collector, only_sessions=None):
    p = rule_cfg(ctx.cfg, "C4")
    campus = ctx.cfg["campus"]
    for e in ctx.events:
        m = e.source_metadata or {}
        s = ctx.sessions.get(e.session_id)
        if not (e.accepted and s and e.source in SUBJECT_SOURCES and _in_scope(e, only_sessions)):
            continue
        d, acc = m.get("geo_distance_m"), (m.get("geo") or {}).get("accuracy") or 0
        if d is None or acc > p.get("max_accuracy_m", 500) or d <= campus["radius_m"] + p.get("extra_m", 300):
            continue
        if s.remote_allowed:
            continue
        exc = ctx.exception_for(e.person_id, s.start_ts, s.end_ts, {"od", "wfh", "sports"})
        if exc:
            out.suppress(rule="C4", dedupe_key=f"C4:{e.id}", reason=f"exception_{exc.type}",
                         detail=f"{pname(ctx, e.person_id)} checked in {d} m away but was on approved {exc.type.upper()}.",
                         person_ids=[e.person_id], day=str(ctx.day))
            continue
        out.flag(rule="C4", dedupe_key=f"C4:{e.id}", person_ids=[e.person_id], session_id=s.id, day=str(ctx.day),
                 reason=(f"{pname(ctx, e.person_id)}'s check-in for {stitle(ctx, s)} came from {d / 1000:.1f} km "
                         f"away from campus (GPS accuracy ±{acc:.0f} m)."),
                 confidence=0.55, severity="med", event_ids=[e.id], anomaly_type="contextual",
                 evidence={"events": [ev_json(ctx, e)], "computed": {"distance_m": d, "accuracy_m": acc,
                                                                     "campus_radius_m": campus["radius_m"]}})


# ---------- contextual rules (need other sources; run at session end / day end) --------------------
def c1_no_entry(ctx: DayContext, out: Collector, only_sessions=None):
    hostel_unwired = any((not g.wired) and g.serves_residence == "hostel" for g in ctx.gates.values())
    for pid, evs in ctx.ev_by_person.items():
        acc = [e for e in evs if e.accepted and e.session_id in ctx.sessions
               and not ctx.sessions[e.session_id].remote_allowed]
        if not acc:
            continue
        person = ctx.persons.get(pid)
        if person is None or person.role not in ("student", "employee"):
            continue
        last_end = max(ctx.sessions[e.session_id].end_ts for e in acc)
        first = min(e.ts for e in acc)
        if ctx.gate_in_before(pid, last_end):
            continue
        key = f"C1:{ctx.day}:{pid}"
        exc = ctx.exception_for(pid, first, last_end)
        if exc:
            out.suppress(rule="C1", dedupe_key=key, reason=f"exception_{exc.type}",
                         detail=f"{pname(ctx, pid)} had no gate entry but an approved {exc.type} exception.",
                         person_ids=[pid], day=str(ctx.day))
            continue
        if person.residence == "hostel" and hostel_unwired:
            out.suppress(rule="C1", dedupe_key=key, reason="hostel_gate_unwired",
                         detail=f"{pname(ctx, pid)} lives in the hostel; the hostel gate is not connected.",
                         person_ids=[pid], day=str(ctx.day))
            continue
        deg = ctx.gate_degraded_before(last_end)
        if deg:
            g = ctx.gates.get(deg[0])
            out.suppress(rule="C1", dedupe_key=key, reason="gate_degraded",
                         detail=(f"No gate entry for {pname(ctx, pid)}, but {g.name if g else deg[0]} recorded no "
                                 f"scans {fmt_local(deg[1])}–{fmt_local(deg[2])} (likely down)."),
                         person_ids=[pid], day=str(ctx.day))
            continue
        sess = sorted({e.session_id for e in acc}, key=lambda s: ctx.sessions[s].start_ts)
        out.flag(rule="C1", dedupe_key=key, person_ids=[pid], day=str(ctx.day),
                 reason=(f"{pname(ctx, pid)} was marked present in {len(sess)} session(s) on {ctx.day:%d %b} "
                         f"(first at {fmt_local(first)}) but never entered through any campus gate."),
                 confidence=0.35, severity="low", event_ids=[e.id for e in acc], anomaly_type="contextual",
                 evidence={"events": [ev_json(ctx, e) for e in acc], "entry_logs": [],
                           "computed": {"sessions": [stitle(ctx, ctx.sessions[s]) for s in sess],
                                        "gates_checked": [g.name for g in ctx.gates.values() if g.wired]}})


def c2_impossible_travel(ctx: DayContext, out: Collector, only_sessions=None):
    win = timedelta(minutes=rule_cfg(ctx.cfg, "C2").get("window_min", 10))
    speed = ctx.cfg["walking_speed_m_per_min"]
    for e in ctx.events:
        s = ctx.sessions.get(e.session_id)
        if not (e.accepted and s) or ctx.is_capturer_event(e):
            continue
        room = ctx.room_of(s)
        if room is None:
            continue
        for x in ctx.ent_by_person.get(e.person_id, []):
            if abs(x.ts - e.ts) > win:
                continue
            g = ctx.gates.get(x.gate_id)
            if g is None:
                continue
            dist = ctx.distance(room, g)
            need_min = dist / speed
            gap_min = abs((x.ts - e.ts).total_seconds()) / 60
            if gap_min * 2 + 2 >= need_min:  # generous: people run, clocks drift
                continue
            out.flag(rule="C2", dedupe_key=f"C2:{e.id}:{x.id}", person_ids=[e.person_id], session_id=s.id,
                     day=str(ctx.day), anomaly_type="contextual",
                     reason=(f"{pname(ctx, e.person_id)} was marked in {stitle(ctx, s)} at {fmt_local(e.ts)}, but "
                             f"their ID card was used at {g.name} at {fmt_local(x.ts)} — {dist / 1000:.1f} km apart "
                             f"(≈{need_min:.0f} min walk)."),
                     confidence=0.8, severity="high", event_ids=[e.id],
                     evidence={"events": [ev_json(ctx, e)], "entry_logs": [ent_json(ctx, x)],
                               "computed": {"distance_m": round(dist), "gap_min": round(gap_min, 1),
                                            "required_walk_min": round(need_min, 1)}})
            break


def c5_entry_without_marks(ctx: DayContext, out: Collector, only_sessions=None):
    need = rule_cfg(ctx.cfg, "C5").get("min_sessions", 3)
    for pid, ents in ctx.ent_by_person.items():
        p = ctx.persons.get(pid)
        if p is None or p.role != "student":
            continue
        ins = [x for x in ents if x.direction == "in" and x.ts >= ctx.day_start]
        if not ins or ctx.accepted(person_id=pid):
            continue
        expected = [s for s in ctx.sessions.values() if s.course_id in ctx.person_courses.get(pid, set())
                    and s.status != "cancelled"]
        if len(expected) < need:
            continue
        if ctx.exception_for(pid, min(s.start_ts for s in expected), max(s.end_ts for s in expected)):
            continue
        out.flag(rule="C5", dedupe_key=f"C5:{ctx.day}:{pid}", person_ids=[pid], day=str(ctx.day),
                 anomaly_type="contextual",
                 reason=(f"{pname(ctx, pid)}'s ID card entered campus at {fmt_local(ins[0].ts)} "
                         f"({ctx.gates[ins[0].gate_id].name if ins[0].gate_id in ctx.gates else ''}) but they attended "
                         f"none of their {len(expected)} sessions — possible card lent to someone else."),
                 confidence=0.3, severity="low", event_ids=[],
                 evidence={"entry_logs": [ent_json(ctx, x) for x in ins[:5]],
                           "computed": {"expected_sessions": len(expected)}})


def c6_exit_during(ctx: DayContext, out: Collector, only_sessions=None):
    margin = timedelta(minutes=10)
    for e in ctx.events:
        s = ctx.sessions.get(e.session_id)
        if not (e.accepted and s):
            continue
        ents = ctx.ent_by_person.get(e.person_id, [])
        for x in ents:
            if x.direction != "out" or not (s.start_ts + margin <= x.ts <= s.end_ts - margin) or x.ts < e.ts:
                continue
            back = [y for y in ents if y.direction == "in" and x.ts < y.ts <= s.end_ts]
            if back:
                continue
            if ctx.exception_for(e.person_id, x.ts, s.end_ts):
                continue
            if any(c.type == "time" for c in ctx.changes.get(s.id, [])):
                continue
            g = ctx.gates.get(x.gate_id)
            out.flag(rule="C6", dedupe_key=f"C6:{e.id}", person_ids=[e.person_id], session_id=s.id, day=str(ctx.day),
                     anomaly_type="contextual",
                     reason=(f"{pname(ctx, e.person_id)} marked present in {stitle(ctx, s)} at {fmt_local(e.ts)}, then "
                             f"exited campus via {g.name if g else 'a gate'} at {fmt_local(x.ts)}, "
                             f"{int((s.end_ts - x.ts).total_seconds() // 60)} min before the session ended."),
                     confidence=0.5, severity="med", event_ids=[e.id],
                     evidence={"events": [ev_json(ctx, e)], "entry_logs": [ent_json(ctx, x)]})
            break


def t1_capturer_inflation(ctx: DayContext, out: Collector, only_sessions=None):
    p = rule_cfg(ctx.cfg, "T1")
    for sid, s in ctx.sessions.items():
        evs = [e for e in ctx.ev_by_session.get(sid, []) if e.accepted and e.source in ("manual", "csv", "ocr")]
        if not evs:
            continue
        enrolled = ctx.enrolled.get(s.course_id, set())
        weak = []
        for e in evs:
            pid = e.person_id
            if ctx.gate_in_before(pid, s.end_ts):
                continue
            other = [o for o in ctx.ev_by_person.get(pid, []) if o.accepted and o.source in ("qr", "portal", "biometric", "face")]
            if other:
                continue
            per = ctx.persons.get(pid)
            if per and per.residence == "hostel":
                continue
            if ctx.exception_for(pid, s.start_ts, s.end_ts):
                continue
            weak.append(e)
        share = len(weak) / max(1, len(enrolled))
        if len(weak) < p.get("min_persons", 5) or share < p.get("min_share", 0.15):
            continue
        capturer = s.capturer_id
        if any(c.type == "note" for c in ctx.changes.get(sid, [])):
            out.suppress(rule="T1", dedupe_key=f"T1:{sid}", reason="capturer_explained",
                         detail=f"{len(weak)} unsupported marks in {stitle(ctx, s)}; capturer filed an explanation.",
                         person_ids=[capturer] if capturer else [], day=str(ctx.day))
            continue
        out.flag(rule="T1", dedupe_key=f"T1:{sid}", person_ids=[capturer] if capturer else [], session_id=sid,
                 day=str(ctx.day), anomaly_type="capturer", assigned_role="oversight",
                 reason=(f"{pname(ctx, capturer)} marked {len(evs)} present in {stitle(ctx, s)}; {len(weak)} of them "
                         f"({share:.0%} of the class) have no gate entry and no other check-in anywhere that day."),
                 confidence=0.75, severity="high", event_ids=[e.id for e in weak],
                 evidence={"events": [ev_json(ctx, e) for e in weak],
                           "computed": {"marked": len(evs), "unsupported": len(weak), "enrolled": len(enrolled),
                                        "unsupported_people": [pname(ctx, e.person_id) for e in weak]}})


def o1_missing_out(ctx: DayContext, out: Collector, only_sessions=None):
    if ctx.cfg.get("mode") != "organization":
        return
    hours = timedelta(hours=rule_cfg(ctx.cfg, "O1").get("hours", 14))
    for pid, ents in ctx.ent_by_person.items():
        ins = [x for x in ents if x.direction == "in"]
        if not ins:
            continue
        last_in = ins[-1]
        if any(x.direction == "out" and x.ts > last_in.ts for x in ents):
            continue
        if last_in.ts + hours > max(x.ts for x in ctx.entries):
            continue
        out.flag(rule="O1", dedupe_key=f"O1:{ctx.day}:{pid}", person_ids=[pid], day=str(ctx.day),
                 reason=f"{pname(ctx, pid)} punched in at {fmt_local(last_in.ts)} with no exit punch.",
                 confidence=0.15, severity="low", anomaly_type="data_quality",
                 evidence={"entry_logs": [ent_json(ctx, last_in)]})


POINT = {"P1": p1_duplicates, "P2": p2_shared_device, "P3": p3_off_network, "P4": p4_low_confidence,
         "P5": p5_outside_window, "Q1": q1_invalid_qr, "Q2": q2_relay_latency, "DB1": db1_unregistered_device,
         "I1": i1_retroactive, "C3": c3_overlap, "C4": c4_geofence}
CONTEXTUAL = {"C1": c1_no_entry, "C2": c2_impossible_travel, "C5": c5_entry_without_marks,
              "C6": c6_exit_during, "T1": t1_capturer_inflation, "O1": o1_missing_out}


def run(ctx: DayContext, mode: str = "full", only_sessions: set | None = None) -> Collector:
    out = Collector()
    rules = dict(POINT)
    if mode == "full":
        rules.update(CONTEXTUAL)
    for rid, fn in rules.items():
        if enabled(ctx, rid):
            fn(ctx, out, only_sessions if mode == "realtime" else None)
    return out
