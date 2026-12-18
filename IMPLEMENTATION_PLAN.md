# Smart Attendance Platform — Implementation Plan (PS18)

> Status: **DRAFT, awaiting review.** No code is written yet. Decisions that need your answer are marked **[DECIDE]** and collected in §20.
> Builds on the Build Spec you supplied; anything here that changes or adds to it is marked **(new)** or **(changed)**.

---

## 0. What the problem statement actually asks for (traceability)

Every line of PS18 is mapped to a feature, so nothing the judges read is left unanswered.

| PS18 asks for | Where it is answered | Demo-live? |
|---|---|---|
| Analyze **authorized attendance records** | Ingestion adapters → `AttendanceEvent` (§5, §7) | Yes (QR, CSV, RFID webhook) |
| Analyze **entry logs** | `EntryLog` from gates/RFID, cross-referenced (§5, §8 C1–C2) | Yes (seeded + webhook) |
| Analyze **identity verification information** | Device binding, QR signature, face/signature confidence fields (§9) | Device binding yes; face/OCR roadmap |
| Identify **suspicious attendance patterns** | Rule engine + baseline + buddy detection (§8) | Yes |
| **Detect possible duplicate entries** | Rules P1, P2 (§8) | Yes |
| **Flag unusual attendance behavior** | Z-score baseline, ML anomalies (§8.3) | Yes (Z-score) |
| **Generate attendance summaries** | `/reports`, dashboard, PDF/CSV export (§12) | Yes |
| **Support transparent attendance management** | Evidence-backed flags, audit log, reviewer reasons, subject view (§10, §11) | Yes |
| **Improve accuracy** | Reconciled `AttendanceRecord` with corroboration score (§7.3) | Yes |
| **Reduce admin workload** | Prioritised queue, grouped cases, bulk actions, auto-suppression of known-legit cases (§10) | Yes |
| **Reliable tracking** | Idempotent ingest, late-data re-evaluation, device-health aware rules (§7) | Partly |
| "Traditional systems lack **analytics for irregular patterns**" | `/analytics` + `/buddy-pairs` + per-person timeline | Yes |

---

## 1. Gaps found in the spec (and how this plan closes them)

These are the things that would break in a real deployment, or embarrass us in a live demo, if left as written.

1. **No "final attendance" entity.** The spec stores raw events and flags, but nothing says "Student X was *present / late / absent / disputed* for Session Y". Reports and attendance % need this. → **(new) `AttendanceRecord`**, derived by reconciling all events for a (person, session) (§7.3).
2. **No notion of legitimate exceptions.** Medical leave, on-duty (OD), sports/NCC, approved late entry, room change, cancelled/rescheduled class, substitute teacher, WFH. Without these, the false-positive rate drowns the reviewer and kills "reduce admin workload". → **(new) `Exception`** and **`SessionChange`** entities; rules consult them before raising (§6).
3. **The "one device marks several students" rule fires on every honest teacher.** A teacher's phone/laptop doing roll call legitimately marks 60 students. → Rule must split **capturer devices** (teacher/HR) from **subject devices** (students/employees). Batch marking by a subject device = suspicious; by a capturer device = normal, but the *capturer* is checked by rule T1 instead (§8).
4. **Teacher/capturer collusion is not covered.** A teacher marking absent friends present on a paper register is the most common real proxy in Indian colleges. → **(new) capturer-level checks**: register "present" count vs gate/Wi-Fi/QR evidence for that session; flags implicating a capturer route to the level *above* them (conflict of interest, §10.4).
5. **Gate scans are not "attendance".** An RFID swipe at the main gate is not a class attendance mark; it has no session. → **(new) `EntryLog`** table separate from `AttendanceEvent` (spec mentions `entry_logs` in §5.2 but never defines it).
6. **Late-arriving data.** RFID controllers and biometric devices often upload in batches at day end. A "present but no gate scan" flag raised at 10:05 is wrong by 18:00. → **event-time vs processing-time** handling + re-evaluation job (§7.4). **[DECIDE D2]** how the system may touch an open flag when new evidence arrives.
7. **Broken/offline gate = mass false positives.** If Gate 2 is down for an hour, every student who used it gets "no gate scan". → **device-health awareness**: a gate with zero scans during a normally busy window is marked *degraded*, and C1 is suppressed for that window (§8, rule suppression).
8. **Flag spam.** A buddy pair that proxies 3×/week would generate dozens of individual flags. → **(new) `Case`** grouping flags by (pattern, subjects, period). The queue shows cases; bulk action is on cases (§10).
9. **Cold start for ML.** Z-scores need history; the first 2 weeks of a semester have none. → minimum-sample rule (n ≥ 8 sessions) before baseline rules fire; cohort baseline used meanwhile (§8.3).
10. **Shared IPs and mobile data.** On campus all students share one NAT IP; off Wi-Fi, students on mobile data look "off campus". → IP check is *only* a weak signal, never high severity on its own; combined with geofence and device binding (§9).
11. **QR screenshot forwarding** is the #1 attack on rotating-QR systems. The spec's 20–30 s rotation alone does not stop a WhatsApp relay (takes ~5 s). → signed time-boxed codes + device binding + network/geofence check + "one device → one person" (§9).
12. **Device change.** Students change phones / reinstall / clear the browser. Device binding must allow a legitimate re-bind without letting friends swap. → re-bind flow with cool-down and a flag-free audit trail (§9.3).
13. **Card lost/reissued.** RFID card IDs change hands. → `CardAssignment` with validity periods; scans of a revoked card raise their own flag.
14. **No auth/RBAC, no tenant isolation, no webhook signing** in spec. → §13.
15. **No reviewer feedback loop.** Dismiss reasons are not captured, so thresholds can never improve. → dismiss requires a reason code; per-rule precision shown on `/analytics` (§10.3).
16. **Subject transparency / due process.** PS18 says "transparent". A student/employee never sees their own flags in the spec. → optional subject view + appeal note. **[DECIDE D5]**
17. **Minors and law.** Timestamps are +05:30, so India's **DPDP Act 2023** applies; many first-year students are <18 → biometric consent needs a guardian. → §13.
18. **Clock skew between devices.** → per-source tolerance (default ±90 s), server receive time stored alongside device time.
19. **Organisation mode specifics**: shifts crossing midnight, flexi-time, field/remote staff, overtime, multiple sites, buddy-punching on biometric. → §6.2.
20. **Ground truth for judging.** "We detect proxies" means nothing without measurement. → synthetic data ships with **labelled planted cases**, and the dashboard shows precision/recall per rule live (§15).

