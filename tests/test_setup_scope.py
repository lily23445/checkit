"""Setup uploads are saved per department and division."""
import pytest
from fastapi import HTTPException

from backend.routes.setup import _rows, _scope


def test_division_gets_department_prefix():
    assert _scope("cs", "se-a") == ("CS", "CS-SE-A")
    assert _scope("CS", "CS-SE-A") == ("CS", "CS-SE-A")  # already prefixed
    assert _scope("it", "TE B") == ("IT", "IT-TE-B")
    assert _scope("CS", "") == ("CS", None)
    assert _scope("", "") == (None, None)


def test_division_needs_a_department():
    with pytest.raises(HTTPException):
        _scope("", "SE-A")


def test_rows_read_csv_and_excel():
    from io import BytesIO
    from openpyxl import Workbook
    assert _rows(b"Person_ID , Name\n 1 , Riya \n") == [{"person_id": "1", "name": "Riya"}]
    wb = Workbook(); ws = wb.active; ws.append(["person_id", "name"]); ws.append([2024001.0, "Riya"]); ws.append([None, None])
    buf = BytesIO(); wb.save(buf)
    assert _rows(buf.getvalue(), "r.xlsx") == [{"person_id": "2024001", "name": "Riya"}]
