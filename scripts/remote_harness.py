#!/usr/bin/env python3
"""Shared harness for scripts/verify_*.py: a scratch LAC (own admin + audit DB) that manages a registered node over the
real SSH/Ansible path through the HTTP API, exactly as the GUI does.

usage: .venv/bin/python scripts/verify_remote.py SERVER_NAME

- Uses the LAC SSH key and the host keys the admin already trusted for SERVER_NAME in the real inventory; the run
  itself happens in a throwaway data dir (own admin, own audit DB), so the real LAC data is not touched.
- Changes only lac-test-* objects on the node (users, groups, /tmp/lac-test-remote, lac-test-sleep.service, the
  'hello' package) and removes them at the end, also on failure. Nothing else on the node is changed.
- Fixture steps that LAC has no action for (installing the harmless test unit, the no-sudo account's authorized_keys,
  a sleep process to signal, cleanup of the test dir) run over the same SSH connection and are printed as FIXTURE.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from lac.config import load_settings, settings  # noqa: E402
from lac.core.executor import LocalExecutor  # noqa: E402
from lac.core.inventory import Inventory, parse_keyscan  # noqa: E402
from lac.core.remote import SSHExecutor  # noqa: E402

NAME = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
REAL = settings()
real_inv = Inventory(REAL.data_dir, REAL.ansible_bin)
srv = next((x for x in real_inv.list() if x["name"] == NAME), None) or sys.exit(f"{NAME} is not registered")
trusted = {k["fingerprint"] for k in parse_keyscan(srv["host_keys"])} or sys.exit(f"{NAME} has no trusted host key")

tmp = tempfile.mkdtemp(prefix="lac-test-remote-")
os.environ["LAC_DATA_DIR"] = tmp
os.makedirs(f"{tmp}/ssh", mode=0o700)
for f in ("id_ed25519", "id_ed25519.pub"):        # the LAC key is referenced, not copied
    os.symlink(f"{REAL.data_dir}/ssh/{f}", f"{tmp}/ssh/{f}")
S = load_settings()
S.helper_path = "/nonexistent/lac-helper"        # remote runs never use the local helper
S.rollback_seconds = 60                          # short on-target auto-rollback window for the firewall tests
c = TestClient(__import__("lac.web.app", fromlist=["create_app"]).create_app(S), base_url=f"http://127.0.0.1:{S.port}")
c.headers["X-CSRF-Token"] = c.post("/api/setup", json={"username": "admin", "password": "Lac-Remote-Verify-1"}).json()["csrf"]

RESULTS, AUDITED = [], []
FX = SSHExecutor(srv, real_inv, LocalExecutor(REAL.helper_path))


def fixture(argv, sudo=True):
    r = FX.run((["sudo", "-n", "--"] if sudo else []) + argv)
    print(f"   FIXTURE {r.display}  -> rc={r.returncode}")
    return r


def add_server(name, user):
    s = c.post("/api/servers", json={"name": name, "host": srv["host"], "port": srv["port"], "user": user,
                                     "role": "test", "note": f"verify_remote.py ({NAME})"}).json()
    scan = c.post(f"/api/servers/{s['id']}/hostkey/scan").json()
    fps = [k["fingerprint"] for k in scan["keys"] if k["fingerprint"] in trusted]   # compare with the admin-trusted keys
    assert fps, "scanned host keys do not match the trusted ones"
    assert c.post(f"/api/servers/{s['id']}/hostkey/trust", json={"fingerprints": fps}).json()["ok"]
    return s["id"]


def do(target, action, args, want, confirm=False, confirm_text=None, label=""):
    body = {"args": args, "confirm": confirm or bool(confirm_text), "confirm_text": confirm_text}
    r = c.post(f"/api/actions/{action}/run", json=body, headers={"X-LAC-Target": str(target)}).json()
    st = r.get("status")
    ok = st in (want if isinstance(want, tuple) else (want,)) and (st not in ("success", "no_change") or r.get("verified") is not False)
    step = (r.get("steps") or [{}])[0].get("display", "")
    checks = " ; ".join(f"{'✓' if x['passed'] else '✗'} {x['display']}" for x in r.get("checks", []))
    print(f"{'OK  ' if ok else 'FAIL'} {action:22s} {label:24s} {st:20s} verified={r.get('verified')} audit={r.get('audit_id')}")
    print(f"     ran : {step[:230]}")
    if r.get("cli_equivalent"):
        print(f"     cli : {' && '.join(r['cli_equivalent'])[:200]}")
    if checks:
        print(f"     check: {checks[:300]}")
    if r.get("message") and st != "success":
        print(f"     msg : {r['message'][:200]}")
    RESULTS.append(ok)
    if r.get("audit_id"):
        AUDITED.append((r["audit_id"], action, st))
    return r


def summary():
    audit = c.get("/api/audit", params={"limit": 500}).json()["items"]
    rows = {a["id"]: a for a in audit}
    good = all(rows.get(i, {}).get("action") == a and rows[i].get("status") == s and rows[i].get("target") for i, a, s in AUDITED)
    targets = sorted({rows[i]["target"] for i, _, _ in AUDITED if i in rows})
    print(f"\naudit: {len(AUDITED)} audited runs, rows match action/status/target: {good}; targets {targets}")
    RESULTS.append(good)
    print(f"{sum(RESULTS)}/{len(RESULTS)} checks OK  (scratch data dir {tmp})")
