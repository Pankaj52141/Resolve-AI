"""Idempotent startup seeding: demo users (all RBAC roles), organisational
knowledge base (including an intentional outdated/superseded item to test
conflict awareness), historical cases (for duplicate & ticket board demos),
and the CollectPro sandbox database/logs.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import sandbox_ops
from .auth import hash_password
from .config import get_settings
from .models import (
    Case,
    ClassificationHistory,
    KnowledgeItem,
    Message,
    Ticket,
    User,
)


def seed_all(db: Session) -> None:
    s = get_settings()
    sandbox_ops.ensure_pristine()
    sandbox_ops.ensure_sandbox_data()

    if not s.seed_demo_data:
        return

    # 1. Users --------------------------------------------------------------
    users_spec = [
        ("priya@collectpro.io", "Priya Nair", "requester", "Operations"),
        ("vikram@collectpro.io", "Vikram Mehta", "stakeholder", "Finance"),
        ("ananya@collectpro.io", "Ananya Sharma", "stakeholder", "Compliance"),
        ("rohan@collectpro.io", "Rohan Verma", "pm", "Product"),
        ("dev@collectpro.io", "Arjun Iyer", "engineer", "Engineering"),
        ("admin@collectpro.io", "Kavita Rao", "admin", "Platform Admin"),
    ]
    users_by_email: dict[str, User] = {u.email: u for u in db.query(User).all()}
    for email, name, role, team in users_spec:
        if email not in users_by_email:
            u = User(
                email=email,
                name=name,
                role=role,
                team=team,
                password_hash=hash_password(s.demo_password),
            )
            db.add(u)
            db.flush()
            users_by_email[email] = u

    # 2. Knowledge Base -----------------------------------------------------
    if db.query(KnowledgeItem).count() == 0:
        comp_active = KnowledgeItem(
            kind="compliance",
            title="COMP-001: RBI & TRAI Regulated Calling Window (08:00 - 19:00 Customer Local Time)",
            content=(
                "Policy COMP-001 (Mandatory Regulatory Compliance): Outbound debt collection calls are strictly "
                "restricted to 08:00 through 19:00 in the CUSTOMER'S local timezone (`customers.utc_offset_minutes`), "
                "with a 5-minute last-dial buffer (no new calls initiated after 18:55 local time) and a maximum of "
                "3 attempts per customer per day. `calling_window.override_allowed` is `false`. "
                "This is an intentional legal safeguard, NOT a software bug. Agents must never ask engineering to "
                "bypass this window; any operational adjustment requires formal Compliance sign-off."
            ),
            tags=["compliance", "calling_window", "dialer", "7pm", "19:00", "COMP-001", "rbi", "trai"],
            source="Legal & Compliance Policy COMP-001 v2.1",
            authority=3,
            status="active",
            effective_date="2026-04-01",
            created_by="Ananya Sharma",
        )
        db.add(comp_active)
        db.flush()

        comp_old = KnowledgeItem(
            kind="compliance",
            title="COMP-001-OLD: 2024 Calling Window Policy (08:00 - 20:00 IST)",
            content=(
                "Legacy 2024 internal memo allowing calls until 20:00 IST. "
                "SUPERSEDED by COMP-001 (2026-04-01) which mandates 19:00 customer local time."
            ),
            tags=["compliance", "calling_window", "dialer", "20:00", "COMP-001", "legacy"],
            source="2024 Ops Memo",
            authority=2,
            status="outdated",
            superseded_by_id=comp_active.id,
            effective_date="2024-01-15",
            created_by="system",
        )

        biz_dash = KnowledgeItem(
            kind="business_rule",
            title="BIZ-001: Collection Dashboard Accounting & Timezone Rules",
            content=(
                "The Collection Dashboard ('Today's Collection') MUST match the nightly HDFC Escrow Bank MIS "
                "(`settlements` table). Business Rule BIZ-001: (1) Only payments with `status = 'SUCCESS'` count "
                "as collected — `PENDING` and `REVERSED` (bounced cheques, NACH returns, chargebacks) MUST be "
                "excluded just like `FAILED`. (2) Business day boundaries are evaluated in IST (UTC+05:30), NOT UTC "
                "(e.g. a payment at 2026-12-10T20:00:00Z is 2026-12-11 01:30 IST and belongs to 2026-12-11)."
            ),
            tags=["dashboard", "collection", "reconciliation", "settlements", "ist", "reversed", "pending", "BIZ-001"],
            source="Finance Reconciliation Spec BIZ-001",
            authority=3,
            status="active",
            effective_date="2026-03-10",
            created_by="Vikram Mehta",
        )

        doc_arch = KnowledgeItem(
            kind="doc",
            title="DOC-001: CollectPro Platform Capabilities & Existing Modules",
            content=(
                "CollectPro (v2.7.1) modules: `collectpro/dashboard.py` (collection_summary), "
                "`collectpro/dialer.py` (can_call compliance check & next_leads queue), "
                "`collectpro/whatsapp.py` (normalize_phone & send_payment_reminder), "
                "`collectpro/reports.py` (export_collections_csv gated to `reports.export_enabled_roles`, "
                "plus `agent_productivity` reporting attempts, connect_rate, ptp, avg_talk_sec, blocked_attempts). "
                "Existing agent productivity telemetry already exists in `call_attempts` and `/agents/productivity`."
            ),
            tags=["collectpro", "architecture", "productivity", "dialer", "whatsapp", "reports", "export"],
            source="CollectPro Engineering Docs",
            authority=2,
            status="active",
            effective_date="2026-11-01",
            created_by="Arjun Iyer",
        )

        runbook_wa = KnowledgeItem(
            kind="runbook",
            title="RUN-001: WhatsApp Delivery Failures (Meta Cloud API Error Codes)",
            content=(
                "Meta Cloud API error reference: "
                "Code 132015 = Template PAUSED due to LOW quality rating in Meta Business Manager (requires switching "
                "`whatsapp.template` config or getting Meta approval — ops/config change). "
                "Code 131026 = Undeliverable / invalid recipient phone format (India E.164 requires 12 digits `91` + "
                "10-digit mobile without trunk `0`; check `whatsapp.normalize_phone` for leading `0`)."
            ),
            tags=["whatsapp", "meta", "132015", "131026", "phone", "template", "paused"],
            source="Messaging On-Call Runbook",
            authority=2,
            status="active",
            effective_date="2026-10-15",
            created_by="Arjun Iyer",
        )

        prd_hist = KnowledgeItem(
            kind="prd",
            title="PRD-HIST-001: Automated Nightly Escrow Reconciliation Alerting",
            content=(
                "Implemented nightly `recon` job comparing `collection_summary` against `settlements.bank_settled_amount` "
                "and emitting `RECON_MISMATCH` warnings to `app.log` whenever `abs(diff) > 0.50`."
            ),
            tags=["recon", "reconciliation", "settlements", "prd", "dashboard"],
            source="Historical PRD #14",
            authority=2,
            status="active",
            effective_date="2026-08-20",
            created_by="Rohan Verma",
        )

        bug_hist = KnowledgeItem(
            kind="resolved_bug",
            title="BUG-HIST-001: Cheque & NACH reversals previously inflated Q3 collection totals",
            content=(
                "Symptom: Finance reported dashboard totals higher than bank MIS. "
                "Root cause: Aggregation excluded FAILED but included REVERSED entries. "
                "Resolution: Filter strictly on status == 'SUCCESS' per BIZ-001."
            ),
            tags=["dashboard", "collection", "reversed", "cheque", "nach", "bug"],
            source="Post-mortem #88",
            authority=2,
            status="active",
            effective_date="2026-09-12",
            created_by="Arjun Iyer",
        )

        lesson = KnowledgeItem(
            kind="lesson",
            title="LESSON-001: Always check COMP-001 & config/settings.json before treating calling blocks as a bug",
            content=(
                "Ops agents frequently report 'cannot call customers after 7 PM' as a dialer bug. Always inspect "
                "`config/settings.json` (`calling_window`), `app.log` (`CALL_BLOCKED policy=COMP-001`), and COMP-001 "
                "first — this is intentional regulatory compliance (`config_operational`), not a bug."
            ),
            tags=["dialer", "7pm", "calling_window", "compliance", "classification", "lesson"],
            source="Human Classification Correction",
            authority=2,
            status="active",
            effective_date="2026-11-18",
            created_by="Rohan Verma",
        )

        data_pol = KnowledgeItem(
            kind="business_rule",
            title="DATA-004: Role-Based Data Export & PII Access Policy",
            content=(
                "Bulk CSV exports of payment and customer records are restricted to roles in "
                "`reports.export_enabled_roles` (`admin`, `finance`) and capped at 31 days per export. "
                "Expanding exports to Team Leads requires PM/Security review and a formal config/feature request."
            ),
            tags=["reports", "export", "csv", "rbac", "pii", "role", "finance"],
            source="InfoSec Policy DATA-004",
            authority=3,
            status="active",
            effective_date="2026-05-01",
            created_by="Ananya Sharma",
        )

        db.add_all([comp_old, biz_dash, doc_arch, runbook_wa, prd_hist, bug_hist, lesson, data_pol])
        db.flush()

    # 3. Historical Cases ---------------------------------------------------
    if db.query(Case).count() == 0:
        priya = users_by_email["priya@collectpro.io"]
        eng = users_by_email["dev@collectpro.io"]

        c1 = Case(
            title="Q3 collection report included bounced cheques",
            requester_id=priya.id,
            status="resolved",
            category="bug",
            category_confidence=0.95,
            category_rationale="Aggregation failed to filter REVERSED cheque settlements.",
            priority="high",
            summary="Resolved Q3 reporting discrepancy where bounced cheques were included in daily totals.",
            resolution="Updated Q3 batch export query to include only SUCCESS payments.",
            awaiting="none",
        )
        db.add(c1)
        db.flush()
        db.add(
            Message(
                case_id=c1.id,
                author_type="user",
                author_id=priya.id,
                author_name=priya.name,
                content="Our Q3 monthly sheet included bounced cheques in the total.",
            )
        )
        db.add(
            Message(
                case_id=c1.id,
                author_type="ai",
                author_name="ResolveAI",
                content="Identified and resolved: bounced cheques (status REVERSED) are now excluded per BIZ-001.",
            )
        )
        db.add(
            ClassificationHistory(
                case_id=c1.id,
                category="bug",
                confidence=0.95,
                rationale="Confirmed aggregation discrepancy against BIZ-001.",
                evidence=["BIZ-001"],
                decided_by="ai",
            )
        )

        c2 = Case(
            title="Auto-dialer next_leads queue takes 4-6s to load",
            requester_id=priya.id,
            status="in_progress",
            category="bug",
            category_confidence=0.9,
            category_rationale="SLOW_OPERATION logs show N+1 queries inside dialer.next_leads.",
            priority="medium",
            summary="Dialer lead queue triggers 2N+1 SQLite queries per fetch (~5 seconds).",
            facts={"affected_component": {"value": "collectpro/dialer.py::next_leads", "source": "logs"}},
            awaiting="engineer",
        )
        db.add(c2)
        db.flush()
        db.add(
            Message(
                case_id=c2.id,
                author_type="user",
                author_id=priya.id,
                author_name=priya.name,
                content="The dialer lead queue is very slow every morning when agents start calling.",
            )
        )
        db.add(
            Message(
                case_id=c2.id,
                author_type="ai",
                author_name="ResolveAI",
                content="Confirmed in app.log (`SLOW_OPERATION op=next_leads queries=161`). Created engineering ticket to replace N+1 loop with a single SQL JOIN.",
            )
        )
        db.add(
            Ticket(
                case_id=c2.id,
                title="Optimize dialer.next_leads N+1 SQL query",
                description="Replace per-loan customer and call_attempts queries with a single aggregated JOIN.",
                type="bug_fix",
                status="in_progress",
                priority="medium",
                assignee_id=eng.id,
                assignee_role="engineer",
                acceptance_criteria=["Single SQL query in next_leads", "Latency < 100ms in logs"],
            )
        )
        db.flush()
