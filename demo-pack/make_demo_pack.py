"""Write the demo pack: a college (education) and a company (organization), each with
roster, timetable, an attendance export and gate scans, with irregularities planted on purpose.

    python demo-pack/make_demo_pack.py              # dates built around today
    python demo-pack/make_demo_pack.py 2026-12-19   # dates built around a chosen "demo day"

Dates are relative to the demo day so the files always fit:
  - history day  = the day before the demo day: classes/shifts with attendance + gate scans (flags come from here)
  - demo day     = hourly classes/shifts 08:00-20:00, so one is always running for the live QR check-in
  - next week    = a normal Monday-Friday timetable

Upload the history-day attendance within 24 h of that day, or rule I1 ("changed long after the fact") flags
every row. Just re-run this script on the day of the demo. Needs only the Python standard library.
"""
import csv
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent
IST = "+05:30"

FIRST = ["Aarav", "Diya", "Kabir", "Ananya", "Ishaan", "Saanvi", "Rohan", "Kiara", "Vihaan", "Myra", "Arnav", "Tara",
         "Dhruv", "Avni", "Yuvraj", "Ira", "Reyansh", "Navya", "Atharv", "Pari", "Shaurya", "Aanya", "Krish", "Siya",
         "Advait", "Riya", "Vivaan", "Anika", "Rudra", "Mahi"]
LAST = ["Kulkarni", "Patil", "Iyer", "Shah", "Deshpande", "Nair", "Joshi", "Rao", "Menon", "Gupta", "Bhat", "Sawant",
        "Chavan", "Reddy", "Kapoor", "Pillai", "Shetty", "Mishra", "Pawar", "Khan", "Gokhale", "Naik", "Verma",
        "Agarwal", "Desai", "Kamath", "Jadhav", "Thakur", "Bhosale", "Fernandes"]

PROFILES = {
    "college": dict(
        dept="CS", group="CS-FE-A", name_shift=0, id_prefix="2026CSA", card_prefix="FE-CARD-", domain="demo.local",
        person_role="student", staff_role="teacher", staff_prefix="T-FE-", staff_title="Prof. ",
        kind=("class", "lab"), sid_prefix="FEA",
        gates=dict(main="gate_main", second="gate_north", far="gate_sports"),
        hostel_ids={4, 11, 19, 26},
        staff=[("Sunita Bapat", "FE101", "Engineering Mathematics I"), ("Nikhil Gadgil", "FE102", "Engineering Physics"),
               ("Farah Siddiqui", "FE103", "Programming in C"), ("Ajay Lele", "FE104", "Basic Electrical Engineering")],
        lab=("FE105", "C Programming Lab"), tutorial=("FE106", "Maths Tutorial (remedial)"),
        rooms=["A-101", "A-102", "A-103", "A-104"], lab_room="B-101", tut_room="C-101",
        word=dict(people="students", person="student", staff="teacher", session="class", live="Live class"),
    ),
    "company": dict(
        dept="OPS", group="OPS-EAST-A", name_shift=11, id_prefix="NW26E", card_prefix="NW-CARD-", domain="northwind.local",
        person_role="employee", staff_role="staff", staff_prefix="SUP-E-", staff_title="",
        kind=("shift", "shift"), sid_prefix="NWE",
        gates=dict(main="gate_omain", second="gate_onorth", far="gate_osports"),
        hostel_ids={4, 19},
        staff=[("Rakesh Menon", "OPE101", "Loading bay"), ("Priya Natarajan", "OPE102", "Dispatch desk"),
               ("Imran Shaikh", "OPE103", "Inventory audit"), ("Deepa Hegde", "OPE104", "Cold storage")],
        lab=("OPE105", "Safety drill"), tutorial=("OPE106", "Forklift certification"),
        rooms=["A-101", "A-102", "A-103", "A-104"], lab_room="B-101", tut_room="C-101",
        word=dict(people="employees", person="employee", staff="supervisor", session="shift", live="Live shift"),
    ),
}
N = 30  # people per profile


def iso(d: date, h: int, m: int = 0) -> str:
    return datetime(d.year, d.month, d.day, h, m).isoformat(timespec="seconds")


def stamp(d: date, h: int, m: int = 0) -> str:
    return iso(d, h, m) + IST


