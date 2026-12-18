"""Fingerprint / iris terminals. Payload: {external_id, device_id, ts, match_score, template_version,
gate_id?, direction?, session_id?, event_id?} or {"punches": [...]}.
A punch is an attendance event (for shifts) and, when the terminal sits at a gate, an entry log too."""
from backend.schemas import EntryLogIn, EventIn

SOURCE = "biometric"


def parse(payload: dict) -> list:
    rows = payload.get("punches") if isinstance(payload.get("punches"), list) else [payload]
    out = []
    for r in rows:
        meta = {"device_id": r.get("device_id"), "template_version": r.get("template_version"),
                "match_score": r.get("match_score"), "site": r.get("site")}
        out.append(EventIn(external_id=r.get("external_id"), person_id=r.get("person_id"),
                           session_id=r.get("session_id"), ts=r["ts"], source=SOURCE,
                           source_event_id=r.get("event_id"), raw_confidence=r.get("match_score"),
                           device_fp=f"bio-{r.get('device_id')}", source_metadata=meta))
        if r.get("gate_id"):
            out.append(EntryLogIn(person_id=r.get("person_id"), gate_id=r["gate_id"],
                                  direction=r.get("direction", "in"), ts=r["ts"], source=SOURCE,
                                  source_event_id=f"{r.get('event_id')}-gate" if r.get("event_id") else None))
    return out
