#!/usr/bin/env python3
"""APT sources read view on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_aptsrc.py SERVER_NAME

Every enabled `deb` source the API lists (URI + suite + component) appears in `apt-get indextargets` (what apt update fetches), and
every target apt has is in the API list. Then a test one-line file (with [signed-by=…], plus a commented-out line) and a
deb822 file with Enabled: no are added → the API shows them with the right fields; removed afterwards. No apt update is run.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, fixture, srv, summary  # noqa: E402

T = None
L1 = "/etc/apt/sources.list.d/lac-test.list"
L2 = "/etc/apt/sources.list.d/lac-test.sources"


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def api():
    return c.get("/api/packages/sources", headers={"X-LAC-Target": str(T)}).json()["rows"]


def main():
    global T
    T = add_server(NAME, srv["user"])
    rows = api()
    lac = {(u.rstrip("/"), s, comp) for r in rows if r["enabled"] and "deb" in r["types"] for u in r["uris"] for s in r["suites"] for comp in r["components"]}
    miss = {(u.rstrip("/"), s, comp) for r in rows for u in r["uris"] for s in r["suites"] for comp in (r.get("missing") or [])}
    pol = set()     # apt-get indextargets lists every configured Packages target (apt-cache policy leaves out empty indexes)
    for ln in FX.run(["apt-get", "indextargets", "--format", "$(IDENTIFIER) $(BASE_URI) $(RELEASE) $(COMPONENT)"]).stdout.splitlines():
        f = ln.split()
        if len(f) == 4 and f[0] == "Packages":
            pol.add((re.sub(r"/dists/.*$", "", f[1]).rstrip("/"), f[2], f[3]))
    check("enabled deb sources minus those marked 'no index' == apt-get indextargets", lac - miss == pol and not (pol - lac),
          f"{len(lac)} configured, {len(miss)} marked no index, {len(pol)} in apt: {sorted(miss)[:3]}")
    fixture(["sh", "-c", f"printf 'deb [arch=amd64 signed-by=/usr/share/keyrings/lac-test.gpg] http://lac-test.invalid/ubuntu jammy main extra\\n"
                         f"# deb http://lac-test.invalid/old jammy main\\n' > {L1}; "
                         f"printf 'Types: deb deb-src\\nURIs: http://lac-test.invalid/822\\nSuites: jammy jammy-updates\\nComponents: main\\nEnabled: no\\n' > {L2}"])
    rows = [r for r in api() if "lac-test" in r["file"]]
    one = [r for r in rows if r["file"] == L1]
    new = next(r for r in api() if r["file"] == L1 and r["enabled"])
    check("a new, never-fetched source is marked 'no index' (no apt update)", new["missing"] == ["extra", "main"], new["missing"])
    check("one-line: signed-by, arch, components, commented line disabled",
          len(one) == 2 and one[0]["signed_by"] == "/usr/share/keyrings/lac-test.gpg" and one[0]["arch"] == "amd64"
          and one[0]["components"] == ["main", "extra"] and one[0]["enabled"] and not one[1]["enabled"], one)
    d = [r for r in rows if r["file"] == L2]
    check("deb822: types, two suites, Enabled: no", len(d) == 1 and d[0]["types"] == ["deb", "deb-src"] and d[0]["suites"] == ["jammy", "jammy-updates"]
          and not d[0]["enabled"], d)


def cleanup():
    fixture(["rm", "-f", L1, L2])
    print("   leftovers:", FX.run(["sh", "-c", "ls /etc/apt/sources.list.d | grep -c lac-test"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