def write(path: Path, header: list[str], rows: list[list]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build(name: str, P: dict, demo_day: date) -> list[str]:
    hist = demo_day - timedelta(days=1)
    people = [f"{P['id_prefix']}{i:02d}" for i in range(1, N + 1)]
    k0 = P["name_shift"]
    names = {pid: f"{FIRST[(i + k0) % N]} {LAST[(i * 7 + k0) % N]}" for i, pid in enumerate(people)}
    card = {pid: f"{P['card_prefix']}{i:03d}" for i, pid in enumerate(people, start=1)}
    staff = [f"{P['staff_prefix']}{i:02d}" for i in range(1, len(P["staff"]) + 1)]
    everyone = " ".join(people)

    # ---------------------------------------------------------------- 1. roster
    roster = []
    for i, (sname, _, _) in enumerate(P["staff"]):
        roster.append([staff[i], P["staff_title"] + sname, P["dept"], P["staff_role"], "", "", "",
                       f"{sname.lower().replace(' ', '.')}@{P['domain']}"])
    for i, pid in enumerate(people, start=1):
        roster.append([pid, names[pid], P["dept"], P["person_role"], P["group"],
                       "hostel" if i in P["hostel_ids"] else "day", card[pid], f"{pid.lower()}@{P['domain']}"])
    write(OUT / name / "1_roster.csv",
          ["person_id", "name", "department", "role", "group_id", "residence", "card_id", "email"], roster)

    # ---------------------------------------------------------------- 2. timetable
    tt = []

    def session(sid, kind, code, cname, room, d, h1, m1, h2, m2, cap, enrolled):
        tt.append([sid, kind, code, cname, room, iso(d, h1, m1), iso(d, h2, m2), cap, enrolled])
        return sid

    # history day: four lectures/shifts + a lab, and a tutorial that overlaps the lab (for "in two places at once")
    H = {}
    slots = [(9, 0, 10, 0), (10, 0, 11, 0), (11, 0, 12, 0), (12, 0, 13, 0)]
    for k, ((h1, m1, h2, m2), (_, code, cname)) in enumerate(zip(slots, P["staff"])):
        H[k] = session(f"{P['sid_prefix']}-{hist:%Y%m%d}-{h1:02d}{m1:02d}", P["kind"][0], f"{code}-A", cname,
                       P["rooms"][k], hist, h1, m1, h2, m2, staff[k], everyone)
    H["lab"] = session(f"{P['sid_prefix']}-{hist:%Y%m%d}-1400", P["kind"][1], f"{P['lab'][0]}-A", P["lab"][1],
                       P["lab_room"], hist, 14, 0, 16, 0, staff[2], everyone)
    H["tut"] = session(f"{P['sid_prefix']}-{hist:%Y%m%d}-1430T", P["kind"][0], f"{P['tutorial'][0]}-A",
                       P["tutorial"][1], P["tut_room"], hist, 14, 30, 15, 30, staff[0], f"{people[7]} {people[8]}")

    # demo day: one session every hour 08:00-20:00 so a live one is always on
    for h in range(8, 20):
        k = h % len(P["staff"])
        session(f"{P['sid_prefix']}-{demo_day:%Y%m%d}-{h:02d}00", P["kind"][0], f"{P['staff'][k][1]}-A",
                P["staff"][k][2], P["rooms"][k], demo_day, h, 0, h + 1, 0, staff[k], everyone)

    # next week Monday-Friday: four lectures + an afternoon lab
    monday = demo_day + timedelta(days=(7 - demo_day.weekday()) % 7 or 7)
    for dd in range(5):
        d = monday + timedelta(days=dd)
        for k, (h1, m1, h2, m2) in enumerate(slots):
            k2 = (k + dd) % len(P["staff"])
            session(f"{P['sid_prefix']}-{d:%Y%m%d}-{h1:02d}{m1:02d}", P["kind"][0], f"{P['staff'][k2][1]}-A",
                    P["staff"][k2][2], P["rooms"][k2], d, h1, m1, h2, m2, staff[k2], everyone)
        session(f"{P['sid_prefix']}-{d:%Y%m%d}-1400", P["kind"][1], f"{P['lab'][0]}-A", P["lab"][1],
                P["lab_room"], d, 14, 0, 16, 0, staff[2], everyone)
    write(OUT / name / "2_timetable.csv",
          ["session_id", "kind", "course_code", "course_name", "room", "start", "end", "capturer_id",
           "enrolled_person_ids"], tt)

    # ---------------------------------------------------------------- planted scenarios (history day)
    p = lambda n: people[n - 1]  # noqa: E731  1-based, matches the roster order
    skipped_today = {p(n) for n in (21, 22, 23, 24, 25, 27)}  # absent all day; the teacher marks them present in slot 3
    card_lender = p(29)       # card enters campus, attends nothing (C5) - someone else carried the card
    absent = {p(30), card_lender}
    leaver = p(13)            # marked in slot 2, exits via gate 25 min into it (C6)
    traveller = p(16)         # marked in slot 3 at 11:04, card used at the far gate at 11:08 (C2)
    two_places = p(8)         # marked in the lab and the overlapping tutorial (C3)
    hostel = [p(n) for n in sorted(P["hostel_ids"])]  # no gate scans: hostel gate is not wired (C1 suppressed)

    # ---------------------------------------------------------------- 3. attendance export
    att = []
    present_day = [x for x in people if x not in skipped_today | absent]
    gone = {leaver}  # left campus during slot 2: absent for the rest of the day
    for k in range(4):
        for j, x in enumerate(present_day):
            if k >= 2 and x in gone:
                continue
            att.append([x, H[k], "present", stamp(hist, 9 + k, 2 + j % 6)])
        for x in absent | (skipped_today if k != 2 else set()) | (gone if k >= 2 else set()):
            att.append([x, H[k], "absent", stamp(hist, 9 + k, 0)])
        if k == 2:  # inflated: six people who never came are marked present by the slot-3 staff member
            for j, x in enumerate(sorted(skipped_today)):
                att.append([x, H[k], "P", stamp(hist, 11, 10 + j)])
    for j, x in enumerate(present_day):
        att.append([x, H["lab"], "absent" if x in gone else "present", stamp(hist, 14, 3 + j % 6)])
    att.append([two_places, H["tut"], "present", stamp(hist, 14, 35)])
    att.append([p(9), H["tut"], "absent", stamp(hist, 14, 30)])
    write(OUT / name / "3_attendance_export.csv", ["roll_no", "session_id", "status", "timestamp"], att)

    # ---------------------------------------------------------------- 4. gate scans
    G = P["gates"]
    scans = []
    for j, x in enumerate(present_day):
        if x in hostel:
            continue
        gate = G["main"] if j % 2 == 0 else G["second"]  # both gates busy, so neither looks "down"
        scans.append([card[x], gate, "in", stamp(hist, 8, 15 + j % 40)])
        if x == leaver:
            scans.append([card[x], G["main"], "out", stamp(hist, 10, 25)])
        elif x == traveller:
            scans.append([card[x], G["far"], "in", stamp(hist, 11, 8)])
            scans.append([card[x], G["far"], "out", stamp(hist, 16, 20)])
        else:
            scans.append([card[x], gate, "out", stamp(hist, 16, 10 + j % 20)])
    scans.append([card[card_lender], G["second"], "in", stamp(hist, 8, 50)])
    scans.append([card[card_lender], G["second"], "out", stamp(hist, 16, 40)])
    write(OUT / name / "4_gate_scans.csv", ["card_id", "gate_id", "direction", "timestamp"], scans)

    w = P["word"]
    return [
        f"### {name.title()} — history day {hist:%a %d %b %Y}",
        "",
        "| Who | What we planted | Expected in the review queue |",
        "|---|---|---|",
        f"| {P['staff_title']}{P['staff'][2][0]} ({staff[2]}) | marked 6 {w['people']} present in {P['staff'][2][2]} (11:00) "
        f"who never came: {', '.join(names[x] for x in sorted(skipped_today))} | **T1 Marked far above evidence** (high, routed to oversight) + "
        f"**C1 No gate entry that day** (low) for each of the 6 |",
        f"| {names[traveller]} ({traveller}) | marked in {P['staff'][2][2]} just after 11:00, card used at the far gate at 11:08 | **C2 Impossible travel** (high) |",
        f"| {names[two_places]} ({two_places}) | marked in {P['lab'][1]} and the overlapping {P['tutorial'][1]} | **C3 In two places at once** (high) |",
        f"| {names[leaver]} ({leaver}) | marked in {P['staff'][1][2]}, card exits at 10:25, mid-{w['session']}, and never comes back | **C6 Left during the session** (med) |",
        (f"| {names[card_lender]} ({card_lender}) | card enters at 08:50, attends nothing | **C5 On site but attended nothing** (low) |"
         if name == "college" else
         f"| {names[card_lender]} ({card_lender}) | card punches in and out, attends nothing | no flag: C5 is for students; shows on the person's timeline |"),
        f"| {', '.join(names[x] for x in hostel)} | present, no gate scans; they live in {'the hostel' if name == 'college' else 'staff housing'} | "
        f"**no flag**: auto-suppressed because that gate is not wired (see the *Auto-cleared* tab) |",
        "",
    ]


def main():
    demo_day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    notes = [f"<!-- generated by make_demo_pack.py for demo day {demo_day} -->", ""]
    for name, P in PROFILES.items():
        notes += build(name, P, demo_day)
    (OUT / "EXPECTED_FLAGS.md").write_text("\n".join(notes), encoding="utf-8")
    print(f"Demo pack written to {OUT} for demo day {demo_day:%a %d %b %Y}.")


if __name__ == "__main__":
    main()
