# Demo pack: files, timetables and a step-by-step run-through

Two ready-made institutions, each with **30 people, 4 staff, a full timetable, an attendance export and gate scans**. Some irregularities are planted on purpose, so the review queue fills with flags you can explain.

| Folder | Institution (already in the shared database) | Group added by this pack |
|---|---|---|
| `college/` | Demo Institute of Technology (education) | First-year CS, division **CS-FE-A**: students `2026CSA01`–`2026CSA30`, teachers `T-FE-01`–`T-FE-04` |
| `company/` | Northwind Logistics (organization) | Operations East team **OPS-EAST-A**: employees `NW26E01`–`NW26E30`, supervisors `SUP-E-01`–`SUP-E-04` |

## The files

Each folder has the same four files. Upload them in this order.

| # | File | What it holds | Rows |
|---|---|---|---|
| 1 | `1_roster.csv` | People: 4 staff and 30 students/employees, with login emails, RFID card numbers, and day/hostel status | 34 |
| 2 | `2_timetable.csv` | **History day** (yesterday): four 1-hour classes or shifts, a 2-hour lab or drill, and an overlapping tutorial. **Demo day** (today): a class or shift every hour from 08:00 to 20:00. **Next week**: Monday–Friday, four lectures plus a lab each day | 43 |
| 3 | `3_attendance_export.csv` | The history day's attendance, as an ERP or typed-up register would export it (`present` / `P` / `absent`) | 144 |
| 4 | `4_gate_scans.csv` | The history day's RFID gate punches, in and out | ~40 |
| | `EXPECTED_FLAGS.md` | What was planted and which flag each plant should raise. Use it as your answer key | |
| | `make_demo_pack.py` | Rebuilds all of the above for a chosen demo day | |
| | `load_demo.py` | Loads a folder into the app in the right order | |

### Timetable at a glance

**History day** (one class or shift each; the same in both folders):

| Time | College | Company | Room | Taken by |
|---|---|---|---|---|
| 09:00–10:00 | Engineering Mathematics I | Loading bay | A-101 | T-FE-01 / SUP-E-01 |
| 10:00–11:00 | Engineering Physics | Dispatch desk | A-102 | T-FE-02 / SUP-E-02 |
| 11:00–12:00 | Programming in C | Inventory audit | A-103 | T-FE-03 / SUP-E-03 |
| 12:00–13:00 | Basic Electrical Engineering | Cold storage | A-104 | T-FE-04 / SUP-E-04 |
| 14:00–16:00 | C Programming Lab | Safety drill | B-101 | T-FE-03 / SUP-E-03 |
| 14:30–15:30 | Maths Tutorial (2 students only) | Forklift certification (2 people only) | C-101 | T-FE-01 / SUP-E-01 |

**Demo day**: a class or shift starts every hour from 08:00 to 19:00, each lasting an hour, so one is always running for the live QR check-in. Who takes it rotates by the hour:

| Starts at | Taken by |
|---|---|
| 08:00, 12:00, 16:00 | T-FE-01 / SUP-E-01 |
| 09:00, 13:00, 17:00 | T-FE-02 / SUP-E-02 |
| 10:00, 14:00, 18:00 | T-FE-03 / SUP-E-03 |
| 11:00, 15:00, 19:00 | T-FE-04 / SUP-E-04 |

## Step by step

### Step 1. Start the app (once)

1. Copy `.env.example` to `.env` and set `DATABASE_URL` to the team's Supabase session-pooler string.
2. Start the app:
   ```powershell
   .\start.ps1
   ```
3. Open http://localhost:5173. The API runs on :8000.

The database is **shared by the whole team**. The pack only *adds* rows, and re-running it updates them in place. Never run the seed script against the shared database: it erases everything.

### Step 2. Make the files for your demo day

The pack is built around a "demo day": the day before it is the history day. The files in this folder were made for **Saturday 19 December 2026**. If your demo is on another day, rebuild them:

```powershell
.\.venv\Scripts\python demo-pack\make_demo_pack.py
```

Pass a date (`... make_demo_pack.py 2026-12-21`) to build for a different demo day.

**Timing rule:** the pack must be loaded within 24 hours of the history day's classes, i.e. **after 16:00 the day before the demo and before about 09:30 on the demo day**. The first class ends at 10:00, and rule I1 ("Changed long after the fact") flags any imported mark that arrives more than 24 hours after its class ended. The loader refuses to run outside that window. Easiest: the evening before, rebuild with tomorrow's date and load then. On the demo day itself, only the live hourly classes are needed.

### Step 3. Load the pack (one command per institution)

Run these while the app is running:

```powershell
.\.venv\Scripts\python demo-pack\load_demo.py college
```

```powershell
.\.venv\Scripts\python demo-pack\load_demo.py company
```

Each command signs in as that institution's admin and then:

1. uploads the roster
2. uploads the timetable
3. sends the gate scans through the signed RFID webhook, exactly as a gate controller would
4. imports the attendance export
5. runs detection for the last two days

Each step prints its row counts and any row errors. To load into the deployed app instead, add `--server https://<your-app>.onrender.com`.

