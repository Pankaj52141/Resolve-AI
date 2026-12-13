"""Deterministically generate the sandbox 'production' database and application logs.

    python -m collectpro.seed <db_path> <log_path>
"""
from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .db import get_connection, init_schema

IST = timedelta(hours=5, minutes=30)
START = datetime(2026, 12, 1, tzinfo=timezone.utc)
DAYS = 12
FIRST = ["Aarav", "Vivaan", "Aditya", "Isha", "Diya", "Kabir", "Meera", "Rohan", "Sara", "Arjun",
         "Ananya", "Neha", "Rahul", "Priya", "Vikram", "Pooja", "Karan", "Sneha", "Imran", "Fatima"]
LAST = ["Sharma", "Patel", "Iyer", "Reddy", "Khan", "Gupta", "Nair", "Singh", "Das", "Mehta"]
CITIES = ["Mumbai", "Pune", "Bengaluru", "Delhi", "Hyderabad", "Chennai"]


def ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(db_path: str, log_path: str) -> None:
    rnd = random.Random(42)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    if Path(db_path).exists():
        Path(db_path).unlink()
    conn = get_connection(db_path)
    init_schema(conn)
    logs: list[tuple[datetime, str]] = []

    def log(dt, level, comp, msg):
        logs.append((dt, f"{ts(dt)} {level:<5} [{comp}] {msg}"))

    # customers -------------------------------------------------------------
    customers = []
    for cid in range(1, 81):
        name = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
        n = f"9{rnd.randint(100000000, 999999999)}"
        kind = rnd.random()
        if cid in (7, 19, 33, 41, 58, 66):          # stored with trunk prefix 0
            phone = "0" + n
        elif cid in (12, 47):                        # international, 00-prefixed
            phone = f"0044 7700 9{rnd.randint(10000, 99999)}"
        elif kind < 0.5:
            phone = f"+91 {n[:5]} {n[5:]}"
        else:
            phone = n
        offset = 240 if cid in (12, 47, 71) else 330   # NRI customers in Dubai
        customers.append((cid, name, phone, offset, rnd.choice(CITIES), rnd.choice(["retail", "msme"]),
                          1 if cid in (5, 50) else 0))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?,?)", customers)

    loans = []
    for cid, *_ in customers:
        principal = rnd.choice([50000, 75000, 100000, 150000, 250000])
        dpd = rnd.choice([0, 0, 5, 12, 25, 40, 65, 95])
        loans.append((cid, cid, principal, round(principal / 12, 2), "2026-12-05", dpd,
                      "OVERDUE" if dpd else "CURRENT"))
    conn.executemany("INSERT INTO loans VALUES (?,?,?,?,?,?,?)", loans)

    # payments --------------------------------------------------------------
    pid = 0
    settled: dict[str, float] = {}
    payments = []
    for d in range(DAYS):
        day = START + timedelta(days=d)
        for _ in range(rnd.randint(22, 30)):
            pid += 1
            # skew some payments into 18:30-23:59 UTC (= next IST day)
            hour = rnd.choice([3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 19, 20, 21])
            paid = day + timedelta(hours=hour, minutes=rnd.randint(0, 59))
            r = rnd.random()
            status = "SUCCESS" if r < 0.84 else "REVERSED" if r < 0.92 else "FAILED" if r < 0.96 else "PENDING"
            mode = rnd.choice(["UPI", "UPI", "NACH", "CASH", "CHEQUE"])
            amount = float(rnd.randint(10, 250) * 100)
            reason = None
            if status == "REVERSED":
                reason = rnd.choice(["CHEQUE_BOUNCE", "NACH_RETURN_INSUFFICIENT_FUNDS", "UPI_CHARGEBACK"])
            payments.append((pid, rnd.randint(1, 80), amount, status, mode, ts(paid), reason))
            if status == "SUCCESS":
                bd = (paid + IST).strftime("%Y-%m-%d")
                settled[bd] = settled.get(bd, 0.0) + amount
    conn.executemany("INSERT INTO payments VALUES (?,?,?,?,?,?,?)", payments)
    conn.executemany("INSERT INTO settlements VALUES (?,?,?)",
                     [(k, round(v, 2), "HDFC_ESCROW_MIS") for k, v in sorted(settled.items())
                      if k <= "2026-12-12"])

    # nightly reconciliation job logs mismatches (using the buggy dashboard rule)
    for d in range(DAYS):
        bd = (START + timedelta(days=d)).strftime("%Y-%m-%d")
        dash = sum(p[2] for p in payments if p[5][:10] == bd and p[3] != "FAILED")
        bank = round(settled.get(bd, 0.0), 2)
        when = START + timedelta(days=d + 1, hours=20, minutes=30)
        if abs(dash - bank) > 0.5:
            log(when, "WARN", "recon", f"RECON_MISMATCH business_date={bd} dashboard_total={dash:.2f} "
                f"bank_settled={bank:.2f} diff={dash - bank:.2f}")
        else:
            log(when, "INFO", "recon", f"RECON_OK business_date={bd} total={bank:.2f}")

    # agents & calls ---------------------------------------------------------
    agents = [(i, f"Agent {n}", "Team " + ("A" if i <= 4 else "B"))
              for i, n in enumerate(["Ravi", "Sunita", "Manoj", "Kavya", "Deepak", "Asha", "Nikhil", "Rekha"], 1)]
    conn.executemany("INSERT INTO agents VALUES (?,?,?)", agents)
    calls = []
    call_id = 0
    for d in range(DAYS):
        day = START + timedelta(days=d)
        for aid, *_ in agents:
            for _ in range(rnd.randint(25, 40)):
                call_id += 1
                cust = rnd.choice(customers)
                local_hour = rnd.choice(list(range(8, 19)) + [19, 19, 20])
                local_min = rnd.randint(0, 59)
                if local_hour == 18 and rnd.random() < 0.3:
                    local_min = rnd.randint(55, 59)
                local = day + timedelta(hours=local_hour, minutes=local_min)
                started = local - timedelta(minutes=cust[3])
                blocked = None
                if local_hour >= 19 or (local_hour == 18 and local_min >= 55):
                    blocked = "OUTSIDE_CALLING_WINDOW"
                    disp, dur = "BLOCKED", 0
                    if rnd.random() < 0.35:
                        log(started, "INFO", "dialer",
                            f"CALL_BLOCKED agent={aid} customer={cust[0]} reason=OUTSIDE_CALLING_WINDOW "
                            f"customer_local_time={local_hour:02d}:{local_min:02d} utc_offset={cust[3]} policy=COMP-001")
                else:
                    disp = rnd.choice(["NO_ANSWER", "NO_ANSWER", "CONNECTED", "PTP", "CALLBACK", "DISPUTE", "WRONG_NUMBER", "PAID"])
                    dur = 0 if disp in ("NO_ANSWER",) else rnd.randint(30, 420)
                calls.append((call_id, aid, cust[0], ts(started), dur, disp, blocked))
        # slow lead fetch every evening (N+1 query in dialer.next_leads)
        log(day + timedelta(hours=4, minutes=2), "WARN", "dialer",
            f"SLOW_OPERATION op=next_leads duration_ms={rnd.randint(3800, 6200)} queries={len(loans) * 2 + 1}")
    conn.executemany("INSERT INTO call_attempts VALUES (?,?,?,?,?,?,?)", calls)

    # whatsapp ----------------------------------------------------------------
    conn.executemany("INSERT INTO whatsapp_templates VALUES (?,?,?,?)", [
        ("payment_reminder_v1", "APPROVED", "", "2026-06-02T10:00:00Z"),
        ("payment_reminder_v2", "PAUSED", "Quality rating LOW - paused by Meta for 6 hours, repeated",
         "2026-12-09T04:10:00Z"),
        ("payment_reminder_v3", "PENDING", "Submitted for review", "2026-12-11T09:00:00Z"),
    ])
    from .whatsapp import normalize_phone  # uses the (buggy) production logic
    paused_from = datetime(2026, 12, 9, 4, 10, tzinfo=timezone.utc)
    msgs = []
    for d in range(5, DAYS):
        day = START + timedelta(days=d, hours=4, minutes=30)
        for cid, _n, phone, *_ in customers:
            if loans[cid - 1][5] == 0:
                continue
            ph = normalize_phone(phone)
            when = day + timedelta(seconds=cid * 7)
            if when >= paused_from:
                st, code, msg = "failed", "132015", "Template is paused: Quality rating LOW"
            elif phone.startswith("0") and not phone.startswith("00"):
                st, code, msg = "failed", "131026", "Message undeliverable: invalid recipient"
            else:
                st, code, msg = "sent", None, None
            msgs.append((cid, ph, "payment_reminder_v2", st, code, msg, ts(when)))
            if st == "failed":
                log(when, "ERROR", "whatsapp",
                    f"WA_SEND_FAILED customer={cid} to={ph} template=payment_reminder_v2 code={code} msg=\"{msg}\"")
    conn.executemany(
        "INSERT INTO whatsapp_messages (customer_id, phone_sent, template, status, error_code, error_message, created_at)"
        " VALUES (?,?,?,?,?,?,?)", msgs)
    log(paused_from, "WARN", "whatsapp", "WEBHOOK template_status_update name=payment_reminder_v2 status=PAUSED "
        "reason=\"Quality rating LOW\"")

    for d in range(DAYS):
        day = START + timedelta(days=d)
        for h in (4, 6, 9, 12):
            log(day + timedelta(hours=h, minutes=rnd.randint(0, 59)), "INFO", "api",
                f"GET /dashboard/collections status=200 duration_ms={rnd.randint(80, 240)}")

    conn.commit()
    conn.close()
    logs.sort(key=lambda x: x[0])
    Path(log_path).write_text("\n".join(line for _, line in logs) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
    print("seeded", sys.argv[1])
