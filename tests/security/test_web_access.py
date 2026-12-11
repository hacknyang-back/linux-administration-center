"""Security Assurance area 10: authentication, CSRF, session and target checks over EVERY registered route.

The route list comes from the app itself, so a new route that forgets `Depends(require)` fails here.
Throwaway data dir (tmp_data), synthetic admin, helper disabled.
"""
import json
import re

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route, WebSocketRoute

PUBLIC = {("GET", "/api/session"), ("POST", "/api/setup"), ("POST", "/api/login")}
PW = "Test-Password-1"


@pytest.fixture
def app(tmp_data):
    from lac.config import load_settings
    from lac.web.app import create_app
    s = load_settings()
    s.helper_path = "/nonexistent/lac-helper"
    return create_app(s)


def client(app):
    return TestClient(app, base_url="http://127.0.0.1:8000")


def setup_admin(c):
    r = c.post("/api/setup", json={"username": "admin", "password": PW})
    assert r.status_code == 200
    return r.json()["csrf"]


def api_routes(app):
    for r in app.routes:
        if isinstance(r, Route) and r.path.startswith("/api/"):
            for m in r.methods - {"HEAD"}:
                yield m, r.path, re.sub(r"\{[^}]+\}", "x", r.path)


def test_route_inventory_is_known(app):
    routes = list(api_routes(app))
    assert len(routes) >= 80, len(routes)          # the report's endpoint count comes from this list


def test_every_api_route_needs_a_session(app):
    c = client(app)
    setup_admin(c)
    anon = client(app)                         # fresh cookie jar: no session
    leaks = []
    for m, path, url in api_routes(app):
        if (m, path) in PUBLIC:
            continue
        r = anon.request(m, url, json={})
        if r.status_code not in (401, 403):
            leaks.append((m, path, r.status_code))
    assert not leaks, leaks


def test_every_state_changing_route_needs_the_csrf_token(app):
    c = client(app)
    csrf = setup_admin(c)
    missing = []
    for m, path, url in api_routes(app):
        if m == "GET" or (m, path) in PUBLIC:
            continue
        for hdr in ({}, {"X-CSRF-Token": "wrong-" + csrf}):
            r = c.request(m, url, json={}, headers=hdr)
            if r.status_code != 403 or r.json().get("detail") != "csrf":
                missing.append((m, path, hdr and "wrong", r.status_code))
    assert not missing, missing


def test_csrf_token_of_another_session_is_refused(app):
    a, b = client(app), client(app)
    setup_admin(a)
    csrf_b = b.post("/api/login", json={"username": "admin", "password": PW}).json()["csrf"]
    r = a.post("/api/actions/file.mkdir/preview", json={"args": {"path": "/tmp/lac-test-x"}}, headers={"X-CSRF-Token": csrf_b})
    assert r.status_code == 403


