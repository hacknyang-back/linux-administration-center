#!/usr/bin/env python3
"""RAID arrays recorded in /etc/mdadm/mdadm.conf on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_mdadmconf.py SERVER_NAME

RAID1 from two loop images (raid.create). Panel: UUID known, "not in mdadm.conf". Stop + `mdadm --assemble --scan` (what the
boot does): the name the kernel picks is recorded. raid.persist → ARRAY line with the same UUID that `mdadm --detail --scan`
prints, initrd rebuilt; stop + assemble --scan again → back as the same /dev/mdN. raid.unpersist → line gone.
mdadm.conf is backed up and restored (initramfs updated again) at the end.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

MD, CONF, BAK = "/dev/md91", "/etc/mdadm/mdadm.conf", "/root/lac-test-mdadm.conf"
IMGS = [f"/var/tmp/lac-test-md{i}.img" for i in (1, 2)]
T, LOOPS = None, []


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def arr():
    return next((a for a in c.get("/api/storage/volumes", headers={"X-LAC-Target": str(T)}).json()["raid"] if a["path"] == MD), None)


def reassemble() -> str:
    """stop the test array and let mdadm assemble from scratch like the boot does; returns the md name it got."""
    r = fixture(["sh", "-c", f"mdadm --stop {MD} >/dev/null 2>&1; for d in $(ls /dev/md* 2>/dev/null); do :; done; "
                             f"mdadm --assemble --scan >/dev/null 2>&1; sleep 1; "
                             f"for l in {' '.join(LOOPS)}; do cat /sys/class/block/${{l#/dev/}}/holders/*/dev 2>/dev/null >/dev/null; "
                             f"ls /sys/class/block/${{l#/dev/}}/holders/; done | sort -u | head -1"])
    return "/dev/" + r.stdout.strip() if r.stdout.strip() else ""


def main():
    global T
    T = add_server(NAME, srv["user"])
    do(T, "package.install", {"packages": ["mdadm"]}, ("success", "no_change"))
    fixture(["cp", "-p", CONF, BAK])
    for img in IMGS:
        LOOPS.append(fixture(["sh", "-c", f"truncate -s 64M {img} && losetup -f --show {img}"]).stdout.strip())
    do(T, "raid.create", {"array": MD, "level": "1", "devices": LOOPS}, "success", confirm_text=LOOPS[0])
    a = arr()
    check("panel: UUID known, not in mdadm.conf", a and a.get("uuid") and a.get("in_conf") is False, str(a and a.get("uuid")))
    uuid = a["uuid"]

    name = reassemble()
    print(f"   without an ARRAY line, mdadm --assemble --scan named it: {name or '(not assembled)'}")
    if name and name != MD:          # put it back under the test name for the next steps
        fixture(["sh", "-c", f"mdadm --stop {name} && mdadm --assemble {MD} {' '.join(LOOPS)}"])
    elif not name:
        fixture(["mdadm", "--assemble", MD, *LOOPS])

    r = do(T, "raid.persist", {"array": MD}, "success")
    scan = FX.run(["sudo", "-n", "mdadm", "--detail", "--scan", MD]).stdout
    conf = FX.run(["cat", CONF]).stdout
    check("ARRAY line has the UUID mdadm --detail --scan prints", f"UUID={uuid}" in scan and f"ARRAY {MD} metadata=1.2 UUID={uuid}" in conf, scan.strip()[:100])
    check("checks: line + initrd rebuilt", all(x["passed"] for x in r.get("checks", [])), " | ".join(x["display"][:50] for x in r.get("checks", [])))
    check("panel: in mdadm.conf", arr()["in_conf"])
    do(T, "raid.persist", {"array": MD}, "no_change", label="(again)")
    name = reassemble()
    check(f"with the ARRAY line, assemble --scan brings it back as {MD}", name == MD, name)

    do(T, "raid.unpersist", {"array": MD}, "success", confirm=True)
    check("panel: not in mdadm.conf again", arr()["in_conf"] is False)


def cleanup():
    fixture(["sh", "-c", f"for m in $(ls /sys/class/block/{LOOPS[0][5:] if LOOPS else 'none'}/holders/ 2>/dev/null); do mdadm --stop /dev/$m; done; "
                         f"mdadm --stop {MD} 2>/dev/null; for l in {' '.join(LOOPS)}; do mdadm --zero-superblock $l 2>/dev/null; losetup -d $l; done; "
                         f"rm -f {' '.join(IMGS)}; test -f {BAK} && cmp -s {BAK} {CONF} || {{ cp -p {BAK} {CONF} && update-initramfs -u >/dev/null 2>&1; }}; rm -f {CONF}.*~; "
                         f"rm -f {BAK}; true"])
    print("   leftovers (md91, loops, conf lines):", FX.run(["sh", "-c", f"grep -c md91 /proc/mdstat; losetup -a | grep -c lac-test-md; "
                                                              f"grep -c 'LAC array' {CONF}; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
