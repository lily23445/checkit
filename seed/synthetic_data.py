"""Synthetic demo datasets: a college (education) and a company (organization), each its own tenant;
per tenant: 22 working days, ~500 people, with planted irregularities.

Honest behaviour is modelled realistically (attendance ~85%, friend clusters who skip and sit together,
hostel residents whose gate is not wired, mobile-data check-ins, a gate that goes down, medical leave,
OD, room changes, phone changes, teachers doing roll call on their own device...).

Planted proxy scenarios are recorded in seed_label with the rules expected to catch them, so the
platform can show live precision / recall. Legit look-alikes are recorded too, with the rules that
must stay quiet.

Run:  python -m seed.synthetic_data --yes            (erases and reloads both)
      python -m seed.synthetic_data --only organization  (adds the company, keeps everything else)
"""
import random
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import insert, text

from backend.core.config import DEFAULT_TENANT_CONFIG, get_settings
from backend.core.db import SessionLocal
from backend.core.security import hash_password
from backend.core.tenancy import DEFAULT_TENANT_ID
from backend.core.timeutil import at_local, local_date, now
from backend.models import (
    AttendanceEvent, CardAssignment, Course, Device, DeviceBinding, Enrollment, EntryLog, Gate, IngestBatch,
    IngestError, LeaveException, Person, Room, SeedLabel, Session, SessionChange, Tenant, User,
)

R = random.Random(42)
CAMPUS = DEFAULT_TENANT_CONFIG["campus"]
LAT, LNG = CAMPUS["lat"], CAMPUS["lng"]
TENANT = DEFAULT_TENANT_ID
M_LAT = 1 / 111_000
M_LNG = 1 / (111_000 * 0.9455)  # cos(19°)

FIRST = ["Aarav", "Vivaan", "Aditya", "Arjun", "Sai", "Reyansh", "Krishna", "Ishaan", "Rohan", "Kabir", "Ananya",
         "Diya", "Saanvi", "Aadhya", "Kiara", "Myra", "Riya", "Isha", "Pooja", "Sneha", "Neha", "Priya", "Tanvi",
         "Shreya", "Aman", "Rahul", "Siddharth", "Yash", "Omkar", "Pranav", "Harsh", "Varun", "Nikhil", "Tejas",
         "Mihir", "Gauri", "Sakshi", "Rutuja", "Mansi", "Sonal", "Kavya", "Meera", "Nidhi", "Payal", "Aditi",
         "Zoya", "Farhan", "Imran", "Sara", "Ayesha", "Dev", "Kunal", "Ritika", "Swara", "Jay", "Atharva",
         "Vedant", "Shruti", "Anushka", "Parth"]
LAST = ["Patil", "Sharma", "Deshmukh", "Joshi", "Kulkarni", "Shah", "Mehta", "Iyer", "Nair", "Reddy", "Khan",
        "Sawant", "Pawar", "Gupta", "Verma", "Chavan", "Shinde", "More", "Jadhav", "Bhosale", "Naik", "Rao",
        "Menon", "Pillai", "Desai", "Kapoor", "Thakur", "Gaikwad", "Kale", "Salunkhe", "D'Souza", "Fernandes",
        "Mishra", "Pandey", "Yadav", "Shetty", "Kamath", "Bhat", "Dubey", "Agarwal"]

DEPTS = {"CS": ["Data Structures", "Database Systems", "Operating Systems", "Computer Networks", "Discrete Maths", "Python Lab"],
         "IT": ["Web Technologies", "Software Engineering", "Cloud Computing", "Information Security", "Statistics", "Java Lab"],
         "EXTC": ["Signals & Systems", "Digital Electronics", "Microprocessors", "Control Systems", "EM Waves", "Electronics Lab"]}
YEARS = ["SE", "TE"]
DIVS = ["A", "B"]
SLOTS = [(9, 0), (10, 0), (11, 0), (12, 30), (13, 30), (14, 30)]
N_STUDENTS = 40
N_DAYS = 10  # school days of demo history (override with --days N); scenarios scale to fit

