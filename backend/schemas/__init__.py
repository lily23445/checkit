from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Source = Literal["qr", "rfid", "face", "ocr", "portal", "biometric", "csv", "manual"]


class EventIn(BaseModel):
    """Common event schema: every adapter produces this."""
    person_id: str | None = None
    external_id: str | None = None
    card_id: str | None = None
    session_id: str | None = None
    ts: datetime
    source: Source
    source_event_id: str | None = None
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    raw_confidence: float | None = None
    device_fp: str | None = None
    accepted: bool = True
    reject_reason: str | None = None
    captured_by_user: str | None = None
    captured_offline: bool = False
    idempotency_key: str | None = None


class EntryLogIn(BaseModel):
    person_id: str | None = None
    card_id: str | None = None
    gate_id: str
    direction: Literal["in", "out"] = "in"
    ts: datetime
    source: str = "rfid"
    source_event_id: str | None = None


class GeoIn(BaseModel):
    lat: float
    lng: float
    accuracy: float | None = None


class QrScanIn(BaseModel):
    code: str
    device_fp: str
    geo: GeoIn | None = None
    offline_captured_at: datetime | None = None
    passkey: dict | None = None  # {credential, token}: fingerprint/face confirmation from the phone


class PortalCheckinIn(BaseModel):
    session_id: str
    device_fp: str
    geo: GeoIn | None = None
    secure_context: bool | None = None  # page opened over https (browsers only share location there)
    passkey: dict | None = None


class ManualMarkIn(BaseModel):
    session_id: str
    person_ids: list[str]
    device_fp: str | None = None


class ReviewIn(BaseModel):
    reason_code: str | None = None
    note: str | None = None
    version: int | None = None
    create_exception: dict | None = None  # {type, start_ts, end_ts}


class BulkReviewIn(BaseModel):
    case_ids: list[str] = Field(default_factory=list)
    flag_ids: list[str] = Field(default_factory=list)
    action: Literal["confirm", "dismiss", "reopen"]
    reason_code: str | None = None
    note: str | None = None


class ExceptionIn(BaseModel):
    person_id: str | None = None
    type: Literal["medical", "od", "sports", "late_permitted", "wfh", "other", "sick", "casual", "earned", "comp_off"]
    start_ts: datetime
    end_ts: datetime
    note: str | None = None


class SessionChangeIn(BaseModel):
    type: Literal["room", "time", "cancel", "substitute", "merge", "note"]
    room_id: str | None = None
    start_ts: datetime | None = None
    end_ts: datetime | None = None
    substitute_person_id: str | None = None
    note: str | None = None


class AdhocSessionIn(BaseModel):
    course_id: str
    room_id: str
    minutes: int = 60
    capture_mode: str = "qr"
