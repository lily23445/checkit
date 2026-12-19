
# System Architecture — CheckIt

> **File:** `docs/ARCHITECTURE.md`
> **Design Pattern:** Adapter-driven ingestion → Multi-source cross-referencing & hybrid detection → Evidence-backed human review → Hash-chained audit log.

---

## 1. High-Level System Architecture

CheckIt sits **above** any existing attendance capture stack. Every capture channel is normalized into one shared event schema, stored in PostgreSQL (Supabase), cross-checked by deterministic rules + statistical/ML detectors, reconciled for evidence strength, and surfaced in a role-based React PWA.

```mermaid
flowchart LR
    subgraph CAP["1. Capture Sources"]
        QR["Rotating Signed QR<br/>(20 s HMAC)"]
        PORTAL["Web Portal +<br/>WebAuthn Passkey"]
        RFID["RFID Gate Webhook"]
        BIO["Biometric Terminal<br/>Webhook"]
        CSV["ERP / CSV / Excel<br/>Upload"]
        OCR["Paper Register Photo / PDF<br/>(WinOCR / OCR.space / RapidOCR)"]
        FACE["Face Recognition<br/>(Optional Consent Webhook)"]
    end

    subgraph ING["2. Ingestion & API (FastAPI)"]
        ADAPT["Source Adapters<br/>Common Event Schema"]
        SEC["JWT Auth · RBAC ·<br/>HMAC Webhook Verify ·<br/>Tenant Isolation"]
        IDEM["Idempotency Keys<br/>(No Duplicate Retries)"]
    end

    subgraph STORE["3. Persistence (PostgreSQL / Supabase)"]
        DB[("Events · Entry Logs<br/>Attendance Records<br/>Flags & Cases<br/>Sessions · Exceptions<br/>Hash-Chained Audit Log")]
    end

    subgraph DET["4. Detection & Intelligence Engine"]
        R17["1. 17 Deterministic Rules<br/>(Point + Contextual + Capturer)<br/>+ Auto-Suppressions"]
        ML["2. Statistical & ML Detectors<br/>(ML1 Z-Score · B1 Buddy Lift<br/>ML2 Isolation Forest · Louvain Rings)"]
        REC["3. Evidence Reconciliation<br/>(Strong / Moderate / Weak / None)"]
        CASE["4. Case Grouping +<br/>Noisy-OR Confidence +<br/>HistGradientBoosting Risk Model"]
        LLM["5. Optional Groq LLM Wording<br/>(Pseudonymized + Grounded Check)"]
    end

    subgraph PRES["5. Presentation & Reporting (React + Vite PWA)"]
        UIQ["Review Queue &<br/>Evidence Timeline +<br/>Raw Record Drill-Down"]
        UIS["Student / Employee View &<br/>Attendance Planner"]
        UIA["Analytics · Buddy Pairs ·<br/>Setup · Timesheets · Audit"]
        MAIL["Reports & Direct SMTP<br/>(Monthly Wrap-Up + Daily Digest)"]
    end

    QR & PORTAL & RFID & BIO & CSV & OCR & FACE --> ADAPT --> SEC --> IDEM --> DB
    DB --> R17 --> ML --> REC --> CASE --> DB
    CASE -.-> LLM -.-> UIQ
    DB --> UIQ & UIS & UIA & MAIL
```

> **Diagram asset:** If using the exported slide diagram image, save it to `docs/assets/architecture.jpg` and render it as `![CheckIt Architecture](assets/architecture.jpg)`.

---

## 2. Architectural Layers

### Layer 1 — Source-Agnostic Capture Adapters (`backend/adapters/`, `backend/services/capture.py`)

Each capture method converts its native payload into a uniform `AttendanceEvent` or `EntryLog` without locking an institution into specific hardware:

* **QR & Web Portal (`services/qr.py`, `services/capture.py`):** 20-second rotating codes (`session_id.window.HMAC-SHA256`) verified against the server clock; campus geofence (`services/geo.py`) and trusted-network checks.
* **WebAuthn Passkeys (`services/passkey.py`, `routes/passkeys.py`):** Phone fingerprint/Face ID signs a single-use 180-second server challenge; biometric templates never leave the student's phone.
* **RFID & Biometric Webhooks (`adapters/rfid.py`, `adapters/biometric.py`):** HMAC-authenticated device endpoints storing gate swipes as bounce-deduplicated `EntryLog` records and terminal punches with match confidence.
* **ERP CSV / Excel Sheets (`adapters/erp_csv.py`, `routes/capture.py`):** Column mapping, preview, idempotent re-import, and back-dated edit diffing (`I1`).
* **Paper Register OCR (`adapters/ocr_register.py`, `winocr.ps1`, `inkcheck.ps1`):** Reconstructs rows from word bounding boxes, repairs common OCR roll-number confusions (`O→0`, `I→1`), checks cell ink density, requires teacher confirmation before saving, and deletes uploaded photos immediately.
* **Face Adapter (`adapters/face.py`):** Optional consent-gated webhook accepting match results only (never raw camera frames).

