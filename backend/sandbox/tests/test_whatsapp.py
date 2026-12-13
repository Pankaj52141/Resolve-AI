from collectpro.whatsapp import normalize_phone, send_payment_reminder


def test_normalize_plus_prefixed():
    assert normalize_phone("+91 98765 43210") == "919876543210"


def test_normalize_ten_digit_indian():
    assert normalize_phone("9876543210") == "919876543210"


def test_normalize_already_has_country_code():
    assert normalize_phone("919876543210") == "919876543210"


def test_normalize_international_double_zero_prefix():
    assert normalize_phone("0044 7700 900123") == "447700900123"


def test_normalize_international_plus():
    assert normalize_phone("+971 50 123 4567") == "971501234567"


def test_send_reminder_success(conn, settings):
    r = send_payment_reminder(conn, 1, settings=settings)
    assert r["status"] == "sent"
    row = conn.execute("SELECT status, phone_sent FROM whatsapp_messages").fetchone()
    assert row["status"] == "sent" and row["phone_sent"] == "919876543210"


def test_send_reminder_dry_run_does_not_write(conn, settings):
    send_payment_reminder(conn, 3, settings=settings, dry_run=True)
    assert conn.execute("SELECT COUNT(*) FROM whatsapp_messages").fetchone()[0] == 0
