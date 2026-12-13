# Architecture & Engineering Decision Log

This log records the key architectural approaches considered, rejected, and implemented, along with trade-offs and reasoning.

## D1. Direct Gemini REST Gateway (`httpx`) vs. Heavy Agent Frameworks (LangGraph / CrewAI)
- **Considered**: LangGraph multi-agent graph or CrewAI.
- **Rejected**: Heavy frameworks hide prompt construction, message turn alternation, thought-signature preservation, and error handling behind opaque abstractions, making live workflow modification harder during evaluation.
- **Implemented**: A single ~250-line ReAct orchestrator (`app/agent/orchestrator.py`) + declarative tool registry (`app/agent/tools.py`) + direct Gemini `generateContent` HTTP gateway (`app/llm.py`).
- **Trade-off**: Full transparency, deterministic `ScriptedLLM` testing, zero framework lock-in, and trivial provider swapping.

## D2. Code-Enforced Guardrails vs. Prompt-Only Instructions
- **Considered**: Relying solely on `SYSTEM_PROMPT` to keep the AI from overwriting agreed decisions, skipping tests, or resolving unconfirmed bugs.
- **Rejected**: LLMs eventually violate soft prompt instructions under ambiguous or adversarial multi-turn pressure.
- **Implemented**: Every critical invariant is enforced in Python tool handlers (`record_decision`, `create_pull_request`, `request_prd_approval`, `set_status`, `sandbox_ops.query_db`, `sandbox_ops.apply_edit`), returning actionable `ToolError` feedback so the agent self-corrects.

## D3. In-Process BM25 Lexical Retrieval vs. Vector Database (pgvector / Chroma)
- **Considered**: External vector DB + embedding API calls on every KB write and search.
- **Rejected**: Adds external infrastructure dependencies, embedding latency, and opaque similarity scores for an organisation KB of <1,000 items where exact policy IDs (`COMP-001`, `BIZ-001`, `132015`) matter strongly.
- **Implemented**: Zero-dependency BM25 scorer (`app/knowledge.py`) with title weighting, simple stemming, authority/status metadata, and automatic contradiction flagging (`possible_conflict_with`).
- **Trade-off**: Fast, free, deterministic, and explainable; narrow `search_knowledge()` interface allows swapping in hybrid pgvector later without touching the agent.

## D4. Per-Case Workspace Copies vs. Live Repo Branching / Containers
- **Considered**: Running `git worktree` or spawning Docker containers per bug fix attempt.
- **Rejected**: Spawning Docker-in-Docker inside standard PaaS free tiers (Render) is restricted or slow.
- **Implemented**: Per-case isolated workspace copies under `data/workspaces/case_<id>` with static patch screening, `config/` protection, and subprocess test timeouts, while keeping `sandbox/` pristine until a human engineer clicks **Approve & Merge** (plus optional real GitHub PR creation via REST API).

## D5. Requirement Decision Ledger for Conflict Handling (Scenario 4)
- **Considered**: Storing requirements solely inside a mutable PRD JSON blob.
- **Rejected**: A single JSON document allows the LLM to silently overwrite an earlier stakeholder's requirement when a second stakeholder disagrees.
- **Implemented**: Normalized `RequirementDecision` table (`proposed | agreed | conflict | superseded`) paired with `Conflict` rows. Agreed decisions require an exact confirmation quote and cannot be edited by `update_prd`; contradicting proposals automatically emit a `Conflict` and notify PMs.

## D6. Dual-Mode AI Evaluation Framework (Deterministic + Live Gemini)
- **Considered**: Evaluating only manually or only with live API calls (which break CI without secrets).
- **Implemented**: `backend/evals/runner.py` runs 8 scenarios in `deterministic` mode (zero API cost, tests real DB/tools/sandbox/guardrails in ~3s) AND `live` mode (real Gemini + simulated user persona + LLM-as-a-judge rubric scoring + latency/cost tracking).
