"""Proactive ownership & follow-up engine.

ResolveAI's responsibility does not end when a PRD or ticket is created.
This module periodically scans active cases for:
  - Stale pending approvals
  - Blocked or stale engineering tickets
  - Cases waiting too long on requester info or requester validation
  - Unresolved requirement conflicts
  - Open AI-authored pull requests awaiting engineer review
"""
from __future__ import annotations

import logging
import threading
from datetime import timedelta

from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_scope
from .models import Approval, Case, Conflict, PullRequest, Ticket, utcnow
from .services import audit, notify, notify_role

log = logging.getLogger("resolveai.followup")

_stop_event = threading.Event()
_thread: threading.Thread | None = None


def run_followup_sweep(
    db: Session,
    *,
    stale_hours: float | None = None,
    force: bool = False,
) -> dict:
    s = get_settings()
    hours = s.followup_stale_hours if stale_hours is None else stale_hours
    cutoff = utcnow() - timedelta(hours=hours)
    now = utcnow()

    actions: list[dict] = []
    counts = {
        "approvals_nudged": 0,
        "tickets_nudged": 0,
        "blocked_tickets_escalated": 0,
        "cases_nudged": 0,
        "conflicts_nudged": 0,
        "prs_nudged": 0,
    }

    active_cases = (
        db.query(Case)
        .filter(~Case.status.in_(["resolved", "closed", "duplicate"]))
        .all()
    )

    for case in active_cases:
        # 1. Pending approvals
        pending_approvals = (
            db.query(Approval)
            .filter_by(case_id=case.id, status="pending")
            .all()
        )
        for app in pending_approvals:
            last = app.last_reminded_at or app.requested_at
            if force or last <= cutoff:
                notify(
                    db,
                    app.approver_id,
                    f"Reminder: PRD v{app.subject_version} on case #{case.id} ('{case.title}') "
                    "is awaiting your approval.",
                    case_id=case.id,
                    kind="followup",
                )
                app.last_reminded_at = now
                counts["approvals_nudged"] += 1
                actions.append(
                    {"type": "approval_nudge", "case_id": case.id, "approval_id": app.id}
                )
                audit(
                    db,
                    "followup_approval_nudged",
                    case_id=case.id,
                    actor_type="system",
                    details={"approval_id": app.id, "approver_id": app.approver_id},
                )

        # 2. Tickets (blocked or stale)
        tickets = (
            db.query(Ticket)
            .filter(Ticket.case_id == case.id, ~Ticket.status.in_(["done", "wont_do"]))
            .all()
        )
        for t in tickets:
            last = t.last_followup_at or t.updated_at or t.created_at
            if t.status == "blocked" and (force or last <= cutoff):
                msg = (
                    f"Follow-up on blocked ticket #{t.id} ('{t.title}') for case #{case.id}: "
                    f"{t.blocker_note or 'blocker requires attention'}."
                )
                if t.assignee_id:
                    notify(db, t.assignee_id, msg, case_id=case.id, kind="followup")
                else:
                    notify_role(db, t.assignee_role or "engineer", msg, case_id=case.id, kind="followup")
                notify_role(db, "pm", msg, case_id=case.id, kind="followup")
                t.last_followup_at = now
                counts["blocked_tickets_escalated"] += 1
                actions.append({"type": "blocked_ticket", "case_id": case.id, "ticket_id": t.id})
                audit(
                    db,
                    "followup_blocked_ticket",
                    case_id=case.id,
                    actor_type="system",
                    details={"ticket_id": t.id, "blocker": t.blocker_note},
                )
            elif force or last <= cutoff:
                msg = f"Status check on ticket #{t.id} ('{t.title}') for case #{case.id} (currently {t.status})."
                if t.assignee_id:
                    notify(db, t.assignee_id, msg, case_id=case.id, kind="followup")
                else:
                    notify_role(db, t.assignee_role or "engineer", msg, case_id=case.id, kind="followup")
                t.last_followup_at = now
                counts["tickets_nudged"] += 1
                actions.append({"type": "ticket_nudge", "case_id": case.id, "ticket_id": t.id})
                audit(
                    db,
                    "followup_ticket_nudged",
                    case_id=case.id,
                    actor_type="system",
                    details={"ticket_id": t.id, "status": t.status},
                )

        # 3. Open PRs awaiting review
        open_prs = db.query(PullRequest).filter_by(case_id=case.id, status="open").all()
        for pr in open_prs:
            if force or pr.created_at <= cutoff:
                notify_role(
                    db,
                    "engineer",
                    f"Reminder: AI fix PR #{pr.id} ('{pr.title}') on case #{case.id} awaits code review.",
                    case_id=case.id,
                    kind="followup",
                )
                counts["prs_nudged"] += 1
                actions.append({"type": "pr_nudge", "case_id": case.id, "pr_id": pr.id})

        # 4. Open conflicts
        open_conflicts = db.query(Conflict).filter_by(case_id=case.id, status="open").all()
        for cf in open_conflicts:
            if force or cf.created_at <= cutoff:
                notify_role(
                    db,
                    "pm",
                    f"Reminder: Requirement conflict #{cf.id} ({cf.key}) on case #{case.id} blocks approval.",
                    case_id=case.id,
                    kind="followup",
                )
                counts["conflicts_nudged"] += 1
                actions.append({"type": "conflict_nudge", "case_id": case.id, "conflict_id": cf.id})

        # 5. Stale awaiting_info / pending_validation cases
        if case.status in ("awaiting_info", "pending_validation") and (
            force or case.last_activity_at <= cutoff
        ):
            prompt = (
                f"Reminder: Case #{case.id} ('{case.title}') is awaiting your confirmation that the solution works."
                if case.status == "pending_validation"
                else f"Reminder: Case #{case.id} ('{case.title}') is waiting for your additional details."
            )
            notify(db, case.requester_id, prompt, case_id=case.id, kind="followup")
            case.last_activity_at = now
            counts["cases_nudged"] += 1
            actions.append({"type": "case_nudge", "case_id": case.id, "status": case.status})
            audit(
                db,
                "followup_case_nudged",
                case_id=case.id,
                actor_type="system",
                details={"status": case.status},
            )

    db.flush()
    return {"checked_cases": len(active_cases), "counts": counts, "actions": actions}


def _loop(interval_seconds: int) -> None:
    while not _stop_event.wait(interval_seconds):
        try:
            with session_scope() as db:
                res = run_followup_sweep(db)
                total = sum(res["counts"].values())
                if total:
                    log.info("Follow-up sweep sent %s reminders", total)
        except Exception:
            log.exception("Follow-up scheduler error")


def start_scheduler() -> None:
    global _thread
    s = get_settings()
    if not s.enable_scheduler or (_thread and _thread.is_alive()):
        return
    _stop_event.clear()
    _thread = threading.Thread(
        target=_loop,
        args=(max(10, s.followup_interval_seconds),),
        daemon=True,
        name="followup-scheduler",
    )
    _thread.start()


def stop_scheduler() -> None:
    _stop_event.set()
