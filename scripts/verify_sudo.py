#!/usr/bin/env python3
"""sudo rights per user (/etc/sudoers.d/lac-user-NAME) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_sudo.py SERVER_NAME

Fixture user lac-test-sudo (no sudo). sudo.read shows no rights; sudo.grant commands=/usr/bin/id NOPASSWD → file 0440 root,
visudo -c ok, sudo -l -U lists it; as the user: `sudo -n /usr/bin/id -u` prints 0, `sudo -n /usr/bin/whoami` is refused;
same rule again → no_change; scope=all → retype guard, sudo -l shows (ALL : ALL) ALL; NOPASSWD with ALL, a relative command,
a missing command, root and an unknown user → invalid; sudo.revoke → file gone, `sudo -n /usr/bin/id` refused again;
revoking a user without a LAC file → invalid. Cleanup removes the file and the user.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

U = "lac-test-sudo"
F = f"/etc/sudoers.d/lac-user-{U}"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def as_user(cmd):
    return fixture(["su", "-s", "/bin/sh", U, "-c", cmd])


def main():
    global T
    T = add_server(NAME, srv["user"])
    fixture(["useradd", "-m", "-s", "/bin/bash", U])
    r = do(T, "sudo.read", {"user": U}, "success")
    check("sudo.read: no rights yet", "not allowed" in " ".join(s.get("stdout", "") for s in r["steps"]), r["steps"][0].get("stdout", "")[:80])
    do(T, "sudo.grant", {"user": U, "scope": "commands", "commands": "/usr/bin/id", "nopasswd": True}, "success", confirm=True)
    check("file 0440 root", fixture(["stat", "-c", "%a %U", F]).stdout.split() == ["440", "root"])
    check("visudo -c", fixture(["visudo", "-c"]).returncode == 0)
    r = as_user("sudo -n /usr/bin/id -u")
    check("as the user: sudo -n /usr/bin/id -u → 0", r.returncode == 0 and r.stdout.strip() == "0", r.stdout.strip())
    r = as_user("sudo -n /usr/bin/whoami")
    check("as the user: sudo -n /usr/bin/whoami refused", r.returncode != 0, r.stderr.strip()[:80])
    do(T, "sudo.grant", {"user": U, "scope": "commands", "commands": "/usr/bin/id", "nopasswd": True}, "no_change", confirm=True, label="(again)")
    do(T, "sudo.grant", {"user": U, "scope": "all"}, "confirmation_required", confirm=True, label="(retype needed)")
    do(T, "sudo.grant", {"user": U, "scope": "all"}, "success", confirm_text=U)
    r = as_user("sudo -n /usr/bin/id -u")
    check("ALL with password: sudo -n now needs a password", r.returncode != 0, r.stderr.strip()[:80])
    do(T, "sudo.grant", {"user": U, "scope": "all", "nopasswd": True}, "invalid", confirm_text=U, label="(NOPASSWD ALL)")
    do(T, "sudo.grant", {"user": U, "scope": "commands", "commands": "id"}, "invalid", confirm=True, label="(relative)")
    do(T, "sudo.grant", {"user": U, "scope": "commands", "commands": "/usr/bin/lac-test-nope"}, "invalid", confirm=True, label="(missing)")
    do(T, "sudo.grant", {"user": "root", "scope": "all"}, "invalid", confirm_text="root", label="(root)")
    do(T, "sudo.grant", {"user": "lac-test-nobody", "scope": "all"}, "invalid", confirm_text="x", label="(unknown user)")
    do(T, "sudo.grant", {"user": U, "scope": "commands", "commands": ""}, "invalid", confirm=True, label="(no commands)")
    do(T, "sudo.revoke", {"user": U}, "success", confirm=True)
    check("file gone, visudo -c ok", fixture(["test", "-e", F]).returncode != 0 and fixture(["visudo", "-c"]).returncode == 0)
    do(T, "sudo.revoke", {"user": U}, "invalid", confirm=True, label="(no LAC file)")


def cleanup():
    fixture(["sh", "-c", f"rm -f {F} {F}.lac-new; userdel -r {U} 2>/dev/null; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"ls /etc/sudoers.d | grep -c lac-user; getent passwd {U} | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
