from collectpro.dashboard import collection_summary


def _pay(conn, rows):
    conn.executemany("INSERT INTO payments (loan_id, amount, status, mode, paid_at) VALUES (?,?,?,?,?)", rows)
    conn.commit()


def test_sums_successful_payments(conn):
    _pay(conn, [
        (1, 1000.0, "SUCCESS", "UPI", "2026-12-10T05:00:00Z"),
        (2, 2500.0, "SUCCESS", "CASH", "2026-12-10T08:30:00Z"),
    ])
    s = collection_summary(conn, "2026-12-10")
    assert s["total_collected"] == 3500.0
    assert s["payment_count"] == 2


def test_breakdown_by_mode(conn):
    _pay(conn, [
        (1, 1000.0, "SUCCESS", "UPI", "2026-12-10T05:00:00Z"),
        (2, 500.0, "SUCCESS", "UPI", "2026-12-10T06:00:00Z"),
        (3, 700.0, "SUCCESS", "NACH", "2026-12-10T07:00:00Z"),
    ])
    s = collection_summary(conn, "2026-12-10")
    assert s["by_mode"] == {"NACH": 700.0, "UPI": 1500.0}


def test_failed_payments_excluded(conn):
    _pay(conn, [
        (1, 1000.0, "SUCCESS", "UPI", "2026-12-10T05:00:00Z"),
        (2, 9999.0, "FAILED", "UPI", "2026-12-10T05:10:00Z"),
    ])
    assert collection_summary(conn, "2026-12-10")["total_collected"] == 1000.0


def test_empty_day(conn):
    s = collection_summary(conn, "2026-12-01")
    assert s["total_collected"] == 0 and s["payment_count"] == 0
