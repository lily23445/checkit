"""Rotating signed QR codes.

code = "<session_id>.<window_index>.<hmac16>", window_index = floor(server_time / rotation_s).
The server clock is authoritative; the projector only displays what the server says.
A code is accepted in its own window and the one after it (grace for camera + page load).
"""
import hashlib
import hmac
import secrets

from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import now
from backend.models import QrSession


def _sig(secret: str, session_id: str, window: int) -> str:
    return hmac.new(secret.encode(), f"{session_id}.{window}".encode(), hashlib.sha256).hexdigest()[:16]


def start(db: DbSession, session_id: str, rotation_s: int, user_id: str | None) -> QrSession:
    q = db.get(QrSession, session_id)
    if q is None:
        q = QrSession(session_id=session_id, secret=secrets.token_hex(32), rotation_s=rotation_s,
                      started_by=user_id)
        db.add(q)
    else:
        q.ended_at = None
        q.rotation_s = rotation_s
    db.flush()
    return q


def current(q: QrSession) -> dict:
    t = now().timestamp()
    w = int(t // q.rotation_s)
    return {"code": f"{q.session_id}.{w}.{_sig(q.secret, q.session_id, w)}", "window": w,
            "rotation_s": q.rotation_s, "expires_in": round((w + 1) * q.rotation_s - t, 2)}


def parse(code: str) -> tuple[str, int, str] | None:
    try:
        sid, w, sig = code.strip().rsplit(".", 2)
        return sid, int(w), sig
    except (ValueError, AttributeError):
        return None


def verify(q: QrSession, window: int, sig: str) -> dict:
    """Returns {valid_sig, status: ok|expired|future, code_age_s}."""
    good = hmac.compare_digest(_sig(q.secret, q.session_id, window), sig)
    t = now().timestamp()
    cur = int(t // q.rotation_s)
    age = round(t - window * q.rotation_s, 1)
    if not good:
        return {"valid_sig": False, "status": "invalid_signature", "code_age_s": age}
    if window > cur:
        return {"valid_sig": True, "status": "future", "code_age_s": age}
    if window < cur - 1:
        return {"valid_sig": True, "status": "expired", "code_age_s": age}
    return {"valid_sig": True, "status": "ok", "code_age_s": age}
