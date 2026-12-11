#!/usr/bin/env python3
"""Samba shares and users on a registered test node through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_samba.py SERVER_NAME

  A. samba installed through LAC (removed again at the end if it was not there); smb.conf backed up and restored.
  B. A [lac-test-cli] share written by hand into smb.conf is discovered (testparm -s) and not marked as LAC's.
  C. LAC share [lac-test-share] (managed block, testparm-validated, smbcontrol reload) with valid users = a test user.
     samba.user_add sets both Samba passwords through LAC (0600 secret-file channel; checked: not in steps / audit, no
     file left) — the real smbclient logins below prove the passwords arrived intact.
  D. Real SMB access from the node itself (smbclient): the allowed user uploads a file that lands on disk owned by that
     user; an open session is shown by smbstatus; a second Samba user not in valid users is denied.
  E. Share made read-only → upload refused. samba.user_remove → that user's login fails.
  F. Share removed → gone from testparm; the hand-written share untouched.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
SH, PATH, U1, U2 = "lac-test-share", "/srv/lac-test-share", "lac-test-smb", "lac-test-smb2"
PW = "Lac-Test-Smb-1"          # throwaway password of throwaway test accounts on the test node
ORIG = "/root/lac-test-smb.conf.orig"
was_installed = True


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def smb():
    return c.get("/api/infra/samba", headers={"X-LAC-Target": str(T)}).json()


def client(user, cmd):
    """smbclient on the node with an auth file (password not in argv)."""
    return FX.run(["sudo", "-n", "sh", "-c", f"printf 'username = {user}\\npassword = {PW}\\n' > /root/lac-test-auth && chmod 600 /root/lac-test-auth && "
                                             f"smbclient //127.0.0.1/{SH} -A /root/lac-test-auth -c '{cmd}'; r=$?; rm -f /root/lac-test-auth; exit $r"])


def share(writable):
    return {"name": SH, "path": PATH, "writable": writable, "browseable": True, "guest": False, "valid_users": [U1], "comment": "LAC test"}


def main():
    global T, was_installed
    T = add_server(NAME, srv["user"])
    was_installed = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' samba 2>/dev/null | grep -q 'ok installed'"]).returncode == 0

    print("\n== A. install")
    do(T, "package.install", {"packages": ["samba", "smbclient"]}, ("success", "no_change"))
    fixture(["cp", "-p", "/etc/samba/smb.conf", ORIG])

    print("\n== B. hand-written share discovered")
    fixture(["sh", "-c", "install -d -m 0755 /srv/lac-test-cli && printf '\\n[lac-test-cli]\\n   path = /srv/lac-test-cli\\n   read only = yes\\n' >> /etc/samba/smb.conf"])
    d = smb()
    cli = [s for s in d["shares"] if s["name"] == "lac-test-cli"]
    check("[lac-test-cli] listed from testparm, not LAC's", cli and "lac-test-cli" not in d["lac"], str(cli))

    print("\n== C. LAC share + users")
    fixture(["sh", "-c", f"useradd -M -s /usr/sbin/nologin {U1}; useradd -M -s /usr/sbin/nologin {U2}; install -d -o {U1} -m 0755 {PATH}"])
    shown = ""
    for u in (U1, U2):
        shown += json.dumps(do(T, "samba.user_add", {"username": u, "password": PW}, "success"))
    shown += json.dumps(c.get("/api/audit", params={"limit": 50}).json())
    check("Samba password in no step, result or audit entry", PW not in shown)
    left = FX.run(["sudo", "-n", "sh", "-c", "ls /root | grep -c lac-secret"]).stdout.strip()
    check("no secret file left on the node", left == "0", f"node={left}")
    do(T, "samba.share_add", {**share(True), "path": "/etc"}, "failed", label="(system dir: deny)")
    do(T, "samba.share_add", share(True), "success", label="(rw, valid users)")
    d = smb()
    mine = [s for s in d["shares"] if s["name"] == SH]
    check("share shown as LAC's with valid users", mine and SH in d["lac"] and mine[0].get("valid users") == U1, str(mine))
    check("both Samba users listed (pdbedit -L)", {U1, U2} <= set(d["users"]), str(d["users"]))

    print("\n== D. real SMB access")
    r = client(U1, "put /etc/hostname lac-test.txt")
    owner = FX.run(["stat", "-c", "%U", f"{PATH}/lac-test.txt"]).stdout.strip()
    check("allowed user uploads; file on disk owned by that user", r.returncode == 0 and owner == U1, f"rc={r.returncode} owner={owner}")
    fixture(["sh", "-c", f"printf 'username = {U1}\\npassword = {PW}\\n' > /root/lac-test-auth2 && chmod 600 /root/lac-test-auth2 && "
                         f"setsid sh -c 'sleep 25 | smbclient //127.0.0.1/{SH} -A /root/lac-test-auth2' </dev/null >/dev/null 2>&1 & sleep 3; rm -f /root/lac-test-auth2"])
    d = smb()
    check("open session shown (smbstatus -S)", any(x["share"] == SH for x in d["connections"]), str(d["connections"]))
    r = client(U2, "ls")
    check("user not in valid users is denied", r.returncode != 0 and "DENIED" in (r.stdout + r.stderr), (r.stdout + r.stderr).strip()[-80:])

    print("\n== E. read-only, user removed")
    do(T, "samba.share_add", share(False), "success", label="(read only)")
    r = client(U1, "put /etc/hostname lac-test-2.txt")
    check("upload refused on the read-only share", "DENIED" in (r.stdout + r.stderr) or r.returncode != 0, (r.stdout + r.stderr).strip()[-80:])
    do(T, "samba.user_remove", {"username": U1}, "success", confirm=True)
    r = client(U1, "ls")
    check("removed Samba user can no longer log in", r.returncode != 0, (r.stdout + r.stderr).strip()[-80:])

    print("\n== F. remove share")
    time.sleep(1)
    do(T, "samba.share_remove", {"name": SH}, "success", confirm=True)
    d = smb()
    check("share gone, hand-written share untouched", not any(s["name"] == SH for s in d["shares"]) and any(s["name"] == "lac-test-cli" for s in d["shares"]))


def cleanup():
    fixture(["sh", "-c", f"pkill -x smbclient; test -f {ORIG} && cp -p {ORIG} /etc/samba/smb.conf; rm -f {ORIG} /etc/samba/smb.conf.lac-bak* /etc/samba/smb.conf.*~; "
                         f"for u in {U1} {U2}; do smbpasswd -x $u >/dev/null 2>&1; userdel $u 2>/dev/null; done; rm -rf {PATH} /srv/lac-test-cli; "
                         "smbcontrol smbd reload-config 2>/dev/null; true"])
    if not was_installed and T:
        do(T, "package.remove", {"packages": ["samba", "smbclient", "samba-common-bin"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"ls -d {PATH} /srv/lac-test-cli 2>/dev/null | wc -l; getent passwd {U1} {U2} | wc -l; grep -c lac-test /etc/samba/smb.conf 2>/dev/null || true"])
    print("   leftovers (dirs, users, smb.conf lines):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