**Prefer clicking?** Sign in as the admin, open **Settings & sources**, and upload `1_roster.csv`, then `2_timetable.csv`. The app has no upload for gate scans, so then run:

```powershell
.\.venv\Scripts\python demo-pack\load_demo.py college
```

It is safe to repeat the roster and timetable uploads. Only after that, upload `3_attendance_export.csv` in the app. The gate scans **must** arrive before the attendance: flags raised in the meantime are never auto-closed.

### Step 4. Check the review queue against the answer key

Sign in as the admin and open **Review queue**. Compare it with `EXPECTED_FLAGS.md`. For the college you should see:

| Flag | Who | Severity |
|---|---|---|
| **T1 Marked far above evidence** | Prof. Farah Siddiqui, who marked 6 absent students present in Programming in C. Routed to the **Dean**, not her own department | high |
| **C2 Impossible travel** | Ira Pillai: marked in A-103, card used at the Sports Complex Gate 4 minutes later | high |
| **C3 In two places at once** | Kiara Rao: lab and tutorial overlap by 60 minutes | high |
| **C6 Left during the session** | Dhruv Chavan: card exits at 10:25, mid-class | med |
| **C5 On site but attended nothing** | Rudra Bhosale: card entered, no attendance anywhere (a lent card?) | low |
| **C1 No gate entry that day** | the 6 inflated students | low |

Then switch to the **Auto-cleared** tab. The 4 hostel students have no gate scans either, but no flag is raised because the hostel gate isn't wired. These are the *legitimate look-alikes*.

The company shows the same flags with employee wording. C5 applies to students only, so the company doesn't get it.

Click any flag: the **evidence timeline** shows every mark and gate punch. Click a dot or a row to open the raw record.

### Step 5. Sign-ins for the demo

All demo passwords are `demo1234`. This is a test value set by `DEMO_PASSWORD` in `.env`.

| Role | College | Company |
|---|---|---|
| Admin | `admin@demo.local` | `admin@northwind.local` |
| Oversight (gets T1) | `dean@demo.local` | `head@northwind.local` |
| Staff who inflated marks | `farah.siddiqui@demo.local` (T-FE-03) | `imran.shaikh@northwind.local` (SUP-E-03) |
| Other staff | `sunita.bapat@`, `nikhil.gadgil@`, `ajay.lele@demo.local` | `rakesh.menon@`, `priya.natarajan@`, `deepa.hegde@northwind.local` |
| A student / employee | `2026csa01@demo.local` … `2026csa30@demo.local` | `nw26e01@northwind.local` … `nw26e30@northwind.local` |

### Step 6. Live demo with phones (about 6 minutes)

1. **Same Wi-Fi.** Put the laptop and the phones on the same Wi-Fi and open `http://<laptop-LAN-IP>:5173` on the phones. Or use an HTTPS tunnel: HTTPS is needed for the camera and GPS.
2. **Settings & sources (admin).** Set the **Public URL for QR codes** to that address. Then tap **Trust the network I'm on** and **Use this device's location as campus**.
3. **Project the QR.** Sign in as the teacher for the current hour (see the demo-day table above) → **Take attendance** → pick the running class → **QR**, and put it on the projector.
4. **Genuine check-in.** Phone A signs in as `2026csa01@demo.local`, scans, and is accepted.
5. **Proxy attempt.** On the **same phone**, sign out, sign in as `2026csa02@demo.local` and scan again. It's rejected, and a high **"One phone, several people"** case appears in the queue within seconds.
6. **Forwarded QR.** Screenshot the QR, send it to a phone on mobile data, and wait 30 seconds before using it. You get the *expired / off-campus* signals.
7. **Review.** Walk through yesterday's planted cases from Step 4:
   - Confirm the impossible-travel case.
   - Dismiss one C1 case as "Legitimate: leave, OD or permission".
   - Show that T1 sits with the Dean, not with the teacher's own department.
8. **Close.** Open **Detection accuracy** and the **Audit log**: the log is hash-chained and shows "Chain intact".

### Troubleshooting

| Symptom | Fix |
|---|---|
| Every imported mark is flagged I1 | The history day is more than 24 hours old. Rebuild the pack (Step 2) and load it again |
| Loader: "Sign-in failed" | Is the backend running on :8000? Is the password right? Pass `--email` / `--password` if yours differ |
| Gate scans: `401 Bad signature` | `WEBHOOK_KEY_RFID` in `.env` must match the server's |
| Gate scans counted as `error` | The gate IDs don't exist: the institution wasn't seeded. The college uses `gate_main` / `gate_north` / `gate_sports`; the company uses `gate_omain` / `gate_onorth` / `gate_osports` |
| A session shows "no room" | The room name must match an existing room exactly (`A-101` … `C-106` exist in both institutions) |
| Nearly everyone flagged "No gate entry" and every teacher flagged T1 | The backend is running code from before 19 Dec. Pull, restart it, and load again: older versions dated each roster card "valid from now", so yesterday's scans found no card holder |
| Flags missing right after loading | Detection runs in the background. Wait a minute and refresh, or press **Re-run detection (today + ML)** in Settings & sources |
