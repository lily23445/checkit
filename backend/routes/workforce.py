"""Organization-only: shift timesheets, late marks, overtime, loss of pay and the payroll export.
Education tenants use the attendance planner (minimum-percentage rule) instead and get a 400 here."""
import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session as DbSession

from backend.core.db import get_db
from backend.core.security import REVIEWERS, current_user, require
from backend.core.tenancy import get_tenant, tenant_config
from backend.core.timeutil import local_date, now
from backend.models import Person, User
from backend.services import workforce as W

router = APIRouter(prefix="/api/workforce", tags=["workforce"])


def _org_only(db, user):
    if get_tenant(db, user.tenant_id).mode != "organization":
        raise HTTPException(400, "Timesheets are for organizations. Colleges use the attendance planner.")


def _ym(month: str | None) -> tuple[int, int]:
    if month:
        y, m = month.split("-")
        return int(y), int(m)
    d = local_date(now())
    return d.year, d.month


def _scope(user: User, department: str | None) -> str | None:
    # a team manager sees their own department only
    return user.department if user.role == "reviewer" and user.department else (department or None)


@router.get("/timesheet")
def timesheet(month: str | None = None, department: str | None = None, format: str = "json",
              db: DbSession = Depends(get_db), user: User = Depends(require(*REVIEWERS))):
    _org_only(db, user)
    y, m = _ym(month)
    out = W.build_timesheet(db, user.tenant_id, tenant_config(db, user.tenant_id), y, m, _scope(user, department))
    if format == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=W.PAYROLL_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out["rows"])
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f"attachment; filename=payroll_{out['month']}.csv"})
    return out


@router.get("/people/{pid}")
def person_timesheet(pid: str, month: str | None = None, db: DbSession = Depends(get_db),
                     user: User = Depends(require(*REVIEWERS, "capturer"))):
    _org_only(db, user)
    p = db.get(Person, pid)
    if not p:
        raise HTTPException(404, "Not found")
    y, m = _ym(month)
    out = W.build_timesheet(db, user.tenant_id, tenant_config(db, user.tenant_id), y, m, person_id=pid, with_days=True)
    return {**out, "row": out["rows"][0] if out["rows"] else None}


@router.get("/me")
def my_timesheet(month: str | None = None, db: DbSession = Depends(get_db), user: User = Depends(current_user)):
    _org_only(db, user)
    if not user.person_id:
        raise HTTPException(404, "Your account is not linked to an employee record.")
    y, m = _ym(month)
    out = W.build_timesheet(db, user.tenant_id, tenant_config(db, user.tenant_id), y, m, person_id=user.person_id,
                            with_days=True)
    return {**out, "row": out["rows"][0] if out["rows"] else None}
