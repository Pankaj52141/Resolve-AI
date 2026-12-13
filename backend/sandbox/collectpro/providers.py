"""External provider mocks. In production these would be HTTP clients."""
from __future__ import annotations

import sqlite3


class MetaCloudMock:
    """Behaves like the Meta WhatsApp Cloud API for the purposes of the sandbox.

    Template state lives in the `whatsapp_templates` table (mirrors Meta Business
    Manager). Error codes follow Meta's documented codes.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def send(self, phone: str, template: str, params: dict) -> dict:
        tpl = self.conn.execute("SELECT status, status_reason FROM whatsapp_templates WHERE name = ?",
                                (template,)).fetchone()
        if tpl is None:
            return {"status": "failed", "error_code": "132001", "error_message": "Template name does not exist"}
        if tpl["status"] == "PAUSED":
            return {"status": "failed", "error_code": "132015",
                    "error_message": f"Template is paused: {tpl['status_reason']}"}
        if tpl["status"] != "APPROVED":
            return {"status": "failed", "error_code": "132016", "error_message": "Template not approved"}
        if not phone.isdigit() or not (11 <= len(phone) <= 13) or (phone.startswith("91") and len(phone) != 12):
            return {"status": "failed", "error_code": "131026", "error_message": "Message undeliverable: invalid recipient"}
        return {"status": "sent", "error_code": None, "error_message": None}
