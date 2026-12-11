#!/usr/bin/env python3
"""Recursive chown / chgrp / chmod (-R) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_tree.py SERVER_NAME

Fixture (root): /srv/lac-test-tree/{a, d1/b, d1/d2/c} root:root 0600/0700 plus a symlink d1/link → /etc/hostname.
chown -R guru:guru → every entry owned by guru (find), the symlink target /etc/hostname still root; chgrp -R adm → all adm;
chmod -R 750 → all 0750; the plan is chown/chgrp/chmod -R through ansible.builtin.command (argv, no shell); a recursive
change needs confirmation; non-recursive still uses ansible.builtin.file.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, do, fixture, srv, summary  # noqa: E402

D = "/srv/lac-test-tree"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def stats():
    return FX.run(["sudo", "-n", "find", D, "!", "-type", "l", "-printf", "%u:%g:%m %p\n"]).stdout.splitlines()


def main():
    global T
    T = add_server(NAME, srv["user"])
    u = srv["user"]
    fixture(["sh", "-c", f"mkdir -p {D}/d1/d2 && touch {D}/a {D}/d1/b {D}/d1/d2/c && ln -s /etc/hostname {D}/d1/link && "
                         f"chown -R root:root {D} && chmod -R 0700 {D} && chmod 0600 {D}/a {D}/d1/b {D}/d1/d2/c"])
    do(T, "file.chown", {"path": D, "owner": u, "group": "", "recursive": True}, "confirmation_required", label="(needs confirm)")
    r = do(T, "file.chown", {"path": D, "owner": u, "group": u, "recursive": True}, "success", confirm=True)
    check("ran chown -R via ansible.builtin.command", "ansible.builtin.command" in r["steps"][0]["display"] and "chown" in r["steps"][0]["display"]
          and "-R" in r["steps"][0]["display"], r["steps"][0]["display"][:140])
    check("find check among the checks", any("find" in x["display"] and x["passed"] for x in r.get("checks", [])))
    s = stats()
    check(f"all {len(s)} entries {u}:{u}", len(s) == 6 and all(x.startswith(f"{u}:{u}:") for x in s), s[:2])
    check("symlink not followed: /etc/hostname still root", FX.run(["stat", "-c", "%U", "/etc/hostname"]).stdout.strip() == "root")
    do(T, "file.chgrp", {"path": D, "group": "adm", "recursive": True}, "success", confirm=True)
    check("all entries group adm", all(x.split(":")[1] == "adm" for x in stats()))
    do(T, "file.chmod", {"path": D, "mode": "750", "recursive": True}, "success", confirm=True)
    check("all entries 750", all(x.split(":")[2].split()[0] == "750" for x in stats()), stats()[:2])
    r = do(T, "file.chmod", {"path": f"{D}/a", "mode": "640", "recursive": False}, "success")
    check("non-recursive still ansible.builtin.file", "ansible.builtin.file" in r["steps"][0]["display"])


def cleanup():
    fixture(["rm", "-rf", D])
    print("   leftovers:", FX.run(["sh", "-c", f"ls -d {D} 2>/dev/null | wc -l; stat -c %U /etc/hostname"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
