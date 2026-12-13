"""Agent orchestrator: builds live case context, manages the ReAct tool-calling
loop, enforces budget/step limits, preserves Gemini thought-signature parts,
and recovers gracefully from LLM or runtime failures.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from .. import knowledge
from ..config import get_settings
from ..db import session_scope
from ..llm import LLMError, get_llm
from ..models import (
    PRD,
    AgentRun,
    Approval,
    Case,
    Conflict,
    Message,
    PullRequest,
    RequirementDecision,
    Ticket,
    ToolCall,
    User,
    utcnow,
)
from ..services import audit, get_setting
from . import tools as agent_tools
from .prompts import EVENT_HINTS, SYSTEM_PROMPT

log = logging.getLogger("resolveai.orchestrator")

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent-run")
_case_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(case_id: int) -> threading.Lock:
    with _locks_guard:
        if case_id not in _case_locks:
            _case_locks[case_id] = threading.Lock()
        return _case_locks[case_id]


def recover_interrupted_runs() -> int:
    """On startup, mark any orphaned 'running'/'queued' runs as interrupted."""
    with session_scope() as db:
        stale = (
            db.query(AgentRun)
            .filter(AgentRun.status.in_(["running", "queued"]))
            .all()
        )
        for run in stale:
            run.status = "interrupted"
            run.error = "Server restarted before agent run finished."
            run.finished_at = utcnow()
            audit(
                db,
                "agent_run_interrupted",
                case_id=run.case_id,
                actor_type="system",
                details={"run_id": run.id},
            )
        return len(stale)


def trigger_agent_async(case_id: int, trigger: str = "user_message") -> None:
    """Schedule an asynchronous agent turn for `case_id`."""
    _executor.submit(_safe_background_run, case_id, trigger)


def _safe_background_run(case_id: int, trigger: str) -> None:
    try:
        run_agent(case_id, trigger=trigger)
    except Exception:
        log.exception("Background agent run failed for case #%s", case_id)


def build_case_context(db: Session, case: Case, trigger: str) -> str:
    s = get_settings()
    max_attempts = int(get_setting(db, "max_fix_attempts") or s.agent_max_fix_attempts)
    autofix = bool(get_setting(db, "autofix_enabled"))

    lines = [
        "[CASE CONTEXT]",
        f"Case #{case.id}: {case.title}",
        f"Status: {case.status} | Awaiting: {case.awaiting} | Priority: {case.priority}",
        f"Category: {case.category or 'unclassified'} "
        f"(confidence={case.category_confidence if case.category_confidence is not None else 'n/a'})",
    ]
    if case.category_rationale:
        lines.append(f"Category rationale: {case.category_rationale}")
    if case.duplicate_of_id:
        lines.append(f"Duplicate of: Case #{case.duplicate_of_id}")
    lines.append(
        f"Autofix enabled: {autofix} | Fix attempts: {case.fix_attempts}/{max_attempts} "
        f"| Cost so far: ${case.cost_usd:.4f} / ${s.agent_max_case_cost_usd:.2f}"
    )
    if case.summary:
        lines.append(f"Summary: {case.summary}")

    if case.facts:
        lines.append("Known facts:")
        for k, v in case.facts.items():
            if isinstance(v, dict):
                prev = f" (was: {v['previous']})" if v.get("previous") else ""
                lines.append(f"  - {k}: {v.get('value')}{prev}")
            else:
                lines.append(f"  - {k}: {v}")
    else:
        lines.append("Known facts: (none yet)")

    lines.append(f"Open questions: {json.dumps(case.open_questions or [])}")

    if case.investigation:
        inv = case.investigation
        lines.append("Investigation state:")
        if inv.get("expected_behavior"):
            lines.append(f"  Expected: {inv['expected_behavior']}")
        if inv.get("actual_behavior"):
            lines.append(f"  Actual: {inv['actual_behavior']}")
        if inv.get("reproduction"):
            lines.append(f"  Reproduction: {inv['reproduction']}")
        if inv.get("root_cause"):
            lines.append(f"  Root cause: {inv['root_cause']}")
        for h in inv.get("hypotheses", []):
            lines.append(
                f"  Hypothesis {h.get('id')} [{h.get('status')}]: {h.get('statement')} "
                f"({h.get('evidence', '')})"
            )

    prd = db.query(PRD).filter_by(case_id=case.id).first()
    if prd:
        content = prd.content or {}
        missing = [sec for sec in agent_tools.REQUIRED_FOR_APPROVAL if not content.get(sec)]
        lines.append(f"PRD: v{prd.version} ({prd.status}); missing for approval: {missing}")

    decisions = (
        db.query(RequirementDecision)
        .filter_by(case_id=case.id)
        .order_by(RequirementDecision.id.asc())
        .all()
    )
    if decisions:
        lines.append("Requirement decisions:")
        for d in decisions:
            lines.append(
                f"  - [{d.status.upper()}] {d.key} ({d.stakeholder_name}): {d.statement}"
            )

    open_conflicts = db.query(Conflict).filter_by(case_id=case.id, status="open").all()
    if open_conflicts:
        lines.append("OPEN CONFLICTS (must be resolved before approval):")
        for cf in open_conflicts:
            lines.append(f"  - Conflict #{cf.id} ({cf.key}): {cf.description}")

    approvals = db.query(Approval).filter_by(case_id=case.id).all()
    if approvals:
        lines.append("Approvals:")
        for a in approvals:
            name = a.approver.name if a.approver else f"user#{a.approver_id}"
            lines.append(f"  - v{a.subject_version} {name}: {a.status} ({a.comment or '-'})")

    tickets = db.query(Ticket).filter_by(case_id=case.id).all()
    if tickets:
        lines.append("Tickets:")
        for t in tickets:
            blk = f" BLOCKER: {t.blocker_note}" if t.blocker_note else ""
            lines.append(f"  - #{t.id} [{t.status}] ({t.type}) {t.title}{blk}")

    prs = db.query(PullRequest).filter_by(case_id=case.id).all()
    if prs:
        lines.append("Pull requests:")
        for pr in prs:
            lines.append(f"  - PR #{pr.id} [{pr.status}]: {pr.title} ({pr.review_comment or '-'})")

    # Surface relevant lessons learned from past feedback/cases
    q_text = f"{case.title} {case.summary} {case.category or ''}".strip()
    lessons = knowledge.relevant_lessons(db, q_text, k=3) if q_text else []
    if lessons:
        lines.append("Relevant lessons from past cases:")
        for ls in lessons:
            lines.append(f"  - {ls['title']}: {ls['content'][:260]}")

    hint = EVENT_HINTS.get(trigger, f"Event: {trigger}")
    lines.append(f"Current trigger ({trigger}): {hint}")
    return "\n".join(lines)


def build_contents(db: Session, case: Case, trigger: str) -> list[dict]:
    s = get_settings()
    msgs = (
        db.query(Message)
        .filter_by(case_id=case.id)
        .order_by(Message.id.desc())
        .limit(s.agent_history_messages)
        .all()
    )
    msgs.reverse()

    turns: list[tuple[str, str]] = []
    for m in msgs:
        if m.author_type == "ai":
            turns.append(("model", m.content))
        elif m.author_type == "user":
            u = db.get(User, m.author_id) if m.author_id else None
            role_label = u.role if u else "user"
            name = m.author_name or (u.name if u else "User")
            turns.append(("user", f"[{name} ({role_label})]: {m.content}"))
        else:
            turns.append(("user", f"[SYSTEM EVENT]: {m.content}"))

    ctx_block = build_case_context(db, case, trigger)
    if not turns:
        turns.append(("user", ctx_block))
    elif turns[-1][0] == "user":
        turns[-1] = ("user", f"{turns[-1][1]}\n\n{ctx_block}")
    else:
        turns.append(("user", ctx_block))

    # Merge consecutive same-role turns so Gemini always gets alternating user/model
    merged: list[dict] = []
    for role, text in turns:
        if merged and merged[-1]["role"] == role:
            merged[-1]["parts"][0]["text"] += "\n\n" + text
        else:
            merged.append({"role": role, "parts": [{"text": text}]})

    if merged and merged[0]["role"] != "user":
        merged.insert(0, {"role": "user", "parts": [{"text": "[Conversation resumed]"}]})
    return merged


def run_agent(case_id: int, trigger: str = "user_message") -> AgentRun:
    """Execute one complete agent turn (up to max_steps tool calls) for `case_id`."""
    lock = _lock_for(case_id)
    with lock:
        s = get_settings()
        with session_scope() as db:
            case = db.get(Case, case_id)
            if not case:
                raise ValueError(f"Case #{case_id} not found")
            run = AgentRun(case_id=case_id, trigger=trigger, status="running", started_at=utcnow())
            db.add(run)
            db.flush()
            run_id = run.id

        try:
            with session_scope() as db:
                case = db.get(Case, case_id)
                run = db.get(AgentRun, run_id)

                if case.cost_usd >= s.agent_max_case_cost_usd:
                    msg_text = (
                        f"Agent cost budget for this case (${s.agent_max_case_cost_usd:.2f}) has been reached. "
                        "Human review or escalation is needed before running further automated steps."
                    )
                    db.add(Message(case_id=case.id, author_type="ai", author_name="ResolveAI", content=msg_text))
                    run.status = "completed"
                    run.finished_at = utcnow()
                    audit(db, "budget_limit_reached", case_id=case.id, actor_type="system",
                          details={"cost_usd": case.cost_usd})
                    return run

                contents = build_contents(db, case, trigger)
                ctx = agent_tools.ToolContext(db=db, case=case, run_id=run_id)
                llm = get_llm()
                failed_calls: set[tuple[str, str]] = set()
                final_text = ""

                for step in range(1, s.agent_max_steps_per_turn + 1):
                    if case.cost_usd >= s.agent_max_case_cost_usd:
                        break
                    tools_now = agent_tools.available_tools(ctx)
                    decls = [t.declaration() for t in tools_now]
                    resp = llm.generate(
                        contents,
                        system=SYSTEM_PROMPT,
                        tools=decls,
                        case_id=case.id,
                        run_id=run_id,
                        purpose="agent",
                    )
                    case.cost_usd = round((case.cost_usd or 0.0) + resp.cost_usd, 6)
                    case.tokens = (case.tokens or 0) + resp.input_tokens + resp.output_tokens
                    run.cost_usd = round((run.cost_usd or 0.0) + resp.cost_usd, 6)
                    run.steps = step

                    if not resp.function_calls:
                        final_text = resp.text or "I have updated the case state."
                        break

                    # Preserve raw model parts (including thought signatures)
                    contents.append({"role": "model", "parts": resp.parts})

                    fn_responses = []
                    for fc in resp.function_calls:
                        name = fc["name"]
                        args = fc.get("args") or {}
                        sig = (name, json.dumps(args, sort_keys=True, default=str))
                        t0 = time.perf_counter()
                        if sig in failed_calls:
                            ok = False
                            res = {
                                "error": "Identical tool call already failed earlier in this turn. "
                                         "Adapt your parameters or choose a different approach."
                            }
                        else:
                            ok, res = agent_tools.execute(ctx, name, args)
                            if not ok:
                                failed_calls.add(sig)
                        latency_ms = int((time.perf_counter() - t0) * 1000)

                        res_str = json.dumps(res, default=str)
                        if len(res_str) > s.agent_tool_output_chars:
                            res_str = res_str[: s.agent_tool_output_chars] + "... [truncated]"
                            res_payload = {"truncated_output": res_str}
                        else:
                            res_payload = res if isinstance(res, dict) else {"value": res}

                        db.add(
                            ToolCall(
                                run_id=run_id,
                                case_id=case.id,
                                tool=name,
                                args=args,
                                result=res_str,
                                ok=ok,
                                latency_ms=latency_ms,
                            )
                        )
                        fn_responses.append(
                            {
                                "functionResponse": {
                                    "name": name,
                                    "response": {"ok": ok, "result": res_payload},
                                }
                            }
                        )

                    db.commit()
                    contents.append({"role": "user", "parts": fn_responses})

                if not final_text:
                    # Step or cost cap reached while calling tools: ask for a clean status summary without tools
                    contents.append(
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "text": "[SYSTEM]: Step or cost limit reached for this turn. "
                                            "Provide a concise plain-language status update of what you checked, "
                                            "what you found, and what happens next."
                                }
                            ],
                        }
                    )
                    try:
                        summary_resp = llm.generate(
                            contents,
                            system=SYSTEM_PROMPT,
                            tools=None,
                            case_id=case.id,
                            run_id=run_id,
                            purpose="agent_summary",
                        )
                        case.cost_usd = round((case.cost_usd or 0.0) + summary_resp.cost_usd, 6)
                        case.tokens = (case.tokens or 0) + summary_resp.input_tokens + summary_resp.output_tokens
                        run.cost_usd = round((run.cost_usd or 0.0) + summary_resp.cost_usd, 6)
                        final_text = summary_resp.text or "Work paused at turn limit; check the Investigation/Audit panels."
                    except LLMError:
                        final_text = "Work paused at turn limit; state has been saved. Click Retry Agent to continue."

                ai_msg = Message(
                    case_id=case.id,
                    author_type="ai",
                    author_name="ResolveAI",
                    content=final_text,
                    meta={"run_id": run_id, "steps": run.steps, "cost_usd": run.cost_usd},
                )
                db.add(ai_msg)
                case.last_activity_at = utcnow()
                run.status = "completed"
                run.finished_at = utcnow()
                return run
        except Exception as exc:
            log.exception("Agent run %s failed for case #%s", run_id, case_id)
            with session_scope() as db:
                run = db.get(AgentRun, run_id)
                case = db.get(Case, case_id)
                if run:
                    run.status = "failed"
                    run.error = str(exc)[:1000]
                    run.finished_at = utcnow()
                if case:
                    db.add(
                        Message(
                            case_id=case.id,
                            author_type="system",
                            author_name="System",
                            content=(
                                f"The AI agent encountered a temporary error and saved all progress so far: "
                                f"{str(exc)[:240]}. Click 'Retry Agent' to resume."
                            ),
                            meta={"run_id": run_id, "error": True},
                        )
                    )
                    audit(
                        db,
                        "agent_run_failed",
                        case_id=case.id,
                        actor_type="system",
                        details={"run_id": run_id, "error": str(exc)[:300]},
                    )
                return run
