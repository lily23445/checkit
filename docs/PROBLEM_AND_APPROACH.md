
# Problem Statement (PS18) & Our Approach

> **Problem Statement PS18:** *AI-Based Smart Attendance Irregularity and Proxy Detection Platform*
> **Core Philosophy:** *Hard to fake. Easy to audit. Flags, not verdicts.*

---

## 1. The Problem (PS18)

Educational institutions and organizations routinely struggle with **inaccurate attendance records, proxy attendance, and heavy manual auditing overhead**. Traditional attendance tools focus strictly on *recording* a mark—not on verifying whether that mark can be trusted.

### What Goes Wrong Today

* **Easy-to-Fake Capture:** Rotating or static QR codes are forwarded over messaging apps, paper registers are signed by friends or inflated during roll call, and RFID/ID cards are handed over at campus gates.
* **Siloed Data Without Cross-Checking:** Attendance sheets, campus gate logs, timetable schedules, and identity checks live in separate silos. No system compares them automatically.
* **No Analytics for Irregular Patterns:** Traditional systems cannot detect subtle behavioral shifts, buddy-bunking rings, shared-device bursts, or impossible travel between a classroom and a gate.
* **High Administrative Overhead:** Reviewing raw attendance sheets, answering student defaulter inquiries, and compiling monthly HOD/HR reports consumes hours of staff time every week.

### What PS18 Requires

The platform must analyze three authorized data streams—**attendance records**, **entry logs**, and **identity verification information**—to deliver five core capabilities and three institutional objectives:

| Category               | PS18 Requirement                                                                                                                                                                          |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Inputs**       | Authorized attendance records · Campus/building entry logs · Identity verification signals                                                                                              |
| **Capabilities** | 1. Detect possible duplicate entries2. Flag suspicious attendance patterns3. Flag unusual attendance behavior4. Generate attendance summaries5. Support transparent attendance management |
| **Objectives**   | Improve attendance accuracy · Reduce administrative workload · Promote reliable attendance tracking                                                                                     |

---

## 2. Our Approach — The Core Reframe

Most solutions interpret "AI + proxy detection" as building yet another camera-based face-recognition attendance app. That approach requires expensive hardware, fails under poor lighting or crowds, raises serious privacy concerns (especially for minors), and forces institutions to replace systems they already own.

**CheckIt reframes the problem:** instead of replacing attendance capture, **CheckIt sits *above* any existing attendance system** as an intelligent verification, cross-referencing, and audit layer.

### Why Cross-Source Corroboration Works

No single attendance source can be trusted in isolation:

* A **QR code** can be photographed and forwarded.
* A **paper register** can be filled in by a friend or an overly lenient capturer.
* An **RFID gate card** can be passed to a classmate.

**However, faking multiple independent sources consistently at the same time is extremely hard.** CheckIt ingests every available source through lightweight adapters into one normalized event schema, compares them against gate logs, device bindings, campus network/geofence, timetables, and leave records, and scores each mark's **evidence strength** (`strong`, `moderate`, `weak`, `none`).

---

## 3. Core Design Principles

| Principle                                       | How CheckIt Implements It                                                                                                                                                                                                 |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Sits Above Capture, Never Replaces It** | Source-agnostic adapters (`QR`, `Portal + Passkey`, `RFID`, `Biometric`, `CSV/Excel`, `Register OCR`, `Face`) normalize every input into one shared event model. Institutions keep their existing workflow. |
| **Flags, Never Verdicts**                 | CheckIt never auto-punishes a student or silently alters attendance. Every alert is labeled *needs review*; only an authorized human reviewer can confirm or dismiss a case.                                            |
| **Corroboration Beats Any Single Signal** | Independent signals are combined via noisy-OR confidence (`1 - Π(1 - cᵢ)`). A single weak signal (e.g., mobile data) does not flood reviewers unless corroborated.                                                    |
| **Every Flag Explains Itself**            | Each case ships with a plain-English reason, an interactive timeline strip, clickable raw database records (`/records/:kind/:id`), and an optional grounded AI summary.                                                 |
| **Legitimate Exceptions Come First**      | Medical/on-duty leave, gate reader outages, hostel residents (unwired gates), room changes, teacher roll-call laptops, and event-calendar holidays/strikes are auto-suppressed *before* flags reach reviewers.          |
| **Workload Budget**                       | Related flags are grouped into prioritized **Cases**, ranked by a trained ML risk model, paired with bulk actions, register OCR, student self-service planning, and automated Direct SMTP reports.                  |
| **Privacy & Transparency by Default**     | Register photos are deleted immediately after OCR; WebAuthn biometrics never leave the user's phone; LLM prompts are pseudonymized; students can view and appeal their own flags; every action is hash-chained.           |

