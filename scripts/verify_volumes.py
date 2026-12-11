#!/usr/bin/env python3
"""RAID + LVM on a registered test node, end to end through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_volumes.py SERVER_NAME

Uses only image files /tmp/lac-test-vol-*.img attached as loop devices (never a real disk). Checks the five criteria:
  1. a RAID array and an LV created directly on the command line (FIXTURE = plain SSH, like a student's shell) are
     discovered by GET /api/storage/volumes,
  2. the same objects can be managed through LAC actions (mdadm / LVM via Ansible on the node),
  3. the API returns the relations (member → md → PV → VG → LV → filesystem/mount) the RAID & LVM tab draws,
  4. a failure (member marked faulty), the degraded state and the rebuild after adding a device are reflected,
  5. guards: OS disk refused, mounted LV not removable.
Everything is removed at the end (also on failure). Installs the packages mdadm and lvm2 on the node if missing.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

IMGS = [f"/tmp/lac-test-vol-{i}.img" for i in range(6)]
MD, VG, MNT = "/dev/md90", "lac-test-vg", "/mnt/lac-test-vol"
T = None


def vol():
    return c.get("/api/storage/volumes", headers={"X-LAC-Target": str(T)}).json()


def check(label, ok, detail=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {detail}")
    RESULTS.append(bool(ok))


def flatten(ds):
    for x in ds:
        yield x
        yield from flatten(x.get("children") or [])


def md(v):
    return next((a for a in v["raid"] if a["path"] == MD), None)


def wait_md(pred, secs=90):
    end = time.time() + secs
    while time.time() < end:
        a = md(vol())
        if a and pred(a):
            return a
        time.sleep(3)
    return md(vol())


def main():
    global T
    T = add_server(NAME, srv["user"])
    r = c.post(f"/api/servers/{T}/test").json()
    assert r["data"]["status"] == "ok" and r["data"]["become"] == "yes", r

    print("\n== packages (LAC package.install on the node)")
    do(T, "package.install", {"packages": ["mdadm", "lvm2"]}, ("success", "no_change"))
    v = vol()
    check("tools detected", v["mdadm"] and v["lvm"].get("installed") and "error" not in v["lvm"], str(v["lvm"])[:120])

    print("\n== loop devices from image files (LAC storage actions)")
    loops = []
    for img in IMGS:
        do(T, "storage.image_create", {"path": img, "size_mb": 128}, "success")
        do(T, "storage.loop_attach", {"image": img}, "success")
        loops.append(FX.run(["losetup", "-j", img]).stdout.split(":")[0].strip())
    print(f"   loops: {loops}")
    a, b, cc, d, e, f = loops

    print("\n== 1. RAID 1 created on the command line is discovered")
    fixture(["mdadm", "--create", MD, "--level=1", "--raid-devices=2", "--metadata=1.2", "--run", a, b])
    arr = wait_md(lambda x: not x["progress"])
    check("md90 in /api/storage/volumes", arr and arr["level"] == "raid1" and {m["dev"] for m in arr["members"]} == {a, b},
          f"{arr and arr['status']} members={arr and [m['dev'] for m in arr['members']]}")

    print("\n== 2./4. failure and rebuild through LAC")
    do(T, "raid.detail", {"array": MD}, "success")
    do(T, "raid.fail", {"array": MD, "device": b}, "success", confirm=True)
    arr = md(vol())
    check("degraded + faulty member shown", arr["degraded"] and any(m["dev"] == b and m["faulty"] for m in arr["members"]), arr["status"])
    do(T, "raid.remove", {"array": MD, "device": b}, "success", confirm=True)
    do(T, "raid.add", {"array": MD, "device": cc}, "success", confirm=True)
    seen = md(vol())
    print(f"   right after add: {seen['status']} {seen['progress'][:70]!r}")
    arr = wait_md(lambda x: not x["degraded"] and not x["progress"])
    check("rebuilt: healthy with the new member", not arr["degraded"] and {m["dev"] for m in arr["members"]} == {a, cc}, arr["status"])
    do(T, "raid.create", {"array": "/dev/md91", "level": "1", "devices": ["/dev/sda", d]}, "invalid", label="(OS disk → refused)")
    do(T, "raid.add", {"array": MD, "device": a}, "invalid", label="(member again → refused)")

    print("\n== 2b. RAID 1 created through LAC (raid.create)")
    do(T, "raid.create", {"array": "/dev/md92", "level": "1", "devices": [e, f]}, "success", confirm_text=e)
    x = None
    end = time.time() + 90
    while time.time() < end:
        x = next((y for y in vol()["raid"] if y["path"] == "/dev/md92"), None)
        if x and not x["progress"]:
            break
        time.sleep(3)
    check("md92 made by LAC shown healthy", x and not x["degraded"] and {m["dev"] for m in x["members"]} == {e, f}, x and x["status"])
    do(T, "raid.stop", {"array": "/dev/md92"}, "success", confirm_text="/dev/md92")
    for dv in (e, f):
        do(T, "raid.zero_superblock", {"device": dv}, "success", confirm_text=dv)

    print("\n== 3. LVM on top of the array (GUI path) + a CLI-made LV")
    do(T, "lvm.pv_create", {"device": MD}, "success", confirm_text=MD)
    do(T, "lvm.vg_create", {"vg": VG, "devices": [MD]}, "success")
    do(T, "lvm.lv_create", {"vg": VG, "name": "lac-test-lv", "size": "40M"}, "success")
    lvdev = next(x["path"] for x in flatten(vol()["devices"]) if x["type"] == "lvm" and x["name"].endswith("lac--test--lv"))
    do(T, "storage.format", {"device": lvdev, "fstype": "ext4"}, "success", confirm_text=lvdev)
    do(T, "storage.mount", {"device": lvdev, "mountpoint": MNT}, "success")
    fixture(["sh", "-c", f"echo lac-volume-data > {MNT}/proof.txt"])
    size0 = int(FX.run(["df", "-B1", "--output=size", MNT]).stdout.split()[-1])
    do(T, "lvm.lv_extend", {"lv": f"{VG}/lac-test-lv", "size": "+24M", "resizefs": True}, "success")
    size1 = int(FX.run(["df", "-B1", "--output=size", MNT]).stdout.split()[-1])
    proof = FX.run(["cat", f"{MNT}/proof.txt"]).stdout.strip()
    check("online grow: filesystem bigger, data intact", size1 > size0 and proof == "lac-volume-data", f"df {size0} → {size1}")
    r = do(T, "lvm.lv_remove", {"lv": f"{VG}/lac-test-lv"}, "failed", confirm_text=f"{VG}/lac-test-lv", label="(mounted → deny)")
    check("refused by the LAC guard before lvremove ran", not r.get("steps"), r.get("message", "")[:100])
    fixture(["lvcreate", "--yes", "-n", "lac-test-cli", "-L", "12M", VG])
    v = vol()
    lvs = {x["lv_name"]: x for x in v["lvm"]["lvs"]}
    pv = next(p for p in v["lvm"]["pvs"] if p["pv_name"] == MD)
    check("chain md90 → PV → VG → LVs (GUI + CLI) visible", pv["vg_name"] == VG and {"lac-test-lv", "lac-test-cli"} <= set(lvs), f"lvs={sorted(lvs)}")
    hit = next((x for x in flatten(v["devices"]) if x.get("mountpoint") == MNT), {})
    check("LV mounted at the mount point (lsblk tree under md90)", hit.get("path") == lvdev, f"{hit.get('path')} {hit.get('fstype')}")

    print("\n== cleanup through LAC")
    do(T, "storage.umount", {"mountpoint": MNT}, "success", confirm=True)
    for lv in ("lac-test-lv", "lac-test-cli"):
        do(T, "lvm.lv_remove", {"lv": f"{VG}/{lv}"}, "success", confirm_text=f"{VG}/{lv}")
    do(T, "lvm.vg_remove", {"vg": VG}, "success", confirm=True)
    do(T, "lvm.pv_remove", {"device": MD}, "success", confirm=True)
    do(T, "raid.stop", {"array": MD}, "success", confirm_text=MD)
    for dv in (a, b, cc):
        do(T, "raid.zero_superblock", {"device": dv}, ("success", "failed"), confirm_text=dv, label="(b: already removed)" if dv == b else "")


def cleanup():
    fixture(["sh", "-c", f"umount {MNT} 2>/dev/null; vgremove -f {VG} 2>/dev/null; mdadm --stop {MD} 2>/dev/null; mdadm --stop /dev/md92 2>/dev/null; "
                         "for f in " + " ".join(IMGS) + "; do for l in $(losetup -j $f | cut -d: -f1); do "
                         "mdadm --zero-superblock $l 2>/dev/null; pvremove -ff -y $l 2>/dev/null; losetup -d $l; done; rm -f $f; done; "
                         f"rmdir {MNT} 2>/dev/null; true"])
    left = FX.run(["sh", "-c", "cat /proc/mdstat | grep -c md90; losetup -a | grep -c lac-test-vol; "
                               f"test -e {MNT} && echo mnt || echo nomnt"])
    print("   leftovers (md90, loops, mountpoint):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
