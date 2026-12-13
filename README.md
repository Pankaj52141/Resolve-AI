# ResolveAI — Autonomous AI Product & Engineering Agent

ResolveAI is an AI-native platform that takes ambiguous business, operations, and product requests in natural language, gathers context, classifies and re-classifies based on evidence, investigates a real sandbox application (`CollectPro`), authors PRs or versioned PRDs, detects stakeholder conflicts without overwriting agreed decisions, tracks follow-ups through closure, and continuously learns from feedback.

## Live Demo & Walkthrough Video

- **Watch Demo Video (Google Drive):** [ResolveAI Full Walkthrough (1080p Narrated)](https://drive.google.com/file/d/1KYfZ2GSln8c_NQUxThDyFRl4Jo1nPdBR/view?usp=sharing) — also available in-repo at [demo_walkthrough_final.mp4](demo_walkthrough_final.mp4) with [Voiceover Script](docs/DEMO_VOICEOVER_SCRIPT.md)
- **Live Frontend (Vercel):** https://frontend-lime-ten-40.vercel.app *(one-click demo personas, password `demo123`)*
- **Live Backend API (Render):** https://resolveai-backend-44ks.onrender.com/api/health *(free tier may take ~30s on cold start)*

## System Architecture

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

### Autonomous Resolution & Human-in-the-Loop Flow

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

## Implemented Capabilities (vs. Assignment Requirements)

| Area | What Is Implemented | Where |
|---|---|---|
| **Intelligent Requirement Gathering** | Dynamic ReAct context loop, persistent `facts` & `open_questions` (`update_case_memory`), anti-redundancy, challenges ambiguity | [orchestrator.py](backend/app/agent/orchestrator.py), [prompts.py](backend/app/agent/prompts.py) |
| **Intelligent Classification** | 6 categories (`bug`, `feature_request`, `enhancement`, `config_operational`, `duplicate`, `needs_more_info`), rationale + confidence, mandatory `change_reason` on revisions, human override | [tools.py](backend/app/agent/tools.py), [models.py](backend/app/models.py) |
| **Autonomous Bug Resolution** | Read-only logs, SQLite `mode=ro` DB, code search, live API reproduction, failing-then-passing pytest repro test (`write_test`, `run_tests`), isolated workspace fix (`propose_fix`), human-reviewed PR (`create_pull_request` + optional GitHub PR), rich escalation | [sandbox_ops.py](backend/app/sandbox_ops.py), [backend/sandbox/](backend/sandbox/README.md) |
| **Product Management & Conflicts** | Discovery + alternatives, versioned `PRD`/`PRDVersion`, quote-verified `RequirementDecision` ledger, automatic `Conflict` detection without silent overwrite, stakeholder approval gates, ticket breakdown with dependencies | [tools.py](backend/app/agent/tools.py), [cases.py](backend/app/routes/cases.py) |
| **Ownership & Follow-ups** | Background + manual follow-up sweeps (`followup.py`) for stale approvals, blocked/stale tickets, open PRs, open conflicts, and requester validation/reopen (`pending_validation` -> `resolved` or `reopen_count++`) | [followup.py](backend/app/followup.py), [cases.py](backend/app/routes/cases.py) |
| **Knowledge & Continuous Learning** | BM25 retrieval across docs, compliance (`COMP-001`), business rules (`BIZ-001`), runbooks, historical PRDs, resolved bugs, and feedback-derived `lesson`s; outdated/superseded flagging | [knowledge.py](backend/app/knowledge.py), [seed.py](backend/app/seed.py) |
| **RBAC, Observability & Failure Handling** | JWT auth + 5 roles (`requester`, `stakeholder`, `pm`, `engineer`, `admin`), per-case visibility, audit trail, LLM retry/fallback/budget guards, fault injection, crash recovery | [auth.py](backend/app/auth.py), [llm.py](backend/app/llm.py), [ops.py](backend/app/routes/ops.py) |
| **Evaluation Framework** | 8 benchmark cases covering all 5 mandatory scenarios + duplicates + outdated KB + config guardrails; deterministic CI runner and live Gemini + LLM-as-a-judge runner | [evals/runner.py](backend/evals/runner.py), [evals/cases.json](backend/evals/cases.json) |
| **Frontend Workspace** | React + Vite + TypeScript UI with Persona Switcher, 1-click Demo Scenarios, Live Tool Trace, Unified Diff PR Reviewer, Conflict Resolver, Observability & Eval Runner | [frontend/src/App.tsx](frontend/src/App.tsx) |

**Not Implemented (Documented in [docs/LIMITATIONS.md](docs/LIMITATIONS.md))**: OS-container sandboxing for `pytest`, vector embeddings, multi-process Redis task queue, and WebSocket token streaming.

## Quickstart
1. **Backend**: `cd backend && python -m venv .venv && .\.venv\Scripts\python.exe -m pip install -r requirements.txt` -> copy `.env.example` to `.env` (add `GEMINI_API_KEY` for live LLM turns) -> `.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000`
2. **Frontend**: `cd frontend && npm.cmd install && npm.cmd run dev` -> open `http://localhost:5173`.
3. **Verify**:
   - Backend tests: `cd backend && .\.venv\Scripts\python.exe -m pytest tests -q`
   - Sandbox tests: `cd backend && .\.venv\Scripts\python.exe -m pytest -c sandbox\pytest.ini sandbox\tests -q`
   - Deterministic evals: `cd backend && .\.venv\Scripts\python.exe -m evals.runner --mode deterministic`

## Documentation
- [Architecture](docs/ARCHITECTURE.md)
- [Decision Log](docs/DECISION_LOG.md)
- [Known Limitations](docs/LIMITATIONS.md)
- [Setup, Deploy & Video Script](docs/SETUP_AND_DEPLOY.md)
- [Narrated Demo Walkthrough (Google Drive)](https://drive.google.com/file/d/1KYfZ2GSln8c_NQUxThDyFRl4Jo1nPdBR/view?usp=sharing) | [In-Repo MP4](demo_walkthrough_final.mp4) | [Voiceover Script](docs/DEMO_VOICEOVER_SCRIPT.md)
- [CollectPro Sandbox Answer Key](backend/sandbox/README.md)
