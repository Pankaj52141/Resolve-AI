import pytest

from collectpro.reports import agent_productivity, export_collections_csv


def test_export_allowed_for_finance(conn, settings):
    conn.execute("INSERT INTO payments (loan_id, amount, status, mode, paid_at) VALUES (1, 100, 'SUCCESS', 'UPI', '2026-12-10T05:00:00Z')")
    out = export_collections_csv(conn, "2026-12-01", "2026-12-12", "finance", settings)
    assert out.splitlines()[0].startswith("payment_id")
    assert len(out.splitlines()) == 2


def test_export_denied_for_unlisted_role(conn, settings):
    with pytest.raises(PermissionError):
        export_collections_csv(conn, "2026-12-01", "2026-12-12", "team_lead", settings)


def test_productivity_no_calls(conn):
    conn.execute("INSERT INTO agents VALUES (1, 'A', 'Team A')")
    rows = agent_productivity(conn, "2026-12-10")
    assert rows[0]["attempts"] == 0 and rows[0]["connect_rate"] == 0.0
