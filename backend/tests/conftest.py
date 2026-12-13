import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Set test environment BEFORE any test module imports app.* (which binds engine/settings at import time)
_TEST_TMP = Path(tempfile.mkdtemp(prefix="resolveai_pytest_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP / 'test.db').as_posix()}"
os.environ["WORKSPACES_DIR"] = (_TEST_TMP / "workspaces").as_posix()
os.environ["ENABLE_SCHEDULER"] = "false"
os.environ["LLM_PROVIDER"] = "scripted"

from app.config import get_settings  # noqa: E402
get_settings.cache_clear()

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client():
    from app import sandbox_ops
    from app.db import Base, engine, session_scope
    from app.llm import set_llm
    from app.main import app
    from app.seed import seed_all

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    sandbox_ops.ensure_pristine()
    sandbox_ops.reset_sandbox()
    with session_scope() as db:
        seed_all(db)
    set_llm(None)
    with TestClient(app) as c:
        yield c
    set_llm(None)
    sandbox_ops.reset_sandbox()


def login_headers(client: TestClient, email: str, password: str = "demo123") -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}
