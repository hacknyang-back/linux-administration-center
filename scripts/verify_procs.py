#!/usr/bin/env python3
"""Process detail (parent chain, children, systemd unit from cgroup, /proc status/limits) on a registered test node.

usage: .venv/bin/python scripts/verify_procs.py SERVER_NAME

A tree made on the node from the CLI (setsid sh -c 'sleep 900 & sleep 901') → the API shows sh as the sleeps' parent and
both sleeps as sh's children, matching `ps -o ppid=`; mariadbd → mariadb.service with systemd(1) as its parent; a PID that
ended → exists=false. The test processes are ended through LAC (process.kill) and confirmed gone.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, srv, summary  # noqa: E402

T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def det(pid):
    return c.get(f"/api/processes/{pid}", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    FX.run(["sh", "-c", "setsid sh -c 'sleep 900 & sleep 901' >/dev/null 2>&1 < /dev/null & true"])
    time.sleep(1.5)
    sh_pid = int(FX.run(["sh", "-c", "pgrep -f '^sh -c sleep 900 & sleep 901'"]).stdout.split()[0])
    kids = sorted(int(x) for x in FX.run(["pgrep", "-P", str(sh_pid)]).stdout.split())
    d = det(sh_pid)
    check("sh: children = pgrep -P", sorted(x["pid"] for x in d["children"]) == kids and len(kids) == 2, f"{kids}")
    k = det(kids[0])
    check("sleep: parent is sh (= ps -o ppid=)", k["ancestors"][-1]["pid"] == sh_pid == int(FX.run(["ps", "-o", "ppid=", "-p", str(kids[0])]).stdout), str(k["ancestors"][-1]))
    check("sleep: /proc status Name, State S", k["status"]["Name"] == "sleep" and k["status"]["State"].startswith("S"), k["status"]["State"])
    check("limits listed", any(x.startswith("Max open files") for x in k["limits"]))
    m = int(FX.run(["pgrep", "-x", "mariadbd"]).stdout.split()[0])
    md = det(m)
    check("mariadbd → mariadb.service, parent systemd(1)", md["unit"] == "mariadb.service" and md["ancestors"][-1]["pid"] == 1, f"{md['unit']} {md['ancestors'][-1:]}")
    for p in [sh_pid] + kids:
        do(T, "process.kill", {"pid": p, "signal": "TERM"}, ("success",), confirm=True)
    time.sleep(1)
    check("ended process → exists=false", det(kids[0])["exists"] is False)


try:
    main()
finally:
    FX.run(["sh", "-c", "pkill -f '^sh -c sleep 900 & sleep 901'; pkill -x -f 'sleep 900'; pkill -x -f 'sleep 901'; true"])
    print("   leftovers:", FX.run(["sh", "-c", "pgrep -fc 'sleep 90[01]'; true"]).stdout.split())
    summary()
