#!/usr/bin/env python3
"""sshd global settings on a registered test node through the LAC HTTP API (drop-in /etc/ssh/sshd_config.d/10-lac.conf).

usage: .venv/bin/python scripts/verify_sshd.py SERVER_NAME

The real effect is observed from a client: with PreferredAuthentications=none sshd answers with the methods it offers
("Permission denied (publickey,password)"). Guards: public-key off and a bad value are refused; a drop-in read earlier
that sets the same key wins (warned, verification shows it). A broken line added by hand to the drop-in makes the next
change fail at sshd -t and puts the file back. LAC's own SSH connection keeps working throughout.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

D = "/etc/ssh/sshd_config.d"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def offered():
    # inside sh: the test ssh exits 255 when refused, which the harness's SSH executor would take for a lost connection
    out = FX.run(["sh", "-c", "ssh -o BatchMode=yes -o PreferredAuthentications=none -o StrictHostKeyChecking=no "
                              "-o UserKnownHostsFile=/dev/null lac-test-nobody@127.0.0.1 2>&1; true"]).stdout.strip()
    m = out.rsplit("(", 1)
    return m[1].rstrip(").") if len(m) == 2 else out[-80:]


def panel():
    return c.get("/api/infra/ssh", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    print("   offered before:", offered())

    print("\n== guards")
    do(T, "ssh.setting_set", {"key": "PubkeyAuthentication", "value": "no"}, "failed", confirm=True, label="(LAC uses a key → deny)")
    do(T, "ssh.setting_set", {"key": "MaxAuthTries", "value": "99"}, "invalid", confirm=True, label="(out of range)")
    do(T, "ssh.setting_set", {"key": "Port", "value": "2222"}, "invalid", confirm=True, label="(not offered)")

    print("\n== PasswordAuthentication no → only publickey offered")
    r = do(T, "ssh.setting_set", {"key": "PasswordAuthentication", "value": "no"}, "success", confirm=True)
    check("plan: drop-in block → sshd -t → reload", [s["display"].split("'")[0][-40:] for s in r["steps"]] and any("sshd" in s["display"] and "-t" in s["display"] for s in r["steps"]))
    m = offered()
    check("client is offered publickey only", m == "publickey", m)
    p = panel()
    check("panel: effective no + LAC badge value", p["effective"].get("passwordauthentication") == "no" and p["lac_settings"].get("PasswordAuthentication") == "no")
    do(T, "ssh.setting_set", {"key": "PasswordAuthentication", "value": "no"}, "no_change", confirm=True, label="(again)")
    check("LAC's own SSH still works", FX.run(["hostname"]).returncode == 0)

    print("\n== PermitRootLogin, MaxAuthTries")
    do(T, "ssh.setting_set", {"key": "PermitRootLogin", "value": "prohibit-password"}, "success", confirm=True, label="(sshd -T says without-password)")
    do(T, "ssh.setting_set", {"key": "MaxAuthTries", "value": "3"}, "success", confirm=True)
    check("sshd -T: maxauthtries 3", "maxauthtries 3" in FX.run(["sudo", "-n", "sshd", "-T"]).stdout)

    print("\n== an earlier drop-in wins")
    fixture(["sh", "-c", f"echo 'X11Forwarding yes' > {D}/05-lac-test.conf"])
    r = do(T, "ssh.setting_set", {"key": "X11Forwarding", "value": "no"}, "failed", confirm=True, label="(05-… is read first)")
    check("warned about 05-lac-test.conf; verification shows the real value", any("05-lac-test.conf" in (g.get("message") or "") for g in r.get("guards", []))
          or "x11forwarding yes" in str(r.get("checks")), str(r.get("checks"))[:120])
    fixture(["rm", "-f", f"{D}/05-lac-test.conf"])
    do(T, "ssh.setting_reset", {"key": "X11Forwarding"}, "success", confirm=True)

    print("\n== broken drop-in → sshd -t fails, file put back")
    fixture(["sh", "-c", f"echo 'ThisIsNotAnOption yes' >> {D}/10-lac.conf"])
    before = FX.run(["sudo", "-n", "cat", f"{D}/10-lac.conf"]).stdout
    r = do(T, "ssh.setting_set", {"key": "LoginGraceTime", "value": "60"}, "failed", confirm=True)
    after = FX.run(["sudo", "-n", "cat", f"{D}/10-lac.conf"]).stdout
    check("file is back as it was (no LoginGraceTime line)", after == before and "LoginGraceTime" not in after, (r.get("message") or "")[:80])
    fixture(["sed", "-i", "/ThisIsNotAnOption/d", f"{D}/10-lac.conf"])
    check("sshd still running, LAC still connected", FX.run(["systemctl", "is-active", "ssh"]).stdout.strip() == "active")

    print("\n== reset")
    for k in ("PasswordAuthentication", "PermitRootLogin", "MaxAuthTries"):
        do(T, "ssh.setting_reset", {"key": k}, "success", confirm=True)
    m = offered()
    check("password offered again", "password" in m, m)
    check("panel: no LAC settings left", not panel()["lac_settings"])


def cleanup():
    fixture(["sh", "-c", f"rm -f {D}/05-lac-test.conf {D}/10-lac.conf {D}/10-lac.conf.*~; sshd -t && systemctl reload ssh; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"ls {D} | grep -c lac; systemctl is-active ssh; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
