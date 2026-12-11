"""Phase 4 remote management against a REAL OpenSSH server.

The target is a non-root sshd started on 127.0.0.1:<free port> for this test only (its own host key and
authorized_keys under tmp_path). It is the same machine, so this proves the SSH/Ansible/verification path,
not multi-machine behaviour. System SSH configuration and ~/.ssh are not touched.
"""
import getpass
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lac.core import inventory as I
from lac.core import validators as V

ROOT = Path(__file__).resolve().parent.parent
ANSIBLE = ROOT / ".venv-ansible/bin/ansible"
USER = getpass.getuser()


def test_validate_server_rejects_injection_and_reserved():
    ok = I.validate_server({"name": "web-01", "host": "10.0.0.5", "user": "lac", "role": "web"})
    assert ok["port"] == 22 and ok["role"] == "WEB"
    for bad in ({"name": "local", "host": "h", "user": "u"}, {"name": "a", "host": "-oProxyCommand=x", "user": "u"},
                {"name": "a", "host": "h", "user": "-l"}, {"name": "a b", "host": "h", "user": "u"},
                {"name": "a", "host": "h", "user": "u", "port": 70000}):
        with pytest.raises(V.ValidationError):
            I.validate_server(bad)


def test_ansible_outcome_command_form():
    from lac.core.remote import ansible_outcome
    assert ansible_outcome("db | CHANGED | rc=0 >>\n")["state"] == "changed"
    o = ansible_outcome("db | FAILED | rc=1 >>\ngpasswd: permission denied\nnon-zero return code")
    assert o["state"] == "failed" and not o["changed"] and "permission denied" in o["msg"]
    assert ansible_outcome('db | SUCCESS => {"changed": false}')["changed"] is False
    o = ansible_outcome('db | FAILED! => {"changed": false, "module_stdout": "", "module_stderr": "sudo: a password is required\\n", '
                        '"msg": "MODULE FAILURE\\nSee stdout/stderr for the exact error", "rc": 1}')
    assert o["state"] == "failed" and "a password is required" in o["msg"]
    assert ansible_outcome('db | CHANGED => {\n    "changed": true\n}')["changed"] is True


def test_fingerprint_matches_ssh_keygen(tmp_path):
    k = tmp_path / "k"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(k)], check=True)
    line = k.with_suffix(".pub").read_text()
    want = subprocess.run(["ssh-keygen", "-lf", str(k.with_suffix(".pub"))], capture_output=True, text=True).stdout.split()[1]
    assert I.parse_keyscan("host " + line)[0]["fingerprint"] == want


@pytest.fixture
def sshd(tmp_path):
    if not os.path.exists("/usr/sbin/sshd"):
        pytest.skip("openssh-server not installed")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    d = tmp_path / "sshd"
    d.mkdir()
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "hostkey")], check=True)
    ak = d / "authorized_keys"
    ak.touch(mode=0o600)
    (d / "config").write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {d / 'hostkey'}\nPidFile {d / 'pid'}\n"
                              f"AuthorizedKeysFile {ak}\nUsePAM no\nPasswordAuthentication no\nKbdInteractiveAuthentication no\n"
                              "StrictModes no\n")
    subprocess.run(["/usr/sbin/sshd", "-f", str(d / "config"), "-E", str(d / "log")], check=True)
    for _ in range(50):
        if (d / "pid").exists():
            break
        time.sleep(0.1)
    yield {"port": port, "authorized_keys": ak}
    os.kill(int((d / "pid").read_text()), 15)


@pytest.fixture
def client(tmp_data):
    from lac.config import load_settings
    from lac.web.app import create_app
    s = load_settings()
    s.helper_path = "/nonexistent/lac-helper"
    s.ansible_bin = str(ANSIBLE)
    c = TestClient(create_app(s), base_url="http://127.0.0.1:8000")
    r = c.post("/api/setup", json={"username": "admin", "password": "Test-Password-1"})
    c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c


