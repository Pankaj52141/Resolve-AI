# Setup, Deployment & Demonstration Guide

## 1. Local Development Setup

### Prerequisites
- Python 3.12+
- Node.js 20+ (`npm.cmd` on Windows PowerShell if execution policy restricts `npm.ps1`)
- A Google Gemini API key from [Google AI Studio](https://aistudio.google.com/) (free tier works with `gemini-2.5-flash`)

### Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
# Edit .env and set GEMINI_API_KEY=<your-key> (optional for tests/deterministic evals)
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### Frontend Setup
```powershell
cd frontend
npm.cmd install
copy .env.example .env
npm.cmd run dev
```
Open `http://localhost:5173`. Click any quick demo persona button (e.g., `Priya Nair (requester)`) to sign in immediately.

### Running Tests & Evaluations
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m pytest -c sandbox\pytest.ini sandbox\tests -q
.\.venv\Scripts\python.exe -m evals.runner --mode deterministic
# With GEMINI_API_KEY configured:
.\.venv\Scripts\python.exe -m evals.runner --mode live
```

---

## 2. Production Deployment (Render Backend + Vercel Frontend)

### Backend on Render (`render.yaml` included)
1. Push this repository to GitHub.
2. In [Render](https://render.com), click **New + -> Blueprint** (or **Web Service** using `backend/Dockerfile` or `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
3. Create a free Render PostgreSQL database and link `DATABASE_URL`.
4. Set environment variables on Render:
   - `GEMINI_API_KEY`: your Gemini API key
   - `JWT_SECRET`: random 32+ char string
   - `ALLOWED_ORIGINS`: `https://<your-vercel-app>.vercel.app,http://localhost:5173`
   - `SEED_DEMO_DATA`: `true` (for evaluator demo access)

### Frontend on Vercel
1. Import the repo in [Vercel](https://vercel.com) with **Root Directory** = `frontend`.
2. Framework preset: **Vite** (`npm run build`, output `dist`). `frontend/vercel.json` handles SPA routing.
3. Add environment variable:
   - `VITE_API_URL`: `https://<your-render-service>.onrender.com`
4. Deploy and verify login + scenario launch.

---

## 3. Short Demonstration Video Script (3–4 Minutes)
1. **0:00–0:30 — Overview & Persona RBAC**: Show `Cases & Inbox`, `CollectPro` sandbox status (`310,800` vs HDFC `settlements`), and persona switcher.
2. **0:30–1:20 — Scenario 1 (Ambiguous Bug -> Autonomous Fix & PR)**: Launch Scenario 1, show AI asking clarifying question, reply with Dec 10, inspect Tool Calls trace (`search_logs`, `query_database`, `write_test`, `propose_fix`, `run_tests`, `create_pull_request`), switch to Engineer (`Arjun Iyer`), review unified diff, click **Approve & Merge**, switch back to Priya, and confirm resolution.
3. **1:20–2:00 — Scenario 3 (Compliance Reclassification)**: Launch 7 PM calling block; show AI citing `COMP-001` (not `COMP-001-OLD`) and classifying as `config_operational`.
4. **2:00–2:50 — Scenario 2 & Scenario 4 (PM Discovery, PRD & Conflict Ledger)**: Launch Scenario 2 / 4, show PRD versioning, confirm CSV masked PII as Vikram, switch to Ananya to request unmasked XLSX, show Conflict raised without overwriting, switch to PM (`Rohan`) to resolve & approve.
5. **2:50–3:30 — Scenario 5, Fault Injection, Observability & Evals**: Show Sandbox fault toggle (`Test Runner Crash`), retry/recovery, Observability KPIs + Follow-up Sweep, and run `AI Evaluations`.
