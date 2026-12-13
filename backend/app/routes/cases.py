from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import sandbox_ops
from ..agent.orchestrator import run_agent, trigger_agent_async
from ..agent.state import CATEGORIES
from ..auth import can_access_case, get_case_or_403, get_current_user, has_perm, require
from ..db import get_db
from ..models import (
    PRD,
    AgentRun,
    Approval,
    AuditEvent,
    Case,
    CaseParticipant,
    ClassificationHistory,
    Conflict,
    Feedback,
    FixAttempt,
    KnowledgeItem,
    Message,
    PRDVersion,
    PullRequest,
    RequirementDecision,
    TestRun,
    Ticket,
    ToolCall,
    User,
    utcnow,
)
from ..services import audit, notify, notify_role

router = APIRouter(prefix="/api", tags=["cases"])


class CreateCaseReq(BaseModel):
    title: str = ""
    message: str
    priority: str = "medium"
    sync: bool = False


class PostMessageReq(BaseModel):
    content: str
    run_agent: bool = True
    sync: bool = False


class AddParticipantReq(BaseModel):
    email: str | None = None
    user_id: int | None = None
    role_in_case: str = "stakeholder"


class OverrideClassReq(BaseModel):
    category: str
    rationale: str


class ValidateReq(BaseModel):
    solved: bool
    comment: str = ""


class FeedbackReq(BaseModel):
    target: str = "response"
    rating: int
    correction: str = ""
    comment: str = ""
    message_id: int | None = None


class UpdatePRDReq(BaseModel):
    content: dict
    change_note: str = "Manual PM edit"


class ApprovalDecisionReq(BaseModel):
    status: str  # approved | changes_requested
    comment: str = ""


class ResolveConflictReq(BaseModel):
    resolution: str


class ReviewPRReq(BaseModel):
    action: str  # merge | reject
    comment: str = ""


class UpdateTicketReq(BaseModel):
    status: str | None = None
    blocker_note: str | None = None
    assignee_id: int | None = None


def _case_summary(db: Session, c: Case) -> dict:
    active_run = (
        db.query(AgentRun)
        .filter_by(case_id=c.id)
        .order_by(AgentRun.id.desc())
        .first()
    )
    return {
        "id": c.id,
        "title": c.title,
        "requester_id": c.requester_id,
        "requester_name": c.requester.name if c.requester else "",
        "status": c.status,
        "category": c.category,
        "category_confidence": c.category_confidence,
        "category_rationale": c.category_rationale,
        "priority": c.priority,
        "summary": c.summary,
        "awaiting": c.awaiting,
        "duplicate_of_id": c.duplicate_of_id,
        "fix_attempts": c.fix_attempts,
        "cost_usd": round(c.cost_usd or 0.0, 5),
        "tokens": c.tokens or 0,
        "reopen_count": c.reopen_count,
        "agent_running": bool(active_run and active_run.status in ("running", "queued")),
        "last_run_status": active_run.status if active_run else None,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
        "last_activity_at": c.last_activity_at.isoformat(),
    }


def _trigger(case_id: int, trigger: str, sync: bool) -> None:
    if sync:
        run_agent(case_id, trigger=trigger)
    else:
        trigger_agent_async(case_id, trigger=trigger)


@router.get("/cases")
def list_cases(
    status: str | None = None,
    category: str | None = None,
    q: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Case)
    if not has_perm(user, "case:view_all"):
        part_ids = [
            p.case_id for p in db.query(CaseParticipant).filter_by(user_id=user.id).all()
        ]
        query = query.filter(or_(Case.requester_id == user.id, Case.id.in_(part_ids or [-1])))
    if status:
        query = query.filter(Case.status == status)
    if category:
        query = query.filter(Case.category == category)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Case.title.ilike(like), Case.summary.ilike(like)))
    cases = query.order_by(Case.last_activity_at.desc(), Case.id.desc()).all()
    return {"cases": [_case_summary(db, c) for c in cases]}


