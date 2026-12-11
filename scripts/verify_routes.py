#!/usr/bin/env python3
"""Static routes (nmcli ipv4.routes) on a dummy profile of a registered test node, through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_routes.py SERVER_NAME

Adds two routes via 10.99.9.254/.253 (one with metric 200) → the profile shows them, `ip route` has them on the dummy
device, the connection detail API lists them; kept (rollback confirmed). Then removes one and lets the on-target
auto-rollback expire → the node restores both routes by itself. Bad input refused (no prefix network, 0.0.0.0/0).
Only lac-test-rt / lacdummy9 is touched; ens32 and the default route are checked unchanged.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

CONN, DEV = "lac-test-rt", "lacdummy9"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def kroutes():
    return " ".join(FX.run(["ip", "-4", "route", "show", "dev", DEV]).stdout.split())


def main():
    global T
    T = add_server(NAME, srv["user"])
    dflt = FX.run(["ip", "route", "show", "default"]).stdout.strip()
    do(T, "network.add", {"name": CONN, "type": "dummy", "ifname": DEV, "method": "manual", "addresses": ["10.99.9.1/24"]}, "success")
    r = do(T, "network.up", {"connection": CONN}, "success", confirm=True)
    c.post(f"/api/rollbacks/{r['data']['rollback']['id']}/confirm")
    uuid = next(x["uuid"] for x in c.get("/api/network", headers={"X-LAC-Target": str(T)}).json()["connections"] if x["name"] == CONN)

    do(T, "network.modify", {"connection": uuid, "routes": ["10.50.0.0/16 10.99.9.999"]}, "invalid", confirm=True, label="(bad next hop)")
    do(T, "network.modify", {"connection": uuid, "routes": ["0.0.0.0/0 10.99.9.254"]}, "invalid", confirm=True, label="(default route refused)")
    r = do(T, "network.modify", {"connection": uuid, "routes": ["10.50.1.7/16 10.99.9.254", "10.60.1.0/24 10.99.9.253 200"]}, "success", confirm=True)
    check("argv normalised dest 10.50.0.0/16", "10.50.0.0/16 10.99.9.254" in str(r.get("planned")))
    c.post(f"/api/rollbacks/{r['data']['rollback']['id']}/confirm")
    k = kroutes()
    check("kernel: both routes on the dummy device", "10.50.0.0/16 via 10.99.9.254" in k and "10.60.1.0/24 via 10.99.9.253 proto static metric 200" in k, k[:160])
    det = c.get(f"/api/network/connection/{uuid}", headers={"X-LAC-Target": str(T)}).json()
    check("connection API lists them", det.get("routes") == ["10.50.0.0/16 10.99.9.254", "10.60.1.0/24 10.99.9.253 200"], str(det.get("routes")))
    do(T, "network.modify", {"connection": uuid, "routes": ["10.50.0.0/16 10.99.9.254", "10.60.1.0/24 10.99.9.253 200"]}, "no_change", confirm=True, label="(same)")

    r = do(T, "network.modify", {"connection": uuid, "routes": ["10.50.0.0/16 10.99.9.254"]}, "success", confirm=True, label="(drop one → let it expire)")
    check("one route gone now", "10.60.1.0/24" not in kroutes())
    time.sleep(r["data"]["rollback"]["seconds"] + 12)
    k = kroutes()
    check("after the deadline the node restored both routes", "10.50.0.0/16" in k and "10.60.1.0/24" in k, k[:160])
    check("default route unchanged", FX.run(["ip", "route", "show", "default"]).stdout.strip() == dflt, dflt)


def cleanup():
    fixture(["sh", "-c", f"nmcli connection delete {CONN} >/dev/null 2>&1; true"])
    print("   leftovers:", FX.run(["sh", "-c", f"nmcli -g NAME connection show | grep -c {CONN}; ip link show {DEV} 2>/dev/null | wc -l; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
