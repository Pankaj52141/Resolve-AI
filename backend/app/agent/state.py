"""Case lifecycle. The AI chooses *what to do* dynamically, but status changes
pass through these guards so that it cannot, for example, close a case the
requester has not confirmed, or skip approval."""
from __future__ import annotations

CATEGORIES = ["bug", "feature_request", "enhancement", "config_operational", "duplicate", "needs_more_info"]

STATUSES = [
    "gathering",           # understanding the problem
    "investigating",       # autonomous technical investigation
    "awaiting_info",       # blocked on a human answer
    "prd_drafting",        # product requirement being shaped
    "awaiting_approval",   # PRD (or change) awaiting stakeholder approval
    "in_progress",         # engineering tickets being worked
    "fix_in_review",       # AI-authored PR awaiting human review
    "escalated",           # handed to engineering/ops with full report
    "pending_validation",  # delivered; waiting for requester to confirm it solved the problem
    "resolved",            # requester confirmed
    "closed",
    "duplicate",
]

# from-status -> allowed to-statuses (for the AI). Humans with the right role may force any.
AI_TRANSITIONS: dict[str, set[str]] = {
    "gathering": {"investigating", "awaiting_info", "prd_drafting", "pending_validation", "duplicate", "escalated"},
    "investigating": {"gathering", "awaiting_info", "fix_in_review", "escalated", "pending_validation", "prd_drafting"},
    "awaiting_info": {"gathering", "investigating", "prd_drafting", "escalated", "pending_validation"},
    "prd_drafting": {"gathering", "awaiting_info", "awaiting_approval", "investigating"},
    "awaiting_approval": {"prd_drafting", "in_progress"},
    "in_progress": {"pending_validation", "escalated", "prd_drafting"},
    "fix_in_review": {"investigating", "pending_validation", "escalated"},
    "escalated": {"investigating", "pending_validation", "in_progress"},
    "pending_validation": {"resolved", "investigating", "gathering", "prd_drafting", "in_progress"},
    "resolved": {"closed", "investigating", "gathering"},
    "duplicate": {"gathering", "investigating", "closed"},
    "closed": {"gathering", "investigating"},  # reopen
}

TERMINAL = {"resolved", "closed"}


def check_transition(current: str, target: str) -> str | None:
    """Return an error string if the AI may not move current -> target."""
    if target not in STATUSES:
        return f"Unknown status '{target}'. Valid: {STATUSES}"
    if current == target:
        return None
    if target not in AI_TRANSITIONS.get(current, set()):
        return (f"Transition {current} -> {target} is not allowed for the AI. "
                f"Allowed from {current}: {sorted(AI_TRANSITIONS.get(current, set()))}")
    return None
