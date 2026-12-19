"""The demo pack parses with the real import code and its planted scenarios meet the rules' thresholds."""
import csv
import importlib.util
from datetime import date, datetime
from pathlib import Path

import pytest

from backend.adapters import erp_csv, rfid
from backend.core.config import DEFAULT_TENANT_CONFIG

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("make_demo_pack", ROOT / "demo-pack" / "make_demo_pack.py")
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)
DEMO_DAY = date(2026, 12, 19)


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("pack")
    pack.OUT = d
    for name, P in pack.PROFILES.items():
        pack.build(name, P, DEMO_DAY)
    return d


def rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("profile", ["college", "company"])
def test_files_parse_and_link_up(out, profile):
    d = out / profile
    roster = {r["person_id"]: r for r in rows(d / "1_roster.csv")}
    tt = {r["session_id"]: r for r in rows(d / "2_timetable.csv")}
    assert len(tt) == len(rows(d / "2_timetable.csv")), "session ids must be unique"
    for r in tt.values():
        assert datetime.fromisoformat(r["start"]) < datetime.fromisoformat(r["end"])
        assert r["capturer_id"] in roster
        assert set(r["enrolled_person_ids"].split()) <= set(roster)
    events, errors = erp_csv.parse((d / "3_attendance_export.csv").read_bytes())
    assert not errors and events
    assert all(e.external_id in roster and e.session_id in tt for e in events)
    scans = rfid.parse({"scans": [{"card_id": s["card_id"], "gate_id": s["gate_id"], "direction": s["direction"],
                                   "ts": s["timestamp"]} for s in rows(d / "4_gate_scans.csv")]})
    cards = {r["card_id"] for r in roster.values() if r["card_id"]}
    assert scans and all(s.card_id in cards for s in scans)


@pytest.mark.parametrize("profile", ["college", "company"])
def test_planted_scenarios_reach_rule_thresholds(out, profile):
    d = out / profile
    roster = {r["person_id"]: r for r in rows(d / "1_roster.csv")}
    by_card = {r["card_id"]: pid for pid, r in roster.items() if r["card_id"]}
    tt = {r["session_id"]: r for r in rows(d / "2_timetable.csv")}
    events, _ = erp_csv.parse((d / "3_attendance_export.csv").read_bytes())
    gated = {by_card[s["card_id"]] for s in rows(d / "4_gate_scans.csv") if s["direction"] == "in"}

    # T1: one session where >= min_persons marks (and >= min_share of the class) have no gate entry
    t1 = DEFAULT_TENANT_CONFIG["rules"]["T1"]
    weak = {}
    for e in events:
        if e.external_id not in gated and roster[e.external_id]["residence"] != "hostel":
            weak.setdefault(e.session_id, set()).add(e.external_id)
    sid, people = max(weak.items(), key=lambda kv: len(kv[1]))
    enrolled = len(tt[sid]["enrolled_person_ids"].split())
    assert len(people) >= t1["min_persons"] and len(people) / enrolled >= t1["min_share"]

    # C3: someone marked in two sessions that overlap by more than the minimum
    marked = {}
    for e in events:
        marked.setdefault(e.external_id, []).append(tt[e.session_id])
    overlaps = [pid for pid, ss in marked.items() for i, a in enumerate(ss) for b in ss[i + 1:]
                if (min(datetime.fromisoformat(a["end"]), datetime.fromisoformat(b["end"]))
                    - max(datetime.fromisoformat(a["start"]), datetime.fromisoformat(b["start"]))).total_seconds() > 300]
    assert overlaps


def test_demo_day_always_has_a_live_session(out):
    tt = rows(out / "college" / "2_timetable.csv")
    hours = {datetime.fromisoformat(r["start"]).hour for r in tt if r["start"].startswith(DEMO_DAY.isoformat())}
    assert set(range(8, 20)) <= hours
