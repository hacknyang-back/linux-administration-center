#!/usr/bin/env python3
"""Time synchronisation (timesyncd → chrony → timesyncd) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_time.py SERVER_NAME

  A. Initial state read as it is (systemd-timesyncd on stock Ubuntu): server, offset, synchronised.
  B. chrony installed through LAC (apt replaces timesyncd): chrony shown as the daemon with its sources and tracking.
  C. An NTP source written by hand (FIXTURE sources.d file + chronyc reload sources) is listed; LAC adds and removes its own.
  D. Serving time: before `allow` a real NTP request (python3 UDP client on the node → 127.0.0.1:123) gets no answer;
     after time.allow_add 127.0.0.1/32 chronyd answers with its stratum; after time.allow_remove it no longer answers.
  E. timedatectl set-ntp is refused under chrony (CanNTP=no on Ubuntu 22.04) and works under timesyncd (after F).
  F. Back to the original state: systemd-timesyncd installed again (apt removes chrony), active and NTP=yes.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
CLI_SRC = "/etc/chrony/sources.d/lac-test-cli.sources"
NTPQ = ("import socket,struct;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.settimeout(3);"
        "s.sendto(b'\\x23'+47*b'\\0',('127.0.0.1',123));"
        "d=s.recvfrom(48)[0];print('stratum',d[1])")
started_with_chrony = False


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def tm():
    return c.get("/api/infra/time", headers={"X-LAC-Target": str(T)}).json()


def ntp_query():
    """A real NTP client request (mode 3) to 127.0.0.1:123 on the node."""
    r = FX.run(["python3", "-c", NTPQ])
    return r.returncode == 0 and "stratum" in r.stdout, (r.stdout + r.stderr).strip()[-60:]


def main():
    global T, started_with_chrony
    T = add_server(NAME, srv["user"])

    print("\n== A. initial state")
    d = tm()
    started_with_chrony = d["daemon"] == "chrony"
    check("daemon and sync state read", d["daemon"] in ("systemd-timesyncd", "chrony") and d["show"].get("NTPSynchronized") in ("yes", "no"),
          f"{d['daemon']} synced={d['show'].get('NTPSynchronized')} {d.get('timesync', {}).get('Server', '')}")

    print("\n== B. chrony")
    do(T, "package.install", {"packages": ["chrony"]}, ("success", "no_change"))
    for _ in range(10):
        d = tm()
        if d["daemon"] == "chrony" and d.get("sources"):
            break
        time.sleep(2)
    check("chrony is the daemon, timesyncd gone", d["daemon"] == "chrony" and d["units"]["systemd-timesyncd"] != "active", str(d["units"]))
    check("chrony sources + tracking read", bool(d.get("sources")) and "stratum" in d.get("tracking", {}), f"{len(d.get('sources', []))} sources")

    print("\n== C. sources")
    fixture(["sh", "-c", f"echo 'server 192.0.2.123 iburst' > {CLI_SRC} && chronyc reload sources"])
    d = tm()
    check("hand-written source listed (not LAC's)", any(x["name"] == "192.0.2.123" for x in d["sources"]) and "192.0.2.123" not in d["lac_sources"])
    do(T, "time.source_add", {"host": "time.cloudflare.com", "kind": "server", "iburst": True}, "success")
    check("LAC source listed as LAC's", "time.cloudflare.com" in tm()["lac_sources"])
    do(T, "time.source_add", {"host": "bad host!", "kind": "server", "iburst": True}, "invalid", label="(bad host)")
    do(T, "time.source_remove", {"host": "time.cloudflare.com"}, "success")

    print("\n== D. serving time")
    ok, out = ntp_query()
    check("before allow: no NTP answer on 127.0.0.1:123", not ok, out)
    do(T, "time.allow_add", {"network": "127.0.0.1/32"}, "success")
    ok, out = ntp_query()
    check("after allow: chronyd answers a real NTP request", ok, out)
    check("allow line shown, 123/udp open", "127.0.0.1/32" in tm()["allow"] and tm()["port123"])
    do(T, "time.allow_remove", {"network": "127.0.0.1/32"}, "success")
    ok, out = ntp_query()
    check("after removal: no answer again", not ok, out)

    print("\n== E. set-ntp under chrony (Ubuntu 22.04: CanNTP=no)")
    do(T, "time.set_ntp", {"enabled": False}, "invalid", label="(chrony: refused)")


def cleanup():
    fixture(["sh", "-c", f"rm -f {CLI_SRC} /etc/chrony/sources.d/lac.sources* /etc/chrony/conf.d/lac.conf*; true"])
    if not started_with_chrony and T:
        print("\n== F. back to systemd-timesyncd")
        do(T, "package.install", {"packages": ["systemd-timesyncd"]}, ("success", "no_change"), label="(restore)")
        fixture(["sh", "-c", "apt-get purge -y -q chrony >/dev/null 2>&1; timedatectl set-ntp true; true"])
        time.sleep(3)
        d = tm()
        check("timesyncd active again, NTP=yes, chrony gone", d["daemon"] == "systemd-timesyncd" and d["show"].get("NTP") == "yes" and not d["chrony_installed"], str(d["units"]))
        do(T, "time.set_ntp", {"enabled": False}, "success", label="(timesyncd off)")
        check("set-ntp false stops timesyncd", tm()["units"]["systemd-timesyncd"] != "active")
        do(T, "time.set_ntp", {"enabled": True}, "success", label="(timesyncd on)")
        check("set-ntp true starts it again", tm()["units"]["systemd-timesyncd"] == "active")


try:
    main()
finally:
    cleanup()
    summary()
