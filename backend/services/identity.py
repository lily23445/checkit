"""Roster-level duplicate and ghost identity checks.

Duplicates: two roster entries that are probably the same human (same name and class, same card, same
phone bound to both). Ghosts: people who are "present" in records but have never produced evidence of
their own (no QR/portal/biometric/face mark and no gate scan), so they may exist only on paper.
All results are prompts for an administrator to check, never automatic changes.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import now
from backend.models import AttendanceEvent, AttendanceRecord, CardAssignment, DeviceBinding, EntryLog, Person, Session

TITLES = re.compile(r"^(mr|mrs|ms|miss|dr|prof)\.?\s+", re.I)
SELF_SOURCES = ("qr", "portal", "biometric", "face", "rfid")


def norm_name(name: str) -> str:
    """'Dr. Riya  S. Patil' -> 'patil riya s' (order-insensitive, punctuation and titles dropped)."""
    n = TITLES.sub("", (name or "").strip().lower())
    n = re.sub(r"[^a-z\s]", " ", n)
    return " ".join(sorted(n.split()))


def _p(p: Person) -> dict:
    return {"id": p.id, "name": p.name, "roll": p.external_id, "group": p.group_id, "department": p.department}


def identity_check(db: DbSession, tenant_id: str, days: int = 30) -> dict:
    people = {p.id: p for p in db.execute(select(Person).where(Person.tenant_id == tenant_id,
                                                                Person.active.is_(True))).scalars()}
    out = []
    # 1. same normalised name in the same class/department
    by_name = defaultdict(list)
    for p in people.values():
        if p.role in ("student", "employee"):
            by_name[(norm_name(p.name), p.group_id or p.department)].append(p)
    for (nm, grp), ps in by_name.items():
        if len(ps) > 1 and nm:
            out.append({"kind": "same_name", "severity": "med", "people": [_p(x) for x in ps],
                        "reason": f"{len(ps)} roster entries named \"{ps[0].name}\" in {grp or 'the same unit'}. "
                                  "Check they are different people, not one person entered twice."})
    # 2. one card assigned to several people at once
    by_card = defaultdict(set)
    for c in db.execute(select(CardAssignment).where(CardAssignment.valid_to.is_(None),
                                                     CardAssignment.revoked_reason.is_(None))).scalars():
        if c.person_id in people:
            by_card[c.card_id].add(c.person_id)
    for card, pids in by_card.items():
        if len(pids) > 1:
            out.append({"kind": "shared_card", "severity": "high", "people": [_p(people[x]) for x in pids],
                        "reason": f"Card {card} is active for {len(pids)} people. Every gate scan with it is "
                                  "ambiguous. Reissue or revoke one."})
    # 3. one phone bound to several people at once
    by_dev = defaultdict(set)
    for b in db.execute(select(DeviceBinding).where(DeviceBinding.unbound_at.is_(None))).scalars():
        if b.person_id in people:
            by_dev[b.device_fp].add(b.person_id)
    for dev, pids in by_dev.items():
        if len(pids) > 1:
            out.append({"kind": "shared_device", "severity": "high", "people": [_p(people[x]) for x in pids],
                        "reason": f"One phone is the registered device of {len(pids)} people. Only one of them "
                                  "can be marking from it legitimately."})
    # 4. ghosts: present in records, never any evidence of their own
    since = now() - timedelta(days=days)
    present = dict(db.execute(select(AttendanceRecord.person_id, func.count())
                              .join(Session, Session.id == AttendanceRecord.session_id)
                              .where(Session.start_ts >= since,
                                     AttendanceRecord.status.in_(("present", "late", "disputed")))
                              .group_by(AttendanceRecord.person_id)).all())
    self_ev = set(db.execute(select(AttendanceEvent.person_id).where(
        AttendanceEvent.ts >= since, AttendanceEvent.source.in_(SELF_SOURCES)).distinct()).scalars())
    gate = set(db.execute(select(EntryLog.person_id).where(EntryLog.ts >= since,
                                                           EntryLog.person_id.is_not(None)).distinct()).scalars())
    ghosts = [pid for pid, n in present.items() if n >= 5 and pid not in self_ev and pid not in gate
              and pid in people and people[pid].role in ("student", "employee")]
    for pid in ghosts:
        out.append({"kind": "ghost", "severity": "high", "people": [_p(people[pid])], "present_marks": present[pid],
                    "reason": f"Marked present {present[pid]} times in {days} days, but never scanned a QR, checked in "
                              "or passed a gate. Every mark came from someone else (register or teacher). Confirm "
                              "this person attends."})
    # 5. roll numbers that differ only by case/spaces/leading zeros
    by_roll = defaultdict(list)
    for p in people.values():
        by_roll[re.sub(r"[\s\-_]", "", (p.external_id or "").lower()).lstrip("0")].append(p)
    for k, ps in by_roll.items():
        if len(ps) > 1 and k:
            out.append({"kind": "similar_roll", "severity": "med", "people": [_p(x) for x in ps],
                        "reason": f"Roll numbers {', '.join(x.external_id for x in ps)} differ only in spacing, case or "
                                  "leading zeros. Likely a double import."})
    rank = {"high": 0, "med": 1, "low": 2}
    out.sort(key=lambda x: (rank[x["severity"]], x["kind"]))
    counts = defaultdict(int)
    for x in out:
        counts[x["kind"]] += 1
    return {"days": days, "checked_people": len(people), "counts": dict(counts), "findings": out[:300]}
