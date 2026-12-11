#!/usr/bin/env python3
"""ISC DHCP server on a registered test node through the LAC HTTP API, with a real DHCP client.

usage: .venv/bin/python scripts/verify_dhcp.py SERVER_NAME

Isolation: the server side is lac-test-dh0 (10.199.0.1/24), one end of a veth pair whose other end lac-test-dh1 lives in
the network namespace lac-test-dhcl. The DHCP client (dhclient -sf /bin/true: lease only, no address/DNS changes) runs in
that namespace, so nothing reaches the VMware LAN or its DHCP server, and the node's own network is not touched.

  A. isc-dhcp-server installed through LAC (removed at the end if it was not there); dhcpd.conf + defaults backed up.
  B. Serving on the interface with the default route needs a retype (not confirmed here); a range outside the network is invalid.
  C. dhcp.subnet_set lac-test-dh0 → service active; a real client in the namespace gets a lease from the range;
     /api/infra/dhcp shows it (lease database) with the client's MAC.
  D. dhcp.host_set reservation for that MAC → the client's next request gets the fixed address.
  E. A broken line typed into dhcpd.conf: dhcpd -t failure shown; the next LAC change is refused and the file is unchanged;
     the running server keeps answering; removing the line recovers.
  F. Reservation and subnet removed → service stopped, INTERFACESv4 block gone.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
NS, IF, PEER = "lac-test-dhcl", "lac-test-dh0", "lac-test-dh1"
LF, PF = "/var/lib/dhcp/dhclient.lac-test-dh1.leases", "/run/dhclient-lac-test-dh1.pid"   # paths dhclient's AppArmor profile allows
was_installed = True


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def dh():
    return c.get("/api/infra/dhcp", headers={"X-LAC-Target": str(T)}).json()


def client_lease():
    """Fresh request from the namespace; returns the leased address (dhclient's own lease file)."""
    FX.run(["sudo", "-n", "sh", "-c", f"ip netns exec {NS} dhclient -r -sf /bin/true -lf {LF} -pf {PF} {PEER} 2>/dev/null; rm -f {LF}"])
    r = FX.run(["sudo", "-n", "sh", "-c", f"ip netns exec {NS} timeout 40 dhclient -1 -v -sf /bin/true -lf {LF} -pf {PF} {PEER} 2>&1; "
                                         f"grep -o 'fixed-address [0-9.]*' {LF} | tail -1"])
    ip = r.stdout.strip().splitlines()[-1].split()[-1] if "fixed-address" in r.stdout else None
    return ip, r.stdout[-200:]


def subnet(**k):
    return {"interface": IF, "range_start": "10.199.0.100", "range_end": "10.199.0.150", "routers": "", "dns": [], "lease_time": 600, **k}


def main():
    global T, was_installed
    T = add_server(NAME, srv["user"])
    was_installed = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' isc-dhcp-server 2>/dev/null | grep -q 'ok installed'"]).returncode == 0

    print("\n== A. install + isolated test network")
    do(T, "package.install", {"packages": ["isc-dhcp-server"]}, ("success", "no_change"))
    fixture(["sh", "-c", f"cp -p /etc/dhcp/dhcpd.conf /root/lac-test-dhcpd.conf.orig; cp -p /etc/default/isc-dhcp-server /root/lac-test-dhcp-default.orig; "
                         f"ip netns add {NS} && ip link add {IF} type veth peer name {PEER} && ip link set {PEER} netns {NS} && "
                         f"ip addr add 10.199.0.1/24 dev {IF} && ip link set {IF} up && ip -n {NS} link set {PEER} up && ip -n {NS} link set lo up"])
    mac = FX.run(["sudo", "-n", "ip", "-n", NS, "-br", "link", "show", PEER]).stdout.split()[2].lower()

    print("\n== B. guards")
    dev = FX.run(["sh", "-c", "ip -j route show default | python3 -c 'import json,sys;print(json.load(sys.stdin)[0][\"dev\"])'"]).stdout.strip()
    net = FX.run(["sh", "-c", f"ip -4 -br addr show dev {dev} | awk '{{print $3}}'"]).stdout.strip().split("/")[0]
    base = ".".join(net.split(".")[:3])
    do(T, "dhcp.subnet_set", subnet(interface=dev, range_start=f"{base}.240", range_end=f"{base}.250"), "confirmation_required", label=f"({dev}: default route)")
    do(T, "dhcp.subnet_set", subnet(range_start="10.198.0.100"), "invalid", label="(range outside)")

    print("\n== C. serve + real lease")
    do(T, "dhcp.subnet_set", subnet(), "success", confirm=True)
    ip, out = client_lease()
    check("client in the namespace got a lease from the range", ip and 100 <= int(ip.split(".")[-1]) <= 150, f"{ip} {out[-80:]}")
    d = dh()
    check("lease shown with the client's MAC", any(l["ip"] == ip and l["mac"] == mac and l["state"] == "active" for l in d["leases"]), str(d["leases"][-1:]))
    sn = next((x for x in d["subnets"] if x["subnet"] == "10.199.0.0/24"), {})
    check("subnet tied to lac-test-dh0, listed in INTERFACESv4, LAC's", sn.get("iface") == IF and IF in d["interfaces"] and sn.get("lac"), str(sn))

    print("\n== D. reservation")
    do(T, "dhcp.host_set", {"name": "lac-test-cl", "mac": mac, "ip": "10.199.0.50"}, "success")
    ip, out = client_lease()
    check("client now gets the fixed address", ip == "10.199.0.50", f"{ip} {out[-80:]}")

    print("\n== E. broken hand edit")
    fixture(["sh", "-c", "echo 'this is not dhcpd syntax;' >> /etc/dhcp/dhcpd.conf"])
    d = dh()
    check("dhcpd -t failure shown", not d["check"]["ok"], d["check"]["output"][-80:])
    before = FX.run(["md5sum", "/etc/dhcp/dhcpd.conf"]).stdout.split()[0]
    do(T, "dhcp.host_set", {"name": "lac-test-cl2", "mac": "02:00:00:00:00:02", "ip": "10.199.0.51"}, "failed", label="(refused)")
    check("dhcpd.conf unchanged", FX.run(["md5sum", "/etc/dhcp/dhcpd.conf"]).stdout.split()[0] == before)
    ip, _ = client_lease()
    check("running server still answers", ip == "10.199.0.50", str(ip))
    fixture(["sed", "-i", "/^this is not dhcpd syntax;/d", "/etc/dhcp/dhcpd.conf"])

    print("\n== F. remove")
    do(T, "dhcp.host_remove", {"name": "lac-test-cl"}, "success")
    do(T, "dhcp.subnet_remove", {"interface": IF}, "success", confirm=True)
    d = dh()
    check("service stopped, no INTERFACESv4 block, no LAC blocks", d["active"] != "active" and not d["interfaces"] and not d["lac"], f"{d['active']} {d['interfaces']} {d['lac']}")


def cleanup():
    fixture(["sh", "-c", f"ip netns pids {NS} 2>/dev/null | xargs -r kill; sleep 1; ip netns del {NS} 2>/dev/null; ip link del {IF} 2>/dev/null; "
                         f"rm -f {LF} {PF}; test -f /root/lac-test-dhcpd.conf.orig && cp -p /root/lac-test-dhcpd.conf.orig /etc/dhcp/dhcpd.conf; "
                         "test -f /root/lac-test-dhcp-default.orig && cp -p /root/lac-test-dhcp-default.orig /etc/default/isc-dhcp-server; "
                         "rm -f /root/lac-test-dhcpd.conf.orig /root/lac-test-dhcp-default.orig /etc/dhcp/dhcpd.conf.*~ /etc/dhcp/dhcpd.conf.lac-* /etc/default/isc-dhcp-server.*~; "
                         "systemctl stop isc-dhcp-server; true"])
    if not was_installed and T:
        do(T, "package.remove", {"packages": ["isc-dhcp-server"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"ip netns list | grep -c {NS}; ip link show {IF} 2>/dev/null | wc -l; grep -c LAC /etc/dhcp/dhcpd.conf 2>/dev/null || echo 0"])
    print("   leftovers (netns, link, LAC blocks):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
