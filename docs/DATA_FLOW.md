
```markdown
# Data Flow & Detection Pipeline — CheckIt

> **File:** `docs/DATA_FLOW.md`  
> **Scope:** Level-1 Data Flow Diagram (DFD), normalized event schema, hybrid detection math (17 rules + statistics + ML + graph), evidence reconciliation, grounded LLM data-safety flow, Direct SMTP reporting, and the SHA-256 hash-chained audit trail.

---

## 1. Level-1 Data Flow Diagram (DFD)

```mermaid
flowchart LR
    %% External Entities
    EXT_STU["Student / Employee<br/>(Phone Check-In & Self-Service)"]
    EXT_TCH["Teacher / Shift Lead<br/>(QR · Register Photo · CSV/Excel)"]
    EXT_GATE["Gate / Biometric<br/>(RFID & Terminal Webhooks)"]
    EXT_ERP["ERP / Admin<br/>(Roster · Timetable · Exports)"]
    EXT_REV["Reviewer / HOD / Dean<br/>(Human-in-the-Loop Decisions)"]
    EXT_LLM["Groq LLM API<br/>(Optional Wording Only)"]
    EXT_SMTP["Direct SMTP Server<br/>(Gmail / Brevo / Relay)"]

    %% Processes
    P1(("1.0<br/>Capture &<br/>Normalize"))
    P2(("2.0<br/>Detect<br/>Irregularities"))
    P3(("3.0<br/>Reconcile &<br/>Build Cases"))
    P4(("4.0<br/>Review, Report<br/>& Audit"))

    %% Data Stores
    D1[("D1: Events &<br/>Entry Logs")]
    D2[("D2: Records,<br/>Flags & Cases")]
    D3[("D3: Hash-Chained<br/>Audit Log")]

    %% Inputs to 1.0
    EXT_STU -->|"QR / Portal / Passkey"| P1
    EXT_TCH -->|"QR Session / Register / Sheet"| P1
    EXT_GATE -->|"HMAC Gate & Biometric Swipes"| P1
    EXT_ERP -->|"Roster / Timetable / CSV"| P1

    %% Process 1.0 -> D1 -> Process 2.0
    P1 -->|"Normalized Events<br/>& Entry Logs (Idempotent)"| D1
    D1 -->|"Day Context + History"| P2

    %% Process 2.0 -> Process 3.0 -> D2
    P2 -->|"Raw Flags +<br/>Suppressions + ML Signals"| P3
    D1 -->|"Corroborating Signals"| P3
    P3 -->|"AttendanceRecords (Strength)<br/>+ Ranked Cases"| D2

    %% Process 3.0 / 4.0 <-> External Consumers
    D2 -->|"Prioritized Queue +<br/>Evidence Links"| P4
    D1 -->|"Raw Record Drill-Down"| P4
    P4 -.->|"Pseudonymized Facts Only"| EXT_LLM
    EXT_LLM -.->|"Grounded JSON Summary"| P4
    P4 -->|"Queue · Timeline · Evidence Pack"| EXT_REV
    EXT_REV -->|"Confirm / Dismiss + Reason"| P4
    P4 -->|"Monthly Wrap-Up + Digest"| EXT_SMTP
    P4 -->|"Attendance % + Planner + Own Flags"| EXT_STU

    %% Audit & Feedback Loop
    P4 -->|"Append SHA-256 Chained Entry"| D3
    P4 -.->|"Reviewer Labels (3× Weight)<br/>Retrain Risk Model"| P3
