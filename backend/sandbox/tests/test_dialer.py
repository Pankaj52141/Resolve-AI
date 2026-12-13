from datetime import datetime, timezone

from collectpro.dialer import can_call


def utc(h, m, day=10):
    return datetime(2026, 12, day, h, m, tzinfo=timezone.utc)


def test_allowed_during_window_ist(conn, settings):
    # 06:00 UTC = 11:30 IST
    assert can_call(conn, 1, utc(6, 0), settings)["allowed"] is True


def test_blocked_after_7pm_customer_local(conn, settings):
    # 13:40 UTC = 19:10 IST
    r = can_call(conn, 1, utc(13, 40), settings)
    assert r["allowed"] is False and r["reason"] == "OUTSIDE_CALLING_WINDOW"


def test_last_dial_buffer(conn, settings):
    # 13:27 UTC = 18:57 IST -> inside the 5-minute last-dial buffer
    assert can_call(conn, 1, utc(13, 27), settings)["allowed"] is False


def test_window_uses_customer_timezone(conn, settings):
    # 13:40 UTC = 17:40 in Dubai (UTC+4) -> allowed for customer 2
    assert can_call(conn, 2, utc(13, 40), settings)["allowed"] is True


def test_before_8am_blocked(conn, settings):
    # 02:00 UTC = 07:30 IST
    assert can_call(conn, 1, utc(2, 0), settings)["allowed"] is False


def test_dnd_customer_blocked(conn, settings):
    assert can_call(conn, 4, utc(6, 0), settings)["reason"] == "CUSTOMER_DND"
