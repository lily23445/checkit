import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from backend.core.dbtypes import JSONType as JSONB, UTCDateTime
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base
from backend.core.timeutil import now


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


TS = UTCDateTime()


class Tenant(Base):
    __tablename__ = "tenant"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(20), default="education")  # education | organization
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    config: Mapped[dict] = mapped_column(JSONB, default=dict)


class Person(Base):
    __tablename__ = "person"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    external_id: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # student|employee|teacher|staff
    department: Mapped[str | None] = mapped_column(String(80))
    group_id: Mapped[str | None] = mapped_column(String(40), index=True)
    residence: Mapped[str | None] = mapped_column(String(20).evaluates_none(), default="day", nullable=True)  # day | hostel (students); null (staff)
    work_mode: Mapped[str] = mapped_column(String(20), default="onsite")
    is_minor: Mapped[bool] = mapped_column(Boolean, default=False)
    guardian_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    biometric_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    ref_face_embedding: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("tenant_id", "external_id"),)


class User(Base):
    __tablename__ = "app_user"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # admin|capturer|reviewer|oversight|subject
    department: Mapped[str | None] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(200))


class Course(Base):
    __tablename__ = "course"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(80))
    group_id: Mapped[str | None] = mapped_column(String(40))


class Enrollment(Base):
    __tablename__ = "enrollment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("course.id"), index=True)
    valid_from: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class Room(Base):
    __tablename__ = "room"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    building: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)


class Gate(Base):
    __tablename__ = "gate"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    wired: Mapped[bool] = mapped_column(Boolean, default=True)  # False: not connected to platform
    serves_residence: Mapped[str | None] = mapped_column(String(20), nullable=True)  # e.g. hostel
    status: Mapped[str] = mapped_column(String(20), default="ok")
    last_seen: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class Session(Base):
    __tablename__ = "session"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="class")  # class|lab|shift|exam
    course_id: Mapped[str | None] = mapped_column(ForeignKey("course.id"), nullable=True, index=True)
    room_id: Mapped[str | None] = mapped_column(ForeignKey("room.id"), nullable=True)
    capturer_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), nullable=True, index=True)
    start_ts: Mapped[datetime] = mapped_column(TS, index=True)
    end_ts: Mapped[datetime] = mapped_column(TS, index=True)
    remote_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    capture_mode: Mapped[str] = mapped_column(String(20), default="qr")  # qr|manual|register|portal
    status: Mapped[str] = mapped_column(String(20), default="scheduled")  # scheduled|live|ended|cancelled
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)


class SessionChange(Base):
    __tablename__ = "session_change"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("chg"))
    session_id: Mapped[str] = mapped_column(ForeignKey("session.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # room|time|cancel|substitute|merge|note
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    by_user: Mapped[str | None] = mapped_column(String(40))
    at: Mapped[datetime] = mapped_column(TS, default=now)


class Device(Base):
    __tablename__ = "device"
    fingerprint: Mapped[str] = mapped_column(String(120), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="subject_phone")  # subject_phone|capturer_device|kiosk
    owner_person_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_seen: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class DeviceBinding(Base):
    __tablename__ = "device_binding"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bnd"))
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    device_fp: Mapped[str] = mapped_column(String(120), index=True)
    bound_at: Mapped[datetime] = mapped_column(TS, default=now)
    unbound_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    reason: Mapped[str] = mapped_column(String(40), default="first_use")


class CardAssignment(Base):
    __tablename__ = "card_assignment"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("crd"))
    card_id: Mapped[str] = mapped_column(String(80), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    valid_from: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)


class AttendanceEvent(Base):
    __tablename__ = "attendance_event"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("evt"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("session.id"), nullable=True, index=True)
    ts: Mapped[datetime] = mapped_column(TS, index=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=now)
    source: Mapped[str] = mapped_column(String(20))  # qr|rfid|face|ocr|portal|biometric|csv|manual
    source_event_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    source_metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    device_fp: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    raw_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    accepted: Mapped[bool] = mapped_column(Boolean, default=True)
    reject_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    captured_by_user: Mapped[str | None] = mapped_column(String(40), nullable=True)
    captured_offline: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    __table_args__ = (Index("ix_evt_session_person", "session_id", "person_id"),
                      Index("ix_evt_person_ts", "person_id", "ts"))


class EntryLog(Base):
    __tablename__ = "entry_log"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ent"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("person.id"), nullable=True, index=True)
    card_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    gate_id: Mapped[str] = mapped_column(ForeignKey("gate.id"))
    direction: Mapped[str] = mapped_column(String(4))  # in | out
    ts: Mapped[datetime] = mapped_column(TS, index=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=now)
    source: Mapped[str] = mapped_column(String(20), default="rfid")
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    __table_args__ = (Index("ix_entry_person_ts", "person_id", "ts"),)


class AttendanceRecord(Base):
    __tablename__ = "attendance_record"
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("session.id"), primary_key=True, index=True)
    status: Mapped[str] = mapped_column(String(20))  # present|late|absent|excused|disputed
    corroboration_score: Mapped[float] = mapped_column(Float, default=0)
    strength: Mapped[str] = mapped_column(String(20), default="none")  # strong|moderate|weak|none
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    signals: Mapped[dict] = mapped_column(JSONB, default=dict)
    first_seen: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    event_ids: Mapped[list] = mapped_column(JSONB, default=list)
    manual_override: Mapped[str | None] = mapped_column(String(20), nullable=True)
    derived_at: Mapped[datetime] = mapped_column(TS, default=now)