```

---

## 2. Stage 1 — Ingestion & Normalization (`D1`)

All capture sources pass through source adapters (`backend/adapters/`, `backend/services/capture.py`, `backend/services/ingest.py`) into two primary append-oriented stores:

### 2.1 Normalized `AttendanceEvent` Schema

| Field                         | Type / Format          | Purpose                                                                                                                                                 |
| ----------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`, `tenant_id`         | String (UUID/prefixed) | Primary key and ORM-enforced multi-tenant isolation                                                                                                     |
| `person_id`, `session_id` | Foreign keys           | Links the mark to a specific subject and scheduled class/shift                                                                                          |
| `ts`, `received_at`       | UTC `datetime`       | Authoritative event time and server arrival time (rendered in tenant timezone)                                                                          |
| `source`                    | Enum string            | `qr`, `portal`, `rfid`, `biometric`, `csv`, `ocr`, `face`, `manual`                                                                     |
| `device_fp`                 | String                 | Client device fingerprint (or `capturer-{user_id}` for teacher roll call)                                                                             |
| `raw_confidence`            | Float (`0.0 – 1.0`) | Biometric/face match confidence or OCR roll/name match score                                                                                            |
| `accepted`                  | Boolean                | **Rejected attempts** (`expired`, `invalid_signature`, `device_bound_other`) are still stored (`accepted=False`) as forensic evidence     |
| `source_metadata`           | JSON                   | `ip`, `on_campus_network`, `geo`, `geo_distance_m`, `inside_geofence`, `geo_usable`, `code_age_s`, `passkey_verified`, rejection reason |
| `idempotency_key`           | Unique string          | Prevents network retries or repeated CSV uploads from creating duplicate events                                                                         |

### 2.2 Separate `EntryLog` Store

* RFID gate swipes (`adapters/rfid.py`) and gate-mounted biometric punches (`adapters/biometric.py`) write to `EntryLog` (`person_id`, `gate_id`, `direction: in|out`, `ts`), **not** `AttendanceEvent`, because a campus gate swipe does not specify a class.
* Rapid repeat card taps are bounce-deduplicated before persistence.

### 2.3 Paper Register OCR Data Flow (`backend/adapters/ocr_register.py`)

```mermaid
flowchart LR
    UP["Photo / PDF Upload<br/>(POST /api/capture/register/upload)"] --> PDF["PDF -> JPEG Pages<br/>(PyMuPDF, if PDF)"]
    PDF --> ENG["OCR Word Boxes<br/>OCR.space (<950 KB, Overlay)<br/>or WinOCR / RapidOCR"]
    ENG --> ROW["Cluster Words into Rows<br/>by Y-Coordinate"]
    ROW --> MATCH["Match Roster<br/>Roll Repair (O->0, I->1, S->5, B->8)<br/>or Name Fallback"]
    MATCH --> MARK["Read P/A Mark +<br/>Ink Density Check (inkcheck.ps1)<br/>(Never Guesses Present)"]
    MARK --> DEL["Delete Uploaded File<br/>Immediately"]
    DEL --> PREV["Teacher Preview Modal<br/>(Nothing Saved Yet)"]
    PREV -->|"POST /confirm"| DB["Write AttendanceEvent<br/>(source='ocr', raw_confidence)"]

```

---

## 3. Stage 2 — Hybrid Detection Pipeline (`backend/detection/`)

Detection runs in two synchronized tracks (`PROCESSING_MODE=inline` by default, or queued via Celery/Redis when `PROCESSING_MODE=celery`):

### 3.1 Track A — 17 Deterministic Rules (`backend/detection/rules.py`)

**Real-Time Point Rules** *(run immediately on event ingest)*:

| Rule          | Signal Label                          | Trigger Condition                                                                                                 |
| ------------- | ------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| **P1**  | Duplicate marking attempt             | Same person + same session marked $\ge 2\times$ by the *same* source (different sources = corroboration)      |
| **P2**  | One device marked several people      | Student device marks $\ge 2$ people in one session or $\ge 3$ within `120 s` (excludes `capturer_device`) |
| **P3**  | Marked from outside campus network    | Client IP outside trusted campus CIDRs (weak signal; persisted only when corroborated on the same person-day)     |
| **P4**  | Low identity-verification confidence  | Biometric, face, or OCR match confidence `< 0.80`                                                               |
| **P5**  | Marked outside session time           | Outside `[start - 15 min, end]` (suppressed for permitted-late exceptions)                                      |
| **Q1**  | Invalid or replayed QR code           | Invalid HMAC signature, expired window, future clock skew, or reused token                                        |
| **Q2**  | Late code use from off-campus         | QR scanned in final seconds of validity window from off-campus network/geofence (relay latency)                   |
| **DB1** | Marked from unregistered device       | Device not bound to the student after exceeding free re-binds (`1 per 30 days`)                                 |
| **I1**  | Attendance changed long after session | ERP/CSV re-import flips `absent → present` more than `24 h` after session end                                |