---

## 2. Design principles (keep in every decision)

1. **Sits above capture, never replaces it.** Every source is an adapter producing one common event shape.
2. **Flags, never verdicts.** Language is "irregularity", "needs review"; never "proxy" or "fraud" in UI or exports. Status changes only by humans (plus the narrow exception in D2).
3. **Corroboration beats any single signal.** A flag's severity comes from how many *independent* signals agree, not from one rule.
4. **Every flag explains itself** in one sentence a non-technical HOD understands, with clickable evidence.
5. **Legit exceptions are first-class.** Suppress what we know is legitimate *before* raising, not after.
6. **Workload budget.** Target: a reviewer clears a day's queue for ~500 people in **< 10 minutes**. If a rule pushes past this, it must be tuned or demoted.
7. **Privacy by default.** Store the minimum; embeddings not photos; delete signature crops after verification.

---

## 3. Actors & roles (expanded)

| Role (edu / org) | Can do | Cannot do |
|---|---|---|
| **Super admin** (platform) | create tenant, config | see subject data of other tenants |
| **Tenant admin** (Principal office / HR ops) | upload roster, timetable, source config, thresholds | — |
| **Capturer** (Teacher / Shift lead) | start sessions, show QR, upload register, mark manual, request session change | review flags about their own sessions |
| **Reviewer** (Dept admin / HR manager) | review queue, confirm/dismiss, bulk, approve exceptions, approve device re-bind | review flags implicating themselves |
| **Oversight** (Dean / Ops head) | read all, review escalated & capturer-implicating cases, reports | — |
| **Subject** (Student / Employee) | check in (QR/portal), view own attendance, see *own* flags if D5=yes, submit leave/OD, add appeal note | see anyone else's data |
| **Device/Integration** (gate controller, biometric box, ERP) | push to webhooks with HMAC key | anything else |

Demo login: **role switcher** with seeded users (one per role) + real JWT under the hood. **[DECIDE D6]**

---

## 4. Scenario catalogue

### 4.1 Proxy / irregularity scenarios (attacks) → how each is caught

| # | Scenario | Signals that catch it | Rule(s) | Demo? |
|---|---|---|---|---|
| A1 | Friend scans QR **with absent student's login on friend's phone** | same device fingerprint marks 2+ subjects in one session | P2 | ✅ planted + live |
| A2 | Absent student gets **QR screenshot via WhatsApp**, scans from home | IP outside campus + geofence far + no gate scan + scan latency near code expiry | P3, C1, C4, Q2 | ✅ live |
| A3 | Student **lends phone** to friend in class who checks both in | device bound to A used for B → P2; A's own device not seen | P2, DB1 | ✅ |
| A4 | **Teacher marks absent friends present** on register / manual | session marked count ≫ QR/gate/Wi-Fi corroborated count; those persons lack gate scan | T1, C1 | ✅ planted |
| A5 | **Buddy pair**: A habitually present-without-evidence exactly when B is present | conditional co-attendance lift + A's uncorroborated marks | ML3 / B1 | ✅ planted |
| A6 | **Proxy ring** (3–5 people rotating) | community detection on co-attendance graph | ML3 | roadmap (graph); Z-score + pairs live |
| A7 | **RFID card passing**: card swiped at gate, owner not on campus | card scanned at Gate 1 and Gate 3 within minutes (impossible travel); card swipe but zero class marks all day | C2, C5 | ✅ planted |
| A8 | **Buddy punching** on biometric (org mode) | biometric match score low / template version mismatch / punch at 2 sites | P4, C2 | planted only |
| A9 | **Marked in two overlapping sessions** | direct overlap | C3 | ✅ |
| A10 | **Mark then leave** (scan at start, walk out) | gate exit scan during session; absent from mid-session re-check (optional "second QR") | C6 | partly (gate exit seeded) |
| A11 | **Back-dated / edited records** (ERP CSV re-upload changes past absent → present) | record mutation after session end; diff of re-imported CSV | I1 | ✅ (CSV re-upload) |
| A12 | **Replay attack**: old QR code reused | code expired / nonce reused | Q1 | ✅ live |
| A13 | **Batch marking from one device in seconds** (student marks 10 friends with a script) | > N marks from one subject device in < M seconds | P2 | ✅ |
| A14 | Sudden **behavior shift**: chronic absentee suddenly 100% with no gate scans | Z-score on corroboration rate & arrival timing | ML1 | ✅ |
| A15 | **Remote stream** of projector QR (video call) | network/geofence + no gate scan | P3, C1, C4 | ✅ (same as A2) |

