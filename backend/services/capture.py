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
from backend.services import passkey as passkey_svc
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
    "portal_off": "Web check-in is turned off for in-person classes.",
    "portal_not_open_yet": "Web check-in is not open yet.",
    "portal_closed": "Web check-in for this class has closed.",
    "location_required": "Your location is needed to check in from the web.",
    "outside_campus": "You are not on campus.",
    "passkey_required": "Confirm with your fingerprint or face.",
    "passkey_failed": "Fingerprint / face check failed.",
    "passkey_not_registered": "Register your fingerprint or face first.",
}


def campus_is_demo_default(cfg: dict) -> bool:
    """True while the campus point is still the shipped demo location (distances are then meaningless)."""
    from backend.core.config import DEFAULT_TENANT_CONFIG
    d, c = DEFAULT_TENANT_CONFIG["campus"], cfg.get("campus", {})
    return abs(c.get("lat", 0) - d["lat"]) < 1e-6 and abs(c.get("lng", 0) - d["lng"]) < 1e-6


def portal_window(s: Session, cfg: dict):
    """(opens, closes) for web check-in, or None when web check-in is off for this class."""
    if s.remote_allowed:
        return s.start_ts - timedelta(minutes=cfg["early_minutes"]), s.end_ts
    n = int(cfg.get("portal_window_minutes", 10) or 0)
    if n <= 0:
        return None
    return s.end_ts - timedelta(minutes=n), s.end_ts


def explain(status: str, s: Session | None = None, cfg: dict | None = None, code_age_s: float | None = None,
            rotation_s: int | None = None, extra: dict | None = None) -> dict:
    """Plain-language reason and next step for every check-in outcome, shown on the student's phone."""
    from backend.core.timeutil import fmt_local
    title = s.title if s else "this class"
    early = (cfg or {}).get("early_minutes", 15)
    window = (f" Check-in for {title} was open from {early} min before {fmt_local(s.start_ts, with_date=False)} "
              f"until {fmt_local(s.end_ts, with_date=False)}.") if s else ""
    age = f" The code you scanned was {round(code_age_s)} s old" if code_age_s is not None else ""
    rot = f"; the screen shows a new code every {rotation_s} s." if rotation_s else "."
    e = {
        "ok": ("You're marked present.", "Nothing else to do."),
        "already_marked": ("You were already marked present for this class, so this scan was not counted twice.",
                           "Nothing else to do."),
        "invalid_code": ("What you scanned is not a CheckIt attendance code, or it belongs to a class that no longer exists.",
                         "Scan the QR code shown on the classroom screen right now."),
        "invalid_signature": ("The code failed CheckIt's security check: it was not produced by the classroom screen "
                              "(for example it was edited or typed by hand). The attempt has been recorded.",
                              "Scan the live code on the classroom screen. If you think this is a mistake, tell your teacher."),
        "expired": ("Codes are only valid for a few seconds so they can't be shared over chat." + age + rot,
                    "Scan the code that is on the screen now, straight from the classroom."),
        "future": ("The code looks like it is from the future, which usually means this phone's clock is wrong.",
                   "Turn on automatic date & time in your phone settings, then scan again."),
        "session_closed": ("Attendance for this class is not open right now." + window,
                           "If you are in class and the teacher is still taking attendance, ask them to restart the QR."),
        "not_enrolled": (f"You are not on the class list for {title}.",
                         "If this is your class, ask your teacher to add you to it."),
        "device_bound_other": ("This phone is registered to another person. Each person checks in from their own phone, "
                               "so marking someone else from it is blocked. The attempt has been recorded.",
                               "Use your own phone. If you share or swapped phones, ask your teacher or admin to reset it."),
        "no_person": ("Your sign-in account is not linked to a student or employee record, so there is no one to mark.",
                      "Ask your administrator to link your account."),
        **_portal_reasons(status, s, cfg or {}, extra or {}),
    }.get(status)
    if not e:
        return {"reason": status.replace("_", " ").capitalize() + ".", "next_step": "Ask your teacher for help."}
    return {"reason": e[0], "next_step": e[1]}


