"""Optional face-recognition add-on (never required). Payload from an edge camera service:
{person_id|external_id, camera_id, ts, confidence, liveness, session_id?, event_id?}.
Raw frames are never accepted or stored: only the match result. Consent is checked at ingest."""
from backend.schemas import EventIn

SOURCE = "face"
REQUIRES_CONSENT = True


def parse(payload: dict) -> list:
    rows = payload.get("matches") if isinstance(payload.get("matches"), list) else [payload]
    return [EventIn(person_id=r.get("person_id"), external_id=r.get("external_id"),
                    session_id=r.get("session_id"), ts=r["ts"], source=SOURCE,
                    source_event_id=r.get("event_id"), raw_confidence=r.get("confidence"),
                    device_fp=f"cam-{r.get('camera_id')}",
                    source_metadata={"camera_id": r.get("camera_id"), "liveness": r.get("liveness")})
            for r in rows]
