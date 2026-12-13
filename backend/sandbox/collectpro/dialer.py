"""Dialer: decides whether an agent may call a customer, and picks the next leads."""
from __future__ import annotations

import sqlite3
from datetime import datetime, time, timedelta, timezone

from .config import load_settings


def _parse_hhmm(value: str) -> time:
    hh, mm = value.split(":")
    return time(int(hh), int(mm))


def can_call(conn: sqlite3.Connection, customer_id: int, now_utc: datetime | None = None,
             settings: dict | None = None) -> dict:
    """Return {'allowed': bool, 'reason': str, ...}.

    Calling hours are a compliance control (policy COMP-001) evaluated in the
    customer's local time, not the agent's or the server's.
    """
    settings = settings or load_settings()
    cw = settings["calling_window"]
    now_utc = now_utc or datetime.now(timezone.utc)

    cust = conn.execute("SELECT id, utc_offset_minutes, dnd FROM customers WHERE id = ?",
                        (customer_id,)).fetchone()
    if cust is None:
        return {"allowed": False, "reason": "CUSTOMER_NOT_FOUND"}
    if cust["dnd"]:
        return {"allowed": False, "reason": "CUSTOMER_DND"}

    offset = cust["utc_offset_minutes"]
    if offset is None:
        offset = cw["default_utc_offset_minutes"]
    local = now_utc.astimezone(timezone(timedelta(minutes=offset)))

    start = _parse_hhmm(cw["start"])
    end_dt = datetime.combine(local.date(), _parse_hhmm(cw["end"])) - timedelta(
        minutes=cw.get("last_dial_buffer_minutes", 0))
    last_dial = end_dt.time()

    if not (start <= local.time() < last_dial):
        return {
            "allowed": False,
            "reason": "OUTSIDE_CALLING_WINDOW",
            "customer_local_time": local.strftime("%H:%M"),
            "window": f"{cw['start']}-{cw['end']} (last dial {last_dial.strftime('%H:%M')})",
            "policy_ref": cw.get("policy_ref"),
        }

    day_start = (local.replace(hour=0, minute=0, second=0, microsecond=0)).astimezone(timezone.utc)
    attempts = conn.execute(
        "SELECT COUNT(*) FROM call_attempts WHERE customer_id = ? AND started_at >= ? AND blocked_reason IS NULL",
        (customer_id, day_start.strftime("%Y-%m-%dT%H:%M:%SZ")),
    ).fetchone()[0]
    if attempts >= cw.get("max_attempts_per_customer_per_day", 99):
        return {"allowed": False, "reason": "MAX_ATTEMPTS_REACHED", "attempts_today": attempts}

    return {"allowed": True, "reason": "OK", "customer_local_time": local.strftime("%H:%M")}


def next_leads(conn: sqlite3.Connection, limit: int | None = None) -> list[dict]:
    """Return overdue customers ordered by DPD for the auto-dialer queue."""
    limit = limit or load_settings()["dialer"]["lead_batch_size"]
    loans = conn.execute(
        "SELECT id, customer_id, dpd FROM loans WHERE status = 'OVERDUE' ORDER BY dpd DESC"
    ).fetchall()
    leads = []
    for loan in loans:
        # one query per loan to fetch the customer and their attempt count
        cust = conn.execute("SELECT id, name, phone FROM customers WHERE id = ?",
                            (loan["customer_id"],)).fetchone()
        n_attempts = conn.execute("SELECT COUNT(*) FROM call_attempts WHERE customer_id = ?",
                                  (loan["customer_id"],)).fetchone()[0]
        leads.append({"customer_id": cust["id"], "name": cust["name"], "dpd": loan["dpd"],
                      "lifetime_attempts": n_attempts})
    return leads[:limit]
