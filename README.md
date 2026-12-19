# CheckIt — AI-Based Smart Attendance Irregularity & Proxy Detection (PS18)

A monitoring and analytics layer that sits **above** any attendance capture (QR, register, RFID gates, biometric, ERP CSV, face).
It cross-references sources, flags irregularities with evidence, and leaves every decision to a human.
**Flags, not verdicts.** Full design: [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Live demo

**[checkit-api-k0t7.onrender.com](https://checkit-api-k0t7.onrender.com)** — sign in from the role switcher (no password needed in demo mode). Hosted on Render (API + frontend) with a Supabase database. The free tier sleeps after ~15 min idle, so the first request may take ~40 s to wake.

## Run it (no Docker needed)

```powershell
.\start.ps1
```

Before the first run, copy `.env.example` to `.env` and set `DATABASE_URL` to the team's Supabase connection string (Supabase → Connect → Session pooler). The first run creates `.venv` and installs dependencies, then serves:

- App: http://localhost:5173  (API on :8000, proxied under `/api`)
- Sign in from the role switcher (Admin, Dean, Dept admins, Teachers, any student). Every seeded account's password is `demo1234` (test value only).

Manual steps if you prefer:

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn backend.main:app --port 8000
cd frontend; npm install; npx vite --host
```

Data lives in a shared Supabase (PostgreSQL) database; there is no local database. To load a fresh demo month into an **empty** database, run `$env:PYTHONPATH="."; .\.venv\Scripts\python -m seed.synthetic_data`. On a database that already has data it refuses unless you add `--yes`, because it erases everything for the whole team.

## Demo data, step by step

[`demo-pack/`](demo-pack/README.md) has a ready college and company: roster, a full week's timetable, an attendance export and gate scans with planted proxies, a one-command loader (`demo-pack\load_demo.py college`), and the list of flags each should raise.

## Phones in the room

1. Put the laptop and phones on the same Wi-Fi, then open `http://<laptop-LAN-IP>:5173`. Or use an HTTPS tunnel (e.g. `cloudflared tunnel --url http://localhost:5173`); HTTPS enables in-app camera and GPS.
2. **Setup → Public URL for QR codes**: set it to that address so the projected QR opens on phones.
3. **Setup → Trust the network I'm on** (open Setup from a device on the venue Wi-Fi) and **Use this device's location as campus**.
4. The teacher opens **Capture → QR**. Students scan with the phone camera, sign in once, and the check-in completes automatically.

## Demo script (6 min)

1. **Problem (30 s)**: proxies, forged registers, nobody cross-checks.
2. **Dashboard (30 s)**: attendance %, *evidence strength* (how many independent sources back each mark), auto-suppressed legit cases.
3. **Live class (2 min)**: the teacher projects the rotating QR (20 s codes, server-signed).
   - Phone A checks in ✓. Log out, log in as a friend **on the same phone** → rejected and recorded → a **high "one device marked several people" case appears in the queue within seconds**.
   - Forward a screenshot to a phone on mobile data, wait 30 s → *expired / off-campus* signals.
4. **Review (2 min)**: Review queue → a case's **evidence timeline** (e.g. impossible travel: class at 10:02, ID card at the Sports gate 1.2 km away at 10:03). Confirm one, dismiss one with a reason. Show **Auto-suppressed** (gate down, hostel gate not wired, OD, teacher roll call). Show the T1 case (teacher marks 7 absent students present) routed to the **Dean**, not the teacher's own department.
5. **Patterns (1 min)**: Buddy pairs (lift: together only when one has no gate entry), baseline-shift (ML1), Isolation Forest session anomalies (ML2).
6. **Accuracy (30 s)**: planted-scenario recall, per-rule precision, and the legit look-alikes that stayed quiet. Audit log: hash-chained, "Chain intact".

## What's inside

| Area                                                                             | Where                                                                             |
| -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| Source adapters (QR, portal, RFID, biometric, face, ERP CSV, OCR stub)           | `backend/adapters`, `backend/services/capture.py`                             |
| Signed rotating QR + device binding                                              | `backend/services/qr.py`, `capture.py`                                        |
| 17 rules (point + contextual + capturer) with suppressions                       | `backend/detection/rules.py`                                                    |
| Robust Z-score baseline, buddy lift, Isolation Forest, Louvain rings             | `backend/detection/ml.py`                                                       |
| Cases, noisy-OR confidence, late-data re-evaluation (annotate, never auto-close) | `backend/detection/engine.py`                                                   |
| Evidence-strength reconciliation per (person, session)                           | `backend/reconcile/attendance_record.py`                                        |
| Hash-chained audit log                                                           | `backend/core/audit.py`                                                         |
| Synthetic month + planted ground truth                                           | `seed/synthetic_data.py`                                                        |
| Checks                                                                           | `tools/eval_report.py`, `tools/live_demo_test.py`, `tools/send_rfid.py`     |
| Student attendance planner (classes to attend / can miss, what-if slider)        | `backend/services/planner.py`, `AttendancePlanner.jsx` (My attendance)        |
| Monthly wrap-up email to HOD / HR (+ defaulter CSV), daily reviewer digest       | `backend/services/monthly_report.py`, `digest.py`, `scheduler.py` (Reports) |
| Event calendar: strike / rain / festival days excuse absences                    | `CalendarEvent`, `/api/calendar` (Leave & on-duty)                            |
| System alarms (rule spikes, attendance collapse) + what-if threshold preview     | `backend/services/health.py` (Overview, Settings)                               |
| Evidence pack export (summary, events, audit trail, SHA-256 manifest)            | `backend/services/evidence_pack.py` (case → Evidence pack)                     |
| Duplicate and ghost identity check                                               | `backend/services/identity.py` (Settings)                                       |
| Late and left-early tracking (gate exit during class)                            | `attendance_record.py` (`left_early` signal)                                  |
| Unit tests + merge check                                                         | `tests/`, `.\scripts\check.ps1`, `.github/workflows/ci.yml`, `MERGING.md` |

Measured on the seeded data: **37/39 planted proxy scenarios caught**, and 13 of 14 legitimate look-alikes produced no false alarm (one friend pair trips the buddy rule).
Core rules (shared device, impossible travel, overlap, teacher inflation, relay, buddy, geofence) have 83–100% precision.

## Trained model and register OCR

**Case-risk model** (`backend/detection/risk_model.py`): a gradient-boosted classifier trained on every case.

- **Features:** which signals fired and how strongly, number of people, the person's flag history and attendance rate, the share of weak evidence that day, gate entries and hostel status.
- **Labels:** the planted ground truth, plus every reviewer decision (confirm = proxy, dismiss = fine). Reviewer decisions get 3× weight, so the model adapts to each institution.
- **Evaluation:** tested on people it never saw during training, against the rules alone. On the demo data it reaches 0.999 average precision versus 0.60–0.78 for the rules alone.
- **Why it beats the rules:** it separates the 81 "no gate entry" cases that are real proxies from the 81 that are students who walked in behind someone, which rules alone cannot do.
- **Caveat:** these scores are optimistic. Synthetic proxies are cleaner than real ones, and real numbers will come from reviewer decisions.
- **In the app:** it orders the review queue (`ml_score`) and explains each score (`ml_explanation`). It never changes attendance or closes a case.
- **Retraining:** run `POST /api/ml/train` (Admin or Dean); `GET /api/ml/status` shows the metrics. The seed script trains it automatically.

**Register OCR** (`backend/adapters/ocr_register.py`) uses Windows' built-in OCR engine, so it needs no download or cloud call. RapidOCR is used instead if it's installed.

1. The teacher uploads a photo with `POST /api/capture/register/upload?session_id=…`.
2. Table rows are rebuilt from the word positions.
3. Each row is matched to an enrolled student by roll number, with OCR mistakes repaired (O→0, I→1 and similar), or by name.
4. The mark is read as P or A. If it can't be read, the ink in the cell is measured and the row is shown as "unclear" for the teacher to decide.
5. It never guesses "present".
6. The teacher reviews the preview and confirms with `POST /api/capture/register/confirm`. Confirmed rows become `ocr` events, and a weak match raises the low-identity-confidence signal.
7. The photo is deleted as soon as it has been read.

On `templates/sample_register.png` (40 students: 32 P, 7 A, one row missing, one roll number written `0O4`):

- every roll number was matched, including `0O4`
- all 32 P marks were read correctly, and nobody was wrongly marked present
- all 7 A marks were flagged for the teacher to check
- the missing row was reported
- it took 1.3 s

Run `python tools/test_ml_ocr.py http://127.0.0.1:8000 <session_id>` to check both features end to end.

## Roadmap (slides)

Handwriting model for register marks + Siamese signature verification · face add-on with liveness (consent-gated) · BLE proximity / mid-session re-scan · ERP/LMS connectors · multi-tenant SaaS · native app.

## Privacy defaults

No raw photos are stored, and register images are discarded. Face events require recorded consent, plus guardian consent for minors (DPDP Act 2023). UTC storage with tenant-timezone display. Reviewer actions are the only mutations to a flag's status, and every one is audit-logged.
