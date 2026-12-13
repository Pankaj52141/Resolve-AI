from app.llm import LLMResponse, ScriptedLLM, set_llm
from tests.conftest import login_headers


def test_bug_fix_pr_merge_validation_and_reopen_e2e(client):
    priya_h = login_headers(client, "priya@collectpro.io")
    eng_h = login_headers(client, "dev@collectpro.io")

    # Scripted AI: reproduces dashboard bug, writes failing test, fixes dashboard.py, runs full tests, opens PR
    step = {"i": 0}

    def bug_script(contents, tools, purpose):
        i = step["i"]
        step["i"] += 1
        seq = [
            [{"name": "classify_request", "args": {"category": "bug", "confidence": 0.95, "rationale": "Dashboard counts REVERSED and uses UTC"}}],
            [{"name": "write_test", "args": {"name": "dash_fix", "content": (
                "from collectpro.dashboard import collection_summary\n"
                "def test_only_success(conn):\n"
                "    conn.execute(\"INSERT INTO payments (loan_id,amount,status,mode,paid_at) VALUES (1,100,'REVERSED','UPI','2026-12-10T08:00:00Z')\")\n"
                "    assert collection_summary(conn, '2026-12-10')['total_collected'] == 0\n"
            )}}],
            [{"name": "run_tests", "args": {"target": "tests/test_ai_dash_fix.py"}}],
            [{"name": "propose_fix", "args": {
                "file_path": "collectpro/dashboard.py",
                "old_text": "        if row[\"status\"] == \"FAILED\":\n            continue",
                "new_text": "        if row[\"status\"] != \"SUCCESS\":\n            continue",
                "hypothesis": "Only SUCCESS payments should count as collected",
            }}],
            [{"name": "run_tests", "args": {}}],
            [{"name": "create_pull_request", "args": {
                "title": "Count only SUCCESS payments in collection_summary",
                "summary": "Filters strictly on status == SUCCESS.",
                "root_cause": "dashboard.py excluded only FAILED.",
            }}],
        ]
        if i < len(seq):
            return LLMResponse(function_calls=seq[i])
        return LLMResponse(text="Opened PR for engineer review.")

    set_llm(ScriptedLLM(bug_script))
    r = client.post("/api/cases", json={
        "title": "Dashboard mismatch",
        "message": "Collection dashboard counts bounced cheques on 2026-12-10.",
        "sync": True,
    }, headers=priya_h)
    assert r.status_code == 200
    cid = r.json()["case"]["id"]
    detail = client.get(f"/api/cases/{cid}", headers=priya_h).json()
    assert detail["case"]["status"] == "fix_in_review"
    assert len(detail["pull_requests"]) == 1
    pr_id = detail["pull_requests"][0]["id"]

    # Engineer merges PR -> triggers event:pr_merged -> moves to pending_validation
    set_llm(ScriptedLLM(lambda c, t, p: LLMResponse(text="Merged! Please check Dec 10 totals now.")))
    mr = client.post(f"/api/cases/{cid}/prs/{pr_id}/review?sync=true",
                     json={"action": "merge", "comment": "LGTM"}, headers=eng_h)
    assert mr.status_code == 200
    detail2 = client.get(f"/api/cases/{cid}", headers=priya_h).json()
    assert detail2["case"]["status"] == "pending_validation"

    # Requester rejects validation -> reopens case
    set_llm(ScriptedLLM(lambda c, t, p: LLMResponse(text="Reopened: investigating IST boundary next.")))
    vr = client.post(f"/api/cases/{cid}/validate?sync=true",
                     json={"solved": False, "comment": "Late evening payments still look off."}, headers=priya_h)
    assert vr.status_code == 200
    detail3 = client.get(f"/api/cases/{cid}", headers=priya_h).json()
    assert detail3["case"]["reopen_count"] == 1
    assert detail3["case"]["status"] == "investigating"


def test_fault_injection_recovery_and_feedback_lesson(client):
    priya_h = login_headers(client, "priya@collectpro.io")
    admin_h = login_headers(client, "admin@collectpro.io")

    # Faulty LLM raises -> orchestrator persists error message & marks run failed
    def broken_llm(contents, tools, purpose):
        raise RuntimeError("Simulated 503 outage")

    set_llm(ScriptedLLM(broken_llm))
    r = client.post("/api/cases", json={"message": "WhatsApp failed", "sync": True}, headers=priya_h)
    assert r.status_code == 200
    cid = r.json()["case"]["id"]
    detail = client.get(f"/api/cases/{cid}", headers=priya_h).json()
    assert detail["agent_runs"][0]["status"] == "failed"

    # Retry succeeds once LLM recovers
    set_llm(ScriptedLLM(lambda c, t, p: LLMResponse(text="Recovered and checking WhatsApp logs.")))
    rr = client.post(f"/api/cases/{cid}/retry?sync=true", headers=priya_h)
    assert rr.status_code == 200
    detail2 = client.get(f"/api/cases/{cid}", headers=priya_h).json()
    assert detail2["agent_runs"][0]["status"] == "completed"

    # Negative feedback with correction creates a KnowledgeItem lesson
    fb = client.post(f"/api/cases/{cid}/feedback", json={
        "target": "response", "rating": -1,
        "correction": "Always check whatsapp_templates table before blaming normalize_phone.",
    }, headers=admin_h)
    assert fb.status_code == 200
    assert fb.json()["lesson_id"] is not None


def test_followup_sweep_nudges_blocked_tickets(client):
    pm_h = login_headers(client, "rohan@collectpro.io")
    eng_h = login_headers(client, "dev@collectpro.io")

    tickets = client.get("/api/tickets", headers=eng_h).json()["tickets"]
    tid = tickets[0]["id"]
    set_llm(ScriptedLLM(lambda c, t, p: LLMResponse(text="Noted ticket blocker.")))
    client.patch(f"/api/tickets/{tid}?sync=true",
                 json={"status": "blocked", "blocker_note": "Waiting on DBA index approval"}, headers=eng_h)

    res = client.post("/api/followups/run", json={"force": True}, headers=pm_h)
    assert res.status_code == 200
    assert res.json()["counts"]["blocked_tickets_escalated"] >= 1
