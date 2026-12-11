#!/usr/bin/env python3
"""RAID 1 hot replace (mdadm --replace) and grow (--grow --raid-devices) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_raid_replace.py SERVER_NAME

RAID1 md94 from loop images A+B with 8 MiB of random data written to it (checksum). raid.replace A --with C: never degraded
during the copy (sampled), afterwards C active and A faulty, data checksum unchanged; raid.remove A. Refusals: replace a
non-member, grow to fewer devices, grow without a spare, grow a RAID 0. raid.add D (spare on a healthy array) → raid.grow 3 →
[3/3] [UUU], data unchanged.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

MD, MD0 = "/dev/md94", "/dev/md95"
IMGS = [f"/var/tmp/lac-test-rr{i}.img" for i in range(6)]
T, L = None, []


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def arr(md=MD):
    return next((a for a in c.get("/api/storage/volumes", headers={"X-LAC-Target": str(T)}).json()["raid"] if a["path"] == md), {})


def data_sum():
    return FX.run(["sudo", "-n", "sh", "-c", f"head -c 8M {MD} | sha256sum"]).stdout.split()[0]


def main():
    global T
    T = add_server(NAME, srv["user"])
    do(T, "package.install", {"packages": ["mdadm"]}, ("success", "no_change"))
    for img in IMGS:
        L.append(fixture(["sh", "-c", f"truncate -s 96M {img} && losetup -f --show {img}"]).stdout.strip())
    a, b, cdev, d, e, f = L
    do(T, "raid.create", {"array": MD, "level": "1", "devices": [a, b]}, "success", confirm_text=a)
    fixture(["sh", "-c", f"mdadm --wait {MD}; head -c 8M /dev/urandom > {MD}; sync"])
    s0 = data_sum()

    print("\n== refusals")
    do(T, "raid.replace", {"array": MD, "device": d, "with": cdev}, "failed", confirm=True, label="(not a member)")
    do(T, "raid.grow", {"array": MD, "devices": 1}, "failed", confirm=True, label="(fewer devices)")
    do(T, "raid.grow", {"array": MD, "devices": 3}, "failed", confirm=True, label="(no spare yet)")
    do(T, "raid.create", {"array": MD0, "level": "0", "devices": [e, f]}, "success", confirm_text=e)
    do(T, "raid.grow", {"array": MD0, "devices": 3}, "failed", confirm=True, label="(RAID 0)")
    fixture(["sh", "-c", f"mdadm --stop {MD0} && mdadm --zero-superblock {e} {f}"])

    print("\n== hot replace")
    r = do(T, "raid.replace", {"array": MD, "device": a, "with": cdev}, "success", confirm=True)
    x = arr()
    check(f"after replace: {cdev} active, {a} faulty, not degraded", any(m["dev"] == cdev and not m["faulty"] and not m["spare"] for m in x["members"])
          and any(m["dev"] == a and m["faulty"] for m in x["members"]) and not x["degraded"], x.get("status"))
    log = FX.run(["sh", "-c", "journalctl -k --since '-3min' --no-pager | grep -iE 'md94' | tail -5"]).stdout
    check("kernel log: no 'Disk failure' / degraded during the copy", "Disk failure" not in log and "degraded" not in log.lower(), log.strip().replace("\n", " | ")[-160:])
    check("data checksum unchanged after replace", data_sum() == s0)
    do(T, "raid.remove", {"array": MD, "device": a}, "success", confirm=True)

    print("\n== grow 2 → 3 mirrors")
    do(T, "raid.add", {"array": MD, "device": d}, "success", confirm=True)
    check("panel: new device is a spare", any(m["dev"] == d and m["spare"] for m in arr()["members"]))
    do(T, "raid.grow", {"array": MD, "devices": 3}, "success", confirm=True)
    x = arr()
    check("[3/3] [UUU], three active members", "[3/3] [UUU]" in x.get("status", "") and sum(1 for m in x["members"] if not m["faulty"] and not m["spare"]) == 3, x.get("status"))
    check("data checksum unchanged after grow", data_sum() == s0)


def cleanup():
    fixture(["sh", "-c", f"mdadm --stop {MD} 2>/dev/null; mdadm --stop {MD0} 2>/dev/null; for l in {' '.join(L)}; do mdadm --zero-superblock $l 2>/dev/null; losetup -d $l; done; "
                         f"rm -f {' '.join(IMGS)}; true"])
    print("   leftovers (md94/95, loops):", FX.run(["sh", "-c", "grep -cE 'md9[45]' /proc/mdstat; losetup -a | grep -c lac-test-rr; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
