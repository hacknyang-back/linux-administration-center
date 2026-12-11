#!/usr/bin/env python3
"""Real verification of privileged actions through the installed root helper, on lac-test-* objects only.
Safe for the dev VM: never touches ens32, the default route, DNS or outbound firewall; never enables UFW.
Everything created is removed at the end (also on failure).

usage: .venv/bin/python scripts/verify_privileged.py [--only users,services,network,firewall,storage,luks,raid-lvm,acl,quota,infra,auto-rollback]
(raid-lvm installs mdadm and lvm2, quota installs the quota tools if missing — through LAC's package.install action)
"""
import getpass
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lac.config import settings  # noqa: E402
from lac.core import registry as R  # noqa: E402
from lac.core.audit import AuditLog  # noqa: E402
from lac.core.executor import LocalExecutor  # noqa: E402
from lac.core.rollback import RollbackManager  # noqa: E402
from lac.core.runner import Runner  # noqa: E402

R.load_all()
S = settings()
tmp = tempfile.mkdtemp(prefix="lac-test-priv-")
ex = LocalExecutor(S.helper_path)
rb = RollbackManager(tmp + "/state")
run = Runner(ex, AuditLog(tmp + "/audit.db"), getpass.getuser(), tmp + "/state", rb)
rb.attach(run)
ONLY = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
results, cleanup = [], []


def sh(*argv):
    return subprocess.run(list(argv), capture_output=True, text=True).stdout


def do(aid, args, expect="success", **kw):
    r = run.run(aid, args, source="verify", actor="verify_privileged", **kw)
    ok = r.status in ((expect,) if isinstance(expect, str) else expect) and (r.status != "success" or r.verified is not False)
    results.append(ok)
    print(f"{'OK  ' if ok else 'FAIL'} {aid:28} {r.status:22} verified={r.verified} priv={r.privileged} {'' if ok else (r.message or '')[:300]}")
    for c in r.checks:
        if not c.passed:
            print(f"      ✘ {c.description}: {c.display}\n        {c.output[:300]}")
    return r


def check(label, ok, detail=""):
    results.append(bool(ok))
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {detail}")


def want(area):
    return ONLY is None or area in ONLY


hs = run.helper_status()
print("helper:", hs)
if not hs.get("usable") or not hs.get("current"):
    sys.exit("helper not installed/current — run: sudo bash scripts/setup-privileged.sh")

