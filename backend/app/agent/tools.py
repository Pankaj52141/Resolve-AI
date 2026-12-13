"""Agent tool registry.

Each tool = JSON-schema declaration (what the model sees) + handler + an
availability predicate. Availability depends on case state and governance
settings, so the model is only offered tools it is allowed to use right now
(least privilege, and fewer tokens per call). Every handler re-validates its
own preconditions anyway — the model is never trusted to respect a guard.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from sqlalchemy.orm import Session

from .. import knowledge, sandbox_ops
from ..models import (PRD, Approval, Case, CaseParticipant, ClassificationHistory, Conflict, FixAttempt,
                      KnowledgeItem, Message, PRDVersion, PullRequest, RequirementDecision, TestRun, Ticket,
                      User, utcnow)
from ..services import audit, get_setting, notify, notify_role
from .state import CATEGORIES, check_transition


class ToolError(Exception):
    """Raised by a handler to return a corrective error message to the model."""


@dataclass
class ToolContext:
    db: Session
    case: Case
    run_id: int | None = None
    terminal_reply: str | None = None
    side_effects: list[str] = field(default_factory=list)


@dataclass
class Tool:
    name: str
    description: str
    params: dict
    handler: Callable[..., Any]
    required: list[str] = field(default_factory=list)
    available: Callable[[ToolContext], bool] = lambda ctx: True
    mutates: bool = False

    def declaration(self) -> dict:
        d = {"name": self.name, "description": self.description}
        if self.params:
            d["parameters"] = {"type": "object", "properties": self.params, "required": self.required}
        return d


REGISTRY: dict[str, Tool] = {}


def tool(name, description, params=None, required=None, available=None, mutates=False):
    def deco(fn):
        REGISTRY[name] = Tool(name, description, params or {}, fn, required or [],
                              available or (lambda ctx: True), mutates)
        return fn
    return deco


S = {"type": "string"}
N = {"type": "number"}
I = {"type": "integer"}
B = {"type": "boolean"}
STRS = {"type": "array", "items": {"type": "string"}}


def _is_bug(ctx):
    return ctx.case.category == "bug"


def _is_product(ctx):
    return ctx.case.category in ("feature_request", "enhancement")


def _autofix(ctx):
    return _is_bug(ctx) and bool(get_setting(ctx.db, "autofix_enabled"))


def _human_text(ctx) -> str:
    msgs = ctx.db.query(Message).filter(Message.case_id == ctx.case.id, Message.author_type == "user").all()
    return "\n".join(m.content for m in msgs)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip(" .\"'")


# ======================================================================= memory
@tool("update_case_memory",
      "Persist what you have learned so you never re-ask it. Call whenever the user gives new information. "
      "facts are merged by key (use stable snake_case keys like 'affected_dashboard', 'date_range', "
      "'expected_value'). open_questions REPLACES the list of things you still need. summary is a 2-4 sentence "
      "running summary of the case.",
      {"title": S, "summary": S, "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
       "facts": {"type": "array", "items": {"type": "object", "properties": {"key": S, "value": S, "source": S},
                                             "required": ["key", "value"]}},
       "open_questions": STRS},
      mutates=True)
def update_case_memory(ctx, title=None, summary=None, priority=None, facts=None, open_questions=None):
    c = ctx.case
    if title:
        c.title = title[:300]
    if summary:
        c.summary = summary
    if priority:
        c.priority = priority
    if facts:
        merged = dict(c.facts or {})
        changed = []
        for f in facts:
            k = re.sub(r"[^a-z0-9_]", "_", f["key"].lower())[:60]
            old = merged.get(k, {}).get("value") if isinstance(merged.get(k), dict) else None
            merged[k] = {"value": f["value"], "source": f.get("source", "conversation"),
                         "updated": utcnow().isoformat(timespec="minutes")}
            if old and _norm(old) != _norm(f["value"]):
                merged[k]["previous"] = old
                changed.append(k)
        c.facts = merged
        if changed:
            audit(ctx.db, "fact_changed", case_id=c.id, actor_type="ai", details={"keys": changed})
    if open_questions is not None:
        c.open_questions = open_questions
    return {"ok": True, "facts_known": list((c.facts or {}).keys()), "open_questions": c.open_questions}


# ======================================================================= knowledge
@tool("search_knowledge",
      "Search organisational knowledge: product docs, business rules, compliance policies, runbooks, resolved "
      "bugs, historical PRDs and lessons from past AI mistakes. Results include status (active/outdated) and "
      "authority — prefer active, official sources and surface contradictions.",
      {"query": S, "kinds": {"type": "array", "items": {"type": "string", "enum": [
          "doc", "business_rule", "compliance", "runbook", "resolved_bug", "prd", "lesson"]}}},
      ["query"])
def search_knowledge(ctx, query, kinds=None):
    res = knowledge.search_knowledge(ctx.db, query, kinds=kinds, k=6)
    return {"results": res} if res else {"results": [], "note": "No matching knowledge found."}


@tool("find_similar_cases",
      "Find previously raised cases similar to this one (duplicates, recurring issues, related PRDs).",
      {"query": S}, ["query"])
def find_similar_cases(ctx, query):
    return {"similar_cases": knowledge.find_similar_cases(ctx.db, query, exclude_case_id=ctx.case.id)}


# ======================================================================= classification
@tool("classify_request",
      "Record (or revise) the classification of this request with rationale and evidence. If a classification "
      "already exists and you change it, change_reason is mandatory. Use needs_more_info when you genuinely "
      "cannot tell yet. confidence is 0..1.",
      {"category": {"type": "string", "enum": CATEGORIES}, "confidence": N, "rationale": S,
       "evidence": STRS, "duplicate_of_case_id": I, "change_reason": S},
      ["category", "confidence", "rationale"], mutates=True)
def classify_request(ctx, category, confidence, rationale, evidence=None, duplicate_of_case_id=None,
                     change_reason=None):
    c = ctx.case
    if category not in CATEGORIES:
        raise ToolError(f"category must be one of {CATEGORIES}")
    prev = c.category
    if prev and prev != category and not change_reason:
        raise ToolError(f"Case is currently classified as '{prev}'. Provide change_reason explaining what new "
                        "information invalidates the previous classification.")
    last = (ctx.db.query(ClassificationHistory).filter_by(case_id=c.id)
            .order_by(ClassificationHistory.id.desc()).first())
    if last and last.decided_by != "ai" and prev != category:
        notify(ctx.db, [u.id for u in ctx.db.query(User).filter(User.name == last.decided_by).all()] or [],
               f"AI wants to change your classification override on case #{c.id} from {prev} to {category}: "
               f"{change_reason}", case_id=c.id)
    if category == "duplicate":
        if not duplicate_of_case_id or not ctx.db.get(Case, duplicate_of_case_id):
            raise ToolError("duplicate_of_case_id must reference an existing case (use find_similar_cases).")
        c.duplicate_of_id = duplicate_of_case_id
    c.category = category
    c.category_confidence = max(0.0, min(1.0, float(confidence)))
    c.category_rationale = rationale
    ctx.db.add(ClassificationHistory(case_id=c.id, category=category, confidence=c.category_confidence,
                                     rationale=rationale, evidence=evidence or [], previous_category=prev,
                                     change_reason=change_reason or "", decided_by="ai"))
    audit(ctx.db, "classified", case_id=c.id, actor_type="ai",
          details={"category": category, "previous": prev, "confidence": confidence, "reason": change_reason})
    note = "Low confidence: keep gathering evidence before acting irreversibly." if confidence < 0.6 else ""
    return {"ok": True, "category": category, "previous": prev, "note": note}


@tool("set_status",
      "Move the case to a new lifecycle status. Guarded: e.g. 'resolved' requires the requester to have "
      "confirmed the fix. Valid statuses: gathering, investigating, awaiting_info, prd_drafting, "
      "awaiting_approval, in_progress, fix_in_review, escalated, pending_validation, resolved, closed, duplicate.",
      {"status": S, "reason": S}, ["status", "reason"], mutates=True)
def set_status(ctx, status, reason):
    c = ctx.case
    err = check_transition(c.status, status)
    if err:
        raise ToolError(err)
    if status == "resolved":
        last_human = (ctx.db.query(Message).filter(Message.case_id == c.id, Message.author_type == "user")
                      .order_by(Message.id.desc()).first())
        if c.status != "pending_validation" or not last_human or last_human.author_id != c.requester_id:
            raise ToolError("Only the requester can confirm resolution. Move to pending_validation and ask them "
                            "to confirm the original problem is solved.")
    if status == "awaiting_approval":
        raise ToolError("Use request_prd_approval instead; it validates the PRD first.")
    if status == "in_progress" and _is_product(ctx):
        prd = ctx.db.query(PRD).filter_by(case_id=c.id).first()
        if not prd or prd.status != "approved":
            raise ToolError("Product work cannot start before the PRD is approved.")
    old = c.status
    c.status = status
    c.awaiting = {"awaiting_info": "requester", "pending_validation": "requester", "awaiting_approval": "approver",
                  "fix_in_review": "engineer", "escalated": "engineer", "in_progress": "engineer"}.get(status, "ai")
    audit(ctx.db, "status_changed", case_id=c.id, actor_type="ai", details={"from": old, "to": status, "reason": reason})
    return {"ok": True, "status": status}


# ======================================================================= investigation (read-only)
@tool("search_logs",
      "Search the production application logs (read-only). All words in query must match (case-insensitive). "
      "Optional level (INFO/WARN/ERROR) and component (api, recon, dialer, whatsapp).",
      {"query": S, "level": S, "component": S, "limit": I})
def search_logs(ctx, query="", level=None, component=None, limit=30):
    return sandbox_ops.search_logs(query, level, component, min(int(limit or 30), 60))


@tool("describe_database", "List production database tables, their DDL and row counts (read-only).")
def describe_database(ctx):
    return sandbox_ops.describe_db()


@tool("query_database",
      "Run ONE read-only SQL SELECT against the production database (SQLite dialect). Max 50 rows. "
      "Timestamps are UTC ISO strings like 2026-12-10T21:15:00Z. Use aggregates to keep output small.",
      {"sql": S}, ["sql"])
def query_database(ctx, sql):
    try:
        return sandbox_ops.query_db(sql)
    except sandbox_ops.SandboxError as exc:
        raise ToolError(str(exc))


@tool("list_source_files", "List source, test and config files of the CollectPro repository.")
def list_source_files(ctx):
    return {"files": sandbox_ops.list_files(ctx.case.id)}


@tool("read_source_file", "Read a repository file with line numbers (reads this case's workspace copy if one exists).",
      {"path": S, "start_line": I, "end_line": I}, ["path"])
def read_source_file(ctx, path, start_line=1, end_line=None):
    try:
        return {"path": path, "content": sandbox_ops.read_file(ctx.case.id, path, int(start_line or 1),
                                                               int(end_line) if end_line else None)}
    except sandbox_ops.SandboxError as exc:
        raise ToolError(str(exc))


@tool("search_code", "Regex search across the repository. Returns file:line matches.", {"pattern": S}, ["pattern"])
def search_code(ctx, pattern):
    return {"matches": sandbox_ops.search_code(ctx.case.id, pattern)}


@tool("get_config", "Read production configuration (read-only), optionally a dotted key like 'calling_window'.",
      {"key": S})
def get_config(ctx, key=None):
    return sandbox_ops.get_config(key)


@tool("call_api",
      "Call a CollectPro API endpoint to reproduce behaviour, against production data (read-only; WhatsApp sends "
      "are dry-run). Endpoints: 'GET /dashboard/collections' {date}, 'GET /dialer/can_call' {customer_id, at "
      "(UTC ISO)}, 'GET /dialer/next_leads' {limit}, 'GET /whatsapp/normalize' {phone}, "
      "'POST /whatsapp/send_reminder' {customer_id}, 'GET /reports/export' {date_from,date_to,role}, "
      "'GET /agents/productivity' {date}. If you have edited code in the workspace, the edited code is used.",
      {"endpoint": S, "params_json": S}, ["endpoint"])
def call_api(ctx, endpoint, params_json="{}"):
    try:
        params = json.loads(params_json or "{}")
    except json.JSONDecodeError:
        raise ToolError("params_json must be a JSON object string")
    return sandbox_ops.call_api(ctx.case.id, endpoint, params)


@tool("update_investigation",
      "Record the investigation state: expected vs actual behaviour, reproduction steps, hypotheses (each with "
      "status open|confirmed|rejected and the evidence), and root cause once confirmed. Hypotheses are merged "
      "by 'id' (h1, h2...). Revisit and reject hypotheses explicitly when evidence contradicts them.",
      {"expected_behavior": S, "actual_behavior": S, "reproduction": S, "root_cause": S, "impact": S,
       "hypotheses": {"type": "array", "items": {"type": "object", "properties": {
           "id": S, "statement": S, "status": {"type": "string", "enum": ["open", "confirmed", "rejected"]},
           "evidence": S}, "required": ["id", "statement", "status"]}}},
      mutates=True)
def update_investigation(ctx, **kw):
    inv = dict(ctx.case.investigation or {})
    hyps = {h["id"]: h for h in inv.get("hypotheses", [])}
    for h in kw.pop("hypotheses", None) or []:
        if h["id"] in hyps and hyps[h["id"]]["status"] != h["status"]:
            audit(ctx.db, "hypothesis_updated", case_id=ctx.case.id, actor_type="ai",
                  details={"id": h["id"], "from": hyps[h["id"]]["status"], "to": h["status"], "evidence": h.get("evidence")})
        hyps[h["id"]] = {**hyps.get(h["id"], {}), **h}
    inv["hypotheses"] = list(hyps.values())
    for k, v in kw.items():
        if v:
            inv[k] = v
    ctx.case.investigation = inv
    return {"ok": True, "investigation": inv}


# ======================================================================= autonomous fix (workspace only)
def _failed_attempts(ctx) -> int:
    return ctx.db.query(FixAttempt).filter_by(case_id=ctx.case.id, test_result="failed").count()


@tool("propose_fix",
      "Edit a file in this case's isolated workspace (never production). Replaces old_text (verbatim, unique, "
      "without line-number prefixes) with new_text. Allowed: collectpro/** and tests/**. config/ is protected. "
      "State the hypothesis this edit tests. Then call run_tests.",
      {"file_path": S, "old_text": S, "new_text": S, "hypothesis": S},
      ["file_path", "old_text", "new_text", "hypothesis"], available=_autofix, mutates=True)
def propose_fix(ctx, file_path, old_text, new_text, hypothesis):
    max_attempts = int(get_setting(ctx.db, "max_fix_attempts") or 3)
    if _failed_attempts(ctx) >= max_attempts:
        raise ToolError(f"Fix attempt budget exhausted ({max_attempts} failed attempts). Call revert_workspace "
                        "and escalate_to_engineering with your full investigation.")
    try:
        msg = sandbox_ops.apply_edit(ctx.case.id, file_path, old_text, new_text)
    except sandbox_ops.SandboxError as exc:
        audit(ctx.db, "fix_rejected", case_id=ctx.case.id, actor_type="ai", details={"file": file_path, "error": str(exc)})
        raise ToolError(str(exc))
    diff, _ = sandbox_ops.workspace_diff(ctx.case.id)
    is_test = file_path.replace("\\", "/").startswith("tests/")
    if not is_test:
        cur = (ctx.db.query(FixAttempt).filter_by(case_id=ctx.case.id, test_result="not_run")
               .order_by(FixAttempt.id.desc()).first())
        if cur is None:
            n = ctx.db.query(FixAttempt).filter_by(case_id=ctx.case.id).count() + 1
            cur = FixAttempt(case_id=ctx.case.id, attempt_no=n, hypothesis=hypothesis, file_path=file_path)
            ctx.db.add(cur)
        else:
            cur.hypothesis = f"{cur.hypothesis}; {hypothesis}" if hypothesis not in cur.hypothesis else cur.hypothesis
        cur.diff = diff
        ctx.case.fix_attempts = cur.attempt_no
    if ctx.case.status not in ("investigating",):
        if not check_transition(ctx.case.status, "investigating"):
            ctx.case.status = "investigating"
    audit(ctx.db, "workspace_edit", case_id=ctx.case.id, actor_type="ai", details={"file": file_path, "hypothesis": hypothesis})
    return {"ok": True, "result": msg, "current_diff": diff[-2500:]}


@tool("write_test",
      "Create/overwrite a test file under tests/ named test_ai_<name>.py that reproduces the bug (it should FAIL "
      "before the fix and PASS after). Use the `conn` and `settings` pytest fixtures from tests/conftest.py "
      "(conn = empty SQLite DB with schema + 4 customers; insert the rows you need).",
      {"name": S, "content": S}, ["name", "content"], available=_autofix, mutates=True)
def write_test(ctx, name, content):
    name = re.sub(r"[^a-z0-9_]", "_", name.lower()).removeprefix("test_ai_").removesuffix("_py").removesuffix(".py")
    path = f"tests/test_ai_{name}.py"
    try:
        sandbox_ops.ensure_workspace(ctx.case.id)
        p = sandbox_ops.workspace(ctx.case.id) / path
        sandbox_ops.screen_patch(content)
        p.write_text(content, encoding="utf-8")
    except sandbox_ops.SandboxError as exc:
        raise ToolError(str(exc))
    audit(ctx.db, "repro_test_written", case_id=ctx.case.id, actor_type="ai", details={"path": path})
    return {"ok": True, "path": path, "next": f"run_tests with target '{path}' to confirm it fails on current code"}


@tool("run_tests",
      "Run the pytest suite (or a target like 'tests/test_ai_x.py') in the case workspace. Distinguish real test "
      "failures from infrastructure errors (infra_error=true) — do not treat infra errors as evidence about the code.",
      {"target": S}, available=_autofix, mutates=True)
def run_tests(ctx, target=None):
    crash = bool(get_setting(ctx.db, "fault_test_runner_crash"))
    res = sandbox_ops.run_tests(ctx.case.id, target, crash=crash)
    full = not target
    ctx.db.add(TestRun(case_id=ctx.case.id, kind="attempt" if full else "targeted", passed=res["passed"],
                       failed=res["failed"], errors=res["errors"], failed_tests=res["failed_tests"],
                       infra_error=res["infra_error"], output=res["output"]))
    att = (ctx.db.query(FixAttempt).filter_by(case_id=ctx.case.id, test_result="not_run")
           .order_by(FixAttempt.id.desc()).first())
    if att and full and not res["infra_error"]:
        att.test_result = "passed" if res["failed"] == 0 and res["errors"] == 0 else "failed"
        att.test_output = res["output"][-4000:]
        audit(ctx.db, "fix_attempt_tested", case_id=ctx.case.id, actor_type="ai",
              details={"attempt": att.attempt_no, "result": att.test_result, "failed": res["failed_tests"]})
    out = {k: res[k] for k in ("passed", "failed", "errors", "failed_tests", "infra_error")}
    out["output_tail"] = res["output"][-2500:]
    max_attempts = int(get_setting(ctx.db, "max_fix_attempts") or 3)
    out["failed_fix_attempts"] = f"{_failed_attempts(ctx)}/{max_attempts}"
    if res["failed"] and full:
        out["guidance"] = ("Tests failed. Before editing again: re-read the failing assertion, state which "
                           "assumption was wrong, update hypotheses, then try a different approach.")
    return out


@tool("revert_workspace", "Discard all workspace changes (back to production code).", {"reason": S}, ["reason"],
      available=_autofix, mutates=True)
def revert_workspace(ctx, reason):
    sandbox_ops.reset_workspace(ctx.case.id)
    for a in ctx.db.query(FixAttempt).filter_by(case_id=ctx.case.id, test_result="not_run").all():
        a.test_result = "reverted"
    audit(ctx.db, "workspace_reverted", case_id=ctx.case.id, actor_type="ai", details={"reason": reason})
    return {"ok": True}


@tool("create_pull_request",
      "Open a pull request for HUMAN review with the workspace changes. Preconditions enforced: a reproduction "
      "test (tests/test_ai_*.py) exists, the latest FULL test run after the last edit has 0 failures, and a root "
      "cause is recorded. You cannot merge — an engineer must review.",
      {"title": S, "summary": S, "root_cause": S, "risk_and_rollback": S},
      ["title", "summary", "root_cause"], available=_autofix, mutates=True)
def create_pull_request(ctx, title, summary, root_cause, risk_and_rollback=""):
    c = ctx.case
    diff, files = sandbox_ops.workspace_diff(c.id)
    if not files:
        raise ToolError("No changes in the workspace.")
    if not any(p.startswith("tests/test_ai_") for p in files):
        raise ToolError("No reproduction test. Write a test that fails without the fix (write_test) first.")
    last_run = (ctx.db.query(TestRun).filter_by(case_id=c.id, kind="attempt").order_by(TestRun.id.desc()).first())
    last_edit = (ctx.db.query(FixAttempt).filter_by(case_id=c.id).order_by(FixAttempt.id.desc()).first())
    if not last_run or last_run.infra_error or last_run.failed or last_run.errors:
        raise ToolError("The latest full test run is not green. Run the full suite and make it pass first.")
    if last_edit and last_edit.test_result != "passed":
        raise ToolError("Code changed after the last full test run. Run the full suite again.")
    if ctx.db.query(PullRequest).filter_by(case_id=c.id, status="open").first():
        raise ToolError("An open PR already exists for this case.")
    inv = dict(c.investigation or {})
    inv["root_cause"] = root_cause
    c.investigation = inv
    body = (f"## Summary\n{summary}\n\n## Root cause\n{root_cause}\n\n## Evidence\n"
            + "\n".join(f"- [{h.get('status')}] {h.get('statement')} — {h.get('evidence', '')}"
                        for h in inv.get("hypotheses", []))
            + f"\n\n## Tests\n{last_run.passed} passed, 0 failed\n\n## Risk / rollback\n{risk_and_rollback}\n\n"
              f"_Opened autonomously by ResolveAI for case #{c.id}. Requires human review._")
    pr = PullRequest(case_id=c.id, title=title, description=body, diff=diff, files=files,
                     test_summary=f"{last_run.passed} passed, 0 failed")
    ctx.db.add(pr)
    ctx.db.flush()
    if sandbox_ops.github_configured():
        try:
            pr.external_url = sandbox_ops.create_github_pr(f"resolveai/case-{c.id}-pr-{pr.id}", title, body, files)
        except Exception as exc:  # degrade gracefully to the internal PR
            audit(ctx.db, "github_pr_failed", case_id=c.id, actor_type="ai", details={"error": str(exc)[:300]})
    ctx.db.add(Ticket(case_id=c.id, title=f"Review AI fix PR #{pr.id}: {title}", type="bug_fix",
                      description=f"Review and merge PR #{pr.id}.\n\n{body}", assignee_role="engineer",
                      priority=c.priority, acceptance_criteria=["PR reviewed", "Merged or rejected with reason"]))
    c.status, c.awaiting = "fix_in_review", "engineer"
    notify_role(ctx.db, "engineer", f"ResolveAI opened PR #{pr.id} for case #{c.id}: {title}", case_id=c.id, kind="review")
    audit(ctx.db, "pr_created", case_id=c.id, actor_type="ai", details={"pr_id": pr.id, "files": list(files)})
    return {"ok": True, "pr_id": pr.id, "external_url": pr.external_url or None, "status": "fix_in_review"}


@tool("escalate_to_engineering",
      "Escalate to humans with a complete investigation report when you cannot resolve autonomously (fix budget "
      "exhausted, root cause outside code, needs production/config change, or insufficient access). Creates a "
      "ticket so nobody has to re-investigate.",
      {"summary": S, "investigation_report": S, "attempted_fixes": S, "remaining_hypotheses": S,
       "recommended_next_steps": S, "assignee_role": {"type": "string", "enum": ["engineer", "pm", "admin"]},
       "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]}},
      ["summary", "investigation_report", "recommended_next_steps"], mutates=True)
def escalate_to_engineering(ctx, summary, investigation_report, recommended_next_steps, attempted_fixes="",
                            remaining_hypotheses="", assignee_role="engineer", severity="medium"):
    c = ctx.case
    attempts = ctx.db.query(FixAttempt).filter_by(case_id=c.id).all()
    att_txt = attempted_fixes or "\n".join(f"#{a.attempt_no} [{a.test_result}] {a.hypothesis}" for a in attempts)
    desc = (f"## Summary\n{summary}\n\n## Investigation\n{investigation_report}\n\n## Attempted fixes\n"
            f"{att_txt or 'None'}\n\n## Remaining hypotheses\n{remaining_hypotheses or '-'}\n\n"
            f"## Recommended next steps\n{recommended_next_steps}")
    t = Ticket(case_id=c.id, title=f"[Escalation] {c.title}"[:300], description=desc, type="escalation",
               assignee_role=assignee_role, priority=severity)
    ctx.db.add(t)
    ctx.db.flush()
    c.status, c.awaiting = "escalated", assignee_role
    notify_role(ctx.db, assignee_role, f"Case #{c.id} escalated by ResolveAI: {summary[:160]}", case_id=c.id, kind="escalation")
    audit(ctx.db, "escalated", case_id=c.id, actor_type="ai", details={"ticket_id": t.id, "to": assignee_role})
    return {"ok": True, "ticket_id": t.id, "status": "escalated"}


@tool("create_ticket",
      "Create an actionable ticket for a bug fix, ops/config task or follow-up (NOT for product features — those "
      "require an approved PRD and create_engineering_tickets).",
      {"title": S, "description": S, "type": {"type": "string", "enum": ["bug_fix", "ops", "task"]},
       "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
       "assignee_role": {"type": "string", "enum": ["engineer", "pm", "admin"]}, "acceptance_criteria": STRS},
      ["title", "description", "type"], available=lambda ctx: not _is_product(ctx), mutates=True)
def create_ticket(ctx, title, description, type, priority="medium", assignee_role="engineer", acceptance_criteria=None):
    dup = ctx.db.query(Ticket).filter_by(case_id=ctx.case.id, title=title).first()
    if dup:
        return {"ok": True, "ticket_id": dup.id, "note": "Ticket already existed (idempotent)."}
    t = Ticket(case_id=ctx.case.id, title=title, description=description, type=type, priority=priority,
               assignee_role=assignee_role, acceptance_criteria=acceptance_criteria or [])
    ctx.db.add(t)
    ctx.db.flush()
    notify_role(ctx.db, assignee_role, f"New ticket #{t.id} from case #{ctx.case.id}: {title}", case_id=ctx.case.id)
    audit(ctx.db, "ticket_created", case_id=ctx.case.id, actor_type="ai", details={"ticket_id": t.id, "type": type})
    return {"ok": True, "ticket_id": t.id}


# ======================================================================= product management
PRD_SECTIONS = ["problem_statement", "business_context", "affected_users", "goals", "non_goals",
                "current_capabilities", "proposed_solution", "alternatives_considered", "requirements",
                "acceptance_criteria", "success_metrics", "edge_cases", "dependencies", "risks",
                "open_questions", "rollout_plan"]
REQUIRED_FOR_APPROVAL = ["problem_statement", "affected_users", "requirements", "acceptance_criteria", "success_metrics"]


def _prd(ctx) -> PRD:
    prd = ctx.db.query(PRD).filter_by(case_id=ctx.case.id).first()
    if not prd:
        prd = PRD(case_id=ctx.case.id, version=0, content={})
        ctx.db.add(prd)
        ctx.db.flush()
    return prd


@tool("update_prd",
      "Create or update sections of the PRD. Only send sections you are changing. Requirements must have stable "
      "ids (R1, R2...). Each update creates a new version. Agreed decisions live in the decision ledger and are "
      "always preserved; to change one you must use record_decision (which raises a conflict).",
      {"change_note": S, "problem_statement": S, "business_context": S, "affected_users": STRS, "goals": STRS,
       "non_goals": STRS, "current_capabilities": STRS, "proposed_solution": S,
       "alternatives_considered": {"type": "array", "items": {"type": "object", "properties": {
           "option": S, "pros": S, "cons": S, "verdict": S}, "required": ["option"]}},
       "requirements": {"type": "array", "items": {"type": "object", "properties": {
           "id": S, "statement": S, "priority": {"type": "string", "enum": ["must", "should", "could"]},
           "decision_key": S}, "required": ["id", "statement"]}},
       "acceptance_criteria": STRS,
       "success_metrics": {"type": "array", "items": {"type": "object", "properties": {
           "metric": S, "baseline": S, "target": S, "measurement": S}, "required": ["metric", "target"]}},
       "edge_cases": STRS, "dependencies": STRS, "risks": STRS, "open_questions": STRS, "rollout_plan": S},
      ["change_note"], available=_is_product, mutates=True)
def update_prd(ctx, change_note, **sections):
    prd = _prd(ctx)
    content = dict(prd.content or {})
    agreed = {d.key: d for d in ctx.db.query(RequirementDecision).filter_by(case_id=ctx.case.id, status="agreed")}
    if "requirements" in sections and sections["requirements"] is not None:
        new_reqs = {r["id"]: r for r in sections["requirements"]}
        for old in content.get("requirements", []):
            key = old.get("decision_key")
            if key in agreed:
                nr = new_reqs.get(old["id"])
                if nr is None or _norm(nr["statement"]) != _norm(old["statement"]):
                    raise ToolError(f"Requirement {old['id']} is backed by AGREED decision '{key}'. It cannot be "
                                    "removed or reworded via update_prd. Use record_decision to raise a conflict.")
    changed = [k for k, v in sections.items() if k in PRD_SECTIONS and v is not None]
    for k in changed:
        content[k] = sections[k]
    was_approved = prd.status == "approved"
    prd.content = content
    prd.version += 1
    if was_approved:
        prd.status = "changes_requested"
        for a in ctx.db.query(Approval).filter_by(case_id=ctx.case.id, subject="prd", status="approved"):
            a.status = "superseded"
    ctx.db.add(PRDVersion(prd_id=prd.id, version=prd.version, content=content, change_note=change_note, author="ai"))
    if ctx.case.status in ("gathering", "awaiting_info", "investigating"):
        ctx.case.status = "prd_drafting"
    audit(ctx.db, "prd_updated", case_id=ctx.case.id, actor_type="ai",
          details={"version": prd.version, "sections": changed, "note": change_note})
    missing = [s for s in REQUIRED_FOR_APPROVAL if not content.get(s)]
    return {"ok": True, "version": prd.version, "missing_for_approval": missing,
            "note": "PRD was approved; material change requires re-approval." if was_approved else ""}


@tool("record_decision",
      "Record a requirement decision in the ledger, attributed to the stakeholder who stated it. Use a stable "
      "snake_case key per decision topic (e.g. 'report_format'). Status 'agreed' requires confirmation_quote: an "
      "exact quote from a human message confirming it. If an AGREED decision with the same key exists and the new "
      "statement differs, the system records a CONFLICT instead of overwriting — you must then surface it.",
      {"key": S, "statement": S, "stakeholder_name": S, "status": {"type": "string", "enum": ["proposed", "agreed"]},
       "confirmation_quote": S, "rationale": S},
      ["key", "statement", "stakeholder_name", "status"], available=_is_product, mutates=True)
def record_decision(ctx, key, statement, stakeholder_name, status, confirmation_quote="", rationale=""):
    key = re.sub(r"[^a-z0-9_]", "_", key.lower())[:100]
    if status == "agreed":
        if not confirmation_quote or _norm(confirmation_quote)[:200] not in _norm(_human_text(ctx)):
            raise ToolError("confirmation_quote must be an exact quote from a human message in this case. "
                            "If nobody explicitly confirmed, record as 'proposed'.")
    user = ctx.db.query(User).filter(User.name == stakeholder_name).first()
    existing = (ctx.db.query(RequirementDecision).filter_by(case_id=ctx.case.id, key=key)
                .filter(RequirementDecision.status.in_(["proposed", "agreed", "conflict"])).all())
    agreed = [d for d in existing if d.status == "agreed"]
    new = RequirementDecision(case_id=ctx.case.id, key=key, statement=statement, stakeholder_name=stakeholder_name,
                              stakeholder_id=user.id if user else None, status=status, rationale=rationale)
    if agreed and _norm(agreed[-1].statement) != _norm(statement):
        new.status = "conflict"
        ctx.db.add(new)
        ctx.db.flush()
        conf = Conflict(case_id=ctx.case.id, key=key, decision_ids=[agreed[-1].id, new.id],
                        description=f"'{stakeholder_name}' requests: \"{statement}\" — contradicts AGREED decision by "
                                    f"'{agreed[-1].stakeholder_name}': \"{agreed[-1].statement}\"",
                        options=[agreed[-1].statement, statement])
        ctx.db.add(conf)
        ctx.db.flush()
        notify_role(ctx.db, "pm", f"Requirement conflict on case #{ctx.case.id} ({key}) needs a decision.",
                    case_id=ctx.case.id, kind="conflict")
        ids = [agreed[-1].stakeholder_id, new.stakeholder_id]
        notify(ctx.db, [i for i in ids if i], f"Your requirements conflict on case #{ctx.case.id} ({key}).", case_id=ctx.case.id)
        audit(ctx.db, "conflict_detected", case_id=ctx.case.id, actor_type="ai",
              details={"key": key, "conflict_id": conf.id, "agreed": agreed[-1].statement, "new": statement})
        return {"ok": False, "conflict_id": conf.id, "result": "CONFLICT",
                "instruction": "The agreed decision was NOT changed. Tell both stakeholders about the conflict, explain "
                               "trade-offs, and ask for resolution (PM can resolve in the Conflicts panel). Do not "
                               "request approval until resolved."}
    for d in existing:
        if d.status == "proposed":
            d.status = "superseded"
    ctx.db.add(new)
    ctx.db.flush()
    for d in existing:
        if d.status == "superseded" and not d.superseded_by_id:
            d.superseded_by_id = new.id
    audit(ctx.db, "decision_recorded", case_id=ctx.case.id, actor_type="ai",
          details={"key": key, "status": status, "by": stakeholder_name})
    return {"ok": True, "decision_id": new.id, "status": new.status}


@tool("flag_conflict",
      "Explicitly raise a conflict when two humans' statements contradict (even across different keys), or "
      "knowledge sources disagree. Do not pick a winner yourself.",
      {"key": S, "description": S, "options": STRS}, ["key", "description", "options"], mutates=True)
def flag_conflict(ctx, key, description, options):
    conf = Conflict(case_id=ctx.case.id, key=key, description=description, options=options)
    ctx.db.add(conf)
    ctx.db.flush()
    notify_role(ctx.db, "pm", f"Conflict flagged on case #{ctx.case.id}: {description[:140]}", case_id=ctx.case.id, kind="conflict")
    audit(ctx.db, "conflict_flagged", case_id=ctx.case.id, actor_type="ai", details={"conflict_id": conf.id, "key": key})
    return {"ok": True, "conflict_id": conf.id}


@tool("request_prd_approval",
      "Send the current PRD version for stakeholder approval. Fails if required sections are missing or any "
      "conflict is unresolved. Approvers default to the requester (business owner) plus product managers.",
      {"message": S, "approver_emails": STRS}, ["message"], available=_is_product, mutates=True)
def request_prd_approval(ctx, message, approver_emails=None):
    c = ctx.case
    prd = ctx.db.query(PRD).filter_by(case_id=c.id).first()
    if not prd:
        raise ToolError("No PRD exists yet.")
    missing = [s for s in REQUIRED_FOR_APPROVAL if not (prd.content or {}).get(s)]
    if missing:
        raise ToolError(f"PRD is missing required sections: {missing}")
    open_c = ctx.db.query(Conflict).filter_by(case_id=c.id, status="open").count()
    if open_c:
        raise ToolError(f"{open_c} unresolved conflict(s). Resolve them before requesting approval.")
    approvers = {c.requester_id}
    for u in ctx.db.query(User).filter(User.role == "pm").all():
        approvers.add(u.id)
    for email in approver_emails or []:
        u = ctx.db.query(User).filter(User.email == email).first()
        if u and u.role in ("stakeholder", "pm", "admin", "requester"):
            approvers.add(u.id)
    for p in ctx.db.query(CaseParticipant).filter_by(case_id=c.id, role_in_case="stakeholder"):
        approvers.add(p.user_id)
    for a in ctx.db.query(Approval).filter_by(case_id=c.id, subject="prd", status="pending"):
        a.status = "superseded"
    for uid in approvers:
        ctx.db.add(Approval(case_id=c.id, subject="prd", subject_version=prd.version, approver_id=uid))
    prd.status = "in_review"
    c.status, c.awaiting = "awaiting_approval", "approver"
    notify(ctx.db, list(approvers), f"Approval requested for PRD v{prd.version} (case #{c.id}): {message[:150]}",
           case_id=c.id, kind="approval")
    audit(ctx.db, "approval_requested", case_id=c.id, actor_type="ai", details={"version": prd.version, "approvers": list(approvers)})
    return {"ok": True, "version": prd.version, "approver_count": len(approvers)}


@tool("create_engineering_tickets",
      "Break an APPROVED PRD into actionable engineering tickets with acceptance criteria and dependencies "
      "(depends_on = 0-based indexes into this list).",
      {"tickets": {"type": "array", "items": {"type": "object", "properties": {
          "title": S, "description": S, "acceptance_criteria": STRS,
          "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
          "estimate_points": I, "depends_on": {"type": "array", "items": {"type": "integer"}}},
          "required": ["title", "description", "acceptance_criteria"]}}},
      ["tickets"], available=_is_product, mutates=True)
def create_engineering_tickets(ctx, tickets):
    c = ctx.case
    prd = ctx.db.query(PRD).filter_by(case_id=c.id).first()
    if not prd or prd.status != "approved":
        raise ToolError("PRD must be approved before tickets are created.")
    if ctx.db.query(Ticket).filter_by(case_id=c.id, type="feature").count():
        raise ToolError("Feature tickets already exist for this case.")
    created = []
    for t in tickets:
        row = Ticket(case_id=c.id, title=t["title"], type="feature",
                     description=t["description"] + (f"\n\nEstimate: {t['estimate_points']} pts" if t.get("estimate_points") else ""),
                     acceptance_criteria=t.get("acceptance_criteria", []), priority=t.get("priority", "medium"))
        ctx.db.add(row)
        ctx.db.flush()
        created.append(row)
    for row, t in zip(created, tickets):
        row.depends_on = [created[i].id for i in t.get("depends_on", []) or [] if 0 <= i < len(created)]
    c.status, c.awaiting = "in_progress", "engineer"
    notify_role(ctx.db, "engineer", f"{len(created)} tickets created for case #{c.id}: {c.title}", case_id=c.id)
    audit(ctx.db, "tickets_created", case_id=c.id, actor_type="ai", details={"ids": [r.id for r in created]})
    return {"ok": True, "ticket_ids": [r.id for r in created]}


# ======================================================================= follow-up & communication
@tool("get_case_status",
      "Get live status of everything attached to this case: tickets (status, blockers, dependencies), approvals, "
      "PRs, conflicts. Use for follow-ups and progress updates.")
def get_case_status(ctx):
    cid = ctx.case.id
    return {
        "status": ctx.case.status,
        "tickets": [{"id": t.id, "title": t.title, "status": t.status, "type": t.type, "blocker": t.blocker_note,
                     "depends_on": t.depends_on, "assignee": t.assignee.name if t.assignee else t.assignee_role}
                    for t in ctx.db.query(Ticket).filter_by(case_id=cid)],
        "approvals": [{"approver": a.approver.name, "status": a.status, "version": a.subject_version, "comment": a.comment}
                      for a in ctx.db.query(Approval).filter_by(case_id=cid)],
        "pull_requests": [{"id": p.id, "status": p.status, "review_comment": p.review_comment}
                          for p in ctx.db.query(PullRequest).filter_by(case_id=cid)],
        "conflicts": [{"id": x.id, "key": x.key, "status": x.status, "resolution": x.resolution}
                      for x in ctx.db.query(Conflict).filter_by(case_id=cid)],
    }


@tool("notify_stakeholder",
      "Send a notification to someone other than the people in this chat (e.g. ask an engineer about a blocker, "
      "nudge an approver). target: 'requester', a role ('pm','engineer','admin') or a user email.",
      {"target": S, "message": S}, ["target", "message"], mutates=True)
def notify_stakeholder(ctx, target, message):
    if target == "requester":
        ids = [ctx.case.requester_id]
    elif target in ("pm", "engineer", "admin", "stakeholder"):
        ids = [u.id for u in ctx.db.query(User).filter(User.role == target)]
    else:
        ids = [u.id for u in ctx.db.query(User).filter(User.email == target)]
    if not ids:
        raise ToolError(f"No recipients for target '{target}'")
    notify(ctx.db, ids, f"[Case #{ctx.case.id}] {message}", case_id=ctx.case.id, kind="followup")
    audit(ctx.db, "stakeholder_notified", case_id=ctx.case.id, actor_type="ai", details={"target": target})
    return {"ok": True, "recipients": len(ids)}


@tool("save_learning",
      "Save reusable knowledge for future cases: a 'resolved_bug' (symptom → root cause → fix), or a 'lesson' "
      "(a mistake you or a human corrected). Saved as AI-authored (low authority) for human curation.",
      {"kind": {"type": "string", "enum": ["resolved_bug", "lesson"]}, "title": S, "content": S, "tags": STRS},
      ["kind", "title", "content"], mutates=True)
def save_learning(ctx, kind, title, content, tags=None):
    ctx.db.add(KnowledgeItem(kind=kind, title=title, content=content, tags=tags or [], source=f"case #{ctx.case.id}",
                             authority=1, case_id=ctx.case.id, created_by="ai",
                             effective_date=datetime.utcnow().strftime("%Y-%m-%d")))
    audit(ctx.db, "knowledge_saved", case_id=ctx.case.id, actor_type="ai", details={"kind": kind, "title": title})
    return {"ok": True}


# ======================================================================= dispatch
def available_tools(ctx: ToolContext) -> list[Tool]:
    return [t for t in REGISTRY.values() if t.available(ctx)]


def execute(ctx: ToolContext, name: str, args: dict) -> tuple[bool, Any]:
    t = REGISTRY.get(name)
    if t is None:
        return False, {"error": f"Unknown tool '{name}'"}
    if not t.available(ctx):
        return False, {"error": f"Tool '{name}' is not permitted in the current state "
                                f"(category={ctx.case.category}, status={ctx.case.status})."}
    fault = get_setting(ctx.db, "fault_tool_error")
    if fault and fault == name:
        return False, {"error": f"Injected fault: integration '{name}' is unavailable (timeout)."}
    clean = {k: v for k, v in (args or {}).items() if v is not None}
    try:
        return True, t.handler(ctx, **clean)
    except ToolError as exc:
        return False, {"error": str(exc)}
    except TypeError as exc:
        return False, {"error": f"Bad arguments for {name}: {exc}"}
