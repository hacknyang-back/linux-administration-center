#!/usr/bin/env python3
"""process.renice and user.chage on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_renice_chage.py SERVER_NAME

renice: a sleep started as the SSH account; raising its nice runs without sudo, lowering it runs with --become (only root may);
ps -o ni shows each value, the process list API reports it; same value → no_change; bad value refused.
chage: lac-test user; -M/-m/-W/-I/-E written, checked in /etc/shadow (getent) and by `chage -l`; -E -1 removes the expiry;
an expiry date in the past asks for confirmation and really blocks the account (passwd -S / chage -l show it expired);
system account → guarded; nothing set → invalid.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

U = "lac-test-age"
T, PID = None, 0


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def ni():
    return FX.run(["ps", "-o", "ni=", "-p", str(PID)]).stdout.strip()


def main():
    global T, PID
    T = add_server(NAME, srv["user"])

    print("\n== renice")
    PID = int(FX.run(["sh", "-c", "nohup sleep 900 >/dev/null 2>&1 & echo $!"]).stdout.strip())
    r = do(T, "process.renice", {"pid": PID, "nice": 10}, "success", confirm=True, label="(raise own: no sudo)")
    check("ran without --become", not any("--become" in s["display"] or "sudo" in s["display"] for s in r["steps"]), ni())
    r = do(T, "process.renice", {"pid": PID, "nice": -5}, "success", confirm=True, label="(lower: needs root)")
    check("ran with sudo/--become; ps shows -5", any("sudo" in s["display"] or "--become" in s["display"] for s in r["steps"]) and ni() == "-5", ni())
    procs = c.get("/api/processes", headers={"X-LAC-Target": str(T)}).json()
    plist = procs if isinstance(procs, list) else procs.get("processes", procs.get("items", []))
    p = next((x for x in plist if x.get("pid") == PID), {})
    check("process list API reports NI -5", p.get("ni") == "-5", str(p.get("ni")))
    do(T, "process.renice", {"pid": PID, "nice": -5}, "no_change", confirm=True, label="(again)")
    do(T, "process.renice", {"pid": PID, "nice": 25}, "invalid", confirm=True, label="(out of range)")

    print("\n== chage")
    do(T, "user.create", {"username": U}, "success")
    do(T, "user.chage", {"username": U}, "invalid", label="(nothing set)")
    do(T, "user.chage", {"username": U, "max_days": 90, "min_days": 1, "warn_days": 14, "inactive_days": 30, "expire": "2030-06-30"}, "success", confirm=True)
    sh = FX.run(["sudo", "-n", "getent", "shadow", U]).stdout.strip().split(":")
    check("shadow fields 4-8: 1 90 14 30 <2030-06-30>", sh[3:8] == ["1", "90", "14", "30", "22095"], ":".join(sh[3:8]))
    cl = FX.run(["sudo", "-n", "env", "LC_ALL=C", "chage", "-l", U]).stdout
    check("chage -l agrees", "Jun 30, 2030" in cl and "Maximum number of days between password change\t\t: 90" in cl, cl.splitlines()[3] if cl else "")
    do(T, "user.chage", {"username": U, "max_days": 90, "min_days": 1, "warn_days": 14, "inactive_days": 30, "expire": "2030-06-30"}, "success",
       confirm=True, label="(same values: chage has no no_change)")
    do(T, "user.chage", {"username": U, "expire": "-1", "max_days": -1}, "success", confirm=True, label="(-E -1, -M -1)")
    sh = FX.run(["sudo", "-n", "getent", "shadow", U]).stdout.strip().split(":")
    check("expiry and max removed", sh[7] == "" and sh[4] in ("", "-1", "99999"), ":".join(sh[3:8]))
    r = do(T, "user.chage", {"username": U, "expire": "2020-01-01"}, "confirmation_required", label="(past date without confirm)")
    do(T, "user.chage", {"username": U, "expire": "2020-01-01"}, "success", confirm=True)
    cl = FX.run(["sudo", "-n", "env", "LC_ALL=C", "chage", "-l", U]).stdout
    check("account expired (chage -l)", "Account expires\t\t\t\t\t\t: Jan 01, 2020" in cl, [l for l in cl.splitlines() if "Account expires" in l])
    login = FX.run(["sudo", "-n", "sh", "-c", f"su -s /bin/sh -c true {U} </dev/null 2>&1; true"]).stdout
    check("su as the user is refused (account expired)", "expired" in login.lower() or "만료" in login, login.strip()[:100])
    r = do(T, "user.chage", {"username": "daemon", "max_days": 30}, ("confirmation_required", "failed"), label="(system account guarded)")


def cleanup():
    if PID:
        fixture(["kill", str(PID)])
    if T:
        do(T, "user.delete", {"username": U, "remove_home": True}, ("success", "invalid"), confirm=True, confirm_text=U, label="(cleanup)")
    print("   leftovers:", FX.run(["sh", "-c", f"getent passwd {U} | wc -l; ps -eo args | grep -c '[s]leep 900'; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
