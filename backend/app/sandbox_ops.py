"""Authorised integrations with the sandbox 'production' system (CollectPro).

Safety model
------------
* Logs, database and configuration of the running system are READ-ONLY.
  The DB is opened with SQLite `mode=ro` and only single SELECT statements pass.
* Code changes happen only in a per-case *workspace* (a copy of the repo). The
  baseline repo is never modified by the AI. Shipping requires a PR that a human
  engineer merges.
* Writable paths in a workspace: application code and tests. `config/` is
  production configuration and is protected: changing it is an ops change that
  requires human approval.
* Patches are screened for dangerous constructs before being written, and tests
  run in a subprocess with a timeout. (A real deployment should additionally run
  them in a container / gVisor with no network — see LIMITATIONS.md.)
"""
from __future__ import annotations

import base64
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx

from .config import get_settings

S = get_settings()
SANDBOX = Path(S.sandbox_dir)
DATA = Path(S.workspaces_dir).parent / "sandbox"
PROD_DB = DATA / "collectpro.db"
PROD_LOG = DATA / "app.log"
WORKSPACES = Path(S.workspaces_dir)

READABLE_DIRS = ("collectpro", "tests", "config")
WRITABLE_DIRS = ("collectpro", "tests")
PROTECTED_DIRS = ("config",)
DANGEROUS = [r"\bsubprocess\b", r"os\.system", r"\bsocket\b", r"shutil\.rmtree", r"\beval\(", r"\bexec\(",
             r"__import__", r"import\s+requests", r"\burllib\b", r"os\.remove", r"\bopen\([^)]*['\"]w"]


class SandboxError(Exception):
    pass


# ---------------------------------------------------------------- setup
def ensure_sandbox_data(force: bool = False) -> None:
    if PROD_DB.exists() and PROD_LOG.exists() and not force:
        return
    DATA.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "collectpro.seed", str(PROD_DB), str(PROD_LOG)],
                   cwd=SANDBOX, check=True, capture_output=True, timeout=120)


def workspace(case_id: int) -> Path:
    return WORKSPACES / f"case_{case_id}"


def ensure_workspace(case_id: int) -> Path:
    ws = workspace(case_id)
    sentinel = ws / ".ready"
    if not sentinel.exists():
        ws.mkdir(parents=True, exist_ok=True)
        for d in READABLE_DIRS:
            shutil.copytree(
                SANDBOX / d,
                ws / d,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                dirs_exist_ok=True,
            )
        shutil.copy2(SANDBOX / "pytest.ini", ws / "pytest.ini")
        sentinel.write_text("ok", encoding="utf-8")
    return ws


def reset_workspace(case_id: int) -> None:
    ws = workspace(case_id)
    if ws.exists():
        (ws / ".ready").unlink(missing_ok=True)
        for f in list(ws.rglob("test_ai_*.py")):
            f.unlink(missing_ok=True)
        shutil.rmtree(ws, ignore_errors=True)
    ensure_workspace(case_id)


def _root(case_id: int | None) -> Path:
    if case_id is not None and (workspace(case_id) / ".ready").exists():
        return workspace(case_id)
    return SANDBOX


def _safe_path(root: Path, rel: str, dirs: tuple[str, ...]) -> Path:
    rel = rel.replace("\\", "/").lstrip("/")
    p = (root / rel).resolve()
    if not str(p).startswith(str(root.resolve())):
        raise SandboxError("Path escapes the repository")
    top = Path(rel).parts[0] if Path(rel).parts else ""
    if top not in dirs:
        raise SandboxError(f"Access to '{rel}' is not permitted. Allowed: {', '.join(dirs)}")
    return p


# ---------------------------------------------------------------- code
def list_files(case_id: int | None = None) -> list[str]:
    root = _root(case_id)
    out = []
    for d in READABLE_DIRS:
        for p in sorted((root / d).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".json"):
                out.append(p.relative_to(root).as_posix())
    return out


def read_file(case_id: int | None, path: str, start: int = 1, end: int | None = None) -> str:
    p = _safe_path(_root(case_id), path, READABLE_DIRS)
    if not p.exists():
        raise SandboxError(f"File not found: {path}")
    lines = p.read_text(encoding="utf-8").splitlines()
    end = min(end or len(lines), len(lines))
    start = max(1, start)
    return "\n".join(f"{i:4d}| {lines[i - 1]}" for i in range(start, end + 1))


def search_code(case_id: int | None, pattern: str, max_hits: int = 40) -> list[str]:
    root = _root(case_id)
    try:
        rx = re.compile(pattern, re.IGNORECASE)
    except re.error:
        rx = re.compile(re.escape(pattern), re.IGNORECASE)
    hits = []
    for rel in list_files(case_id):
        for i, line in enumerate((root / rel).read_text(encoding="utf-8").splitlines(), 1):
            if rx.search(line):
                hits.append(f"{rel}:{i}: {line.strip()}")
                if len(hits) >= max_hits:
                    return hits
    return hits