---

## 4. Multi-Layer Defense Against Proxy Attendance

To defeat real-world proxy workarounds (such as forwarding a QR code on WhatsApp within 5 seconds), CheckIt layers six independent checks rather than relying on one lock:

1. **Short-Lived Signed QR (20 s):** Server-signed HMAC-SHA256 codes checked against the server clock stop replay of old screenshots (`Q1`).
2. **Device Binding:** Accounts bind to a registered phone; one student phone marking multiple people triggers an immediate high-severity alert (`P2`, `DB1`).
3. **Network & Geofence Check:** Off-campus IPs and out-of-radius GPS coordinates add corroborating risk signals (`P3`, `C4`).
4. **Relay Latency Detection:** Scans arriving in the final seconds of a QR window from off-campus trigger relay detection (`Q2`).
5. **Gate & Physical Cross-Checks:** Marks are checked against RFID/biometric entry logs for missing campus entry (`C1`), impossible travel distance (`C2`, 80 m/min walking speed), overlapping classes (`C3`), and mid-class exits (`C6`).
6. **On-Device Passkeys (WebAuthn):** Optional fingerprint/Face ID verification proves the registered phone passed its biometric lock without any biometric template ever leaving the device.

Beyond students, CheckIt also detects **teacher/capturer inflation (`T1`)**—when manual or register marks far exceed corroborated evidence—and automatically routes those cases to **Oversight (Dean / Ops Head)** rather than the capturer's own department to prevent conflicts of interest.

---

## 5. PS18 Compliance Matrix

| #  | PS18 Requirement                                    | How CheckIt Satisfies It                                                                                                                                                                      | Primary Codebase Modules                                                                                       |
| -- | --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| 1  | **Analyze authorized attendance records**     | Multi-source ingestion normalized into `AttendanceEvent` and reconciled into one `AttendanceRecord` per `(person, session)` with evidence strength                                      | `backend/adapters/`, `backend/services/ingest.py`, `backend/reconcile/attendance_record.py`              |
| 2  | **Analyze entry logs**                        | RFID/biometric gate swipes stored as bounce-deduped `EntryLog` records and cross-checked against class attendance (`C1`, `C2`, `C5`, `C6`)                                          | `backend/adapters/rfid.py`, `backend/adapters/biometric.py`, `backend/detection/rules.py`                |
| 3  | **Analyze identity verification info**        | Signed QR, device binding (`DB1`), WebAuthn phone passkeys, biometric/OCR match-confidence checks (`P4`), and consent-gated face adapter                                                  | `backend/services/passkey.py`, `backend/services/qr.py`, `backend/adapters/face.py`                      |
| 4  | **Detect possible duplicate entries**         | Same-source duplicate marks (`P1`), shared-device multi-student marks (`P2`), overlapping sessions (`C3`), idempotent ingest keys, and roster duplicate/ghost identity checks           | `backend/detection/rules.py`, `backend/services/identity.py`                                               |
| 5  | **Flag suspicious attendance patterns**       | Asymmetric buddy-pair conditional lift (`B1`), Louvain proxy-ring community detection, Isolation Forest session anomalies (`ML2`), teacher inflation (`T1`), multi-week case clustering | `backend/detection/ml.py`, `backend/detection/engine.py`                                                   |
| 6  | **Flag unusual attendance behavior**          | Personal & cohort Robust Z-score baseline shifts (`ML1`), impossible travel (`C2`), mid-session exits (`C6`), late/left-early tracking, and system spike alarms                         | `backend/detection/ml.py`, `backend/services/health.py`                                                    |
| 7  | **Generate attendance summaries**             | Executive dashboard, session/person summaries, defaulter CSV/Excel exports, Direct SMTP monthly wrap-up & daily digest emails, grounded Groq case summaries, SHA-256 ZIP evidence packs       | `backend/services/monthly_report.py`, `digest.py`, `case_summary.py`, `evidence_pack.py`               |
| 8  | **Support transparent attendance management** | Plain-English flag reasons, clickable raw evidence drill-downs, reason-coded human decisions, append-only SHA-256 hash-chained audit log, student visibility & appeal notes                   | `backend/core/audit.py`, `frontend/src/pages/Flags.jsx`, `EvidenceRecord.jsx`, `Audit.jsx`, `Me.jsx` |
| 9  | **Improve attendance accuracy**               | Multi-source reconciliation, explicit evidence strength (`strong`/`moderate`/`weak`), auto-suppression of legit look-alikes, and late-data re-evaluation                                | `backend/reconcile/attendance_record.py`, `backend/detection/engine.py`                                    |
| 10 | **Reduce administrative workload**            | Grouped Cases (not raw flag floods), ML-prioritized review queue, auto-cleared exceptions, paper register OCR, automated SMTP reports, and student self-service attendance planner            | `backend/detection/risk_model.py`, `backend/adapters/ocr_register.py`, `backend/services/planner.py`     |
| 11 | **Promote reliable attendance tracking**      | Idempotent ingestion, gate-health outage detection, ORM-enforced multi-tenant isolation, automated unit tests & CI checks                                                                     | `backend/core/tenant_filter.py`, `backend/services/health.py`, `tests/`                                  |

