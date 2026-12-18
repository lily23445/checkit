"""RFID gate controller. Payload: {card_id, gate_id, ts, direction?, event_id?} or {"scans": [...]}.
Gate scans are EntryLogs (they have no session); bounce dedupe is applied at ingest."""
from backend.schemas import EntryLogIn

SOURCE = "rfid"


def parse(payload: dict) -> list:
    rows = payload.get("scans") if isinstance(payload.get("scans"), list) else [payload]
    out = []
    for r in rows:
        out.append(EntryLogIn(card_id=r.get("card_id"), person_id=r.get("person_id"), gate_id=r["gate_id"],
                              direction=r.get("direction", "in"), ts=r["ts"], source=SOURCE,
                              source_event_id=r.get("event_id")))
    return out
