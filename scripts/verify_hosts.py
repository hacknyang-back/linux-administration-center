#!/usr/bin/env python3
"""Host name (hostnamectl) and /etc/hosts entries on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_hosts.py SERVER_NAME

network.hostname → hostname, /etc/hostname and the 127.0.1.1 line agree, sudo does not complain ("unable to resolve host"),
LAC keeps working (it connects by address); renamed back at the end. network.hosts_set → getent hosts resolves the name and
alias to the address, a real ping by name uses it, the panel lists the entry with the LAC badge; same entry → no_change;
a name already on a hand-written line → warning; hosts_remove → getent no longer resolves it. /etc/hosts restored.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

BAK, NEW = "/root/lac-test-hosts.bak", "lac-test-node"
T, old = None, ""


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def net():
    return c.get("/api/network", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T, old
    T = add_server(NAME, srv["user"])
    fixture(["cp", "-p", "/etc/hosts", BAK])
    old = FX.run(["hostname"]).stdout.strip()

    print("\n== host name")
    do(T, "network.hostname", {"hostname": "bad_name!"}, "invalid", confirm=True, label="(invalid)")
    do(T, "network.hostname", {"hostname": NEW}, "success", confirm=True)
    sudo = FX.run(["sh", "-c", "sudo -n true 2>&1"]).stdout
    check("sudo does not warn 'unable to resolve host'", "unable to resolve" not in sudo and "확인할 수 없음" not in sudo, sudo.strip()[:80])
    check("panel shows the new name", net()["hostname"] == NEW)
    do(T, "network.hostname", {"hostname": NEW}, "no_change", confirm=True, label="(again)")
    do(T, "network.hostname", {"hostname": old}, "success", confirm=True, label="(back)")

    print("\n== /etc/hosts")
    r = do(T, "network.hosts_set", {"ip": "10.99.0.21", "names": ["was-01", "was-01.lab"]}, "success")
    check("checks: getent for name and alias", len(r.get("checks", [])) == 2 and all(x["passed"] for x in r["checks"]))
    p = FX.run(["sh", "-c", "ping -c1 -W1 was-01 2>&1 | head -1"]).stdout
    check("ping by name uses the address", "10.99.0.21" in p, p.strip())
    e = next((x for x in net()["hosts"] if "was-01" in x["names"]), {})
    check("panel lists it with LAC badge", e.get("lac") and e.get("ip") == "10.99.0.21", str(e))
    do(T, "network.hosts_set", {"ip": "10.99.0.21", "names": ["was-01", "was-01.lab"]}, "no_change", label="(again)")
    fixture(["sh", "-c", "echo '10.99.0.99 web-01' >> /etc/hosts"])
    r = do(T, "network.hosts_set", {"ip": "10.99.0.11", "names": ["web-01"]}, "failed", label="(hand-written line first → warned, verify fails honestly)")
    check("warning names the hand-written line", any("10.99.0.99" in (g.get("message") or "") for g in r.get("guards", [])) or "10.99.0.99" in str(r), "")
    do(T, "network.hosts_remove", {"name": "web-01"}, "success")
    do(T, "network.hosts_remove", {"name": "was-01"}, "success")
    check("getent no longer resolves was-01", FX.run(["getent", "ahostsv4", "was-01"]).returncode != 0)
    do(T, "network.hosts_remove", {"name": "nobody-here"}, "invalid", label="(not a LAC entry)")


def cleanup():
    if old and FX.run(["hostname"]).stdout.strip() != old:
        fixture(["hostnamectl", "set-hostname", old])
    fixture(["sh", "-c", f"test -f {BAK} && cp -p {BAK} /etc/hosts && rm -f {BAK} /etc/hosts.*~ /etc/hosts.lac-bak; true"])
    print("   leftovers:", FX.run(["sh", "-c", "hostname; grep -c 'LAC\\|was-01\\|web-01' /etc/hosts; ls /etc/hosts* | wc -l; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
