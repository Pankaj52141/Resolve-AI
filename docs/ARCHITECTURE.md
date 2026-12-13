# ResolveAI Architecture

## 1. System Overview
ResolveAI is an autonomous product and engineering agent platform built on **FastAPI + SQLAlchemy (SQLite/PostgreSQL)**, **Google Gemini** (via a thin provider-swappable `BaseLLM` gateway), and a **React + TypeScript** workspace UI.

```mermaid
flowchart TB
    subgraph Client["Client Layer (Vercel - React 18 + TypeScript)"]
        UI["Workspace UI: Case Chat, Tool Trace, PR Diff, PRD & Conflicts, Evals"]
    end

    subgraph API["FastAPI Backend & Governance Layer (Render)"]
        Auth["JWT Auth & 5-Role RBAC (requester, stakeholder, pm, engineer, admin)"]
        Routes["REST API: /cases, /tickets, /knowledge, /observability, /evals, /sandbox"]
        Followup["Proactive Follow-Up Scheduler (stale approvals, blocked tickets, open PRs)"]
    end

    subgraph Agent["Guarded Autonomous Agent Core"]
        Orch["ReAct Orchestrator (per-case lock, max 18 steps, $0.75 budget cap)"]
        LLM["Gemini Gateway (gemini-3.5-flash + fallback gemini-3.5-flash-lite + retries)"]
        Tools["21 Guarded Tools (lifecycle guards, conflict ledger, PR test gates)"]
    end

    subgraph Storage["Persistence, Memory & Isolated Sandbox"]
        DB["SQLite / PostgreSQL (Cases, PRDs, Decisions, Conflicts, Audit, LLMCalls)"]
        KB["BM25 Organisational Memory (COMP-001, BIZ-001, runbooks, feedback lessons)"]
        Sandbox["CollectPro Sandbox (read-only DB/logs + isolated case_N workspaces)"]
    end

    UI -->|"HTTPS + Bearer JWT"| Auth
    Auth --> Routes
    Routes --> Orch
    Followup --> DB
    Orch --> LLM
    Orch --> Tools
    Tools --> DB
    Tools --> KB
    Tools --> Sandbox
```

## 2. Dynamic Agent Loop vs. Hardcoded Workflows
Instead of a rigid state-machine script, `app/agent/orchestrator.py` runs a bounded **ReAct tool-calling loop** (`agent_max_steps_per_turn = 18`):
1. Every step builds live context (`build_case_context`) containing persistent case memory (`facts`, `open_questions`), `investigation` hypotheses, PRD state, `RequirementDecision` ledger, open `Conflict`s, `Ticket`s, `PullRequest`s, and relevant `KnowledgeItem` lessons.
2. `available_tools(ctx)` filters the tool declarations dynamically based on `case.category` and `autofix_enabled` (least privilege & lower token overhead).
3. Gemini tool calls are executed through `tools.execute(ctx, name, args)`, with every call and latency persisted in `tool_calls`. Identical failing calls in the same turn are blocked to break retry loops.
4. Raw Gemini `parts` (including thought signatures) are echoed back verbatim to support thinking models.

```mermaid
flowchart LR
    Req["Plain-Language Problem"] --> Gather["Gather Facts & Search KB / Similar Cases"]
    Gather --> Class["Dynamic Classification (with evidence & rationale)"]

    Class -->|"Bug"| BugInv["Reproduce via Logs, Read-Only SQL & API"]
    BugInv --> ReproTest["Write Failing Repro Test & Patch in Isolated Workspace"]
    ReproTest -->|"All Tests Pass"| PR["Open PR for Human Review"]
    ReproTest -->|"Budget Exhausted or Non-Code Cause"| Esc["Escalate with Full Report & Ticket"]
    PR -->|"Engineer Approves & Merges"| Val["Requester Validates Resolution"]

    Class -->|"Feature / Enhancement"| PM["PM Discovery, Alternatives & Versioned PRD"]
    PM --> Ledger["Quote-Verified Decision Ledger"]
    Ledger -->|"Contradiction"| Conflict["Flag Conflict (Never Overwrite Agreed)"]
    Conflict -->|"PM Resolves"| Approve["Stakeholder Approval Gate"]
    Ledger -->|"No Conflicts"| Approve
    Approve -->|"Approved"| Tickets["Create Dependent Engineering Tickets"]
    Tickets --> Val

    Class -->|"Config / Compliance / Duplicate"| Comp["Cite Active Policy (COMP-001) or Link Existing Case"]
    Comp --> Val

    Val -->|"Confirmed"| Done["Resolved + Save Lesson to KB"]
    Val -->|"Not Solved"| Reopen["Reopen Case & Re-investigate"]
```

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
- **LLM Gateway (`app/llm.py`)**: Exponential backoff + jitter retries on `429/5xx`, automatic fallback from `gemini-3.5-flash` to `gemini-3.5-flash-lite`, per-case USD budget cap (`$0.75`), and per-call `LLMCall` telemetry.
- **Crash Recovery**: `recover_interrupted_runs()` marks orphaned `running` runs as `interrupted` on startup; per-case `threading.Lock` serializes concurrent events.
- **Fault Injection**: Admin toggles in `/api/settings` inject LLM outages, tool failures, or test-runner crashes to verify graceful degradation and recovery.