### Layer 2 — API, Security & Multi-Tenancy (`backend/main.py`, `backend/core/`, `backend/routes/`)

* **FastAPI Application:** Exposes versioned REST routes under `/api/*`, device ingestion under `/webhooks/*`, and auto-generated OpenAPI docs at `/docs`.
* **ORM-Level Tenant Isolation (`core/tenancy.py`, `core/tenant_filter.py`):** Every authenticated request binds to a single tenant (`Education` or `Organization` mode). SQLAlchemy query filters enforce tenant isolation automatically across all reads and writes.
* **Role-Based Access Control (`core/security.py`):** Stateless JWT authentication (12-hour expiry) with bcrypt-hashed passwords across five ordered roles: `subject < capturer < reviewer < oversight < admin`.
* **Conflict-of-Interest Routing:** Capturer inflation cases (`T1`) are routed to `oversight` (Dean / Ops Head) rather than the capturer's own department reviewer.

### Layer 3 — Hybrid Detection, Reconciliation & Intelligence (`backend/detection/`, `backend/reconcile/`, `backend/services/`)

* **Deterministic Rule Engine (`detection/rules.py`):** 17 real-time point rules, session/day-end contextual rules, and capturer rules with pre-flag suppression for legitimate exceptions (leave/OD, gate outages, hostel residents, room changes, event calendar holidays).
* **Statistical & Graph Detectors (`detection/ml.py`):** Personal/cohort Robust Z-score (`ML1`), asymmetric buddy-pair conditional lift (`B1`), Isolation Forest session anomaly detection (`ML2`), and NetworkX Louvain proxy-ring community detection.
* **Evidence Reconciliation (`reconcile/attendance_record.py`):** Consolidates multiple raw events per `(person, session)` into one `AttendanceRecord` labeled `strong` ($\ge 0.70$), `moderate` ($\ge 0.45$), `weak` ($> 0$), or `none`, plus `late` / `left_early` tracking.
* **Case Builder & Risk Ranking (`detection/engine.py`, `detection/risk_model.py`):** Groups related flags into `Case` records with noisy-OR confidence, ranks the review queue using a trained `HistGradientBoostingClassifier` (`ml/artifacts/case_risk.joblib`) weighted **3×** on human reviewer decisions, and annotates (never auto-closes) flags when late gate data arrives.
* **Grounded LLM Summarizer (`services/case_summary.py`):** Optional Groq (`openai/gpt-oss-120b`) plain-English case translator that pseudonymizes all identities before egress and discards any summary citing numbers absent from computed evidence (automatic deterministic fallback).

### Layer 4 — Audit, Reporting & Services (`backend/core/audit.py`, `backend/services/`)

* **Tamper-Evident Audit Log (`core/audit.py`):** Append-only log computing `sha256(previous_hash + row_payload)` on every review, exception, and administrative mutation with live chain-integrity verification.
* **Direct SMTP Mailer (`services/mailer.py`, `monthly_report.py`, `digest.py`, `scheduler.py`):** Sends department-scoped monthly wrap-up reports (HTML + defaulter CSV attachment) and daily reviewer digests directly over SMTP (`STARTTLS` on port `587` or `SMTP_SSL` on port `465`), protected against duplicate sends by PostgreSQL advisory locks.
* **Operational Services:** Student attendance planner (`planner.py`), SHA-256 ZIP evidence pack exporter (`evidence_pack.py`), roster duplicate/ghost identity checker (`identity.py`), rule-spike & gate-health monitor (`health.py`), and Organization timesheets (`workforce.py`).

### Layer 5 — Presentation Tier (`frontend/src/`)

* **React 18 + Vite 6 + Tailwind CSS 4 PWA:** 20 role-gated pages with TanStack React Query for live queue caching, Recharts for analytics, custom SVG visualizations (`Timeline.jsx`, `SessionMarks.jsx`, `BuddyPairs.jsx`), and installable PWA manifest/service worker for student phones.
* **Adaptive Theme System (`frontend/src/lib/theme.js`, `frontend/src/index.css`, `frontend/index.html`):** Persisted Light/Dark mode (`data-theme` attribute + `localStorage['checkit.theme']`) with zero-flash startup initialization, adaptive chart/SVG CSS variables, and pure-white QR projection contrast in `Projector.jsx`.
* **Dual Vocabulary Mode (`frontend/src/lib/mode.js`):** Adapts UI copy automatically between Education (*Student, Class, HOD, Dean*) and Organization (*Employee, Shift, HR, Ops Head*).

