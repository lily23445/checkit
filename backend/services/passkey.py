"""Biometric check-in with passkeys (WebAuthn).

The student registers their phone once: the phone creates a key pair that only unlocks with that phone's
fingerprint or face (user verification). At every check-in the phone signs a fresh server challenge
after the fingerprint/face prompt; the server checks the signature with the stored public key.

What this proves: the mark came from *this student's registered phone* and the phone's biometric lock
was passed at that moment. The fingerprint/face itself never leaves the phone (privacy by design, no
biometric data stored by CheckIt). A friend holding the phone cannot pass the prompt; replacing the
passkey needs a teacher or admin reset (audited).

Challenges are stateless: the server returns a short-lived HMAC-signed token carrying the challenge,
so any backend instance can verify it. A used challenge is remembered for its lifetime (no replay).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import threading
import time
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from webauthn import (
    generate_authentication_options, generate_registration_options, options_to_json,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
    ResidentKeyRequirement, UserVerificationRequirement,
)

from backend.core.config import get_settings
from backend.core.timeutil import now

TOKEN_TTL_S = 180
MODES = ("off", "if_registered", "required")


class PasskeyError(ValueError):
    """Message is shown to the user as-is."""


# ---------- origin / relying party ----------

def rp_from_origin(origin: str | None) -> tuple[str, str]:
    """(rp_id, origin). Browsers only allow passkeys on https:// pages or on localhost, and the RP ID must
    be a domain name, not an IP address."""
    if not origin:
        raise PasskeyError("The browser didn't say which site this is. Reload the page and try again.")
    u = urlparse(origin)
    host = (u.hostname or "").lower()
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip:
        raise PasskeyError("Fingerprint check-in can't work on an address like http://192.168…. Open CheckIt through "
                           "its https:// link (the public URL your admin set) and try again.")
    if u.scheme != "https" and host != "localhost" and not host.endswith(".localhost"):
        raise PasskeyError("Fingerprint check-in needs the secure https:// link of CheckIt. Open it from the "
                           "https:// address your admin shared.")
    return host, f"{u.scheme}://{u.netloc}"


# ---------- stateless challenge tokens ----------

_used: dict[str, float] = {}
_used_lock = threading.Lock()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(kind: str, user_id: str, challenge: bytes, rp_id: str) -> str:
    body = _b64(json.dumps({"k": kind, "u": user_id, "c": bytes_to_base64url(challenge), "r": rp_id,
                            "e": int(time.time()) + TOKEN_TTL_S}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(get_settings().secret_key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str, kind: str, user_id: str, consume: bool = True) -> dict:
    try:
        body, sig = token.split(".")
        good = _b64(hmac.new(get_settings().secret_key.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, sig):
            raise ValueError
        d = json.loads(_unb64(body))
    except (ValueError, AttributeError, json.JSONDecodeError):
        raise PasskeyError("The fingerprint request was not valid. Try again.")
    if d.get("k") != kind or d.get("u") != user_id:
        raise PasskeyError("The fingerprint request belongs to a different account. Try again.")
    t = time.time()
    if d["e"] < t:
        raise PasskeyError("The fingerprint request expired. Try again and confirm within 3 minutes.")
    if consume:
        with _used_lock:
            for k, exp in list(_used.items()):
                if exp < t:
                    _used.pop(k, None)
            if sig in _used:
                raise PasskeyError("This fingerprint confirmation was already used. Try again.")
            _used[sig] = d["e"]
    return d


# ---------- registration ----------

def registration_options(user, person, existing: list, rp_id: str) -> dict:
    opts = generate_registration_options(
        rp_id=rp_id, rp_name="CheckIt", user_id=person.id.encode(), user_name=user.email,
        user_display_name=person.name, timeout=120000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id)) for c in existing])
    return {"options": json.loads(options_to_json(opts)), "token": make_token("reg", user.id, opts.challenge, rp_id)}


def verify_registration(credential: dict, token: str, user, origin: str) -> dict:
    rp_id, origin = rp_from_origin(origin)
    d = read_token(token, "reg", user.id)
    if d["r"] != rp_id:
        raise PasskeyError("Open CheckIt from the same address you started on and try again.")
    try:
        v = verify_registration_response(credential=credential, expected_challenge=base64url_to_bytes(d["c"]),
                                         expected_origin=origin, expected_rp_id=rp_id, require_user_verification=True)
    except Exception as e:  # noqa: BLE001 - library raises several types
        raise PasskeyError(f"This phone's fingerprint/face lock couldn't be registered ({e}).")
    return {"credential_id": bytes_to_base64url(v.credential_id), "public_key": bytes_to_base64url(v.credential_public_key),
            "sign_count": v.sign_count, "rp_id": rp_id, "aaguid": str(v.aaguid),
            "backed_up": bool(v.credential_backed_up)}


# ---------- authentication (each check-in) ----------

def authentication_options(user, creds: list, origin: str) -> dict:
    rp_id, _ = rp_from_origin(origin)
    mine = [c for c in creds if c.rp_id == rp_id]
    if not mine:
        raise PasskeyError("No fingerprint/face lock is registered for this site yet. Register it on the Check in page.")
    opts = generate_authentication_options(
        rp_id=rp_id, timeout=60000, user_verification=UserVerificationRequirement.REQUIRED,
        allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id)) for c in mine])
    return {"options": json.loads(options_to_json(opts)), "token": make_token("auth", user.id, opts.challenge, rp_id)}


def verify_assertion(assertion: dict, token: str, user, creds: list, origin: str):
    """Returns (credential row, new sign count). Raises PasskeyError."""
    rp_id, origin = rp_from_origin(origin)
    d = read_token(token, "auth", user.id)
    cid = (assertion or {}).get("id") or (assertion or {}).get("rawId")
    cred = next((c for c in creds if c.credential_id == cid and c.rp_id == rp_id), None)
    if cred is None:
        raise PasskeyError("That fingerprint/face lock isn't the one registered to your account.")
    try:
        v = verify_authentication_response(
            credential=assertion, expected_challenge=base64url_to_bytes(d["c"]), expected_rp_id=rp_id,
            expected_origin=origin, credential_public_key=base64url_to_bytes(cred.public_key),
            credential_current_sign_count=cred.sign_count or 0, require_user_verification=True)
    except Exception as e:  # noqa: BLE001
        raise PasskeyError(f"The fingerprint/face confirmation didn't verify ({e}).")
    return cred, v.new_sign_count


def active_credentials(db: DbSession, person_id: str) -> list:
    from backend.models import PasskeyCredential
    return list(db.execute(select(PasskeyCredential).where(PasskeyCredential.person_id == person_id,
                                                           PasskeyCredential.revoked_at.is_(None))).scalars())


def check_for_checkin(db: DbSession, user, person, cfg: dict, passkey: dict | None, origin: str | None) -> tuple[str, dict]:
    """Status for the check-in ('ok' or a passkey_* status) and metadata to store on the event."""
    mode = cfg.get("passkey_mode", "if_registered")
    if mode == "off":
        return "ok", {}
    creds = active_credentials(db, person.id)
    if not creds:
        return ("passkey_not_registered", {}) if mode == "required" else ("ok", {"passkey": {"verified": False}})
    if not passkey or not passkey.get("credential") or not passkey.get("token"):
        return "passkey_required", {}
    try:
        cred, count = verify_assertion(passkey["credential"], passkey["token"], user, creds, origin)
    except PasskeyError as e:
        return "passkey_failed", {"passkey": {"verified": False, "error": str(e)[:200]}}
    cred.sign_count = count
    cred.last_used_at = now()
    return "ok", {"passkey": {"verified": True, "credential": cred.credential_id[:12], "user_verified": True}}