# The same simulation runs for both audiences; only the tenant, people, places and wording differ.
# Each profile is its own tenant, so nothing in one is ever visible from the other.
PROFILES = {
    "education": dict(
        tenant=DEFAULT_TENANT_ID, name="Demo Institute of Technology", mode="education", idp="", domain="demo.local",
        campus=dict(DEFAULT_TENANT_CONFIG["campus"]), depts=DEPTS, years=YEARS, divs=DIVS, per_group=N_STUDENTS,
        subject_role="student", capturer_role="teacher", capturer_title="Prof.", head_title="Prof.",
        admin=("ADM-001", "Office Admin"), top=("DEAN-001", "Dr. Meera Kulkarni", "Dr. Meera Kulkarni (Dean)"),
        reviewer_name="{d} Dept Admin", session_kind=("class", "lab"), housing_rate=0.18, minor_rate=0.25,
        buildings="Block", gates=["Main Gate", "North Gate", "Sports Complex Gate", "Hostel Gate"],
        w=dict(subjects="students", Subjects="Students", capturer="teacher", Capturer="Teacher", mates="classmates",
               housing="Hostel residents (hostel gate not wired)", od="on approved OD",
               od_text="Inter-college technical fest (on duty)", late_text="Permitted to mark after lab")),
    "organization": dict(
        tenant="tnt_org", name="Northwind Logistics", mode="organization", idp="o", domain="northwind.local",
        campus={"lat": 18.5913, "lng": 73.7389, "radius_m": 600},
        depts={"OPS": ["Loading bay", "Dispatch desk", "Inventory audit", "Cold storage", "Safety briefing", "Supervisor roll call"],
               "ENG": ["Sprint stand-up", "Build & release", "Code review", "Platform on-call", "Design review", "Lead roll call"],
               "SUP": ["Phone queue", "Email queue", "Escalations", "Quality review", "Team huddle", "Floor roll call"]},
        years=["NORTH", "SOUTH"], divs=["A", "B"], per_group=15,
        subject_role="employee", capturer_role="staff", capturer_title="", head_title="",
        admin=("HR-001", "HR Admin"), top=("HEAD-001", "Kavita Rao", "Kavita Rao (Site Head)"),
        reviewer_name="{d} Manager", session_kind=("shift", "shift"), housing_rate=0.1, minor_rate=0.0,
        buildings="Wing", gates=["Main Gate", "Warehouse Gate", "Parking Gate", "Staff Housing Gate"],
        w=dict(subjects="employees", Subjects="Employees", capturer="supervisor", Capturer="Supervisor", mates="teammates",
               housing="Staff-housing residents (housing gate not wired)", od="on an approved client visit",
               od_text="Client site visit (on duty)", late_text="Permitted to clock in after the shift")),
}
P = PROFILES["education"]


def use_profile(name: str):
    global P, TENANT, CAMPUS, LAT, LNG, M_LNG
    import math
    P = PROFILES[name]
    R.seed(42 + list(PROFILES).index(name))  # each dataset its own sequence; the college stays as before
    TENANT, CAMPUS = P["tenant"], P["campus"]
    LAT, LNG = CAMPUS["lat"], CAMPUS["lng"]
    M_LNG = 1 / (111_000 * math.cos(math.radians(LAT)))


def GATE(key: str) -> str:
    return f"gate_{P['idp']}{key}"


def ROOM(key: str) -> str:
    return f"room_{P['idp']}{key}"


def ll(dx_m: float, dy_m: float) -> tuple[float, float]:
    return LAT + dy_m * M_LAT, LNG + dx_m * M_LNG


def campus_ip():
    return f"10.20.{R.randint(1, 60)}.{R.randint(2, 250)}"


def mobile_ip():
    return R.choice([f"49.36.{R.randint(1, 250)}.{R.randint(2, 250)}", f"106.210.{R.randint(1, 250)}.{R.randint(2, 250)}",
                     f"152.58.{R.randint(1, 250)}.{R.randint(2, 250)}"])


