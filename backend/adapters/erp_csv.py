"""Manual CSV / ERP export. Column mapping is configurable; defaults below.
Only 'present'-like rows become events. Re-importing identical rows is a no-op (idempotency).
Rows that change a past session's status long after it ended are kept and checked by rule I1."""
import csv
import io

from backend.schemas import EventIn

SOURCE = "csv"
DEFAULT_MAPPING = {"person": "roll_no", "session": "session_id", "status": "status", "ts": "timestamp"}
PRESENT = {"p", "present", "1", "yes", "y", "late"}


def preview(content: bytes, n: int = 20) -> dict:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    rows = [r for _, r in zip(range(n), reader)]
    return {"columns": reader.fieldnames or [], "rows": rows}


def parse(content: bytes, mapping: dict | None = None) -> tuple[list[EventIn], list[dict]]:
    m = {**DEFAULT_MAPPING, **(mapping or {})}
    text = content.decode("utf-8-sig", errors="replace")
    events, errors = [], []
    for i, r in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        try:
            status = (r.get(m["status"]) or "present").strip().lower()
            if status not in PRESENT:
                continue
            events.append(EventIn(external_id=r[m["person"]].strip(), session_id=(r.get(m["session"]) or "").strip() or None,
                                  ts=r[m["ts"]].strip(), source=SOURCE,
                                  source_metadata={"row": i, "status": status},
                                  idempotency_key=f"csv:{r[m['person']].strip()}:{(r.get(m['session']) or '').strip()}:{status}"))
        except (KeyError, ValueError) as exc:
            errors.append({"row": i, "error": f"{type(exc).__name__}: {exc}", "raw": r})
    return events, errors
