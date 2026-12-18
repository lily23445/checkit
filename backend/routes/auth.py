from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.security import create_token, current_user, verify_password
from backend.core.tenancy import get_tenant
from backend.models import Person, User
from backend.routes.common import person_out, user_out

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


class DemoLoginIn(BaseModel):
    user_id: str


def _session_payload(db, u: User) -> dict:
    t = get_tenant(db, u.tenant_id)
    p = db.get(Person, u.person_id) if u.person_id else None
    return {"token": create_token(u), "user": user_out(u), "person": person_out(p) if p else None,
            "tenant": {"id": t.id, "name": t.name, "mode": t.mode, "timezone": t.timezone}}


@router.post("/login")
def login(body: LoginIn, db: DbSession = Depends(get_db)):
    email = body.email.strip().lower()
    if not email or not body.password:
        raise HTTPException(422, "Enter both your email and your password.")
    u = db.execute(select(User).where(User.email == email)).scalar()
    if not u:
        raise HTTPException(401, f"No account uses {email}. Check the spelling, or ask your teacher or "
                                 "administrator to create your account.")
    if not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "That password is not correct for this account. Passwords are case-sensitive; "
                                 "if you were given a temporary password, copy it exactly.")
    return _session_payload(db, u)


@router.get("/demo-users")
def demo_users(q: str = "", mode: str = "education", db: DbSession = Depends(get_db)):
    """Role switcher for demos: the people of the demo institution for this audience (a college for
    education, a company for organization), never a mix. Disabled when DEMO_MODE=false."""
    if not get_settings().demo_mode:
        raise HTTPException(404)
    from sqlalchemy import func
    from backend.models import Tenant
    tenant = (db.execute(select(Tenant).where(Tenant.mode == mode).order_by(Tenant.id)).scalars().first()
              or db.execute(select(Tenant).order_by(Tenant.id)).scalars().first())
    if tenant is None:
        return {"tenant": None, "staff": [], "subjects": [], "subject_count": 0}
    staff = db.execute(select(User).where(User.tenant_id == tenant.id, User.role != "subject")
                       .order_by(User.role, User.name)).scalars().all()
    sq = select(User).where(User.tenant_id == tenant.id, User.role == "subject")
    if q:
        sq = sq.join(Person, Person.id == User.person_id).where(
            or_(Person.name.ilike(f"%{q}%"), Person.external_id.ilike(f"%{q}%")))
    subjects = db.execute(sq.order_by(User.name).limit(25)).scalars().all()
    n = db.execute(select(func.count()).select_from(User).where(User.tenant_id == tenant.id, User.role == "subject")).scalar()
    return {"tenant": {"id": tenant.id, "name": tenant.name, "mode": tenant.mode}, "subject_count": n,
            "staff": [user_out(u) for u in staff], "subjects": [user_out(u) for u in subjects]}


@router.post("/demo-login")
def demo_login(body: DemoLoginIn, db: DbSession = Depends(get_db)):
    if not get_settings().demo_mode:
        raise HTTPException(404)
    u = db.get(User, body.user_id)
    if not u:
        raise HTTPException(404, "Unknown user")
    return _session_payload(db, u)


@router.get("/me")
def me(user: User = Depends(current_user), db: DbSession = Depends(get_db)):
    p = _session_payload(db, user)
    p.pop("token")
    return p
