"""Passkey (fingerprint / face) registration for check-in, and staff reset."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session as DbSession

from backend.core import audit
from backend.core.db import get_db
from backend.core.security import STAFF, current_user, require
from backend.core.tenancy import tenant_config
from backend.core.timeutil import now
from backend.models import PasskeyCredential, Person, User
from backend.routes.common import iso
from backend.services import passkey as P

router = APIRouter(prefix="/api", tags=["passkeys"])


def _out(c: PasskeyCredential) -> dict:
    return {"id": c.id, "label": c.label, "site": c.rp_id, "created_at": iso(c.created_at),
            "last_used_at": iso(c.last_used_at), "device": f"…{c.device_fp[-6:]}" if c.device_fp else None}


def _person(db, user) -> Person:
    if not user.person_id:
        raise HTTPException(404, "Your account is not linked to a student record.")
    return db.get(Person, user.person_id)


def _label(ua: str | None) -> str:
    ua = ua or ""
    for k, v in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Mac", "Mac"),
                 ("Windows", "Windows PC")):
        if k in ua:
            return v
    return "This device"


@router.get("/passkey")
def my_passkeys(request: Request, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    p = _person(db, user)
    cfg = tenant_config(db, user.tenant_id)
    creds = P.active_credentials(db, p.id)
    try:
        rp_id, _ = P.rp_from_origin(request.headers.get("origin") or request.headers.get("referer"))
        site_ok, site_msg = True, None
    except P.PasskeyError as e:
        rp_id, site_ok, site_msg = None, False, str(e)
    return {"mode": cfg.get("passkey_mode", "if_registered"), "credentials": [_out(c) for c in creds],
            "registered_here": any(c.rp_id == rp_id for c in creds), "site_ok": site_ok, "site_message": site_msg}


@router.post("/passkey/register/options")
def register_options(request: Request, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    p = _person(db, user)
    creds = P.active_credentials(db, p.id)
    try:
        rp_id, _ = P.rp_from_origin(request.headers.get("origin"))
    except P.PasskeyError as e:
        raise HTTPException(422, str(e))
    if any(c.rp_id == rp_id for c in creds):
        raise HTTPException(409, "Your fingerprint/face lock is already registered. To use a new phone, ask your "
                                 "teacher or admin to reset it first (this stops someone else registering theirs).")
    return P.registration_options(user, p, creds, rp_id)


class RegisterIn(BaseModel):
    credential: dict
    token: str
    device_fp: str | None = None


@router.post("/passkey/register/verify")
def register_verify(body: RegisterIn, request: Request, db: DbSession = Depends(get_db),
                    user: User = Depends(current_user)):
    p = _person(db, user)
    try:
        v = P.verify_registration(body.credential, body.token, user, request.headers.get("origin"))
    except P.PasskeyError as e:
        raise HTTPException(422, str(e))
    if any(c.rp_id == v["rp_id"] for c in P.active_credentials(db, p.id)):
        raise HTTPException(409, "A fingerprint/face lock was registered meanwhile. Ask your teacher to reset it.")
    c = PasskeyCredential(tenant_id=user.tenant_id, person_id=p.id, user_id=user.id, credential_id=v["credential_id"],
                          public_key=v["public_key"], sign_count=v["sign_count"], rp_id=v["rp_id"], aaguid=v["aaguid"],
                          device_fp=body.device_fp, label=_label(request.headers.get("user-agent")))
    db.add(c)
    db.flush()
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="passkey.register",
                 target_type="person", target_id=p.id, after={"credential": c.credential_id[:12], "site": c.rp_id,
                                                               "device": body.device_fp, "label": c.label})
    db.commit()
    return _out(c)


@router.post("/passkey/auth/options")
def auth_options(request: Request, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    p = _person(db, user)
    try:
        return P.authentication_options(user, P.active_credentials(db, p.id), request.headers.get("origin"))
    except P.PasskeyError as e:
        raise HTTPException(422, str(e))


@router.get("/people/{pid}/passkeys")
def person_passkeys(pid: str, db: DbSession = Depends(get_db), user: User = Depends(require(*STAFF, "capturer"))):
    return [_out(c) for c in P.active_credentials(db, pid)]


class ResetIn(BaseModel):
    reason: str


@router.post("/people/{pid}/passkeys/reset")
def reset_passkeys(pid: str, body: ResetIn, db: DbSession = Depends(get_db),
                   user: User = Depends(require(*STAFF, "capturer"))):
    if not body.reason.strip():
        raise HTTPException(422, "Say why you're resetting it (for example: new phone, phone lost).")
    if user.person_id == pid:
        raise HTTPException(403, "You can't reset your own fingerprint/face lock. Ask a colleague.")
    creds = P.active_credentials(db, pid)
    for c in creds:
        c.revoked_at, c.revoked_by = now(), user.id
    audit.record(db, tenant_id=user.tenant_id, actor_id=user.id, actor_name=user.name, action="passkey.reset",
                 target_type="person", target_id=pid, after={"revoked": len(creds)}, note=body.reason.strip())
    db.commit()
    return {"revoked": len(creds)}
