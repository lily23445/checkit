"""Manual CSV / ERP export. Column mapping is configurable; defaults below.
Only 'present'-like rows become events. Re-importing identical rows is a no-op (idempotency).
Rows that change a past session's status long after it ended are kept and checked by rule I1."""
import csv
import io
import re
from datetime import datetime
from io import BytesIO

from backend.core.timeutil import now, to_utc
from backend.schemas import EventIn

SOURCE = "csv"
DEFAULT_MAPPING = {"person": "roll_no", "session": "session_id", "status": "status", "ts": "timestamp"}
PRESENT = {"p", "present", "1", "yes", "y", "late"}
ABSENT = {"a", "absent", "ab", "x", "0", "no", "n"}


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _header_key(value) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _cell_text(value).lower()).strip("_")


def parse_session_sheet(content: bytes, filename: str, session_id: str, roster: list[dict]) -> dict:
    """Parse a session attendance sheet; only enrolled people become normalized events."""
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix == "csv":
        rows = csv.reader(io.StringIO(content.decode("utf-8-sig", errors="replace")))
    elif suffix == "xlsx":
        from zipfile import BadZipFile

        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException

        try:
            workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
            raise ValueError("Could not read this Excel workbook.") from exc
        try:
            rows = workbook.active.iter_rows(values_only=True)
            all_rows = list(rows)
        finally:
            workbook.close()
        rows = iter(all_rows)
    else:
        raise ValueError("Upload a .csv or .xlsx file.")

    header = next(rows, None)
    if not header:
        raise ValueError("The sheet is empty or has no header row.")
    headers = [_header_key(value) for value in header]

    def find_column(names):
        return next((i for i, value in enumerate(headers) if value in names), None)

    person_col = find_column({"roll_no", "roll_number", "external_id", "student_id", "person_id"})
    name_col = find_column({"name", "student_name", "person_name"})
    status_col = find_column({"status", "attendance", "attendance_status"})
    timestamp_col = find_column({"timestamp", "marked_at"})
    if person_col is None or status_col is None:
        raise ValueError("The sheet needs a roll_no/external_id column and a status/attendance column.")

    by_external_id = {_cell_text(person["external_id"]).casefold(): person for person in roster}
    events, unmatched, errors = [], [], []
    skipped_absent = 0
    for row_number, values in enumerate(rows, start=2):
        if not any(_cell_text(value) for value in values):
            continue
        external_id = _cell_text(values[person_col] if person_col < len(values) else None)
        name = _cell_text(values[name_col] if name_col is not None and name_col < len(values) else None)
        if not external_id:
            errors.append({"row": row_number, "name": name, "error": "Missing roll number / external ID."})
            continue
        person = by_external_id.get(external_id.casefold())
        if person is None:
            unmatched.append({"row": row_number, "external_id": external_id, "name": name})
            continue
        status = _cell_text(values[status_col] if status_col < len(values) else None).lower()
        if status in ABSENT:
            skipped_absent += 1
            continue
        if status not in PRESENT:
            errors.append({"row": row_number, "external_id": external_id, "name": name,
                           "error": f"Unrecognized attendance status: {status or '(blank)'}."})
            continue

        raw_timestamp = values[timestamp_col] if timestamp_col is not None and timestamp_col < len(values) else None
        timestamp_provided = bool(_cell_text(raw_timestamp))
        try:
            if not timestamp_provided:
                ts = now()
            elif isinstance(raw_timestamp, datetime):
                ts = to_utc(raw_timestamp)  # Excel times have no timezone: read them as the institute's local time
            else:
                ts = to_utc(datetime.fromisoformat(_cell_text(raw_timestamp).replace("Z", "+00:00")))
        except (TypeError, ValueError):
            errors.append({"row": row_number, "external_id": external_id, "name": name,
                           "error": "Timestamp must be an ISO date/time."})
            continue
        events.append(EventIn(
            person_id=person["person_id"], session_id=session_id, ts=ts, source=SOURCE,
            source_metadata={"upload": "session_sheet", "row": row_number, "status": status,
                             "timestamp_provided": timestamp_provided},
            idempotency_key=f"sheet:{session_id}:{person['person_id']}",
        ))
    return {"events": events, "unmatched": unmatched, "errors": errors, "skipped_absent": skipped_absent}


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