def screen_patch(text: str) -> None:
    for pat in DANGEROUS:
        if re.search(pat, text):
            raise SandboxError(f"Patch rejected by safety screen (matched {pat!r}). "
                               "The AI may not introduce process, network or filesystem side-effects.")


def apply_edit(case_id: int, path: str, old: str, new: str) -> str:
    ws = ensure_workspace(case_id)
    rel = path.replace("\\", "/").lstrip("/")
    if Path(rel).parts and Path(rel).parts[0] in PROTECTED_DIRS:
        raise SandboxError("config/ is production configuration. Changing it is an operational change that "
                           "requires an approved change request by a human (use escalate or create_ticket).")
    p = _safe_path(ws, rel, WRITABLE_DIRS)
    screen_patch(new)
    if not p.exists():
        if old.strip():
            raise SandboxError(f"File not found: {path}")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(new, encoding="utf-8")
        return f"Created {rel}"
    src = p.read_text(encoding="utf-8")
    n = src.count(old) if old else 0
    if n == 0:
        raise SandboxError("old_text not found verbatim in file. Re-read the file and copy the exact text "
                           "(without line-number prefixes).")
    if n > 1:
        raise SandboxError(f"old_text occurs {n} times; include more surrounding lines to make it unique.")
    p.write_text(src.replace(old, new, 1), encoding="utf-8")
    return f"Edited {rel}"


def workspace_diff(case_id: int) -> tuple[str, dict[str, str]]:
    ws = workspace(case_id)
    if not (ws / ".ready").exists():
        return "", {}
    chunks, changed = [], {}
    for rel in list_files(case_id):
        new = (ws / rel).read_text(encoding="utf-8")
        base_p = SANDBOX / rel
        old = base_p.read_text(encoding="utf-8") if base_p.exists() else ""
        if old != new:
            changed[rel] = new
            chunks.extend(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                               fromfile=f"a/{rel}", tofile=f"b/{rel}"))
    return "".join(chunks), changed


# ---------------------------------------------------------------- tests
def run_tests(case_id: int, target: str | None = None, crash: bool = False) -> dict:
    ws = ensure_workspace(case_id)
    if crash:
        return {"passed": 0, "failed": 0, "errors": 0, "failed_tests": [], "infra_error": True,
                "output": "INFRA ERROR: test runner worker was killed (injected fault: OOM / node lost). "
                          "This is not a code failure; retry or escalate."}
    cmd = [sys.executable, "-m", "pytest", "-q", "-rfE", "--tb=short", "--no-header"]
    if target:
        _safe_path(ws, target.split("::")[0], ("tests",))
        cmd.append(target)
    env = {**os.environ, "COLLECTPRO_DB": str(ws / "unused.db"), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        proc = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=S.test_timeout_seconds, env=env)
    except subprocess.TimeoutExpired:
        return {"passed": 0, "failed": 0, "errors": 0, "failed_tests": [], "infra_error": True,
                "output": f"Test run exceeded {S.test_timeout_seconds}s timeout"}
    out = proc.stdout + proc.stderr
    def _n(word):
        m = re.search(rf"(\d+) {word}", out)
        return int(m.group(1)) if m else 0
    failed_tests = re.findall(r"^(?:FAILED|ERROR) (\S+)", out, re.MULTILINE)
    infra = proc.returncode not in (0, 1) and not failed_tests and _n("passed") == 0
    return {"passed": _n("passed"), "failed": _n("failed"), "errors": _n("error"),
            "failed_tests": failed_tests, "infra_error": infra, "output": out[-6000:],
            "exit_code": proc.returncode}


# ---------------------------------------------------------------- runtime (read-only)
def call_api(case_id: int | None, endpoint: str, params: dict) -> dict:
    ensure_sandbox_data()
    root = _root(case_id)
    env = {**os.environ, "COLLECTPRO_DB": str(PROD_DB), "COLLECTPRO_SETTINGS": str(SANDBOX / "config" / "settings.json")}
    proc = subprocess.run([sys.executable, "-m", "collectpro.api", endpoint, json.dumps(params)], cwd=root,
                          capture_output=True, text=True, timeout=60, env=env)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": "API_CALL_FAILED", "stderr": proc.stderr[-1500:]}


_SQL_OK = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
_SQL_BAD = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|replace|pragma|vacuum)\b", re.IGNORECASE)


