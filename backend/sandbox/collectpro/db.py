import os
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY, name TEXT, phone TEXT, utc_offset_minutes INTEGER,
    city TEXT, segment TEXT, dnd INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY, customer_id INTEGER, principal REAL, emi REAL,
    due_date TEXT, dpd INTEGER, status TEXT
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY, loan_id INTEGER, amount REAL, status TEXT,
    mode TEXT, paid_at TEXT, reversal_reason TEXT
);
CREATE TABLE IF NOT EXISTS settlements (
    business_date TEXT PRIMARY KEY, bank_settled_amount REAL, source TEXT
);
CREATE TABLE IF NOT EXISTS agents (id INTEGER PRIMARY KEY, name TEXT, team TEXT);
CREATE TABLE IF NOT EXISTS call_attempts (
    id INTEGER PRIMARY KEY, agent_id INTEGER, customer_id INTEGER, started_at TEXT,
    duration_sec INTEGER, disposition TEXT, blocked_reason TEXT
);
CREATE TABLE IF NOT EXISTS whatsapp_templates (
    name TEXT PRIMARY KEY, status TEXT, status_reason TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id INTEGER PRIMARY KEY, customer_id INTEGER, phone_sent TEXT, template TEXT,
    status TEXT, error_code TEXT, error_message TEXT, created_at TEXT
);
"""


def get_connection(path: str | None = None, readonly: bool = False) -> sqlite3.Connection:
    path = path or os.environ.get("COLLECTPRO_DB", str(Path(__file__).resolve().parent.parent / "collectpro.db"))
    if readonly:
        conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
