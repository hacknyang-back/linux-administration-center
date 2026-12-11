"""Security Assurance areas 09/10: regression tests for the findings fixed on 2026-12-11 (see docs/SECURITY_ASSURANCE_REPORT.md).

All checks are previews (validate → guards → plan); nothing is executed.
"""
import getpass
import os

import pytest

from lac.core import registry as R
from lac.core.executor import LocalExecutor
from lac.core.runner import Runner

R.load_all()
ME = getpass.getuser()


@pytest.fixture
def run():
    return Runner(LocalExecutor())


def levels(p):
    return [g["level"] for g in p.get("guards", [])]


@pytest.mark.parametrize("target", ["/etc/shadow", "/usr/local/libexec/lac/lac-helper", "/etc/passwd"])
@pytest.mark.parametrize("aid,args", [
    ("file.chmod", {"mode": "0644"}),
    ("file.chown", {"owner": ME}),
    ("file.chgrp", {"group": ME}),
    ("acl.set", {"tag": "user", "name": ME, "perms": "rw"}),
])
def test_symlink_into_protected_path_is_denied(run, tmp_path, aid, args, target):
    """SEC-01: a link in a writable folder must not hide a protected target from the guards (the root helper follows it)."""
    link = tmp_path / "innocent"
    link.symlink_to(target)
    p = run.preview(aid, {"path": str(link), **args})
    assert p["ok"] and "deny" in levels(p), (aid, target, p)


def test_symlinked_parent_dir_is_resolved_for_delete_and_rename(run, tmp_path):
    (tmp_path / "etc").symlink_to("/etc")
    for aid, args in [("file.delete", {}), ("file.rename", {"target": str(tmp_path / "x")})]:
        p = run.preview(aid, {"path": str(tmp_path / "etc" / "passwd"), **args})
        assert not p["ok"] or "deny" in levels(p) or "retype" in levels(p), (aid, p)


def test_harmless_links_still_work(run, tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("x")
    (tmp_path / "ln").symlink_to(real)
    p = run.preview("file.chmod", {"path": str(tmp_path / "ln"), "mode": "0640"})
    assert p["ok"] and "deny" not in levels(p), p
    # deleting a link that POINTS at a protected file removes only the link: allowed (with the usual confirm)
    (tmp_path / "toshadow").symlink_to("/etc/shadow")
    p = run.preview("file.delete", {"path": str(tmp_path / "toshadow")})
    assert p["ok"] and "deny" not in levels(p), p


@pytest.mark.parametrize("aid,args,field", [
    ("nfs.mount", {"server": "-oexec", "export": "/srv", "mountpoint": "/mnt/lac-test"}, "server"),     # SEC-02 mount option injection
    ("nfs.mount", {"server": "--help", "export": "/srv", "mountpoint": "/mnt/lac-test"}, "server"),
    ("firewall.rule_add", {"rule": "allow", "port": "9999", "proto": "tcp", "comment": "--datadir=/tmp/x"}, "comment"),   # SEC-03 ufw scans every argv
    ("firewall.rule_add", {"rule": "allow", "port": "9999", "proto": "tcp", "comment": " -x"}, "comment"),
    ("user.create", {"username": "lac-test-zz", "comment": "a\rb"}, "comment"),         # SEC-04 control characters
    ("user.create", {"username": "lac-test-zz", "comment": "a\x1b[31mb"}, "comment"),
])
def test_argument_injection_is_refused(run, aid, args, field):
    p = run.preview(aid, args)
    assert not p["ok"] and p["field"] == field, p


def test_nfs_export_client_cannot_start_with_dash():
    from lac.core.actions import nfs
    from lac.core import validators as V
    with pytest.raises(V.ValidationError):
        nfs._clients(["-rf"], None)
    assert nfs._clients(["192.168.111.0/24", "*.lab", "*"], None) == ["192.168.111.0/24", "*.lab", "*"]


def test_valid_values_still_accepted(run):
    p = run.preview("firewall.rule_add", {"rule": "allow", "port": "9999", "proto": "tcp", "comment": "lac-test web"})
    assert p["ok"], p
    p = run.preview("nfs.mount", {"server": "192.168.111.20", "export": "/srv", "mountpoint": "/mnt/lac-test"})
    assert p["ok"] or p["field"] != "server", p


def test_outdated_helper_is_refused_but_auto_rollback_still_reverts(tmp_path):
    """SEC-05: a helper whose core version differs from the app must not run old checks as root."""
    from lac.core.audit import AuditLog

    class Ex(LocalExecutor):
        sent = []
        def helper_available(self): return True
        def helper(self, req, timeout=0):
            if req.get("op") == "ping":
                return {"ok": True, "version": "old-version"}
            Ex.sent.append(req)
            return {"ok": True, "steps_ok": True, "steps": [], "checks": []}

    r = Runner(Ex(), AuditLog(tmp_path / "a.db"), ME, str(tmp_path / "s"), None)
    args = {"path": "/etc/hostname", "mode": "0600"}          # privileged (root-owned): needs the helper; never executed here
    res = r.run("file.chmod", args, confirm=True, confirm_text="hostname", actor="t", source="web").to_dict()
    assert res["status"] == "permission_required" and "does not match" in res["message"] and not Ex.sent, res
    r.run("file.chmod", args, confirm=True, confirm_text="hostname", actor="t", source="auto-rollback")
    assert Ex.sent, "an armed auto-rollback must still be able to revert"
