"""Keep every signed-in request inside its own institution (tenant).

Once current_user() knows who is calling, it tags the request's database session with their tenant.
From then on every ORM read in that request (lists, counts, reports, db.get by id) only sees rows of
that tenant, so a college user never sees a company's people, classes or cases, and the other way
round. Tables without their own tenant_id are limited through the person or session they belong to.

Background jobs, the seed and sign-in itself run without a tag and see everything, as before.
Pass execution_options(all_tenants=True) to a query that must cross tenants on purpose.
"""
from contextlib import contextmanager

from sqlalchemy import event, select
from sqlalchemy.orm import Session, with_loader_criteria

from backend.models import (
    AttendanceRecord, CardAssignment, DeviceBinding, Enrollment, Person, QrSession, Session as ClassSession,
    SessionChange,
)
from backend.core.db import Base

TENANT_KEY = "tenant_id"


def set_tenant(db: Session, tenant_id: str) -> None:
    db.info[TENANT_KEY] = tenant_id


@contextmanager
def tenant_scope(db: Session, tenant_id: str):
    """Limit reads to one tenant for this block, also when no user is signed in (scheduled emails, n8n)."""
    before = db.info.get(TENANT_KEY)
    db.info[TENANT_KEY] = tenant_id
    try:
        yield
    finally:
        if before is None:
            db.info.pop(TENANT_KEY, None)
        else:
            db.info[TENANT_KEY] = before


def _tenant_models():
    return [m.class_ for m in Base.registry.mappers if "tenant_id" in m.columns]


@event.listens_for(Session, "do_orm_execute")
def _only_own_tenant(state):
    tid = state.session.info.get(TENANT_KEY)
    if not tid or not state.is_select or state.execution_options.get("all_tenants"):
        return
    opts = [with_loader_criteria(m, lambda cls: cls.tenant_id == tid, include_aliases=True) for m in _tenant_models()]
    people = select(Person.id).where(Person.tenant_id == tid)
    classes = select(ClassSession.id).where(ClassSession.tenant_id == tid)
    opts += [
        with_loader_criteria(Enrollment, lambda cls: cls.person_id.in_(people), include_aliases=True),
        with_loader_criteria(CardAssignment, lambda cls: cls.person_id.in_(people), include_aliases=True),
        with_loader_criteria(DeviceBinding, lambda cls: cls.person_id.in_(people), include_aliases=True),
        with_loader_criteria(AttendanceRecord, lambda cls: cls.session_id.in_(classes), include_aliases=True),
        with_loader_criteria(SessionChange, lambda cls: cls.session_id.in_(classes), include_aliases=True),
        with_loader_criteria(QrSession, lambda cls: cls.session_id.in_(classes), include_aliases=True),
    ]
    state.statement = state.statement.options(*opts)