**Contextual & Capturer Rules** *(run at session-end & day-end to accommodate late gate logs)*:

| Rule         | Signal Label                      | Trigger Condition                                                                                                                      |
| ------------ | --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| **C1** | Present in class, no campus entry | Marked present with zero gate `in` scans that day (suppressed if gate down, hostel resident, or remote class)                        |
| **C2** | Impossible travel                 | Class mark vs. gate swipe exceeds physical walking speed (`80 m/min`) between room and gate coordinates                              |
| **C3** | Present in overlapping sessions   | Marked present in two sessions overlapping by `> 5 min`                                                                              |
| **C4** | Check-in location far from campus | GPS distance `> campus_radius + 300 m` (ignored when GPS accuracy is poor)                                                           |
| **C5** | Entered campus, attended nothing  | Gate `in` swipe with zero class marks across a full scheduled day (card-passing indicator)                                           |
| **C6** | Left campus during session        | Gate `out` scan mid-class while marked present, with no subsequent re-entry                                                          |
| **T1** | Session marked far above evidence | Manual/register session where `(marked - corroborated) / enrolled` is high and $\ge 5$ people (**routed to Dean/Oversight**) |
| **O1** | Missing exit punch                | Organization mode: `in` punch without matching `out` punch for `> 14 h`                                                          |

### 3.2 Pre-Flag Auto-Suppression Layer

Before a flag enters the open review queue, CheckIt checks contextual truth tables and moves legitimate look-alikes to the **Auto-cleared** tab:

* **Gate Reader Outage:** Zero scans during a busy window suppresses `C1` and triggers a System Health alarm (`services/health.py`).
* **Hostel Residents:** Unwired hostel gates suppress `C1` and apply hostel evidence weighting.
* **Approved Exceptions & Event Calendar:** Medical leave, on-duty, sports, permitted-late, room changes, and institutional strike/rain/festival dates suppress matching rules.
* **Capturer Devices & Mobile Data:** Teacher roll-call devices are exempt from `P2`; standalone `P3` never fires alone.

### 3.3 Track B — Statistical, Unsupervised ML & Graph Detectors (`backend/detection/ml.py`)

| Detector        | Algorithm                                              | What It Computes                                                                                                                                                                                   |
| --------------- | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **ML1**   | Robust Z-score (`median / MAD`)                      | Compares a person's recent week against their own historical baseline and cohort (cold-start guard: $\ge 8$ sessions) to catch sudden jumps to 100% unsupported attendance                       |
| **B1**    | Asymmetric Buddy-Pair Lift                             | Measures how much more often Person A is *present without gate evidence* when Person B is present vs. absent; honest friend pairs sitting together have $\text{lift} \approx 1$ and stay quiet |
| **ML2**   | Isolation Forest (`200` trees, `1%` contamination) | Unsupervised session-level anomaly detection over aggregated session feature vectors                                                                                                               |
| **Graph** | Louvain Community Detection (`networkx`)             | Clusters strong buddy-pair edges into multi-student proxy rings rendered on `BuddyPairs.jsx`                                                                                                     |

---

## 4. Stage 3 — Evidence Reconciliation, Case Building & Risk Ranking (`D2`)

### 4.1 Evidence-Strength Reconciliation (`backend/reconcile/attendance_record.py`)

Multiple raw events for the same `(person_id, session_id)` are reconciled into a single `AttendanceRecord` with an additive evidence score and `late` / `left_early` status:

| Evidence Component                  | Score Contribution                                                                                                   |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| Best capture source                 | Biometric / Face `+0.60` · QR `+0.40` · Manual `+0.40` · OCR `+0.35` · Portal `+0.30` · CSV `+0.30` |
| Campus gate `in` before class end | `+0.35` *(hostel resident: `+0.15`)*                                                                           |
| On trusted campus network           | `+0.15`                                                                                                            |
| Inside campus geofence              | `+0.10` *(outside geofence: penalty)*                                                                            |
| WebAuthn passkey confirmed          | `+0.20`                                                                                                            |

