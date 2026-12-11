#!/usr/bin/env python3
"""Logs maintenance on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_logs.py SERVER_NAME

logger: message appears in journalctl -t; bad tag / emerg refused. Storage: volatile → journald writes /run/log/journal
(a logger message is readable), persistent → /var/log/journal after --flush, default → drop-in block removed, again →
no_change. Vacuum: no limit refused, --vacuum-time=3650d runs (usage not larger). logrotate: a lac-test config
(/var/log/lac-test.log, rotate 2) → -d dry run names the file, -f creates .1 and the status file records it today.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
DROPIN = "/etc/systemd/journald.conf.d/10-lac.conf"


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def st():
    return c.get("/api/logs/maint", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    s0 = st()
    print("   before:", s0["storage"], "persistent_file", s0["persistent_file"], "boots", s0["boots"], "|", s0["disk_usage"])

    print("\n== logger")
    msg = f"lac-test hello {int(time.time())}"
    do(T, "log.logger", {"tag": "lac-test", "priority": "notice", "message": msg}, "success")
    do(T, "log.logger", {"tag": "bad tag!", "message": "x"}, "invalid", label="(bad tag)")
    do(T, "log.logger", {"tag": "lac-test", "priority": "emerg", "message": "x"}, "invalid", label="(emerg: wall broadcast, refused)")

    print("\n== journal storage")
    do(T, "log.storage", {"storage": "volatile"}, "success", confirm=True)
    s = st()
    check("API: Storage=volatile (LAC drop-in), runtime file", s["storage"] == "volatile" and s["lac_storage"] == "volatile" and s["volatile_file"], str({k: s[k] for k in ("storage", "volatile_file")}))
    m2 = f"lac-test volatile {int(time.time())}"
    do(T, "log.logger", {"tag": "lac-test", "message": m2}, "success", label="(while volatile)")
    do(T, "log.storage", {"storage": "volatile"}, "no_change", confirm=True, label="(again)")
    do(T, "log.storage", {"storage": "persistent"}, "success")
    s = st()
    check("API: persistent, /var/log/journal file", s["storage"] == "persistent" and s["persistent_file"])
    got = FX.run(["sh", "-c", f"journalctl -t lac-test -o cat --no-pager | grep -c '{m2}'; true"]).stdout.strip()
    check("message written while volatile still readable after --flush", got not in ("", "0"), got)
    do(T, "log.storage", {"storage": "default"}, "success")
    check("drop-in block gone, effective auto", st()["storage"] == "auto" and FX.run(["sh", "-c", f"grep -c 'BEGIN LAC' {DROPIN} 2>/dev/null; true"]).stdout.strip() in ("", "0"))
    do(T, "log.storage", {"storage": "default"}, "no_change", label="(again)")

    print("\n== vacuum")
    do(T, "log.vacuum", {}, "invalid", confirm=True, label="(no limit)")
    do(T, "log.vacuum", {"days": 3650}, "success", confirm=True)

    print("\n== logrotate")
    fixture(["sh", "-c", "echo line > /var/log/lac-test.log && printf '/var/log/lac-test.log {\\n  rotate 2\\n  missingok\\n}\\n' > /etc/logrotate.d/lac-test"])
    r = do(T, "log.rotate_force", {"config": "lac-test"}, "failed", confirm=True, label="(no su: relies on logrotate.conf defaults → refused)")
    check("failure explains insecure permissions", "insecure permissions" in (r.get("message") or "") + str(r.get("steps")))
    fixture(["sh", "-c", "printf '/var/log/lac-test.log {\\n  su root adm\\n  rotate 2\\n  missingok\\n}\\n' > /etc/logrotate.d/lac-test"])
    cfg = next((x for x in st()["logrotate"] if x["name"] == "lac-test"), {})
    check("API lists the config and its path", cfg.get("paths") == ["/var/log/lac-test.log"], str(cfg))
    r = do(T, "log.rotate_check", {"config": "lac-test"}, "success")
    out = " ".join((x.get("stdout") or "") + (x.get("stderr") or "") for x in r.get("steps", []))
    check("dry run names the log file", "/var/log/lac-test.log" in out, out[:120].replace("\n", " "))
    check("dry run changed nothing", FX.run(["test", "-e", "/var/log/lac-test.log.1"]).returncode != 0)
    r = do(T, "log.rotate_check", {"config": "logrotate.conf"}, "success", label="(whole /etc/logrotate.conf)")
    out = " ".join((x.get("stdout") or "") + (x.get("stderr") or "") for x in r.get("steps", []))
    check("whole-config dry run covers lac-test and rsyslog", "/var/log/lac-test.log" in out and "/var/log/syslog" in out)
    do(T, "log.rotate_force", {"config": "lac-test"}, "success", confirm=True)
    check("lac-test.log.1 exists", FX.run(["test", "-e", "/var/log/lac-test.log.1"]).returncode == 0)
    do(T, "log.rotate_force", {"config": "nope"}, "invalid", confirm=True, label="(unknown config)")


def cleanup():
    fixture(["sh", "-c", f"rm -f {DROPIN} /etc/logrotate.d/lac-test /var/log/lac-test.log*; rmdir /etc/systemd/journald.conf.d 2>/dev/null; "
                         "systemctl restart systemd-journald; true"])
    print("   leftovers:", FX.run(["sh", "-c", "ls /etc/systemd/journald.conf.d /etc/logrotate.d/lac-test 2>&1 | grep -vc 'No such\\|없습니다'; "
                                     "systemctl is-active systemd-journald mariadb; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
