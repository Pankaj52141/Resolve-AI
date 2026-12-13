"""WhatsApp payment reminders via the Meta Cloud API (mocked by providers.MetaCloudMock)."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from .config import load_settings
from .providers import MetaCloudMock


def normalize_phone(raw: str, default_cc: str = "91") -> str:
    """Return the phone number as E.164 digits without '+'.

    Examples: '+91 98765 43210' -> '919876543210', '9876543210' -> '919876543210',
    '0044 7700 900123' -> '447700900123'.
    """
    raw = (raw or "").strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    if len(digits) == 10:
        return default_cc + digits
    if len(digits) == 12 and digits.startswith(default_cc):
        return digits
    return default_cc + digits


def send_payment_reminder(conn: sqlite3.Connection, customer_id: int, provider=None,
                          settings: dict | None = None, dry_run: bool = False) -> dict:
    settings = settings or load_settings()
    wa = settings["whatsapp"]
    provider = provider or MetaCloudMock(conn)

    cust = conn.execute("SELECT id, phone FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if cust is None:
        return {"status": "failed", "error_code": "CUSTOMER_NOT_FOUND"}

    phone = normalize_phone(cust["phone"], wa.get("default_country_code", "91"))
    result = provider.send(phone, wa["template"], {"customer_id": customer_id})

    if not dry_run:
        conn.execute(
            "INSERT INTO whatsapp_messages (customer_id, phone_sent, template, status, error_code, error_message, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (customer_id, phone, wa["template"], result["status"], result.get("error_code"),
             result.get("error_message"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
        )
        conn.commit()
    return {"phone_sent": phone, "template": wa["template"], **result}
