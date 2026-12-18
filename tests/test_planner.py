from datetime import date

import pytest

from backend.services.planner import advice, plan_numbers, status_of, term_end

P = 0.75


def test_safe_student_can_miss_some():
    n = plan_numbers(attended=18, total=20, remaining=20, p=P)
    assert n["percent"] == 90.0
    assert n["can_miss_now"] == 4          # 18/24 = 75%
    assert n["must_attend_in_row"] == 0
    assert n["need_of_remaining"] == 12    # 0.75*40 = 30 - 18
    assert n["can_miss_of_remaining"] == 8
    assert status_of(n, P) == "safe"


def test_exactly_on_the_line():
    n = plan_numbers(15, 20, 10, P)
    assert n["can_miss_now"] == 0 and n["must_attend_in_row"] == 0
    assert status_of(n, P) == "borderline"


def test_below_line_needs_classes_in_a_row():
    n = plan_numbers(12, 20, 20, P)        # 60%
    assert n["must_attend_in_row"] == 12   # (12+12)/(20+12) = 75%
    assert (12 + 12) / (20 + 12) >= P and (12 + 11) / (20 + 11) < P
    assert status_of(n, P) == "at_risk"


def test_defaulter_when_line_unreachable():
    n = plan_numbers(5, 20, 4, P)
    assert not n["reachable"]
    assert n["best_possible"] == 37.5
    assert status_of(n, P) == "defaulter"


def test_no_classes_yet():
    n = plan_numbers(0, 0, 10, P)
    assert n["percent"] is None
    assert status_of(n, P) == "no_data"


@pytest.mark.parametrize("a,t,r", [(0, 1, 0), (7, 9, 3), (30, 40, 0), (1, 10, 100)])
def test_need_of_remaining_is_the_minimum(a, t, r):
    n = plan_numbers(a, t, r, P)
    k = n["need_of_remaining"]
    if n["reachable"] and t + r:
        assert (a + k) / (t + r) >= P - 1e-9
        if k > 0:
            assert (a + k - 1) / (t + r) < P


def test_term_end_default_is_end_of_next_month():
    assert term_end({}, date(2026, 12, 18)) == date(2027, 1, 31)
    assert term_end({"term_end_date": "2027-04-30"}, date(2026, 12, 18)) == date(2027, 4, 30)
    assert term_end({"term_end_date": "garbage"}, date(2026, 1, 31)) == date(2026, 2, 28)


def test_advice_mentions_the_next_class():
    n = plan_numbers(12, 20, 20, P)
    txt = advice("IT301", "at_risk", n, [{"day": "Mon 21 Dec", "time": "09:00"}], P, 15)
    assert "next 12 classes" in txt and "Mon 21 Dec 09:00" in txt
