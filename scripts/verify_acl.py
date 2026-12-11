#!/usr/bin/env python3
"""POSIX ACLs on a registered test node through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_acl.py SERVER_NAME

Uses /tmp/lac-test-acl (root-owned dir, so changes go through sudo/--become) and the accounts lac-test-a1, lac-test-a2.
  1. CLI -> GUI: an entry set with setfacl over SSH shows in GET /api/files/detail (acl_entries),
  2. GUI: acl.set (user, group, mask, default), acl.remove, acl.clear — each re-read with getfacl on the node,
  3./4. access really follows the ACL: lac-test-a1 cannot read, can read after acl.set, mask r-- limits rw to r
     ("effective"), a file created in the dir inherits the default ACL, acl.remove takes the access away again,
  5. guards: default ACL on a file refused, unknown user refused, bad perms refused.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

D, U1, U2 = "/tmp/lac-test-acl", "lac-test-a1", "lac-test-a2"
F = f"{D}/secret.txt"
T = None


def detail(path):
    return c.get("/api/files/detail", params={"path": path}, headers={"X-LAC-Target": str(T)}).json()


def entry(path, label):
    return next((e for e in detail(path).get("acl_entries") or [] if (e["scope"] == "default") * "default:" + f"{e['tag']}:{e['name']}" == label), None)


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def can(user, argv):
    return FX.run(["sudo", "-n", "--", "sudo", "-u", user, *argv]).returncode == 0


def main():
    global T
    T = add_server(NAME, srv["user"])
    print("\n== setup (users through LAC, root-owned test dir as FIXTURE)")
    do(T, "user.create", {"username": U1, "comment": "LAC acl test"}, "success")
    do(T, "user.create", {"username": U2, "comment": "LAC acl test"}, "success")
    fixture(["sh", "-c", f"install -d -o root -g root -m 0755 {D} && echo top-secret > {F} && chmod 0640 {F}"])
    check("baseline: lac-test-a1 cannot read", not can(U1, ["cat", F]))
    check("no extended ACL shown", not any(e["name"] for e in detail(F).get("acl_entries", [])))

    print("\n== 1. CLI -> GUI")
    fixture(["setfacl", "-m", f"u:{U2}:r--", F])
    e = entry(F, f"user:{U2}")
    check("setfacl from the CLI shown", e and e["perms"] == "r--", str(e))

    print("\n== 2./4. GUI changes and real access")
    do(T, "acl.set", {"path": D, "tag": "user", "name": U1, "perms": "rx"}, "success")
    do(T, "acl.set", {"path": F, "tag": "user", "name": U1, "perms": "rw"}, "success")
    check("lac-test-a1 can read now", can(U1, ["cat", F]))
    do(T, "acl.set", {"path": F, "tag": "mask", "name": "", "perms": "r"}, "success")
    e = entry(F, f"user:{U1}")
    check("mask r-- -> effective r-- shown", e and e["perms"] == "rw-" and e["effective"] == "r--", str(e))
    check("write really blocked by the mask", not can(U1, ["sh", "-c", f"echo x >> {F}"]))
    do(T, "acl.set", {"path": D, "tag": "group", "name": U2, "perms": "r-x", "default": True}, "success")
    fixture(["sh", "-c", f"echo new > {D}/new.txt"])
    e = entry(f"{D}/new.txt", f"group:{U2}")
    check("new file inherits the default ACL", e is not None, str(e))
    do(T, "acl.remove", {"path": F, "tag": "user", "name": U1}, "success")
    check("access gone after acl.remove", not can(U1, ["cat", F]))
    do(T, "acl.set", {"path": F, "tag": "user", "name": U2, "perms": "r--"}, "no_change", label="(same again)")

    print("\n== guards")
    do(T, "acl.set", {"path": F, "tag": "user", "name": U1, "perms": "r", "default": True}, "failed", label="(default on a file)")
    do(T, "acl.set", {"path": F, "tag": "user", "name": "nosuchuser-lac", "perms": "r"}, ("invalid", "failed"), label="(unknown user)")
    do(T, "acl.set", {"path": F, "tag": "user", "name": U1, "perms": "rwz"}, "invalid", label="(bad perms)")

    print("\n== clear")
    do(T, "acl.clear", {"path": D}, "success", confirm=True)
    do(T, "acl.clear", {"path": F}, "success", confirm=True)
    check("only owner/group/other left", not any(e["name"] or e["tag"] == "mask" or e["scope"] == "default"
                                                for e in detail(D).get("acl_entries", []) + detail(F).get("acl_entries", [])))


def cleanup():
    fixture(["sh", "-c", f"rm -rf {D}; for u in {U1} {U2}; do pkill -KILL -u $u 2>/dev/null; userdel -r $u 2>/dev/null; "
                         "groupdel $u 2>/dev/null; done; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"getent passwd {U1} {U2} | wc -l; test -e {D} && echo dir || echo nodir"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
