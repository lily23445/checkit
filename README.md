# CheckIt — AI-Based Smart Attendance Irregularity & Proxy Detection (PS18)

A monitoring and analytics layer that sits **above** any attendance capture (QR, register, RFID gates, biometric, ERP CSV, face).
It cross-references sources, flags irregularities with evidence, and leaves every decision to a human.
**Flags, not verdicts.** Full design: [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Run it (no Docker needed)

```powershell
.\start.ps1
```

On the first run this creates `.venv`, installs dependencies, seeds the demo month (~30 s), then serves:

- App: http://localhost:5173  (API on :8000, proxied under `/api`)
- Sign in from the role switcher (Admin, Dean, Dept admins, Teachers, any student). Every seeded account's password is `demo1234` (test value only).

Manual steps if you prefer:

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r backend\requirements.txt
$env:PYTHONPATH="."; .\.venv\Scripts\python -m seed.synthetic_data
.\.venv\Scripts\python -m uvicorn backend.main:app --port 8000
cd frontend; npm install; npx vite --host
```

The database is SQLite (`checkit.db`) by default. For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://…` in `.env` (or run `docker compose up`, which also starts Redis + Celery worker/beat when `PROCESSING_MODE=celery`).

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

| Area | Where |
|---|---|
| Source adapters (QR, portal, RFID, biometric, face, ERP CSV, OCR stub) | `backend/adapters`, `backend/services/capture.py` |
| Signed rotating QR + device binding | `backend/services/qr.py`, `capture.py` |
| 17 rules (point + contextual + capturer) with suppressions | `backend/detection/rules.py` |
| Robust Z-score baseline, buddy lift, Isolation Forest, Louvain rings | `backend/detection/ml.py` |
| Cases, noisy-OR confidence, late-data re-evaluation (annotate, never auto-close) | `backend/detection/engine.py` |
| Evidence-strength reconciliation per (person, session) | `backend/reconcile/attendance_record.py` |
| Hash-chained audit log | `backend/core/audit.py` |
| Synthetic month + planted ground truth | `seed/synthetic_data.py` |
| Checks | `tools/eval_report.py`, `tools/live_demo_test.py`, `tools/send_rfid.py` |

Measured on the seeded data: **37/39 planted proxy scenarios caught**, and 13 of 14 legitimate look-alikes produced no false alarm (one friend pair trips the buddy rule).
Core rules (shared device, impossible travel, overlap, teacher inflation, relay, buddy, geofence) have 83–100% precision.

## Roadmap (slides)
OCR register + Siamese signature verification · face add-on with liveness (consent-gated) · BLE proximity / mid-session re-scan · ERP/LMS connectors · multi-tenant SaaS · native app.

## Privacy defaults
No raw photos are stored, and register images are discarded. Face events require recorded consent, plus guardian consent for minors (DPDP Act 2023). UTC storage with tenant-timezone display. Reviewer actions are the only mutations to a flag's status, and every one is audit-logged.
