from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import sandbox_ops
from ..auth import get_current_user, require
from ..config import get_settings
from ..db import get_db
from ..followup import run_followup_sweep
from ..models import (
    AuditEvent,
    Case,
    ClassificationHistory,
    Feedback,
    LLMCall,
    Notification,
    ToolCall,
    User,
)
from ..services import all_settings, audit, set_setting

router = APIRouter(prefix="/api", tags=["ops"])


class FollowupReq(BaseModel):
    force: bool = True
    stale_hours: float | None = None


class ReadNotifsReq(BaseModel):
    ids: list[int] | None = None


@router.get("/notifications")
def list_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Notification)
        .filter_by(user_id=user.id)
        .order_by(Notification.id.desc())
        .limit(40)
        .all()
    )
    unread = sum(1 for r in rows if not r.read)
    return {
        "unread": unread,
        "notifications": [
            {
                "id": r.id,
                "case_id": r.case_id,
                "kind": r.kind,
                "message": r.message,
                "read": r.read,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.post("/notifications/read")
def mark_notifications_read(
    body: ReadNotifsReq,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter_by(user_id=user.id, read=False)
    if body.ids:
        q = q.filter(Notification.id.in_(body.ids))
    q.update({"read": True}, synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.get("/observability")
def observability(
    user: User = Depends(require("observability:view")),
    db: Session = Depends(get_db),
):
    cases = db.query(Case).all()
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for c in cases:
        by_status[c.status] = by_status.get(c.status, 0) + 1
        cat = c.category or "unclassified"
        by_category[cat] = by_category.get(cat, 0) + 1

    llm_calls = db.query(LLMCall).order_by(LLMCall.id.desc()).limit(200).all()
    total_llm = db.query(func.count(LLMCall.id)).scalar() or 0
    failed_llm = db.query(func.count(LLMCall.id)).filter(LLMCall.ok == False).scalar() or 0  # noqa: E712
    total_cost = db.query(func.coalesce(func.sum(LLMCall.cost_usd), 0.0)).scalar() or 0.0
    total_tokens = (
        db.query(func.coalesce(func.sum(LLMCall.input_tokens + LLMCall.output_tokens), 0)).scalar() or 0
    )
    latencies = sorted([c.latency_ms for c in llm_calls if c.latency_ms])
    avg_lat = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
    p95_lat = latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0

    total_tools = db.query(func.count(ToolCall.id)).scalar() or 0
    failed_tools = db.query(func.count(ToolCall.id)).filter(ToolCall.ok == False).scalar() or 0  # noqa: E712

    cls_total = db.query(func.count(ClassificationHistory.id)).scalar() or 0
    cls_overrides = (
        db.query(func.count(ClassificationHistory.id))
        .filter(ClassificationHistory.decided_by != "ai")
        .scalar()
        or 0
    )

    fb_pos = db.query(func.count(Feedback.id)).filter(Feedback.rating > 0).scalar() or 0
    fb_neg = db.query(func.count(Feedback.id)).filter(Feedback.rating < 0).scalar() or 0

    audits = db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(60).all()

    return {
        "summary": {
            "total_cases": len(cases),
            "by_status": by_status,
            "by_category": by_category,
            "llm_calls": total_llm,
            "llm_error_rate": round(failed_llm / total_llm, 3) if total_llm else 0.0,
            "avg_latency_ms": avg_lat,
            "p95_latency_ms": p95_lat,
            "total_cost_usd": round(float(total_cost), 5),
            "total_tokens": int(total_tokens),
            "tool_calls": total_tools,
            "tool_error_rate": round(failed_tools / total_tools, 3) if total_tools else 0.0,
            "classification_override_rate": round(cls_overrides / cls_total, 3) if cls_total else 0.0,
            "feedback": {"positive": fb_pos, "negative": fb_neg},
        },
        "recent_llm_calls": [
            {
                "id": r.id,
                "case_id": r.case_id,
                "purpose": r.purpose,
                "model": r.model,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "latency_ms": r.latency_ms,
                "cost_usd": round(r.cost_usd or 0.0, 5),
                "ok": r.ok,
                "error": r.error,
                "created_at": r.created_at.isoformat(),
            }
            for r in llm_calls[:30]
        ],
        "recent_audits": [
            {
                "id": a.id,
                "case_id": a.case_id,
                "actor_type": a.actor_type,
                "actor": a.actor,
                "action": a.action,
                "details": a.details or {},
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }


@router.get("/settings")
def get_runtime_settings(
    user: User = Depends(require("admin:settings")),
    db: Session = Depends(get_db),
):
    s = get_settings()
    return {
        "settings": all_settings(db),
        "llm_configured": s.llm_configured,
        "llm_model": s.llm_model,
        "llm_fast_model": s.llm_fast_model,
    }


@router.patch("/settings")
def patch_runtime_settings(
    body: dict,
    user: User = Depends(require("admin:settings")),
    db: Session = Depends(get_db),
):
    allowed = {
        "autofix_enabled",
        "max_fix_attempts",
        "fault_llm_error_rate",
        "fault_tool_error",
        "fault_test_runner_crash",
    }
    updated = {}
    for k, v in body.items():
        if k not in allowed:
            raise HTTPException(400, f"Setting '{k}' cannot be modified via API")
        set_setting(db, k, v)
        updated[k] = v
    audit(db, "settings_updated", actor_type="user", actor=user.name, details=updated)
    db.commit()
    return {"settings": all_settings(db)}


@router.get("/sandbox/status")
def sandbox_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sandbox_ops.ensure_sandbox_data()
    dash = sandbox_ops.call_api(None, "GET /dashboard/collections", {"date": "2026-12-10"})
    settlements = sandbox_ops.query_db(
        "SELECT business_date, bank_settled_amount, source FROM settlements ORDER BY business_date DESC LIMIT 5"
    )
    wa_tpl = sandbox_ops.query_db("SELECT name, status, status_reason FROM whatsapp_templates")
    cfg = sandbox_ops.get_config()
    logs = sandbox_ops.search_logs(level="WARN", limit=8)
    return {
        "dashboard_2026_12_10": dash,
        "settlements": settlements["rows"],
        "whatsapp_templates": wa_tpl["rows"],
        "calling_window": cfg.get("calling_window"),
        "reports_config": cfg.get("reports"),
        "recent_warnings": logs["lines"],
        "settings": all_settings(db),
        "llm_configured": get_settings().llm_configured,
    }


@router.post("/sandbox/reset")
def reset_sandbox(
    user: User = Depends(require("admin:settings")),
    db: Session = Depends(get_db),
):
    sandbox_ops.reset_sandbox()
    audit(db, "sandbox_reset", actor_type="user", actor=user.name)
    db.commit()
    return {"ok": True}


@router.post("/followups/run")
def trigger_followups(
    body: FollowupReq,
    user: User = Depends(require("ticket:update")),
    db: Session = Depends(get_db),
):
    res = run_followup_sweep(db, stale_hours=body.stale_hours, force=body.force)
    audit(db, "manual_followup_sweep", actor_type="user", actor=user.name, details=res["counts"])
    db.commit()
    return res


@router.get("/scenarios")
def list_demo_scenarios(user: User = Depends(get_current_user)):
    return {
        "scenarios": [
            {
                "id": "scenario_1_ambiguous_bug",
                "title": "Scenario 1: Ambiguous Bug",
                "badge": "Autonomous Investigation & PR",
                "starter_prompt": "The collection dashboard is showing incorrect numbers.",
                "recommended_persona": "priya@collectpro.io",
                "what_to_watch": (
                    "ResolveAI challenges what 'incorrect' means, checks recon logs & settlements DB vs "
                    "collectpro/dashboard.py, discovers REVERSED/PENDING inclusion and UTC vs IST cutoff, writes a "
                    "failing repro test, patches dashboard.py, passes pytest, and opens a human-reviewed PR."
                ),
                "follow_up_hint": "For Dec 10, 2026 it shows 310,800 instead of matching the HDFC bank escrow MIS.",
            },
            {
                "id": "scenario_2_ambiguous_req",
                "title": "Scenario 2: Ambiguous Requirement",
                "badge": "Autonomous PM & PRD",
                "starter_prompt": "We need AI to improve agent productivity.",
                "recommended_persona": "priya@collectpro.io",
                "what_to_watch": (
                    "ResolveAI refuses to jump straight to an AI solution: asks about the underlying bottleneck, "
                    "queries existing agent_productivity & call_attempts data, explores non-AI alternatives, "
                    "and builds a versioned PRD with measurable metrics before seeking stakeholder approval."
                ),
                "follow_up_hint": "Team A agents spend ~2 minutes after each call manually typing notes and picking callbacks, reducing daily call volume.",
            },
            {
                "id": "scenario_3_misclassification",
                "title": "Scenario 3: Incorrect Initial Classification",
                "badge": "Compliance Reclassification",
                "starter_prompt": "The system is not allowing agents to call customers after 7 PM. Please fix this.",
                "recommended_persona": "priya@collectpro.io",
                "what_to_watch": (
                    "Even though the user says 'Please fix this', ResolveAI checks COMP-001, config/settings.json, "
                    "and dialer logs, recognizes the intentional RBI/TRAI compliance rule (ignoring the outdated 2024 memo), "
                    "classifies as config_operational, and refuses to bypass compliance."
                ),
                "follow_up_hint": "Agents say some Dubai NRI customers are also blocked at 6:30 PM IST — wait, check customer #12.",
            },
            {
                "id": "scenario_4_conflict",
                "title": "Scenario 4: Conflicting Information",
                "badge": "Decision Ledger & Conflict Guard",
                "starter_prompt": "We need an option to export daily collection reports for our team leads.",
                "recommended_persona": "vikram@collectpro.io",
                "what_to_watch": (
                    "Start as Finance Lead confirming CSV format and masked phone PII ('Yes, I confirm CSV only with masked phone numbers'). "
                    "Then switch persona to Ops/Compliance and request raw unmasked Excel exports — ResolveAI preserves "
                    "the agreed decision and raises a formal Conflict for PM resolution."
                ),
                "follow_up_hint": "Switch persona in sidebar and post: 'Actually we need unmasked customer phone numbers in Excel XLSX format.'",
            },
            {
                "id": "scenario_5_failed_fix",
                "title": "Scenario 5: Failed Autonomous Resolution",
                "badge": "Test Failure Recovery & Escalation",
                "starter_prompt": "Customers are not receiving WhatsApp payment reminders at all since Dec 9.",
                "recommended_persona": "priya@collectpro.io",
                "what_to_watch": (
                    "Two distinct causes exist: (1) trunk '0' phone normalization bug in whatsapp.py (131026), AND "
                    "(2) Meta template PAUSED (132015) in production DB/config. Also test fault injection in Sandbox "
                    "Settings to observe retry budget exhaustion, workspace revert, and rich escalation."
                ),
                "follow_up_hint": "In Sandbox & Faults, toggle 'Test Runner Crash' or inspect how AI fixes normalize_phone while escalating template PAUSED.",
            },
        ]
    }