def working_days(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return sorted(out)


class Builder:
    def __init__(self):
        self.persons, self.users, self.courses, self.enrollments = [], [], [], []
        self.rooms, self.gates, self.sessions, self.cards, self.devices, self.bindings = [], [], [], [], [], []
        self.events, self.entries, self.exceptions, self.changes, self.labels = [], [], [], [], []
        self.batches, self.errors = [], []
        self._n = 0
        self.t_now = now()

    def nid(self, prefix):
        self._n += 1
        return f"{prefix}_{P['idp']}{self._n:06d}"

    # ---------------------------------------------------------------- events
    def ev(self, pid, sid, ts, source="qr", device=None, ip=None, geo=None, code_age=None, accepted=True,
           reject=None, captured_by=None, received_at=None, batch_id=None, conf=1.0):
        if ts > self.t_now:
            return None
        meta = {}
        if source in ("qr", "portal"):
            on_net = ip.startswith("10.") if ip else None
            meta = {"ip": ip, "on_campus_network": on_net, "ua": "Mozilla/5.0 (Linux; Android 14) Chrome/131"}
            if geo:
                from backend.services.geo import haversine_m
                d = haversine_m(geo["lat"], geo["lng"], LAT, LNG)
                meta.update(geo=geo, geo_distance_m=round(d),
                            inside_geofence=d <= CAMPUS["radius_m"] + geo["accuracy"], geo_usable=geo["accuracy"] <= 500)
            if source == "qr":
                meta.update(code_age_s=code_age if code_age is not None else round(R.uniform(1.5, 19), 1),
                            rotation_s=20, valid_signature=reject != "invalid_signature")
        elif source == "manual":
            meta = {"ip": campus_ip(), "capturer": captured_by}
        eid = self.nid("evt")
        self.events.append(dict(
            id=eid, tenant_id=TENANT, person_id=pid, session_id=sid, ts=ts,
            received_at=received_at or ts + timedelta(seconds=R.randint(1, 4)), source=source,
            source_event_id=None, idempotency_key=f"seed:{eid}", source_metadata=meta, device_fp=device,
            raw_confidence=conf, accepted=accepted, reject_reason=reject,
            captured_by_user=captured_by, captured_offline=False, batch_id=batch_id,
            processed_at=None, created_at=ts))
        return eid

    def entry(self, pid, card, gate_id, ts, direction="in"):
        if ts > self.t_now:
            return
        eid = self.nid("ent")
        self.entries.append(dict(id=eid, tenant_id=TENANT, person_id=pid, card_id=card, gate_id=gate_id,
                                 direction=direction, ts=ts, received_at=ts + timedelta(seconds=R.randint(1, 30)),
                                 source="rfid", idempotency_key=f"seed:{eid}"))

    def label(self, scenario, kind, desc, persons, days, rules):
        self.labels.append(dict(tenant_id=TENANT, scenario=scenario, kind=kind, description=desc, person_ids=sorted(set(persons)),
                                days=sorted({str(d) for d in days}), expected_rules=rules))


def build() -> Builder:
    b = Builder()
    today = local_date(b.t_now)
    days = working_days(today, N_DAYS)
    past_days = [d for d in days if d < today]

    def day_at(i: int):
        # scenarios were designed on a 21-school-day month: map that day number onto however many days we have
        return past_days[min(len(past_days) - 1, round(i * (len(past_days) - 1) / 20))]

    # ---------------------------------------------------------------- campus
    buildings = {"A": (-120, 60), "B": (40, 140), "C": (150, -30)}
    for bname, (x, y) in buildings.items():
        for k in range(1, 7):
            la, ln = ll(x + R.uniform(-15, 15), y + R.uniform(-15, 15))
            b.rooms.append(dict(id=ROOM(f"{bname}{100 + k}"), tenant_id=TENANT, name=f"{bname}-{100 + k}",
                                building=f"{P['buildings']} {bname}", lat=la, lng=ln))
    gn = P["gates"]
    gates = [(GATE("main"), gn[0], (0, -320), True, None), (GATE("north"), gn[1], (60, 360), True, None),
             (GATE("sports"), gn[2], (1100, -650), True, None),
             (GATE("hostel"), gn[3], (-420, 250), False, "hostel")]
    for gid, name, (x, y), wired, serves in gates:
        la, ln = ll(x, y)
        b.gates.append(dict(id=gid, tenant_id=TENANT, name=name, lat=la, lng=ln, wired=wired,
                            serves_residence=serves, status="ok", last_seen=None))

    pw = hash_password(get_settings().demo_password)

    def person(ext, name, role, dept=None, group=None, residence="day", minor=False):
        pid = b.nid("per")
        b.persons.append(dict(id=pid, tenant_id=TENANT, external_id=ext, name=name, role=role,
                              department=dept, group_id=group, residence=residence, work_mode="onsite",
                              is_minor=minor, guardian_consent=not minor, biometric_consent=False,
                              ref_face_embedding=None, active=True))
        return pid

    def user(pid, email, name, role, dept=None):
        uid = b.nid("usr")
        b.users.append(dict(id=uid, tenant_id=TENANT, person_id=pid, email=email, name=name, role=role,
                            department=dept, password_hash=pw))
        return uid

    used_names = set()

    def rand_name():
        while True:
            n = f"{R.choice(FIRST)} {R.choice(LAST)}"
            if n not in used_names:
                used_names.add(n)
                return n

    # staff
    dom = P["domain"]
    title = lambda t, n: f"{t} {n}".strip()
    admin_pid = person(P["admin"][0], P["admin"][1], "staff")
    user(admin_pid, f"admin@{dom}", P["admin"][1], "admin")
    dean_pid = person(P["top"][0], P["top"][1], "staff")
    user(dean_pid, f"{'dean' if P['mode'] == 'education' else 'head'}@{dom}", P["top"][2], "oversight")
    for dept in P["depts"]:
        pid = person(f"HOD-{dept}", title(P["head_title"], rand_name()), "staff", dept)
        user(pid, f"admin.{dept.lower()}@{dom}", P["reviewer_name"].format(d=dept), "reviewer", dept)

    teachers = defaultdict(list)  # dept -> [(pid, uid)]
    for dept in P["depts"]:
        for k in range(6):
            nm = title(P["capturer_title"], rand_name())
            pid = person(f"T-{dept}-{k + 1:02d}", nm, P["capturer_role"], dept)
            uid = user(pid, f"t.{dept.lower()}{k + 1}@{dom}", nm, "capturer", dept)
            teachers[dept].append((pid, uid))
            b.devices.append(dict(fingerprint=f"cap-{pid}", tenant_id=TENANT, kind="capturer_device",
                                  owner_person_id=pid, user_agent=f"{P['w']['Capturer']} laptop", last_seen=None))

    # groups, students, courses
    groups = []  # dict(id, dept, students[], courses[], room, home_gate)
    bkeys = list(buildings)
    gi = 0
    start_bind = at_local(days[0], 8) - timedelta(days=40)
    student_info = {}
    for dept in P["depts"]:
        for yr in P["years"]:
            for dv in P["divs"]:
                gid = f"{dept}-{yr}-{dv}"
                bname = bkeys[gi % 3]
                room = ROOM(f"{bname}{101 + gi // 3}")
                g = {"id": gid, "dept": dept, "students": [], "courses": [], "room": room}
                for k in range(P["per_group"]):
                    nm = rand_name()
                    roll = (f"{2023 if yr == 'TE' else 2024}{dept}{dv}{k + 1:03d}" if P["mode"] == "education"
                            else f"NW-{dept}-{yr[0]}{dv}{k + 1:02d}")
                    hostel = R.random() < P["housing_rate"]
                    minor = yr == "SE" and R.random() < P["minor_rate"]
                    pid = person(roll, nm, P["subject_role"], dept, gid, "hostel" if hostel else "day", minor)
                    user(pid, f"{roll.lower()}@{dom}", nm, "subject", dept)
                    card = f"{P['idp'].upper()}CARD-{R.randint(100000, 999999)}-{k}"
                    b.cards.append(dict(id=b.nid("crd"), card_id=card, person_id=pid, valid_from=start_bind,
                                        valid_to=None, revoked_reason=None))
                    fp = f"dev-{P['idp']}{R.getrandbits(48):012x}"
                    b.devices.append(dict(fingerprint=fp, tenant_id=TENANT, kind="subject_phone",
                                          owner_person_id=pid, user_agent="Android", last_seen=None))
                    b.bindings.append(dict(id=b.nid("bnd"), person_id=pid, device_fp=fp, bound_at=start_bind,
                                           unbound_at=None, reason="first_use"))
                    student_info[pid] = {"name": nm, "group": gid, "card": card, "device": fp, "hostel": hostel,
                                         "rate": min(0.98, R.betavariate(9, 1.4)),
                                         "gate": R.choice([GATE("main"), GATE("main"), GATE("north")])}
                    g["students"].append(pid)
                for ci, cname in enumerate(P["depts"][dept]):
                    cid = b.nid("crs")
                    code = (f"{dept}{2 if yr == 'SE' else 3}{ci + 1:02d}" if P["mode"] == "education"
                            else f"{dept}{ci + 1:02d}-{yr[0]}")
                    tpid, tuid = teachers[dept][(ci + (gi % 2)) % 6]
                    b.courses.append(dict(id=cid, tenant_id=TENANT, code=f"{code}-{dv}", name=cname,
                                          department=dept, group_id=gid))
                    g["courses"].append({"id": cid, "code": f"{code}-{dv}", "name": cname, "teacher": tpid,
                                         "teacher_user": tuid, "manual": ci == 5})
                    for pid in g["students"]:
                        b.enrollments.append(dict(person_id=pid, course_id=cid, valid_from=None, valid_to=None))
                # friend clusters (honest co-attenders)
                s = g["students"][:]
                R.shuffle(s)
                g["clusters"] = [s[i:i + 3] for i in range(0, 24, 3)]
                groups.append(g)
                gi += 1
    cluster_of = {p: c for g in groups for c in g["clusters"] for p in c}

    # sessions
    sess = {}  # (group, day, slot) -> session dict
    for di, d in enumerate(days):
        for g in groups:
            for si, (hh, mm) in enumerate(SLOTS):
                c = g["courses"][(si + di) % 6]
                sid = b.nid("ses")
                st = at_local(d, hh, mm)
                s = dict(id=sid, tenant_id=TENANT, kind=P["session_kind"][1] if c["manual"] else P["session_kind"][0],
                         course_id=c["id"], room_id=g["room"], capturer_id=c["teacher"], start_ts=st,
                         end_ts=st + timedelta(minutes=60), remote_allowed=False,
                         capture_mode="manual" if c["manual"] else "qr",
                         status="ended" if st + timedelta(minutes=60) < b.t_now else "scheduled",
                         title=f"{c['code']} {c['name']}")
                b.sessions.append(s)
                sess[(g["id"], d, si)] = (s, c)

    # ---------------------------------------------------------------- plans for planted scenarios
    all_students = [p for g in groups for p in g["students"]]
    day_scholars = [p for p in all_students if not student_info[p]["hostel"]]
    taken = set()

    def pick(n, pool=None, exclude_clusters=False):
        pool = [p for p in (pool or day_scholars) if p not in taken]
        out = []
        for p in R.sample(pool, len(pool)):
            if exclude_clusters and p in cluster_of:
                continue
            out.append(p)
            taken.add(p)
            if len(out) == n:
                break
        return out

    absent_days = defaultdict(set)    # pid -> days forced absent (no gate, no own marks)
    present_days = defaultdict(set)   # pid -> days forced present
    special = defaultdict(dict)       # (pid, day) -> handler tag

    # A1/A3/A13 shared device: owner present marks absent friend from own phone
    a1 = []
    for _ in range(6):
        grp = R.choice(groups)
        pool = [p for p in grp["students"] if not student_info[p]["hostel"] and p not in taken]
        owner, victim = pool[0], pool[1]
        taken.update([owner, victim])
        dd = R.sample(past_days, R.randint(3, 4))
        for d in dd:
            absent_days[victim].add(d)
            present_days[owner].add(d)
            special[(victim, d)]["shared_by"] = owner
        a1.append((owner, victim, dd))
        b.label("A1", "proxy", f"{student_info[owner]['name']} marks absent {student_info[victim]['name']} from own phone",
                [owner, victim], dd, ["P2"])
    # A13 batch: one phone marks 4 people within 90 s
    grp = groups[7]
    pool = [p for p in grp["students"] if not student_info[p]["hostel"] and p not in taken][:5]
    taken.update(pool)
    batch_day = day_at(12)
    for v in pool[1:]:
        absent_days[v].add(batch_day)
        special[(v, batch_day)]["shared_by"] = pool[0]
    present_days[pool[0]].add(batch_day)
    b.label("A13", "proxy", f"One phone marks 4 {P['w']['mates']} within 90 s", pool, [batch_day], ["P2"])

    # A2 WhatsApp relay
    for p in pick(8):
        dd = R.sample(past_days[3:], R.randint(3, 6))
        for d in dd:
            absent_days[p].add(d)
            special[(p, d)]["relay"] = True
        b.label("A2", "proxy", f"{student_info[p]['name']} checks in from home with forwarded QR codes",
                [p], dd, ["Q2", "C1", "C4", "Q1", "ML1"])

    # A5 buddy pairs: B carries A's phone and marks A when A skips
    for _ in range(5):
        grp = R.choice(groups)
        pool = [p for p in grp["students"] if not student_info[p]["hostel"] and p not in taken and p not in cluster_of]
        if len(pool) < 2:
            continue
        a, bb = pool[0], pool[1]
        taken.update([a, bb])
        dd = R.sample(past_days, R.randint(5, 7))
        for d in dd:
            absent_days[a].add(d)
            present_days[bb].add(d)
            special[(a, d)]["buddy"] = bb
        b.label("A5", "proxy", f"{student_info[bb]['name']} marks {student_info[a]['name']} with A's phone when A skips",
                [a, bb], dd, ["B1", "C1"])

    # A7 card passing
    for p in pick(3):
        dd = R.sample(past_days, 3)
        special[(p, dd[0])]["card_far"] = True
        special[(p, dd[1])]["card_far"] = True
        absent_days[p].add(dd[2])
        special[(p, dd[2])]["card_only"] = True
        b.label("A7", "proxy", f"{student_info[p]['name']}'s ID card used by someone else", [p], dd, ["C2", "C5"])

    # A4 teacher inflation (one teacher, 4 of their manual sessions)
    t_group = groups[2]
    t_course = t_group["courses"][5]
    t_sessions = [(d, si) for d in past_days for si in range(6) if (si + days.index(d)) % 6 == 5][:4]
    victims = [p for p in t_group["students"] if not student_info[p]["hostel"] and p not in taken][:7]
    taken.update(victims)
    for d, si in t_sessions:
        for v in victims:
            absent_days[v].add(d)
            special[(v, d)]["inflated"] = si
    b.label("A4", "proxy", f"{P['w']['Capturer']} marks 7 absent {P['w']['subjects']} present in {t_course['code']} roll call",
            [t_course["teacher"]], [d for d, _ in t_sessions], ["T1"])
    b.label("A4s", "proxy", f"{P['w']['Subjects']} falsely marked by {P['w']['capturer']} (no evidence)", victims, [d for d, _ in t_sessions], ["T1", "C1"])

    # A9 overlap
    for p in pick(4):
        d = R.choice(past_days)
        special[(p, d)]["overlap"] = True
        present_days[p].add(d)
        b.label("A9", "proxy", f"{student_info[p]['name']} marked in two overlapping sessions", [p], [d], ["C3"])

    # A10 mark and leave
    for p in pick(5):
        d = R.choice(past_days)
        special[(p, d)]["mark_leave"] = True
        present_days[p].add(d)
        b.label("A10", "proxy", f"{student_info[p]['name']} marked, then left campus mid-session", [p], [d], ["C6"])

    # A14 behaviour shift: weak attendance, then 100% with no physical evidence
    shift_split = day_at(10)
    a14 = pick(4)
    for p in a14:
        student_info[p]["rate"] = 0.4
        dd = [d for d in past_days if d >= shift_split]
        for d in dd:
            absent_days[p].add(d)
            special[(p, d)]["ghost"] = True
        b.label("A14", "proxy", f"{student_info[p]['name']}: attendance jumps to 100% with no gate/network evidence",
                [p], dd, ["ML1", "C1"])

    # A11 retroactive CSV edit
    a11 = pick(5)
    a11_day = day_at(6)
    for p in a11:
        absent_days[p].add(a11_day)
    b.label("A11", "proxy", "ERP import 3 days later flips 5 absences to present", a11, [a11_day], ["I1"])

    # ---------------- legit look-alikes
    outage_day = day_at(8)
    b.label("L3", "legit", f"{P['gates'][1]} down 08:15–09:45 — {P['w']['subjects']} who used it have no entry", [], [outage_day], ["C1"])
    hostel = [p for p in all_students if student_info[p]["hostel"]]
    b.label("L4", "legit", f"{P['w']['housing']} never have gate scans", hostel, [], ["C1"])
    b.label("L1", "legit", f"{P['w']['Capturer']}s doing roll call on their own laptop", [t for d in teachers.values() for t, _ in d],
            [], ["P2"])

    med = pick(8)
    for p in med:
        d0 = R.choice(past_days[:-3])
        span = [d for d in past_days if d0 <= d <= d0 + timedelta(days=3)]
        for d in span:
            absent_days[p].add(d)
        b.exceptions.append(dict(id=b.nid("exc"), tenant_id=TENANT, person_id=p, type="medical",
                                 start_ts=at_local(span[0], 0), end_ts=at_local(span[-1], 23, 59), status="approved",
                                 note="Medical certificate submitted", requested_by=None, approved_by="seed",
                                 created_at=at_local(span[0], 8)))
    b.label("L5m", "legit", "Approved medical leave (absences excused)", med, [], ["ML1"])
    od = pick(4)
    for p in od:
        d = R.choice(past_days)
        absent_days[p].add(d)
        special[(p, d)]["od_remote"] = True
        b.exceptions.append(dict(id=b.nid("exc"), tenant_id=TENANT, person_id=p, type="od",
                                 start_ts=at_local(d, 0), end_ts=at_local(d, 23, 59), status="approved",
                                 note=P["w"]["od_text"], requested_by=None, approved_by="seed",
                                 created_at=at_local(d, 7)))
        b.label("L5o", "legit", f"{student_info[p]['name']} {P['w']['od']}, checked in remotely", [p], [d], ["C4", "C1"])
    late = pick(3)
    for p in late:
        d = R.choice(past_days)
        present_days[p].add(d)
        special[(p, d)]["late_permitted"] = True
        s0, _ = sess[(student_info[p]["group"], d, 5)]
        b.exceptions.append(dict(id=b.nid("exc"), tenant_id=TENANT, person_id=p, type="late_permitted",
                                 start_ts=s0["start_ts"], end_ts=s0["end_ts"] + timedelta(minutes=30), status="approved",
                                 note=P["w"]["late_text"], requested_by=None, approved_by="seed",
                                 created_at=s0["start_ts"]))
        b.label("L11", "legit", f"{student_info[p]['name']} marked late with permission", [p], [d], ["P5"])
    phones = pick(10)
    for p in phones:
        d = R.choice(past_days[2:-2])
        newfp = f"dev-{P['idp']}{R.getrandbits(48):012x}"
        for bd in b.bindings:
            if bd["person_id"] == p:
                bd["unbound_at"] = at_local(d, 7)
        b.bindings.append(dict(id=b.nid("bnd"), person_id=p, device_fp=newfp, bound_at=at_local(d, 7),
                               unbound_at=None, reason="rebind"))
        b.devices.append(dict(fingerprint=newfp, tenant_id=TENANT, kind="subject_phone",
                              owner_person_id=p, user_agent="Android", last_seen=None))
        student_info[p]["new_device"] = (d, newfp)
    b.label("L9", "legit", f"{P['w']['Subjects']} who changed phones mid-month", phones, [], ["DB1", "P2"])
    friends = [p for g in groups for c in g["clusters"] for p in c if p not in taken]
    b.label("L7", "legit", "Friend clusters who always arrive and sit together", friends, [], ["B1", "P2"])

    # room changes
    rc = []
    for k in range(2):
        d = day_at(4 + k * 7)
        s0, _ = sess[(groups[k]["id"], d, 2)]
        old = s0["room_id"]
        new = ROOM("C106") if not old.startswith(ROOM("C")) else ROOM("A106")
        s0["room_id"] = new
        b.changes.append(dict(id=b.nid("chg"), session_id=s0["id"], type="room", payload={"old": old, "new": new,
                              "note": "Projector not working"}, by_user=None, at=s0["start_ts"] - timedelta(minutes=30)))
        rc.append(d)
    b.label("L6", "legit", "Two sessions moved to another building at short notice", [], rc, ["C2"])

    # ---------------------------------------------------------------- simulate days
    def device_of(p, d):
        nd = student_info[p].get("new_device")
        return nd[1] if nd and d >= nd[0] else student_info[p]["device"]

    def qr_mark(p, s, ts, device=None, on_campus=None, geo=None, code_age=None, d=None):
        on_campus = R.random() < 0.75 if on_campus is None else on_campus
        if geo is None and R.random() < 0.45:
            la, ln = ll(R.uniform(-150, 150), R.uniform(-150, 150))
            geo = {"lat": la, "lng": ln, "accuracy": R.uniform(12, 60)}
        return b.ev(p, s["id"], ts, "qr", device or device_of(p, d), campus_ip() if on_campus else mobile_ip(),
                    geo or None, code_age)

    for di, d in enumerate(days):
        cutoff_outage = (at_local(d, 8, 15), at_local(d, 9, 45)) if d == outage_day else None
        for g in groups:
            # cluster-level skip decision (friends skip together)
            cluster_skip = {tuple(c): R.random() < 0.10 for c in g["clusters"]}
            present_today = {}
            for p in g["students"]:
                info = student_info[p]
                if d in absent_days[p]:
                    present_today[p] = False
                elif d in present_days[p]:
                    present_today[p] = True
                else:
                    c = cluster_of.get(p)
                    if c and cluster_skip[tuple(c)] and R.random() < 0.75:
                        present_today[p] = False
                    else:
                        present_today[p] = R.random() < info["rate"]
            arrival = {}
            for p, here in present_today.items():
                info = student_info[p]
                if not here:
                    continue
                c = cluster_of.get(p)
                base = at_local(d, 8, 30) + timedelta(minutes=R.gauss(0, 9))
                arrival[p] = base
                if info["hostel"]:
                    continue
                gate = info["gate"]
                ts_in = base
                if cutoff_outage and gate == GATE("north") and cutoff_outage[0] <= ts_in <= cutoff_outage[1]:
                    pass  # gate down: scan lost
                elif R.random() < 0.975:
                    b.entry(p, info["card"], gate, ts_in)
                if R.random() < 0.8 and not special.get((p, d), {}).get("mark_leave"):
                    b.entry(p, info["card"], gate, at_local(d, 15, 35) + timedelta(minutes=R.uniform(0, 15)), "out")

            for si in range(6):
                s, c = sess[(g["id"], d, si)]
                if s["start_ts"] > b.t_now:
                    continue
                if c["manual"]:
                    # teacher roll call from own laptop
                    t0 = s["start_ts"] + timedelta(minutes=5)
                    k = 0
                    for p in g["students"]:
                        inflated = special.get((p, d), {}).get("inflated") == si
                        if (present_today[p] and R.random() > 0.03) or inflated:
                            b.ev(p, s["id"], t0 + timedelta(seconds=4 * k), "manual", f"cap-{c['teacher']}",
                                 captured_by=c["teacher_user"])
                            k += 1
                    continue
                # QR session: clusters mark together
                marks = {}
                order = g["students"][:]
                R.shuffle(order)
                for p in order:
                    if not present_today[p] or (R.random() < 0.04 and not special.get((p, d))):
                        continue
                    c = cluster_of.get(p)
                    leader = c[0] if c else p
                    if leader in marks and present_today.get(leader):
                        ts = marks[leader] + timedelta(seconds=R.uniform(5, 45))
                    else:
                        ts = s["start_ts"] + timedelta(minutes=max(-3, R.gauss(3, 3)))
                    if special.get((p, d), {}).get("late_permitted") and si == 5:
                        ts = s["end_ts"] + timedelta(minutes=8)
                    marks[p] = ts
                    qr_mark(p, s, ts, d=d)
                    sp = special.get((p, d), {})
                    if sp.get("card_far") and si == 1:
                        info = student_info[p]
                        b.entry(p, info["card"], GATE("sports"), ts + timedelta(seconds=R.randint(30, 90)))
                    if sp.get("mark_leave") and si == 2:
                        b.entry(p, student_info[p]["card"], student_info[p]["gate"],
                                s["start_ts"] + timedelta(minutes=22), "out")
                    if sp.get("overlap") and si == 3:
                        other = next(gg for gg in groups if gg["id"] != g["id"] and gg["dept"] == g["dept"])
                        so, _ = sess[(other["id"], d, 3)]
                        qr_mark(p, so, ts + timedelta(minutes=4), d=d)
                # mark-and-leave: absent after leaving
                # planted: shared device / buddy / relay / ghost
                for p in g["students"]:
                    sp = special.get((p, d), {})
                    if sp.get("mark_leave") and si > 2:
                        pass
                    if "shared_by" in sp:
                        owner = sp["shared_by"]
                        if owner in marks and si in (0, 1, 3, 4):
                            b.ev(p, s["id"], marks[owner] + timedelta(seconds=R.uniform(8, 25)), "qr",
                                 device_of(owner, d), campus_ip(), None, round(R.uniform(3, 18), 1))
                    if "buddy" in sp:
                        bb = sp["buddy"]
                        if bb in marks:
                            qr_mark(p, s, marks[bb] + timedelta(seconds=R.uniform(10, 50)), on_campus=True, d=d)
                    if sp.get("relay") and si in (0, 1, 3):
                        ts = s["start_ts"] + timedelta(minutes=R.uniform(4, 15))
                        geo = None
                        if R.random() < 0.6:
                            la, ln = ll(R.uniform(-18000, 18000), R.uniform(8000, 22000))
                            geo = {"lat": la, "lng": ln, "accuracy": R.uniform(15, 50)}
                        if R.random() < 0.5:
                            b.ev(p, s["id"], ts - timedelta(seconds=40), "qr", device_of(p, d), mobile_ip(), geo,
                                 round(R.uniform(42, 60), 1), accepted=False, reject="expired")
                            b.ev(p, s["id"], ts - timedelta(seconds=25), "qr", device_of(p, d), mobile_ip(), geo,
                                 round(R.uniform(41, 55), 1), accepted=False, reject="expired")
                        qr_mark(p, s, ts, on_campus=False, geo=geo, code_age=round(R.uniform(26, 39), 1), d=d)
                    if sp.get("ghost"):
                        ts = s["start_ts"] + timedelta(minutes=R.uniform(2, 12))
                        qr_mark(p, s, ts, on_campus=False, geo={}, code_age=round(R.uniform(5, 30), 1), d=d)
                    if sp.get("od_remote") and si in (0, 2):
                        la, ln = ll(R.uniform(9000, 14000), R.uniform(9000, 14000))
                        b.ev(p, s["id"], s["start_ts"] + timedelta(minutes=R.uniform(1, 6)), "portal", device_of(p, d),
                             mobile_ip(), {"lat": la, "lng": ln, "accuracy": 25})
            # card only (C5): card scanned, owner attends nothing
            for p in g["students"]:
                if special.get((p, d), {}).get("card_only"):
                    b.entry(p, student_info[p]["card"], GATE("main"), at_local(d, 8, R.randint(25, 50)))

    # mark-and-leave: drop the person's marks after leaving (sessions 3..5)
    leave = {(p, d) for (p, d), sp in special.items() if sp.get("mark_leave")}
    if leave:
        sess_day = {s["id"]: (local_date(s["start_ts"]), s["start_ts"]) for s in b.sessions}
        b.events = [e for e in b.events if not (
            (e["person_id"], sess_day.get(e["session_id"], (None,))[0]) in leave
            and sess_day[e["session_id"]][1].astimezone().hour * 60 >= 0
            and e["ts"] > at_local(sess_day[e["session_id"]][0], 12, 0))]

    # A11: ERP import 3 days late
    bid = f"bat_{P['idp']}seed_erp"
    b.batches.append(dict(id=bid, tenant_id=TENANT, source="csv", filename="erp_correction_week2.csv",
                          rows_total=len(a11) * 2, rows_ok=len(a11) * 2, rows_err=0, rows_dup=0, status="done",
                          created_by=None, created_at=at_local(a11_day, 18) + timedelta(days=3)))
    for p in a11:
        g = student_info[p]["group"]
        for si in (0, 1):
            s, _ = sess[(g, a11_day, si)]
            b.ev(p, s["id"], s["start_ts"] + timedelta(minutes=2), "csv", None,
                 received_at=s["end_ts"] + timedelta(days=3, hours=4), batch_id=bid)

    # data quality: revoked card still being used
    rv = R.choice(day_scholars)
    b.cards.append(dict(id=b.nid("crd"), card_id=f"{P['idp'].upper()}CARD-LOST-0001", person_id=rv, valid_from=start_bind,
                        valid_to=at_local(day_at(5), 9), revoked_reason="reported lost"))
    b.errors.append(dict(tenant_id=TENANT, batch_id=None, source="rfid",
                         raw={"card_id": f"{P['idp'].upper()}CARD-LOST-0001", "gate_id": GATE("main")},
                         error="Card not assigned / revoked", at=at_local(day_at(9), 8, 41)))
    return b


def reset_db(db):
    tables = ["passkey_credential", "calendar_event", "seed_label", "audit_log", "suppression", "flag", "flag_case", "attendance_record", "attendance_event",
              "entry_log", "leave_exception", "session_change", "qr_session", "device_binding", "device",
              "card_assignment", "enrollment", "session", "course", "room", "gate", "ingest_error", "ingest_batch",
              "app_user", "person", "tenant"]
    db.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))
    db.commit()


