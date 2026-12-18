from datetime import datetime, timedelta, timezone

from backend.services.workforce import DEFAULT_POLICY as P, classify_day, summarize

S = datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc)
E = S.replace(hour=15, minute=30)


def at(h, m=0):
    return S.replace(hour=h, minute=m)


def test_on_time_full_day():
    d = classify_day(at(8, 25), at(16, 5), S, E, P)
    assert d["status"] == "present" and d["lop"] == 0 and not d["late"]


def test_late_beyond_grace():
    d = classify_day(at(8, 50), at(16, 10), S, E, P)
    assert d["status"] == "late" and d["late_min"] == 20


def test_half_day_and_short_hours():
    assert classify_day(at(8, 30), at(13, 0), S, E, P)["lop"] == 0.5
    assert classify_day(at(8, 30), at(10, 0), S, E, P)["status"] == "short_hours"


def test_missing_punch_and_absent_and_leave():
    assert classify_day(at(8, 30), None, S, E, P)["status"] == "missing_punch"
    assert classify_day(None, None, S, E, P)["lop"] == 1
    assert classify_day(None, None, S, E, P, leave="sick")["lop"] == 0
    assert classify_day(None, None, S, E, P, leave="wfh")["status"] == "on_duty"


def test_overtime_and_weekly_off():
    assert classify_day(at(8, 30), at(19, 0), S, E, P)["overtime_h"] == 2.5
    assert classify_day(None, None, S, E, P, weekly_off=True)["status"] == "weekly_off"


def test_three_lates_cost_half_day():
    days = [classify_day(at(8, 50), at(16, 5), S, E, P) for _ in range(3)]
    s = summarize(days, P)
    assert s["late_marks"] == 3 and s["late_lop"] == 0.5 and s["payable_days"] == 2.5