try:
    if want("users"):
        print("\n== users & groups")
        do("group.create", {"group": "lac-test-g1"})
        cleanup.append(("group.delete", {"group": "lac-test-g1"}))
        do("group.create", {"group": "lac-test-g2"})
        cleanup.append(("group.delete", {"group": "lac-test-g2"}))
        do("user.create", {"username": "lac-test-u1", "comment": "LAC test", "password": "Lac-Test-Pass-1", "create_home": True, "groups": ["lac-test-g1"]})
        cleanup.insert(0, ("user.delete", {"username": "lac-test-u1", "remove_home": True}))
        cleanup.append(("group.delete", {"group": "lac-test-u1"}))   # user-private group is orphaned after set_primary_group
        print("   getent:", sh("getent", "passwd", "lac-test-u1").strip(), "| id:", sh("id", "lac-test-u1").strip())
        print("   ps check: password visible in ps? ->", "Lac-Test-Pass-1" in sh("ps", "axww"))
        do("group.add_member", {"group": "lac-test-g2", "username": "lac-test-u1"})
        do("group.add_member", {"group": "lac-test-g2", "username": "lac-test-u1"}, expect="no_change")
        do("group.remove_member", {"group": "lac-test-g2", "username": "lac-test-u1"})
        do("user.set_primary_group", {"username": "lac-test-u1", "group": "lac-test-g2"})
        do("group.remove_member", {"group": "lac-test-g2", "username": "lac-test-u1"}, expect="failed")   # primary group: explained refusal
        do("user.modify", {"username": "lac-test-u1", "comment": "LAC test 2", "shell": "/bin/sh"})
        do("user.password", {"username": "lac-test-u1", "password": "Lac-Test-Pass-2"})
        do("user.lock", {"username": "lac-test-u1"})
        print("   passwd -S:", sh("sudo", "-n", "true") or "(status via helper in UI)")
        do("user.unlock", {"username": "lac-test-u1"})
        do("user.chage", {"username": "lac-test-u1", "max_days": 90, "warn_days": 14, "expire": "2030-06-30"})
        do("user.chage", {"username": "lac-test-u1", "max_days": -1, "expire": "-1"})
        do("group.delete", {"group": "lac-test-g2"}, expect="failed")    # still someone's primary group
        do("user.delete", {"username": "root"}, expect="failed")          # deny guard
        do("user.delete", {"username": getpass.getuser()}, expect="failed")
        os.makedirs(tmp + "/f", exist_ok=True)
        open(tmp + "/f/lac-test-owned.txt", "w").write("x")
        do("file.chown", {"path": tmp + "/f/lac-test-owned.txt", "owner": "lac-test-u1", "group": "lac-test-g1"})
        print("   ls -l:", sh("ls", "-l", tmp + "/f/lac-test-owned.txt").strip())
        do("file.chmod", {"path": tmp + "/f/lac-test-owned.txt", "mode": "0600"})   # now owned by another user → helper
        do("file.chown", {"path": tmp + "/f/lac-test-owned.txt", "owner": getpass.getuser(), "group": getpass.getuser()})
        os.makedirs(tmp + "/f/d1/d2", exist_ok=True)
        open(tmp + "/f/d1/d2/c", "w").write("x")
        do("file.chown", {"path": tmp + "/f", "owner": "lac-test-u1", "group": "lac-test-g1", "recursive": True}, confirm=True)   # -R via helper + find check
        check("chown -R: every entry lac-test-u1", sh("find", tmp + "/f", "!", "-user", "lac-test-u1").strip() == "")
        do("file.chown", {"path": tmp + "/f", "owner": getpass.getuser(), "group": getpass.getuser(), "recursive": True}, confirm=True)

    if want("services"):
        print("\n== services (lac-test-sleep.service)")
        do("service.start", {"unit": "lac-test-sleep.service"})
        cleanup.insert(0, ("service.stop", {"unit": "lac-test-sleep.service"}))
        do("service.restart", {"unit": "lac-test-sleep.service"})
        do("service.enable", {"unit": "lac-test-sleep.service"})
        do("service.disable", {"unit": "lac-test-sleep.service"})
        do("service.stop", {"unit": "lac-test-sleep.service"})
        print("   is-active:", sh("systemctl", "is-active", "lac-test-sleep.service").strip())
        print("\n== renice (own sleep process)")
        sp = subprocess.Popen(["sleep", "600"])
        try:
            r = do("process.renice", {"pid": sp.pid, "nice": 5}, confirm=True)
            check("raise own: no helper", r.privileged is False, sh("ps", "-o", "ni=", "-p", str(sp.pid)).strip())
            r = do("process.renice", {"pid": sp.pid, "nice": -3}, confirm=True)
            check("lower: through the helper, ps shows -3", r.privileged and sh("ps", "-o", "ni=", "-p", str(sp.pid)).strip() == "-3")
        finally:
            sp.kill()
        print("\n== systemd timer lac-test (User=guru, touch in /tmp) and package hold")
        if os.path.exists("/tmp/lac-test-timer-ran"):
            os.remove("/tmp/lac-test-timer-ran")
        do("timer.add", {"name": "test", "on_calendar": "*:*:0/20", "command": "/usr/bin/touch /tmp/lac-test-timer-ran", "user": "guru"}, confirm=True)
        cleanup.insert(0, ("timer.remove", {"name": "test"}))
        for _ in range(20):
            if os.path.exists("/tmp/lac-test-timer-ran"):
                break
            time.sleep(3)
        check("the timer fired (file owned by guru)", os.path.exists("/tmp/lac-test-timer-ran") and sh("stat", "-c", "%U", "/tmp/lac-test-timer-ran").strip() == "guru")
        do("timer.run", {"timer": "lac-test.timer"}, confirm=True)
        do("timer.remove", {"name": "test"})
        cleanup.pop(0)
        check("unit files gone", not os.path.exists("/etc/systemd/system/lac-test.timer"))
        if os.path.exists("/tmp/lac-test-timer-ran"):
            os.remove("/tmp/lac-test-timer-ran")
        do("package.hold", {"package": "hello" if sh("dpkg-query", "-W", "-f=${Status}", "hello").startswith("install ok") else "zenity"})
        held = sh("apt-mark", "showhold").split()
        cleanup.insert(0, ("package.unhold", {"package": held[0] if held else "zenity"}))
        do("package.unhold", {"package": held[0] if held else "zenity"})
        cleanup.pop(0)
        check("apt-mark showhold empty again", sh("apt-mark", "showhold").strip() == "")
        print("\n== mask (unit file in /etc/systemd/system → refused with the reason, nothing run)")
        r = do("service.mask", {"unit": "lac-test-sleep.service"}, "failed", confirm=True)
        check("refusal names the path, still not masked", "/etc/systemd/system" in (r.message or "")
              and sh("systemctl", "is-enabled", "lac-test-sleep.service").strip() != "masked")

    if want("network"):
        print("\n== network (dummy profile only)")
        do("network.add", {"name": "lac-test-dummy0", "type": "dummy", "ifname": "lacdummy0", "method": "manual",
                           "addresses": ["10.250.0.1/24"], "autoconnect": False})
        cleanup.insert(0, ("network.delete", {"connection": "lac-test-dummy0"}))
        do("network.up", {"connection": "lac-test-dummy0"}, confirm=True)
        print("   ip:", sh("ip", "-br", "addr", "show", "lacdummy0").strip())
        do("network.down", {"connection": "lac-test-dummy0"}, confirm=True)
        print("   default route unchanged:", sh("ip", "route", "show", "default").strip())

    if want("auto-rollback"):
        print("\n== auto-rollback (network.up on the dummy, not confirmed → must revert)")
        if not sh("nmcli", "-t", "-f", "NAME", "con", "show").count("lac-test-dummy0"):
            do("network.add", {"name": "lac-test-dummy0", "type": "dummy", "ifname": "lacdummy0", "method": "manual",
                               "addresses": ["10.250.0.1/24"], "autoconnect": False})
            cleanup.insert(0, ("network.delete", {"connection": "lac-test-dummy0"}))
        r = do("network.up", {"connection": "lac-test-dummy0"}, confirm=True, rollback_seconds=6)
        print("   armed:", r.data.get("rollback"))
        print("   active now:", "lacdummy0" in sh("nmcli", "-t", "-f", "DEVICE", "con", "show", "--active"))
        time.sleep(10)
        reverted = "lacdummy0" not in sh("nmcli", "-t", "-f", "DEVICE", "con", "show", "--active")
        results.append(reverted)
        print(f"{'OK  ' if reverted else 'FAIL'} auto-rollback reverted after 6 s: {reverted}; history: {rb.history[-1:]}")

    if want("firewall"):
        print("\n== firewall (test port 9999/tcp incoming only; UFW is NOT enabled)")
        r = do("firewall.read", {})
        do("firewall.rule_add", {"rule": "allow", "direction": "in", "proto": "tcp", "port": "9999", "comment": "lac-test"})
        cleanup.insert(0, ("firewall.rule_delete_spec", {"rule": "allow", "direction": "in", "proto": "tcp", "port": "9999"}))
        do("firewall.rule_delete_spec", {"rule": "allow", "direction": "in", "proto": "tcp", "port": "9999"})
        cleanup.pop(0)
        do("firewall.nft_rule_add", {"proto": "tcp", "port": "9999", "source": "any", "verdict": "accept"})
        cleanup.insert(0, ("firewall.nft_table_delete", {}))
        do("firewall.nft_table_delete", {}, confirm=True)
        cleanup.pop(0)

    if want("raid-lvm"):
        from lac.core.actions import lvm_raid as LR
        print("\n== RAID (mdadm) + LVM on loop images")
        do("package.install", {"packages": ["mdadm", "lvm2"]}, expect=("success", "no_change"))
        loops = []
        for i in range(4):
            im = f"/tmp/lac-test-vol-{i}.img"
            do("storage.image_create", {"path": im, "size_mb": 128})
            cleanup.append(("_rm", im))
            do("storage.loop_attach", {"image": im})
            loops.append(sh("losetup", "-j", im).split(":")[0])
            cleanup.insert(0, ("storage.loop_detach", {"device": loops[-1]}))
        a, b, c, d4 = loops
        md, vg, mnt = "/dev/md90", "lac-test-vg", "/mnt/lac-test-vol"
        print("   loops:", loops, "| candidates:", LR.candidates(LR.lsblk(ex)))
        do("raid.create", {"array": md, "level": "1", "devices": ["/dev/sda", c]}, expect="invalid")      # OS disk refused
        do("raid.create", {"array": md, "level": "1", "devices": [a, b]}, confirm=True, confirm_text=a)
        for dv in (c, b, a):
            cleanup.insert(0, ("raid.zero_superblock", {"device": dv}))
        cleanup.insert(0, ("raid.stop", {"array": md}))

        def arr(pred=lambda x: True, secs=90):
            end = time.time() + secs
            while True:
                x = next((y for y in LR.mdstat(ex) if y["path"] == md), None)
                if (x and pred(x)) or time.time() > end:
                    return x or {"degraded": False, "members": [], "status": "absent", "progress": ""}
                time.sleep(2)
        x = arr(lambda x: not x["progress"])
        check("md90 shown healthy with both members", x and not x["degraded"] and {m["dev"] for m in x["members"]} == {a, b}, x and x["status"])
        do("raid.fail", {"array": md, "device": b}, confirm=True)
        x = arr()
        check("degraded + faulty member", x["degraded"] and any(m["dev"] == b and m["faulty"] for m in x["members"]), x["status"])
        do("raid.remove", {"array": md, "device": b}, confirm=True)
        do("raid.add", {"array": md, "device": c}, confirm=True)
        print("   right after add:", arr()["progress"][:70])
        x = arr(lambda x: not x["degraded"] and not x["progress"])
        check("rebuilt with the new member", not x["degraded"] and {m["dev"] for m in x["members"]} == {a, c}, x["status"])
        do("raid.add", {"array": md, "device": a}, expect="invalid")                                       # already a member
        conf0 = open(LR.MDADM_CONF).read()                                                                # world-readable
        do("raid.persist", {"array": md})
        cleanup.insert(0, ("raid.unpersist", {"array": md}))
        uu = LR.md_uuids(ex).get(md, "?")
        check("mdadm.conf has ARRAY md90 with its UUID", f"ARRAY {md} metadata=1.2 UUID={uu}" in open(LR.MDADM_CONF).read(), uu)
        do("raid.persist", {"array": md}, expect="no_change")
        do("raid.unpersist", {"array": md}, confirm=True)
        check("mdadm.conf back to its original content", open(LR.MDADM_CONF).read() == conf0)
        cleanup.insert(0, ("raid.zero_superblock", {"device": d4}))
        do("raid.replace", {"array": md, "device": c, "with": d4}, confirm=True)
        x = arr(lambda x: not x["progress"])
        check("replace: d4 active, c faulty, not degraded", any(m["dev"] == d4 and not m["faulty"] for m in x["members"])
              and any(m["dev"] == c and m["faulty"] for m in x["members"]) and not x["degraded"], x["status"])
        do("raid.remove", {"array": md, "device": c}, confirm=True)
        do("raid.zero_superblock", {"device": c}, confirm=True, confirm_text=c)
        do("raid.add", {"array": md, "device": c}, confirm=True)
        do("raid.grow", {"array": md, "devices": 3}, confirm=True)
        x = arr(lambda x: not x["progress"])
        check("grow: [3/3] [UUU]", "[3/3] [UUU]" in x["status"], x["status"])
        do("lvm.pv_create", {"device": md}, confirm=True, confirm_text=md)
        cleanup.insert(0, ("lvm.pv_remove", {"device": md}))
        do("lvm.vg_create", {"vg": vg, "devices": [md]})
        cleanup.insert(0, ("lvm.vg_remove", {"vg": vg}))
        do("lvm.lv_create", {"vg": vg, "name": "lac-test-lv", "size": "40M"})
        cleanup.insert(0, ("lvm.lv_remove", {"lv": f"{vg}/lac-test-lv"}))
        lvdev = LR.lv_mapper(f"{vg}/lac-test-lv")
        do("storage.format", {"device": lvdev, "fstype": "ext4"}, confirm=True, confirm_text=lvdev)
        do("storage.mount", {"device": lvdev, "mountpoint": mnt, "fstype": "auto"})
        cleanup.insert(0, ("storage.umount", {"mountpoint": mnt}))
        size0 = int(sh("df", "-B1", "--output=size", mnt).split()[-1])
        do("lvm.lv_extend", {"lv": f"{vg}/lac-test-lv", "size": "+24M", "resizefs": True})
        size1 = int(sh("df", "-B1", "--output=size", mnt).split()[-1])
        check("online grow (df)", size1 > size0, f"{size0} -> {size1}")
        r = do("lvm.lv_remove", {"lv": f"{vg}/lac-test-lv"}, expect="failed", confirm=True, confirm_text=f"{vg}/lac-test-lv")
        check("mounted LV refused before lvremove ran", not r.steps, (r.message or "")[:90])
        lv = run.read("lvm.read", {}, "en")
        rep = LR.parse_lvm(lv.steps) if lv.status == "success" else {}
        check("lvm.read via helper: PV md90 -> VG -> LV", any(p["pv_name"] == md and p["vg_name"] == vg for p in rep.get("pvs", []))
              and any(x["lv_name"] == "lac-test-lv" for x in rep.get("lvs", [])), lv.status)
        # snapshot lifecycle through the helper (the data rollback itself is checked on a remote node: verify_snapshot.py)
        do("lvm.snapshot", {"lv": f"{vg}/lac-test-lv", "name": "lac-test-snap", "size": "8M"})
        cleanup.insert(0, ("lvm.lv_remove", {"lv": f"{vg}/lac-test-snap"}))
        check("snapshot listed with origin", any(x["lv_name"] == "lac-test-snap" and x.get("origin") == "lac-test-lv"
                                                for x in LR.parse_lvm(run.read("lvm.read", {}, "en").steps).get("lvs", [])))
        do("storage.umount", {"mountpoint": mnt}, confirm=True)
        do("lvm.snapshot_merge", {"lv": f"{vg}/lac-test-snap"}, confirm=True, confirm_text=f"{vg}/lac-test-snap")
        cleanup.pop(0)
        check("merge: snapshot gone", not any(x["lv_name"] == "lac-test-snap" for x in LR.parse_lvm(run.read("lvm.read", {}, "en").steps).get("lvs", [])))
        do("lvm.lv_remove", {"lv": f"{vg}/lac-test-lv"}, confirm=True, confirm_text=f"{vg}/lac-test-lv")
        do("lvm.vg_remove", {"vg": vg}, confirm=True)
        do("lvm.pv_remove", {"device": md}, confirm=True)
        do("raid.stop", {"array": md}, confirm=True, confirm_text=md)
        for dv in (a, b, c, d4):
            do("raid.zero_superblock", {"device": dv}, confirm=True, confirm_text=dv)
    if want("acl"):
        print("\n== ACL (root-owned test dir, lac-test users)")
        from lac.core.queries import files as QF
        D, F, U1, U2 = "/srv/lac-test-acl", "/srv/lac-test-acl/secret.txt", "lac-test-a1", "lac-test-a2"
        for u in (U1, U2):
            do("user.create", {"username": u, "comment": "LAC acl test"})
            cleanup.insert(0, ("user.delete", {"username": u, "remove_home": True}))
        cleanup.insert(0, ("_rmdir_root", D))
        subprocess.run(["sudo", "-n", "true"], capture_output=True)
        do("file.mkdir", {"path": D})
        do("file.touch", {"path": F})
        do("file.chmod", {"path": F, "mode": "0640"}, confirm=True)
        can = lambda u: subprocess.run(["sudo", "-n", "-u", u, "cat", F], capture_output=True).returncode == 0
        ent = lambda path, name, scope="access": next((e for e in QF.detail(ex, path, getpass.getuser(), set()).get("acl_entries", [])
                                                     if e["name"] == name and e["scope"] == scope), None)
        check("baseline: lac-test-a1 cannot read (sudo -u)", not can(U1)) if subprocess.run(["sudo", "-n", "true"]).returncode == 0 else None
        do("acl.set", {"path": D, "tag": "user", "name": U1, "perms": "rx"})
        do("acl.set", {"path": F, "tag": "user", "name": U1, "perms": "rw"})
        do("acl.set", {"path": F, "tag": "mask", "name": "", "perms": "r"})
        e = ent(F, U1)
        check("getfacl via LAC: user:lac-test-a1 rw- effective r-- (mask)", e and e["perms"] == "rw-" and e["effective"] == "r--", str(e))
        do("acl.set", {"path": D, "tag": "group", "name": U2, "perms": "r-x", "default": True})
        check("default ACL shown on the dir", ent(D, U2, "default") is not None)
        do("acl.set", {"path": F, "tag": "user", "name": U1, "perms": "rw"}, expect="no_change")
        do("acl.set", {"path": F, "tag": "user", "name": U1, "perms": "r", "default": True}, expect="failed")
        do("acl.remove", {"path": F, "tag": "user", "name": U1})
        check("entry gone after acl.remove", ent(F, U1) is None)
        do("acl.clear", {"path": D}, confirm=True)
        do("acl.clear", {"path": F}, confirm=True)
        left = [e for e in QF.detail(ex, F, getpass.getuser(), set()).get("acl_entries", []) + QF.detail(ex, D, getpass.getuser(), set()).get("acl_entries", [])
                if e["name"] or e["scope"] == "default" or e["tag"] == "mask"]
        check("only owner/group/other left after acl.clear", not left, str(left))
    if want("quota"):
        print("\n== quota (ext4 on a loop image, lac-test user)")
        from lac.core.actions import quota as QT
        U, IMG, MNT = "lac-test-q1", "/tmp/lac-test-quota.img", "/mnt/lac-test-quota"
        do("package.install", {"packages": ["quota"]}, expect=("success", "no_change"))
        do("user.create", {"username": U, "comment": "LAC quota test"})
        cleanup.insert(0, ("user.delete", {"username": U, "remove_home": True}))
        do("storage.image_create", {"path": IMG, "size_mb": 64})
        cleanup.append(("_rm", IMG))
        do("storage.loop_attach", {"image": IMG})
        dev = sh("losetup", "-j", IMG).split(":")[0]
        cleanup.insert(0, ("storage.loop_detach", {"device": dev}))
        do("storage.format", {"device": dev, "fstype": "ext4"}, confirm=True, confirm_text=dev)
        do("storage.mount", {"device": dev, "mountpoint": MNT, "fstype": "auto"})
        cleanup.insert(0, ("storage.umount", {"mountpoint": MNT}))
        cleanup.insert(0, ("quota.disable", {"mountpoint": MNT}))
        do("quota.enable", {"mountpoint": "/"}, expect=("failed", "invalid"), confirm=True)
        do("quota.enable", {"mountpoint": MNT}, confirm=True)
        do("quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "2M", "block_hard": "4M", "inode_soft": "0", "inode_hard": "0"})
        do("quota.set", {"kind": "user", "name": U, "mountpoint": MNT, "block_soft": "5M", "block_hard": "4M", "inode_soft": "0", "inode_hard": "0"}, expect=("failed", "invalid"))
        r = run.read("quota.read", {})
        q = QT.parse_read(r.steps, QT.mounts(ex)) if r.status == "success" else {}
        row = next((x for x in (q.get(MNT, {}).get("users", []) if isinstance(q.get(MNT), dict) else []) if x.get("name") == U), None)
        check("repquota via helper shows the user's limits (hard 4096 KiB)", row and row.get("block_hard") == 4096, f"{r.status} {str(row)[:120]}")
        do("quota.disable", {"mountpoint": MNT}, confirm=True)
    if want("infra"):
        print("\n== infrastructure reads (root)")
        r = run.read("infra.sockets", {})
        check("ss -ltnupH as root shows sshd with its program", r.status == "success" and "sshd" in (r.steps[0].stdout if r.steps else ""), r.status)
        r = run.read("infra.check", {"service": "ssh"})
        check("sshd -t through the helper", r.status == "success", f"{r.status} {r.message[:120] if r.message else ''}")
        r = run.read("logins.failed", {"count": 20})
        check("lastb (btmp) through the helper", r.status == "success", r.status)
        print("\n== sysctl (runtime only, fs.inotify.max_user_watches +1 and back)")
        iw = int(open("/proc/sys/fs/inotify/max_user_watches").read())
        do("sysctl.set", {"key": "fs.inotify.max_user_watches", "value": str(iw + 1), "persist": False}, confirm=True)
        cleanup.insert(0, ("sysctl.set", {"key": "fs.inotify.max_user_watches", "value": str(iw), "persist": False}))
        do("sysctl.set", {"key": "fs.inotify.max_user_watches", "value": str(iw), "persist": False}, confirm=True)
        check("back to the original value", int(open("/proc/sys/fs/inotify/max_user_watches").read()) == iw)
    if want("infra"):
        print("\n== logs (no journald change on the manager)")
        do("log.logger", {"tag": "lac-test", "priority": "notice", "message": f"lac-test local {int(time.time())}"})
        do("log.vacuum", {"days": 3650}, confirm=True)
        r = run.read("log.rotate_check", {"config": "logrotate.conf"})
        check("logrotate -d /etc/logrotate.conf through the helper", r.status == "success", r.status)
        print("\n== /etc/hosts entry (managed block via the helper)")
        before = open("/etc/hosts").read()
        do("network.hosts_set", {"ip": "10.99.0.21", "names": ["lac-test-was", "lac-test-was.lab"]})
        cleanup.insert(0, ("network.hosts_remove", {"name": "lac-test-was"}))
        check("getent ahostsv4 lac-test-was", sh("getent", "ahostsv4", "lac-test-was").split()[:1] == ["10.99.0.21"])
        do("network.hosts_set", {"ip": "10.99.0.21", "names": ["lac-test-was", "lac-test-was.lab"]}, "no_change")
        do("network.hosts_remove", {"name": "lac-test-was"})
        cleanup.pop(0)
        check("/etc/hosts back to its original bytes", open("/etc/hosts").read() == before)
    if want("users"):
        print("\n== sudo rule (/etc/sudoers.d/lac-user-lac-test-u1, visudo via the helper)")
        sf = "/etc/sudoers.d/lac-user-lac-test-u1"
        if sh("getent", "passwd", "lac-test-u1").strip():
            do("sudo.grant", {"user": "lac-test-u1", "scope": "commands", "commands": "/usr/bin/id", "nopasswd": True}, confirm=True)
            cleanup.insert(0, ("sudo.revoke", {"user": "lac-test-u1"}))
            check("sudoers file present (dir listing)", os.path.basename(sf) in os.listdir("/etc/sudoers.d"))
            do("sudo.revoke", {"user": "lac-test-u1"}, confirm=True)
            check("sudoers file gone", os.path.basename(sf) not in os.listdir("/etc/sudoers.d"))
            print("\n== SSH key for lac-test-u1 (authorized_keys via the helper)")
            kd = tempfile.mkdtemp(prefix="lac-test-k")
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "lac-test", "-f", f"{kd}/k"], check=True)
            pub = open(f"{kd}/k.pub").read().strip()
            kfp = subprocess.run(["ssh-keygen", "-lf", f"{kd}/k.pub"], capture_output=True, text=True).stdout.split()[1]
            do("sshkey.add", {"user": "lac-test-u1", "key": pub}, confirm=True)
            cleanup.insert(0, ("sshkey.remove", {"user": "lac-test-u1", "fingerprint": kfp}))
            do("sshkey.remove", {"user": "lac-test-u1", "fingerprint": kfp}, confirm=True)
            subprocess.run(["rm", "-rf", kd])
    if want("storage") or want("luks"):
        print("\n== storage (loop image)")
        img = "/tmp/lac-test-disk.img"
        do("storage.image_create", {"path": img, "size_mb": 64})
        cleanup.append(("_rm", img))
        do("storage.loop_attach", {"image": img})
        dev = sh("losetup", "-j", img).split(":")[0]
        print("   loop:", dev)
        cleanup.insert(0, ("storage.loop_detach", {"device": dev}))
        if want("storage"):
            r = do("storage.format", {"device": dev, "fstype": "ext4", "label": "lactest"}, confirm=True, confirm_text=dev)
            do("storage.mount", {"device": dev, "mountpoint": "/mnt/lac-test-loop", "fstype": "auto"})
            cleanup.insert(0, ("storage.umount", {"mountpoint": "/mnt/lac-test-loop"}))
            print("   findmnt:", sh("findmnt", "/mnt/lac-test-loop").strip().splitlines()[-1:])
            fstab0 = open("/etc/fstab").read()
            do("storage.fstab_add", {"device": dev, "mountpoint": "/mnt/lac-test-loop"}, confirm=True)
            cleanup.insert(0, ("storage.fstab_remove", {"mountpoint": "/mnt/lac-test-loop"}))
            check("/etc/fstab: UUID=… /mnt/lac-test-loop … nofail", "/mnt/lac-test-loop  ext4  defaults,nofail  0  2" in open("/etc/fstab").read())
            do("storage.fstab_remove", {"mountpoint": "/mnt/lac-test-loop"}, confirm=True)
            check("/etc/fstab back to its original content", open("/etc/fstab").read() == fstab0)
            do("storage.umount", {"mountpoint": "/mnt/lac-test-loop"}, confirm=True)   # cleanup entry stays: a re-run is no_change
            print("\n== swap file (64 MiB in /var/tmp, not persisted)")
            sw = "/var/tmp/lac-test-swap"
            do("swap.file_create", {"path": sw, "size_mb": 64, "persist": False}, confirm=True)
            cleanup.insert(0, ("swap.file_remove", {"path": sw}))
            cleanup.insert(0, ("swap.off", {"path": sw}))
            do("swap.off", {"path": sw})
            do("swap.file_remove", {"path": sw}, confirm=True)
            check("swap file gone, /etc/fstab unchanged", not os.path.exists(sw) and open("/etc/fstab").read() == fstab0)
            print("\n== partitions (second loop image, parted through the helper)")
            pimg = "/tmp/lac-test-part.img"
            do("storage.image_create", {"path": pimg, "size_mb": 64})
            cleanup.append(("_rm", pimg))
            do("storage.loop_attach", {"image": pimg})
            pdev = sh("losetup", "-j", pimg).split(":")[0]
            cleanup.insert(0, ("storage.loop_detach", {"device": pdev}))
            do("part.mklabel", {"device": pdev, "label": "gpt"}, confirm=True, confirm_text=pdev)
            do("part.add", {"device": pdev, "start": "1MiB", "end": "100%"})
            check("lsblk: GPT and p1", sh("lsblk", "-dn", "-o", "PTTYPE", pdev).strip() == "gpt" and os.path.exists(pdev + "p1"))
            do("storage.format", {"device": pdev + "p1", "fstype": "ext4"}, confirm=True, confirm_text=pdev + "p1")
            do("part.remove", {"partition": pdev + "p1"}, confirm=True, confirm_text=pdev + "p1")
            root_disk = sh("lsblk", "-no", "PKNAME", sh("findmnt", "-no", "SOURCE", "/").strip()).strip()
            first = sh("lsblk", "-nr", "-o", "PATH,TYPE", f"/dev/{root_disk}").split()
            sys_part = next((first[i] for i in range(0, len(first), 2) if first[i + 1] == "part"), "")
            r = do("storage.format", {"device": sys_part, "fstype": "ext4"}, expect="failed", confirm=True, confirm_text=sys_part)
            check(f"format of {sys_part} (system disk) denied before running", not r.steps, (r.message or "")[:80])
        if want("luks"):
            print("\n== LUKS (on the loop device)")
            do("luks.format", {"device": dev, "passphrase": "Luks-Test-Pass-1"}, confirm=True, confirm_text=dev)
            do("luks.open", {"device": dev, "name": "lac-test-crypt", "passphrase": "Wrong-Pass-0"}, expect="failed")
            do("luks.open", {"device": dev, "name": "lac-test-crypt", "passphrase": "Luks-Test-Pass-1"})
            cleanup.insert(0, ("luks.close", {"name": "lac-test-crypt"}))
            print("   mapper:", os.path.exists("/dev/mapper/lac-test-crypt"))
            do("luks.close", {"name": "lac-test-crypt"})
