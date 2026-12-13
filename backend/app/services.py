"""Small cross-cutting helpers: audit log, notifications, runtime settings."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent, Notification, Setting, User

DEFAULT_SETTINGS: dict[str, Any] = {
    # Governance
    "autofix_enabled": True,          # may the AI edit code in an isolated workspace & open PRs?
    "require_pr_review": True,        # merging always needs a human engineer (cannot be disabled by AI)
    "max_fix_attempts": 3,
    # Fault injection (for demonstrating failure handling)
    "fault_llm_error_rate": 0.0,      # 0..1 probability an LLM call raises
    "fault_tool_error": "",          # name of a tool that will raise on call
    "fault_test_runner_crash": False, # test runner reports infrastructure failure
}


def audit(db: Session, action: str, *, case_id: int | None = None, actor_type: str = "system",
          actor: str = "", details: dict | None = None) -> AuditEvent:
    ev = AuditEvent(case_id=case_id, actor_type=actor_type, actor=actor, action=action,
                    details=details or {})
    db.add(ev)
    db.flush()
    return ev


def notify(db: Session, user_ids: list[int] | int, message: str, *, case_id: int | None = None,
           kind: str = "info") -> None:
    if isinstance(user_ids, int):
        user_ids = [user_ids]
    for uid in set(user_ids):
        db.add(Notification(user_id=uid, case_id=case_id, message=message, kind=kind))
    db.flush()


def notify_role(db: Session, role: str, message: str, *, case_id: int | None = None,
                kind: str = "info") -> list[int]:
    ids = [u.id for u in db.query(User).filter(User.role == role).all()]
    if ids:
        notify(db, ids, message, case_id=case_id, kind=kind)
    return ids


def get_setting(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    if row is None:
        return DEFAULT_SETTINGS.get(key)
    return row.value.get("v")


def set_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value={"v": value}))
    else:
        row.value = {"v": value}
    db.flush()


def all_settings(db: Session) -> dict[str, Any]:
    return {k: get_setting(db, k) for k in DEFAULT_SETTINGS}
