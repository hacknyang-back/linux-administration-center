#!/usr/bin/env python3
"""Partitioning with parted on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_partition.py SERVER_NAME

300 MB image → storage.loop_attach (now --partscan) → part.mklabel gpt (retype) → lsblk PTTYPE gpt; part.add 1MiB–100MiB and
100MiB–100% → loopNp1, loopNp2 with numbers and starts in the storage API; parted print agrees; format p1 ext4, mount it,
write a file; deleting the mounted p1 refused; mklabel on the partitioned disk refused; the system disk refused for mklabel and
add; part.remove p2 → gone, p1 and its file untouched; bad positions invalid. Cleanup detaches the loop and removes the image.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def dev(path):
    def walk(ns):
        for n in ns:
            yield n
            yield from walk(n.get("children") or [])
    d = c.get("/api/storage", headers={"X-LAC-Target": str(T)}).json()
    return next((n for n in walk(d["devices"]) if n.get("path") == path), {})


def main():
    global T
    T = add_server(NAME, srv["user"])
    home = FX.run(["sh", "-c", "echo $HOME"]).stdout.strip()
    img = f"{home}/lac-test-part.img"
    FX.run(["truncate", "-s", "300M", img])
    r = do(T, "storage.loop_attach", {"image": img}, "success")
    loop = FX.run(["losetup", "-j", img]).stdout.split(":")[0]
    check("attached with --partscan", "--partscan" in r["steps"][0]["display"], loop)
    do(T, "part.mklabel", {"device": loop, "label": "gpt"}, "success", confirm=True, confirm_text=loop)
    check("API: pttype gpt", dev(loop).get("pttype") == "gpt")
    do(T, "part.add", {"device": loop, "start": "1MiB", "end": "100MiB"}, "success")
    do(T, "part.add", {"device": loop, "start": "100MiB", "end": "100%"}, "success")
    p1, p2 = f"{loop}p1", f"{loop}p2"
    a, b = dev(p1), dev(p2)
    check("API: p1, p2 with numbers and starts", a.get("number") == 1 and b.get("number") == 2 and a.get("start") == 1048576 and b.get("start") == 100 * 1048576,
          f"{a.get('number')}@{a.get('start')} {b.get('number')}@{b.get('start')}")
    pr = FX.run(["sudo", "-n", "parted", "-s", "-m", loop, "unit", "MiB", "print"]).stdout
    check("parted print agrees", "1:1.00MiB:100MiB" in pr and "2:100MiB:" in pr, pr.splitlines()[-2:])
    do(T, "storage.format", {"device": p1, "fstype": "ext4", "label": "lactest"}, "success", confirm=True, confirm_text=p1)
    do(T, "storage.mount", {"device": p1, "mountpoint": "/mnt/lac-test-part", "fstype": "auto"}, "success")
    fixture(["sh", "-c", "echo hello > /mnt/lac-test-part/f"])
    do(T, "part.remove", {"partition": p1}, "invalid", label="(mounted)")
    do(T, "part.mklabel", {"device": loop, "label": "gpt"}, "invalid", label="(has partitions)")
    do(T, "part.mklabel", {"device": "/dev/sda", "label": "gpt"}, "invalid", label="(system disk)")
    do(T, "part.add", {"device": "/dev/sda", "start": "1MiB", "end": "2MiB"}, "invalid", label="(system disk)")
    do(T, "part.add", {"device": loop, "start": "1", "end": "lots"}, "invalid", label="(bad positions)")
    do(T, "part.remove", {"partition": p2}, "success", confirm=True, confirm_text=p2)
    check("p2 gone, p1 and its file untouched", not dev(p2) and FX.run(["cat", "/mnt/lac-test-part/f"]).stdout.strip() == "hello")


def cleanup():
    fixture(["sh", "-c", f"umount /mnt/lac-test-part 2>/dev/null; rmdir /mnt/lac-test-part 2>/dev/null; "
                         f"for l in $(losetup -j $HOME/lac-test-part.img | cut -d: -f1); do losetup -d $l; done; true"])
    FX.run(["sh", "-c", "for l in $(losetup -j ~/lac-test-part.img | cut -d: -f1); do sudo -n losetup -d $l; done; rm -f ~/lac-test-part.img"])
    print("   leftovers:", FX.run(["sh", "-c", "losetup -j ~/lac-test-part.img | wc -l; ls ~/lac-test-part.img 2>/dev/null | wc -l; ls -d /mnt/lac-test-part 2>/dev/null | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