def test_remote_flow_over_real_ssh(client, sshd, tmp_path):
    c = client
    srv = c.post("/api/servers", json={"name": "lac-test-loop", "host": "127.0.0.1", "port": sshd["port"], "user": USER,
                                       "role": "dev"}).json()
    sid = srv["id"]
    assert srv["status"] == "new"                                   # registered != connected
    key = c.post("/api/servers/key").json()
    assert key["status"] == "success" and key["public_key"].startswith("ssh-ed25519 ")
    sshd["authorized_keys"].write_text(key["public_key"] + "\n")

    r = c.post(f"/api/servers/{sid}/test").json()                   # host key not trusted yet -> refused
    assert r["status"] == "failed" and r["data"]["status"] == "host_key_unknown"

    scan = c.post(f"/api/servers/{sid}/hostkey/scan").json()
    fps = [k["fingerprint"] for k in scan["keys"]]
    assert fps and not any(k["trusted"] for k in scan["keys"])
    assert c.post(f"/api/servers/{sid}/hostkey/trust", json={"fingerprints": ["SHA256:wrong"]}).status_code == 409
    assert c.post(f"/api/servers/{sid}/hostkey/trust", json={"fingerprints": fps}).json()["ok"]

    r = c.post(f"/api/servers/{sid}/test").json()
    assert r["data"]["status"] == "ok", r
    assert r["data"]["facts"]["info"]["hostname"] == socket.gethostname()
    assert r["data"]["become"] in ("yes", "no")
    if ANSIBLE.exists():
        assert r["data"]["ansible"] == "ok" and r["status"] == "success"
    row = c.get("/api/servers").json()["items"][0]
    assert row["status"] == "ok" and row["last_ok_at"] and row["facts"]

    h = {"X-LAC-Target": str(sid)}
    assert c.get("/api/lac-test-local-only", headers=h).status_code == 409   # outside REMOTE_OK: never answered for a remote target
    assert c.get("/api/luks/dump", params={"device": "/dev/loop0"}, headers=h).json()["status"] in ("invalid", "permission_required")  # read on the target
    assert c.get("/api/servers", headers=h).status_code == 200
    assert c.get("/api/services", headers={"X-LAC-Target": "999"}).status_code == 404
    d = c.get("/api/dashboard", headers=h).json()
    assert d["latest"] is not None and any(x.startswith("ssh -p") for x in d["_source"])
    sv = c.get("/api/services", headers=h).json()
    assert sv["items"] and all(x.startswith("ssh ") for x in sv["_source"])

    # users / groups / files / processes / ports read on the target over SSH
    u = c.get("/api/users", headers=h).json()
    assert any(x["name"] == USER for x in u["users"]) and all(x.startswith("ssh ") for x in u["_source"])
    g = c.get("/api/groups", headers=h).json()
    assert g["groups"] and all(x.startswith("ssh ") for x in g["_source"])
    (tmp_path / "lac-test-f").write_text("x")
    f = c.get("/api/files", params={"path": str(tmp_path)}, headers=h).json()
    assert any(e["name"] == "lac-test-f" for e in f["entries"]) and all(x.startswith("ssh ") for x in f["_source"])
    fd = c.get("/api/files/detail", params={"path": str(tmp_path / "lac-test-f")}, headers=h).json()
    assert fd["_source"] and all(x.startswith("ssh ") for x in fd["_source"])
    procs = c.get("/api/processes", headers=h).json()
    assert any(p["comm"] == "sshd" for p in procs["items"]) and procs["_source"][0].startswith("ssh ")
    ports = c.get("/api/ports", headers=h).json()
    assert any(x["port"] == str(sshd["port"]) for x in ports["listening"])
    pv = c.post("/api/actions/storage.read_ports/preview", json={"args": {}}, headers=h).json()
    assert pv["ok"] and pv["privileged"] and "sudo -n -- ss" in pv["planned"][0]["display"]   # root read = sudo -n over SSH

    if not ANSIBLE.exists():
        return
    # group / owner previews: Ansible modules with --become, CLI equivalent from the local plan
    p = c.post("/api/actions/group.create/preview", json={"args": {"group": "lac-test-rg"}}, headers=h).json()
    assert p["ok"] and "ansible.builtin.group" in p["planned"][0]["display"] and "--become" in p["planned"][0]["display"]
    assert p["cli_equivalent"] == ["sudo groupadd -- lac-test-rg"]
    p = c.post("/api/actions/group.remove_member/preview", json={"args": {"group": "adm", "username": USER}}, headers=h).json()
    assert not p["ok"] or "ansible.builtin.command" in p["planned"][0]["display"]
    # chgrp to a group the SSH account belongs to: no sudo needed -> real success path
    mine = [x for x in subprocess.run(["id", "-nG"], capture_output=True, text=True).stdout.split() if x != USER]
    if mine:
        r = c.post("/api/actions/file.chgrp/run", json={"args": {"path": str(tmp_path / "lac-test-f"), "group": mine[0]}},
                   headers=h).json()
        assert r["status"] == "success" and r["verified"] and "--become" not in r["steps"][0]["display"], (r["message"], r["steps"][0]["stdout"][-600:], r["steps"][0]["display"])
    # kill a process the SSH account owns: ansible.builtin.command argv (no shell), verified via /proc on the target
    pid = int(subprocess.run(["sh", "-c", "sleep 300 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True).stdout)
    try:      # orphaned (re-parented), so it is reaped and really leaves /proc
        r = c.post("/api/actions/process.kill/run", json={"args": {"pid": pid, "signal": "TERM"}, "confirm": True},
                   headers=h).json()
        assert r["status"] == "success" and r["verified"] and "ansible.builtin.command" in r["steps"][0]["display"], r
        assert not os.path.exists(f"/proc/{pid}")
    finally:
        subprocess.run(["kill", "-9", str(pid)], capture_output=True)
    path = str(tmp_path / "lac-test-remote-dir")
    p = c.post("/api/actions/file.mkdir/preview", json={"args": {"path": path}}, headers=h).json()
    assert p["ok"] and p["target"] == "lac-test-loop" and "ansible.builtin.file" in p["planned"][0]["display"]
    assert p["cli_equivalent"] == [f"mkdir -- {path}"]
    r = c.post("/api/actions/file.mkdir/run", json={"args": {"path": path}}, headers=h).json()
    assert r["status"] == "success" and r["verified"] and r["target"] == "lac-test-loop", r
    assert r["checks"][0]["display"].startswith("stat ") and os.path.isdir(path)
    r = c.post("/api/actions/file.chmod/run", json={"args": {"path": path, "mode": "0750"}}, headers=h).json()
    assert r["status"] == "success" and r["verified"] and oct(os.stat(path).st_mode & 0o777) == "0o750"
    r = c.post("/api/actions/file.chmod/run", json={"args": {"path": path, "mode": "u+x"}}, headers=h).json()
    assert r["status"] == "no_change" and r["verified"], r       # idempotent: Ansible reports changed=false
    audit = c.get("/api/audit", params={"limit": 5}).json()["items"]
    assert audit[0]["target"] == "lac-test-loop" and audit[0]["action"] == "file.chmod"
    r = c.post("/api/actions/user.password/preview", json={"args": {"username": USER, "password": "x-Secret-1"}}, headers=h).json()
    assert r["ok"] and "x-Secret-1" not in str(r)                   # remote plan: password only via a 0600 file, never shown
    r = c.post("/api/actions/user.create/preview", json={"args": {"username": "lac-test-x", "password": "x-Secret-1"}}, headers=h).json()
    assert r["ok"] and "x-Secret-1" not in str(r) and any("ansible.builtin.copy" in p["display"] for p in r["planned"])
    r = c.post("/api/actions/user.create/preview", json={"args": {"username": "lac-test-x"}}, headers=h).json()
    assert r["ok"] and "ansible.builtin.user" in r["planned"][0]["display"] and "x-Secret" not in str(r)

    if subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode != 0:
        r = c.post("/api/actions/service.restart/run", json={"args": {"unit": "cron.service"}, "confirm": True, "confirm_text": "cron.service"}, headers=h).json()
        assert r["status"] == "permission_required" and "--become" in r["steps"][0]["display"], r
    shutil.rmtree(path, ignore_errors=True)


class _FakeInv:
    ansible_bin = "/usr/bin/ansible"
    inventory_file = "/x/inventory.ini"
    ansible_cfg = "/x/ansible.cfg"


class _FakeEx:
    remote = True
    target = "node1"
    address = "u@h:22"
    user = "u"
    server = {"id": 1, "name": "node1", "port": 22}
    inv = _FakeInv()


def test_remote_crontab_empty_content_removes_instead_of_hanging():
    from types import SimpleNamespace
    from lac.core.actions.scheduler import _remote_write
    ctx = SimpleNamespace(executor=_FakeEx(), app_user="u")
    steps = _remote_write({"user": "u"}, ctx, "")           # Ansible sends no stdin for "" -> `crontab -` would wait forever
    assert '"-r"' in steps[0].display and "stdin" not in steps[0].display
    steps = _remote_write({"user": "other"}, ctx, "* * * * * /bin/true\n")
    assert '"stdin": "* * * * * /bin/true\\n"' in steps[0].display and "--become" in steps[0].argv


def test_remote_rollback_items_are_not_timed_locally(tmp_path):
    from lac.core.rollback import RollbackManager
    rb = RollbackManager(tmp_path)
    info = rb.arm_remote("abc123abc123", {"id": 7, "name": "node1"}, "lac-rollback-abc123abc123", 30, "Add UFW rule", "admin",
                         "firewall.rule_delete_spec")
    assert info["remote"] == "node1" and not rb.timers                # the target's systemd timer does the restore
    rb2 = RollbackManager(tmp_path)
    rb2.attach(runner=None)                                           # restart: remote items are not rescheduled here
    assert not rb2.timers and rb2.pending()[0]["remote"] == "node1"
    rb2.forget("abc123abc123", "kept")
    assert rb2.pending() == [] and rb2.history[-1]["status"] == "kept"


def test_rollback_routes_answer_for_unknown_id(client):
    for op in ("confirm", "revert"):
        r = client.post(f"/api/rollbacks/nope/{op}")
        assert r.status_code == 200 and r.json()["ok"] is False


def test_topology_configured_vs_tested():
    from lac.core.queries import topology as QT
    from lac.core.models import ExecResult
    srv = [{"id": 1, "name": "w1", "host": "10.0.0.1", "role": "WEB", "status": "ok"},
           {"id": 2, "name": "d1", "host": "10.0.0.3", "role": "DB", "status": "ok"},
           {"id": 3, "name": "g1", "host": "10.0.0.9", "role": "GENERAL", "status": "ok"}]
    topo = QT.configured(srv)
    assert topo["tiers"] == ["WEB", "DB"] and [(e["from"], e["to"]) for e in topo["edges"]] == [("client", 1), (1, 2)]
    assert all("state" not in e for e in topo["edges"])                  # configured only: never "ok" without a test

    class Ex:
        def which(self, name):
            return None                                   # no curl: the HTTP application check is skipped, TCP result stands

        def run(self, argv, timeout=60):
            assert argv[:4] == ["timeout", "5", "bash", "-c"] and argv[4] == QT.TCP_PROBE   # host/port only as $0/$1
            return ExecResult("exec", " ".join(argv), argv, 0 if argv[-1] == "80" else 1, "", "Connection refused")

    def ex_for(src):
        if src != "client":
            raise RuntimeError("unreachable")
        return Ex()
    out = QT.check(srv, {"DB": 3306}, ex_for)
    st = {(e["from"], e["to"]): e["state"] for e in out["edges"]}
    assert st == {("client", 1): "ok", (1, 2): "untested"}
    assert out["edges"][0]["app"]["state"] == "skip"
    out = QT.check(srv, {"WEB": 81}, lambda src: Ex())
    assert {e["state"] for e in out["edges"]} == {"fail"} and out["edges"][0]["detail"] == "Connection refused"


def test_rollback_ids_from_url_are_not_paths(tmp_path):
    from lac.core.rollback import RollbackManager
    (tmp_path / "secret.json").write_text('{"remote": {"id": 1}}')
    rb = RollbackManager(tmp_path / "rollbacks")
    assert rb.get("../secret") is None and rb.get("..") is None
    rb.forget("../secret", "kept")
    assert (tmp_path / "secret.json").exists()


def test_changed_host_key_blocks_the_connection(client, sshd, tmp_path):
    """Security Assurance area 10: a server whose host key changes after it was trusted (MITM / reinstall) is refused
    by SSH and by every remote read — no silent re-trust, no data from the impostor."""
    c = client
    sid = c.post("/api/servers", json={"name": "lac-test-mitm", "host": "127.0.0.1", "port": sshd["port"], "user": USER,
                                       "role": "dev"}).json()["id"]
    sshd["authorized_keys"].write_text(c.post("/api/servers/key").json()["public_key"] + "\n")
    fps = [k["fingerprint"] for k in c.post(f"/api/servers/{sid}/hostkey/scan").json()["keys"]]
    assert c.post(f"/api/servers/{sid}/hostkey/trust", json={"fingerprints": fps}).json()["ok"]
    assert c.post(f"/api/servers/{sid}/test").json()["data"]["status"] == "ok"

    d = sshd["authorized_keys"].parent                       # the impostor: same address/port, new host key
    pid = int((d / "pid").read_text())
    (d / "hostkey").unlink()
    (d / "hostkey.pub").unlink()
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / "hostkey")], check=True)
    os.kill(pid, 1)                                          # SIGHUP: sshd re-execs and loads the new key
    time.sleep(1.5)
    subprocess.run(["ssh", "-O", "exit", "-o", f"ControlPath={I.runtime_dir()}/%C", "-p", str(sshd["port"]), f"{USER}@127.0.0.1"],
                   capture_output=True)                     # drop a cached master connection so the next login is new

    r = c.post(f"/api/servers/{sid}/test").json()
    assert r["status"] == "failed" and r["data"]["status"] in ("host_key_changed", "host_key_unknown"), r
    h = {"X-LAC-Target": str(sid)}
    resp = c.get("/api/users", headers=h)
    assert resp.status_code == 502 and "users" not in resp.json(), resp.text[:200]
    scan = c.post(f"/api/servers/{sid}/hostkey/scan").json()
    assert not any(k["trusted"] for k in scan["keys"])     # the new key is not silently trusted