class LeaveException(Base):
    __tablename__ = "leave_exception"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("exc"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # medical|od|sports|late_permitted|wfh|other
    start_ts: Mapped[datetime] = mapped_column(TS)
    end_ts: Mapped[datetime] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str | None] = mapped_column(String(40))
    approved_by: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class Case(Base):
    __tablename__ = "flag_case"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("case"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    pattern_key: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    person_ids: Mapped[list] = mapped_column(JSONB, default=list)
    day: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)  # local date ISO
    max_severity: Mapped[str] = mapped_column(String(10), default="low")
    severity_rank: Mapped[int] = mapped_column(Integer, default=1, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    ml_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # trained case-risk model
    flag_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    assigned_role: Mapped[str] = mapped_column(String(20), default="reviewer")
    department: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, index=True)


class Flag(Base):
    __tablename__ = "flag"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("flg"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("flag_case.id"), nullable=True, index=True)
    dedupe_key: Mapped[str] = mapped_column(String(300), unique=True)
    event_ids: Mapped[list] = mapped_column(JSONB, default=list)
    person_ids: Mapped[list] = mapped_column(JSONB, default=list)
    session_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    day: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    anomaly_type: Mapped[str] = mapped_column(String(60))
    rule_or_model: Mapped[str] = mapped_column(String(20), index=True)
    rule_version: Mapped[str] = mapped_column(String(10), default="v1")
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    confidence: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    dismiss_reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    notes: Mapped[list] = mapped_column(JSONB, default=list)  # system annotations + subject appeals
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Suppression(Base):
    """A potential flag that was NOT raised because a known-legitimate explanation exists."""
    __tablename__ = "suppression"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(300), unique=True)
    rule: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str] = mapped_column(Text)
    person_ids: Mapped[list] = mapped_column(JSONB, default=list)
    day: Mapped[str | None] = mapped_column(String(10), index=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(40), index=True)
    actor_id: Mapped[str] = mapped_column(String(40))
    actor_name: Mapped[str | None] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(60), index=True)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(TS, default=now)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class IngestBatch(Base):
    __tablename__ = "ingest_batch"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bat"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str | None] = mapped_column(String(200))
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_err: Mapped[int] = mapped_column(Integer, default=0)
    rows_dup: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="done")
    created_by: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class IngestError(Base):
    __tablename__ = "ingest_error"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(40), index=True)
    batch_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source: Mapped[str] = mapped_column(String(20))
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(TS, default=now)


class QrSession(Base):
    __tablename__ = "qr_session"
    session_id: Mapped[str] = mapped_column(ForeignKey("session.id"), primary_key=True)
    secret: Mapped[str] = mapped_column(String(80))
    rotation_s: Mapped[int] = mapped_column(Integer, default=20)
    started_at: Mapped[datetime] = mapped_column(TS, default=now)
    started_by: Mapped[str | None] = mapped_column(String(40))
    ended_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)


class SeedLabel(Base):
    """Ground truth for planted scenarios in the synthetic dataset (used for live precision/recall)."""
    __tablename__ = "seed_label"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenant.id"), nullable=True, index=True)
    scenario: Mapped[str] = mapped_column(String(10))  # A1..A15 proxy, L1..L17 legit
    kind: Mapped[str] = mapped_column(String(10))  # proxy | legit
    description: Mapped[str] = mapped_column(Text)
    person_ids: Mapped[list] = mapped_column(JSONB, default=list)
    days: Mapped[list] = mapped_column(JSONB, default=list)
    expected_rules: Mapped[list] = mapped_column(JSONB, default=list)


class CalendarEvent(Base):
    """Institution calendar: a strike, rain day, festival or holiday. Absences on these days are excused
    (or classes cancelled) so a day everybody missed is not read as individual absence or suspicion."""
    __tablename__ = "calendar_event"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("cal"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    start_date: Mapped[str] = mapped_column(String(10), index=True)  # local date ISO, inclusive
    end_date: Mapped[str] = mapped_column(String(10), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # holiday|strike|weather|festival|exam|event|other
    title: Mapped[str] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(80), nullable=True)  # None = whole institution
    effect: Mapped[str] = mapped_column(String(20), default="excuse_absences")  # excuse_absences|no_classes
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    cancelled_session_ids: Mapped[list] = mapped_column(JSONB, default=list)  # restored if the event is removed
    created_by: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class PasskeyCredential(Base):
    """A student's registered phone lock (fingerprint / face) for check-in. Only the public key is stored."""
    __tablename__ = "passkey_credential"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pk"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("person.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(40))
    credential_id: Mapped[str] = mapped_column(String(400), unique=True)
    public_key: Mapped[str] = mapped_column(Text)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    rp_id: Mapped[str] = mapped_column(String(200))
    aaguid: Mapped[str | None] = mapped_column(String(40), nullable=True)
    device_fp: Mapped[str | None] = mapped_column(String(120), nullable=True)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
