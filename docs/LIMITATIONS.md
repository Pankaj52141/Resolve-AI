# Known Limitations & Unresolved Problems

In the spirit of transparent engineering, the following limitations exist in the current implementation:

1. **Workspace Isolation Is Process-Level, Not OS-Container Sandboxed**
   - `sandbox_ops.py` isolates file edits into `data/workspaces/case_<id>`, enforces read-only SQLite connections, blocks `config/` writes, and screens Python patches with regexes (`subprocess`, `socket`, `eval`, etc.). However, `pytest` still executes in a local Python subprocess on the host rather than inside an unprivileged gVisor/Docker container. A motivated adversarial bypass of regex screening could still execute Python inside the test process.
2. **In-Process BM25 Retrieval Lacks Semantic Synonym Understanding**
   - `app/knowledge.py` performs fast lexical BM25 matching with lightweight suffix stemming. Queries that share zero keywords with a knowledge entry (e.g., "WhatsApp" vs. "instant messaging" without overlapping tokens) will not match unless tagged. Adding hybrid dense embeddings is the clear next step.
3. **Single-Process ThreadPoolExecutor & In-Memory Follow-up Scheduler**
   - Background agent runs use a `ThreadPoolExecutor(max_workers=4)` and the follow-up sweep uses a daemon `threading.Thread` inside the FastAPI process. On multi-worker Gunicorn/Uvicorn deployments (`--workers > 1`), per-case `threading.Lock` and the scheduler would not coordinate across OS processes without moving to Celery/RQ + Redis or Postgres advisory locks.
4. **Live Agent Quality Depends on `GEMINI_API_KEY`**
   - Without `GEMINI_API_KEY`, all platform workflows, RBAC, sandbox investigation APIs, deterministic tests, and the 8-case deterministic evaluation suite work fully, while live natural-language turns require a configured Gemini API key.
5. **No Real-Time WebSocket Streaming Yet**
   - The frontend polls active cases every 1.8s while `agent_running` is true rather than streaming token/tool events over SSE or WebSockets.
6. **GitHub PR Integration Is Optional & One-Commit-Per-File**
   - When `GITHUB_TOKEN` and `GITHUB_REPO` are set, `create_github_pr` uses GitHub's Contents API per changed file. If unconfigured, PRs are managed cleanly inside ResolveAI's built-in diff viewer and merged into the CollectPro sandbox upon engineer approval.
7. **Seed Demo Credentials**
   - Demo users share a default password (`DEMO_PASSWORD=demo123`) when `SEED_DEMO_DATA=true`. For real production use, set `SEED_DEMO_DATA=false` and configure strong `JWT_SECRET`.
