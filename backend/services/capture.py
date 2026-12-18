"""Capture flows: QR scan, portal check-in, manual roll call. Every attempt is stored as evidence,
including rejected ones (they feed rules P2, Q1, DB1)."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.tenancy import tenant_config
from backend.core.timeutil import now
from backend.models import (
    AttendanceEvent, Device, DeviceBinding, Enrollment, Person, QrSession, Session, User,
)
from backend.schemas import EventIn, ManualMarkIn, PortalCheckinIn, QrScanIn
from backend.services import qr
from backend.services.geo import geo_check, ip_in_cidrs
from backend.services.ingest import ingest_event

MESSAGES = {
    "ok": "Marked present",
    "invalid_code": "This is not a valid attendance code.",
    "invalid_signature": "This code is not genuine. The attempt has been recorded.",
    "expired": "This code has expired. Scan the code currently on the screen.",
    "future": "Code not valid yet. Check the device clock and rescan.",
    "session_closed": "Attendance for this session is closed.",
    "not_enrolled": "You are not enrolled in this session.",
    "device_bound_other": "This device is registered to another person. The attempt has been recorded.",
    "already_marked": "You are already marked for this session.",
    "no_person": "Your account is not linked to a person record.",
}


def _session_open(s: Session, cfg: dict) -> bool:
    t = now()
    if s.status == "cancelled":
        return False
    if s.status == "live":
        return True
    return s.start_ts - timedelta(minutes=cfg["early_minutes"]) <= t <= s.end_ts


def _enrolled(db: DbSession, person_id: str, s: Session) -> bool:
    if s.course_id is None:
        return True
    return db.execute(select(Enrollment.id).where(Enrollment.person_id == person_id,
                                                  Enrollment.course_id == s.course_id)).first() is not None


def _touch_device(db: DbSession, tenant_id: str, fp: str, kind: str, ua: str | None, owner=None):
    d = db.get(Device, fp)
    if d is None:
        d = Device(fingerprint=fp, tenant_id=tenant_id, kind=kind, user_agent=ua, owner_person_id=owner)
        db.add(d)
    d.last_seen = now()
    if ua:
        d.user_agent = ua
    return d


def device_check(db: DbSession, person: Person, fp: str, cfg: dict) -> dict:
    """Device binding: one device -> one person. Returns {status, binding_action}."""
    other = db.execute(select(DeviceBinding).where(DeviceBinding.device_fp == fp,
                                                   DeviceBinding.unbound_at.is_(None),
                                                   DeviceBinding.person_id != person.id)).scalar()
    if other:
        return {"status": "device_bound_other", "bound_to": other.person_id}
    mine = db.execute(select(DeviceBinding).where(DeviceBinding.person_id == person.id,
                                                  DeviceBinding.unbound_at.is_(None))).scalars().all()
    if any(b.device_fp == fp for b in mine):
        return {"status": "ok", "binding_action": "known"}
    if not mine:
        db.add(DeviceBinding(person_id=person.id, device_fp=fp, reason="first_use"))
        return {"status": "ok", "binding_action": "first_bind"}
    # New device for a person that already has one: allow limited free re-binds.
    since = now() - timedelta(days=30)
    recent = db.execute(select(DeviceBinding).where(DeviceBinding.person_id == person.id,
                                                    DeviceBinding.reason == "rebind",
                                                    DeviceBinding.bound_at >= since)).scalars().all()
    if len(recent) < cfg["free_rebinds_per_30d"]:
        for b in mine:
            b.unbound_at = now()
        db.add(DeviceBinding(person_id=person.id, device_fp=fp, reason="rebind"))
        return {"status": "ok", "binding_action": "rebind"}
    return {"status": "ok", "binding_action": "unapproved_device", "unapproved_device": True}


def _network_meta(ip: str | None, geo, cfg: dict) -> dict:
    g = geo_check(geo.model_dump() if geo else None, cfg["campus"])
    return {"ip": ip, "on_campus_network": ip_in_cidrs(ip, cfg["campus_cidrs"]), "geo": geo.model_dump() if geo else None,
            "geo_distance_m": g["distance_m"], "inside_geofence": g["inside"], "geo_usable": g["usable"]}


def qr_scan(db: DbSession, user: User, body: QrScanIn, ip: str | None, ua: str | None) -> dict:
    cfg = tenant_config(db, user.tenant_id)
    if not user.person_id:
        return {"ok": False, "status": "no_person", "message": MESSAGES["no_person"]}
    person = db.get(Person, user.person_id)
    parsed = qr.parse(body.code)
    if not parsed:
        return {"ok": False, "status": "invalid_code", "message": MESSAGES["invalid_code"]}
    sid, window, sig = parsed
    q = db.get(QrSession, sid)
    s = db.get(Session, sid)
    if q is None or s is None:
        return {"ok": False, "status": "invalid_code", "message": MESSAGES["invalid_code"]}

    v = qr.verify(q, window, sig)
    meta = {**_network_meta(ip, body.geo, cfg), "ua": ua, "window": window,
            "code_age_s": v["code_age_s"], "rotation_s": q.rotation_s, "valid_signature": v["valid_sig"]}
    _touch_device(db, user.tenant_id, body.device_fp, "subject_phone", ua)

    status = v["status"]
    if status == "ok" and not _session_open(s, cfg):
        status = "session_closed"
    if status == "ok" and not _enrolled(db, person.id, s):
        status = "not_enrolled"
    if status == "ok":
        dc = device_check(db, person, body.device_fp, cfg)
        meta["binding"] = dc
        if dc["status"] != "ok":
            status = dc["status"]
            meta["device_bound_to"] = dc.get("bound_to")
    if status == "ok":
        already = db.execute(select(AttendanceEvent.id).where(
            AttendanceEvent.person_id == person.id, AttendanceEvent.session_id == s.id,
            AttendanceEvent.accepted.is_(True))).first()
        if already:
            status = "already_marked"

    accepted = status == "ok"
    ev = EventIn(person_id=person.id, session_id=s.id, ts=now(), source="qr", source_metadata=meta,
                 device_fp=body.device_fp, accepted=accepted, reject_reason=None if accepted else status,
                 raw_confidence=1.0 if accepted else 0.0, captured_offline=bool(body.offline_captured_at),
                 idempotency_key=f"qr:{s.id}:{person.id}:{body.device_fp}:{window}:{status}")
    e, outcome = ingest_event(db, user.tenant_id, ev)
    return {"ok": accepted or status == "already_marked", "status": status,
            "message": MESSAGES.get(status, status), "event_id": e.id if e else None,
            "session": {"id": s.id, "title": s.title}, "marked_at": e.ts.isoformat() if e else None,
            "duplicate": outcome == "duplicate"}


def portal_checkin(db: DbSession, user: User, body: PortalCheckinIn, ip: str | None, ua: str | None) -> dict:
    cfg = tenant_config(db, user.tenant_id)
    if not user.person_id:
        return {"ok": False, "status": "no_person", "message": MESSAGES["no_person"]}
    person = db.get(Person, user.person_id)
    s = db.get(Session, body.session_id)
    if s is None or not _session_open(s, cfg):
        return {"ok": False, "status": "session_closed", "message": MESSAGES["session_closed"]}
    meta = {**_network_meta(ip, body.geo, cfg), "ua": ua}
    _touch_device(db, user.tenant_id, body.device_fp, "subject_phone", ua)
    status = "ok" if _enrolled(db, person.id, s) else "not_enrolled"
    if status == "ok":
        dc = device_check(db, person, body.device_fp, cfg)
        meta["binding"] = dc
        status = dc["status"]
    if status == "ok" and db.execute(select(AttendanceEvent.id).where(
            AttendanceEvent.person_id == person.id, AttendanceEvent.session_id == s.id,
            AttendanceEvent.accepted.is_(True))).first():
        status = "already_marked"
    accepted = status == "ok"
    ev = EventIn(person_id=person.id, session_id=s.id, ts=now(), source="portal", source_metadata=meta,
                 device_fp=body.device_fp, accepted=accepted, reject_reason=None if accepted else status,
                 idempotency_key=f"portal:{s.id}:{person.id}:{body.device_fp}:{int(now().timestamp() // 30)}")
    e, _ = ingest_event(db, user.tenant_id, ev)
    return {"ok": accepted, "status": status, "message": MESSAGES.get(status, status),
            "event_id": e.id if e else None}


def manual_mark(db: DbSession, user: User, body: ManualMarkIn, ip: str | None, ua: str | None) -> dict:
    s = db.get(Session, body.session_id)
    fp = body.device_fp or f"capturer-{user.id}"
    _touch_device(db, user.tenant_id, fp, "capturer_device", ua, owner=user.person_id)
    created = 0
    for pid in body.person_ids:
        ev = EventIn(person_id=pid, session_id=s.id, ts=now(), source="manual", device_fp=fp,
                     captured_by_user=user.id, source_metadata={"ip": ip, "capturer": user.person_id},
                     idempotency_key=f"manual:{s.id}:{pid}")
        _, out = ingest_event(db, user.tenant_id, ev)
        created += out == "created"
    return {"ok": True, "created": created}
