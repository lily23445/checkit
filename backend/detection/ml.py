"""Statistical and ML detectors (nightly).

ML1  per-person robust Z-score (median/MAD) on weekly attendance and on the share of marks that lack
     physical evidence, compared with the person's own history and with their cohort.
B1   buddy pattern: A is marked without any gate entry, and A's mark lands within 90 s of B's mark in the
     same session; on A's normal days they rarely mark together (lift). Friends who always sit together
     have lift ~1 and are not flagged.
ML2  Isolation Forest over session feature vectors (collective anomalies).
Graph communities over buddy edges are computed for /buddy-pairs (proxy rings).
"""
from collections import defaultdict
from datetime import date, timedelta

import networkx as nx
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.tenancy import rule_cfg, tenant_config
from backend.core.timeutil import day_bounds_utc, fmt_local, local_date
from backend.detection.engine import persist
from backend.detection.types import Collector
from backend.models import AttendanceEvent, AttendanceRecord, Course, EntryLog, Person, Room, Session

ADJ_SECONDS = 60


def _load(db: DbSession, tenant_id: str, start: date, end: date):
    a, _ = day_bounds_utc(start)
    _, b = day_bounds_utc(end)
    sessions = {s.id: s for s in db.execute(select(Session).where(
        Session.tenant_id == tenant_id, Session.start_ts >= a, Session.start_ts < b,
        Session.status != "cancelled")).scalars()}
    records = list(db.execute(select(AttendanceRecord).where(
        AttendanceRecord.session_id.in_(list(sessions) or ["-"]))).scalars())
    persons = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id)).scalars()}
    return sessions, records, persons


def _robust_z(x: float, hist: list[float], floor: float) -> tuple[float, float]:
    med = float(np.median(hist))
    mad = float(np.median(np.abs(np.array(hist) - med)))
    return (x - med) / (1.4826 * mad + floor), med


def ml1_baseline(db, tenant_id, start, end, out: Collector, cfg):
    sessions, records, persons = _load(db, tenant_id, start, end)
    weekly = defaultdict(lambda: defaultdict(lambda: {"n": 0, "present": 0, "unsupported": 0}))
    for r in records:
        s = sessions.get(r.session_id)
        p = persons.get(r.person_id)
        if not s or not p or p.role != "student" or r.status == "excused":
            continue
        wk = local_date(s.start_ts).isocalendar()
        key = f"{wk[0]}-W{wk[1]:02d}"
        w = weekly[r.person_id][key]
        w["n"] += 1
        if r.status in ("present", "late", "disputed"):
            w["present"] += 1
            sig = r.signals or {}
            if sig.get("gate") is False and not sig.get("network"):
                w["unsupported"] += 1
    weeks = sorted({k for v in weekly.values() for k in v})
    # cohort distribution of unsupported share per week
    cohort = defaultdict(list)
    for pid, wk in weekly.items():
        for k, w in wk.items():
            if w["present"] >= 3:
                cohort[k].append(w["unsupported"] / w["present"])
    for pid, wk in weekly.items():
        p = persons[pid]
        for i, k in enumerate(weeks):
            w = wk.get(k)
            if not w or w["n"] < 8 or w["present"] < 3:
                continue
            att = w["present"] / w["n"]
            unsup = w["unsupported"] / w["present"]
            hist = [wk[h]["present"] / wk[h]["n"] for h in weeks[:i] if h in wk and wk[h]["n"] >= 8]
            z_unsup, cmed = _robust_z(unsup, cohort[k], 0.03) if len(cohort[k]) > 10 else (0.0, 0.0)
            if len(hist) >= 2:  # personal baseline available
                z_att, hmed = _robust_z(att, hist, 0.05)
                jump = att - hmed
            else:  # cold start: cohort only
                z_att, hmed, jump = 0.0, att, 0.0
            fire_jump = z_att >= 3 and jump >= 0.3 and unsup >= 0.5 and z_unsup >= 3
            fire_unsup = z_unsup >= 4 and unsup >= 0.6 and w["present"] >= 5
            if not (fire_jump or fire_unsup):
                continue
            if fire_jump:
                reason = (f"{p.name}'s attendance jumped from a usual {hmed:.0%} to {att:.0%} in week {k[-3:]}, while "
                          f"{unsup:.0%} of the new marks have no gate entry or campus network (class typical: {cmed:.0%}).")
                conf, sev = 0.6, "med"
            else:
                reason = (f"In week {k[-3:]}, {unsup:.0%} of {p.name}'s {w['present']} marks have no gate entry and no "
                          f"campus network, against a class typical of {cmed:.0%} (robust z = {z_unsup:.1f}).")
                conf, sev = 0.45, "med"
            out.flag(rule="ML1", dedupe_key=f"ML1:{pid}:{k}", person_ids=[pid], day=None, scope="pattern",
                     period="month", anomaly_type="behavioral", reason=reason, confidence=conf, severity=sev,
                     evidence={"computed": {"week": k, "attendance": round(att, 3), "baseline_attendance": round(hmed, 3),
                                            "z_attendance": round(z_att, 2), "unsupported_share": round(unsup, 3),
                                            "cohort_median_unsupported": round(cmed, 3), "z_unsupported": round(z_unsup, 2),
                                            "history_weeks": len(hist),
                                            "series": [{"week": h, "attendance": round(wk[h]["present"] / wk[h]["n"], 3),
                                                        "unsupported": round(wk[h]["unsupported"] / max(1, wk[h]["present"]), 3)}
                                                       for h in weeks if h in wk and wk[h]["n"]]}})