def query_db(sql: str, max_rows: int = 50) -> dict:
    ensure_sandbox_data()
    sql = sql.strip().rstrip(";")
    if ";" in sql or not _SQL_OK.match(sql) or _SQL_BAD.search(sql):
        raise SandboxError("Only a single read-only SELECT statement is permitted.")
    conn = sqlite3.connect(f"file:{PROD_DB.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(sql)
        rows = cur.fetchmany(max_rows + 1)
        cols = [d[0] for d in cur.description or []]
        data = [dict(r) for r in rows[:max_rows]]
        return {"columns": cols, "rows": data, "truncated": len(rows) > max_rows}
    except sqlite3.Error as exc:
        raise SandboxError(f"SQL error: {exc}")
    finally:
        conn.close()


def describe_db() -> dict:
    ensure_sandbox_data()
    conn = sqlite3.connect(f"file:{PROD_DB.as_posix()}?mode=ro", uri=True)
    try:
        out = {}
        for (name, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"):
            cnt = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            out[name] = {"ddl": sql, "rows": cnt}
        return out
    finally:
        conn.close()


def search_logs(query: str = "", level: str | None = None, component: str | None = None,
                limit: int = 40) -> dict:
    ensure_sandbox_data()
    lines = PROD_LOG.read_text(encoding="utf-8").splitlines()
    terms = [t.lower() for t in query.split() if t]
    hits = []
    for ln in lines:
        low = ln.lower()
        if level and f" {level.upper()}" not in ln:
            continue
        if component and f"[{component.lower()}]" not in low:
            continue
        if terms and not all(t in low for t in terms):
            continue
        hits.append(ln)
    return {"total_matches": len(hits), "showing": min(limit, len(hits)),
            "lines": hits[-limit:], "log_span": f"{lines[0][:20]} .. {lines[-1][:20]}" if lines else ""}


def get_config(key: str | None = None) -> dict:
    cfg = json.loads((SANDBOX / "config" / "settings.json").read_text(encoding="utf-8"))
    if key:
        node = cfg
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return {"error": f"Unknown config key '{key}'", "top_level_keys": list(cfg)}
            node = node[part]
        return {key: node}
    return cfg


# ---------------------------------------------------------------- merge & GitHub
PRISTINE = DATA / "pristine"


def ensure_pristine() -> None:
    """Snapshot the original repo once so the demo can be reset after merges."""
    if PRISTINE.exists():
        return
    PRISTINE.mkdir(parents=True)
    for d in READABLE_DIRS:
        shutil.copytree(SANDBOX / d, PRISTINE / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def reset_sandbox() -> None:
    """Admin action: restore the baseline repo + data and drop all workspaces."""
    if PRISTINE.exists():
        for d in READABLE_DIRS:
            target = SANDBOX / d
            # Remove any AI-authored files or extra files before copying pristine back
            if target.exists():
                for extra in list(target.rglob("*")):
                    if extra.is_file() and extra.name.startswith("test_ai_"):
                        extra.unlink(missing_ok=True)
            shutil.copytree(PRISTINE / d, target, dirs_exist_ok=True)
    if WORKSPACES.exists():
        for f in list(WORKSPACES.rglob(".ready")) + list(WORKSPACES.rglob("test_ai_*.py")):
            f.unlink(missing_ok=True)
    shutil.rmtree(WORKSPACES, ignore_errors=True)
    ensure_sandbox_data(force=True)


def merge_to_baseline(files: dict[str, str]) -> None:
    """Human-approved merge: apply PR files to the baseline sandbox repo."""
    for rel, content in files.items():
        p = _safe_path(SANDBOX, rel, WRITABLE_DIRS)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def github_configured() -> bool:
    return bool(S.github_token and S.github_repo)


def create_github_pr(branch: str, title: str, body: str, files: dict[str, str]) -> str:
    """Open a real PR via the GitHub REST API (contents API, one commit per file)."""
    api = f"https://api.github.com/repos/{S.github_repo}"
    h = {"Authorization": f"Bearer {S.github_token}", "Accept": "application/vnd.github+json"}
    with httpx.Client(timeout=30, headers=h) as c:
        base = c.get(f"{api}/git/ref/heads/{S.github_base_branch}").raise_for_status().json()
        c.post(f"{api}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base["object"]["sha"]}).raise_for_status()
        for rel, content in files.items():
            path = f"{S.github_sandbox_prefix.strip('/')}/{rel}".lstrip("/")
            existing = c.get(f"{api}/contents/{path}", params={"ref": branch})
            payload = {"message": f"fix: {title} ({rel})", "branch": branch,
                       "content": base64.b64encode(content.encode()).decode()}
            if existing.status_code == 200:
                payload["sha"] = existing.json()["sha"]
            c.put(f"{api}/contents/{path}", json=payload).raise_for_status()
        pr = c.post(f"{api}/pulls", json={"title": title, "head": branch, "base": S.github_base_branch,
                                          "body": body, "draft": False}).raise_for_status().json()
        return pr["html_url"]
