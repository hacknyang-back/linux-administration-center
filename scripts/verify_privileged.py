#!/usr/bin/env python3
"""Real verification of privileged actions through the installed root helper, on lac-test-* objects only.
Safe for the dev VM: never touches ens32, the default route, DNS or outbound firewall; never enables UFW.
Everything created is removed at the end (also on failure).

usage: .venv/bin/python scripts/verify_privileged.py [--only users,services,network,firewall,storage,luks,auto-rollback]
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
    ok = r.status == expect and (expect != "success" or r.verified is not False)
    results.append(ok)
    print(f"{'OK  ' if ok else 'FAIL'} {aid:28} {r.status:22} verified={r.verified} priv={r.privileged} {'' if ok else (r.message or '')[:300]}")
    for c in r.checks:
        if not c.passed:
            print(f"      ✘ {c.description}: {c.display}\n        {c.output[:300]}")
    return r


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
        do("group.delete", {"group": "lac-test-g2"}, expect="failed")    # still someone's primary group
        do("user.delete", {"username": "root"}, expect="failed")          # deny guard
        do("user.delete", {"username": getpass.getuser()}, expect="failed")
        os.makedirs(tmp + "/f", exist_ok=True)
        open(tmp + "/f/lac-test-owned.txt", "w").write("x")
        do("file.chown", {"path": tmp + "/f/lac-test-owned.txt", "owner": "lac-test-u1", "group": "lac-test-g1"})
        print("   ls -l:", sh("ls", "-l", tmp + "/f/lac-test-owned.txt").strip())
        do("file.chmod", {"path": tmp + "/f/lac-test-owned.txt", "mode": "0600"})   # now owned by another user → helper
        do("file.chown", {"path": tmp + "/f/lac-test-owned.txt", "owner": getpass.getuser(), "group": getpass.getuser()})

    if want("services"):
        print("\n== services (lac-test-sleep.service)")
        do("service.start", {"unit": "lac-test-sleep.service"})
        cleanup.insert(0, ("service.stop", {"unit": "lac-test-sleep.service"}))
        do("service.restart", {"unit": "lac-test-sleep.service"})
        do("service.enable", {"unit": "lac-test-sleep.service"})
        do("service.disable", {"unit": "lac-test-sleep.service"})
        do("service.stop", {"unit": "lac-test-sleep.service"})
        print("   is-active:", sh("systemctl", "is-active", "lac-test-sleep.service").strip())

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
            do("storage.umount", {"mountpoint": "/mnt/lac-test-loop"}, confirm=True)   # cleanup entry stays: a re-run is no_change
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
    print("   leftover NM profiles:", [x for x in sh("nmcli", "-t", "-f", "NAME", "con", "show").splitlines() if x.startswith("lac-test")] or "none")
    subprocess.run(["rm", "-rf", tmp])
print(f"\n{sum(results)}/{len(results)} checks OK")
