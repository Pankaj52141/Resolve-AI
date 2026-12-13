"""Thin API layer. ResolveAI calls these endpoints (read-only) to reproduce issues.

Usage:  python -m collectpro.api "GET /dashboard/collections" '{"date": "2026-12-10"}'
"""
from __future__ import annotations

import json
import sys
from datetime import datetime

from . import dashboard, dialer, reports, whatsapp
from .db import get_connection


def handle(endpoint: str, params: dict, conn=None) -> dict:
    conn = conn or get_connection(readonly=True)
    ep = endpoint.strip()
    if ep == "GET /dashboard/collections":
        return dashboard.collection_summary(conn, params["date"])
    if ep == "GET /dialer/can_call":
        at = params.get("at")
        now = datetime.fromisoformat(at.replace("Z", "+00:00")) if at else None
        return dialer.can_call(conn, int(params["customer_id"]), now)
    if ep == "GET /dialer/next_leads":
        return {"leads": dialer.next_leads(conn, int(params.get("limit", 10)))}
    if ep == "GET /whatsapp/normalize":
        return {"input": params["phone"], "normalized": whatsapp.normalize_phone(params["phone"])}
    if ep == "POST /whatsapp/send_reminder":
        # always dry-run from the investigation API: never message real customers
        return whatsapp.send_payment_reminder(conn, int(params["customer_id"]), dry_run=True)
    if ep == "GET /reports/export":
        try:
            csv_text = reports.export_collections_csv(conn, params["date_from"], params["date_to"],
                                                      params.get("role", "team_lead"))
            return {"ok": True, "rows": csv_text.count("\n") - 1, "preview": csv_text[:400]}
        except (PermissionError, ValueError) as exc:
            return {"ok": False, "error": type(exc).__name__, "message": str(exc)}
    if ep == "GET /agents/productivity":
        return {"agents": reports.agent_productivity(conn, params["date"])}
    return {"error": "UNKNOWN_ENDPOINT", "available": ENDPOINTS}


ENDPOINTS = [
    "GET /dashboard/collections {date}",
    "GET /dialer/can_call {customer_id, at?}",
    "GET /dialer/next_leads {limit?}",
    "GET /whatsapp/normalize {phone}",
    "POST /whatsapp/send_reminder {customer_id}  (dry-run)",
    "GET /reports/export {date_from, date_to, role}",
    "GET /agents/productivity {date}",
]

if __name__ == "__main__":
    ep = sys.argv[1]
    prm = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    try:
        print(json.dumps(handle(ep, prm), default=str))
    except Exception as exc:  # surface errors as data, like an HTTP 500 body
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}))
