"""Attendance sheet upload (CSV/Excel) for one class."""
import io
from datetime import datetime

import pytest
from openpyxl import Workbook

from backend.adapters import erp_csv

ROSTER = [{"person_id": "p1", "external_id": "23CE001", "name": "A"},
          {"person_id": "p2", "external_id": "23CE002", "name": "B"}]


def test_csv_present_absent_unmatched_and_errors():
    csv = ("Roll No,Name,Attendance,Timestamp\n23ce001,A,P,2026-12-18T09:05:00\n23CE002,B,A,\n"
           "99XX1,Z,P,\n,NoRoll,P,\n23CE001,A,maybe,\n").encode()
    r = erp_csv.parse_session_sheet(csv, "s.csv", "ses1", ROSTER)
    assert [e.person_id for e in r["events"]] == ["p1"]
    assert r["events"][0].ts.tzinfo is not None  # local time from the sheet gets a timezone
    assert r["skipped_absent"] == 1
    assert [u["external_id"] for u in r["unmatched"]] == ["99XX1"]
    assert len(r["errors"]) == 2


def test_xlsx_with_excel_datetime():
    wb = Workbook(); ws = wb.active
    ws.append(["external_id", "status", "marked_at"]); ws.append(["23CE002", "present", datetime(2026, 12, 18, 9, 0)])
    buf = io.BytesIO(); wb.save(buf)
    r = erp_csv.parse_session_sheet(buf.getvalue(), "s.xlsx", "ses1", ROSTER)
    assert r["events"][0].person_id == "p2" and r["events"][0].ts.tzinfo is not None


def test_rejects_other_files_and_missing_columns():
    with pytest.raises(ValueError):
        erp_csv.parse_session_sheet(b"x", "s.pdf", "ses1", ROSTER)
    with pytest.raises(ValueError):
        erp_csv.parse_session_sheet(b"name,foo\nA,1\n", "s.csv", "ses1", ROSTER)
