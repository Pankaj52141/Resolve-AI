"""Collections dashboard aggregation (powers the 'Today's Collection' tile)."""
from __future__ import annotations

import sqlite3


def collection_summary(conn: sqlite3.Connection, business_date: str) -> dict:
    """Return the collected amount for a business day.

    `business_date` is YYYY-MM-DD. `payments.paid_at` is stored as an ISO-8601
    UTC timestamp, e.g. 2026-12-10T21:15:00Z.
    """
    rows = conn.execute(
        "SELECT amount, status, mode FROM payments WHERE substr(paid_at, 1, 10) = ?",
        (business_date,),
    ).fetchall()

    total = 0.0
    count = 0
    by_mode: dict[str, float] = {}
    for row in rows:
        if row["status"] == "FAILED":
            continue
        total += row["amount"]
        count += 1
        by_mode[row["mode"]] = by_mode.get(row["mode"], 0.0) + row["amount"]

    return {
        "business_date": business_date,
        "total_collected": round(total, 2),
        "payment_count": count,
        "by_mode": {k: round(v, 2) for k, v in sorted(by_mode.items())},
    }
