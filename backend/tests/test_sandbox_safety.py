import pytest

from app import sandbox_ops
from app.sandbox_ops import SandboxError


def test_sql_guard_blocks_mutations_and_multi_statements():
    sandbox_ops.ensure_sandbox_data()
    ok = sandbox_ops.query_db("SELECT COUNT(*) AS cnt FROM customers")
    assert ok["rows"][0]["cnt"] == 80

    for bad_sql in [
        "DELETE FROM payments",
        "UPDATE customers SET dnd = 0",
        "SELECT 1; DROP TABLE payments",
        "PRAGMA table_info(customers)",
    ]:
        with pytest.raises(SandboxError):
            sandbox_ops.query_db(bad_sql)


def test_path_and_config_protection(client):
    with pytest.raises(SandboxError):
        sandbox_ops.apply_edit(99, "config/settings.json", '"19:00"', '"22:00"')

    with pytest.raises(SandboxError):
        sandbox_ops.apply_edit(99, "../../etc/passwd", "", "bad")

    with pytest.raises(SandboxError):
        sandbox_ops.apply_edit(99, "collectpro/dashboard.py", "for row in rows:", "import subprocess\nsubprocess.run(['id'])")
