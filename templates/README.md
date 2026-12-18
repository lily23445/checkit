# Import templates

Upload these in order from **Settings & sources** (sign in as Administrator). Use UTF-8, keep the header row exactly as shown, one row per line.

| # | File | Who/what it creates | Required columns | Optional columns |
|---|---|---|---|---|
| 1 | `1_roster.csv` | People + their logins + ID cards | `person_id`, `name` | `department`, `role` (`student` / `employee` / `teacher`, default `student`), `group_id` (division / team), `residence` (`day` / `hostel`), `card_id` (RFID card number), `email` |
| 2 | `2_timetable.csv` | Courses, sessions, who takes attendance, who is enrolled | `course_code`, `room`, `start`, `end` | `session_id` (your own ID; auto-made if blank), `kind` (`class` / `lab` / `shift`), `course_name`, `capturer_id` (a teacher's `person_id`), `enrolled_person_ids` (space-separated `person_id`s) |
| 3 | `3_attendance_export.csv` | Attendance already taken elsewhere (ERP, register typed up) | `roll_no`, `timestamp` | `session_id`, `status` (`present`, `p`, `1`, `yes`, `late` count as present; anything else is skipped) |

Rules that trip people up:
- **Roster before timetable.** The timetable looks up teachers and students by `person_id`, so they must already exist.
- **Times:** `start`/`end` are local time `YYYY-MM-DDTHH:MM:SS`. Export timestamps should carry the offset, e.g. `+05:30`.
- **Rooms must match** an existing room name exactly (e.g. `A-101`), or the session is saved with no room and location checks are skipped for it.
- **Re-uploading is safe.** People are matched on `person_id`, sessions on `session_id`, and identical attendance rows are ignored.
- **Column names differ in your ERP?** File 3 is shown as a preview first and lets you map your column names onto these.
- New logins get the demo password (`demo1234`); a missing email becomes `<person_id>@demo.local`.

Not CSV (set in the app instead): campus location and trusted Wi-Fi (Settings), leave / on-duty (Leave & on-duty page), live gate scans (signed webhook, see `tools/send_rfid.py`).

`sample_register.png` is a demo photo for **Take attendance → Register photo**. It covers 40 students of EXTC303-B with 7 absent, one row missing and one roll number written with a letter O. Regenerate it for any class with `tools/make_sample_register.ps1`.

For a full demo dataset (30 people, a week's timetable, gate scans, planted irregularities) see [`../demo-pack/`](../demo-pack/README.md).