### 4.2 Legitimate scenarios that look suspicious → how false positives are avoided

| # | Legit scenario | Would wrongly trigger | Mitigation |
|---|---|---|---|
| L1 | Teacher does roll call on own device | P2 batch marking | capturer devices excluded from P2 |
| L2 | Student on mobile data, not campus Wi-Fi | P3 IP | P3 = low severity alone; geofence check in portal; QR flow asks for location permission |
| L3 | Gate reader down for an hour | C1 no-gate-scan for hundreds | device-health: gate degraded → suppress C1 for that window |
| L4 | Hostel student enters via hostel gate not wired to system | C1 | per-person `residence=hostel` + gate coverage config; C1 confidence reduced |
| L5 | Medical leave / OD / sports event | absence-pattern Z-score, or "marked present while on OD" contradictions | `Exception` entity, approved by reviewer; rules skip covered windows |
| L6 | Room changed last minute | "marked in room A, scanned near B" | `SessionChange` from capturer; geo check uses updated room |
| L7 | Twins / siblings / friends always together | buddy detection | co-attendance alone never flags; requires *uncorroborated* marks for one party (conditional lift) |
| L8 | Small elective (8 students) — everyone co-attends | buddy detection | lift normalised against enrolment overlap; min support |
| L9 | Phone changed / browser data cleared | device binding mismatch | re-bind flow, 1 free re-bind / 30 days, then reviewer approval |
| L10 | Device clock off by 2 minutes | timestamp outside window | server receive time is authoritative for QR/portal; ±90 s tolerance for devices |
| L11 | Late with permission | timestamp outside window | grace period config + `Exception(type=late_permitted)` |
| L12 | Lab sessions back-to-back in same room | overlap rule C3 | overlap tolerance (sessions touching at boundaries ≠ overlap) |
| L13 | Night shift crossing midnight (org) | "outside session window", wrong date bucket | sessions stored as absolute UTC ranges, never date+time |
| L14 | Field / WFH employee (org) | no gate scan | `work_mode` on person/session; C1 skipped for remote-allowed sessions |
| L15 | Network outage in classroom; teacher captures offline | QR validation impossible | PWA offline queue; events marked `captured_offline=true`, lower trust, no Q-rule flags |
| L16 | CSV re-import of same data | duplicates | idempotency key → no new events, no flags |
| L17 | Guest/substitute teacher runs the class | capturer mismatch | `SessionChange(type=substitute)`; capturer-level rules use actual capturer |

### 4.3 Operational / system scenarios

| # | Scenario | Handling |
|---|---|---|
| O1 | Same event arrives twice (webhook retry) | idempotency key `(source, source_event_id)` or hash; 200 OK, no duplicate |
| O2 | Unknown person/card ID | stored in `ingest_errors`, surfaced on `/setup` data-quality panel; no flag |
| O3 | Event for unknown session | auto-match by person's timetable + time + room; else unmatched bucket |
| O4 | Celery worker down | events still stored (ingest is synchronous to DB); a sweeper re-queues unprocessed events every minute |
| O5 | Thresholds changed mid-semester | `rule_version` stored on each flag; old flags not rewritten |
| O6 | Roster changes (student drops course) | enrolment has valid_from/valid_to |
| O7 | Huge CSV (100k rows) | streamed parse, batch insert, async processing with progress |
| O8 | Reviewer dismisses wrongly | flags can be **reopened** (audit-logged); never deleted |
| O9 | Two reviewers act on same case simultaneously | optimistic locking (`version` column) → second gets 409 |
| O10 | Timezone | store UTC, render in tenant TZ (Asia/Kolkata default) |

---

## 5. Architecture

```
 Capture sources                Ingestion                     Processing                  Presentation
 ───────────────               ───────────                   ────────────               ──────────────
 QR PWA  ───────┐
 Portal  ───────┤
 RFID webhook ──┤  ──►  FastAPI  /api/events, /webhooks/*  ──►  Postgres (events,      ──►  React dashboard
 Biometric ─────┤        • auth/HMAC                             entry_logs)                /flags /people
 CSV/ERP upload ┤        • adapter → common schema                 │                        /sessions /reports
 Register OCR* ─┘        • idempotency                             ▼                        Subject PWA
                                                           Celery (Redis broker)
                                                           • point rules (real-time)
                                                           • contextual rules (real-time + delayed re-check)
                                                           • reconcile AttendanceRecord
                                                           • nightly: baselines, ML, buddy graph, reports
                                                           • device-health monitor
                                                                   │
                                                                   ▼
                                                           Flags → Cases → Review queue → Audit log
```
`*` roadmap.

**Processing timings**
- **Real-time** (≤ 5 s after event): point rules P*, Q*, C3, C4, DB1.
- **Delayed** (session end + 15 min, then again at day end + 2 h): contextual rules that depend on other sources (C1, C2, C5, C6, T1) — because gate/biometric data may arrive late.
- **Nightly** (02:00 tenant TZ): baselines, ML1/ML2/ML3, report materialisation, retention purge.

