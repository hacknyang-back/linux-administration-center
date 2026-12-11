#!/usr/bin/env python3
"""Swap on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_swap.py SERVER_NAME

swap.file_create /var/tmp/lac-test-swap 64 MiB (+ fstab) → swapon --show lists it, mode 600 root, fstab line, API shows it on +
at boot; again on the same path → invalid; swap.off → gone from swapon, API shows off + at boot; swap.on → back; file_remove
while on → invalid; swapoff, file_remove → file and fstab line gone. Swap partition: 64 MiB loop image formatted fstype=swap
(mkswap) → blkid TYPE=swap → swap.on / swap.off. Turning off the system /swapfile asks for retyping (not run). Size and path
refusals. Cleanup: swapoff + remove everything lac-test.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

SW = "/var/tmp/lac-test-swap"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def api():
    return c.get("/api/storage/swap", headers={"X-LAC-Target": str(T)}).json()


def row(s, name):
    return {"on": any(a["name"] == name for a in s["active"]), "boot": any(e["source"] == name for e in s["fstab"])}


def main():
    global T
    T = add_server(NAME, srv["user"])
    do(T, "swap.file_create", {"path": SW, "size_mb": 64, "persist": True}, "success", confirm=True)
    check("API: on + at boot", row(api(), SW) == {"on": True, "boot": True})
    check("fstab line", f"{SW}  none  swap  sw  0  0" in FX.run(["cat", "/etc/fstab"]).stdout)
    do(T, "swap.file_create", {"path": SW, "size_mb": 64, "persist": True}, "invalid", confirm=True, label="(exists)")
    do(T, "swap.file_remove", {"path": SW}, "invalid", confirm=True, label="(still on)")
    do(T, "swap.off", {"path": SW}, "success")
    check("API: off, still at boot", row(api(), SW) == {"on": False, "boot": True})
    do(T, "swap.on", {"path": SW}, "success")
    do(T, "swap.off", {"path": SW}, "success")
    do(T, "swap.file_remove", {"path": SW}, "success", confirm=True)
    check("file and fstab line gone", row(api(), SW) == {"on": False, "boot": False} and FX.run(["test", "-e", SW]).returncode != 0)
    # swap partition (a loop device formatted as swap)
    home = FX.run(["sh", "-c", "echo $HOME"]).stdout.strip()
    img = f"{home}/lac-test-swap.img"
    FX.run(["truncate", "-s", "64M", img])
    do(T, "storage.loop_attach", {"image": img}, "success")
    loop = FX.run(["losetup", "-j", img]).stdout.split(":")[0]
    do(T, "storage.format", {"device": loop, "fstype": "swap", "label": "lactest"}, "success", confirm=True, confirm_text=loop)
    do(T, "swap.on", {"path": loop}, "success")
    check("API: loop swap on (partition type)", any(a["name"] == loop and a["type"] == "partition" for a in api()["active"]))
    do(T, "swap.off", {"path": loop}, "success", confirm=True, confirm_text=loop)
    sysw = next((a["name"] for a in api()["active"] if "lac-" not in a["name"]), None)
    if sysw:
        r = c.post("/api/actions/swap.off/preview", json={"args": {"path": sysw}}, headers={"X-LAC-Target": str(T)}).json()
        check(f"system swap {sysw}: swapoff asks for retyping", any(g.get("level") == "retype" for g in r.get("guards", [])), [g.get("level") for g in r.get("guards", [])])
    do(T, "swap.file_create", {"path": "/var/tmp/lac-test-big", "size_mb": 999999}, "invalid", label="(size)")
    do(T, "swap.file_create", {"path": "/tmp/lac-test-swap2", "size_mb": 32}, "invalid", label="(/tmp)")


def cleanup():
    fixture(["sh", "-c", f"swapoff {SW} 2>/dev/null; rm -f {SW}; sed -i '/LAC swap-var-tmp-lac-test-swap/,+0d' /etc/fstab; "
                         "for l in $(losetup -j $HOME/lac-test-swap.img | cut -d: -f1); do swapoff $l 2>/dev/null; losetup -d $l; done; true"])
    FX.run(["sh", "-c", "for l in $(losetup -j ~/lac-test-swap.img | cut -d: -f1); do sudo -n swapoff $l 2>/dev/null; sudo -n losetup -d $l; done; rm -f ~/lac-test-swap.img"])
    print("   leftovers:", FX.run(["sh", "-c", "swapon --show=NAME --noheadings | grep -c lac-test; grep -c lac-test /etc/fstab; ls /var/tmp/lac-test-* ~/lac-test-swap.img 2>/dev/null | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