**Evidence Bands:** `strong` ($\ge 0.70$) · `moderate` ($\ge 0.45$) · `weak` ($> 0.0$) · `none` ($0.0$).

### 4.2 Case Grouping, Noisy-OR Confidence & Late Data (`backend/detection/engine.py`)

* Related flags (same person-day, shared device burst, or buddy pattern) group into a single **`Case` (`flag_case`)** so reviewers never face raw flag floods.
* Independent signal confidences combine via **noisy-OR**:

$$
C_{\text{case}} = 1 - \prod_{i=1}^{k}(1 - c_i)
$$

* **Severity Mapping:** `high` if $C_{\text{case}} \ge 0.80$ (or corroborated base-high rule), `medium` if $\ge 0.50$, else `low`.
* **Late-Data Re-Evaluation:** If a delayed gate scan arrives after a case was opened and disproves a flag, the engine **annotates** the case with the new evidence and lowers its priority—it never auto-closes a case without human review.

### 4.3 Trained Case-Risk Model (`backend/detection/risk_model.py`)

* **Model:** `HistGradientBoostingClassifier` persisted to `ml/artifacts/case_risk.joblib` (metrics in `ml/artifacts/case_risk_metrics.json`).
* **Input Vector (24 features):** Confidence values for all 20 rule/ML signals plus contextual features (flag count, distinct rule count, people involved, noisy-OR confidence, max severity, multi-week flag, prior flag days, overall attendance rate, share of weak evidence that day, classes marked that day, gate entries that day, hostel status).
* **Training Labels & Adaptation:** Priority order: **(1) Human reviewer decisions (`confirm=1`, `dismiss=0`) weighted 3×**, (2) synthetic planted ground truth, (3) unlabeled rule noise (`0`).
* **Role in Pipeline:** Outputs `ml_score` (queue ordering) and `ml_explanation` (top feature contributions). **Never modifies attendance or closes a case.**
* **Holdout Benchmark (`GroupShuffleSplit` by person, unseen subjects, 517 cases / 131 test cases):**
* Trained model: **0.990 ROC-AUC**, **0.995 AP**, **0.979 Precision@94** (vs. rules-only **0.656 ROC-AUC**, **0.860 AP**, **0.787 Precision@94**).
* Ablation without personal history features: **0.968 ROC-AUC**, **0.982 AP**, **0.979 Precision@94**.

---

## 5. Stage 4 — Grounded LLM Flow, Drill-Downs, SMTP & Audit Chain (`D3`)

### 5.1 Privacy-Safe Grounded LLM Summarizer (`backend/services/case_summary.py`)

```mermaid
flowchart LR
    FACTS["Computed Case Facts<br/>(Flags, Timestamps, Distances,<br/>ML Explanation)"] --> PSEUDO["1. Pseudonymize<br/>Names & Roll IDs -><br/>Student A / B / C"]
    PSEUDO --> GROQ["2. Groq API (Optional)<br/>openai/gpt-oss-120b<br/>temp=0.2 · Strict JSON"]
    GROQ --> CHECK{"3. Numeric Grounding<br/>Check: Every number<br/>in sent facts?"}
    CHECK -->|"Pass"| RESTORE["4. Restore Real Names<br/>& Cache per Case Version"]
    CHECK -->|"Fail / Timeout /<br/>No API Key"| FALLBACK["Deterministic Rule-Based<br/>Summary Fallback"]
    RESTORE --> UI["Flags.jsx Drawer<br/>(Summary · Next Step · Caution)"]
    FALLBACK --> UI

```

### 5.2 Clickable Raw Evidence Drill-Down (`backend/routes/events.py`, `EvidenceRecord.jsx`)

* Every Timeline dot (`Timeline.jsx`) and raw evidence row (`Flags.jsx`) links directly to `/records/:kind/:id` (`kind ∈ {event, entry}`).
* `GET /api/evidence/{kind}/{record_id}` verifies staff/reviewer JWT + tenant scope (returning `404` on missing or cross-tenant IDs), returns the exact raw database row (`ip`, `on_campus_network`, `geo_distance_m`, `device_fp`, `accepted`), and provides direct links to `/people/:pid` and `/sessions/:sid`.

