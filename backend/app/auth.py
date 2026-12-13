"""Authentication (JWT) and role-based access control.

RBAC is enforced in two places:
  1. HTTP endpoints (`require(permission)`), for humans.
  2. Agent tool registry (see agent/tools.py), for the AI. The AI acts with its
     own service identity whose capabilities are a fixed, auditable list —
     it can never merge a PR, approve a PRD or write to production data.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Case, CaseParticipant, User

ROLES = ["requester", "stakeholder", "pm", "engineer", "admin"]

PERMISSIONS: dict[str, set[str]] = {
    "case:create": set(ROLES),
    "case:view_all": {"pm", "engineer", "admin"},
    "classification:override": {"pm", "engineer", "admin"},
    "prd:edit": {"pm", "admin"},
    "prd:approve": {"stakeholder", "pm", "admin"},
    "conflict:resolve": {"pm", "admin"},
    "pr:review": {"engineer", "admin"},
    "ticket:update": {"engineer", "pm", "admin"},
    "kb:manage": {"pm", "engineer", "admin"},
    "observability:view": {"pm", "engineer", "admin"},
    "eval:run": {"engineer", "admin"},
    "admin:settings": {"admin"},
    "admin:users": {"admin"},
}

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, dk_hex = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000)
    return hmac.compare_digest(dk.hex(), dk_hex)


def create_token(user: User) -> str:
    s = get_settings()
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=s.jwt_expiry_hours),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, int(payload["sub"]))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return user


def has_perm(user: User, perm: str) -> bool:
    return user.role in PERMISSIONS.get(perm, set())


def require(perm: str):
    def dep(user: User = Depends(get_current_user)) -> User:
        if not has_perm(user, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{user.role}' lacks permission '{perm}'")
        return user

    return dep


def can_access_case(db: Session, user: User, case: Case) -> bool:
    if has_perm(user, "case:view_all") or case.requester_id == user.id:
        return True
    return (
        db.query(CaseParticipant).filter_by(case_id=case.id, user_id=user.id).first() is not None
    )


def get_case_or_403(db: Session, user: User, case_id: int) -> Case:
    case = db.get(Case, case_id)
    if not case:
        raise HTTPException(404, "Case not found")
    if not can_access_case(db, user, case):
        raise HTTPException(403, "You do not have access to this case")
    return case