def test_session_cookie_flags_and_logout_revokes(app):
    c = client(app)
    r = c.post("/api/setup", json={"username": "admin", "password": PW})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc and "path=/" in sc
    token = c.cookies.get("lac_session") or next(iter(c.cookies.values()))
    csrf = r.json()["csrf"]
    assert c.post("/api/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    replay = client(app)
    replay.cookies.set(next(iter(c.cookies.keys()), "lac_session") if c.cookies else "lac_session", token)
    assert replay.get("/api/users").status_code == 401


def test_setup_cannot_be_repeated_and_login_does_not_enumerate_users(app):
    c = client(app)
    setup_admin(c)
    assert client(app).post("/api/setup", json={"username": "evil", "password": "Another-Pass-9"}).status_code == 409
    a = client(app).post("/api/login", json={"username": "nobody", "password": "x"})
    b = client(app).post("/api/login", json={"username": "admin", "password": "x"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_password_change_revokes_other_sessions(app):
    a, b = client(app), client(app)
    csrf = setup_admin(a)
    b.post("/api/login", json={"username": "admin", "password": PW})
    assert b.get("/api/users").status_code == 200
    assert a.post("/api/password", json={"current": PW, "new": "Changed-Pass-77"}, headers={"X-CSRF-Token": csrf}).status_code == 200
    assert b.get("/api/users").status_code == 401


def test_idle_session_expires(app):
    c = client(app)
    setup_admin(c)
    store = app.state.lac.auth
    with store._conn() as db:
        db.execute("UPDATE sessions SET last_seen = last_seen - ?", (store.idle_seconds + 5,))
    assert c.get("/api/users").status_code == 401


def test_errors_do_not_leak_internals(app):
    c = client(app)
    csrf = setup_admin(c)
    h = {"X-CSRF-Token": csrf, "Content-Type": "application/json"}
    for r in (c.post("/api/actions/file.mkdir/preview", content=b"{not json", headers=h),
              c.post("/api/actions/no.such/preview", json={"args": {}}, headers=h),
              c.get("/api/files", params={"path": "/root/../root"}),
              c.get("/api/packages/info/" + "x" * 3000)):
        body = r.text
        assert r.status_code < 500, (r.request.url, r.status_code, body[:200])
        assert "Traceback" not in body and "/home/" not in body and ".py" not in body, body[:300]


def test_unknown_or_unsupported_target_is_refused(app):
    """Every GET route, with a target that does not exist: remote-capable → 404, manager-only (TARGET_FREE,
    answers about the manager by design) → not 404/409, anything else → 409. Never local data for a remote id."""
    from lac.web.app import REMOTE_OK, TARGET_FREE
    c = client(app)
    setup_admin(c)
    wrong = []
    for m, path, url in api_routes(app):
        if m != "GET":
            continue
        code = c.get(url, headers={"X-LAC-Target": "no-such-server"}).status_code
        want = (404,) if path.startswith(REMOTE_OK) else (409,) if not path.startswith(TARGET_FREE) else None
        if (want and code not in want) or (not want and code in (404, 409) and path != "/api/audit/{audit_id}"):
            wrong.append((path, code))
    assert not wrong, wrong


def test_no_api_docs_or_openapi_exposed(app):
    c = client(app)
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(p).status_code == 404


def test_websocket_terminal_rejects_bad_origin_missing_ticket_and_reuse(app):
    from starlette.websockets import WebSocketDisconnect
    c = client(app)
    csrf = setup_admin(c)
    cases = [{"origin": "http://evil.example"}, {"origin": "http://127.0.0.1:8000"}]
    with pytest.raises(WebSocketDisconnect) as e:
        with c.websocket_connect("/ws/terminal", headers=cases[0]) as ws:
            ws.receive_text()
    assert e.value.code == 4401
    with pytest.raises(WebSocketDisconnect) as e:       # right origin, wrong ticket
        with c.websocket_connect("/ws/terminal", headers=cases[1]) as ws:
            ws.send_text("not-a-ticket")
            ws.receive_text()
    assert e.value.code == 4401
    t = c.post("/api/terminal/ticket", json={"password": PW}, headers={"X-CSRF-Token": csrf}).json()["ticket"]
    store = app.state.lac.auth
    token = next(iter(c.cookies.values()))
    assert store.redeem_ticket(t, token) is True
    assert store.redeem_ticket(t, token) is False        # single use
    t2 = c.post("/api/terminal/ticket", json={"password": PW}, headers={"X-CSRF-Token": csrf}).json()["ticket"]
    assert store.redeem_ticket(t2, "another-session-token") is False   # bound to the issuing session


def test_security_headers_cover_directives_without_fallback(app):
    """ZAP 10055: form-action / frame-ancestors / base-uri do not fall back to default-src and must be explicit."""
    r = client(app).get("/")
    csp = r.headers["content-security-policy"]
    for d in ("default-src 'self'", "script-src 'self'", "form-action 'self'", "frame-ancestors 'none'", "base-uri 'none'"):
        assert d in csp, d
    assert "unsafe-eval" not in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"


def test_security_center_evidence_is_honest(app):
    """Security & Trust Center (area 8 of the directive): read-only, behind login, 10 areas, defined statuses only,
    nothing untested counted as PASS, no internal paths or secret-looking values, build comparison is real."""
    c = client(app)
    assert c.get("/api/security").status_code == 401
    setup_admin(c)
    d = c.get("/api/security").json()
    assert d["available"] and [a["id"] for a in d["areas"]] == [f"{i:02d}" for i in range(1, 11)]
    allowed = {"PASS", "FAIL", "NOT TESTED", "BLOCKED", "N/A", "RETEST REQUIRED", "DEFERRED", "MITIGATED", "ACCEPTED RISK"}
    assert all(a["status"] in allowed and a["tools"] for a in d["areas"])
    assert all(r["state"] in allowed - {"PASS"} for r in d["residual"] + d["not_tested"])
    assert all(f["severity"] in ("Critical", "High", "Medium", "Low", "Informational") for f in d["findings"])
    blob = json.dumps(d)
    assert "/home/" not in blob and not re.search(r"(?i)(password|passphrase|token)\s*[:=]\s*\S", blob)
    assert re.fullmatch(r"[0-9a-f]{40,64}", d.get("assessed_commit", ""))   # shown as "Assessed commit", separate from the hashed release commit
    want = d["integrity"]["lac_fingerprint"]
    assert d["build_matches"] == (bool(want) and want == d["running_fingerprint"])
    assert c.post("/api/security", headers={"X-CSRF-Token": "x"}).status_code in (403, 405)   # no way to run anything
