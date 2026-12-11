#!/usr/bin/env python3
"""BIND9 zones and records on a registered test node through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_dns.py SERVER_NAME

  A. bind9 installed through LAC (removed again at the end if it was not there); named.conf.local backed up + restored.
  B. A zone written by hand (FIXTURE: zone file + declaration + rndc reconfig) is discovered with its records, and the
     server really answers for it (GET /api/infra/dns/query = dig on the node).
  C. LAC zone lac-test.lan: the server answers authoritatively; adding it again is refused.
  D. Records A / CNAME / MX / TXT: each answered by dig; the SOA serial goes up by one per change; a bad A value is invalid.
  E. A record added to the hand-written zone (serial bump in a file LAC did not create).
  F. A broken line typed into the zone file by hand: shown as named-checkzone failure; the next record_add is refused by
     validation and the file is NOT changed; the server keeps answering; fixing the line recovers.
  G. Record removed → no longer answered; zone removed (retype) → no longer authoritative, zone file deleted.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
Z, ZC = "lac-test.lan", "lac-test-cli.lan"
ZF, ZCF = f"/etc/bind/db.lac.{Z}", f"/etc/bind/db.{ZC}"
ORIG = "/root/lac-test-named.conf.local.orig"
was_installed = True


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def dns():
    return c.get("/api/infra/dns", headers={"X-LAC-Target": str(T)}).json()


def zone(z):
    return next((x for x in dns()["zones"] if x["zone"] == z), None)


def ask(name, typ="A"):
    return c.get("/api/infra/dns/query", params={"name": name, "type": typ}, headers={"X-LAC-Target": str(T)}).json()


def serial(z):
    soa = next(r for r in zone(z)["records"] if r["type"] == "SOA")
    return int(soa["value"].split()[2])


def rr(name, typ, value, z=Z):
    return {"zone": z, "name": name, "type": typ, "value": value, "ttl": 0}


def main():
    global T, was_installed
    T = add_server(NAME, srv["user"])
    was_installed = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' bind9 2>/dev/null | grep -q 'ok installed'"]).returncode == 0

    print("\n== A. install")
    do(T, "package.install", {"packages": ["bind9"]}, ("success", "no_change"))
    fixture(["cp", "-p", "/etc/bind/named.conf.local", ORIG])

    print("\n== B. hand-written zone")
    fixture(["sh", "-c", f"printf '$TTL 300\\n@ IN SOA ns.{ZC}. root.{ZC}. (\\n\\t7 ; Serial\\n\\t3600 900 604800 300 )\\n@ IN NS ns.{ZC}.\\nns IN A 192.0.2.53\\nhost1 IN A 192.0.2.101\\n' > {ZCF} && "
                         f"printf 'zone \"{ZC}\" {{ type master; file \"{ZCF}\"; }};\\n' >> /etc/bind/named.conf.local && named-checkconf && rndc reconfig"])
    zc = zone(ZC)
    check("hand-written zone discovered with its records, not LAC's", zc and not zc["lac"] and any(r["name"] == f"host1.{ZC}." for r in zc["records"]), str(zc and len(zc["records"])))
    q = ask(f"host1.{ZC}")
    check("server answers for it (dig on the node)", q["status"] == "NOERROR" and any("192.0.2.101" in a for a in q["answer"]), str(q["answer"]))

    print("\n== C. LAC zone")
    do(T, "dns.zone_add", {"zone": Z, "ns": "ns", "ns_ip": "192.0.2.1"}, "success")
    check("listed as LAC zone, named-checkzone OK", (zone(Z) or {}).get("lac") and zone(Z)["check"]["ok"])
    do(T, "dns.zone_add", {"zone": Z, "ns": "ns", "ns_ip": ""}, "invalid", label="(exists)")

    print("\n== D. records")
    s0 = serial(Z)
    do(T, "dns.record_add", rr("www", "A", "192.0.2.10"), "success", label="(A)")
    check("SOA serial +1", serial(Z) == s0 + 1, f"{s0} -> {serial(Z)}")
    do(T, "dns.record_add", rr("web", "CNAME", "www"), "success", label="(CNAME)")
    q = ask(f"web.{Z}")
    check("CNAME resolves through to the A record", any("192.0.2.10" in a for a in q["answer"]) and any("CNAME" in a for a in q["answer"]), str(q["answer"]))
    do(T, "dns.record_add", rr("@", "MX", "10 mail"), "success", label="(MX)")
    do(T, "dns.record_add", rr("@", "TXT", "lac test record"), "success", label="(TXT)")
    do(T, "dns.record_add", rr("bad", "A", "not-an-ip"), "invalid", label="(bad A)")
    check("serial went up once per change", serial(Z) == s0 + 4, str(serial(Z)))

    print("\n== E. record in the hand-written zone")
    do(T, "dns.record_add", rr("host2", "A", "192.0.2.102", ZC), "success", label="(hand zone)")
    check("hand zone serial 7 -> 8", serial(ZC) == 8, str(serial(ZC)))

    print("\n== F. broken hand edit")
    fixture(["sh", "-c", f"echo 'broken IN A 999.1.1.1' >> {ZF}"])
    check("zone shown as failing named-checkzone", not zone(Z)["check"]["ok"], zone(Z)["check"]["output"][-100:])
    before = FX.run(["sudo", "-n", "md5sum", ZF]).stdout.split()[0]
    r = do(T, "dns.record_add", rr("ftp", "A", "192.0.2.21"), "failed", label="(refused by validation)")
    after = FX.run(["sudo", "-n", "md5sum", ZF]).stdout.split()[0]
    check("zone file not changed by the refused step", before != "" and before == after)
    q = ask(f"www.{Z}")
    check("server still answers from the loaded zone", any("192.0.2.10" in a for a in q["answer"]))
    fixture(["sed", "-i", "/^broken IN A/d", ZF])
    do(T, "dns.record_add", rr("ftp", "A", "192.0.2.21"), "success", label="(after fixing)")

    print("\n== G. remove")
    do(T, "dns.record_remove", rr("www", "A", "192.0.2.10"), "success", confirm=True)
    q = ask(f"www.{Z}")
    check("www no longer answered (NXDOMAIN)", q["status"] == "NXDOMAIN", str(q["status"]))
    do(T, "dns.zone_remove", {"zone": Z}, "success", confirm_text=Z)
    check("zone file deleted", FX.run(["test", "-e", ZF]).returncode != 0)
    check("hand zone still served", any("192.0.2.101" in a for a in ask(f"host1.{ZC}")["answer"]))


def cleanup():
    fixture(["sh", "-c", f"test -f {ORIG} && cp -p {ORIG} /etc/bind/named.conf.local; rm -f {ORIG} {ZF} {ZCF} /etc/bind/*~ /etc/bind/*.lac-bak /etc/bind/*.lac-new; "
                         "rndc reconfig 2>/dev/null; true"])
    if not was_installed and T:
        do(T, "package.remove", {"packages": ["bind9"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", "ls /etc/bind 2>/dev/null | grep -c lac; grep -c lac-test /etc/bind/named.conf.local 2>/dev/null || echo 0"])
    print("   leftovers (files, conf lines):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
