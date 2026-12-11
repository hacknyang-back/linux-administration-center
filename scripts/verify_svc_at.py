#!/usr/bin/env python3
"""service.mask/unmask, service.set_default and at jobs on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_svc_at.py SERVER_NAME

mask: lac-test unit; mask → is-enabled "masked", the services list shows it, start is refused by systemd; unmask → starts.
set-default: switch to the other target and back (get-default checked; no reboot). at: package installed through LAC;
a job `now + 1 minute` really runs (its file appears) and leaves atq; a second job is removed with atrm; bad time refused.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

UNIT = "lac-test-mask.service"
T, was_at, tgt0 = None, None, ""


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def get(path):
    return c.get(path, headers={"X-LAC-Target": str(T)}).json()


def main():
    global T, was_at, tgt0
    T = add_server(NAME, srv["user"])

    print("\n== mask / unmask")
    fixture(["sh", "-c", f"printf '[Unit]\\nDescription=LAC test\\n[Service]\\nExecStart=/bin/sleep 600\\n' > /etc/systemd/system/{UNIT} && systemctl daemon-reload"])
    do(T, "service.mask", {"unit": UNIT}, "failed", confirm=True, label="(file in /etc/systemd/system → refused)")
    fixture(["sh", "-c", f"mv /etc/systemd/system/{UNIT} /usr/lib/systemd/system/{UNIT} && systemctl daemon-reload"])
    do(T, "service.mask", {"unit": UNIT}, "success", confirm=True)
    row = next((u for u in get("/api/services")["items"] if u["unit"] == UNIT), {})
    check("services list shows masked", row.get("enabled") == "masked", str(row.get("enabled")))
    r = do(T, "service.start", {"unit": UNIT}, "failed", label="(masked → systemd refuses)")
    check("refusal names the mask", "masked" in ((r.get("message") or "") + str(r.get("steps"))).lower())
    do(T, "service.mask", {"unit": UNIT}, "no_change", confirm=True, label="(again)")
    do(T, "service.unmask", {"unit": UNIT}, "success")
    do(T, "service.start", {"unit": UNIT}, "success")
    do(T, "service.mask", {"unit": "ssh.service"}, "confirmation_required", label="(ssh: retype guard)")

    print("\n== default target")
    tgt0 = get("/api/services")["default_target"]
    other = "multi-user.target" if tgt0 == "graphical.target" else "graphical.target"
    do(T, "service.set_default", {"target": other}, "success", confirm=True)
    check("get-default changed + API", FX.run(["systemctl", "get-default"]).stdout.strip() == other == get("/api/services")["default_target"], other)
    do(T, "service.set_default", {"target": other}, "no_change", confirm=True, label="(again)")
    do(T, "service.set_default", {"target": tgt0}, "success", confirm=True, label="(back)")

    print("\n== at")
    was_at = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' at 2>/dev/null | grep -c 'install ok installed'; true"]).stdout.strip() == "1"
    do(T, "at.add", {"when": "now + 1 minute", "command": "true"}, "invalid", label="(at not installed)") if not was_at else None
    do(T, "package.install", {"packages": ["at"]}, ("success", "no_change"))
    do(T, "at.add", {"when": "in a while", "command": "true"}, "invalid", label="(bad time)")
    do(T, "at.add", {"when": "now + 1 minute", "command": "touch /tmp/lac-test-at-ran"}, "success")
    do(T, "at.add", {"when": "now + 3 days", "command": "touch /tmp/lac-test-at-never"}, "success")
    jobs = get("/api/cron/at")["jobs"]
    check("API lists both jobs with their commands", {"touch /tmp/lac-test-at-ran", "touch /tmp/lac-test-at-never"} <= {j["command"] for j in jobs}, str(jobs)[:160])
    never = next(j["id"] for j in jobs if j["command"] == "touch /tmp/lac-test-at-never")
    do(T, "at.remove", {"job": never}, "success")
    for _ in range(50):
        if FX.run(["test", "-e", "/tmp/lac-test-at-ran"]).returncode == 0:
            break
        time.sleep(3)
    check("the job really ran (file exists) and left atq", FX.run(["test", "-e", "/tmp/lac-test-at-ran"]).returncode == 0
          and not any(j["command"] == "touch /tmp/lac-test-at-ran" for j in get("/api/cron/at")["jobs"]))


def cleanup():
    fixture(["sh", "-c", f"systemctl unmask {UNIT}; systemctl stop {UNIT}; rm -f /etc/systemd/system/{UNIT} /usr/lib/systemd/system/{UNIT}; systemctl daemon-reload; "
                         f"rm -f /tmp/lac-test-at-ran /tmp/lac-test-at-never; true"])
    if tgt0 and FX.run(["systemctl", "get-default"]).stdout.strip() != tgt0:
        fixture(["systemctl", "set-default", tgt0])
    FX.run(["sh", "-c", "for j in $(atq | cut -f1); do at -c $j | tail -n1 | grep -q lac-test && atrm $j; done; true"])
    if was_at is False and T:
        do(T, "package.remove", {"packages": ["at"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    print("   leftovers:", FX.run(["sh", "-c", f"ls /etc/systemd/system /usr/lib/systemd/system | grep -c lac-test; systemctl get-default; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