def buddy_analysis(db: DbSession, tenant_id: str, start: date, end: date) -> list[dict]:
    """Return candidate buddy edges with stats (used by B1 and the /buddy-pairs page)."""
    a, _ = day_bounds_utc(start)
    _, b = day_bounds_utc(end)
    persons = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id)).scalars()}
    sessions = {s.id: s for s in db.execute(select(Session).where(
        Session.tenant_id == tenant_id, Session.start_ts >= a, Session.start_ts < b)).scalars()}
    # only the 4 columns used below: full rows carry large JSON metadata and are slow over the network
    evs = list(db.execute(select(AttendanceEvent.person_id, AttendanceEvent.session_id, AttendanceEvent.ts,
                                 AttendanceEvent.device_fp).where(
        AttendanceEvent.tenant_id == tenant_id, AttendanceEvent.ts >= a, AttendanceEvent.ts < b,
        AttendanceEvent.accepted.is_(True), AttendanceEvent.source.in_(["qr", "portal"]))).all())
    gate_days = defaultdict(set)
    for pid, ts in db.execute(select(EntryLog.person_id, EntryLog.ts).where(
            EntryLog.tenant_id == tenant_id, EntryLog.ts >= a, EntryLog.ts < b, EntryLog.direction == "in")):
        if pid:
            gate_days[pid].add(local_date(ts))
    by_session = defaultdict(list)
    for e in evs:
        if e.session_id in sessions:
            by_session[e.session_id].append(e)
    # Session-level: is A's mark adjacent to B's (different phone) when A has no gate entry that day,
    # versus on A's normal days?
    adj_unsup = defaultdict(set)      # (A,B) -> sessions
    adj_unsup_days = defaultdict(set)
    adj_sup = defaultdict(int)
    unsup_sessions = defaultdict(int)
    unsup_days = defaultdict(set)
    sup_sessions = defaultdict(int)
    examples = defaultdict(list)
    for sid, se in by_session.items():
        se.sort(key=lambda e: e.ts)
        d = local_date(sessions[sid].start_ts)
        seen_a = set()
        for ea in se:
            pa = persons.get(ea.person_id)
            if not pa or pa.role != "student" or pa.residence == "hostel" or ea.person_id in seen_a:
                continue
            seen_a.add(ea.person_id)
            unsupported = d not in gate_days.get(ea.person_id, set())
            if unsupported:
                unsup_sessions[ea.person_id] += 1
                unsup_days[ea.person_id].add(d)
            else:
                sup_sessions[ea.person_id] += 1
            partners = {eb.person_id for eb in se if eb.person_id != ea.person_id and eb.device_fp != ea.device_fp
                        and abs((eb.ts - ea.ts).total_seconds()) <= ADJ_SECONDS}
            for pb in partners:
                key = (ea.person_id, pb)
                if unsupported:
                    adj_unsup[key].add(sid)
                    adj_unsup_days[key].add(d)
                    if len(examples[key]) < 6:
                        eb = next(x for x in se if x.person_id == pb)
                        examples[key].append({"session_id": sid, "a_ts": ea.ts.isoformat(), "b_ts": eb.ts.isoformat(),
                                              "gap_s": int(abs((eb.ts - ea.ts).total_seconds()))})
                else:
                    adj_sup[key] += 1
    edges = []
    for (pa, pb), sids in adj_unsup.items():
        n_unsup = unsup_sessions[pa]
        n_sup = sup_sessions[pa]
        conc = len(sids) / max(1, n_unsup)
        base = (adj_sup[(pa, pb)] + 0.5) / (n_sup + 1)
        lift = conc / base
        days = adj_unsup_days[(pa, pb)]
        edges.append({"a": pa, "b": pb, "a_name": persons[pa].name, "b_name": persons[pb].name,
                      "group": persons[pa].group_id, "support_days": len(days), "support_sessions": len(sids),
                      "a_unsupported_days": len(unsup_days[pa]), "a_unsupported_sessions": n_unsup,
                      "concentration": round(conc, 3), "baseline": round(base, 3), "lift": round(lift, 2),
                      "together_normal_sessions": adj_sup[(pa, pb)], "a_normal_sessions": n_sup,
                      "days": sorted(str(x) for x in days), "examples": examples[(pa, pb)]})
    return edges


