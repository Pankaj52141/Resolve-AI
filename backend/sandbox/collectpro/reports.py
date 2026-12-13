"""Report exports (CSV) and agent productivity metrics."""
from __future__ import annotations

import csv
import io
import sqlite3
from datetime import date

from .config import load_settings


def export_collections_csv(conn: sqlite3.Connection, date_from: str, date_to: str, role: str,
                           settings: dict | None = None) -> str:
    settings = settings or load_settings()
    rep = settings["reports"]
    if role not in rep["export_enabled_roles"]:
        raise PermissionError(f"Report export is not enabled for role '{role}'")
    if (date.fromisoformat(date_to) - date.fromisoformat(date_from)).days > rep["max_export_days"]:
        raise ValueError("Date range too large")
    rows = conn.execute(
        "SELECT id, loan_id, amount, status, mode, paid_at FROM payments "
        "WHERE substr(paid_at,1,10) BETWEEN ? AND ? ORDER BY paid_at",
        (date_from, date_to),
    ).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["payment_id", "loan_id", "amount", "status", "mode", "paid_at"])
    for r in rows:
        w.writerow([r["id"], r["loan_id"], r["amount"], r["status"], r["mode"], r["paid_at"]])
    return buf.getvalue()


def agent_productivity(conn: sqlite3.Connection, business_date: str) -> list[dict]:
    """Per-agent metrics shown on the Team Lead productivity screen."""
    rows = conn.execute(
        """
        SELECT a.id, a.name, a.team,
               COUNT(c.id) AS attempts,
               SUM(CASE WHEN c.disposition IN ('CONNECTED','PTP','PAID','DISPUTE','CALLBACK') THEN 1 ELSE 0 END) AS connects,
               SUM(CASE WHEN c.disposition = 'PTP' THEN 1 ELSE 0 END) AS ptp,
               SUM(c.duration_sec) AS talk_sec,
               SUM(CASE WHEN c.blocked_reason IS NOT NULL THEN 1 ELSE 0 END) AS blocked
        FROM agents a LEFT JOIN call_attempts c
          ON c.agent_id = a.id AND substr(c.started_at,1,10) = ?
        GROUP BY a.id ORDER BY a.id
        """,
        (business_date,),
    ).fetchall()
    out = []
    for r in rows:
        attempts = r["attempts"] or 0
        connects = r["connects"] or 0
        out.append({
            "agent_id": r["id"], "name": r["name"], "team": r["team"], "attempts": attempts,
            "connect_rate": round(connects / attempts, 3) if attempts else 0.0,
            "ptp": r["ptp"] or 0,
            "avg_talk_sec": round((r["talk_sec"] or 0) / connects, 1) if connects else 0.0,
            "blocked_attempts": r["blocked"] or 0,
        })
    return out
