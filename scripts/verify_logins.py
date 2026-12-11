#!/usr/bin/env python3
"""Login history (last / lastb) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_logins.py SERVER_NAME

A failed SSH login as a non-existent user from the manager → the API's failed list gains a row for that user from the
manager's address and the per-address count grows; an interactive login (ssh -tt) → the history gains a row for the account
from the manager's address; the parsed row counts equal `sudo lastb` / `last` line counts on the node (same -n).
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, srv, summary  # noqa: E402

KH = os.path.expanduser("~/.local/share/lac/ssh/known_hosts")
KEY = os.path.expanduser("~/.local/share/lac/ssh/id_ed25519")
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def ssh(user, *cmd, tty=False):
    return subprocess.run(["ssh", *(["-tt"] if tty else []), "-i", KEY, "-o", "BatchMode=yes", "-o", f"UserKnownHostsFile={KH}",
                           "-o", "StrictHostKeyChecking=yes", "-p", str(srv["port"]), f"{user}@{srv['host']}", *cmd],
                          capture_output=True, text=True, timeout=30)


def api():
    return c.get("/api/logs/logins?n=200", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    me = FX.run(["sh", "-c", "echo $SSH_CLIENT"]).stdout.split()[0]
    d0 = api()
    check("lastb read through sudo -n", d0["failed_status"]["status"] == "success", d0["failed_status"])
    n0 = dict(d0["by_host"]).get(me, 0)
    ssh("lac-test-nouser", "true")
    d1 = api()
    check("failed: lac-test-nouser from the manager", any(r["user"] == "lac-test-nouser" and r["host"] == me for r in d1["failed"]["rows"]))
    check("per-address count grew", dict(d1["by_host"]).get(me, 0) > n0, f"{n0} → {dict(d1['by_host']).get(me, 0)}")
    t0 = FX.run(["date", "+%Y-%m-%dT%H:%M:%S"]).stdout.strip()
    ssh(srv["user"], "true", tty=True)
    d2 = api()
    new = [r for r in d2["last"]["rows"] if r["host"] == me and r["user"] == srv["user"] and r["start"][:19] >= t0]
    check("history: the interactive login from the manager is the newest row", bool(new) and d2["last"]["rows"][0] in new, new[:1])
    nb = len([ln for ln in FX.run(["sudo", "-n", "lastb", "-i", "-w", "--time-format", "iso", "-n", "200"]).stdout.splitlines()
              if ln.strip() and not ln.startswith("btmp begins")])
    nl = len([ln for ln in FX.run(["last", "-i", "-w", "--time-format", "iso", "-n", "200"]).stdout.splitlines()
              if ln.strip() and not ln.startswith("wtmp begins")])
    check("row counts = CLI line counts", (len(d2["failed"]["rows"]), len(d2["last"]["rows"])) == (nb, nl), f"{len(d2['failed']['rows'])}/{nb} {len(d2['last']['rows'])}/{nl}")


try:
    main()
finally:
    summary()
