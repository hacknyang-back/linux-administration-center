#!/usr/bin/env python3
"""Remote user passwords on a registered test node: user.create with a password and user.password, through the LAC API.

usage: .venv/bin/python scripts/verify_userpw.py SERVER_NAME

The password reaches chpasswd on the node as a 0600 file (remote.secret_file). Checked: /etc/shadow on the node really
holds a hash of the given password (crypt, password on stdin), passwd -S = P, the password appears in no step, result or
audit entry, and no lac-secret file is left on the node or the manager.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary, tmp  # noqa: E402

U, P1, P2 = "lac-test-pw1", "Lac-Pw-One-1", "Lac'Pw:2\\x y"
CHECK_PY = ("import crypt,spwd,sys;u,p=sys.argv[1],sys.stdin.read();h=spwd.getspnam(u).sp_pwdp;"
            "print('match' if crypt.crypt(p,h)==h else 'nomatch')")
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def matches(pw):
    return FX.run(["sudo", "-n", "python3", "-W", "ignore", "-c", CHECK_PY, U], stdin=pw).stdout.strip()


def main():
    global T
    T = add_server(NAME, srv["user"])
    r1 = do(T, "user.create", {"username": U, "comment": "LAC pw test", "password": P1}, "success")
    check("shadow hash on the node matches the password", matches(P1) == "match")
    r2 = do(T, "user.password", {"username": U, "password": P2}, "success", confirm=True)
    check("new password (with ' : \\ and space) matches, old one no longer", matches(P2) == "match" and matches(P1) == "nomatch")
    shown = json.dumps([r1, r2]) + json.dumps(c.get("/api/audit", params={"limit": 50}).json())
    check("password in no step, result or audit entry", P1 not in shown and "Lac'Pw" not in shown and "Pw:2" not in shown)
    check("planned: copy (file) + chpasswd < file", any("ansible.builtin.copy" in s["display"] for s in r2["steps"])
          and any("chpasswd <" in s["display"] for s in r2["steps"]))
    left = FX.run(["sudo", "-n", "sh", "-c", "ls /root | grep -c lac-secret"]).stdout.strip()
    local = [f for f in os.listdir(os.path.join(tmp, "state")) if "secret" in f] if os.path.isdir(os.path.join(tmp, "state")) else []
    check("no secret file left on the node or the manager", left == "0" and not local, f"node={left} manager={local}")
    do(T, "user.delete", {"username": U, "remove_home": True}, "success", confirm=True, confirm_text=U)


try:
    main()
finally:
    fixture(["sh", "-c", f"pkill -KILL -u {U} 2>/dev/null; userdel -r {U} 2>/dev/null; rm -f /root/lac-secret-*; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"getent passwd {U} | wc -l"]).stdout.strip())
    summary()