---

## 6. Data model (changed / extended)

Spec entities kept; additions marked (new).

```
Tenant          id, name, mode(education|organization), timezone, config jsonb
User            id, tenant_id, person_id?, email, role, password_hash          (new)
Person          id, tenant_id, external_id, name, role(subject|capturer|...),
                department, residence(day|hostel)?, work_mode(onsite|hybrid|remote)?,
                guardian_consent?, ref_face_embedding?, ref_signature?, active
Enrollment      person_id, group_or_course_id, valid_from, valid_to            (new)
Session         id, tenant_id, kind(class|shift|lab|exam), course_id, room_id,
                capturer_id, start_ts, end_ts (UTC), remote_allowed, status(scheduled|live|ended|cancelled)
SessionChange   id, session_id, type(room|time|cancel|substitute|merge), old, new,
                by_user, at                                                    (new)
Room            id, building, lat, lng, nearest_gate_ids[]                     (new)
Gate / Device   id, kind(gate|biometric|qr_display|subject_phone|capturer_device),
                fingerprint, location, owner_person_id?, status(ok|degraded|offline), last_seen
DeviceBinding   person_id, device_fingerprint, bound_at, unbound_at?, reason   (new)
CardAssignment  card_id, person_id, valid_from, valid_to, revoked_reason?      (new)

AttendanceEvent id, tenant_id, person_id, session_id?, ts(device), received_at(server),
                source, source_event_id, idempotency_key UNIQUE, source_metadata jsonb,
                raw_confidence, captured_by_user?, captured_offline bool, processed_at?
EntryLog        id, person_id, card_id?, gate_id, direction(in|out), ts, received_at,
                source, idempotency_key UNIQUE                                  (new)
AttendanceRecord person_id, session_id, status(present|late|absent|excused|disputed),
                corroboration_score 0–1, sources[], first_seen, event_ids[],
                derived_at, PRIMARY KEY(person_id, session_id)                 (new)
Exception       id, person_id, type(medical|od|sports|late_permitted|wfh|other),
                start_ts, end_ts, status(pending|approved|rejected), approved_by, doc_ref?  (new)

Flag            id, tenant_id, case_id, event_ids[], person_ids[], session_id?,
                anomaly_type, rule_or_model, rule_version, reason, evidence jsonb,
                confidence, severity(low|med|high), status(open|confirmed|dismissed),
                dismiss_reason_code?, reviewer_id?, reviewed_at?, created_at, version
Case            id, pattern_key, person_ids[], period, max_severity, flag_count,
                status(open|confirmed|dismissed|mixed), assigned_role           (new)
AuditLog        id, tenant_id, actor_id, action, target_type, target_id,
                before jsonb, after jsonb, note, at, prev_hash, hash   (append-only, hash-chained) (new)
RuleConfig      tenant_id, rule_id, enabled, params jsonb, version              (new)
IngestBatch     id, source, filename, rows_total, rows_ok, rows_err, status     (new)
IngestError     batch_id?, raw jsonb, error, at                                  (new)
QrSession       session_id, secret, rotation_s, started_at, ended_at            (new; secret also in Redis)
```

Indexes that matter: `attendance_event(session_id, person_id)`, `attendance_event(person_id, ts)`, `entry_log(person_id, ts)`, `flag(status, severity, created_at)`, GIN on `source_metadata` for device fingerprint lookups (or a generated column `device_fp`).

### 6.2 Organisation mode differences (same tables)
- `Session.kind=shift`; shifts may cross midnight (UTC ranges handle it).
- Flexi-time: `Session.window_tolerance_min` larger; "late" becomes "short hours" (computed from in/out entry logs).
- Remote/field: `remote_allowed=true` skips C1/C4.
- Overtime/missing out-punch: rule O1 (in without out > 14 h) — low severity, data-quality type.
- Labels via i18n map: Student→Employee, Class→Shift, Teacher→Shift lead, Dept admin→HR manager.

---

## 7. Ingestion & reconciliation

### 7.1 Adapter contract
```python
class Adapter(Protocol):
    source: str
    def parse(self, raw: bytes | dict, ctx: IngestContext) -> list[EventIn | EntryLogIn | IngestError]
```
Every adapter: validate → map external IDs (card→person, roll→person) → attach `source_metadata` → compute `idempotency_key` → return. Adapters never raise flags themselves; they only record facts (e.g. `qr_signature_valid=false`).

### 7.2 Adapters in demo scope
| Adapter | Demo | Notes |
|---|---|---|
| `qr` | **live** | signed rotating code, device fp, IP, optional geolocation |
| `portal` | **live** | same endpoint family as QR without code; geolocation required |
| `erp_csv` | **live** | column-mapping UI, preview of first 20 rows, re-import diff (catches A11) |
| `rfid` | **webhook + seeded** | bounce dedupe (same card, same gate < 10 s), card lookup with validity |
| `biometric` | seeded only | CSV of punches with match score |
| `face`, `ocr_register` | roadmap | interfaces + stub that returns "not configured" |

### 7.3 Reconciliation → `AttendanceRecord`
For each (person, session), after each event and at session end:
- `present` if ≥1 accepted mark inside window (+grace); `late` if first mark after `start + grace`.
- `excused` if an approved `Exception` covers the session.
- `absent` otherwise (materialised at session end + 15 min).
- `disputed` if there is an **open high-severity flag** on it.
- **corroboration_score** = weighted share of independent sources agreeing (e.g. QR on bound device 0.5, gate entry same day 0.3, Wi-Fi/IP on campus 0.1, geofence 0.1; capturer manual mark 0.4 alone). Shown in UI as "Evidence strength: strong / moderate / weak". This is the core "improve accuracy" story.