def _portal_reasons(status: str, s: Session | None, cfg: dict, extra: dict) -> dict:
    from backend.core.timeutil import fmt_local
    if status.startswith("passkey_"):
        return {
            "passkey_required": ("Your account has a fingerprint/face lock, so every check-in must be confirmed with it. "
                                 "This one wasn't (the prompt was cancelled, or this browser can't show it).",
                                 "Scan again and confirm with your fingerprint or face when your phone asks. Use the "
                                 "https:// link of CheckIt in Chrome or Safari."),
            "passkey_failed": ("The fingerprint/face confirmation didn't match the lock registered to your account, "
                               "so the mark was not accepted. The attempt has been recorded.",
                               "Use your own registered phone. If you changed phones, ask your teacher to reset your "
                               "fingerprint/face lock, then register again."),
            "passkey_not_registered": ("Your institution requires a fingerprint/face lock for check-in, and you haven't "
                                       "registered one yet.",
                                       "On the Check in page, press 'Register fingerprint / face' on your own phone, "
                                       "then scan again."),
        }
    if not status.startswith(("portal_", "location_", "outside_")):
        return {}
    title = s.title if s else "this class"
    n = cfg.get("portal_window_minutes", 10)
    opens = fmt_local(extra["opens"], with_date=False) if extra.get("opens") else None
    closes = fmt_local(extra["closes"], with_date=False) if extra.get("closes") else None
    dist = extra.get("distance_m")
    far = (f"{dist / 1000:.1f} km" if dist and dist >= 1000 else f"{dist} m") if dist is not None else None
    return {
        "portal_off": ("Your institution only accepts attendance for in-person classes from the QR code on the classroom screen.",
                       "Scan the QR code your teacher shows."),
        "portal_not_open_yet": (f"Web check-in for {title} only opens in the last {n} minutes of class, at {opens}, "
                                "so it can't be used to mark attendance and leave.",
                                f"Scan the QR code on the screen now, or check in here after {opens}."),
        "portal_closed": (f"Web check-in for {title} was open until {closes}.",
                          "Ask your teacher to mark you if you were in class."),
        "location_required": ("Web check-in for in-person classes needs your phone's location to confirm you are on campus, "
                              "and this phone did not share it." + ("" if extra.get("secure") else
                              " Location only works when the app is opened over https://."),
                              "Allow location for this site and try again, or scan the QR code on the screen."),
        "outside_campus": (f"Your phone's location is {far} from the campus"
                           + (f" (accuracy ±{round(extra['accuracy'])} m)" if extra.get("accuracy") else "") + ". "
                           "The attempt has been recorded.",
                           "Check in from the classroom. If you are on campus, tell your teacher: the campus location "
                           "in Settings may be wrong."),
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


def qr_scan(db: DbSession, user: User, body: QrScanIn, ip: str | None, ua: str | None, origin: str | None = None) -> dict:
    cfg = tenant_config(db, user.tenant_id)
    if not user.person_id:
        return {"ok": False, "status": "no_person", "message": MESSAGES["no_person"], **explain("no_person")}
    person = db.get(Person, user.person_id)
    parsed = qr.parse(body.code)
    if not parsed:
        return {"ok": False, "status": "invalid_code", "message": MESSAGES["invalid_code"], **explain("invalid_code")}
    sid, window, sig = parsed
    q = db.get(QrSession, sid)
    s = db.get(Session, sid)
    if q is None or s is None:
        return {"ok": False, "status": "invalid_code", "message": MESSAGES["invalid_code"], **explain("invalid_code")}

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
        status, pk_meta = passkey_svc.check_for_checkin(db, user, person, cfg, body.passkey, origin)
        meta.update(pk_meta)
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
            **explain(status, s, cfg, v["code_age_s"], q.rotation_s),
            "session": {"id": s.id, "title": s.title}, "marked_at": e.ts.isoformat() if e else None,
            "duplicate": outcome == "duplicate"}


def portal_checkin(db: DbSession, user: User, body: PortalCheckinIn, ip: str | None, ua: str | None,
                   origin: str | None = None) -> dict:
    cfg = tenant_config(db, user.tenant_id)
    if not user.person_id:
        return {"ok": False, "status": "no_person", "message": MESSAGES["no_person"], **explain("no_person")}
    person = db.get(Person, user.person_id)
    s = db.get(Session, body.session_id)
    if s is None or s.status == "cancelled":
        return {"ok": False, "status": "session_closed", "message": MESSAGES["session_closed"], **explain("session_closed", s, cfg)}
    meta = {**_network_meta(ip, body.geo, cfg), "ua": ua}
    _touch_device(db, user.tenant_id, body.device_fp, "subject_phone", ua)
    win = portal_window(s, cfg)
    extra = {"opens": win[0] if win else None, "closes": win[1] if win else None,
             "distance_m": meta.get("geo_distance_m"), "accuracy": (body.geo.accuracy if body.geo else None),
             "secure": body.secure_context}
    t = now()
    if win is None:
        status = "portal_off"
    elif t < win[0]:
        status = "portal_not_open_yet"
    elif t > win[1]:
        status = "portal_closed"
    else:
        status = "ok" if _enrolled(db, person.id, s) else "not_enrolled"
    if status == "ok" and not s.remote_allowed and cfg.get("portal_require_location", True):
        if not meta.get("geo_usable"):
            status = "location_required"
        elif meta.get("inside_geofence") is False:
            status = "outside_campus"
    if status == "ok":
        dc = device_check(db, person, body.device_fp, cfg)
        meta["binding"] = dc
        status = dc["status"]
    if status == "ok":
        status, pk_meta = passkey_svc.check_for_checkin(db, user, person, cfg, body.passkey, origin)
        meta.update(pk_meta)
    if status == "ok" and db.execute(select(AttendanceEvent.id).where(
            AttendanceEvent.person_id == person.id, AttendanceEvent.session_id == s.id,
            AttendanceEvent.accepted.is_(True))).first():
        status = "already_marked"
    accepted = status == "ok"
    ev = EventIn(person_id=person.id, session_id=s.id, ts=now(), source="portal", source_metadata=meta,
                 device_fp=body.device_fp, accepted=accepted, reject_reason=None if accepted else status,
                 # the outcome is part of the key: a refused try followed by a successful retry within the same
                 # 30 s must store both, not treat the success as a duplicate of the refusal
                 idempotency_key=f"portal:{s.id}:{person.id}:{body.device_fp}:{int(now().timestamp() // 30)}:{status}")
    e, outcome = ingest_event(db, user.tenant_id, ev)
    if outcome == "duplicate" and accepted and e is not None and not e.accepted:
        accepted, status = False, "error"
    return {"ok": accepted, "status": status, "message": MESSAGES.get(status, status),
            "event_id": e.id if e else None, **explain(status, s, cfg, extra=extra)}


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
