# ResolveAI Architecture

## 1. System Overview
ResolveAI is an autonomous product and engineering agent platform built on **FastAPI + SQLAlchemy (SQLite/PostgreSQL)**, **Google Gemini** (via a thin provider-swappable `BaseLLM` gateway), and a **React + TypeScript** workspace UI.

```
+-----------------------+       HTTPS / JWT        +------------------------------------+
|  React + Vite UI      | <----------------------> |  FastAPI Backend                   |
|  - Case Chat & Trace  |                          |  - Auth & RBAC (5 roles)           |
|  - PRD & Conflict UI  |                          |  - Agent Orchestrator (ReAct loop) |
|  - PR Diff Reviewer   |                          |  - Guarded Tool Registry (21 tools)|
|  - Observability/Eval |                          |  - BM25 Knowledge & Case Memory    |
+-----------------------+                          |  - Proactive Follow-up Scheduler   |
                                                   +--------+-----------------+---------+
                                                            |                 |
                                                            v                 v
                                                   +--------------+  +------------------+
                                                   | SQLite / PG  |  | CollectPro       |
                                                   | State & Audit|  | Isolated Sandbox |
                                                   +--------------+  +------------------+
```

## 2. Dynamic Agent Loop vs. Hardcoded Workflows
Instead of a rigid state-machine script, `app/agent/orchestrator.py` runs a bounded **ReAct tool-calling loop** (`agent_max_steps_per_turn = 18`):
1. Every step builds live context (`build_case_context`) containing persistent case memory (`facts`, `open_questions`), `investigation` hypotheses, PRD state, `RequirementDecision` ledger, open `Conflict`s, `Ticket`s, `PullRequest`s, and relevant `KnowledgeItem` lessons.
2. `available_tools(ctx)` filters the tool declarations dynamically based on `case.category` and `autofix_enabled` (least privilege & lower token overhead).
3. Gemini tool calls are executed through `tools.execute(ctx, name, args)`, with every call and latency persisted in `tool_calls`. Identical failing calls in the same turn are blocked to break retry loops.
4. Raw Gemini `parts` (including thought signatures) are echoed back verbatim to support Gemini 2.5 thinking models.

## 3. Hard Guardrails (Code-Enforced, Not Prompt-Only)
- **Lifecycle Guards (`agent/state.py` & `tools.py`)**: AI cannot mark a case `resolved` unless the original requester confirms in `pending_validation`. Classification changes require `change_reason`.
- **Immutable Agreed Decisions (`record_decision`)**: Marking a requirement `agreed` requires a verbatim `confirmation_quote` from a human message. Any subsequent contradicting proposal creates an explicit `Conflict` row and notifies PM + stakeholders instead of overwriting.
- **PRD Approval & Ticketing Gate**: `request_prd_approval` rejects incomplete PRDs or open conflicts; `create_engineering_tickets` requires `prd.status == "approved"`.
- **Autonomous Fix Safety (`sandbox_ops.py`)**:
  - Production DB is opened `?mode=ro` and screened for single `SELECT`/`WITH` statements only.
  - Edits happen exclusively in `data/workspaces/case_<id>`. `config/` is write-protected.
  - Patches are screened for dangerous imports (`subprocess`, `socket`, `eval`, etc.).
  - `create_pull_request` enforces a failing-then-passing reproduction test (`tests/test_ai_*.py`) and a green full `pytest` run after the final edit. AI can never merge; only an `engineer` or `admin` can merge via `POST /api/cases/{id}/prs/{pr_id}/review`.

## 4. Failure Handling, Observability & Cost Control
- **LLM Gateway (`app/llm.py`)**: Exponential backoff + jitter retries on `429/5xx`, automatic fallback from `gemini-2.5-flash` to `gemini-2.5-flash-lite`, per-case USD budget cap (`$0.75`), and per-call `LLMCall` telemetry.
- **Crash Recovery**: `recover_interrupted_runs()` marks orphaned `running` runs as `interrupted` on startup; per-case `threading.Lock` serializes concurrent events.
- **Fault Injection**: Admin toggles in `/api/settings` inject LLM outages, tool failures, or test-runner crashes to verify graceful degradation and recovery.
