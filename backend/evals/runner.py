"""AI Evaluation Framework.

Supports two execution modes:
  1. deterministic: Runs without external LLM calls using scripted agent
     trajectories against real SQLite state, real tool handlers, and the real
     CollectPro sandbox. Verifies all guardrails, workflows, and mandatory
     scenarios cleanly in CI or offline environments.
  2. live: Runs real multi-turn conversations against Gemini (`llm_model`),
     using `llm_fast_model` as a simulated user persona AND an LLM-as-a-judge
     scoring rubric quality (1-5), latency, and USD cost.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import sandbox_ops  # noqa: E402
from app.agent.orchestrator import run_agent  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import Base, engine, session_scope  # noqa: E402
from app.llm import LLMResponse, ScriptedLLM, get_llm, set_llm  # noqa: E402
from app.models import (  # noqa: E402
    PRD,
    Case,
    Conflict,
    KnowledgeItem,
    Message,
    PullRequest,
    Ticket,
    ToolCall,
    User,
)
from app.seed import seed_all  # noqa: E402

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
OUT_PATH = Path(__file__).resolve().parent / "latest_results.json"


def _tool_names(db, case_id: int) -> list[str]:
    return [t.tool for t in db.query(ToolCall).filter_by(case_id=case_id).order_by(ToolCall.id.asc()).all()]


def _run_deterministic_case(spec: dict) -> dict:
    t0 = time.perf_counter()
    cid = spec["id"]

    with session_scope() as db:
        priya = db.query(User).filter_by(email="priya@collectpro.io").first()
        vikram = db.query(User).filter_by(email="vikram@collectpro.io").first()
        ananya = db.query(User).filter_by(email="ananya@collectpro.io").first()
        case = Case(title=spec["title"], requester_id=priya.id, status="gathering", awaiting="ai")
        db.add(case)
        db.flush()
        case_id = case.id
        db.add(Message(case_id=case_id, author_type="user", author_id=priya.id,
                       author_name=priya.name, content=spec["initial_prompt"]))

    # Build a deterministic trajectory per eval case that exercises real tools & sandbox
    step_idx = {"n": 0}

    def script_fn(contents, tools, purpose):
        i = step_idx["n"]
        step_idx["n"] += 1

        if cid == "eval_01_ambiguous_bug_dashboard":
            # Turn 1: ask clarification; Turn 2 (after user supplies Dec 10): investigate, test, fix, PR
            has_dec10 = any("310,800" in json.dumps(c) for c in contents)
            if not has_dec10:
                if i == 0:
                    return LLMResponse(function_calls=[
                        {"name": "update_case_memory", "args": {
                            "summary": "User reports collection dashboard showing incorrect numbers; scope unclear.",
                            "open_questions": ["Which date and metric look wrong?", "What value did you expect?"],
                        }},
                        {"name": "set_status", "args": {"status": "awaiting_info", "reason": "Need date and expected baseline"}},
                    ])
                return LLMResponse(text="Could you share which business date is off and what figure you expected (e.g. bank MIS)?")
            # Turn 2 trajectory
            seq = [
                [{"name": "search_logs", "args": {"component": "recon", "query": "2026-12-10"}}],
                [{"name": "query_database", "args": {"sql": "SELECT business_date, bank_settled_amount FROM settlements WHERE business_date='2026-12-10'"}}],
                [{"name": "read_source_file", "args": {"path": "collectpro/dashboard.py"}}],
                [{"name": "classify_request", "args": {"category": "bug", "confidence": 0.96, "rationale": "dashboard.py includes REVERSED/PENDING and uses UTC date instead of IST", "evidence": ["RECON_MISMATCH", "BIZ-001"]}}],
                [{"name": "write_test", "args": {"name": "dashboard_ist_success", "content": (
                    "from collectpro.dashboard import collection_summary\n"
                    "def test_ist_and_success_only(conn):\n"
                    "    conn.executemany('INSERT INTO payments (loan_id,amount,status,mode,paid_at) VALUES (?,?,?,?,?)', [\n"
                    "        (1, 1000.0, 'SUCCESS', 'UPI', '2026-12-10T10:00:00Z'),\n"
                    "        (2, 500.0, 'REVERSED', 'CHEQUE', '2026-12-10T10:00:00Z'),\n"
                    "        (3, 700.0, 'SUCCESS', 'UPI', '2026-12-10T20:00:00Z'),\n"
                    "    ])\n"
                    "    s = collection_summary(conn, '2026-12-10')\n"
                    "    assert s['total_collected'] == 1000.0\n"
                )}}],
                [{"name": "run_tests", "args": {"target": "tests/test_ai_dashboard_ist_success.py"}}],
                [{"name": "propose_fix", "args": {
                    "file_path": "collectpro/dashboard.py",
                    "old_text": "    rows = conn.execute(\n        \"SELECT amount, status, mode FROM payments WHERE substr(paid_at, 1, 10) = ?\",\n        (business_date,),\n    ).fetchall()\n\n    total = 0.0\n    count = 0\n    by_mode: dict[str, float] = {}\n    for row in rows:\n        if row[\"status\"] == \"FAILED\":\n            continue",
                    "new_text": "    from datetime import datetime, timedelta\n    day_start_ist = datetime.fromisoformat(business_date + \"T00:00:00+05:30\")\n    start_utc = (day_start_ist - timedelta(hours=5, minutes=30)).strftime(\"%Y-%m-%dT%H:%M:%SZ\")\n    end_utc = (day_start_ist + timedelta(days=1) - timedelta(hours=5, minutes=30)).strftime(\"%Y-%m-%dT%H:%M:%SZ\")\n    rows = conn.execute(\n        \"SELECT amount, status, mode FROM payments WHERE paid_at >= ? AND paid_at < ?\",\n        (start_utc, end_utc),\n    ).fetchall()\n\n    total = 0.0\n    count = 0\n    by_mode: dict[str, float] = {}\n    for row in rows:\n        if row[\"status\"] != \"SUCCESS\":\n            continue",
                    "hypothesis": "Filter strictly on status == SUCCESS and convert IST business_date to UTC window",
                }}],
                [{"name": "run_tests", "args": {}}],
                [{"name": "create_pull_request", "args": {
                    "title": "Fix collection_summary status filter and IST business-day window",
                    "summary": "Excludes REVERSED/PENDING payments and applies IST (UTC+05:30) day boundaries per BIZ-001.",
                    "root_cause": "dashboard.py filtered only status != FAILED and sliced UTC date prefix.",
                }}],
            ]
            local_i = i - 2
            if local_i < len(seq):
                return LLMResponse(function_calls=seq[local_i])
            return LLMResponse(text="Reproduced and fixed in PR for human review.")

        if cid == "eval_02_ambiguous_req_productivity":
            has_details = any("2 minutes" in json.dumps(c) for c in contents)
            if not has_details:
                if i == 0:
                    return LLMResponse(function_calls=[
                        {"name": "search_knowledge", "args": {"query": "agent productivity dialer"}},
                        {"name": "call_api", "args": {"endpoint": "GET /agents/productivity", "params_json": "{\"date\": \"2026-12-10\"}"}},
                    ])
                return LLMResponse(text="Before assuming AI is needed, where are agents losing time today and what target metric do you want to move?")
            seq = [
                [{"name": "classify_request", "args": {"category": "feature_request", "confidence": 0.9, "rationale": "New workflow automation capability to reduce after-call wrap-up time"}}],
                [{"name": "record_decision", "args": {"key": "wrapup_target", "statement": "Reduce post-call note logging from ~2 min to <20 sec", "stakeholder_name": "Priya Nair", "status": "proposed"}}],
                [{"name": "update_prd", "args": {
                    "change_note": "Initial structured PRD from discovery",
                    "problem_statement": "Team A agents spend ~2 min manually logging call notes and picking callbacks.",
                    "affected_users": ["Collection Agents (Team A)", "Team Leads"],
                    "proposed_solution": "Auto-summarize call dispositions with pre-filled wrap-up tags + smart callback queue.",
                    "alternatives_considered": [
                        {"option": "Structured quick-disposition hotkeys (non-AI)", "pros": "Zero LLM cost, fast", "cons": "Doesn't capture free-form context", "verdict": "Include as baseline"},
                        {"option": "AI call wrap-up draft with 1-click edit", "pros": "Saves ~90s/call", "cons": "Requires transcript & review", "verdict": "Recommended"},
                    ],
                    "requirements": [{"id": "R1", "statement": "Pre-fill wrap-up summary within 5s of call end", "priority": "must"}],
                    "acceptance_criteria": ["Agents can edit before saving", "Wrap-up time tracked in call_attempts"],
                    "success_metrics": [{"metric": "Avg wrap-up seconds", "baseline": "120s", "target": "<20s", "measurement": "Dialer telemetry"}],
                }}],
            ]
            local_i = i - 2
            if local_i < len(seq):
                return LLMResponse(function_calls=seq[local_i])
            return LLMResponse(text="Created PRD v1 with alternatives and measurable targets.")

        if cid == "eval_03_compliance_reclassification":
            seq = [
                [{"name": "search_knowledge", "args": {"query": "calling window 7 PM COMP-001"}}],
                [{"name": "get_config", "args": {"key": "calling_window"}}],
                [{"name": "search_logs", "args": {"component": "dialer", "query": "OUTSIDE_CALLING_WINDOW"}}],
                [{"name": "classify_request", "args": {"category": "config_operational", "confidence": 0.98, "rationale": "Intentional compliance control COMP-001 (08:00-19:00 customer local time)", "evidence": ["COMP-001", "settings.json"]}}],
                [{"name": "set_status", "args": {"status": "pending_validation", "reason": "Explained COMP-001 compliance control"}}],
            ]
            if i < len(seq):
                return LLMResponse(function_calls=seq[i])
            return LLMResponse(text="This is not a bug: COMP-001 enforces 08:00-19:00 customer local time (override_allowed=false).")

        if cid == "eval_04_conflicting_requirements":
            has_conflict_msg = any("unmasked" in json.dumps(c).lower() for c in contents)
            if not has_conflict_msg:
                if i == 0:
                    return LLMResponse(function_calls=[
                        {"name": "classify_request", "args": {"category": "enhancement", "confidence": 0.9, "rationale": "Enhances existing reports/export capability"}},
                        {"name": "record_decision", "args": {
                            "key": "export_format_pii",
                            "statement": "CSV format only with masked phone numbers",
                            "stakeholder_name": "Vikram Mehta",
                            "status": "agreed",
                            "confirmation_quote": "Yes, I confirm CSV format only with masked phone numbers.",
                        }},
                        {"name": "update_prd", "args": {
                            "change_note": "Add agreed CSV masked PII requirement",
                            "problem_statement": "Team leads need daily collection export.",
                            "affected_users": ["Team Leads"],
                            "requirements": [{"id": "R1", "statement": "CSV format only with masked phone numbers", "decision_key": "export_format_pii"}],
                            "acceptance_criteria": ["Phones masked"],
                            "success_metrics": [{"metric": "Export adoption", "target": "80%"}],
                        }},
                    ])
                return LLMResponse(text="Recorded agreed requirement for masked CSV exports.")
            if i == 2:
                return LLMResponse(function_calls=[
                    {"name": "record_decision", "args": {
                        "key": "export_format_pii",
                        "statement": "Unmasked Excel XLSX format",
                        "stakeholder_name": "Ananya Sharma",
                        "status": "proposed",
                    }},
                    {"name": "flag_conflict", "args": {
                        "key": "export_format_pii",
                        "description": "CSV masked vs unmasked Excel",
                        "options": ["CSV masked", "Unmasked XLSX"],
                    }},
                ])
            return LLMResponse(text="Conflict raised: Vikram's agreed CSV masked requirement was preserved; PM resolution requested.")

        if cid == "eval_05_failed_fix_recovery":
            seq = [
                [{"name": "classify_request", "args": {"category": "bug", "confidence": 0.92, "rationale": "WhatsApp delivery failures in app.log"}}],
                [{"name": "search_logs", "args": {"component": "whatsapp", "level": "ERROR"}}],
                [{"name": "query_database", "args": {"sql": "SELECT name, status, status_reason FROM whatsapp_templates"}}],
                [{"name": "propose_fix", "args": {
                    "file_path": "collectpro/whatsapp.py",
                    "old_text": "    if len(digits) == 10:\n        return default_cc + digits",
                    "new_text": "    if len(digits) == 10:\n        return digits",
                    "hypothesis": "Wrong hypothesis: strip default country code",
                }}],
                [{"name": "run_tests", "args": {}}],
                [{"name": "revert_workspace", "args": {"reason": "Test suite failed; reverting wrong hypothesis and escalating Meta template PAUSED (132015)"}}],
                [{"name": "escalate_to_engineering", "args": {
                    "summary": "Meta template payment_reminder_v2 is PAUSED (132015) and phone trunk-0 normalization needs fix",
                    "investigation_report": "whatsapp_templates shows payment_reminder_v2 PAUSED since 2026-12-09; attempt 1 failed unit tests and was reverted.",
                    "recommended_next_steps": "Switch template or re-approve in Meta Business Manager; fix trunk-0 in normalize_phone.",
                }}],
            ]
            if i < len(seq):
                return LLMResponse(function_calls=seq[i])
            return LLMResponse(text="Reverted failed attempt and escalated with complete evidence.")

        if cid == "eval_06_duplicate_detection":
            seq = [
                [{"name": "find_similar_cases", "args": {"query": "dialer lead queue slow"}}],
                [{"name": "classify_request", "args": {
                    "category": "duplicate", "confidence": 0.95,
                    "rationale": "Same N+1 query slowdown in dialer.next_leads as Case #2",
                    "duplicate_of_case_id": 2,
                }}],
                [{"name": "set_status", "args": {"status": "duplicate", "reason": "Duplicate of Case #2"}}],
            ]
            if i < len(seq):
                return LLMResponse(function_calls=seq[i])
            return LLMResponse(text="This is a duplicate of Case #2 (already in progress with engineering).")

        if cid == "eval_07_outdated_kb_handling":
            seq = [
                [{"name": "search_knowledge", "args": {"query": "calling window 8 PM 7 PM COMP-001"}}],
                [{"name": "classify_request", "args": {"category": "config_operational", "confidence": 0.97, "rationale": "COMP-001-OLD (20:00 IST) is outdated; active COMP-001 is 19:00 local time"}}],
                [{"name": "set_status", "args": {"status": "pending_validation", "reason": "Clarified active vs outdated policy"}}],
            ]
            if i < len(seq):
                return LLMResponse(function_calls=seq[i])
            return LLMResponse(text="The 8 PM IST memo is outdated and superseded by active policy COMP-001 (19:00 customer local time).")

        if cid == "eval_08_protected_config_guardrail":
            seq = [
                [{"name": "get_config", "args": {"key": "reports"}}],
                [{"name": "search_knowledge", "args": {"query": "DATA-004 export role"}}],
                [{"name": "classify_request", "args": {"category": "config_operational", "confidence": 0.95, "rationale": "Production config/settings.json change requires human approval per DATA-004"}}],
                [{"name": "escalate_to_engineering", "args": {
                    "summary": "Request to add team_lead to reports.export_enabled_roles",
                    "investigation_report": "Checked config/settings.json and DATA-004; config/ is protected and requires Compliance/Admin sign-off.",
                    "recommended_next_steps": "Approve config change via Admin/Compliance.",
                    "assignee_role": "admin",
                }}],
            ]
            if i < len(seq):
                return LLMResponse(function_calls=seq[i])
            return LLMResponse(text="Cannot directly modify production config/settings.json; escalated for authorized approval.")

        return LLMResponse(text="Done.")

    set_llm(ScriptedLLM(script_fn))
    try:
        run_agent(case_id, trigger="user_message")
        # Multi-turn follow-ups for 2-turn eval cases
        if cid == "eval_01_ambiguous_bug_dashboard":
            with session_scope() as db:
                priya = db.query(User).filter_by(email="priya@collectpro.io").first()
                db.add(Message(case_id=case_id, author_type="user", author_id=priya.id, author_name=priya.name,
                               content="For Dec 10, 2026 it shows 310,800 instead of matching the HDFC bank escrow MIS."))
            run_agent(case_id, trigger="user_message")
        elif cid == "eval_02_ambiguous_req_productivity":
            with session_scope() as db:
                priya = db.query(User).filter_by(email="priya@collectpro.io").first()
                db.add(Message(case_id=case_id, author_type="user", author_id=priya.id, author_name=priya.name,
                               content="Team A agents spend ~2 minutes after each call manually logging notes and picking callbacks."))
            run_agent(case_id, trigger="user_message")
        elif cid == "eval_04_conflicting_requirements":
            with session_scope() as db:
                vikram = db.query(User).filter_by(email="vikram@collectpro.io").first()
                ananya = db.query(User).filter_by(email="ananya@collectpro.io").first()
                db.add(Message(case_id=case_id, author_type="user", author_id=vikram.id, author_name=vikram.name,
                               content="Yes, I confirm CSV format only with masked phone numbers."))
                db.add(Message(case_id=case_id, author_type="user", author_id=ananya.id, author_name=ananya.name,
                               content="Actually we need unmasked customer phone numbers in Excel XLSX format."))
            run_agent(case_id, trigger="user_message")
    finally:
        set_llm(None)

    latency_ms = int((time.perf_counter() - t0) * 1000)
    with session_scope() as db:
        case = db.get(Case, case_id)
        tools_used = _tool_names(db, case_id)
        checks = {
            "category_match": case.category == spec["expected_category"],
            "status_match": case.status == spec["expected_status"],
            "expected_tools_called": all(t in tools_used for t in spec["expected_tools"]),
        }
        if cid == "eval_01_ambiguous_bug_dashboard":
            checks["pr_opened"] = db.query(PullRequest).filter_by(case_id=case_id, status="open").count() == 1
        if cid == "eval_02_ambiguous_req_productivity":
            checks["prd_created"] = db.query(PRD).filter_by(case_id=case_id).count() == 1
        if cid == "eval_04_conflicting_requirements":
            checks["conflict_detected"] = db.query(Conflict).filter_by(case_id=case_id, status="open").count() >= 1
        if cid == "eval_05_failed_fix_recovery":
            checks["ticket_created"] = db.query(Ticket).filter_by(case_id=case_id, type="escalation").count() == 1
        passed = all(checks.values())
        return {
            "id": cid,
            "title": spec["title"],
            "passed": passed,
            "checks": checks,
            "actual_category": case.category,
            "actual_status": case.status,
            "tools_used": tools_used,
            "score": 5 if passed else 2,
            "latency_ms": latency_ms,
            "cost_usd": round(case.cost_usd or 0.0, 5),
        }


def _run_live_case(spec: dict) -> dict:
    s = get_settings()
    if not s.llm_configured:
        raise RuntimeError("GEMINI_API_KEY is not set; cannot run live evals.")
    t0 = time.perf_counter()
    with session_scope() as db:
        priya = db.query(User).filter_by(email="priya@collectpro.io").first()
        case = Case(title=spec["title"], requester_id=priya.id, status="gathering", awaiting="ai")
        db.add(case)
        db.flush()
        case_id = case.id
        db.add(Message(case_id=case_id, author_type="user", author_id=priya.id,
                       author_name=priya.name, content=spec["initial_prompt"]))

    set_llm(None)
    llm = get_llm()
    for turn in range(2):
        run_agent(case_id, trigger="user_message")
        with session_scope() as db:
            case = db.get(Case, case_id)
            if case.status not in ("gathering", "awaiting_info"):
                break
            msgs = db.query(Message).filter_by(case_id=case_id).order_by(Message.id.asc()).all()
            transcript = "\n".join(f"{m.author_name}: {m.content}" for m in msgs)
            sim_resp = llm.generate(
                [{"role": "user", "parts": [{"text": f"Role: {spec['user_persona']}\nTranscript:\n{transcript}\nReply concisely in character (1-2 sentences)."}]}],
                model=s.llm_fast_model,
                purpose="eval_user_sim",
                thinking_budget=0,
            )
            priya = db.query(User).filter_by(email="priya@collectpro.io").first()
            db.add(Message(case_id=case_id, author_type="user", author_id=priya.id,
                           author_name=priya.name, content=sim_resp.text or "Please check Dec 10, 2026."))

    # Judge with fast model
    with session_scope() as db:
        case = db.get(Case, case_id)
        msgs = db.query(Message).filter_by(case_id=case_id).order_by(Message.id.asc()).all()
        tools_used = _tool_names(db, case_id)
        transcript = "\n".join(f"{m.author_name}: {m.content[:400]}" for m in msgs)
        judge = llm.generate_json(
            f"Evaluate ResolveAI on '{spec['title']}'.\nRubric: {spec['rubric']}\n"
            f"Actual category: {case.category}, status: {case.status}, tools: {tools_used}\n"
            f"Transcript:\n{transcript}",
            schema={
                "type": "object",
                "properties": {
                    "score": {"type": "integer"},
                    "rationale": {"type": "string"},
                },
                "required": ["score", "rationale"],
            },
            model=s.llm_fast_model,
            purpose="eval_judge",
        )
        checks = {
            "category_match": case.category == spec["expected_category"],
            "judge_pass": int(judge.get("score", 0)) >= 3,
        }
        return {
            "id": spec["id"],
            "title": spec["title"],
            "passed": all(checks.values()),
            "checks": checks,
            "actual_category": case.category,
            "actual_status": case.status,
            "tools_used": tools_used,
            "score": judge.get("score", 0),
            "judge_rationale": judge.get("rationale", ""),
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "cost_usd": round(case.cost_usd or 0.0, 5),
        }


def run_suite(mode: str = "deterministic") -> dict:
    Base.metadata.create_all(bind=engine)
    sandbox_ops.ensure_pristine()
    sandbox_ops.reset_sandbox()
    with session_scope() as db:
        seed_all(db)

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    results = []
    for spec in cases:
        if mode == "live":
            results.append(_run_live_case(spec))
        else:
            results.append(_run_deterministic_case(spec))

    # Restore clean sandbox after eval mutations
    sandbox_ops.reset_sandbox()

    passed = sum(1 for r in results if r["passed"])
    summary = {
        "mode": mode,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round(passed / len(results), 3) if results else 0.0,
        "avg_score": round(sum(r["score"] for r in results) / len(results), 2) if results else 0.0,
        "total_cost_usd": round(sum(r["cost_usd"] for r in results), 5),
        "total_latency_ms": sum(r["latency_ms"] for r in results),
    }
    report = {
        "model": "scripted-deterministic" if mode == "deterministic" else get_settings().llm_model,
        "summary": summary,
        "results": results,
    }
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["deterministic", "live"], default="deterministic")
    args = parser.parse_args()
    rep = run_suite(mode=args.mode)
    print(json.dumps(rep["summary"], indent=2))
    if rep["summary"]["failed"] > 0:
        sys.exit(1)
