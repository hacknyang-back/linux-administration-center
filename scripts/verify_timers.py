#!/usr/bin/env python3
"""systemd timers on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_timers.py SERVER_NAME

Calendar check API; bad OnCalendar / relative command refused; timer.add lac-test (OnCalendar=*:*:0/20, User=guru, touch a
file) → enabled/active, next run computed; it really fires (file appears, owned by guru, LastTrigger set, Result=success,
journal has the run); creating it again is refused; timer.run starts the job now; timer.remove deletes both unit files and
systemd forgets the timer.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
F = "/tmp/lac-test-timer-ran"


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def get(url, **params):
    return c.get(url, params=params, headers={"X-LAC-Target": str(T)}).json()


def row():
    return next((r for r in get("/api/cron/timers")["items"] if r["Id"] == "lac-test.timer"), {})


def main():
    global T
    T = add_server(NAME, srv["user"])
    k = get("/api/cron/calendar", expr="Mon..Fri 09:00")
    check("calendar: normalised form", k["ok"] and "Mon..Fri *-*-* 09:00:00" in k["output"], k["output"].splitlines()[1] if k["ok"] else k)
    check("calendar: invalid expression", get("/api/cron/calendar", expr="every tuesday")["ok"] is False)
    do(T, "timer.add", {"name": "test", "on_calendar": "every tuesday", "command": "/usr/bin/true"}, "invalid", confirm=True, label="(bad OnCalendar)")
    do(T, "timer.add", {"name": "test", "on_calendar": "daily", "command": "touch /tmp/x"}, "invalid", confirm=True, label="(relative command)")
    do(T, "timer.add", {"name": "test", "on_calendar": "*:*:0/20", "command": f"/usr/bin/touch {F}", "user": "guru"}, "success", confirm=True)
    r = row()
    check("listed as LAC, → lac-test.service, OnCalendar shown, next run set",
          r.get("lac") and r.get("Triggers") == "lac-test.service" and r.get("calendar") == ["*-*-* *:*:00/20"] and r.get("NextElapseUSecRealtime"), str({k: r.get(k) for k in ("calendar", "NextElapseUSecRealtime")}))
    for _ in range(20):
        if FX.run(["test", "-e", F]).returncode == 0:
            break
        time.sleep(3)
    check("it fired: file exists, owned by guru (User=)", FX.run(["stat", "-c", "%U", F]).stdout.strip() == "guru")
    time.sleep(2)
    r = row()
    check("API: last run set, Result=success", r.get("LastTriggerUSec") and r.get("service", {}).get("Result") == "success", f"{r.get('LastTriggerUSec')} {r.get('service')}")
    j = FX.run(["sh", "-c", "journalctl -u lac-test.service --no-pager -o cat | grep -c 'Finished\\|Deactivated\\|Succeeded'; true"]).stdout.strip()
    check("journal has the runs", j not in ("", "0"), j)
    do(T, "timer.add", {"name": "test", "on_calendar": "daily", "command": "/usr/bin/true", "user": "guru"}, ("failed", "invalid"), confirm=True, label="(exists)")
    fixture(["rm", "-f", F])
    do(T, "timer.run", {"timer": "lac-test.timer"}, "success", confirm=True)
    check("run now: file back", FX.run(["test", "-e", F]).returncode == 0)
    do(T, "timer.remove", {"name": "test"}, "success")
    do(T, "timer.remove", {"name": "test"}, "invalid", label="(gone)")


def cleanup():
    fixture(["sh", "-c", f"systemctl disable --now lac-test.timer 2>/dev/null; rm -f /etc/systemd/system/lac-test.timer /etc/systemd/system/lac-test.service {F}; systemctl daemon-reload; true"])
    print("   leftovers:", FX.run(["sh", "-c", "ls /etc/systemd/system | grep -c lac-test; systemctl is-active mariadb; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