### 5.3 Direct SMTP Delivery Flow (`backend/services/mailer.py`, `scheduler.py`)

* `monthly_report.py` and `digest.py` render department-scoped HTML + defaulter CSV attachments from reconciled `AttendanceRecord` rows.
* Scheduled runs acquire a **PostgreSQL advisory lock** and verify prior audit entries so reports never double-send.
* `mailer.send()` connects directly to `SMTP_HOST` (`SMTP_SSL` on port `465` or `SMTP` + `STARTTLS` on port `587`) using `.env` credentials—zero external webhook intermediary.

### 5.4 Tamper-Evident Audit Hash Chain (`backend/core/audit.py`, `D3`)

* Every reviewer decision, case reopen, exception approval, passkey reset, and report dispatch appends an immutable row to `AuditLog`:

$$
H_n = \text{SHA-256}(H_{n-1} \parallel \text{canonical\_json}(\text{actor}, \text{action}, \text{entity}, \text{before}, \text{after}, \text{ts}))
$$

* `GET /api/audit/verify` recomputes the entire chain and surfaces **`Chain intact`** (or pinpoints any tampered row) on `Audit.jsx`.
* Case **Evidence Packs** (`services/evidence_pack.py`) bundle the printable summary, events CSV, flags JSON, audit trail, and a per-file `SHA-256` manifest into one verifiable ZIP archive.

---

[← Previous: Operational Workflow](WORKFLOW.md) · [suspicious link removed] · [Next: Screenshots &amp; Outputs →](SCREENSHOTS.md)

```

```

---

## 2. Stage 1 — Ingestion & Normalization (`D1`)

All capture sources pass through source adapters (`backend/adapters/`, `backend/services/capture.py`, `backend/services/ingest.py`) into two primary append-oriented stores:

### 2.1 Normalized `AttendanceEvent` Schema

| Field                         | Type / Format          | Purpose                                                                                                                                                 |
| ----------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`, `tenant_id`         | String (UUID/prefixed) | Primary key and ORM-enforced multi-tenant isolation                                                                                                     |
| `person_id`, `session_id` | Foreign keys           | Links the mark to a specific subject and scheduled class/shift                                                                                          |
| `ts`, `received_at`       | UTC `datetime`       | Authoritative event time and server arrival time (rendered in tenant timezone)                                                                          |
| `source`                    | Enum string            | `qr`, `portal`, `rfid`, `biometric`, `csv`, `ocr`, `face`, `manual`                                                                     |
| `device_fp`                 | String                 | Client device fingerprint (or `capturer-{user_id}` for teacher roll call)                                                                             |
| `raw_confidence`            | Float (`0.0 – 1.0`) | Biometric/face match confidence or OCR roll/name match score                                                                                            |
| `accepted`                  | Boolean                | **Rejected attempts** (`expired`, `invalid_signature`, `device_bound_other`) are still stored (`accepted=False`) as forensic evidence     |
| `source_metadata`           | JSON                   | `ip`, `on_campus_network`, `geo`, `geo_distance_m`, `inside_geofence`, `geo_usable`, `code_age_s`, `passkey_verified`, rejection reason |
| `idempotency_key`           | Unique string          | Prevents network retries or repeated CSV uploads from creating duplicate events                                                                         |

### 2.2 Separate `EntryLog` Store

* RFID gate swipes (`adapters/rfid.py`) and gate-mounted biometric punches (`adapters/biometric.py`) write to `EntryLog` (`person_id`, `gate_id`, `direction: in|out`, `ts`), **not** `AttendanceEvent`, because a campus gate swipe does not specify a class.
* Rapid repeat card taps are bounce-deduplicated before persistence.

### 2.3 Paper Register OCR Data Flow (`backend/adapters/ocr_register.py`)

```mermaid
flowchart LR
    UP["Photo / PDF Upload<br/>(POST /api/capture/register/upload)"] --> PDF["PDF -> JPEG Pages<br/>(PyMuPDF, if PDF)"]
    PDF --> ENG["OCR Word Boxes<br/>OCR.space (<950 KB, Overlay)<br/>or WinOCR / RapidOCR"]
    ENG --> ROW["Cluster Words into Rows<br/>by Y-Coordinate"]
    ROW --> MATCH["Match Roster<br/>Roll Repair (O->0, I->1, S->5, B->8)<br/>or Name Fallback"]
    MATCH --> MARK["Read P/A Mark +<br/>Ink Density Check (inkcheck.ps1)<br/>(Never Guesses Present)"]
    MARK --> DEL["Delete Uploaded File<br/>Immediately"]
    DEL --> PREV["Teacher Preview Modal<br/>(Nothing Saved Yet)"]
    PREV -->|"POST /confirm"| DB["Write AttendanceEvent<br/>(source='ocr', raw_confidence)"]

