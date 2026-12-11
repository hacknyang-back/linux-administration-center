#!/usr/bin/env python3
"""package.upgrade on a registered test node through the LAC HTTP API (Ansible apt).

usage: .venv/bin/python scripts/verify_upgrade.py SERVER_NAME

nano is downgraded on the node to its older security-pocket version (fixture) → the Updates API lists it; held → upgrading
it by name is refused by apt ("Held packages were changed"), LAC warns first and reports failed, version unchanged; upgrade
all with it held → apt keeps it back; unhold → upgrade nano → candidate version installed, no longer upgradable; again →
no_change. Upgrade all after a second downgrade → fewer upgradable than before.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
OLD = ""


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def ver():
    return FX.run(["dpkg-query", "-W", "-f=${Version}", "nano"]).stdout.strip()


def upgradable():
    return {p["name"] for p in c.get("/api/packages/upgradable", headers={"X-LAC-Target": str(T)}).json()["items"]}


def downgrade():
    fixture(["sh", "-c", f"DEBIAN_FRONTEND=noninteractive apt-get install -y -q --allow-downgrades nano={OLD} >/dev/null"])


def main():
    global T, OLD
    T = add_server(NAME, srv["user"])
    cand = ver()
    pol = FX.run(["apt-cache", "policy", "nano"]).stdout.split()
    OLD = next(x for x in pol if x.startswith("6.2-") and x != cand)
    downgrade()
    check(f"fixture: nano {OLD} installed, listed as upgradable", ver() == OLD and "nano" in upgradable(), ver())
    do(T, "package.hold", {"package": "nano"}, "success")
    r = do(T, "package.upgrade", {"packages": ["nano"]}, "failed", label="(held, by name)")
    check("warned before, apt refused, version unchanged", any("Held" in (g.get("message") or "") or "고정" in (g.get("message") or "") for g in r.get("guards", []))
          and ver() == OLD, (r.get("message") or "")[:120])
    do(T, "package.upgrade", {}, "no_change", confirm=True, label="(all, only nano upgradable and held)")
    check("upgrade all kept nano back", ver() == OLD, ver())
    do(T, "package.unhold", {"package": "nano"}, "success")
    do(T, "package.upgrade", {"packages": ["nano"]}, "success")
    check("candidate installed, not upgradable", ver() == cand and "nano" not in upgradable(), ver())
    do(T, "package.upgrade", {"packages": ["nano"]}, "no_change", label="(again)")
    downgrade()
    do(T, "package.upgrade", {}, "success", confirm=True, label="(all)")
    check("upgrade all installed the candidate", ver() == cand, ver())


def cleanup():
    fixture(["sh", "-c", "apt-mark unhold nano >/dev/null; DEBIAN_FRONTEND=noninteractive apt-get install -y -q --only-upgrade nano >/dev/null; true"])
    print("   leftovers:", FX.run(["sh", "-c", "apt-mark showhold | wc -l; dpkg-query -W -f='${Version}' nano; echo; systemctl is-active mariadb; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
