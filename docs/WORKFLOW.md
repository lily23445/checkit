
# Operational Workflow — CheckIt

> **File:** `docs/WORKFLOW.md`
> **Operating North Star:** *One capture from the classroom or gate, one prioritized review for staff — everything else (normalization, cross-checking, reconciliation, reporting, and auditing) runs automatically.*

---

## 1. Roles & Permissions (Education vs. Organization)

CheckIt enforces five-level role-based access control (`subject < capturer < reviewer < oversight < admin`) and adapts terminology automatically to the tenant's mode (`frontend/src/lib/mode.js`).

| Role                | Education Label   | Organization Label | Core Responsibilities & Workspace                                                                                                                                                          |
| ------------------- | ----------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Admin**     | Admin             | Admin              | One-time setup, geofence & trusted networks, thresholds, what-if preview, user & passkey resets, duplicate/ghost identity check, ML retraining, Direct SMTP recipients                     |
| **Oversight** | Dean / Principal  | Operations Head    | Cross-department visibility, escalations, and **exclusive review of capturer-inflation cases (`T1`)** to prevent conflicts of interest                                             |
| **Reviewer**  | Dept Admin / HOD  | HR Manager         | Daily **Review Queue (`/flags`)**, inspect evidence timelines & raw records, Confirm/Dismiss cases with mandatory reason codes, approve leave/OD exceptions, export evidence packs |
| **Capturer**  | Teacher / Faculty | Shift Lead         | Start sessions, project rotating QR (`Projector.jsx`), upload paper register photos/PDFs (OCR) or CSV/Excel attendance sheets, take manual roll call                                     |
| **Subject**   | Student           | Employee           | Mobile QR / web portal / passkey check-in (`Checkin.jsx`), view own attendance & **Attendance Planner (`Me.jsx`)**, request leave/OD, view own flags and submit appeal notes     |

---

## 2. End-to-End Lifecycle Overview

```mermaid
flowchart TB
    SETUP["1. One-Time Tenant Setup<br/>Roster · Timetable/Shifts · Campus Geofence & CIDRs ·<br/>Thresholds · Event Calendar · Direct SMTP"]

    CAPTURE["2. Daily Attendance Capture<br/>Rotating QR · Portal + Passkey · Paper Register OCR ·<br/>CSV/Excel Sheet · Manual Roll Call · RFID / Biometric Webhooks"]

    ENGINE["3. Automated Processing<br/>Normalize Events (Idempotent) · Run 17 Rules + Suppressions ·<br/>Run ML/Graph Detectors · Reconcile Evidence Strength ·<br/>Group & Rank Cases (ML Risk Score)"]

    REVIEW["4. Human-in-the-Loop Review<br/>Prioritized Queue · Evidence Timeline · Raw Record Drill-Down ·<br/>Optional Grounded AI Summary · Reason-Coded Confirm / Dismiss"]

    SELF["5. Subject Self-Service & Reporting<br/>Student Attendance Planner · Leave/OD & Appeals ·<br/>Direct SMTP Monthly Wrap-Up & Daily Digest · Evidence Packs"]

    AUDIT["6. Immutable Governance<br/>Append-Only SHA-256 Hash-Chained Audit Log ·<br/>Reviewer Feedback (3× Weight) Retrains ML Risk Model"]

    SETUP --> CAPTURE --> ENGINE --> REVIEW --> AUDIT
    ENGINE --> SELF
    REVIEW --> SELF
    AUDIT -.->|"Feedback Loop (POST /api/ml/train)"| ENGINE
```