### 7.4 Late data & re-evaluation
- Each contextual rule declares which tables it reads. When an `EntryLog` arrives for a person/day that has already been evaluated, that person/day is re-queued.
- If new evidence *removes* the basis of an open flag: **[DECIDE D2]**
  - Option A (recommended): system adds an annotation "New evidence: gate scan 09:52 found" and lowers confidence/severity; flag stays `open`; queue sorts it to the bottom. Logged in audit as `system_annotation`. Human still closes it.
  - Option B: system may set status `withdrawn` (new status) with full audit. Fewer clicks but a non-human status change.
  - Option C: nothing automatic.

---

## 8. Detection catalogue

Each rule = `{id, inputs, logic, default params, base severity, suppressed when, evidence payload, reason template}`. All params tenant-configurable in `RuleConfig`.

### 8.1 Point rules (single event + small lookup)

| ID | Name | Logic (default params) | Base sev | Suppressed when |
|---|---|---|---|---|
| **P1** | Duplicate mark | same person + session marked ≥2× by the **same** source (different sources = corroboration, not duplicate) | low | identical idempotency key (true retry) |
| **P2** | Shared-device marking | one **subject** device marks ≥2 distinct persons in one session, or ≥3 within 120 s | **high** | device is a capturer device |
| **P3** | Off-network | IP not in campus CIDRs | low | `remote_allowed` session; geolocation inside geofence |
| **P4** | Low verification confidence | face/signature/biometric match < threshold (0.80) | med | source not configured |
| **P5** | Outside window | ts < start − 15 min or > end | low | `late_permitted` exception; SessionChange(time) |
| **Q1** | Invalid/expired QR | signature invalid, or code older than 2 rotations, or nonce reused | **high** if invalid sig; med if expired | offline capture |
| **Q2** | Relay-latency pattern | scan arrives in last 3 s of code validity **and** P3 or geofence fails | med | — |
| **DB1** | Unbound device | subject marks from a device not bound to them while their bound device is active elsewhere | med | first-ever binding; approved re-bind |
| **I1** | Retroactive edit | CSV re-import changes a past session's status absent→present | med | change backed by approved Exception |

### 8.2 Contextual rules (cross-reference; run at session end + day end)

| ID | Name | Logic | Base sev | Suppressed when |
|---|---|---|---|---|
| **C1** | Present without entry | marked present but no gate `in` scan that day before session end | med | gate degraded; hostel resident & hostel gate unwired; remote session; first session of day < 10 min after gate opens |
| **C2** | Impossible travel | marked in room R (building B) while card/biometric at a location > X m away within Δt where walking time > Δt (default: 80 m/min) | **high** | device offline/degraded |
| **C3** | Overlapping sessions | present in two sessions overlapping > 5 min | **high** | sessions merged via SessionChange |
| **C4** | Geofence breach | portal/QR geolocation > 300 m from campus polygon (accuracy-adjusted) | med | remote_allowed; accuracy radius > 500 m (signal too weak → no flag, just note) |
| **C5** | Entry without any mark | gate `in` but zero marks on a full-timetable day (card passing indicator) | low | Exception; no sessions that day |
| **C6** | Exit during session | gate `out` between session start+10 and end−10 while marked present | med | Exception; session ended early (SessionChange) |
| **T1** | Capturer inflation | for a session: (marked present − corroborated present) / enrolled > 25% and ≥ 5 people, **and** session source = manual/register | **high**, routed to Oversight | capturer submitted SessionChange explaining (e.g., gates down) |
| **O1** | Missing out-punch (org) | `in` with no `out` > 14 h | low (data quality) | — |

### 8.3 Statistical / ML (nightly; demo has ML1 + B1 live, ML2/ML3 roadmap)

| ID | Model | Features | Fires when | Cold start |
|---|---|---|---|---|
| **ML1** | Per-person robust Z-score (median/MAD) | arrival offset vs session start; weekly attendance rate; corroboration rate; source mix | \|z\| > 3 on corroboration rate drop or attendance jump with weak evidence | needs ≥ 8 sessions; until then compare to cohort (same course) |
| **B1** | Buddy pair — conditional lift (live, no graph lib needed) | for pairs (A,B) sharing ≥ 6 sessions: P(A marked *uncorroborated* \| B present) vs P(A uncorroborated \| B absent); lift > 3, support ≥ 4 | case grouping both persons | needs ≥ 3 weeks |
| **ML2** | Isolation Forest (roadmap) | session-level vector: % uncorroborated, % off-network, mark-time spread, device reuse count | session-level anomaly score top 1% | train on first month |
| **ML3** | Co-attendance graph + Louvain (roadmap) | edge weight = B1 lift | communities ≥ 3 → proxy ring case | — |
| **ML4** | Time-series clustering (roadmap) | per-person daily vectors; DTW / k-shape | mirrored series across people | — |

Why B1 instead of plain co-attendance: friends legitimately attend together (L7). The proxy signature is **asymmetry** — one person's marks are only *weakly evidenced* when the other is present.

