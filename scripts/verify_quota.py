#!/usr/bin/env python3
"""Disk quota on a registered test node, end to end through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_quota.py SERVER_NAME

Only a 64 MiB loop image mounted at /mnt/lac-test-quota and the account lac-test-qu are used; both are removed at the end.
  1. CLI -> GUI: a limit set with setquota over plain SSH (FIXTURE) appears in GET /api/storage/quota,
  2. GUI: quota.enable, quota.set (user + group), quota.disable — each re-read with quotaon -p / repquota on the node,
  3./4. the user writes past the soft limit (status + grace shown), is stopped at the hard limit ("Disk quota exceeded"),
     and can write again after the limit is raised through LAC,
  5. guards: "/" refused, a mount without quota options refused, soft > hard refused.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

IMG, MNT, U = "/tmp/lac-test-quota.img", "/mnt/lac-test-quota", "lac-test-qu"
T = None


def q():
    return c.get("/api/storage/quota", headers={"X-LAC-Target": str(T)}).json()


def check(label, ok, detail=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {detail}")
    RESULTS.append(bool(ok))


def row(d, kind, name):
    return next((r for r in d["quota"].get(MNT, {}).get(kind, []) if r["name"] == name), None)


def write(mb, name="f"):
    """dd as the test user; returns (rc, stderr)."""
    r = fixture(["sudo", "-u", U, "dd", "if=/dev/zero", f"of={MNT}/{U}/{name}", "bs=1M", f"count={mb}", "status=none"])
    return r.returncode, r.stderr.strip()


def main():
    global T
    T = add_server(NAME, srv["user"])
    assert c.post(f"/api/servers/{T}/test").json()["data"]["become"] == "yes"

    print("\n== setup through LAC: quota package, test user, ext4 loop filesystem")
    do(T, "package.install", {"packages": ["quota"]}, ("success", "no_change"))
    do(T, "user.create", {"username": U, "comment": "LAC quota test"}, "success")
    do(T, "storage.image_create", {"path": IMG, "size_mb": 64}, "success")
    do(T, "storage.loop_attach", {"image": IMG}, "success")
    loop = FX.run(["losetup", "-j", IMG]).stdout.split(":")[0].strip()
    do(T, "storage.format", {"device": loop, "fstype": "ext4"}, "success", confirm_text=loop)
    do(T, "storage.mount", {"device": loop, "mountpoint": MNT}, "success")
    d = q()
    check("filesystem listed without quota", any(m["target"] == MNT and not m["quota_opts"] for m in d["mounts"]), str(d.get("installed")))

    print("\n== guards")
    do(T, "quota.enable", {"mountpoint": "/"}, ("failed", "invalid"), confirm=True, label="(/ → deny)")
    do(T, "quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_hard": "1M"}, "invalid", label="(no quota opts)")

    print("\n== 2. enable through LAC")
    do(T, "quota.enable", {"mountpoint": MNT}, "success", confirm=True)
    fixture(["install", "-d", "-o", U, "-m", "0755", f"{MNT}/{U}"])
    d = q()
    st = d["quota"].get(MNT, {}).get("state", {})
    check("quotaon -p: user+group on, mount options shown", st.get("user") and st.get("group")
          and {"usrquota", "grpquota"} <= set(next(m for m in d["mounts"] if m["target"] == MNT)["quota_opts"]), str(st))

    print("\n== 1. CLI-made limit is discovered")
    fixture(["setquota", "-g", U, "0", "20480", "0", "0", MNT])
    r = row(q(), "groups", U)
    check("group limit set on the CLI shown (hard 20480 KiB)", r and r["block_hard"] == 20480, str(r))

    print("\n== 2./3./4. user limit, soft/hard overrun, raise")
    do(T, "quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "2M", "block_hard": "4M",
                        "inode_soft": 10, "inode_hard": 20}, "success")
    do(T, "quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "5M", "block_hard": "4M"}, "failed",
       label="(soft > hard → deny)")
    rc, err = write(3, "a")
    r = row(q(), "users", U)
    check("over soft: status soft + grace running", rc == 0 and r and r["block_status"] == "soft" and r["block_grace"] > 0, str(r))
    rc, err = write(3, "b")
    r = row(q(), "users", U)
    check("hard limit stops the write (EDQUOT)", rc != 0 and "quota" in err.lower() and r and r["block_used"] <= 4096, f"rc={rc} {err[:60]} used={r and r['block_used']}")
    do(T, "quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "20M", "block_hard": "30M",
                        "inode_soft": 10, "inode_hard": 20}, "success", label="(raise)")
    rc, err = write(3, "b")
    r = row(q(), "users", U)
    check("after raising: write succeeds, back within limits", rc == 0 and r and r["block_status"] == "ok", str(r))
    do(T, "quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "20M", "block_hard": "30M",
                        "inode_soft": 10, "inode_hard": 20}, ("success", "no_change"), label="(same again)")

    print("\n== disable")
    do(T, "quota.disable", {"mountpoint": MNT}, "success", confirm=True)
    st = q()["quota"].get(MNT, {}).get("state", {})
    check("quotaon -p: off", st.get("user") is False and st.get("group") is False, str(st))


def cleanup():
    fixture(["sh", "-c", f"quotaoff -ug {MNT} 2>/dev/null; umount {MNT} 2>/dev/null; rmdir {MNT} 2>/dev/null; "
                         f"for l in $(losetup -j {IMG} | cut -d: -f1); do losetup -d $l; done; rm -f {IMG}; "
                         f"pkill -KILL -u {U} 2>/dev/null; userdel -r {U} 2>/dev/null; groupdel {U} 2>/dev/null; true"])
    left = FX.run(["sh", "-c", f"getent passwd {U} | wc -l; losetup -a | grep -c lac-test-quota; test -e {MNT} && echo mnt || echo nomnt"])
    print("   leftovers (user, loops, mountpoint):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