@router.post("/cases")
def create_case(
    body: CreateCaseReq,
    user: User = Depends(require("case:create")),
    db: Session = Depends(get_db),
):
    if not body.message.strip():
        raise HTTPException(400, "Initial message cannot be empty")
    title = body.title.strip() or body.message.strip()[:80]
    case = Case(
        title=title,
        requester_id=user.id,
        status="gathering",
        priority=body.priority if body.priority in ("low", "medium", "high", "critical") else "medium",
        awaiting="ai",
    )
    db.add(case)
    db.flush()
    db.add(CaseParticipant(case_id=case.id, user_id=user.id, role_in_case="requester"))
    db.add(
        Message(
            case_id=case.id,
            author_type="user",
            author_id=user.id,
            author_name=user.name,
            content=body.message.strip(),
        )
    )
    audit(db, "case_created", case_id=case.id, actor_type="user", actor=user.name, details={"title": title})
    db.commit()

    _trigger(case.id, "user_message", body.sync)
    db.refresh(case)
    return {"case": _case_summary(db, case)}


@router.get("/cases/{case_id}")
def get_case_detail(
    case_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    participants = (
        db.query(CaseParticipant, User)
        .join(User, CaseParticipant.user_id == User.id)
        .filter(CaseParticipant.case_id == c.id)
        .all()
    )
    messages = db.query(Message).filter_by(case_id=c.id).order_by(Message.id.asc()).all()
    cls_hist = (
        db.query(ClassificationHistory)
        .filter_by(case_id=c.id)
        .order_by(ClassificationHistory.id.desc())
        .all()
    )
    prd = db.query(PRD).filter_by(case_id=c.id).first()
    prd_versions = (
        db.query(PRDVersion).filter_by(prd_id=prd.id).order_by(PRDVersion.version.desc()).all()
        if prd
        else []
    )
    decisions = (
        db.query(RequirementDecision)
        .filter_by(case_id=c.id)
        .order_by(RequirementDecision.id.asc())
        .all()
    )
    conflicts = db.query(Conflict).filter_by(case_id=c.id).order_by(Conflict.id.asc()).all()
    approvals = db.query(Approval).filter_by(case_id=c.id).order_by(Approval.id.desc()).all()
    tickets = db.query(Ticket).filter_by(case_id=c.id).order_by(Ticket.id.asc()).all()
    prs = db.query(PullRequest).filter_by(case_id=c.id).order_by(PullRequest.id.desc()).all()
    fix_attempts = db.query(FixAttempt).filter_by(case_id=c.id).order_by(FixAttempt.id.asc()).all()
    test_runs = db.query(TestRun).filter_by(case_id=c.id).order_by(TestRun.id.desc()).all()
    agent_runs = db.query(AgentRun).filter_by(case_id=c.id).order_by(AgentRun.id.desc()).all()
    tool_calls = db.query(ToolCall).filter_by(case_id=c.id).order_by(ToolCall.id.asc()).all()
    feedback = db.query(Feedback).filter_by(case_id=c.id).order_by(Feedback.id.desc()).all()
    audits = db.query(AuditEvent).filter_by(case_id=c.id).order_by(AuditEvent.id.desc()).limit(100).all()

    return {
        "case": {
            **_case_summary(db, c),
            "facts": c.facts or {},
            "open_questions": c.open_questions or [],
            "investigation": c.investigation or {},
            "resolution": c.resolution or "",
        },
        "participants": [
            {
                "user_id": u.id,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "role_in_case": p.role_in_case,
            }
            for p, u in participants
        ],
        "messages": [
            {
                "id": m.id,
                "author_type": m.author_type,
                "author_id": m.author_id,
                "author_name": m.author_name,
                "content": m.content,
                "meta": m.meta or {},
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
        "classification_history": [
            {
                "id": ch.id,
                "category": ch.category,
                "confidence": ch.confidence,
                "rationale": ch.rationale,
                "evidence": ch.evidence or [],
                "previous_category": ch.previous_category,
                "change_reason": ch.change_reason,
                "decided_by": ch.decided_by,
                "created_at": ch.created_at.isoformat(),
            }
            for ch in cls_hist
        ],
        "prd": (
            {
                "id": prd.id,
                "status": prd.status,
                "version": prd.version,
                "content": prd.content or {},
                "updated_at": prd.updated_at.isoformat(),
            }
            if prd
            else None
        ),
        "prd_versions": [
            {
                "version": pv.version,
                "content": pv.content,
                "change_note": pv.change_note,
                "author": pv.author,
                "created_at": pv.created_at.isoformat(),
            }
            for pv in prd_versions
        ],
        "decisions": [
            {
                "id": d.id,
                "key": d.key,
                "statement": d.statement,
                "stakeholder_name": d.stakeholder_name,
                "status": d.status,
                "rationale": d.rationale,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ],
        "conflicts": [
            {
                "id": cf.id,
                "key": cf.key,
                "description": cf.description,
                "options": cf.options or [],
                "status": cf.status,
                "resolution": cf.resolution,
                "resolved_by": cf.resolved_by,
                "created_at": cf.created_at.isoformat(),
            }
            for cf in conflicts
        ],
        "approvals": [
            {
                "id": a.id,
                "subject": a.subject,
                "subject_version": a.subject_version,
                "approver_id": a.approver_id,
                "approver_name": a.approver.name if a.approver else "",
                "approver_role": a.approver.role if a.approver else "",
                "status": a.status,
                "comment": a.comment,
                "requested_at": a.requested_at.isoformat(),
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
            for a in approvals
        ],
        "tickets": [
            {
                "id": t.id,
                "title": t.title,
                "description": t.description,
                "type": t.type,
                "status": t.status,
                "priority": t.priority,
                "assignee_id": t.assignee_id,
                "assignee_name": t.assignee.name if t.assignee else t.assignee_role,
                "assignee_role": t.assignee_role,
                "acceptance_criteria": t.acceptance_criteria or [],
                "depends_on": t.depends_on or [],
                "blocker_note": t.blocker_note,
                "created_at": t.created_at.isoformat(),
            }
            for t in tickets
        ],
        "pull_requests": [
            {
                "id": pr.id,
                "title": pr.title,
                "description": pr.description,
                "diff": pr.diff,
                "files": list((pr.files or {}).keys()),
                "status": pr.status,
                "test_summary": pr.test_summary,
                "external_url": pr.external_url,
                "reviewed_by": pr.reviewed_by,
                "review_comment": pr.review_comment,
                "created_at": pr.created_at.isoformat(),
            }
            for pr in prs
        ],
        "fix_attempts": [
            {
                "id": fa.id,
                "attempt_no": fa.attempt_no,
                "hypothesis": fa.hypothesis,
                "file_path": fa.file_path,
                "diff": fa.diff,
                "test_result": fa.test_result,
                "test_output": fa.test_output,
                "created_at": fa.created_at.isoformat(),
            }
            for fa in fix_attempts
        ],
        "test_runs": [
            {
                "id": tr.id,
                "kind": tr.kind,
                "passed": tr.passed,
                "failed": tr.failed,
                "errors": tr.errors,
                "failed_tests": tr.failed_tests or [],
                "infra_error": tr.infra_error,
                "output": tr.output,
                "created_at": tr.created_at.isoformat(),
            }
            for tr in test_runs
        ],
        "agent_runs": [
            {
                "id": ar.id,
                "trigger": ar.trigger,
                "status": ar.status,
                "steps": ar.steps,
                "error": ar.error,
                "cost_usd": round(ar.cost_usd or 0.0, 5),
                "started_at": ar.started_at.isoformat(),
                "finished_at": ar.finished_at.isoformat() if ar.finished_at else None,
            }
            for ar in agent_runs
        ],
        "tool_calls": [
            {
                "id": tc.id,
                "run_id": tc.run_id,
                "tool": tc.tool,
                "args": tc.args or {},
                "result": tc.result,
                "ok": tc.ok,
                "latency_ms": tc.latency_ms,
                "created_at": tc.created_at.isoformat(),
            }
            for tc in tool_calls
        ],
        "feedback": [
            {
                "id": fb.id,
                "target": fb.target,
                "rating": fb.rating,
                "correction": fb.correction,
                "comment": fb.comment,
                "message_id": fb.message_id,
                "created_at": fb.created_at.isoformat(),
            }
            for fb in feedback
        ],
        "audit_events": [
            {
                "id": ev.id,
                "actor_type": ev.actor_type,
                "actor": ev.actor,
                "action": ev.action,
                "details": ev.details or {},
                "created_at": ev.created_at.isoformat(),
            }
            for ev in audits
        ],
    }


@router.post("/cases/{case_id}/messages")
def post_message(
    case_id: int,
    body: PostMessageReq,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    if not body.content.strip():
        raise HTTPException(400, "Message cannot be empty")
    if not db.query(CaseParticipant).filter_by(case_id=c.id, user_id=user.id).first():
        db.add(CaseParticipant(case_id=c.id, user_id=user.id, role_in_case=user.role))
    msg = Message(
        case_id=c.id,
        author_type="user",
        author_id=user.id,
        author_name=user.name,
        content=body.content.strip(),
    )
    db.add(msg)
    c.last_activity_at = utcnow()
    audit(db, "message_posted", case_id=c.id, actor_type="user", actor=user.name, details={"role": user.role})
    db.commit()
    if body.run_agent:
        _trigger(c.id, "user_message", body.sync)
    return {"ok": True, "message_id": msg.id}


@router.post("/cases/{case_id}/participants")
def add_participant(
    case_id: int,
    body: AddParticipantReq,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    target = None
    if body.user_id:
        target = db.get(User, body.user_id)
    elif body.email:
        target = db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not target:
        raise HTTPException(404, "Target user not found")
    existing = db.query(CaseParticipant).filter_by(case_id=c.id, user_id=target.id).first()
    if not existing:
        db.add(CaseParticipant(case_id=c.id, user_id=target.id, role_in_case=body.role_in_case))
        notify(db, target.id, f"{user.name} added you to case #{c.id}: {c.title}", case_id=c.id)
        audit(db, "participant_added", case_id=c.id, actor_type="user", actor=user.name,
              details={"added": target.email, "role": body.role_in_case})
        db.commit()
    return {"ok": True}


@router.post("/cases/{case_id}/retry")
def retry_agent(
    case_id: int,
    sync: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    _trigger(c.id, "user_message", sync)
    return {"ok": True}


@router.post("/cases/{case_id}/classification")
def override_classification(
    case_id: int,
    body: OverrideClassReq,
    sync: bool = False,
    user: User = Depends(require("classification:override")),
    db: Session = Depends(get_db),
):
    c = db.get(Case, case_id)
    if not c:
        raise HTTPException(404, "Case not found")
    if body.category not in CATEGORIES:
        raise HTTPException(400, f"Invalid category. Valid: {CATEGORIES}")
    prev = c.category
    c.category = body.category
    c.category_confidence = 1.0
    c.category_rationale = body.rationale
    db.add(
        ClassificationHistory(
            case_id=c.id,
            category=body.category,
            confidence=1.0,
            rationale=body.rationale,
            previous_category=prev,
            change_reason=body.rationale,
            decided_by=user.name,
        )
    )
    db.add(
        Message(
            case_id=c.id,
            author_type="event",
            author_name="System",
            content=f"{user.name} ({user.role}) overrode classification from '{prev}' to '{body.category}': {body.rationale}",
        )
    )
    audit(db, "classification_overridden", case_id=c.id, actor_type="user", actor=user.name,
          details={"from": prev, "to": body.category, "rationale": body.rationale})
    db.commit()
    _trigger(c.id, "event:classification_overridden", sync)
    return {"ok": True}


@router.post("/cases/{case_id}/validate")
def validate_resolution(
    case_id: int,
    body: ValidateReq,
    sync: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    if user.id != c.requester_id and user.role != "admin":
        raise HTTPException(403, "Only the original requester or admin can confirm resolution")
    if body.solved:
        c.status = "resolved"
        c.awaiting = "none"
        c.resolution = body.comment or c.resolution or "Confirmed resolved by requester."
        db.add(
            Message(
                case_id=c.id,
                author_type="event",
                author_name="System",
                content=f"Requester {user.name} confirmed the issue is RESOLVED. {body.comment}".strip(),
            )
        )
        audit(db, "case_resolved", case_id=c.id, actor_type="user", actor=user.name,
              details={"comment": body.comment})
        db.commit()
        return {"ok": True, "status": "resolved"}

    c.reopen_count = (c.reopen_count or 0) + 1
    c.status = "investigating"
    c.awaiting = "ai"
    db.add(
        Message(
            case_id=c.id,
            author_type="event",
            author_name="System",
            content=f"Requester {user.name} REOPENED the case (not solved): {body.comment}",
        )
    )
    audit(db, "case_reopened", case_id=c.id, actor_type="user", actor=user.name,
          details={"reopen_count": c.reopen_count, "reason": body.comment})
    db.commit()
    _trigger(c.id, "event:reopened", sync)
    return {"ok": True, "status": "investigating"}


@router.post("/cases/{case_id}/feedback")
def submit_feedback(
    case_id: int,
    body: FeedbackReq,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    fb = Feedback(
        case_id=c.id,
        user_id=user.id,
        target=body.target,
        rating=max(-1, min(1, body.rating)),
        correction=body.correction.strip(),
        comment=body.comment.strip(),
        message_id=body.message_id,
    )
    db.add(fb)
    db.flush()
    lesson_id = None
    if fb.rating < 0 and fb.correction:
        lesson = KnowledgeItem(
            kind="lesson",
            title=f"Feedback lesson from case #{c.id}: {c.title[:80]}",
            content=f"Target: {fb.target}. Correction by {user.name} ({user.role}): {fb.correction}. {fb.comment}".strip(),
            tags=[c.category or "general", fb.target, "feedback"],
            source=f"Feedback #{fb.id} on Case #{c.id}",
            authority=2,
            created_by=user.name,
            case_id=c.id,
        )
        db.add(lesson)
        db.flush()
        lesson_id = lesson.id
    audit(db, "feedback_submitted", case_id=c.id, actor_type="user", actor=user.name,
          details={"target": fb.target, "rating": fb.rating, "lesson_id": lesson_id})
    db.commit()
    return {"ok": True, "feedback_id": fb.id, "lesson_id": lesson_id}


@router.post("/cases/{case_id}/prd")
def edit_prd(
    case_id: int,
    body: UpdatePRDReq,
    user: User = Depends(require("prd:edit")),
    db: Session = Depends(get_db),
):
    c = db.get(Case, case_id)
    if not c:
        raise HTTPException(404, "Case not found")
    prd = db.query(PRD).filter_by(case_id=c.id).first()
    if not prd:
        prd = PRD(case_id=c.id, version=0, content={})
        db.add(prd)
        db.flush()
    prd.content = body.content
    prd.version += 1
    if prd.status == "approved":
        prd.status = "changes_requested"
    db.add(
        PRDVersion(
            prd_id=prd.id,
            version=prd.version,
            content=body.content,
            change_note=body.change_note,
            author=user.name,
        )
    )
    audit(db, "prd_edited_by_human", case_id=c.id, actor_type="user", actor=user.name,
          details={"version": prd.version, "note": body.change_note})
    db.commit()
    return {"ok": True, "version": prd.version}


@router.post("/cases/{case_id}/approvals/{approval_id}")
def decide_approval(
    case_id: int,
    approval_id: int,
    body: ApprovalDecisionReq,
    sync: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = get_case_or_403(db, user, case_id)
    app = db.get(Approval, approval_id)
    if not app or app.case_id != c.id:
        raise HTTPException(404, "Approval not found")
    if app.approver_id != user.id and not has_perm(user, "prd:edit"):
        raise HTTPException(403, "Only the assigned approver, PM, or admin can decide this approval")
    if body.status not in ("approved", "changes_requested"):
        raise HTTPException(400, "status must be 'approved' or 'changes_requested'")

    app.status = body.status
    app.comment = body.comment.strip()
    app.decided_at = utcnow()

    prd = db.query(PRD).filter_by(case_id=c.id).first()
    if prd:
        current_apps = (
            db.query(Approval)
            .filter_by(case_id=c.id, subject="prd", subject_version=prd.version)
            .filter(Approval.status != "superseded")
            .all()
        )
        if body.status == "changes_requested":
            prd.status = "changes_requested"
            c.status = "prd_drafting"
            c.awaiting = "ai"
        elif current_apps and all(a.status == "approved" for a in current_apps):
            prd.status = "approved"
            c.awaiting = "ai"

    db.add(
        Message(
            case_id=c.id,
            author_type="event",
            author_name="System",
            content=f"{user.name} ({user.role}) marked PRD v{app.subject_version} approval as '{body.status}'. {body.comment}".strip(),
        )
    )
    audit(db, "approval_decided", case_id=c.id, actor_type="user", actor=user.name,
          details={"approval_id": app.id, "status": body.status, "comment": body.comment})
    db.commit()
    _trigger(c.id, "event:approval_decided", sync)
    return {"ok": True, "prd_status": prd.status if prd else None}


@router.post("/cases/{case_id}/conflicts/{conflict_id}/resolve")
def resolve_conflict(
    case_id: int,
    conflict_id: int,
    body: ResolveConflictReq,
    sync: bool = False,
    user: User = Depends(require("conflict:resolve")),
    db: Session = Depends(get_db),
):
    c = db.get(Case, case_id)
    if not c:
        raise HTTPException(404, "Case not found")
    cf = db.get(Conflict, conflict_id)
    if not cf or cf.case_id != c.id:
        raise HTTPException(404, "Conflict not found")
    if not body.resolution.strip():
        raise HTTPException(400, "Resolution text is required")

    cf.status = "resolved"
    cf.resolution = body.resolution.strip()
    cf.resolved_by = user.name
    cf.resolved_at = utcnow()

    # Supersede older decisions on this key and record the resolved agreed decision
    for d in db.query(RequirementDecision).filter_by(case_id=c.id, key=cf.key).all():
        if d.status in ("agreed", "conflict", "proposed"):
            d.status = "superseded"
    resolved_dec = RequirementDecision(
        case_id=c.id,
        key=cf.key,
        statement=cf.resolution,
        stakeholder_name=user.name,
        stakeholder_id=user.id,
        status="agreed",
        rationale=f"Resolved conflict #{cf.id}",
    )
    db.add(resolved_dec)
    db.add(
        Message(
            case_id=c.id,
            author_type="event",
            author_name="System",
            content=f"Conflict #{cf.id} ({cf.key}) resolved by {user.name}: \"{cf.resolution}\"",
        )
    )
    audit(db, "conflict_resolved", case_id=c.id, actor_type="user", actor=user.name,
          details={"conflict_id": cf.id, "key": cf.key, "resolution": cf.resolution})
    db.commit()
    _trigger(c.id, "event:conflict_resolved", sync)
    return {"ok": True}


@router.post("/cases/{case_id}/prs/{pr_id}/review")
def review_pr(
    case_id: int,
    pr_id: int,
    body: ReviewPRReq,
    sync: bool = False,
    user: User = Depends(require("pr:review")),
    db: Session = Depends(get_db),
):
    c = db.get(Case, case_id)
    if not c:
        raise HTTPException(404, "Case not found")
    pr = db.get(PullRequest, pr_id)
    if not pr or pr.case_id != c.id:
        raise HTTPException(404, "Pull request not found")
    if body.action not in ("merge", "reject"):
        raise HTTPException(400, "action must be 'merge' or 'reject'")

    pr.reviewed_by = user.name
    pr.review_comment = body.comment.strip()
    if body.action == "merge":
        sandbox_ops.merge_to_baseline(pr.files or {})
        pr.status = "merged"
        for t in db.query(Ticket).filter_by(case_id=c.id, type="bug_fix").all():
            if t.status != "done":
                t.status = "done"
        c.status = "pending_validation"
        c.awaiting = "requester"
        notify(db, c.requester_id,
               f"PR #{pr.id} for case #{c.id} was merged by {user.name}. Please verify the fix.",
               case_id=c.id, kind="validation")
        db.add(
            Message(
                case_id=c.id,
                author_type="event",
                author_name="System",
                content=f"Engineer {user.name} APPROVED and MERGED PR #{pr.id} into the codebase. {body.comment}".strip(),
            )
        )
        audit(db, "pr_merged", case_id=c.id, actor_type="user", actor=user.name, details={"pr_id": pr.id})
        db.commit()
        _trigger(c.id, "event:pr_merged", sync)
        return {"ok": True, "status": "merged"}

    pr.status = "rejected"
    c.status = "investigating"
    c.awaiting = "ai"
    db.add(
        Message(
            case_id=c.id,
            author_type="event",
            author_name="System",
            content=f"Engineer {user.name} REJECTED PR #{pr.id}: {body.comment}",
        )
    )
    audit(db, "pr_rejected", case_id=c.id, actor_type="user", actor=user.name,
          details={"pr_id": pr.id, "comment": body.comment})
    db.commit()
    _trigger(c.id, "event:pr_rejected", sync)
    return {"ok": True, "status": "rejected"}


@router.get("/tickets")
def list_tickets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()
    out = []
    for t in tickets:
        c = db.get(Case, t.case_id)
        if not c or not can_access_case(db, user, c):
            continue
        out.append(
            {
                "id": t.id,
                "case_id": t.case_id,
                "case_title": c.title,
                "title": t.title,
                "description": t.description,
                "type": t.type,
                "status": t.status,
                "priority": t.priority,
                "assignee_id": t.assignee_id,
                "assignee_name": t.assignee.name if t.assignee else t.assignee_role,
                "assignee_role": t.assignee_role,
                "acceptance_criteria": t.acceptance_criteria or [],
                "depends_on": t.depends_on or [],
                "blocker_note": t.blocker_note,
                "created_at": t.created_at.isoformat(),
                "updated_at": t.updated_at.isoformat(),
            }
        )
    return {"tickets": out}


@router.patch("/tickets/{ticket_id}")
def update_ticket(
    ticket_id: int,
    body: UpdateTicketReq,
    sync: bool = False,
    user: User = Depends(require("ticket:update")),
    db: Session = Depends(get_db),
):
    t = db.get(Ticket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    c = db.get(Case, t.case_id)
    old_status = t.status
    if body.status is not None:
        t.status = body.status
    if body.blocker_note is not None:
        t.blocker_note = body.blocker_note
    if body.assignee_id is not None:
        t.assignee_id = body.assignee_id

    audit(db, "ticket_updated", case_id=t.case_id, actor_type="user", actor=user.name,
          details={"ticket_id": t.id, "from": old_status, "to": t.status, "blocker": t.blocker_note})

    trigger_ai = False
    if t.status in ("blocked", "done") and t.status != old_status:
        db.add(
            Message(
                case_id=t.case_id,
                author_type="event",
                author_name="System",
                content=f"Ticket #{t.id} ('{t.title}') updated to '{t.status}' by {user.name}. "
                        f"{('Blocker: ' + t.blocker_note) if t.blocker_note else ''}".strip(),
            )
        )
        if c:
            notify(db, c.requester_id, f"Update on case #{c.id}: ticket '{t.title}' is now {t.status}.",
                   case_id=c.id)
        trigger_ai = True
    db.commit()
    if trigger_ai and c:
        _trigger(c.id, "event:ticket_updated", sync)
    return {"ok": True, "status": t.status}
