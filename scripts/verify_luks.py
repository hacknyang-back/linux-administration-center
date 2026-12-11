#!/usr/bin/env python3
"""LUKS on a registered test node through the LAC HTTP API (passphrase via the 0600 secret-file channel).

usage: .venv/bin/python scripts/verify_luks.py SERVER_NAME

cryptsetup is installed through LAC if missing (removed again at the end). A loop image is the test device.
format (retype) → isLuks, header via /api/luks/dump on the target → wrong passphrase refused → open → ext4 + a file →
close → reopen: the file is still there → the passphrase also opens it with the plain CLI (`--key-file=-`, the local
LAC way: same key, no newline) → no passphrase in steps/audit, no secret file left.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

IMG, MAP, PW = "/var/tmp/lac-test-luks.img", "lac-test-luks", "Lac Luks'Pw-1\\x"
T, DEV = None, None
installed_before = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def main():
    global T, DEV, installed_before
    T = add_server(NAME, srv["user"])
    # shortcut: a cryptsetup left by an earlier run of this script counts as "installed before"; remove it by hand then
    installed_before = FX.run(["dpkg-query", "-W", "-f", "${Status}", "cryptsetup"]).stdout.strip() == "install ok installed"
    do(T, "package.install", {"packages": ["cryptsetup"]}, ("success", "no_change"))
    DEV = fixture(["sh", "-c", f"truncate -s 64M {IMG} && losetup -f --show {IMG}"]).stdout.strip()
    print("   test device:", DEV)

    print("\n== format, header")
    do(T, "luks.format", {"device": DEV, "passphrase": PW}, "confirmation_required", label="(retype required)")
    r1 = do(T, "luks.format", {"device": DEV, "passphrase": PW}, "success", confirm=True, confirm_text=DEV)
    luks = [x for x in c.get("/api/storage", headers={"X-LAC-Target": str(T)}).json().get("luks", []) if x.get("path") == DEV]
    check("storage page lists it as crypto_LUKS", bool(luks), str(luks)[:120])
    d = c.get("/api/luks/dump", params={"device": DEV}, headers={"X-LAC-Target": str(T)}).json()
    check("luksDump from the target: LUKS2, one keyslot", d["status"] == "success" and "Version:       \t2" in d["output"] and "0: luks2" in d["output"], d["command"])

    print("\n== open / close")
    do(T, "luks.open", {"device": DEV, "name": MAP, "passphrase": PW + "x"}, "failed", label="(wrong passphrase)")
    check("no mapping after the wrong passphrase", FX.run(["test", "-e", f"/dev/mapper/{MAP}"]).returncode != 0)
    r2 = do(T, "luks.open", {"device": DEV, "name": MAP, "passphrase": PW}, "success")
    fixture(["sh", "-c", f"mkfs.ext4 -q /dev/mapper/{MAP} && mkdir -p /mnt/{MAP} && mount /dev/mapper/{MAP} /mnt/{MAP} && echo LAC-SECRET-DATA > /mnt/{MAP}/f && umount /mnt/{MAP}"])
    do(T, "luks.close", {"name": MAP}, "success")
    check("raw device shows no plaintext", "LAC-SECRET-DATA" not in FX.run(["sh", "-c", f"sudo -n strings {DEV} | grep -c LAC-SECRET-DATA || true"]).stdout.replace("0", ""))
    do(T, "luks.open", {"device": DEV, "name": MAP, "passphrase": PW}, "success")
    got = fixture(["sh", "-c", f"mount /dev/mapper/{MAP} /mnt/{MAP} && cat /mnt/{MAP}/f; umount /mnt/{MAP}"]).stdout.strip()
    check("reopened: the file is still there", got == "LAC-SECRET-DATA", got)
    do(T, "luks.close", {"name": MAP}, "success")

    print("\n== same key as the local LAC path (stdin, no newline)")
    r = FX.run(["sudo", "-n", "cryptsetup", "open", "--test-passphrase", "--key-file=-", DEV], stdin=PW)
    check("cryptsetup --key-file=- accepts the passphrase", r.returncode == 0, r.stderr.strip()[:80])

    print("\n== secrets")
    shown = json.dumps([r1, r2]) + json.dumps(c.get("/api/audit", params={"limit": 50}).json())
    check("passphrase in no step, result or audit entry", PW not in shown and "Luks'Pw" not in shown)
    check("planned: copy (file) + cryptsetup --key-file FILE", any("ansible.builtin.copy" in s["display"] for s in r2["steps"])
          and any("--key-file" in s["display"] and "/root/lac-secret-" in s["display"] for s in r2["steps"]))
    left = FX.run(["sudo", "-n", "sh", "-c", "ls /root | grep -c lac-secret"]).stdout.strip()
    check("no secret file left on the node", left == "0", f"node={left}")


def cleanup():
    fixture(["sh", "-c", f"umount /mnt/{MAP} 2>/dev/null; cryptsetup close {MAP} 2>/dev/null; rmdir /mnt/{MAP} 2>/dev/null; "
                         f"for l in $(losetup -j {IMG} -O NAME -n); do losetup -d $l; done; rm -f {IMG} /root/lac-secret-*; true"])
    if installed_before is False and T:
        do(T, "package.remove", {"packages": ["cryptsetup"], "purge": True}, ("success", "no_change"), confirm=True, confirm_text="cryptsetup", label="(cleanup; essential → retype)")
    left = FX.run(["sh", "-c", f"ls /dev/mapper | grep -c lac-test; losetup -j {IMG} | wc -l; ls {IMG} 2>/dev/null | wc -l; systemctl is-active mariadb"])
    print("   leftovers (mapper, loop, image), mariadb:", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