def _insert(db, b):
    for model, rows in [(Room, b.rooms), (Gate, b.gates), (Person, b.persons), (User, b.users),
                        (Course, b.courses), (Enrollment, b.enrollments), (Session, b.sessions),
                        (SessionChange, b.changes), (CardAssignment, b.cards), (Device, b.devices),
                        (DeviceBinding, b.bindings), (LeaveException, b.exceptions), (IngestBatch, b.batches),
                        (AttendanceEvent, b.events), (EntryLog, b.entries), (IngestError, b.errors),
                        (SeedLabel, b.labels)]:
        for i in range(0, len(rows), 5000):
            db.execute(insert(model), rows[i:i + 5000])
    db.commit()


def main(reset: bool = True, detect: bool = True, profiles: tuple = ("education", "organization")):
    t0 = time.time()
    from backend.core.db import init_db
    init_db()
    db = SessionLocal()
    try:
        if reset:
            reset_db(db)
        built = []
        for name in profiles:
            use_profile(name)
            if db.get(Tenant, TENANT):
                raise SystemExit(f"{P['name']} ({TENANT}) is already in the database. Run with --yes to reload everything.")
            db.add(Tenant(id=TENANT, name=P["name"], mode=P["mode"], timezone=get_settings().tenant_timezone,
                          config={} if name == "education" else {"campus": P["campus"]}))
            db.flush()  # committed together with the data below, so a failed load leaves nothing behind
            b = build()
            print(f"[{name}] built in {time.time() - t0:.1f}s: {len(b.persons)} people, {len(b.sessions)} sessions, "
                  f"{len(b.events)} events, {len(b.entries)} gate scans, {len(b.labels)} labels")
            _insert(db, b)
            print(f"[{name}] inserted in {time.time() - t0:.1f}s")
            built.append((TENANT, b))
        if detect:
            from backend.detection import engine, ml
            for tenant, b in built:
                days = sorted({local_date(s["start_ts"]) for s in b.sessions})
                engine.evaluate_range(db, tenant, days[0], days[-1], log=lambda m: None)
                res = ml.run_nightly(db, tenant, days[0], days[-1])
                db.commit()
                print(f"[{tenant}] detection done in {time.time() - t0:.1f}s: {res}")
            from backend.detection import risk_model
            risk_model.train(db)
            print(f"risk model trained in {time.time() - t0:.1f}s")
            from sqlalchemy import update
            db.execute(update(AttendanceEvent).where(AttendanceEvent.processed_at.is_(None)).values(processed_at=now()))
            db.commit()
    finally:
        db.close()
    print(f"seed complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    if only and only not in PROFILES:
        sys.exit(f"--only must be one of: {', '.join(PROFILES)}")
    # The database is shared (Supabase): a reset erases everyone's data, so ask for --yes when data exists.
    # --only adds one dataset next to what is there and erases nothing.
    if not only and "--no-reset" not in sys.argv and "--yes" not in sys.argv:
        from sqlalchemy import inspect, text as _t
        from backend.core.db import engine
        if inspect(engine).has_table("person"):
            with engine.connect() as c:
                n = c.execute(_t("SELECT count(*) FROM person")).scalar()
            if n:
                sys.exit(f"The database already holds {n} people. Seeding ERASES ALL DATA in the shared database "
                         f"and loads fresh demo data.\nIf you really mean it, run again with --yes.")
    if "--days" in sys.argv:
        N_DAYS = max(5, int(sys.argv[sys.argv.index("--days") + 1]))
    main(reset=not only and "--no-reset" not in sys.argv, detect="--no-detect" not in sys.argv,
         profiles=(only,) if only else tuple(PROFILES))