---

## 3. Technology Stack

| Layer                     | Technology                                                                                            | Role & Justification                                                                                     |
| ------------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| **Backend API**     | Python 3.12 · FastAPI · Pydantic v2                                                                 | Async REST/webhook API, strict payload validation, automatic Swagger UI (`/docs`)                      |
| **Database & ORM**  | PostgreSQL (Supabase) · SQLAlchemy 2 · Alembic                                                      | Relational joins across events/entry logs/sessions, JSON evidence columns, Postgres advisory locks       |
| **Auth & Identity** | PyJWT · bcrypt · `webauthn` (W3C WebAuthn)                                                        | Stateless JWT sessions, salted password hashes, on-device biometric passkeys                             |
| **ML & Analytics**  | `scikit-learn` · `networkx` · `pandas` · `numpy` · `joblib`                             | `HistGradientBoostingClassifier`, `IsolationForest`, Louvain communities; lightweight CPU inference  |
| **OCR & Documents** | Windows OCR (`winocr.ps1`) · OCR.space · RapidOCR · PyMuPDF · Pillow · `openpyxl`            | Offline local OCR on Windows, cloud OCR on Linux deployments, PDF-to-image conversion, Excel/CSV exports |
| **Optional LLM**    | Groq API (`openai/gpt-oss-120b`) via `httpx` + `truststore`                                     | Low-latency plain-English wording with pseudonymization, grounding check, and OS CA trust                |
| **Email Delivery**  | Python `smtplib` (Direct SMTP over TLS/SSL)                                                         | Zero external workflow middleware; works with Gmail App Passwords, Brevo SMTP, or institutional relays   |
| **Frontend**        | React 18 · Vite 6 · Tailwind CSS 4 · React Query · React Router 6 · Recharts · `lucide-react` | Fast modular SPA/PWA with live server state synchronization and themeable charts                         |
| **QR Capture**      | `qrcode.react` · `html5-qrcode`                                                                  | Browser-native QR projection and mobile camera scanning (no app-store install required)                  |
| **Async Scaling**   | Celery + Redis *(optional)*                                                                         | Off by default (`PROCESSING_MODE=inline`); ready via `docker-compose.yml` for high-volume campuses   |
| **Quality & CI**    | `pytest` · GitHub Actions (`.github/workflows/ci.yml`) · `scripts/check.ps1`                  | Compile check, automated backend tests, and production Vite build on every push                          |

---

## 4. Processing Modes & Deployment Topology

### Processing Modes

* **`PROCESSING_MODE=inline` (Default / Demo & Free Cloud):** Normalization, real-time rules, reconciliation, and case updates run synchronously inside the FastAPI request—zero worker infrastructure needed.
* **`PROCESSING_MODE=celery` (Scale-Out):** FastAPI enqueues detection jobs onto Redis for Celery workers (`backend/workers/celery_app.py`, `tasks.py`, `docker-compose.yml`).

### Production Cloud Topology (Zero-CORS Single Origin)

```mermaid
flowchart LR
    USER["Browsers & Student Phones<br/>(Desktop + Mobile PWA)"] -->|"HTTPS (Single Origin)"| VERCEL["Vercel<br/>React/Vite Static App<br/>vercel.json rewrites /api & /webhooks"]
    VERCEL -->|"/api/* & /webhooks/*"| RENDER["Render<br/>FastAPI Backend (render.yaml)"]
    RENDER -->|"Session Pooler (TLS)"| SUPA["Supabase<br/>Managed PostgreSQL"]
    RENDER -.->|"Optional HTTPS"| GROQ["Groq API<br/>(Pseudonymized Summaries)"]
    RENDER -.->|"Linux OCR HTTPS"| OCRS["OCR.space API"]
    RENDER -.->|"SMTP 465/587"| SMTP["Direct SMTP Server<br/>(Gmail / Brevo / College Relay)"]

```

Routing `/api/*` and `/webhooks/*` through `frontend/vercel.json` gives the browser a **single origin**, eliminating CORS issues and ensuring WebAuthn passkeys bind reliably to one Relying Party domain.

---

## 5. Security, Privacy & Isolation Architecture

