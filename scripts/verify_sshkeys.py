#!/usr/bin/env python3
"""SSH keys per user (~USER/.ssh/authorized_keys) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_sshkeys.py SERVER_NAME

Fixture user lac-test-key (no ~/.ssh) plus a hand-written key line. A fresh ed25519 key pair is made on the manager.
Before: `ssh -i KEY lac-test-key@node` is refused. sshkey.add → ~/.ssh 700 and authorized_keys 600 owned by the user, the API
lists the key (fingerprint = ssh-keygen -lf) next to the hand-written one; **ssh -i KEY lac-test-key@node id -un works**; the
same key again → no_change; removing the hand-written key → refused (failed: deny); garbage / key with options → invalid;
sshkey.remove → the login is refused again and the hand-written key is still there. Cleanup removes the user and key files.
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

U = "lac-test-key"
T = None
TMP = tempfile.mkdtemp(prefix="lac-test-key-")
KEY = f"{TMP}/id"
KH = os.path.expanduser("~/.local/share/lac/ssh/known_hosts")


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def login():
    r = subprocess.run(["ssh", "-i", KEY, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={KH}",
                        "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8", "-p", str(srv["port"]), f"{U}@{srv['host']}", "id", "-un"],
                       capture_output=True, text=True, timeout=30)
    return r.returncode == 0 and r.stdout.strip() == U, (r.stdout + r.stderr).strip()[-90:]


def keys():
    return c.get(f"/api/users/{U}/keys", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "lac-test-key", "-f", KEY], check=True)
    pub = open(KEY + ".pub").read().strip()
    fp = subprocess.run(["ssh-keygen", "-lf", KEY + ".pub"], capture_output=True, text=True).stdout.split()[1]
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "by-hand", "-f", f"{TMP}/hand"], check=True)
    hand = open(f"{TMP}/hand.pub").read().strip()
    hand_fp = subprocess.run(["ssh-keygen", "-lf", f"{TMP}/hand.pub"], capture_output=True, text=True).stdout.split()[1]
    fixture(["useradd", "-m", "-s", "/bin/bash", U])
    ok, out = login()
    check("before: key login refused", not ok, out)
    do(T, "sshkey.add", {"user": U, "key": hand}, "success", confirm=True, label="(2nd key, to be made hand-written)")
    fixture(["sed", "-i", "/LAC key-/d", f"/home/{U}/.ssh/authorized_keys"])     # strip the markers: now a hand-written line
    do(T, "sshkey.add", {"user": U, "key": pub}, "success", confirm=True)
    st = fixture(["stat", "-c", "%a %U", f"/home/{U}/.ssh", f"/home/{U}/.ssh/authorized_keys"]).stdout.split()
    check("~/.ssh 700, authorized_keys 600, owned by the user", st == ["700", U, "600", U], st)
    k = keys()["keys"]
    check("API lists both, LAC flag right, fingerprints = ssh-keygen -lf",
          {(x["fingerprint"], x["lac"]) for x in k} == {(fp, True), (hand_fp, False)}, [(x["comment"], x["lac"]) for x in k])
    ok, out = login()
    check("after add: ssh -i KEY lac-test-key@node id -un works", ok, out)
    do(T, "sshkey.add", {"user": U, "key": pub}, "no_change", confirm=True, label="(again)")
    do(T, "sshkey.remove", {"user": U, "fingerprint": hand_fp}, "failed", confirm=True, label="(hand-written: deny)")
    do(T, "sshkey.add", {"user": U, "key": "ssh-ed25519 notbase64!"}, "invalid", confirm=True, label="(garbage)")
    do(T, "sshkey.add", {"user": U, "key": 'command="/bin/sh" ' + pub}, "invalid", confirm=True, label="(options)")
    do(T, "sshkey.add", {"user": "lac-test-nobody", "key": pub}, "invalid", confirm=True, label="(unknown user)")
    do(T, "sshkey.remove", {"user": U, "fingerprint": fp}, "success", confirm=True)
    ok, out = login()
    check("after remove: key login refused again", not ok, out)
    check("hand-written key kept", [x["fingerprint"] for x in keys()["keys"]] == [hand_fp])


def cleanup():
    fixture(["sh", "-c", f"loginctl terminate-user {U} 2>/dev/null; sleep 2; pkill -KILL -u {U}; sleep 1; userdel -r {U} 2>/dev/null; true"])   # the test login left a systemd --user session
    subprocess.run(["rm", "-rf", TMP])
    print("   leftovers:", FX.run(["sh", "-c", f"getent passwd {U} | wc -l; ls -d /home/{U} 2>/dev/null | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
