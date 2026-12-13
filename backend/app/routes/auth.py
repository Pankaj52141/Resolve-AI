from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import ROLES, create_token, get_current_user, hash_password, require, verify_password
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..services import audit

router = APIRouter(prefix="/api", tags=["auth"])


class LoginReq(BaseModel):
    email: str
    password: str


class CreateUserReq(BaseModel):
    email: str
    name: str
    role: str
    team: str = ""
    password: str = "demo123"


def _user_dict(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "team": u.team}


@router.post("/auth/login")
def login(body: LoginReq, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return {"token": create_token(user), "user": _user_dict(user)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return _user_dict(user)


@router.get("/auth/demo-users")
def demo_users(db: Session = Depends(get_db)):
    s = get_settings()
    if not s.seed_demo_data:
        return {"users": [], "demo_password": None}
    users = db.query(User).order_by(User.id.asc()).all()
    return {"users": [_user_dict(u) for u in users], "demo_password": s.demo_password}


@router.get("/users")
def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"users": [_user_dict(u) for u in db.query(User).order_by(User.id.asc()).all()]}


@router.post("/users")
def create_user(
    body: CreateUserReq,
    admin: User = Depends(require("admin:users")),
    db: Session = Depends(get_db),
):
    if body.role not in ROLES:
        raise HTTPException(400, f"Invalid role. Valid: {ROLES}")
    email = body.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "User email already exists")
    u = User(
        email=email,
        name=body.name.strip(),
        role=body.role,
        team=body.team.strip(),
        password_hash=hash_password(body.password),
    )
    db.add(u)
    db.flush()
    audit(db, "user_created", actor_type="user", actor=admin.name, details={"email": email, "role": body.role})
    db.commit()
    return _user_dict(u)