### 8.4 Confidence & severity
```
confidence = 1 − Π(1 − c_i)  over independent signals in the same case  (noisy-OR)
severity   = high  if confidence ≥ 0.8 or any base-high rule with ≥1 corroborating signal
             med   if confidence ≥ 0.5
             low   otherwise
```
Each rule's `c_i` starts from a default (P2 0.7, C2 0.8, C1 0.35, P3 0.15 …) and is adjusted by measured precision from reviews (§10.3) — later phase.

### 8.5 Explainability payload (every flag)
```json
{
  "reason": "Riya S. was marked present in CS201 (Room 304) at 10:02, but her ID card was used at the North Gate at 10:03 — 1.2 km apart.",
  "rule_or_model": "C2@v1",
  "confidence": 0.86, "severity": "high",
  "evidence": {
    "events": [{"id":"evt_1","source":"qr","ts":"...","device":"fp_ab12","ip":"10.2.3.4"}],
    "entry_logs": [{"id":"el_9","gate":"North","ts":"..."}],
    "computed": {"distance_m": 1200, "delta_s": 60, "required_walk_s": 900},
    "suppressions_checked": ["gate_health:ok", "exception:none"]
  }
}
```
UI renders this as a **timeline strip** (events on a time axis, conflicting ones highlighted) — the single most persuasive demo visual.

---

## 9. QR check-in protocol (anti-relay design)

1. Capturer hits **Start** → server creates `QrSession{secret}` (32 random bytes, in Redis + DB).
2. Projector page shows QR = `base64url(session_id | window_index | HMAC(secret, session_id|window_index)[:10])`, `window_index = floor(server_now / 20 s)`. Page pulls new code each window (server time, not projector clock).
3. Student PWA scans → `POST /api/capture/qr/{session}/scan {code, device_fp, geo?}`.
4. Server accepts if: HMAC valid ∧ `window_index ∈ {current, current−1}` ∧ person enrolled ∧ session live ∧ (device bound to person or first bind) ∧ not already marked. Records IP, geo, UA, latency-to-window-end.
5. Rejections are **still stored** as events with `accepted=false` (they are evidence for Q1/Q2/P2).
6. Student sees a clear result: "Marked ✓ 10:02" or "Code expired, scan the current one".

### 9.3 Device binding
- First successful scan binds `device_fp` (PWA-generated keypair stored in IndexedDB + coarse browser fingerprint) to person.
- A different device: allowed, but recorded; **one free re-bind per 30 days**, beyond that needs reviewer approval (one-click in queue).
- One device bound to 2 persons → P2 regardless of session.

### 9.4 Optional hardening (roadmap)
- Second mid-session code ("re-scan at 10:30") to catch A10.
- Spoken 2-digit "room code" the teacher reads aloud, to defeat video relays.
- BLE beacon proximity.

---

## 10. Review workflow

### 10.1 Queue (`/flags`)
- Shows **Cases**, sorted by `max_severity desc, confidence desc, recency desc`.
- Filters: severity, rule, department, session, person, status, date range.
- Row = reason sentence + evidence-strength chip + subjects + count of underlying flags.
- Keyboard: `J/K` move, `C` confirm, `D` dismiss (opens reason picker), `E` expand evidence. Target: < 10 s per case.

### 10.2 Actions
- Confirm / Dismiss per flag or whole case (bulk). Dismiss **requires reason code**: `legit_exception`, `device_issue`, `data_error`, `false_positive_rule`, `other(note)`.
- "Dismiss + create Exception" shortcut (e.g., student was on OD) → future flags for that window are suppressed.
- Reopen (audit-logged). No delete, ever.
- Confirmed outcome does **not** auto-change attendance: reviewer chooses "mark absent" explicitly (separate, audited action). **[DECIDE D3]**

### 10.3 Feedback loop
- `/analytics/rules`: per rule — flags raised, confirmed %, dismissed % by reason. Rules with < 20% precision get a "consider tuning" badge.
- (Later) per-rule `c_i` auto-calibrated from confirmed rate.

### 10.4 Routing & escalation
- Flags implicating a **capturer** (T1) → Oversight role, never the capturer's own dept reviewer if that reviewer is the capturer.
- Person with ≥ 3 confirmed cases in 30 days → escalation card to Oversight.
- Case unreviewed > 72 h → reminder badge on dashboard (no email in demo).

### 10.5 Audit
Append-only `AuditLog`, hash-chained (`hash = sha256(prev_hash + row)`), with `/audit/verify` endpoint showing chain integrity — cheap to build, strong "transparent" story.

---

