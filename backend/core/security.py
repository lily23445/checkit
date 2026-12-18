from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session as DbSession

from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.timeutil import now
from backend.models import User

ALGO = "HS256"
_bearer = HTTPBearer(auto_error=False)

ROLE_RANK = {"subject": 0, "capturer": 1, "reviewer": 2, "oversight": 3, "admin": 4}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user: User) -> str:
    s = get_settings()
    payload = {"sub": user.id, "role": user.role, "tid": user.tenant_id,
               "exp": now() + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm=ALGO)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: DbSession = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        payload = jwt.decode(creds.credentials, get_settings().secret_key, algorithms=[ALGO])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, sign in again")
    user = db.get(User, payload["sub"])
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown user")
    from backend.core.tenant_filter import set_tenant
    set_tenant(db, user.tenant_id)  # from here on this request only reads its own institution's data
    return user


def require(*roles: str):
    """Allow the listed roles. 'admin' is always allowed."""
    def dep(user: User = Depends(current_user)) -> User:
        if user.role != "admin" and user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(roles)}")
        return user
    return dep


STAFF = ("capturer", "reviewer", "oversight")
REVIEWERS = ("reviewer", "oversight")