```

---

## 3. Stage 2 — Hybrid Detection Pipeline (`backend/detection/`)

Detection runs in two synchronized tracks (`PROCESSING_MODE=inline` by default, or queued via Celery/Redis when `PROCESSING_MODE=celery`):

### 3.1 Track A — 17 Deterministic Rules (`backend/detection/rules.py`)

**Real-Time Point Rules** *(run immediately on event ingest)*:

| Rule          | Signal Label                          | Trigger Condition                                                                                                 |
| ------------- | ------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| **P1**  | Duplicate marking attempt             | Same person + same session marked $\ge 2\times$ by the *same* source (different sources = corroboration)      |
| **P2**  | One device marked several people      | Student device marks $\ge 2$ people in one session or $\ge 3$ within `120 s` (excludes `capturer_device`) |
| **P3**  | Marked from outside campus network    | Client IP outside trusted campus CIDRs (weak signal; persisted only when corroborated on the same person-day)     |
| **P4**  | Low identity-verification confidence  | Biometric, face, or OCR match confidence `< 0.80`                                                               |
| **P5**  | Marked outside session time           | Outside `[start - 15 min, end]` (suppressed for permitted-late exceptions)                                      |
| **Q1**  | Invalid or replayed QR code           | Invalid HMAC signature, expired window, future clock skew, or reused token                                        |
| **Q2**  | Late code use from off-campus         | QR scanned in final seconds of validity window from off-campus network/geofence (relay latency)                   |
| **DB1** | Marked from unregistered device       | Device not bound to the student after exceeding free re-binds (`1 per 30 days`)                                 |
| **I1**  | Attendance changed long after session | ERP/CSV re-import flips `absent → present` more than `24 h` after session end                                |

**Contextual & Capturer Rules** *(run at session-end & day-end to accommodate late gate logs)*:

| Rule         | Signal Label                      | Trigger Condition                                                                                                                      |
| ------------ | --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| **C1** | Present in class, no campus entry | Marked present with zero gate `in` scans that day (suppressed if gate down, hostel resident, or remote class)                        |
| **C2** | Impossible travel                 | Class mark vs. gate swipe exceeds physical walking speed (`80 m/min`) between room and gate coordinates                              |
| **C3** | Present in overlapping sessions   | Marked present in two sessions overlapping by `> 5 min`                                                                              |
| **C4** | Check-in location far from campus | GPS distance `> campus_radius + 300 m` (ignored when GPS accuracy is poor)                                                           |
| **C5** | Entered campus, attended nothing  | Gate `in` swipe with zero class marks across a full scheduled day (card-passing indicator)                                           |
| **C6** | Left campus during session        | Gate `out` scan mid-class while marked present, with no subsequent re-entry                                                          |
| **T1** | Session marked far above evidence | Manual/register session where `(marked - corroborated) / enrolled` is high and $\ge 5$ people (**routed to Dean/Oversight**) |
| **O1** | Missing exit punch                | Organization mode: `in` punch without matching `out` punch for `> 14 h`                                                          |

### 3.2 Pre-Flag Auto-Suppression Layer

Before a flag enters the open review queue, CheckIt checks contextual truth tables and moves legitimate look-alikes to the **Auto-cleared** tab:

* **Gate Reader Outage:** Zero scans during a busy window suppresses `C1` and triggers a System Health alarm (`services/health.py`).
* **Hostel Residents:** Unwired hostel gates suppress `C1` and apply hostel evidence weighting.
* **Approved Exceptions & Event Calendar:** Medical leave, on-duty, sports, permitted-late, room changes, and institutional strike/rain/festival dates suppress matching rules.
* **Capturer Devices & Mobile Data:** Teacher roll-call devices are exempt from `P2`; standalone `P3` never fires alone.

### 3.3 Track B — Statistical, Unsupervised ML & Graph Detectors (`backend/detection/ml.py`)

| Detector        | Algorithm                                              | What It Computes                                                                                                                                                                                   |
| --------------- | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **ML1**   | Robust Z-score (`median / MAD`)                      | Compares a person's recent week against their own historical baseline and cohort (cold-start guard: $\ge 8$ sessions) to catch sudden jumps to 100% unsupported attendance                       |
| **B1**    | Asymmetric Buddy-Pair Lift                             | Measures how much more often Person A is *present without gate evidence* when Person B is present vs. absent; honest friend pairs sitting together have $\text{lift} \approx 1$ and stay quiet |
| **ML2**   | Isolation Forest (`200` trees, `1%` contamination) | Unsupervised session-level anomaly detection over aggregated session feature vectors                                                                                                               |
| **Graph** | Louvain Community Detection (`networkx`)             | Clusters strong buddy-pair edges into multi-student proxy rings rendered on `BuddyPairs.jsx`                                                                                                     |

---

## 4. Stage 3 — Evidence Reconciliation, Case Building & Risk Ranking (`D2`)

### 4.1 Evidence-Strength Reconciliation (`backend/reconcile/attendance_record.py`)

Multiple raw events for the same `(person_id, session_id)` are reconciled into a single `AttendanceRecord` with an additive evidence score and `late` / `left_early` status:

| Evidence Component                  | Score Contribution                                                                                                   |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| Best capture source                 | Biometric / Face `+0.60` · QR `+0.40` · Manual `+0.40` · OCR `+0.35` · Portal `+0.30` · CSV `+0.30` |
| Campus gate `in` before class end | `+0.35` *(hostel resident: `+0.15`)*                                                                           |
| On trusted campus network           | `+0.15`                                                                                                            |
| Inside campus geofence              | `+0.10` *(outside geofence: penalty)*                                                                            |
| WebAuthn passkey confirmed          | `+0.20`                                                                                                            |

**Evidence Bands:** `strong` ($\ge 0.70$) · `moderate` ($\ge 0.45$) · `weak` ($> 0.0$) · `none` ($0.0$).

### 4.2 Case Grouping, Noisy-OR Confidence & Late Data (`backend/detection/engine.py`)

* Related flags (same person-day, shared device burst, or buddy pattern) group into a single **`Case` (`flag_case`)** so reviewers never face raw flag floods.
* Independent signal confidences combine via **noisy-OR**:

$$
C_{\text{case}} = 1 - \prod_{i=1}^{k}(1 - c_i)
$$

* **Severity Mapping:** `high` if $C_{\text{case}} \ge 0.80$ (or corroborated base-high rule), `medium` if $\ge 0.50$, else `low`.
* **Late-Data Re-Evaluation:** If a delayed gate scan arrives after a case was opened and disproves a flag, the engine **annotates** the case with the new evidence and lowers its priority—it never auto-closes a case without human review.

### 4.3 Trained Case-Risk Model (`backend/detection/risk_model.py`)

* **Model:** `HistGradientBoostingClassifier` persisted to `ml/artifacts/case_risk.joblib` (metrics in `ml/artifacts/case_risk_metrics.json`).
* **Input Vector (24 features):** Confidence values for all 20 rule/ML signals plus contextual features (flag count, distinct rule count, people involved, noisy-OR confidence, max severity, multi-week flag, prior flag days, overall attendance rate, share of weak evidence that day, classes marked that day, gate entries that day, hostel status).
* **Training Labels & Adaptation:** Priority order: **(1) Human reviewer decisions (`confirm=1`, `dismiss=0`) weighted 3×**, (2) synthetic planted ground truth, (3) unlabeled rule noise (`0`).
* **Role in Pipeline:** Outputs `ml_score` (queue ordering) and `ml_explanation` (top feature contributions). **Never modifies attendance or closes a case.**
* **Holdout Benchmark (`GroupShuffleSplit` by person, unseen subjects, 517 cases / 131 test cases):**
* Trained model: **0.990 ROC-AUC**, **0.995 AP**, **0.979 Precision@94** (vs. rules-only **0.656 ROC-AUC**, **0.860 AP**, **0.787 Precision@94**).
* Ablation without personal history features: **0.968 ROC-AUC**, **0.982 AP**, **0.979 Precision@94**.

---

## 5. Stage 4 — Grounded LLM Flow, Drill-Downs, SMTP & Audit Chain (`D3`)

### 5.1 Privacy-Safe Grounded LLM Summarizer (`backend/services/case_summary.py`)

```mermaid
flowchart LR
    FACTS["Computed Case Facts<br/>(Flags, Timestamps, Distances,<br/>ML Explanation)"] --> PSEUDO["1. Pseudonymize<br/>Names & Roll IDs -><br/>Student A / B / C"]
    PSEUDO --> GROQ["2. Groq API (Optional)<br/>openai/gpt-oss-120b<br/>temp=0.2 · Strict JSON"]
    GROQ --> CHECK{"3. Numeric Grounding<br/>Check: Every number<br/>in sent facts?"}
    CHECK -->|"Pass"| RESTORE["4. Restore Real Names<br/>& Cache per Case Version"]
    CHECK -->|"Fail / Timeout /<br/>No API Key"| FALLBACK["Deterministic Rule-Based<br/>Summary Fallback"]
    RESTORE --> UI["Flags.jsx Drawer<br/>(Summary · Next Step · Caution)"]
    FALLBACK --> UI