* **Authentication & Transport:** JWT bearer tokens (12 h), bcrypt password hashing, constant-time HMAC-SHA256 verification for QR codes and hardware webhooks.
* **Tenant Isolation:** Verified by `tools/check_tenant_isolation.py`; ORM session hooks guarantee no cross-tenant data leakage between institutions.
* **Privacy by Design (DPDP Act 2023 Aligned):**
* Register photos/PDFs are processed in memory/temp files and discarded immediately after OCR.
* WebAuthn passkeys store only a public key credential on the server; biometric data never leaves the phone.
* Face adapter requires explicit recorded consent (plus guardian consent for minors) and accepts only match metadata.
* Groq LLM prompts strip names, roll numbers, and internal IDs before leaving the backend.
* **Immutability:** Cases cannot be deleted; reopening is audited; reviewer confirmations never silently overwrite attendance records.
* **Time Handling:** All timestamps are persisted in UTC (`core/timeutil.py`) and rendered in tenant local timezone (e.g., `Asia/Kolkata`), including overnight shifts.

---

## 6. Repository & Module Map

```text
checkit/
├── backend/
│   ├── main.py                    # FastAPI app bootstrap & router registration
│   ├── adapters/                  # biometric.py, erp_csv.py, face.py, ocr_register.py, rfid.py, winocr.ps1, inkcheck.ps1
│   ├── core/                      # audit.py, config.py, db.py, dbtypes.py, security.py, tenancy.py, tenant_filter.py, timeutil.py
│   ├── detection/                 # rules.py (17 rules), ml.py (ML1/B1/ML2/Louvain), risk_model.py, engine.py, context.py, types.py
│   ├── models/entities.py         # SQLAlchemy 2 relational schema (~25 tables)
│   ├── reconcile/                 # attendance_record.py (evidence strength + late/left_early)
│   ├── routes/                    # analytics, auth, capture, common, events, flags, misc, passkeys, people, reports, sessions, setup, workforce
│   ├── schemas/__init__.py        # Pydantic v2 request/response schemas
│   ├── services/                  # capture, case_summary, digest, evidence_pack, geo, health, identity, ingest, mailer,
│   │                              # monthly_report, passkey, pipeline, planner, qr, scheduler, workforce
│   └── workers/                   # Optional Celery + Redis workers (celery_app.py, tasks.py)
├── frontend/
│   ├── index.html                 # Zero-flash data-theme bootstrap + PWA metadata
│   ├── vercel.json                # Production /api and /webhooks proxy rewrites
│   ├── public/                    # logo.png, manifest.webmanifest, sw.js, app icons
│   └── src/
│       ├── App.jsx                # Role-aware router across 20 pages
│       ├── index.css              # Tailwind v4 Light/Dark design tokens & chart CSS variables
│       ├── lib/                   # api.js, auth.jsx, format.js, mode.js, passkey.js, theme.js
│       ├── components/            # Layout, ui, Timeline, SessionMarks, MonthlyWrapUp, AttendancePlanner,
│       │                          # AttendanceView, EventCalendar, IdentityCheck, PasskeyAdmin, TimesheetCard, WhatIfPanel
│       └── pages/                 # Landing, Login, Dashboard, Flags, EvidenceRecord, Sessions, SessionDetail,
│                                  # People, PersonDetail, Capture, Projector, Checkin, Me, Exceptions,
│                                  # BuddyPairs, Analytics, Reports, Timesheets, Setup, Audit
├── ml/artifacts/                  # Trained case_risk.joblib + case_risk_metrics.json
├── seed/synthetic_data.py         # Reproducible College + Company generator (seed 42) + planted ground truth
├── demo-pack/                     # Live-demo CSVs (college/ & company/), load_demo.py, EXPECTED_FLAGS.md
├── templates/                     # Sample CSVs + sample_register.png for OCR testing
├── tests/                         # Automated pytest suite (11 test modules + conftest.py)
├── tools/                         # eval_report.py, live_demo_test.py, send_rfid.py, test_ml_ocr.py, check_tenant_isolation.py
├── scripts/check.ps1              # Local compile + test + build gate
├── docs/                          # Modular technical documentation (PROBLEM_AND_APPROACH, ARCHITECTURE, WORKFLOW, DATA_FLOW, SCREENSHOTS)
├── docker-compose.yml             # Optional PostgreSQL + Redis + Celery stack
├── render.yaml                    # Render backend deployment blueprint
└── start.ps1                      # One-command local Windows launcher

```

---

[← Previous: Problem &amp; Approach](https://www.google.com/search?q=PROBLEM_AND_APPROACH.md) · [suspicious link removed] · [Next: Operational Workflow →](WORKFLOW.md)

```

```
