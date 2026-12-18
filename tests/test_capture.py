from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.services.capture import MESSAGES, explain, portal_window

T0 = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
CFG = {"early_minutes": 15, "grace_minutes": 10, "portal_window_minutes": 10, "qr_rotation_s": 20}


def sess(remote=False):
    return SimpleNamespace(start_ts=T0, end_ts=T0 + timedelta(hours=1), remote_allowed=remote, title="IT301", status="live")


def test_in_person_web_checkin_opens_in_last_10_minutes():
    opens, closes = portal_window(sess(), CFG)
    assert opens == T0 + timedelta(minutes=50) and closes == T0 + timedelta(hours=1)


def test_remote_class_open_whole_class():
    opens, closes = portal_window(sess(remote=True), CFG)
    assert opens == T0 - timedelta(minutes=15)


def test_zero_minutes_means_qr_only():
    assert portal_window(sess(), {**CFG, "portal_window_minutes": 0}) is None


@pytest.mark.parametrize("status", list(MESSAGES))
def test_every_status_has_a_reason_and_next_step(status):
    extra = {"opens": T0, "closes": T0, "distance_m": 36900, "accuracy": 15, "secure": True}
    out = explain(status, sess(), CFG, code_age_s=45, rotation_s=20, extra=extra)
    assert out["reason"] and out["next_step"], status


def test_outside_campus_reports_kilometres():
    out = explain("outside_campus", sess(), CFG, extra={"distance_m": 36900, "accuracy": 15})
    assert "36.9 km" in out["reason"]


def test_location_required_explains_https():
    out = explain("location_required", sess(), CFG, extra={"secure": False})
    assert "https" in out["reason"]