```

### 5.2 Clickable Raw Evidence Drill-Down (`backend/routes/events.py`, `EvidenceRecord.jsx`)

* Every Timeline dot (`Timeline.jsx`) and raw evidence row (`Flags.jsx`) links directly to `/records/:kind/:id` (`kind ∈ {event, entry}`).
* `GET /api/evidence/{kind}/{record_id}` verifies staff/reviewer JWT + tenant scope (returning `404` on missing or cross-tenant IDs), returns the exact raw database row (`ip`, `on_campus_network`, `geo_distance_m`, `device_fp`, `accepted`), and provides direct links to `/people/:pid` and `/sessions/:sid`.

### 5.3 Direct SMTP Delivery Flow (`backend/services/mailer.py`, `scheduler.py`)

* `monthly_report.py` and `digest.py` render department-scoped HTML + defaulter CSV attachments from reconciled `AttendanceRecord` rows.
* Scheduled runs acquire a **PostgreSQL advisory lock** and verify prior audit entries so reports never double-send.
* `mailer.send()` connects directly to `SMTP_HOST` (`SMTP_SSL` on port `465` or `SMTP` + `STARTTLS` on port `587`) using `.env` credentials—zero external webhook intermediary.

### 5.4 Tamper-Evident Audit Hash Chain (`backend/core/audit.py`, `D3`)

* Every reviewer decision, case reopen, exception approval, passkey reset, and report dispatch appends an immutable row to `AuditLog`:

$$
H_n = \text{SHA-256}(H_{n-1} \parallel \text{canonical\_json}(\text{actor}, \text{action}, \text{entity}, \text{before}, \text{after}, \text{ts}))
$$

* `GET /api/audit/verify` recomputes the entire chain and surfaces **`Chain intact`** (or pinpoints any tampered row) on `Audit.jsx`.
* Case **Evidence Packs** (`services/evidence_pack.py`) bundle the printable summary, events CSV, flags JSON, audit trail, and a per-file `SHA-256` manifest into one verifiable ZIP archive.

---

[← Previous: Operational Workflow](WORKFLOW.md) · [suspicious link removed] · [Next: Screenshots &amp; Outputs →](SCREENSHOTS.md)

```

```