---

## 6. Capabilities Beyond PS18

* **Dual Mode (Education & Organization):** One engine serves both colleges (students, classes, divisions, HOD/Dean) and enterprises (employees, shifts, sites, HR/Ops head, automated timesheets with late marks, overtime, and loss-of-pay tracking).
* **Student Self-Service Attendance Planner:** Shows current attendance %, exact classes required to stay above the 75% line (or safe to miss), and an interactive what-if slider—turning the platform into a helpful tool for students while cutting routine office inquiries.
* **Paper Register Photo/PDF OCR:** Digitizes legacy paper registers with roll-number repair (`O→0`, `I→1`), ink-density checks, zero silent guessing of "present", mandatory teacher review before saving, and instant image deletion.
* **Direct SMTP Automated Reporting:** Sends department-scoped monthly wrap-ups (with defaulter CSV attachments) and daily reviewer digests directly via SMTP without external workflow middleware.
* **What-If Threshold Preview & Spike Alarms:** Detects sudden rule spikes (e.g., an outdated campus IP range or offline gate reader) and lets admins preview threshold changes on historical data before saving.
* **Tamper-Evident Evidence Packs:** Exports a downloadable ZIP per case containing a printable summary, events CSV, flags JSON, audit trail, and SHA-256 manifest for disciplinary committees.

---

## 7. Validation Strategy & Data Honesty

### Why Synthetic Data Was Used

1. **Privacy & Legal Compliance:** Real student attendance and identity records (including minors) are protected under India's **DPDP Act 2023**.
2. **Ground-Truth Measurement:** No public labeled proxy-attendance dataset exists. Generating reproducible synthetic tenants (`seed/synthetic_data.py`, seed `42` — ~480 students and ~180 employees) with planted proxies and realistic legitimate look-alikes allows objective measurement of precision, recall, and false-positive suppression.

### Measured Benchmark Results (Seed 42)

| Metric                                                                       | Measured Result                                                       |
| ---------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| Planted proxy scenarios detected                                             | **37 / 39**                                                     |
| Legitimate look-alikes with zero false alarms                                | **13 / 14** *(1 friend pair trips B1)*                        |
| Core rule precision (`P2`, `C2`, `C3`, `T1`, `Q2`, `B1`, `C4`) | **83% – 100%**                                                 |
| Case-risk ML model (`HistGradientBoosting`, unseen people split)           | **0.990 ROC-AUC / 0.995 AP** *(vs. 0.656 / 0.860 rules-only)* |
| Ablation without personal history features                                   | **0.968 ROC-AUC / 0.982 AP**                                    |
| Register OCR (`templates/sample_register.png`, 40 rows)                    | **1.3 s**, 32/32 `P` correct, 0 false presents                |

> **Honest Limitation:** Synthetic proxy patterns are cleaner than real-world behavior, so ML metrics on synthetic data are optimistic. Deterministic rules transfer directly on day one, while the ML risk model is designed to adapt in production by weighting real reviewer Confirm/Dismiss decisions **3×** during retraining (`POST /api/ml/train`).

---

[← Back to README](../README.md) · [Next: System Architecture →](ARCHITECTURE.md)
