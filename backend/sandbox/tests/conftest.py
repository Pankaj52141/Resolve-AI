import json
from pathlib import Path

import pytest

from collectpro.db import get_connection, init_schema

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def settings():
    return json.loads((ROOT / "config" / "settings.json").read_text())


@pytest.fixture
def conn(tmp_path):
    c = get_connection(str(tmp_path / "test.db"))
    init_schema(c)
    c.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?,?)", [
        (1, "Asha Rao", "+91 98765 43210", 330, "Pune", "retail", 0),
        (2, "Omar Ali", "0044 7700 900123", 240, "Dubai", "retail", 0),
        (3, "Ravi Kumar", "9123456780", 330, "Delhi", "msme", 0),
        (4, "DND Person", "9000000000", 330, "Delhi", "msme", 1),
    ])
    c.executemany("INSERT INTO whatsapp_templates VALUES (?,?,?,?)", [
        ("payment_reminder_v2", "APPROVED", "", "2026-01-01T00:00:00Z"),
    ])
    c.commit()
    yield c
    c.close()
