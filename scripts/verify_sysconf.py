#!/usr/bin/env python3
"""Kernel parameters (sysctl) and time zone on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_sysconf.py SERVER_NAME

sysctl.set net.ipv4.ip_forward=1 at boot (a net.* key on a remote server needs retyping) → /proc/sys shows 1, the LAC file
/etc/sysctl.d/99-zz-lac.conf has the line, the API lists it as the last (winning) boot source; again → no_change;
`sysctl --system` (what boot does) keeps 1; sysctl.unpersist → line gone, live value stays 1 until set; set 0 (runtime only).
vm.swappiness runtime 30 → back. A hand-written /etc/sysctl.d/90-lac-test.conf setting the same key shows up as an earlier
source. Bad key / value → invalid. timezone.set UTC → timedatectl and /etc/localtime agree; back to the original; bad zone invalid.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

K = "net.ipv4.ip_forward"
LAC = "/etc/sysctl.d/99-zz-lac.conf"
HAND = "/etc/sysctl.d/90-lac-test.conf"
T = None
orig = {}


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def row(key, q=""):
    d = c.get(f"/api/sysconf/sysctl?q={q}", headers={"X-LAC-Target": str(T)}).json()
    return next((r for r in d["rows"] if r["key"] == key), None)


def main():
    global T
    T = add_server(NAME, srv["user"])
    orig["fwd"] = FX.run(["sysctl", "-n", K]).stdout.strip()
    orig["swp"] = FX.run(["sysctl", "-n", "vm.swappiness"]).stdout.strip()
    orig["tz"] = FX.run(["timedatectl", "show", "-p", "Timezone", "--value"]).stdout.strip()
    fixture(["sh", "-c", f"echo '{K} = 0' > {HAND}"])
    do(T, "sysctl.set", {"key": K, "value": "1", "persist": True}, "confirmation_required", confirm=True, label="(net.* needs retype)")
    do(T, "sysctl.set", {"key": K, "value": "1", "persist": True}, "success", confirm_text=K)
    check("/proc/sys = 1", FX.run(["cat", "/proc/sys/net/ipv4/ip_forward"]).stdout.strip() == "1")
    r = row(K)
    check("API: hand file then LAC file, LAC last", r and [(b["file"], b["value"], b["lac"]) for b in r["boot"]][-2:] == [(HAND, "0", False), (LAC, "1", True)],
          r and r["boot"])
    do(T, "sysctl.set", {"key": K, "value": "1", "persist": True}, "no_change", confirm_text=K, label="(again)")
    fixture(["sysctl", "--system"])
    check("sysctl --system (what boot runs) keeps 1: 99-zz-lac.conf wins over 90-lac-test.conf", FX.run(["sysctl", "-n", K]).stdout.strip() == "1")
    do(T, "sysctl.unpersist", {"key": K}, "success")
    check("line gone, live value still 1", FX.run(["sh", "-c", f"grep -c '^{K}' {LAC} 2>/dev/null || true"]).stdout.strip() in ("", "0")
          and FX.run(["sysctl", "-n", K]).stdout.strip() == "1")
    do(T, "sysctl.set", {"key": K, "value": orig["fwd"], "persist": False}, "success", confirm_text=K)
    do(T, "sysctl.set", {"key": "vm.swappiness", "value": "30", "persist": False}, "success", confirm=True)
    check("search: q=swappiness finds vm.swappiness = 30", (row("vm.swappiness", "swappiness") or {}).get("value") == "30")
    do(T, "sysctl.set", {"key": "vm.swappiness", "value": orig["swp"], "persist": False}, "success", confirm=True)
    do(T, "sysctl.set", {"key": "net.ipv4.lac_test_nope", "value": "1"}, "invalid", confirm=True, label="(no such key)")
    do(T, "sysctl.set", {"key": "vm.swappiness", "value": "1; reboot"}, "invalid", confirm=True, label="(bad value)")
    do(T, "sysctl.unpersist", {"key": "vm.swappiness"}, "invalid", label="(not in LAC file)")
    other = "UTC" if orig["tz"] != "UTC" else "Asia/Seoul"
    do(T, "timezone.set", {"timezone": other}, "success", confirm=True)
    t = c.get("/api/sysconf/time", headers={"X-LAC-Target": str(T)}).json()
    check(f"API time zone {other}, date shows it", t["timezone"] == other and ("UTC" in t["now"] if other == "UTC" else "KST" in t["now"]), t["now"])
    do(T, "timezone.set", {"timezone": other}, "no_change", confirm=True, label="(again)")
    do(T, "timezone.set", {"timezone": orig["tz"]}, "success", confirm=True)
    do(T, "timezone.set", {"timezone": "Mars/Base"}, "invalid", confirm=True, label="(bad zone)")


def cleanup():
    fixture(["sh", "-c", f"rm -f {HAND}; sed -i '/LAC sysctl-/,/LAC sysctl-/d' {LAC} 2>/dev/null; [ -s {LAC} ] || rm -f {LAC}; "
                         f"sysctl -w {K}={orig.get('fwd', '0')} >/dev/null; sysctl -w vm.swappiness={orig.get('swp', '60')} >/dev/null; "
                         + (f"timedatectl set-timezone {orig['tz']}; " if orig.get("tz") else "") + "true"])
    print("   leftovers:", FX.run(["sh", "-c", f"ls {HAND} {LAC} 2>/dev/null | wc -l; sysctl -n {K} vm.swappiness; timedatectl show -p Timezone --value"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
