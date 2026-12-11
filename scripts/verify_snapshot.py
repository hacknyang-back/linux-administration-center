#!/usr/bin/env python3
"""LVM snapshot and merge (roll back) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_snapshot.py SERVER_NAME

Fixture: loop image → PV → VG lac-test-vg → LV data (ext4) mounted at /mnt/lac-test-snap with a file "v1". LAC snapshot →
lvs origin=data, lv_attr s; the file is changed to "v2" and a new file added → Data% grows in the API; the snapshot mounted
read-only still has "v1" and no new file; snapshot of a snapshot refused; merge refused while mounted; after umount the merge
runs → snapshot gone, the origin has "v1" again and the new file is gone. Everything is removed afterwards.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

IMG, VG, MNT, RO = "/var/tmp/lac-test-snap.img", "lac-test-vg", "/mnt/lac-test-snap", "/mnt/lac-test-snapro"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def lvs():
    v = c.get("/api/storage/volumes", headers={"X-LAC-Target": str(T)}).json()
    return {f"{x['vg_name']}/{x['lv_name']}": x for x in (v.get("lvm") or {}).get("lvs", [])}


def cat(p):
    return FX.run(["sudo", "-n", "cat", p]).stdout.strip()


def main():
    global T
    T = add_server(NAME, srv["user"])
    fixture(["sh", "-c", f"truncate -s 200M {IMG} && L=$(losetup -f --show {IMG}) && pvcreate -q $L && vgcreate -q {VG} $L && "
                         f"lvcreate -q -y -n data -L 80M {VG} && mkfs.ext4 -q /dev/{VG}/data && mkdir -p {MNT} {RO} && mount /dev/{VG}/data {MNT} && "
                         f"echo v1 > {MNT}/file.txt && sync"])
    do(T, "lvm.snapshot", {"lv": f"{VG}/data", "name": "data-snap", "size": "40M"}, "success")
    s = lvs().get(f"{VG}/data-snap", {})
    check("API: snapshot of data, lv_attr s", s.get("origin") == "data" and str(s.get("lv_attr", "")).startswith("s"), str({k: s.get(k) for k in ("origin", "lv_attr", "data_percent")}))
    d0 = float(s.get("data_percent") or 0)
    fixture(["sh", "-c", f"echo v2 > {MNT}/file.txt && dd if=/dev/urandom of={MNT}/new.bin bs=1M count=8 status=none && sync"])
    d1 = float(lvs()[f"{VG}/data-snap"].get("data_percent") or 0)
    check("Data% grew after changing the origin", d1 > d0, f"{d0} → {d1}")
    fixture(["mount", "-o", "ro", f"/dev/{VG}/data-snap", RO])
    check("snapshot (ro) still has v1 and no new file", cat(f"{RO}/file.txt") == "v1" and FX.run(["test", "-e", f"{RO}/new.bin"]).returncode != 0, cat(f"{RO}/file.txt"))
    check("origin has v2", cat(f"{MNT}/file.txt") == "v2")
    do(T, "lvm.snapshot", {"lv": f"{VG}/data-snap", "name": "x", "size": "8M"}, "invalid", label="(snapshot of a snapshot)")
    do(T, "lvm.snapshot_merge", {"lv": f"{VG}/data-snap"}, ("failed", "invalid"), confirm=True, confirm_text=f"{VG}/data-snap", label="(mounted → refused)")
    fixture(["sh", "-c", f"umount {RO} && umount {MNT}"])
    do(T, "lvm.snapshot_merge", {"lv": f"{VG}/data-snap"}, "success", confirm=True, confirm_text=f"{VG}/data-snap")
    check("snapshot gone from the API", f"{VG}/data-snap" not in lvs())
    fixture(["mount", f"/dev/{VG}/data", MNT])
    check("origin rolled back: v1, new file gone", cat(f"{MNT}/file.txt") == "v1" and FX.run(["test", "-e", f"{MNT}/new.bin"]).returncode != 0, cat(f"{MNT}/file.txt"))


def cleanup():
    fixture(["sh", "-c", f"umount {RO} 2>/dev/null; umount {MNT} 2>/dev/null; lvremove -q -y {VG} 2>/dev/null; vgremove -q -y {VG} 2>/dev/null; "
                         f"for l in $(losetup -j {IMG} | cut -d: -f1); do pvremove -q -y $l 2>/dev/null; losetup -d $l; done; rm -f {IMG}; rmdir {MNT} {RO} 2>/dev/null; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"sudo -n vgs {VG} 2>/dev/null | wc -l; losetup -j {IMG} | wc -l; ls -d {MNT} 2>/dev/null | wc -l; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
