from tests.conftest import login_headers


def test_login_and_rbac_enforced(client):
    bad = client.post("/api/auth/login", json={"email": "priya@collectpro.io", "password": "wrong"})
    assert bad.status_code == 401

    req_h = login_headers(client, "priya@collectpro.io")
    eng_h = login_headers(client, "dev@collectpro.io")
    pm_h = login_headers(client, "rohan@collectpro.io")

    # Requester cannot view observability, override classification, or modify settings
    assert client.get("/api/observability", headers=req_h).status_code == 403
    assert client.patch("/api/settings", json={"autofix_enabled": False}, headers=req_h).status_code == 403
    assert client.post("/api/cases/1/classification", json={"category": "bug", "rationale": "x"}, headers=req_h).status_code == 403

    # Engineer can view observability, PM can view observability, Admin can edit settings
    assert client.get("/api/observability", headers=eng_h).status_code == 200
    assert client.get("/api/observability", headers=pm_h).status_code == 200
    admin_h = login_headers(client, "admin@collectpro.io")
    assert client.patch("/api/settings", json={"autofix_enabled": True}, headers=admin_h).status_code == 200


def test_case_visibility_isolation(client):
    # Vikram (stakeholder) did not raise Case #1/#2 and is not a participant
    vik_h = login_headers(client, "vikram@collectpro.io")
    r = client.get("/api/cases", headers=vik_h)
    assert r.status_code == 200
    assert r.json()["cases"] == []

    # Accessing Case #1 directly returns 403
    assert client.get("/api/cases/1", headers=vik_h).status_code == 403

    # Adding Vikram as participant grants access
    priya_h = login_headers(client, "priya@collectpro.io")
    add = client.post("/api/cases/1/participants", json={"email": "vikram@collectpro.io"}, headers=priya_h)
    assert add.status_code == 200
    assert client.get("/api/cases/1", headers=vik_h).status_code == 200