## 11. Subject (student/employee) view — **[DECIDE D5]**
- `/me`: own attendance % per course, session list with evidence strength, own open/closed flags (reason text only, no other people's data), "Add note" (appeal), leave/OD request form.
- Recommended **yes** for demo: it answers "transparent" in PS18 and shows due process.

---

## 12. Frontend pages

| Route | Contents | Priority |
|---|---|---|
| `/login` (role switcher in demo) | | P0 |
| `/dashboard` | today: sessions live/ended, attendance %, open cases by severity, top rules today, gate health | P0 |
| `/flags` | case queue + evidence drawer + timeline strip + bulk | P0 |
| `/sessions/:id` | who marked, when, source, device, IP, evidence strength, flags; live counter during QR | P0 |
| `/people/:id` | calendar heatmap, timeline, baseline chart, devices, cards, flags, exceptions | P0 |
| `/capture/qr/:session_id` | projector view (big QR, countdown ring, live count) | P0 |
| `/checkin` (subject PWA) | camera scan, result, offline queue | P0 |
| `/setup` | roster/timetable CSV upload with preview & mapping, source config, thresholds, data-quality panel | P0 |
| `/reports` | weekly/monthly, per course/dept, below-75% list, CSV + PDF export | P1 |
| `/buddy-pairs` | pair list with lift/support; network graph (force layout) | P1 |
| `/analytics` | rule precision, ground-truth eval on demo data | P1 |
| `/exceptions` | leave/OD requests & approvals | P1 |
| `/me` | subject view | P1 (D5) |
| `/audit` | log + chain verify | P2 |
| `/capture/register` | OCR upload | Roadmap |

UI stack per spec: React + Vite + Tailwind + shadcn/ui + Recharts; graph via `react-force-graph` (P1). i18n label map for education/organisation mode.

---

## 13. Security, privacy & compliance

- **Auth**: JWT (short-lived access + refresh), bcrypt/argon2 passwords, RBAC dependency on every route, tenant_id enforced in a SQLAlchemy session filter (row-level isolation).
- **Webhooks**: HMAC-SHA256 signature header + timestamp (reject > 5 min skew) per integration key.
- **Rate limits**: QR scan 10/min per device; login 5/min per IP.
- **PII minimisation**: IPs stored, but truncated to /24 after 90 days; precise geolocation rounded to ~100 m after flag evaluation; no raw photos; signature crops deleted after verification; embeddings encrypted at rest (roadmap).
- **DPDP Act 2023 (India)**: purpose notice on first check-in, consent records, guardian consent flag for <18 before any biometric; data-subject access via `/me` export; retention config (default 1 academic year + 1).
- **No punitive signals** (exam marks etc.) per non-goals; no "proxy" wording in any export.
- Secrets in `.env`, `.env.example` committed with placeholders only.

---

## 14. Tech stack & repo (spec kept; small adjustments)

- Backend: FastAPI, Python **3.12** in Docker (your machine has 3.14; several ML wheels lag — everything runs in containers), SQLAlchemy 2 + Alembic, Pydantic v2.
- Postgres 16, Redis 7, Celery 5 (+ Celery beat for schedules).
- ML: scikit-learn, pandas, networkx (B1/ML3). PyTorch/InsightFace/TrOCR only in roadmap images (keeps demo image small).
- Frontend: React 18 + Vite + Tailwind + shadcn/ui + Recharts, `vite-plugin-pwa`, `html5-qrcode` for scanning, `qrcode.react` for display.
- PDF reports: WeasyPrint (server) or browser print-to-PDF (cheaper; P1 choice).
- Tests: pytest (+ testcontainers Postgres), Vitest, Playwright for 2–3 E2E flows.

Repo layout per spec, plus:
```
/backend/core        # config, auth, tenancy, audit
/backend/detection   # rules/ (one file per rule family), ml.py, features.py, scoring.py, suppressions.py
/backend/reconcile   # attendance_record.py
/seed                # synthetic_data.py, scenarios.py (planted cases + labels.json)
/docs                # this plan, demo script, architecture diagram
```

---

## 15. Synthetic dataset & ground truth

**One college, one month (22 working days), ~500 people**:
- 3 departments × 2 years × 2 divisions ≈ 12 groups of ~40 students = 480 students, 18 teachers, 2 dept admins, 1 dean.
- Timetable: 6 sessions/day/group, real rooms in 3 buildings with coordinates, 3 gates (one hostel gate unwired).
- Honest behavior model: per-student base attendance ∈ Beta(8,2) (~80%), arrival offset ~N(−3 min, 4), 70% on campus Wi-Fi, gate scans 95% (5% tailgating noise), friend clusters (honest co-attendance — to prove L7 handling).
- Noise injected deliberately: 1 gate down for 90 min (L3), 15 medical/OD exceptions (L5), 2 room changes (L6), 10 phone changes (L9), 1 teacher roll-calling on own device daily (L1), clock-skewed biometric device (L10).

**Planted irregularities (labelled in `labels.json`)**:
| Plant | Count | Expected catch |
|---|---|---|
| Shared-device pairs (A1/A3) | 6 pairs | P2 |
| WhatsApp-relay absentees (A2) | 8 students, 3–6 times each | P3+C1+C4/Q2 |
| Buddy pairs (A5) | 5 pairs | B1 |
| Card passing (A7) | 3 cards | C2, C5 |
| Teacher inflation (A4) | 1 teacher, 4 sessions | T1 |
| Overlap (A9) | 4 instances | C3 |
| Retroactive CSV edits (A11) | 1 batch | I1 |
| Behavior shift (A14) | 4 students | ML1 |
| Mark-and-leave (A10) | 5 instances | C6 |

`/analytics/eval` computes precision / recall per rule against labels — shown live to judges. Generator is deterministic (seeded RNG) so the demo is reproducible.

---

## 16. Build phases (hackathon) — **[DECIDE D1] timeline & team size**

Assuming ~36–48 h and 3–4 people; each phase ends in something demoable. Cut lines marked ✂️.

| Phase | Output | Owner (suggested) |
|---|---|---|
| **0. Skeleton** (2 h) | docker-compose (pg, redis, api, worker, web), Alembic base, health checks, React shell with routing & role switcher | all |
| **1. Data spine** (5 h) | models + migrations, auth/RBAC/tenant, roster & timetable CSV upload, `/api/events` with idempotency, `EntryLog`, audit log | BE1 |
| **2. Seed** (4 h, parallel) | `synthetic_data.py` + planted scenarios + labels; loads in < 60 s | BE2 / ML |
| **3. Detection v1** (6 h) | rule framework, suppressions, P1 P2 P3 P5 Q1 C1 C2 C3 T1, reconciliation + corroboration, Celery tasks, case grouping | BE1 + BE2 |
| **4. Review UI** (6 h, parallel from phase 1) | `/flags` queue, evidence drawer + timeline strip, confirm/dismiss/bulk, `/dashboard` | FE |
| **5. QR live flow** (5 h) | signed rotating QR, projector page, subject PWA scan, device binding, Q2, geolocation C4 | BE + FE |
| **6. Stats/ML** (4 h) | ML1 robust Z-score, B1 buddy lift, `/buddy-pairs` list | ML |
| **7. Pages** (4 h) | `/sessions/:id`, `/people/:id`, `/reports` CSV ✂️PDF, `/analytics/eval` | FE |
| ✂️ **8. Nice-to-have** | `/me`, exceptions UI, network graph, audit chain verify, org-mode label switch, C5 C6 I1 | whoever is free |
| **9. Hardening & rehearsal** (3 h) | E2E tests on demo script, seed reset button, offline fallback video | all |

If time collapses, the **minimum winning slice** = seed + rules (P2, C1, C2, C3, T1) + reconciliation + `/flags` with evidence timeline + live QR with one live proxy attempt.

---

## 17. Demo script (5–7 min)

1. **Problem** (30 s): register photo with forged signatures; "teachers can't see this".
2. **Setup** (30 s): show roster/timetable already uploaded, sources active, gate health.
3. **Live class** (2 min): projector QR rotating; 3 judges/teammates scan with phones → counter rises.
   - Teammate A scans then **scans again for absent friend** from same phone → rejected-but-recorded → **P2 high flag appears live** on admin screen.
   - Teammate B **forwards screenshot** to a phone on mobile data off campus → expired/off-network → Q1/P3/C4 flags.
4. **Review** (2 min): queue sorted by severity; open card-passing case → timeline strip shows "class at 10:02, gate 1.2 km away at 10:03"; confirm. Open a gate-down case → shows **suppressed** (legit). Dismiss with "device_issue".
5. **Patterns** (1 min): buddy-pairs list (lift 5.2), a teacher inflation case routed to Dean, a student's Z-score jump.
6. **Accuracy** (30 s): `/analytics/eval` — precision/recall vs planted ground truth; "flags, not verdicts".
7. **Roadmap** (30 s): OCR register + signature, face (opt-in), Isolation Forest, graph rings, ERP/LMS, multi-tenant.

---

## 18. Testing strategy
- **Rule unit tests**: each rule has a fixture for: fires, doesn't fire, suppressed — table-driven. (~60 tests, the bulk of value.)
- **Scenario tests**: run seed → assert each planted label caught and each legit noise case (L1–L17 subset) **not** flagged.
- **API tests**: idempotency, RBAC (subject cannot read others), webhook HMAC, optimistic locking.
- **QR tests**: expired window, replay, wrong HMAC, rebind limits.
- **E2E (Playwright)**: start session → scan → flag appears → confirm → audit entry.
- **Load sanity**: 500 scans in 60 s on a laptop (simulate a full lecture hall burst).

---

## 19. Risks
| Risk | Mitigation |
|---|---|
| Campus Wi-Fi at the venue blocks phones / no camera permissions | ngrok/Cloudflare tunnel with HTTPS (camera needs HTTPS); recorded backup video |
| Too many false positives in demo data looks bad | tune on seed; precision dashboard proves it |
| Celery adds setup friction | keep; fallback to in-process queue flag `PROCESSING_MODE=inline` for laptops |
| Geolocation denied by browser | treat as "unknown", not as failure; no flag |
| Python 3.14 local incompatibilities | all runtime in Docker 3.12 images |
| Judges ask "is this just rules?" | B1 + ML1 live, Isolation Forest/graph shown as trained notebook in `/ml/training` |

---

## 20. Decisions needed from you

| ID | Question | My recommendation |
|---|---|---|
| **D1** | How long is the hackathon and how many people (and who does FE / BE / ML)? | plan assumes 36–48 h, 3–4 people |
| **D2** | When new evidence clears an open flag, may the system act? | **A**: annotate + lower severity, human still closes |
| **D3** | Does confirming a flag auto-change attendance to absent? | **No** — separate explicit action |
| **D4** | Include `Exception` (leave/OD) + `SessionChange` in demo scope? | **Yes** (small, and it's what prevents false positives) |
| **D5** | Build the subject `/me` view with own flags + appeal note? | **Yes, P1** |
| **D6** | Demo auth: real login or role switcher? | role switcher on top of real JWT |
| **D7** | Use an LLM anywhere (e.g., plain-language weekly narrative summary for the dean)? | optional P2 only; core explanations stay template-based and deterministic |
| **D8** | Organisation mode in demo: labels-only switch, or a second seeded dataset (factory shifts)? | labels-only + 1 night-shift example |
| **D9** | Hosting for demo: laptop + tunnel, or a cloud VM? | laptop + HTTPS tunnel, with cloud VM as backup |