def b1_buddies(db, tenant_id, start, end, out: Collector, cfg):
    p = rule_cfg(cfg, "B1")
    edges = buddy_analysis(db, tenant_id, start, end)
    for e in edges:
        if e["support_days"] < p.get("min_support", 4) or e["lift"] < p.get("min_lift", 3.0) or e["concentration"] < 0.6:
            continue
        pair = sorted([e["a"], e["b"]])
        out.flag(rule="B1", dedupe_key=f"B1:{e['a']}:{e['b']}:{start:%Y-%m}", person_ids=pair, day=None,
                 scope="pattern", period=f"{start:%Y-%m}", anomaly_type="collective",
                 reason=(f"On {e['support_days']} days without any gate entry, {e['a_name']}'s mark came within "
                         f"{ADJ_SECONDS} s of {e['b_name']}'s (different phone) in {e['concentration']:.0%} of sessions. "
                         f"On {e['a_name']}'s normal days that happened only {e['baseline']:.0%} of the time "
                         f"(lift {e['lift']:.1f}×)."),
                 confidence=min(0.85, 0.4 + 0.05 * e["support_days"]), severity="high" if e["lift"] >= 6 else "med",
                 evidence={"computed": e})


def ml2_isolation_forest(db, tenant_id, start, end, out: Collector, cfg):
    sessions, records, persons = _load(db, tenant_id, start, end)
    by_session = defaultdict(list)
    for r in records:
        by_session[r.session_id].append(r)
    evs = defaultdict(list)
    a, _ = day_bounds_utc(start)
    _, b = day_bounds_utc(end)
    for e in db.execute(select(AttendanceEvent.session_id, AttendanceEvent.person_id, AttendanceEvent.ts,
                               AttendanceEvent.device_fp, AttendanceEvent.accepted).where(
            AttendanceEvent.tenant_id == tenant_id, AttendanceEvent.ts >= a, AttendanceEvent.ts < b)):
        evs[e.session_id].append(e)
    ids, X = [], []
    for sid, rs in by_session.items():
        pres = [r for r in rs if r.status in ("present", "late", "disputed")]
        if len(rs) < 10 or not pres:
            continue
        s = sessions[sid]
        se = [e for e in evs.get(sid, []) if e.accepted]
        offsets = [(e.ts - s.start_ts).total_seconds() / 60 for e in se] or [0]
        dev_counts = defaultdict(set)
        for e in se:
            if e.device_fp:
                dev_counts[e.device_fp].add(e.person_id)
        X.append([
            len(pres) / len(rs),
            sum(1 for r in pres if (r.signals or {}).get("gate") is False) / len(pres),
            sum(1 for r in pres if (r.signals or {}).get("network") is False) / len(pres),
            sum(1 for r in pres if r.strength == "weak") / len(pres),
            float(np.std(offsets)),
            max((len(v) for v in dev_counts.values()), default=0) / max(1, len(rs)),
            sum(1 for e in evs.get(sid, []) if not e.accepted) / max(1, len(rs)),
        ])
        ids.append(sid)
    if len(X) < 50:
        return
    X = np.array(X)
    model = IsolationForest(n_estimators=200, contamination=0.01, random_state=7).fit(X)
    scores = -model.score_samples(X)
    pred = model.predict(X)
    names = ["attendance rate", "no-gate share", "off-network share", "weak-evidence share",
             "mark-time spread (min)", "max people per device", "rejected attempts"]
    med = np.median(X, axis=0)
    for i, sid in enumerate(ids):
        if pred[i] != -1:
            continue
        s = sessions[sid]
        dev = np.abs(X[i] - med) / (np.std(X, axis=0) + 1e-6)
        top = np.argsort(-dev)[:3]
        drivers = [{"feature": names[j], "value": round(float(X[i][j]), 3), "typical": round(float(med[j]), 3)} for j in top]
        course = db.get(Course, s.course_id) if s.course_id else None
        room = db.get(Room, s.room_id) if s.room_id else None
        title = f"{course.code if course else 'Session'} ({room.name if room else ''}, {fmt_local(s.start_ts, True)})"
        out.flag(rule="ML2", dedupe_key=f"ML2:{sid}", person_ids=[s.capturer_id] if s.capturer_id else [],
                 session_id=sid, day=str(local_date(s.start_ts)), scope="pattern", period=str(local_date(s.start_ts)),
                 anomaly_type="collective",
                 reason=(f"{title} looks unlike other sessions (anomaly score {scores[i]:.2f}); main drivers: "
                         + "; ".join(f"{d['feature']} {d['value']} vs typical {d['typical']}" for d in drivers) + "."),
                 confidence=0.35, severity="low", evidence={"computed": {"score": round(float(scores[i]), 3),
                                                                         "drivers": drivers}})


