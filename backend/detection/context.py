"""DayContext: everything the rules need for one local day, loaded once into memory.

Rules are pure functions over this context, so the same code runs in real time (a scan just arrived),
at session end, at day end, and in bulk over historical data.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from backend.core.tenancy import tenant_config
from backend.core.timeutil import at_local, day_bounds_utc
from backend.models import (
    AttendanceEvent, Course, Device, DeviceBinding, Enrollment, EntryLog, Gate, LeaveException, Person,
    Room, Session, SessionChange, User,
)
from backend.services.geo import haversine_m


@dataclass
class DayContext:
    tenant_id: str
    day: date
    cfg: dict
    sessions: dict[str, Session] = field(default_factory=dict)
    rooms: dict[str, Room] = field(default_factory=dict)
    gates: dict[str, Gate] = field(default_factory=dict)
    courses: dict[str, Course] = field(default_factory=dict)
    persons: dict[str, Person] = field(default_factory=dict)
    events: list[AttendanceEvent] = field(default_factory=list)
    entries: list[EntryLog] = field(default_factory=list)
    exceptions: dict[str, list[LeaveException]] = field(default_factory=lambda: defaultdict(list))
    enrolled: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # course -> persons
    person_courses: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    changes: dict[str, list[SessionChange]] = field(default_factory=lambda: defaultdict(list))
    capturer_devices: set[str] = field(default_factory=set)
    bindings: dict[str, str] = field(default_factory=dict)  # device_fp -> person (active)
    person_bindings: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    degraded_windows: list[tuple[str, datetime, datetime]] = field(default_factory=list)
    capturer_user_person: dict[str, str] = field(default_factory=dict)
    gate_typical: dict = field(default_factory=dict)
    calendar: list = field(default_factory=list)  # CalendarEvent rows covering this day
    day_start: datetime | None = None
    day_end: datetime | None = None

    # --- derived indexes -------------------------------------------------
    def build_indexes(self):
        self.ev_by_session = defaultdict(list)
        self.ev_by_person = defaultdict(list)
        for e in self.events:
            if e.session_id:
                self.ev_by_session[e.session_id].append(e)
            self.ev_by_person[e.person_id].append(e)
        self.ent_by_person = defaultdict(list)
        for x in self.entries:
            if x.person_id:
                self.ent_by_person[x.person_id].append(x)
        for v in self.ent_by_person.values():
            v.sort(key=lambda x: x.ts)
        self.ent_by_card = defaultdict(list)
        for x in self.entries:
            if x.card_id:
                self.ent_by_card[x.card_id].append(x)
        self._detect_degraded_gates()

    def accepted(self, person_id: str | None = None, session_id: str | None = None):
        src = self.ev_by_session.get(session_id, []) if session_id else (
            self.ev_by_person.get(person_id, []) if person_id else self.events)
        return [e for e in src if e.accepted and (person_id is None or e.person_id == person_id)]

    def exception_for(self, person_id: str, start: datetime, end: datetime, types=None):
        for x in self.exceptions.get(person_id, []):
            if x.status == "approved" and x.start_ts < end and x.end_ts > start and (not types or x.type in types):
                return x
        return None

    def calendar_for(self, s: Session):
        """The calendar event (strike, rain day, holiday…) that covers this session, if any."""
        dep = self.courses[s.course_id].department if s.course_id in self.courses else None
        for c in self.calendar:
            if c.department in (None, "", dep):
                return c
        return None

    def is_capturer_event(self, e: AttendanceEvent) -> bool:
        return bool(e.captured_by_user) or (e.device_fp in self.capturer_devices)

    def room_of(self, s: Session) -> Room | None:
        return self.rooms.get(s.room_id) if s.room_id else None

    def gate_in_before(self, person_id: str, until: datetime):
        return [x for x in self.ent_by_person.get(person_id, []) if x.direction == "in" and x.ts <= until]

    def gate_degraded_before(self, until: datetime) -> tuple[str, datetime, datetime] | None:
        for g, a, b in self.degraded_windows:
            if a <= until:
                return g, a, b
        return None

    def distance(self, room: Room, gate: Gate) -> float:
        return haversine_m(room.lat, room.lng, gate.lat, gate.lng)

    def _detect_degraded_gates(self):
        """A wired gate with zero scans for >= 45 min during the morning rush, while the other gates are
        busy, is treated as down. Rules that depend on gate data are suppressed for that window."""
        rush_a, rush_b = at_local(self.day, 7, 30), at_local(self.day, 11, 0)
        wired = [g for g in self.gates.values() if g.wired]
        if len(wired) < 2:
            return
        step = timedelta(minutes=15)
        by_gate = defaultdict(list)
        for x in self.entries:
            if x.direction == "in" and rush_a <= x.ts <= rush_b:
                by_gate[x.gate_id].append(x.ts)
        total = sum(len(v) for v in by_gate.values())
        if total < 30:
            return
        for g in wired:
            ts = sorted(by_gate.get(g.id, []))
            if self.gate_typical.get(g.id, 0) < 20 and g.status not in ("offline", "degraded"):
                continue  # gate is normally quiet in the rush; silence is not an outage
            if g.status in ("offline", "degraded"):
                self.degraded_windows.append((g.id, rush_a, rush_b))
                continue
            t = rush_a
            gap_start = None
            while t < rush_b:
                busy_others = sum(1 for og, v in by_gate.items() if og != g.id for x in v if t <= x < t + step)
                mine = sum(1 for x in ts if t <= x < t + step)
                if mine == 0 and busy_others >= 10:
                    gap_start = gap_start or t
                else:
                    if gap_start and t - gap_start >= timedelta(minutes=45):
                        self.degraded_windows.append((g.id, gap_start, t))
                    gap_start = None
                t += step
            if gap_start and rush_b - gap_start >= timedelta(minutes=45):
                self.degraded_windows.append((g.id, gap_start, rush_b))


def load_day(db: DbSession, tenant_id: str, day: date) -> DayContext:
    cfg = tenant_config(db, tenant_id)
    from backend.core.tenancy import get_tenant
    cfg["mode"] = get_tenant(db, tenant_id).mode
    ctx = DayContext(tenant_id=tenant_id, day=day, cfg=cfg)
    a, b = day_bounds_utc(day)
    ctx.day_start, ctx.day_end = a, b
    ctx.sessions = {s.id: s for s in db.execute(select(Session).where(
        Session.tenant_id == tenant_id, Session.start_ts < b, Session.end_ts > a)).scalars()}
    ctx.rooms = {r.id: r for r in db.execute(select(Room).where(Room.tenant_id == tenant_id)).scalars()}
    ctx.gates = {g.id: g for g in db.execute(select(Gate).where(Gate.tenant_id == tenant_id)).scalars()}
    ctx.courses = {c.id: c for c in db.execute(select(Course).where(Course.tenant_id == tenant_id)).scalars()}
    ctx.persons = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id)).scalars()}
    ctx.events = list(db.execute(select(AttendanceEvent).where(
        AttendanceEvent.tenant_id == tenant_id,
        or_(AttendanceEvent.session_id.in_(list(ctx.sessions) or ["-"]),
            (AttendanceEvent.ts >= a) & (AttendanceEvent.ts < b)))).scalars())
    ctx.entries = list(db.execute(select(EntryLog).where(
        EntryLog.tenant_id == tenant_id, EntryLog.ts >= a - timedelta(hours=6), EntryLog.ts < b)).scalars())
    for x in db.execute(select(LeaveException).where(
            LeaveException.tenant_id == tenant_id, LeaveException.start_ts < b,
            LeaveException.end_ts > a)).scalars():
        ctx.exceptions[x.person_id].append(x)
    from backend.models import CalendarEvent
    ctx.calendar = list(db.execute(select(CalendarEvent).where(
        CalendarEvent.tenant_id == tenant_id, CalendarEvent.active.is_(True),
        CalendarEvent.start_date <= str(day), CalendarEvent.end_date >= str(day))).scalars())
    for en in db.execute(select(Enrollment)).scalars():
        ctx.enrolled[en.course_id].add(en.person_id)
        ctx.person_courses[en.person_id].add(en.course_id)
    for c in db.execute(select(SessionChange).where(
            SessionChange.session_id.in_(list(ctx.sessions) or ["-"]))).scalars():
        ctx.changes[c.session_id].append(c)
    ctx.capturer_devices = set(db.execute(select(Device.fingerprint).where(
        Device.tenant_id == tenant_id, Device.kind == "capturer_device")).scalars())
    for bnd in db.execute(select(DeviceBinding).where(
            or_(DeviceBinding.unbound_at.is_(None), DeviceBinding.unbound_at > a),
            DeviceBinding.bound_at < b)).scalars():
        ctx.bindings[bnd.device_fp] = bnd.person_id
        ctx.person_bindings[bnd.person_id].add(bnd.device_fp)
    ctx.capturer_user_person = {u.id: u.person_id for u in db.execute(
        select(User).where(User.role == "capturer")).scalars()}
    # typical morning-rush volume per gate over the previous 7 days (for outage detection)
    from sqlalchemy import func
    from backend.core.timeutil import at_local as _at
    tot = defaultdict(int)
    nd = 0
    for k in range(1, 8):
        dd = day - timedelta(days=k)
        if dd.weekday() >= 5:
            continue
        nd += 1
        for gid, n in db.execute(select(EntryLog.gate_id, func.count()).where(
                EntryLog.direction == "in", EntryLog.ts >= _at(dd, 7, 30), EntryLog.ts <= _at(dd, 11, 0))
                .group_by(EntryLog.gate_id)):
            tot[gid] += n
    ctx.gate_typical = {g: n / max(1, nd) for g, n in tot.items()}
    ctx.build_indexes()
    return ctx
