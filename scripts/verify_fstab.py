#!/usr/bin/env python3
"""/etc/fstab entries (mount at boot) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_fstab.py SERVER_NAME

ext4 loop image mounted through LAC → storage.fstab_add writes 'UUID=… DIR ext4 defaults,nofail 0 2' (findmnt --verify on the
candidate, daemon-reload); the panel lists it with the LAC badge; again → no_change. The line really works: umount, then a
plain `mount DIR` (looks DIR up in fstab) mounts the same UUID; systemd has a .mount unit for it. Refusals: a mount point
that has a hand-written fstab line, a device without a filesystem. A hand-made syntax error in fstab makes the next
fstab_add fail at findmnt --verify and leaves the file untouched. storage.fstab_remove → line gone, current mount stays.
/etc/fstab is backed up and restored.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

IMG, IMG2, MP, MP2, BAK = "/var/tmp/lac-test-fs.img", "/var/tmp/lac-test-fs2.img", "/mnt/lac-test-fstab", "/mnt/lac-test-fstab2", "/root/lac-test-fstab.bak"
T, LOOP, LOOP2 = None, "", ""


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def panel():
    return c.get("/api/storage", headers={"X-LAC-Target": str(T)}).json()["fstab"]


def fstab():
    return FX.run(["cat", "/etc/fstab"]).stdout


def main():
    global T, LOOP, LOOP2
    T = add_server(NAME, srv["user"])
    fixture(["cp", "-p", "/etc/fstab", BAK])
    LOOP = fixture(["sh", "-c", f"truncate -s 32M {IMG} && L=$(losetup -f --show {IMG}) && mkfs.ext4 -q $L && echo $L"]).stdout.strip()
    LOOP2 = fixture(["sh", "-c", f"truncate -s 8M {IMG2} && losetup -f --show {IMG2}"]).stdout.strip()
    uuid = FX.run(["lsblk", "-no", "UUID", LOOP]).stdout.strip()
    do(T, "storage.mount", {"device": LOOP, "mountpoint": MP, "fstype": "auto"}, "success")

    print("\n== refusals")
    do(T, "storage.fstab_add", {"device": LOOP2, "mountpoint": MP2}, "invalid", confirm=True, label="(no filesystem)")
    do(T, "storage.fstab_add", {"device": LOOP, "mountpoint": "/boot"}, "invalid", confirm=True, label="(system mount point)")
    fixture(["sh", "-c", f"echo '/dev/sdz9 {MP2} ext4 defaults 0 0' >> /etc/fstab"])
    do(T, "storage.fstab_add", {"device": LOOP, "mountpoint": MP2}, "failed", confirm=True, label="(hand-written line exists)")
    fixture(["sed", "-i", f"\\#{MP2}#d", "/etc/fstab"])

    print("\n== add")
    r = do(T, "storage.fstab_add", {"device": LOOP, "mountpoint": MP}, "success", confirm=True)
    check("line written as UUID=… nofail", f"UUID={uuid}  {MP}  ext4  defaults,nofail  0  2" in fstab())
    check("findmnt --verify was the candidate check", any("findmnt" in s["display"] and "verify" in s["display"] for s in r["steps"]))
    e = next((x for x in panel() if x["target"] == MP), {})
    check("panel lists it with the LAC badge", e.get("lac") and e.get("source") == f"UUID={uuid}", str(e))
    do(T, "storage.fstab_add", {"device": LOOP, "mountpoint": MP}, "no_change", confirm=True, label="(again)")
    unit = FX.run(["systemctl", "show", "-p", "FragmentPath,SourcePath", "mnt-lac\\x2dtest\\x2dfstab.mount"]).stdout
    check("systemd made a .mount unit from fstab", "/etc/fstab" in unit, unit.replace("\n", " ")[:120])
    fixture(["umount", MP])
    fixture(["mount", MP])
    src = FX.run(["findmnt", "-n", "-o", "SOURCE,OPTIONS", MP]).stdout
    check("plain `mount DIR` uses the fstab line (same device)", src.startswith(LOOP), src.strip())

    print("\n== broken fstab → refused, file untouched")
    fixture(["sh", "-c", "echo 'this-is-not-a-valid-line' >> /etc/fstab"])
    before = fstab()
    do(T, "storage.fstab_remove", {"mountpoint": MP}, "failed", confirm=True, label="(findmnt --verify fails)")
    check("fstab unchanged", fstab() == before)
    fixture(["sed", "-i", "/this-is-not-a-valid-line/d", "/etc/fstab"])

    print("\n== remove")
    do(T, "storage.fstab_remove", {"mountpoint": MP}, "success", confirm=True)
    check("line gone, mount still there", MP not in fstab() and FX.run(["findmnt", "-n", MP]).returncode == 0)
    check("panel: no entry", not any(x["target"] == MP for x in panel()))


def cleanup():
    fixture(["sh", "-c", f"umount {MP} 2>/dev/null; rmdir {MP} {MP2} 2>/dev/null; for l in {LOOP} {LOOP2}; do losetup -d $l 2>/dev/null; done; rm -f {IMG} {IMG2}; "
                         f"test -f {BAK} && cp -p {BAK} /etc/fstab && rm -f {BAK} /etc/fstab.lac-bak /etc/fstab.*~; systemctl daemon-reload; true"])
    print("   leftovers:", FX.run(["sh", "-c", "grep -c lac-test /etc/fstab; losetup -a | grep -c lac-test-fs; findmnt --verify >/dev/null 2>&1; echo verify=$?; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
