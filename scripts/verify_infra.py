#!/usr/bin/env python3
"""Infrastructure services on a registered test node through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_infra.py SERVER_NAME

  A. Status: GET /api/infra shows the node's real MariaDB (unit active, 3306 owned by its process), sshd on 22, and port 53
     held by another program (systemd-resolved) instead of a false "DNS running".
  B. Nginx: installed through LAC, shown running with port 80 owned by nginx; a broken config (FIXTURE) makes `nginx -t`
     (infra.check) and service.restart fail and the unit "failed" on screen; removing it and restarting recovers.
     Nginx is removed again at the end.
  C. SFTP chroot set up on the command line (FIXTURE: group, user, /srv/lac-test-sftp, sshd_config.d drop-in for the test
     group only, `sshd -t` before every reload): GET /api/infra/ssh shows the Match block, sshd -T -C user=… shows
     ChrootDirectory + ForceCommand internal-sftp; a real sftp upload with a throwaway key works; a group-writable chroot is
     reported AND really breaks the login; fixing the mode recovers. Everything is removed at the end.
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, REAL, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
GRP, USR, CH = "lac-test-sftp", "lac-test-sf", "/srv/lac-test-sftp"
DROP = "/etc/ssh/sshd_config.d/lac-test-sftp.conf"
BAD = "/etc/nginx/conf.d/lac-test-broken.conf"
KEY = tempfile.mkdtemp(prefix="lac-test-key-") + "/k"
nginx_was_installed = False


def infra():
    return {s["id"]: s for s in c.get("/api/infra", headers={"X-LAC-Target": str(T)}).json()["services"]}


def port(s, p):
    return next(x for x in s["ports"] if x["port"] == p)


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def sftp(batch: str):
    """Real SFTP session from the manager with the throwaway key (host key = the admin-trusted LAC known_hosts)."""
    r = subprocess.run(["sftp", "-b", "-", "-i", KEY, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                        "-o", f"UserKnownHostsFile={REAL.data_dir}/ssh/known_hosts", "-o", "StrictHostKeyChecking=yes",
                        "-P", str(srv["port"]), f"{USR}@{srv['host']}"], input=batch, capture_output=True, text=True, timeout=60)
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    global T, nginx_was_installed
    T = add_server(NAME, srv["user"])

    print("\n== A. real status")
    s = infra()
    m = s["mariadb"]
    check("MariaDB unit active, 3306 owned by it", m["units"][0]["ActiveState"] == "active" and port(m, "3306/tcp")["state"] == "listening",
          f"{m['units'][0]['ActiveState']} {port(m, '3306/tcp')}")
    check("sshd owns 22/tcp", port(s["ssh"], "22/tcp")["state"] == "listening")
    p53 = port(s["dns"], "53/udp")
    check("BIND not installed; 53/udp shown as another program's", not any(s["dns"]["packages"].values()) and p53["state"] in ("other", "closed"), str(p53))
    do(T, "infra.check", {"service": "mariadb"}, "success", label="(mariadb-admin ping)")
    do(T, "infra.check", {"service": "ssh"}, "success", label="(sshd -t)")
    nginx_was_installed = bool(s["nginx"]["packages"]["nginx"])

    print("\n== B. nginx: install, break, recover")
    do(T, "package.install", {"packages": ["nginx"]}, ("success", "no_change"))
    n = infra()["nginx"]
    check("nginx active, 80 owned by nginx", n["units"][0]["ActiveState"] == "active" and port(n, "80/tcp")["state"] == "listening", str(port(n, "80/tcp")))
    do(T, "infra.check", {"service": "nginx"}, "success", label="(nginx -t)")
    fixture(["sh", "-c", f"echo 'server {{ listen 80; this_is_not_a_directive on; }}' > {BAD}"])
    r = do(T, "infra.check", {"service": "nginx"}, "failed", label="(broken config)")
    out = " ".join(st.get("stderr", "") + st.get("stdout", "") for st in r.get("steps", []))
    check("nginx -t output names the bad file", "lac-test-broken.conf" in out, out[-120:])
    do(T, "service.restart", {"unit": "nginx"}, "failed", confirm=True, label="(restart with bad config)")
    n = infra()["nginx"]
    check("unit shown failed, port 80 no longer nginx's", n["units"][0]["ActiveState"] == "failed" and port(n, "80/tcp")["state"] != "listening",
          f"{n['units'][0]['ActiveState']} {port(n, '80/tcp')['state']}")
    fixture(["rm", "-f", BAD])
    do(T, "infra.check", {"service": "nginx"}, "success", label="(fixed)")
    do(T, "service.restart", {"unit": "nginx"}, "success", confirm=True, label="(recover)")
    n = infra()["nginx"]
    check("recovered: active, 80 owned by nginx", n["units"][0]["ActiveState"] == "active" and port(n, "80/tcp")["state"] == "listening")

    print("\n== C. SFTP chroot (configured on the CLI)")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", KEY], check=True)
    pub = open(KEY + ".pub").read().strip()
    fixture(["sh", "-c", f"groupadd {GRP} && useradd -m -g {GRP} -s /usr/sbin/nologin {USR} && "
                         f"install -d -o {USR} -m 0700 /home/{USR}/.ssh && echo '{pub}' > /home/{USR}/.ssh/authorized_keys && "
                         f"chown {USR} /home/{USR}/.ssh/authorized_keys && chmod 600 /home/{USR}/.ssh/authorized_keys && "
                         f"install -d -o root -g root -m 0755 {CH} && install -d -o {USR} -g {GRP} -m 0755 {CH}/upload && "
                         f"printf 'Match Group {GRP}\\n    ChrootDirectory {CH}\\n    ForceCommand internal-sftp\\n    AllowTcpForwarding no\\n' > {DROP} && "
                         "sshd -t && systemctl reload ssh"])
    d = c.get("/api/infra/ssh", params={"user": USR}, headers={"X-LAC-Target": str(T)}).json()
    eff = d.get("effective", {})
    check("Match block from the drop-in listed", any(b["criteria"] == f"Group {GRP}" for b in d["match"]), str([b["criteria"] for b in d["match"]]))
    check("sshd -T -C user=…: chroot + internal-sftp", eff.get("chrootdirectory") == CH and eff.get("forcecommand") == "internal-sftp", str({k: eff.get(k) for k in ("chrootdirectory", "forcecommand")}))
    check("chroot path OK", d["chroot"].get(CH) == [], str(d["chroot"]))
    rc, out = sftp("put /etc/hostname upload/lac-test.txt\nls upload\n")
    landed = FX.run(["test", "-f", f"{CH}/upload/lac-test.txt"]).returncode == 0
    check("real sftp upload works, file is inside the chroot", rc == 0 and landed, out[-80:])
    fixture(["chmod", "0775", CH])
    d = c.get("/api/infra/ssh", params={"user": USR}, headers={"X-LAC-Target": str(T)}).json()
    check("group-writable chroot reported", any("writable" in p for p in d["chroot"].get(CH, [])), str(d["chroot"]))
    rc, out = sftp("ls\n")
    check("…and the login really fails", rc != 0, out[-80:])
    fixture(["chmod", "0755", CH])
    rc, out = sftp("ls upload\n")
    check("fixed mode: sftp works again", rc == 0 and "lac-test.txt" in out, out[-60:])


def cleanup():
    fixture(["sh", "-c", f"rm -f {DROP} {BAD}; sshd -t && systemctl reload ssh; pkill -KILL -u {USR} 2>/dev/null; "
                         f"userdel -r {USR} 2>/dev/null; groupdel {GRP} 2>/dev/null; rm -rf {CH}; true"])
    if not nginx_was_installed and T:
        do(T, "package.remove", {"packages": ["nginx", "nginx-common", "nginx-core"], "purge": True}, ("success", "no_change", "failed"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"test -e {DROP} && echo drop; getent passwd {USR} | wc -l; test -e {CH} && echo chroot || echo nochroot; "
                               "dpkg -l nginx 2>/dev/null | grep -c ^ii; systemctl is-active ssh"])
    print("   leftovers (user, chroot, nginx installed, ssh):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
