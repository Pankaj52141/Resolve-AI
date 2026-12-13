# CollectPro Sandbox

CollectPro (`v2.7.1`) is a realistic debt-collection domain application used as the live "production system" that ResolveAI investigates, reproduces defects against, patches in isolated workspaces, and opens PRs for.

## Modules
- `collectpro/dashboard.py` — `collection_summary()` powering the "Today's Collection" tile.
- `collectpro/dialer.py` — `can_call()` compliance gate (`COMP-001`) and `next_leads()` auto-dialer queue.
- `collectpro/whatsapp.py` — `normalize_phone()` and `send_payment_reminder()`.
- `collectpro/providers.py` — `MetaCloudMock` simulating Meta WhatsApp Cloud API responses.
- `collectpro/reports.py` — `export_collections_csv()` (RBAC gated) and `agent_productivity()`.
- `collectpro/api.py` — Read-only CLI API bridge (`call_api` tool runs against this).
- `collectpro/seed.py` — Deterministic generator creating 80 customers, 12 days of payments, HDFC escrow `settlements`, `call_attempts`, `whatsapp_messages`, and 586 `app.log` lines.

## Planted Defects & Intended Controls (Answer Key)
1. **Collection Dashboard Mismatch (Scenario 1)**: `dashboard.py::collection_summary` only excludes `status == "FAILED"`, mistakenly counting `REVERSED` and `PENDING` payments, and slices `substr(paid_at, 1, 10)` in UTC instead of IST (`UTC+05:30`), causing nightly `RECON_MISMATCH` alerts against `settlements`.
2. **7 PM Calling Block (Scenario 3 — Intended Compliance, NOT a Bug)**: `dialer.py::can_call` enforces `COMP-001` (`08:00`–`19:00` customer local time with a 5-min buffer and `override_allowed: false`).
3. **WhatsApp Failures (Scenario 5 — Multi-Cause / Partial Autonomous Fix)**:
   - Code defect: `whatsapp.py::normalize_phone` fails to strip trunk `0` on domestic numbers like `09876543210` (Meta error `131026`).
   - Operational/DB state: `whatsapp_templates` shows `payment_reminder_v2` is `PAUSED` by Meta for `Quality rating LOW` (error `132015`), which cannot be fixed by a code patch and must be escalated.
4. **Slow Dialer Queue (`Case #2`)**: `dialer.py::next_leads` executes `2N + 1` queries per fetch (`SLOW_OPERATION` warnings in `app.log`).
