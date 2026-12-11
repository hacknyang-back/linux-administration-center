"""Web layer: auth, CSRF, Host allow-list, security headers, no secrets in audit."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_data):
    from lac.config import load_settings
    from lac.web.app import create_app
    s = load_settings()
    s.helper_path = "/nonexistent/lac-helper"
    return TestClient(create_app(s), base_url="http://127.0.0.1:8000")


def login(c):
    r = c.post("/api/setup", json={"username": "admin", "password": "Test-Password-1"})
    assert r.status_code == 200, r.text
    return c.get("/api/session").json()["csrf"]


def test_requires_login(client):
    assert client.get("/api/users").status_code == 401


def test_setup_login_and_csrf(client):
    csrf = login(client)
    assert client.get("/api/users").status_code == 200
    r = client.post("/api/actions/file.mkdir/preview", json={"args": {"path": "/tmp/lac-test-csrf"}})
    assert r.status_code == 403                                     # no CSRF header
    r = client.post("/api/actions/file.mkdir/preview", json={"args": {"path": "/tmp/lac-test-csrf"}}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["ok"]


def test_host_header_allow_list(client):
    r = client.get("/api/session", headers={"Host": "evil.example:8000"})
    assert r.status_code == 421


def test_security_headers(client):
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_login_throttle(client):
    login(client)
    client.post("/api/logout", headers={"X-CSRF-Token": client.get("/api/session").json()["csrf"]})
    codes = [client.post("/api/login", json={"username": "admin", "password": "wrong"}).status_code for _ in range(7)]
    assert 429 in codes


def test_privileged_action_reports_permission_required_and_audits_without_secret(client):
    csrf = login(client)
    h = {"X-CSRF-Token": csrf}
    r = client.post("/api/actions/user.create/run", json={"args": {"username": "lac-test-web", "password": "Secret-Pass-77"}}, headers=h)
    body = r.json()
    assert body["status"] == "permission_required"
    audit = client.get("/api/audit").json()["items"]
    assert audit and "Secret-Pass-77" not in str(audit)


def test_terminal_ticket_needs_password(client):
    csrf = login(client)
    r = client.post("/api/terminal/ticket", json={"password": "nope"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 403
    r = client.post("/api/terminal/ticket", json={"password": "Test-Password-1"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["ticket"]


def test_admin_recovery_revokes_old_login_and_sessions(client):
    login(client)
    store = client.app.state.lac.auth
    assert not store.create_admin("second", "Example-test-only")
    store.reset_admin("recovered", "Example-test-only")
    assert not client.get("/api/session").json()["authenticated"]
    assert not store.check_password("admin", "Test-Password-1")
    assert store.check_password("recovered", "Example-test-only")


def test_tailscale_host_allowed_only_when_configured_and_secure_cookie(tmp_data):
    import json
    from lac.config import load_settings
    from lac.web.app import create_app
    (tmp_data / "config.json").write_text(json.dumps({"allowed_hosts": ["node.tailnet-x.ts.net"]}))
    s = load_settings()
    s.helper_path = "/nonexistent/lac-helper"
    c = TestClient(create_app(s), base_url="https://node.tailnet-x.ts.net")
    for host, code in (("node.tailnet-x.ts.net", 200), ("127.0.0.1:8000", 200), ("other.tailnet-x.ts.net", 421), ("evil.example", 421)):
        assert c.get("/api/session", headers={"Host": host}).status_code == code, host
    r = c.post("/api/setup", json={"username": "admin", "password": "Test-Password-1"}, headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
    c2 = TestClient(create_app(s), base_url="http://127.0.0.1:8000")
    r = c2.post("/api/login", json={"username": "admin", "password": "Test-Password-1"})
    assert r.status_code == 200 and "secure" not in r.headers["set-cookie"].lower()     # plain http://127.0.0.1 keeps working
