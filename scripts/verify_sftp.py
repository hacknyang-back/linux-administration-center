#!/usr/bin/env python3
"""SFTP-only chroot (Match Group) on a registered test node through the LAC HTTP API, checked with real logins.

usage: .venv/bin/python scripts/verify_sftp.py SERVER_NAME

A test user with an SSH key (made on the node) gets a shell before; after ssh.sftp_jail_set the same key only gets
SFTP, inside /srv/lac-test-sftp/<user> (pwd = /, upload works, /etc is unreachable, `ssh id` is refused); the panel
shows the LAC Match block and the effective chroot for that user; guards refuse an admin group and the group of the
account LAC itself uses; removing the block gives the shell back.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

G, U, ROOT, KEY = "lac-test-sftp", "lac-test-s1", "/srv/lac-test-sftp", "/root/lac-test-sftpkey"
SSH = ["ssh", "-i", KEY, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR"]
SFTP = ["sftp", "-i", KEY, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-b"]
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def as_root(argv, stdin=None):
    return FX.run(["sudo", "-n", "--"] + argv, stdin=stdin, timeout=60)


def shell_login():
    return as_root(SSH + [f"{U}@127.0.0.1", "id", "-un"])


def sftp(batch):
    return as_root(SFTP + ["-", f"{U}@127.0.0.1"], stdin=batch)


def panel(user=""):
    return c.get("/api/infra/ssh", params={"user": user} if user else {}, headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])

    print("\n== A. test group, user, key, chroot dirs (root-owned path, writable upload/)")
    do(T, "group.create", {"group": G}, "success")
    do(T, "user.create", {"username": U, "comment": "LAC sftp test", "groups": [G]}, "success")
    fixture(["sh", "-c", f"rm -f {KEY} {KEY}.pub && ssh-keygen -q -t ed25519 -N '' -f {KEY} && install -d -o {U} -g {U} -m 700 /home/{U}/.ssh && "
                         f"install -o {U} -g {U} -m 600 {KEY}.pub /home/{U}/.ssh/authorized_keys && "
                         f"install -d -o root -g root -m 755 {ROOT} {ROOT}/{U} && install -d -o {U} -g {U} -m 755 {ROOT}/{U}/upload"])
    r = shell_login()
    check("before: the key gives a shell (ssh id -un)", r.returncode == 0 and r.stdout.strip() == U, r.stdout.strip() or r.stderr.strip()[:100])

    print("\n== B. guards")
    do(T, "ssh.sftp_jail_set", {"group": "sudo", "chroot": ROOT + "/%u"}, "failed", confirm=True, label="(admin group → deny)")
    do(T, "ssh.sftp_jail_set", {"group": srv["user"], "chroot": ROOT + "/%u"}, "failed", confirm=True, label="(LAC's own group → deny)")
    do(T, "ssh.sftp_jail_set", {"group": G, "chroot": "/srv/../etc"}, "invalid", label="(bad chroot)")

    print("\n== C. set the jail")
    r = do(T, "ssh.sftp_jail_set", {"group": G, "chroot": ROOT + "/%u"}, "success", confirm=True)
    do(T, "ssh.sftp_jail_set", {"group": G, "chroot": ROOT + "/%u"}, "no_change", confirm=True, label="(again)")
    p = panel(U)
    blk = [b for b in p["match"] if b["criteria"] == f"Group {G}"]
    check("panel: Match Group block marked as LAC's", blk and G in p.get("lac", {}), str(p.get("lac")))
    check("panel: sshd -T -C user=… shows the chroot and internal-sftp",
          p["effective"].get("chrootdirectory", "").startswith(ROOT) and "internal-sftp" in p["effective"].get("forcecommand", ""),
          f"{p['effective'].get('chrootdirectory')} / {p['effective'].get('forcecommand')}")

    print("\n== D. real logins")
    r = shell_login()
    check("ssh shell refused: 'This service allows sftp connections only.'", r.returncode != 0 and "sftp connections only" in (r.stdout + r.stderr),
          (r.stdout + r.stderr).strip()[:100])
    r = sftp("pwd\nput /etc/hostname upload/h.txt\nls upload\n")
    check("sftp: pwd is / (inside the chroot), upload works", r.returncode == 0 and 'Remote working directory: /' in r.stdout and "h.txt" in r.stdout,
          r.stdout.replace("\n", " | ")[:160] or r.stderr[:160])
    check("uploaded file is in /srv/lac-test-sftp/<user>/upload on the node", as_root(["test", "-f", f"{ROOT}/{U}/upload/h.txt"]).returncode == 0)
    r = sftp("ls /etc\n")
    check("sftp cannot see /etc (chroot)", r.returncode != 0, (r.stdout + r.stderr).strip()[-100:])

    print("\n== E. broken chroot ownership → login refused, panel shows why")
    fixture(["chmod", "775", ROOT])
    r = sftp("pwd\n")
    check("group-writable parent: sftp login fails", r.returncode != 0, (r.stdout + r.stderr).strip()[-100:])
    p = panel(U)
    eff = p["effective"].get("chrootdirectory", "")
    probs = p.get("chroot", {}).get(eff)
    check("panel names the bad component", probs and any(ROOT in x and "writable" in x for x in probs), f"{eff}: {probs}")
    fixture(["chmod", "755", ROOT])
    check("fixed: sftp works again", sftp("pwd\n").returncode == 0)

    print("\n== F. remove")
    do(T, "ssh.sftp_jail_remove", {"group": G}, "success", confirm=True)
    do(T, "ssh.sftp_jail_remove", {"group": G}, "no_change", confirm=True, label="(again)")
    r = shell_login()
    check("after removal: shell login works again", r.returncode == 0 and r.stdout.strip() == U, r.stdout.strip() or r.stderr.strip()[:100])


def cleanup():
    if T:
        cur = FX.run(["sudo", "-n", "grep", "-c", f"BEGIN LAC sftp-{G}$", "/etc/ssh/sshd_config"]).stdout.strip()
        if cur not in ("", "0"):
            do(T, "ssh.sftp_jail_remove", {"group": G}, "success", confirm=True, label="(cleanup)")
    fixture(["sh", "-c", f"pkill -KILL -u {U} 2>/dev/null; userdel -r {U} 2>/dev/null; groupdel {G} 2>/dev/null; rm -rf {ROOT} {KEY} {KEY}.pub; "
                         "rm -f /etc/ssh/sshd_config.*~; true"])
    left = FX.run(["sh", "-c", f"getent passwd {U} | wc -l; getent group {G} | wc -l; ls -d {ROOT} 2>/dev/null | wc -l; "
                               "sudo -n grep -c 'LAC sftp' /etc/ssh/sshd_config; sudo -n sshd -t && echo sshd-ok; systemctl is-active ssh"])
    print("   leftovers (user, group, dir, LAC lines), sshd:", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
