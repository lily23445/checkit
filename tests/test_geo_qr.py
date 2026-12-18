from types import SimpleNamespace

from backend.core.timeutil import now
from backend.services import qr
from backend.services.geo import geo_check, haversine_m, ip_in_cidrs

CAMPUS = {"lat": 19.0436, "lng": 72.8634, "radius_m": 600}


def test_haversine_mumbai_pune():
    assert 115_000 < haversine_m(19.076, 72.8777, 18.5204, 73.8567) < 125_000


def test_geofence_inside_and_outside():
    assert geo_check({"lat": 19.0440, "lng": 72.8634, "accuracy": 20}, CAMPUS)["inside"] is True
    far = geo_check({"lat": 19.3436, "lng": 73.0134, "accuracy": 15}, CAMPUS)
    assert far["inside"] is False and far["distance_m"] > 30_000
    assert geo_check({"lat": 19.0, "lng": 72.0, "accuracy": 5000}, CAMPUS)["usable"] is False
    assert geo_check(None, CAMPUS)["usable"] is False


def test_campus_networks():
    cidrs = ["10.0.0.0/8", "192.168.0.0/16"]
    assert ip_in_cidrs("10.2.3.4", cidrs) is True
    assert ip_in_cidrs("182.66.212.70", cidrs) is False
    assert ip_in_cidrs(None, cidrs) is None
    assert ip_in_cidrs("not-an-ip", cidrs) is None


def _q():
    return SimpleNamespace(session_id="ses_1", secret="s3cret", rotation_s=20)


def test_qr_current_code_verifies():
    q = _q()
    c = qr.current(q)
    sid, w, sig = qr.parse(c["code"])
    assert sid == "ses_1" and qr.verify(q, w, sig)["status"] == "ok"


def test_qr_expired_future_and_forged():
    q = _q()
    w = int(now().timestamp() // 20)
    assert qr.verify(q, w - 5, qr._sig("s3cret", "ses_1", w - 5))["status"] == "expired"
    assert qr.verify(q, w + 3, qr._sig("s3cret", "ses_1", w + 3))["status"] == "future"
    assert qr.verify(q, w, "0" * 16)["status"] == "invalid_signature"
    assert qr.parse("garbage") is None