def buddy_graph(db: DbSession, tenant_id: str, start: date, end: date) -> dict:
    edges = buddy_analysis(db, tenant_id, start, end)
    strong = [e for e in edges if e["support_days"] >= 3 and e["lift"] >= 3 and e["concentration"] >= 0.5]
    g = nx.Graph()
    for e in strong:
        if g.has_edge(e["a"], e["b"]):
            g[e["a"]][e["b"]]["weight"] = max(g[e["a"]][e["b"]]["weight"], e["lift"])
        else:
            g.add_edge(e["a"], e["b"], weight=e["lift"])
    comms = [sorted(c) for c in nx.community.louvain_communities(g, seed=7)] if g.number_of_edges() else []
    return {"edges": sorted(strong, key=lambda e: -e["lift"]), "communities": comms}


def run_nightly(db: DbSession, tenant_id: str, start: date, end: date) -> dict:
    cfg = tenant_config(db, tenant_id)
    out = Collector()
    if rule_cfg(cfg, "ML1").get("enabled", True):
        ml1_baseline(db, tenant_id, start, end, out, cfg)
    if rule_cfg(cfg, "B1").get("enabled", True):
        b1_buddies(db, tenant_id, start, end, out, cfg)
    ml2_isolation_forest(db, tenant_id, start, end, out, cfg)
    return persist(db, tenant_id, out)
