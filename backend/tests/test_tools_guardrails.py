from app.agent import tools
from app.db import session_scope
from app.models import Case, Conflict, Message, PRD, PullRequest, RequirementDecision, User


def test_classification_requires_change_reason_and_conflict_preserves_agreed(client):
    with session_scope() as db:
        vikram = db.query(User).filter_by(email="vikram@collectpro.io").first()
        ananya = db.query(User).filter_by(email="ananya@collectpro.io").first()
        case = Case(title="Export reports", requester_id=vikram.id, status="gathering")
        db.add(case)
        db.flush()
        db.add(Message(case_id=case.id, author_type="user", author_id=vikram.id,
                       author_name=vikram.name, content="Yes, I confirm CSV only with masked phone numbers."))
        db.add(Message(case_id=case.id, author_type="user", author_id=ananya.id,
                       author_name=ananya.name, content="We need unmasked phone numbers in Excel XLSX."))
        db.flush()

        ctx = tools.ToolContext(db=db, case=case)

        # Classification change without reason fails
        ok, _ = tools.execute(ctx, "classify_request", {"category": "bug", "confidence": 0.8, "rationale": "init"})
        assert ok
        ok, err = tools.execute(ctx, "classify_request", {"category": "enhancement", "confidence": 0.9, "rationale": "rev"})
        assert not ok and "change_reason" in err["error"]

        ok, _ = tools.execute(ctx, "classify_request", {
            "category": "enhancement", "confidence": 0.9, "rationale": "rev",
            "change_reason": "Enhances existing export capability",
        })
        assert ok

        # Agreed decision requires exact confirmation quote
        ok, err = tools.execute(ctx, "record_decision", {
            "key": "export_format", "statement": "CSV only with masked phone numbers",
            "stakeholder_name": vikram.name, "status": "agreed", "confirmation_quote": "not in chat",
        })
        assert not ok

        ok, _ = tools.execute(ctx, "record_decision", {
            "key": "export_format", "statement": "CSV only with masked phone numbers",
            "stakeholder_name": vikram.name, "status": "agreed",
            "confirmation_quote": "Yes, I confirm CSV only with masked phone numbers.",
        })
        assert ok

        # Conflicting proposal does NOT overwrite agreed decision; creates Conflict
        ok, res = tools.execute(ctx, "record_decision", {
            "key": "export_format", "statement": "Unmasked phone numbers in Excel XLSX",
            "stakeholder_name": ananya.name, "status": "proposed",
        })
        assert ok and res["ok"] is False and res["result"] == "CONFLICT"
        assert db.query(Conflict).filter_by(case_id=case.id, status="open").count() == 1
        agreed = db.query(RequirementDecision).filter_by(case_id=case.id, key="export_format", status="agreed").one()
        assert "CSV only" in agreed.statement

        # Cannot request PRD approval while conflict is open
        tools.execute(ctx, "update_prd", {
            "change_note": "draft", "problem_statement": "p", "affected_users": ["ops"],
            "requirements": [{"id": "R1", "statement": "CSV only with masked phone numbers", "decision_key": "export_format"}],
            "acceptance_criteria": ["masked"], "success_metrics": [{"metric": "m", "target": "t"}],
        })
        ok, err = tools.execute(ctx, "request_prd_approval", {"message": "please approve"})
        assert not ok and "unresolved conflict" in err["error"].lower()


def test_pr_gates_and_resolved_guard(client):
    with session_scope() as db:
        priya = db.query(User).filter_by(email="priya@collectpro.io").first()
        case = Case(title="Bug case", requester_id=priya.id, status="investigating", category="bug")
        db.add(case)
        db.flush()
        ctx = tools.ToolContext(db=db, case=case)

        # Cannot resolve before requester confirms in pending_validation
        ok, err = tools.execute(ctx, "set_status", {"status": "resolved", "reason": "done"})
        assert not ok

        # Cannot open PR with no changes
        ok, err = tools.execute(ctx, "create_pull_request", {
            "title": "t", "summary": "s", "root_cause": "rc",
        })
        assert not ok
        assert db.query(PullRequest).filter_by(case_id=case.id).count() == 0
