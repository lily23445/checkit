# CheckIt — The One-Shot Guide
### AI-Based Smart Attendance Irregularity & Proxy Detection Platform (PS18)

> **How to use this file:** read Sections 1–3 to know *what* we built, Sections 4–10 to know *how and why*, Section 11 for the problem-statement check, Section 15 for the judge Q&A, and Section 16 for the speaking script. Everything here was taken from our actual code and repo, not guessed. Where a number comes from our own measurement it says so.

---

## Table of Contents
1. [One-paragraph summary](#1-one-paragraph-summary)
2. [The problem (PS18) in plain words](#2-the-problem-ps18-in-plain-words)
3. [Our core idea and design principles](#3-our-core-idea-and-design-principles)
4. [System architecture](#4-system-architecture)
5. [Tech stack and why we chose each piece](#5-tech-stack-and-why-we-chose-each-piece)
6. [How attendance is captured (all sources)](#6-how-attendance-is-captured-all-sources)
7. [The detection brain: rules, statistics, ML](#7-the-detection-brain-rules-statistics-ml)
8. [The LLM (Groq) and why it is used this way](#8-the-llm-groq-and-why-it-is-used-this-way)
9. [Data: what we used, why synthetic, how we measured](#9-data-what-we-used-why-synthetic-how-we-measured)
10. [Features by role and page](#10-features-by-role-and-page)
11. [PS18 compliance check: every point](#11-ps18-compliance-check-every-point)
12. [Extras beyond the problem statement](#12-extras-beyond-the-problem-statement)
13. [Security, privacy, transparency](#13-security-privacy-transparency)
14. [Deployment, testing, project structure](#14-deployment-testing-project-structure)
15. [Judge Q&A cheat sheet](#15-judge-qa-cheat-sheet)
16. [Speaking script for the panel](#16-speaking-script-for-the-panel)
17. [Live demo flow (6 minutes)](#17-live-demo-flow-6-minutes)
18. [Honest limitations and roadmap](#18-honest-limitations-and-roadmap)
19. [Numbers to remember](#19-numbers-to-remember)

---

## 1. One-paragraph summary

**CheckIt is a monitoring and analytics layer that sits *above* any attendance system** (QR, paper register, RFID gate, biometric, ERP/Excel, face). It collects marks from all those sources, cross-checks them against each other (gate entry logs, device identity, location, timetable, leave records), and raises **evidence-backed flags** when something looks irregular, such as one phone marking five students, a student "present" in class while their ID card is swiped at a gate 1 km away, or a teacher marking absent students present. Every flag explains itself in one sentence with a clickable evidence timeline, a human reviewer confirms or dismisses it, and every action is written to a tamper-evident audit log. **Flags, not verdicts**: the system never punishes anyone on its own.

---

## 2. The problem (PS18) in plain words

**PS18: AI-Based Smart Attendance Irregularity and Proxy Detection Platform.**

What the problem statement says (from the photo):
- Institutions face **inaccurate attendance records, proxy attendance, and manual attendance management problems**.
- Traditional systems **don't provide enough verification and analytics** for irregular patterns.
- **The challenge:** build an intelligent attendance monitoring platform that **analyzes**:
  - authorized attendance records
  - entry logs
  - identity verification information
- The system should:
  1. **Detect possible duplicate entries**
  2. **Flag suspicious attendance patterns**
  3. **Flag unusual attendance behavior**
  4. **Generate attendance summaries**
  5. **Support transparent attendance management**
- **Ultimate objective:** improve attendance accuracy, reduce administrative workload, and promote reliable attendance tracking.

In one line: *"Attendance is easy to fake and hard to audit. We make it hard to fake and easy to audit."*

---

## 3. Our core idea and design principles

### The core idea
No single source of attendance can be trusted alone. A QR scan can be forwarded on WhatsApp. A register can be filled by a friendly teacher. A gate card can be handed to a friend. **But faking all of them consistently, at the same time, is very hard.** So we compare independent sources, and trust a mark more when several sources agree (we call this **evidence strength**).

### Design principles (these are also great answers if a judge asks "why did you design it this way?")

| Principle | What it means in our system |
|---|---|
| **Sits above capture, never replaces it** | Every source goes through an *adapter* that converts it into one common event shape. An institution keeps whatever system it has. |
| **Flags, never verdicts** | UI wording is "needs review", not "cheater". Only a human can change a flag's status. Attendance is never changed automatically. |
| **Corroboration beats any single signal** | Severity comes from how many *independent* signals agree (noisy-OR confidence), not from one rule. |
| **Every flag explains itself** | One plain sentence plus clickable evidence (events, gate logs, computed distances). |
| **Legitimate exceptions come first** | Medical leave, on-duty, gate outage, hostel students, room changes are suppressed *before* a flag is raised, so reviewers aren't flooded. |
| **Workload budget** | The whole point is to *reduce* admin work: prioritised queue, grouped cases, auto-suppression, bulk actions. |
| **Privacy by default** | No raw photos stored, register images deleted right after reading, fingerprints/faces never leave the student's phone. |

---

## 4. System architecture

```
 CAPTURE SOURCES                 INGESTION                       PROCESSING                      PRESENTATION
 ───────────────                 ─────────                       ──────────                      ────────────
 Rotating QR (phone) ──┐
 Web portal check-in ──┤
 Passkey (fingerprint) ┤
 RFID gate webhook ────┤──►  FastAPI  (/api, /webhooks)  ──►  PostgreSQL (Supabase)  ──►  React dashboard
 Biometric webhook ────┤      • JWT auth / HMAC-signed          events, entry logs         • Review queue
 ERP / CSV upload ─────┤        webhooks                         │                         • Evidence timeline
 Register photo / PDF ─┤      • adapter → common schema          ▼                         • Reports / digest
 (OCR) ────────────────┘      • idempotency (no duplicates)   Detection engine             • Student view
 Face (optional webhook)                                       1. 17 rules                 • Audit log
                                                               2. Statistical + ML         • Projector QR page
                                                               3. Reconcile → evidence      
                                                                  strength per mark        Emails: n8n → Brevo
                                                               4. Group into Cases          (monthly wrap-up, digest)
                                                               5. ML risk score (ordering)
                                                               6. Optional LLM wording
                                                                  │
                                                                  ▼
                                                      Flags → Cases → Human review → Hash-chained audit log
```

### Request flow in one breath
1. A mark arrives (QR scan, CSV row, gate swipe...) → **adapter** normalises it → stored with an idempotency key so retries don't create duplicates.
2. **Real-time rules** run immediately (e.g. one device marking several people).
3. **Contextual rules** run when the other sources are in (e.g. "present but no gate entry"), because gate data often arrives late.
4. Marks are **reconciled** into one `AttendanceRecord` per (person, session) with an **evidence strength**: strong / moderate / weak / none.
5. Flags are grouped into **Cases** (so a buddy pair doesn't create 40 separate flags).
6. A trained **risk model** orders the queue; an optional **LLM** words the explanation.
7. A reviewer confirms/dismisses with a reason; everything is audit-logged.

### Processing modes
- `PROCESSING_MODE=inline` (default for demo): detection runs inside the API request, so no extra worker is needed. This is what we deploy.
- `PROCESSING_MODE=celery`: queues work to a Celery worker with Redis. Present in the repo (`docker-compose.yml`, `workers/`) for scale-out.
- **Late-data re-evaluation:** if a gate scan arrives after a flag was raised and disproves it, the system **annotates** the flag with the new evidence and lowers its priority. It never closes the flag by itself; a human does.

---

## 5. Tech stack and why we chose each piece

### 5.1 Backend

| Technology | What it does here | Why we chose it |
|---|---|---|
| **Python 3.12** | Whole backend + ML | The data/ML ecosystem (pandas, scikit-learn, networkx) is Python; one language for API and analytics. |
| **FastAPI** | REST API, webhooks, auto docs at `/docs` | Fast, type-checked with Pydantic, automatic Swagger UI (handy for demos and for device integrators), async-friendly. |
| **SQLAlchemy 2 + Alembic** | ORM and migrations | Clean models for ~25 tables; database-agnostic; migrations for safe schema changes. |
| **PostgreSQL on Supabase** | Single shared database for the team and the deployment | Real relational DB (joins across events, gate logs, sessions), JSON columns for evidence, advisory locks, generous free tier, shared by all teammates so everyone sees the same data. |
| **Pydantic v2 / pydantic-settings** | Validation and config | Bad webhook/CSV data is rejected cleanly; all settings come from `.env`. |
| **PyJWT + bcrypt** | Login tokens, password hashing | Standard, secure, stateless auth; passwords stored only as bcrypt hashes. |
| **WebAuthn (`webauthn` lib)** | Passkey (fingerprint/face) check-in | Industry standard for phone biometrics. Biometric data never leaves the phone. |
| **pandas / numpy** | CSV ingest, statistics | Fast tabular processing for ERP exports. |
| **scikit-learn** | `HistGradientBoostingClassifier` (risk model), `IsolationForest` (session anomalies) | Proven, small, runs on a free CPU server, explainable via feature importance. |
| **networkx** | Louvain community detection on buddy graph | Finds proxy *rings* (3–5 people rotating) from co-attendance patterns. |
| **joblib** | Saves the trained model to `ml/artifacts/case_risk.joblib` | Standard model persistence. |
| **httpx** | Calls Groq (LLM) and OCR.space | Modern HTTP client with timeouts. |
| **openpyxl** | Excel/CSV report export | Defaulter lists, monthly reports. |
| **PyMuPDF + Pillow** | PDF/image handling for register OCR | Convert a scanned PDF to images for OCR. |
| **truststore** | Uses the OS certificate store | Fixes HTTPS failures on PCs whose antivirus inspects traffic (a real problem on college/lab machines). |
| **Celery + Redis** *(optional)* | Background queue | Scale path; off in the demo. |
| **pytest** | Tests | 55 test functions across 13 files. |

### 5.2 Frontend

| Technology | Why |
|---|---|
| **React 18 + Vite 6** | Fast dev loop, component model suits a dashboard with many pages. |
| **Tailwind CSS 4** | Quick consistent styling. |
| **TanStack React Query** | Caching + auto-refresh of server data (the review queue updates live). |
| **React Router 6** | ~20 pages with role-based access. |
| **Recharts** | Charts for analytics, attendance trends, rule precision. |
| **html5-qrcode / qrcode.react** | Student scans the QR with the browser camera; teacher's projector page draws the rotating QR. No app install needed. |
| **lucide-react** | Icons. |
| **PWA (service worker + manifest)** | Installable on phones, so students check in like an app without app-store friction. |

### 5.3 Infrastructure and integrations

| Piece | Role | Why |
|---|---|---|
| **Vercel** | Hosts the React frontend | Free, instant deploys. `vercel.json` rewrites `/api` and `/webhooks` to Render, so the browser sees **one origin** (no CORS problems, and passkeys bind to that domain). |
| **Render** | Hosts the FastAPI backend (`render.yaml` blueprint) | Free tier, deploys from GitHub. *Note: free tier sleeps after ~15 min idle; first request takes ~40 s. Open the URL once before the judges arrive.* |
| **Supabase** | Managed Postgres | See above. |
| **Groq API** (model `openai/gpt-oss-120b`) | Optional plain-English case summaries | See Section 8. |
| **OCR.space API** | Reads photos/PDFs of paper registers when deployed on Linux | Free key, no GPU, works on the Render server. Locally we can use **Windows' built-in OCR** (offline, no cloud) or **RapidOCR**. |
| **n8n (cloud) + Brevo SMTP** | Sends monthly wrap-up and daily digest emails | The SMTP password lives only in n8n, not in our app. We can also fall back to direct SMTP (Gmail etc.). |
| **GitHub Actions CI** | On every push: compile check, `pytest`, and a frontend `vite build` | Catches breakage before merging (our `MERGING.md` + `scripts/check.ps1` do the same locally). |

### 5.4 Why this stack overall (the one-sentence answer)
*"Everything is free-tier friendly, runs on a single laptop or a free cloud, uses open standards (REST, WebAuthn, CSV, webhooks), and the ML we use is small and explainable, so a college can actually adopt it without new hardware."*

---

## 6. How attendance is captured (all sources)

CheckIt does not insist on one capture method. Each is an **adapter** (`backend/adapters`, `backend/services/capture.py`).

| Source | How it works | Status |
|---|---|---|
| **Rotating signed QR** | Teacher projects a QR that **changes every 20 s**. Code = `session_id.window.HMAC`, signed with a per-session secret, using the **server clock** (not the projector's). Accepted only in its own window or the one after (grace for camera + page load). Rejected scans are **still stored** as evidence. | **Live** |
| **Web portal check-in** | For in-person classes the portal opens only in the last N minutes of class and only from a phone whose location is inside the campus area. | **Live** |
| **Passkey (fingerprint/face on student's phone)** | WebAuthn: the phone signs a fresh server challenge after the biometric prompt. Proves "this mark came from this student's registered phone *and* the biometric lock was passed". Challenges expire in 180 s and can't be replayed. | **Live** |
| **RFID gate webhook** | Gate controller POSTs card swipes (HMAC-signed). Stored as **entry logs** (a gate swipe is *not* attendance, it has no class). Bounce-deduplication built in. | **Live** |
| **Biometric terminal webhook** | Fingerprint/iris punches with match score and template version; also creates an entry log if the device is at a gate. | Live (webhook) + seeded |
| **ERP / CSV upload** | Column mapping, preview, **idempotent re-import**, and a **diff** that catches back-dated edits (rule I1). | **Live** |
| **Paper register OCR** | Teacher photographs the register → OCR → rows rebuilt from word positions → matched to students by roll number (with OCR-confusion repair such as `O→0`, `I→1`) → read P/A → teacher reviews a preview and confirms. **Never guesses "present"**; unreadable cells become "unclear". Photo deleted immediately. | **Live** |
| **Face recognition** | Optional webhook adapter for an edge camera. **Consent-gated**, never stores frames, only match results. | Adapter only (roadmap for the camera side) |
| **Manual / teacher roll call** | Teacher's own device marks; checked by rule T1 (teacher inflation). | **Live** |

### The QR anti-relay design (a favourite judge question)
Plain rotating QR is beaten by a WhatsApp forward (takes ~5 s). So the QR is only **one layer**:
1. **Short-lived, server-signed code** (20 s) → replay of old codes fails (Q1).
2. **Device binding**: a student's account is tied to their phone. If friend logs in on the same phone → "one device marked several people" (P2).
3. **Location/network**: off-campus IP or location far from campus → C4/P3.
4. **Relay latency pattern**: scan arrives in the last seconds of code validity *and* from off-campus → Q2.
5. **Gate cross-check**: no campus entry that day → C1.
6. **Passkey**: needs the student's own fingerprint/face on the registered phone.

Many weak signals together beat one strong lock.

---

## 7. The detection brain: rules, statistics, ML

We use a **hybrid** of rules (precise and explainable) + statistics (behaviour change) + ML (prioritisation). Reasons for the hybrid are in the Q&A.

### 7.1 The 17 rules (`backend/detection/rules.py`)

**Point rules** (a single event + small lookup, run in real time)

| ID | Name (UI label) | What it catches |
|---|---|---|
| **P1** | Duplicate marking attempt | Same person + same session marked ≥2× by the *same* source. (Different sources = corroboration, not duplicate.) **← PS18 "duplicate entries"** |
| **P2** | One device marked several people | A *student* device marks ≥2 people in a class, or ≥3 within 120 s. **Highest-value proxy rule.** Teacher devices are excluded. |
| **P3** | Marked from outside campus network | Weak signal; only persisted when another signal exists for the same person-day. |
| **P4** | Low identity-verification confidence | Face/biometric/OCR match below 0.80. **← PS18 "identity verification information"** |
| **P5** | Marked outside session time | Before start − 15 min or after end. Suppressed for permitted-late exceptions. |
| **Q1** | Invalid or replayed QR code | Bad signature, expired code, reused code. |
| **Q2** | Late code use from off-campus (possible relay) | Last seconds of validity + off-campus. |
| **DB1** | Marked from an unregistered device | Device not bound to that person while their own is active. |
| **I1** | Attendance changed long after the session | CSV re-import flips absent → present >24 h later. |

**Contextual rules** (cross-reference sources; run at session end and day end because gate data arrives late)

| ID | Name | What it catches |
|---|---|---|
| **C1** | Present in class but no campus entry | Marked present, no gate "in" scan that day. Suppressed if the gate was down, student is a hostel resident (gate not wired), or class is remote. |
| **C2** | Impossible travel | Present in a room while their card is scanned at a gate too far away to have walked (default walking speed 80 m/min). |
| **C3** | Present in two overlapping sessions | Overlap > 5 min. |
| **C4** | Check-in location far from campus | Geolocation > campus radius + 300 m (ignored if GPS accuracy is poor). |
| **C5** | Entered campus but attended nothing | Card swiped in, zero class marks on a full day (card-passing indicator). |
| **C6** | Left campus during the session | Gate "out" mid-class while marked present, no re-entry. |
| **T1** | Session marked present far above evidence | **Teacher inflation:** for a manual/register session, (marked − corroborated) / enrolled is high and ≥5 people. **Routed to the Dean, not the teacher's own department.** |
| **O1** | Missing exit punch | Organisation mode: "in" with no "out" for >14 h (data quality). |

### 7.2 Statistical and ML detectors (`backend/detection/ml.py`)

| ID | Method | What it does |
|---|---|---|
| **ML1** | **Robust Z-score** (median / MAD) | Compares a person's week to their *own* history and to their cohort. Catches e.g. "chronic absentee suddenly 100% present with no gate evidence". Needs ≥8 sessions (cold-start guard). |
| **B1** | **Buddy-pair conditional lift** | For pairs A, B: how much more often is A "present without evidence" *when B is present* vs when B is absent? **Friends who always sit together have lift ≈ 1 and are NOT flagged**; the proxy signature is *asymmetry*. |
| **ML2** | **Isolation Forest** (200 trees, 1% contamination) | Finds statistically unusual *sessions* (collective anomalies) using session-level features. |
| **Graph** | **Louvain community detection** (networkx) | Over strong buddy edges, finds proxy **rings** for the Buddy Pairs page. |

### 7.3 The trained risk model (`backend/detection/risk_model.py`)

**What it is:** a **HistGradientBoostingClassifier** (gradient-boosted trees, scikit-learn) trained on every *case*.

**What it predicts:** "How likely is this case a real proxy?" It **orders the review queue** (`ml_score`) and **explains each score** (`ml_explanation`). It **never** changes attendance or closes a case.

**Features (24):** one confidence value per rule that fired (20 rule columns) + context: number of flags, number of rule types, people involved, noisy-OR rule confidence, max severity, multi-week-pattern flag, the person's *prior flag days*, overall attendance rate, *share of weak evidence that day*, classes marked that day, gate entries that day, hostel resident.

**Labels (in priority order):**
1. **Reviewer decisions** (confirm = 1, dismiss = 0), **weighted 3×**, so the model adapts to each institution over time.
2. **Planted ground truth** from the synthetic dataset.
3. Everything else = 0 (rule noise).

**Evaluation (honest method):** split **by person** (`GroupShuffleSplit`) so the model is tested on people it never saw, compared with the rules-only baseline. Latest saved metrics (`ml/artifacts/case_risk_metrics.json`, 517 cases, 374 positive, 131 test cases):

| Metric | Trained model | Rules only |
|---|---|---|
| ROC-AUC | **0.990** | 0.656 |
| Average precision | **0.995** | 0.860 |
| Precision at k (k = 94) | **0.979** | 0.787 |

**Ablation (we ran this on purpose):** *without* the per-person history features (prior flags, overall attendance) the model still gets AUC **0.968**, AP **0.982**, precision@k **0.979**. So it isn't just memorising repeat offenders.

**Top features:** weak evidence that day, flagged on other days, severity, classes marked that day, gate entries that day.

**Why it beats rules alone:** it separates the many "no gate entry" cases that are real proxies from those that are students who simply walked in behind someone: rules alone can't tell them apart.

> ⚠️ **Say this before a judge asks:** these scores are **optimistic** because the proxies are synthetic and cleaner than real ones. Real numbers will come from reviewers' decisions. That's why the design takes reviewer feedback with 3× weight and can be retrained with one API call (`POST /api/ml/train`).

### 7.4 Evidence strength (the accuracy story)
Each (person, session) is reconciled into **one record** with a score:

| Evidence | Weight |
|---|---|
| Best capture source | biometric/face 0.6 · QR 0.4 · manual 0.4 · OCR 0.35 · portal 0.3 · CSV 0.3 |
| Gate entry that day before class ended | +0.35 (hostel resident: +0.15 instead) |
| On campus network | +0.15 |
| Inside geofence | +0.10 (outside: penalty) |
| Passkey (fingerprint/face confirmed) | +0.20 |

Result: **strong ≥ 0.70 · moderate ≥ 0.45 · weak > 0 · none**. The dashboard shows how many marks are strong vs weak, so management sees *how trustworthy the numbers are*, not just the numbers.

### 7.5 Confidence and severity
- **Confidence (noisy-OR):** `1 − Π(1 − cᵢ)` over independent signals in the same case. Two weak independent signals together can reach "medium" or "high".
- **Severity:** high if confidence ≥ 0.8 (or a base-high rule with corroboration), medium if ≥ 0.5, else low.

### 7.6 False-positive control (critical for "reduce admin workload")
Legit look-alikes we deliberately model so they **don't** flood reviewers:
- Gate reader down for an hour → C1 suppressed for that window.
- Hostel students whose gate isn't wired → C1 suppressed ("Auto-cleared" tab).
- Teacher doing roll call on own laptop → P2 excludes capturer devices.
- Medical leave / on-duty / sports / permitted late → exceptions suppress rules.
- Students on mobile data → P3 alone is never a standalone flag.
- Room changed at short notice → C2 uses the updated room.
- Phone changed mid-month → one free re-bind per 30 days.
- Friend groups who sit together → B1 needs asymmetry, not co-attendance.
- Strike / rain / festival days → **event calendar** excuses absences.

---

## 8. The LLM (Groq) and why it is used this way

**Where:** `backend/services/case_summary.py`. **Model:** `openai/gpt-oss-120b` via the **Groq** API. **Optional**: if no key is set, the system returns a rule-based summary and everything still works.

**What it does:** takes the *already-computed* facts of one case and rewrites them as a short paragraph for a busy HOD: **summary** (2–4 sentences), **next step** (a concrete check), **caution** (what could make this a false alarm).

**What it does NOT do:** it does **not** detect anything, score anything, or decide anything. Detection = rules + statistics + trained model. The LLM is only a *translator from evidence to English*.

**Why an LLM at all:** reviewers are teachers/HODs, not data scientists. "C2@v1 impossible travel, confidence 0.86" means nothing to them; a plain paragraph does.

**Why Groq + this model:** very fast inference (summaries appear instantly in the review drawer), an open-weight 120B model, free developer tier, simple OpenAI-compatible API. Model name is configurable via `GROQ_MODEL`.

**Three safeguards (be ready to explain these):**
1. **Pseudonymisation:** names, roll numbers, and IDs are replaced with "Student A / B / C" *before anything leaves our server*. Real names are put back only after the answer returns.
2. **Constrained output:** the model sees only that case's facts, must answer in fixed JSON, temperature 0.2, and is told never to invent times/counts/names and to say a flag is "a reason to check, not proof".
3. **Grounding check:** every number in the answer must exist in the facts we sent. **If the AI quotes a number that isn't in the evidence, we throw the answer away** and use the rule-based text instead. Any API failure also falls back automatically.

Results are cached per case version, so the same case doesn't call the API twice.

---

## 9. Data: what we used, why synthetic, how we measured

### 9.1 What data the system uses
**No real student data was used.** Two datasets, both synthetic:

1. **Seeded simulation (`seed/synthetic_data.py`):** builds **two separate institutions (tenants)**:
   - **Demo Institute of Technology (education):** 3 departments (CS, IT, EXTC) × 2 years × 2 divisions × 40 students ≈ **480 students** plus teachers, courses, rooms, 4 gates (Main, North, Sports Complex, Hostel).
   - **Northwind Logistics (organisation):** 3 departments × 2 sites × 2 teams × 15 ≈ **180 employees** with shifts (loading bay, dispatch, etc.).
   - Generated over a configurable number of working days (default 10), with a **fixed random seed (42)** so results are reproducible.
2. **Demo pack (`demo-pack/`):** small step-by-step CSVs for the live demo: roster, timetable, attendance export, gate scans (30 people + 4 staff per institution) with an `EXPECTED_FLAGS.md` **answer key**.

### 9.2 Why synthetic data (say this confidently)
| Reason | Explanation |
|---|---|
| **Privacy and law** | Real attendance + identity data of students (many are minors) is protected by India's **DPDP Act 2023**. We should not put it in a hackathon database or send it to third-party APIs. |
| **No labelled dataset exists** | Supervised detection needs examples labelled "this was a proxy". Institutions don't record that, and we are not aware of any public labelled proxy-attendance dataset. |
| **We need ground truth to *measure*** | With synthetic data we **plant** known proxies and *know* the answer. That lets us report real **precision/recall per rule**, instead of just saying "it works". |
| **We can test hard cases on demand** | Gate outage, hostel students, room changes, phone changes, friend clusters: legit look-alikes can be planted and we verify the rules stay quiet. |
| **Reproducible demo** | Same seed → same data → same story every time. |

### 9.3 What honest behaviour is simulated
~85% attendance, friend clusters who skip and sit together, hostel residents without gate scans, students on mobile data, a gate that goes down, medical leave, on-duty (OD), room changes, phone changes, teachers doing roll call on their own device.

### 9.4 What proxy scenarios are planted (the answer key)
| Code | Planted scenario | Caught by |
|---|---|---|
| A1 | Friend marks an absent student from the owner's phone | P2 |
| A13 | One phone marks 4 classmates within 90 s | P2 |
| A2 | Student checks in from home with forwarded QR codes | P3, C1, C4, Q2 |
| A5 | Buddy marks friend using friend's phone when friend skips | B1 / P2 |
| A7 | ID card used by someone else | C2, C5 |
| A4 | Teacher marks 7 absent students present on roll call | T1, C1 |
| A9 | Marked in two overlapping sessions | C3 |
| A10 | Marked, then left campus mid-session | C6 |
| A11 | ERP import days later flips 5 absences to present | I1 |
| A14 | Attendance jumps to 100% with no gate/network evidence | ML1 |

**Legit look-alikes planted (rules must stay quiet):** L1 teachers on own laptop · L3 gate outage · L4 hostel residents · L5 medical leave / on-duty · L6 room changes · L7 friend clusters · L9 phone changes · L11 permitted late marks.

### 9.5 Measured results (from our README and metrics file)
- **37 of 39 planted proxy scenarios caught.**
- **13 of 14 legitimate look-alikes produced no false alarm** (one friend pair trips the buddy rule).
- Core rules (shared device, impossible travel, overlap, teacher inflation, relay, buddy, geofence) show **83–100% precision**.
- Risk model numbers: see Section 7.3.
- Register OCR on `templates/sample_register.png` (40 students): every roll number matched (including a deliberately damaged `0O4`), all 32 P marks read correctly, nobody wrongly marked present, all 7 A marks sent to the teacher to check, the missing row reported, **1.3 s**.
- **Re-verify before presenting:** run `tools/eval_report.py` (and `tools/test_ml_ocr.py`) so you can say "we re-ran it this morning".

### 9.6 Why the demo pack exists too
The big simulation shows scale and statistics. The demo pack is small enough to **upload live in front of judges**, watch the flags appear, and match them against `EXPECTED_FLAGS.md`.

---

## 10. Features by role and page

### Roles (role-based access control)
| Role (college / company) | Can do |
|---|---|
| **Admin** | Setup, thresholds, users, everything |
| **Oversight** (Dean / Ops head) | Read all; reviews cases involving teachers (T1) and escalations |
| **Reviewer** (Dept admin / HR manager) | Review queue, confirm/dismiss with reason, approve exceptions |
| **Capturer** (Teacher / shift lead) | Start sessions, show QR, upload register, mark manually |
| **Subject** (Student / employee) | Check in, see *own* attendance and flags, request leave/OD, add an appeal note |

Cases involving a capturer are **never** routed to that capturer's own reviewer (conflict of interest).

### Pages (React routes)
| Page | What's there |
|---|---|
| **Landing / Login** | Role switcher for demo; real JWT underneath |
| **Dashboard** | Attendance %, evidence-strength breakdown, open cases by severity, system alarms, gate health, auto-suppressed count |
| **Flags (Review queue)** | Cases sorted by severity/confidence/ML score; evidence drawer with **timeline strip**; confirm/dismiss with reason code; AI summary |
| **Evidence Record** | Drill into any single mark or gate scan |
| **Sessions / Session Detail** | Each class: who was marked, by which source, with what strength |
| **People / Person Detail** | Per-person timeline, flag history, attendance |
| **Capture** | QR projector, register upload (OCR), manual marking |
| **Projector** | Full-screen rotating QR for the classroom |
| **Check-in** | Student phone check-in (QR/portal/passkey) |
| **Me (student view)** | Own attendance %, **attendance planner**, own flags, leave requests |
| **Exceptions** | Leave / on-duty / event calendar |
| **Buddy Pairs** | Pair lifts and proxy-ring communities |
| **Analytics** | Per-rule precision, planted-scenario recall, trends |
| **Reports** | Attendance summaries, defaulter lists, **monthly wrap-up** and **daily digest** (preview + send) |
| **Timesheets** | Organisation mode: hours, late marks, overtime, loss of pay |
| **Setup** | Campus geofence, networks, thresholds, passkey mode, recipients, duplicate/ghost check, what-if preview |
| **Audit** | Hash-chained log with "Chain intact" verification |

### Review workflow
- Queue shows **Cases** (grouped flags), not thousands of single flags.
- **Dismiss requires a reason code** (legit exception, device issue, data error, false-positive rule, other). This feeds per-rule precision on Analytics, and the ML model.
- Reopen is allowed (audited); **delete is never allowed**.
- Optimistic locking: two reviewers can't overwrite each other.
- Confirming a case does **not** auto-mark absent; that's a separate audited action.

---

## 11. PS18 compliance check: every point

| # | PS18 requirement (from the photo) | How CheckIt satisfies it | Where in the project | Demo-able? |
|---|---|---|---|---|
| 1 | **Analyze authorized attendance records** | All sources become `AttendanceEvent` records, reconciled into one `AttendanceRecord` per person per session | adapters, `reconcile/attendance_record.py` | ✅ |
| 2 | **Analyze entry logs** | Gate/RFID/biometric swipes are stored as `EntryLog`, cross-referenced against class marks (C1, C2, C5, C6) | `adapters/rfid.py`, `rules.py` | ✅ |
| 3 | **Analyze identity verification information** | Device binding, signed QR, **passkey (WebAuthn)**, biometric/OCR match confidence (P4), consent-gated face adapter | `services/passkey.py`, `qr.py`, `rules.py` (P4, DB1) | ✅ |
| 4 | **Detect possible duplicate entries** | **P1** (same source twice), **P2** (one device, many people), **C3** (two places at once), idempotent ingest (retries never duplicate), **duplicate/ghost identity check** on rosters | `rules.py`, `services/identity.py` | ✅ |
| 5 | **Flag suspicious attendance patterns** | Buddy-pair lift (B1), Louvain proxy rings, Isolation Forest (ML2), teacher inflation (T1), multi-week pattern cases | `detection/ml.py` | ✅ |
| 6 | **Flag unusual attendance behavior** | Robust Z-score vs personal baseline (ML1), left-early (C6), late/early tracking, impossible travel (C2), system spike alarms | `ml.py`, `health.py` | ✅ |
| 7 | **Generate attendance summaries** | Dashboard, per-session/person summaries, defaulter CSV/Excel, **monthly wrap-up email**, daily digest, AI plain-English case summaries, evidence pack | `services/monthly_report.py`, `digest.py`, `case_summary.py` | ✅ |
| 8 | **Support transparent attendance management** | Every flag has a reason + evidence; reviewer reasons recorded; **hash-chained audit log**; students see their own flags and can appeal; evidence strength shown; flags-not-verdicts | `core/audit.py`, `Me.jsx`, `Audit.jsx` | ✅ |
| 9 | **Objective: improve attendance accuracy** | Multi-source corroboration, evidence strength, suppression of legit cases, late-data re-evaluation | `reconcile/` | ✅ |
| 10 | **Objective: reduce administrative workload** | Cases not flags, ML-prioritised queue, auto-suppression, bulk actions, OCR instead of retyping registers, auto-emailed reports, student self-service planner | `routes/flags.py`, `ocr_register.py` | ✅ |
| 11 | **Objective: promote reliable attendance tracking** | Idempotent ingest, device-health awareness, tenant isolation, passkeys, tests + CI, regression checks | `core/`, `tests/` | ✅ |
| 12 | Problem: *"traditional systems lack analytics for irregular patterns"* | Analytics page, buddy pairs, per-person timeline, per-rule precision | `Analytics.jsx`, `BuddyPairs.jsx` | ✅ |

**Verdict: all five required capabilities and all three objectives are covered and demonstrable live.** Face recognition is the only item delivered as an adapter (the camera side is roadmap), but the PS does not require it. Identity verification is delivered through passkeys, device binding, QR signing, biometric-score ingestion, and OCR confidence.

---

## 12. Extras beyond the problem statement

| Extra | What it is | Why it matters |
|---|---|---|
| **Both modes: college *and* company** | Same engine, different vocabulary (student → employee, class → shift). Organisation mode adds **timesheets**: hours, late marks, half days, overtime, loss of pay. | Wider market than one college. |
| **Trained ML risk model with explanations** | Gradient boosting orders the queue and says *why*. Adapts to reviewer decisions (3× weight). | Real ML, measured against rules-only baseline. |
| **Teacher-inflation detection (T1)** | Catches the most common real-world proxy: a teacher marking friends present on paper. Routed to the Dean. | Most tools only watch students. |
| **Register OCR with teacher confirmation** | Photo/PDF of the paper register → attendance events. Never guesses "present". Image deleted instantly. | Bridges paper and digital without new hardware. |
| **Passkey (fingerprint/face) check-in** | WebAuthn; biometric never leaves the phone. | Strong identity proof, privacy-safe, DPDP-friendly. |
| **Anti-relay QR design** | 20 s signed codes + device binding + geofence + latency check. | Beats WhatsApp-forwarded QR. |
| **Evidence-strength reconciliation** | Every mark labelled strong/moderate/weak. | Management sees *trust* in the numbers. |
| **Student attendance planner** | Student sees current % and exactly **how many classes to attend / can skip** to avoid being a defaulter (75% line), with a what-if slider. | Turns the system from policing into help. |
| **Monthly wrap-up email to HOD/HR** (+ defaulter CSV) and **daily reviewer digest** | Auto-sent via n8n → Brevo; each send recorded in audit log so nothing goes out twice (Postgres advisory lock). | Zero-effort reporting. |
| **Event calendar** | Strike / rain / festival days excuse absences. | Prevents mass false alarms. |
| **System spike alarms + what-if threshold preview** | If a rule suddenly fires far more than usual, the system says "likely cause: campus network list out of date / gate down", and lets admins preview a new threshold on recent days without saving. | Self-monitoring; tunable without guesswork. |
| **Evidence pack export** | One zip per case: printable summary, events CSV, flags JSON, audit trail, and a **SHA-256 manifest** so tampering is detectable. | Ready for a disciplinary committee. |
| **Duplicate and ghost identity check** | Finds roster entries that look like the same person (same name/class/card/phone) and "ghosts" who have never produced any evidence of their own. | Catches fake enrolment and dirty rosters. |
| **Late / left-early tracking** | Gate exit during class with no return = left early. | Goes beyond present/absent. |
| **Hash-chained audit log** | `sha256(previous_hash + row)`; `/audit` shows "Chain intact". | Tamper-evident transparency. |
| **Multi-tenant isolation** | A college user can never see the company's data (enforced at the ORM level). | SaaS-ready. |
| **Ground-truth evaluation built in** | Per-rule precision and planted-scenario recall in the app. | We *measure*, not just claim. |
| **Test suite + CI + one-command demo** | 55 test functions, GitHub Actions, `start.ps1`, `demo-pack/load_demo.py`. | Engineering discipline. |
| **PWA + offline-friendly capture** | Installable on phones. | No app-store dependency. |
| **LLM explanations with grounding check** | Plain-English summaries that are discarded if they quote a number not in the evidence. | Safe use of GenAI. |

---

## 13. Security, privacy, transparency

| Area | What we do |
|---|---|
| **Authentication** | JWT (12 h), bcrypt-hashed passwords, role-based access (`subject < capturer < reviewer < oversight < admin`). |
| **Webhook security** | Gate, biometric, and face devices authenticate with HMAC keys. |
| **Tenant isolation** | Every request is tagged with the caller's tenant; all reads are filtered at the ORM layer (verified by `tools/check_tenant_isolation.py`). |
| **QR security** | HMAC-SHA256 signature with per-session 32-byte secret; constant-time comparison; server clock authoritative. |
| **Passkeys** | Challenges are HMAC-signed, last 180 s, single-use; the biometric never leaves the phone; passkey reset needs teacher/admin and is audited. |
| **Audit** | Append-only, hash-chained; verify endpoint detects any edit. |
| **Human in the loop** | Only reviewers change flag status; confirmations don't auto-change attendance. |
| **Privacy** | No raw photos stored; register images deleted after reading; face events require recorded consent (plus guardian consent for minors, per DPDP Act 2023); embeddings/results not images; LLM gets pseudonymised data only. |
| **Time** | UTC storage, displayed in tenant timezone (Asia/Kolkata); handles shifts crossing midnight. |
| **Secrets** | Keys only in `.env` / Render environment, never committed. |
| **Demo caveat** | Seeded accounts share the test password `demo1234`, **demo mode only**. Say so if asked. |

---

## 14. Deployment, testing, project structure

### Run locally
```powershell
copy .env.example .env      # set DATABASE_URL (Supabase session pooler string)
.\start.ps1                 # creates venv, installs deps, serves API :8000 and app :5173
```
Load fresh demo data: `python -m seed.synthetic_data` (refuses on a non-empty database unless `--yes`).
Load the small live demo: `python demo-pack\load_demo.py college`.

### Deploy
Vercel (frontend) → Render (API) → Supabase (Postgres). `vercel.json` rewrites `/api` and `/webhooks` to Render so there's one origin. **Warm up the Render URL before judging.** Set *Setup → Public URL for QR codes* to the Vercel URL so QR links open on phones.

### Tests and checks
- `tests/`: **55 test functions** covering QR/geo, capture, passkeys, planner, reports, workforce, OCR/PDF, mailer (n8n), case summary grounding, demo pack, DB types.
- **CI** (`.github/workflows/ci.yml`): compile check → pytest → frontend `vite build`.
- `tools/eval_report.py`: planted-scenario recall / per-rule precision. `tools/live_demo_test.py`, `tools/send_rfid.py`: live-demo helpers. `tools/check_tenant_isolation.py`: isolation test.

### Project map
```
backend/
  main.py                 FastAPI app
  adapters/               qr/portal, rfid, biometric, face, erp_csv, ocr_register
  detection/              rules.py (17 rules) · ml.py (ML1, B1, ML2, graph) · risk_model.py (trained model)
                          engine.py (cases, noisy-OR) · context.py
  reconcile/              evidence strength per (person, session)
  services/               capture, qr, passkey, planner, monthly_report, digest, scheduler, mailer,
                          case_summary (LLM), evidence_pack, identity, health, workforce, geo
  routes/                 API endpoints by area
  core/                   config, security, audit (hash chain), tenancy/tenant_filter, db, timeutil
  models/entities.py      all tables
frontend/src/             pages/, components/, lib/ (api, auth, passkey)
seed/synthetic_data.py    simulated month + planted ground truth
demo-pack/                live-demo CSVs + EXPECTED_FLAGS.md
ml/artifacts/             saved model + metrics
n8n/                      email workflows
tests/ · tools/ · templates/
```

---

## 15. Judge Q&A cheat sheet

### About the idea
**Q: How is this different from a normal attendance app?**
A: A normal app *captures* attendance. We *audit* it. We sit above any capture method, compare sources against each other, and tell management where the numbers can't be trusted, with evidence.

**Q: Why not just use face recognition?**
A: Face recognition is invasive, needs cameras, struggles with lighting and crowds, and has legal and consent issues, especially with minors. Our approach gets identity assurance from **phone passkeys (biometric stays on the phone)**, device binding, and cross-checking with gate logs. A consent-gated face adapter exists if an institution wants it.

**Q: What happens if someone fakes everything?**
A: To fake us they'd have to hold the student's registered phone *and* pass its fingerprint/face lock *and* be on campus *and* have the card swiped at the gate *and* have it all consistent with the timetable. Every extra requirement makes proxying costlier than just attending. We don't claim 100%; we raise the cost and make it visible.

**Q: Do you accuse students of cheating?**
A: No. They're **flags, not verdicts**. Humans decide. Students can see their own flags and add a note.

### About ML and AI
**Q: Why didn't you use a pure ML model for everything?**
A: (1) **No labelled data**: nobody records "this was a proxy", so a pure supervised model can't be trained honestly. (2) **Explainability and due process**: a rule says "card at North Gate at 10:03, class marked at 10:02, 1.2 km apart", which an HOD can verify. A black box score can't justify a disciplinary action. (3) **Cold start**: rules work on day one. (4) **Legitimate exceptions** are logic, not statistics. So: rules for detection, statistics for behaviour change, ML where it truly adds value: **ordering the queue and separating real proxies from look-alikes**.

**Q: Where *do* you use ML?**
A: Four places: robust Z-score baselines (ML1), buddy-pair conditional lift + Louvain graph communities (B1), Isolation Forest for unusual sessions (ML2), and a **gradient-boosted risk model** that ranks cases and explains why.

**Q: Why gradient boosting?**
A: Small tabular data, mixed feature types, fast to train on a CPU, handles class imbalance, and gives feature importance for explanations. Deep learning would be overkill and unexplainable here.

**Q: Why Isolation Forest?**
A: It's unsupervised (no labels needed), works with a few features, and flags the odd one out among sessions.

**Q: Why Louvain / graph?**
A: Proxy rings (3–5 people covering for each other) are a *network* pattern, and community detection finds groups, not just pairs.

**Q: Your accuracy looks too good. Is it overfit?**
A: We test on **people the model never saw** (group split). We also ran an ablation removing history features: AUC 0.968 still. But yes, our data is synthetic, so real-world numbers will be lower. That's why reviewer decisions weigh 3× and the model retrains on real feedback. We'd rather say that than oversell.

**Q: What does the LLM do? Can it hallucinate a flag?**
A: It cannot create flags. It only rewrites already-computed evidence into plain English. Names are replaced by "Student A/B" before sending, output is forced to JSON, and **any number not in the evidence causes the answer to be thrown away**. If the API is down, the rule-based text is used.

**Q: Why Groq?**
A: Very low latency (summaries feel instant), open-weight 120B model, free tier, OpenAI-compatible API. It's optional and swappable via config.

**Q: Isn't sending data to an LLM a privacy risk?**
A: We send **pseudonymised facts only**: no names, roll numbers, or IDs. And it is optional.

### About data
**Q: What dataset did you use?**
A: A synthetic dataset we generated: two institutions (about 480 students in a college, 180 employees in a company) with timetables, gate scans, QR/portal marks, leave, and planted proxy scenarios. Reproducible with seed 42. Plus a small demo pack of CSVs for the live demo.

**Q: Why synthetic?**
A: Real attendance/identity data is protected (DPDP Act, minors), and no public labelled proxy dataset exists. Synthetic data lets us **plant known proxies and measure precision/recall**, and test legit look-alikes on demand.

**Q: How do you know it'll work on real data?**
A: The *rules* are logic and transfer directly (a card can't be in two places). The *ML ordering* needs real reviewer feedback to calibrate; the system is built to learn from it. We'd run it in shadow mode first.

**Q: What did you measure?**
A: 37 of 39 planted proxy scenarios caught; 13 of 14 legit look-alikes stayed quiet; core rules at 83–100% precision; risk model AUC 0.99 vs 0.66 for rules alone on unseen people (synthetic caveat).

### About technology
**Q: Why FastAPI?** Fast, typed, automatic API docs, and easy webhook endpoints for gate hardware.

**Q: Why PostgreSQL/Supabase?** We join events, gate logs, and sessions constantly, which is relational. We need JSON for evidence, advisory locks for schedulers, and a shared hosted DB for the team.

**Q: Why React + Vite?** Dashboard with ~20 pages and live data; React Query gives auto-refresh; Vite builds fast.

**Q: Why a PWA, not a native app?** No app-store friction; students scan and check in from the browser; works on any phone.

**Q: Why WebAuthn passkeys?** It's the standard behind phone fingerprint/Face ID logins. Biometric stays on the device; we store only a public key.

**Q: Why OCR.space and Windows OCR?** Windows' built-in OCR runs offline with no cloud call (best privacy, used on our laptops). Our server on Render runs Linux, so there we use the OCR.space API (free key). RapidOCR is an optional local engine. The teacher confirms every OCR result anyway, so OCR errors can't silently become attendance.

**Q: Why n8n for email?** The SMTP credentials stay out of our app; non-developers can edit the email workflow visually. Direct SMTP also works as a fallback.

**Q: Will it scale?** Ingest is idempotent and indexed; there's a Celery + Redis mode for queued processing; tenants are isolated; the DB is managed Postgres. We've tested at ~500 people per institution; larger load testing is future work.

**Q: What if the gate or network is down?** Gate health is monitored. If a gate shows no scans in a busy window, C1 is suppressed for that window, and system spike alarms warn admins that "rule X suddenly fired a lot, check the gate".

**Q: What if data arrives late?** Contextual rules re-run at session end and day end. If new evidence disproves a flag, the system annotates it and lowers its priority, but only a human closes it.

### About ethics and adoption
**Q: Is this surveillance?** It uses data institutions already collect (attendance, gate logs). It adds no cameras. It stores no photos. Students see their own flags. Every decision is audited.

**Q: What about students with legit reasons?** Exceptions (medical, on-duty, sports, permitted late), an event calendar, and hostel/gate coverage are all modelled and suppress flags *before* they're raised.

**Q: How does it reduce admin work?** Grouped cases instead of flags, ML-prioritised queue, auto-suppression of known-legit cases, OCR for registers, automatic monthly/daily reports, and a student self-service planner that answers "am I a defaulter?" without anyone asking the office.

**Q: What's your business model / who adopts it?** Colleges and companies as multi-tenant SaaS; works with their existing ERP/RFID/biometric through adapters, so there's no rip-and-replace.

**Q: What would you build next?** Handwriting model for register marks, signature verification, face add-on with liveness (consent-gated), BLE proximity for mid-session re-checks, ERP/LMS connectors, native app.

---

## 16. Speaking script for the panel

> **Simple version, about 2–3 minutes. Read it naturally, don't memorise it word-for-word.**

**[Opening: the problem, 20 sec]**
"Good morning. Our problem statement is PS18, attendance irregularity and proxy detection. In most colleges and companies, attendance is easy to fake: a friend scans your QR, a teacher fills the register for absent friends, an ID card is handed over. And nobody cross-checks. So the numbers can't be trusted."

**[Our idea, 25 sec]**
"We built **CheckIt**. It's not another attendance app. It sits *on top of* whatever system an institution already has, QR, paper register, RFID gate, biometric or an Excel export, and it **cross-checks them against each other**. One source can be faked. Faking all of them consistently is very hard."

**[How it works, 40 sec]**
"Here's how. Marks come in through adapters. We compare them with gate logs, device identity, location and the timetable. For example: if **one phone marks five students**, we flag it. If a student is **marked present in class but their ID card is swiped at a gate a kilometre away a minute later**, we flag it. If a **teacher marks many students present who have no gate entry or QR scan**, we flag that too and send it to the Dean, not the teacher's own department.

We use 17 rules, statistics to spot sudden behaviour change and buddy patterns, and a trained gradient-boosting model that ranks cases so reviewers see the riskiest first. Every flag comes with a one-line reason and clickable evidence."

**[Identity + AI, 25 sec]**
"For identity, students can verify with **their phone's fingerprint or face through passkeys**, and the biometric never leaves the phone. We also use an LLM, but only to **write the explanation in plain English**, with names removed first, and any answer that quotes a number not in the evidence is thrown away. The LLM never decides anything."

**[Data honesty, 20 sec]**
"We used **synthetic data** on purpose: real student data is protected under the DPDP Act, and no labelled proxy dataset exists. With synthetic data we planted known proxies and measured results: **37 of 39 planted scenarios caught**, with legitimate cases like hostel students or a gate outage correctly left alone. We're clear that real-world accuracy will be lower, which is why the system learns from reviewer decisions."

**[Transparency + workload, 25 sec]**
"The system gives **flags, not verdicts**. A human reviews each case, every action goes into a **tamper-evident, hash-chained audit log**, and students can see their own flags. To reduce workload, flags are grouped into cases, known legitimate situations are auto-cleared, registers can be photographed and read by OCR, and monthly reports are emailed automatically to the HOD."

**[Extras + close, 20 sec]**
"Beyond the problem statement we added: a **student planner** that tells each student how many classes they must attend to avoid being a defaulter, evidence packs for disciplinary committees, spike alarms, an event calendar for strikes and rain days, a duplicate-identity checker, and a company mode with timesheets.

CheckIt makes attendance **hard to fake and easy to audit**. Thank you, and we'd be happy to show it live."

### Ultra-short version (30 seconds, if time is cut)
"CheckIt sits above any attendance system and cross-checks QR, registers, gate logs, and device identity to flag proxies and teacher inflation, with evidence. A trained model ranks the riskiest cases, an LLM only explains them in plain English, humans make every decision, and everything is audited. We tested on synthetic data with planted proxies and caught 37 of 39 while leaving legitimate cases alone."

### Hand-off lines (so the team members flow)
- **Speaker 1** → problem + idea + architecture
- **Speaker 2** → detection rules, ML, LLM, data
- **Speaker 3** → live demo + extras + roadmap

---

## 17. Live demo flow (6 minutes)

1. **Problem (30 s):** proxies, forged registers, nobody cross-checks.
2. **Dashboard (30 s):** attendance %, **evidence strength** (how many independent sources back each mark), auto-suppressed legit cases.
3. **Live class (2 min):** teacher projects the rotating QR (20 s codes).
   - Phone A checks in ✓.
   - Log out, log in as a friend **on the same phone** → rejected and recorded → a **high "one device marked several people" case** appears in the queue within seconds.
   - Forward a screenshot to a phone on mobile data, wait 30 s → *expired / off-campus* signals.
4. **Review (2 min):** open a case → **evidence timeline** (class at 10:02, ID card at a far gate at 10:03). Confirm one, dismiss one with a reason. Show **Auto-suppressed** (gate down, hostel, OD, teacher roll call). Show the **teacher-inflation case routed to the Dean**.
5. **Patterns (1 min):** Buddy pairs, baseline shift, Isolation Forest anomalies.
6. **Accuracy (30 s):** planted-scenario recall, per-rule precision, legit look-alikes that stayed quiet. **Audit log: "Chain intact".**

**Bonus if time:** student view with the attendance planner; Reports → send the monthly wrap-up; evidence pack download.

### Pre-demo checklist
- [ ] Open the Render URL ~2 min before to wake the server (free tier sleeps).
- [ ] *Setup → Public URL for QR codes* = the Vercel URL.
- [ ] Phones and laptop on the same Wi-Fi (or HTTPS tunnel); allow camera + location.
- [ ] *Setup → Trust the network I'm on* and *Use this device's location as campus* from the venue.
- [ ] Demo data loaded (`demo-pack/load_demo.py college`); `EXPECTED_FLAGS.md` open as the answer key.
- [ ] Demo login password: `demo1234` (test only).
- [ ] Optional: confirm `GROQ_API_KEY` and `OCR_SPACE_API_KEY` are set on Render; if not, the app falls back gracefully (rule-based summary; offline OCR where available).
- [ ] Run `tools/eval_report.py` once so your numbers are fresh.

---

## 18. Honest limitations and roadmap

Judges respect honesty. Own these before they ask.

| Limitation | Our answer |
|---|---|
| **Synthetic data only** | Needed for privacy and ground truth. Rules transfer directly; ML needs real reviewer feedback and shadow-mode rollout. |
| **Optimistic ML scores** | Synthetic proxies are cleaner than real ones. We ran an ablation and group-split testing, and the model keeps learning from reviewer decisions. |
| **Small reviewer label count so far** | Only 2 reviewer-labelled cases in the current training set; most labels are planted ground truth. |
| **No camera-side face recognition** | Adapter and consent model exist; passkeys give identity assurance without cameras. Roadmap. |
| **Free-tier hosting** | Render sleeps when idle; warm it before the demo. |
| **Windows OCR is Windows-only** | The deployed Linux server uses OCR.space; teacher confirms every OCR result. |
| **Handwriting recognition is basic** | Reads printed/neat P/A marks; unclear cells go to the teacher. Handwriting model is on the roadmap. |
| **One friend pair trips the buddy rule** | Known edge case (1 of 14 look-alikes); reviewers dismiss it with a reason and the feedback loop learns. |
| **Large-scale load testing not done** | Architecture supports queueing (Celery/Redis); tested at ~500 people per institution. |

**Roadmap:** handwriting model for register marks · signature verification (Siamese) · face add-on with liveness (consent-gated) · BLE proximity / mid-session re-scan · ERP/LMS connectors · native app · auto-calibrated rule confidences from reviewer precision.

---

## 19. Numbers to remember

| Fact | Number |
|---|---|
| Rotating QR refresh | **20 s** (accepted in current + previous window) |
| Passkey challenge life | **180 s** |
| Rules | **17** (+ ML1, ML2, B1 = 20 detectors) |
| Planted proxy scenarios caught | **37 / 39** |
| Legit look-alikes with no false alarm | **13 / 14** |
| Core-rule precision | **83–100%** |
| Risk model ROC-AUC (unseen people) | **0.990** vs rules-only **0.656** |
| Risk model avg precision | **0.995** vs **0.860** |
| Without history features (ablation) | AUC **0.968**, AP **0.982** |
| Cases used to train | **517** (374 positive); reviewer labels weighted **3×** |
| Isolation Forest | 200 trees, 1% contamination |
| Defaulter line (configurable) | **75%** |
| Walking speed for impossible-travel | **80 m/min** |
| Clock tolerance | **±90 s** |
| Free device re-binds | **1 per 30 days** |
| People in seeded college / company | **~480 / ~180** |
| OCR on sample register | **1.3 s**, 40 rows, 32/32 P correct |
| Test functions | **55** across 13 files |
| Random seed for data | **42** |
| LLM | Groq `openai/gpt-oss-120b`, temperature 0.2, optional |
| Law referenced | **DPDP Act 2023** (India) |

---

*End of guide. Tip: print Sections 15 and 16 and keep them in hand during the presentation.*