finally:
    print("\n== cleanup")
    for aid, args in cleanup:
        if aid == "_rmdir_root":
            r = run.run("file.delete", {"path": args}, source="verify", actor="verify_privileged", confirm=True, confirm_text=os.path.basename(args)) if os.path.exists(args) else None
            print(f"   file.delete {args} -> {r.status if r else 'absent'}")
            continue
        if aid == "_rm":
            if os.path.exists(args):
                os.remove(args)
            continue
        try:   # one failing cleanup must not skip the rest
            r = run.run(aid, args, source="verify", actor="verify_privileged", confirm=True,
                        confirm_text=next(iter(args.values()), None) if args else None)
            print(f"   {aid} {args} -> {r.status}")
        except Exception as e:
            print(f"   {aid} {args} -> ERROR {e!r}")
    left = [x for x in sh("getent", "passwd").splitlines() + sh("getent", "group").splitlines() if x.startswith("lac-test-")]
    print("   leftover lac-test accounts/groups:", left or "none")
    print("   leftover /srv/lac-test-acl, /mnt/lac-test-quota:", os.path.exists("/srv/lac-test-acl"), os.path.ismount("/mnt/lac-test-quota"))
    print("   leftover md90 / lac-test loops:", "md90" in open("/proc/mdstat").read(), sh("losetup", "-a").count("lac-test"))
    print("   leftover NM profiles:", [x for x in sh("nmcli", "-t", "-f", "NAME", "con", "show").splitlines() if x.startswith("lac-test")] or "none")
    subprocess.run(["rm", "-rf", tmp])
print(f"\n{sum(results)}/{len(results)} checks OK")
