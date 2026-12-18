"""Passkey (fingerprint/face) check-in, tested with a software authenticator that behaves like a phone."""
import base64
import hashlib
import json
import os
from types import SimpleNamespace

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from backend.services import passkey as P

ORIGIN = "https://checkit.example.org"
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
USER = SimpleNamespace(id="usr_1", email="riya@demo.local")
PERSON = SimpleNamespace(id="per_1", name="Riya")


class Phone:
    """Minimal platform authenticator: P-256 key, 'none' attestation, UV flag when the finger matches."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cid = os.urandom(16)
        self.count = 0

    def _cose(self):
        n = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})

    def create(self, opts, origin=ORIGIN, uv=True):
        cd = json.dumps({"type": "webauthn.create", "challenge": opts["challenge"], "origin": origin}).encode()
        flags = 0x01 | (0x04 if uv else 0) | 0x40
        auth = (hashlib.sha256(opts["rp"]["id"].encode()).digest() + bytes([flags]) + (0).to_bytes(4, "big")
                + bytes(16) + len(self.cid).to_bytes(2, "big") + self.cid + self._cose())
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": b64(self.cid), "rawId": b64(self.cid), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64(cd), "attestationObject": b64(att)}}

    def get(self, opts, origin=ORIGIN, uv=True, rp_id=None):
        self.count += 1
        cd = json.dumps({"type": "webauthn.get", "challenge": opts["challenge"], "origin": origin}).encode()
        auth = (hashlib.sha256((rp_id or opts["rpId"]).encode()).digest() + bytes([0x01 | (0x04 if uv else 0)])
                + self.count.to_bytes(4, "big"))
        sig = self.key.sign(auth + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.cid), "rawId": b64(self.cid), "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64(cd), "authenticatorData": b64(auth), "signature": b64(sig)}}


def register(phone, uv=True):
    o = P.registration_options(USER, PERSON, [], "checkit.example.org")
    v = P.verify_registration(phone.create(o["options"], uv=uv), o["token"], USER, ORIGIN)
    return SimpleNamespace(credential_id=v["credential_id"], public_key=v["public_key"], sign_count=v["sign_count"],
                           rp_id=v["rp_id"], last_used_at=None)


def test_register_then_check_in_with_fingerprint():
    phone = Phone()
    cred = register(phone)
    o = P.authentication_options(USER, [cred], ORIGIN)
    got, count = P.verify_assertion(phone.get(o["options"]), o["token"], USER, [cred], ORIGIN)
    assert got is cred and count == 1


def test_registration_needs_the_biometric_unlock():
    with pytest.raises(P.PasskeyError):
        register(Phone(), uv=False)


def test_friend_phone_is_rejected():
    mine, friend = Phone(), Phone()
    cred = register(mine)
    o = P.authentication_options(USER, [cred], ORIGIN)
    friend.cid = mine.cid  # even claiming the same credential id, the signature is wrong
    with pytest.raises(P.PasskeyError):
        P.verify_assertion(friend.get(o["options"]), o["token"], USER, [cred], ORIGIN)


def test_skipped_fingerprint_is_rejected():
    phone = Phone()
    cred = register(phone)
    o = P.authentication_options(USER, [cred], ORIGIN)
    with pytest.raises(P.PasskeyError):
        P.verify_assertion(phone.get(o["options"], uv=False), o["token"], USER, [cred], ORIGIN)


def test_replayed_confirmation_is_rejected():
    phone = Phone()
    cred = register(phone)
    o = P.authentication_options(USER, [cred], ORIGIN)
    a = phone.get(o["options"])
    P.verify_assertion(a, o["token"], USER, [cred], ORIGIN)
    with pytest.raises(P.PasskeyError, match="already used"):
        P.verify_assertion(a, o["token"], USER, [cred], ORIGIN)


def test_token_is_bound_to_the_account():
    phone = Phone()
    cred = register(phone)
    o = P.authentication_options(USER, [cred], ORIGIN)
    other = SimpleNamespace(id="usr_2", email="x@y")
    with pytest.raises(P.PasskeyError, match="different account"):
        P.verify_assertion(phone.get(o["options"]), o["token"], other, [cred], ORIGIN)


def test_phishing_site_cannot_use_the_passkey():
    phone = Phone()
    cred = register(phone)
    o = P.authentication_options(USER, [cred], ORIGIN)
    with pytest.raises(P.PasskeyError):
        P.verify_assertion(phone.get(o["options"], origin="https://evil.example"), o["token"], USER, [cred], ORIGIN)


@pytest.mark.parametrize("origin,ok", [("https://checkit.example.org", True), ("http://localhost:5173", True),
                                       ("http://192.168.1.20:5173", False), ("http://checkit.example.org", False),
                                       (None, False)])
def test_where_passkeys_work(origin, ok):
    if ok:
        assert P.rp_from_origin(origin)[0] in ("checkit.example.org", "localhost")
    else:
        with pytest.raises(P.PasskeyError):
            P.rp_from_origin(origin)


@pytest.mark.parametrize("mode,has_cred,sent,expect", [
    ("off", False, False, "ok"), ("if_registered", False, False, "ok"),
    ("required", False, False, "passkey_not_registered"), ("if_registered", True, False, "passkey_required"),
    ("required", True, False, "passkey_required")])
def test_checkin_policy(monkeypatch, mode, has_cred, sent, expect):
    monkeypatch.setattr(P, "active_credentials", lambda db, pid: [object()] if has_cred else [])
    status, _ = P.check_for_checkin(None, USER, PERSON, {"passkey_mode": mode}, None, ORIGIN)
    assert status == expect
