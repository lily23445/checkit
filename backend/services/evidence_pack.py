"""Evidence pack: everything about one case in a single zip a committee or HOD can file.

  summary.html     printable one-page summary (open in a browser, Print → PDF)
  events.csv       every attendance mark and gate scan cited as evidence
  flags.json       the raw flags with reasons, confidence, decisions and notes/appeals
  audit_trail.json every audit-log entry for the case and its flags, with chain hashes
  manifest.json    SHA-256 of each file, so tampering after export is detectable
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from backend.core.timeutil import fmt_local, now
from backend.detection.types import RULE_LABELS
from backend.models import AuditLog, Case, Flag, Person, Session, User

SEV = {"high": "High", "med": "Medium", "low": "Low"}


def _dt(s: str | None) -> str:
    if not s:
        return "—"
    from datetime import datetime
    try:
        return fmt_local(datetime.fromisoformat(s), with_date=True)
    except ValueError:
        return s


def build_pack(db: DbSession, case: Case, exported_by: User) -> tuple[bytes, str]:
    flags = list(db.execute(select(Flag).where(Flag.case_id == case.id).order_by(Flag.created_at)).scalars())
    people = {p.id: p for p in db.execute(select(Person).where(Person.id.in_(case.person_ids or ["-"]))).scalars()}
    sids = {f.session_id for f in flags if f.session_id}
    sessions = {s.id: s for s in db.execute(select(Session).where(Session.id.in_(sids or ["-"]))).scalars()}
    reviewers = {u.id: u.name for u in db.execute(select(User).where(
        User.id.in_([f.reviewer_id for f in flags if f.reviewer_id] or ["-"]))).scalars()}
    ids = [case.id] + [f.id for f in flags]
    trail = list(db.execute(select(AuditLog).where(AuditLog.target_id.in_(ids)).order_by(AuditLog.id)).scalars())

    # evidence rows
    ev_rows, seen = [], set()
    for f in flags:
        for kind in ("events", "entry_logs"):
            for e in (f.evidence or {}).get(kind, []):
                if e.get("id") in seen:
                    continue
                seen.add(e.get("id"))
                ev_rows.append({"flag": f.id, "kind": e.get("kind", kind), "time": _dt(e.get("ts")),
                                "person": e.get("person"), "source": e.get("source") or e.get("gate"),
                                "direction": e.get("direction"), "accepted": e.get("accepted"),
                                "reject_reason": e.get("reject_reason"), "device": e.get("device"),
                                "ip": e.get("ip"), "on_campus_network": e.get("on_campus_network"),
                                "distance_m": e.get("geo_distance_m"), "room": e.get("room"), "id": e.get("id")})
    ev_rows.sort(key=lambda r: r["time"])

    buf = io.StringIO()
    cols = ["time", "kind", "person", "source", "direction", "accepted", "reject_reason", "device", "ip",
            "on_campus_network", "distance_m", "room", "flag", "id"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerows(ev_rows)
    events_csv = buf.getvalue().encode("utf-8-sig")

    flags_json = json.dumps([{
        "id": f.id, "rule": f.rule_or_model, "rule_label": RULE_LABELS.get(f.rule_or_model), "rule_version": f.rule_version,
        "reason": f.reason, "confidence": f.confidence, "severity": f.severity, "status": f.status,
        "dismiss_reason": f.dismiss_reason_code, "reviewer": reviewers.get(f.reviewer_id),
        "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None, "day": f.day,
        "session": f.session_id, "people": [people[p].name for p in f.person_ids if p in people],
        "notes": f.notes or [], "evidence": f.evidence} for f in flags], indent=2, default=str).encode()
    audit_json = json.dumps([{"id": a.id, "at": a.at.isoformat(), "actor": a.actor_name, "action": a.action,
                              "target": f"{a.target_type}:{a.target_id}", "before": a.before, "after": a.after,
                              "note": a.note, "prev_hash": a.prev_hash, "hash": a.hash} for a in trail],
                            indent=2, default=str).encode()

    t = now()
    sev = SEV.get(case.max_severity, case.max_severity)
    who = "".join(f"<tr><td>{escape(p.name)}</td><td>{escape(p.external_id)}</td><td>{escape(p.group_id or '')}</td>"
                  f"<td>{escape(p.department or '')}</td></tr>" for p in people.values())
    fl = ""
    for f in flags:
        dec = f.status.capitalize()
        if f.status != "open":
            dec += f" by {escape(reviewers.get(f.reviewer_id, 'reviewer'))} on {fmt_local(f.reviewed_at, True)}"
        if f.dismiss_reason_code:
            dec += f" ({escape(f.dismiss_reason_code.replace('_', ' '))})"
        notes = "".join(f"<li><b>{escape(str(n.get('by', '')))}</b> ({escape(n.get('type', '').replace('_', ' '))}): "
                        f"{escape(str(n.get('text') or n.get('message') or ''))}</li>" for n in (f.notes or []))
        s = sessions.get(f.session_id)
        fl += (f"<div class='flag'><div class='fh'><b>{escape(RULE_LABELS.get(f.rule_or_model, f.rule_or_model))}</b>"
               f"<span>{SEV.get(f.severity, f.severity)} · confidence {round(100 * f.confidence)}%</span></div>"
               f"<p>{escape(f.reason)}</p><p class='m'>{('Class: ' + escape(s.title or s.id) + ', ' + fmt_local(s.start_ts, True) + ' · ') if s else ''}"
               f"Decision: {dec}</p>{f'<ul>{notes}</ul>' if notes else ''}</div>")
    evt = "".join(f"<tr><td>{escape(r['time'])}</td><td>{escape(str(r['person'] or ''))}</td><td>{escape(str(r['source'] or ''))}"
                  f"{' ' + r['direction'] if r['direction'] else ''}</td><td>{'' if r['accepted'] is None else ('accepted' if r['accepted'] else 'rejected: ' + escape(str(r['reject_reason'])))}</td>"
                  f"<td>{escape(str(r['ip'] or ''))}{' (campus)' if r['on_campus_network'] else ''}</td>"
                  f"<td>{escape(str(r['room'] or ''))}{(' · ' + str(r['distance_m']) + ' m away') if r['distance_m'] else ''}</td></tr>"
                  for r in ev_rows[:200])
    aud = "".join(f"<tr><td>{fmt_local(a.at, True)}</td><td>{escape(a.actor_name or '')}</td><td>{escape(a.action)}</td>"
                  f"<td><code>{a.hash[:12]}</code></td></tr>" for a in trail)
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Evidence pack · {escape(case.id)}</title>
<style>body{{font:13px/1.5 system-ui,Arial,sans-serif;color:#18181b;max-width:820px;margin:24px auto;padding:0 16px}}
h1{{font-size:20px;margin:0}}h2{{font-size:15px;margin:22px 0 6px;border-bottom:1px solid #e4e4e7;padding-bottom:4px}}
table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;padding:4px 6px;border-bottom:1px solid #f4f4f5;vertical-align:top}}
th{{color:#71717a;font-weight:600;font-size:12px}}.m{{color:#71717a;font-size:12px}}.flag{{border:1px solid #e4e4e7;border-radius:8px;padding:8px 12px;margin:8px 0}}
.fh{{display:flex;justify-content:space-between;gap:12px}}.fh span{{color:#71717a;font-size:12px}}.note{{background:#fafafa;border-radius:8px;padding:8px 12px;color:#52525b}}
@media print{{body{{margin:0}}.flag{{break-inside:avoid}}}}</style></head><body>
<div class="m">CheckIt · Evidence pack · exported {fmt_local(t, True)} by {escape(exported_by.name)}</div>
<h1>{escape(case.title or 'Case ' + case.id)}</h1>
<p class="m">Case {escape(case.id)} · day {escape(case.day or '—')} · {sev} priority · status <b>{escape(case.status)}</b>
· {len(flags)} flag(s) · department {escape(case.department or '—')}</p>
<h2>People</h2><table><tr><th>Name</th><th>Roll no.</th><th>Class</th><th>Department</th></tr>{who}</table>
<h2>What was flagged and the decisions</h2>{fl}
<h2>Evidence ({len(ev_rows)} records{', first 200 shown' if len(ev_rows) > 200 else ''}; full list in events.csv)</h2>
<table><tr><th>Time</th><th>Person</th><th>Source</th><th>Outcome</th><th>Network</th><th>Where</th></tr>{evt}</table>
<h2>Audit trail</h2><table><tr><th>When</th><th>Who</th><th>Action</th><th>Hash</th></tr>{aud or '<tr><td colspan=4>No actions yet.</td></tr>'}</table>
<p class="note">Flags are prompts for human review, not findings of misconduct. The person concerned may respond and
their appeal is included above. The SHA-256 of every file in this pack is listed in manifest.json; the audit
hashes chain to the system's tamper-evident log (Audit log → Verify chain).</p></body></html>""".encode()

    files = {"summary.html": html, "events.csv": events_csv, "flags.json": flags_json, "audit_trail.json": audit_json}
    manifest = {"case_id": case.id, "exported_at": t.isoformat(), "exported_by": exported_by.name,
                "audit_chain_head": trail[-1].hash if trail else None,
                "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    files["manifest.json"] = json.dumps(manifest, indent=2).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return out.getvalue(), manifest["files"]["summary.html"]
