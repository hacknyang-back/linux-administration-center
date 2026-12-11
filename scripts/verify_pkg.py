#!/usr/bin/env python3
"""Package hold/unhold, dpkg --verify, dpkg -S and dependencies on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_pkg.py SERVER_NAME

hello is installed through LAC; dpkg -S /usr/bin/hello → hello; detail shows depends and a clean dpkg --verify; a changed
file (5 = MD5) and a deleted file (missing) appear after editing them on the node; hold → installed list and detail show
it, dpkg --get-selections says hold, again → no_change; unhold. Not-installed package refused. hello purged at the end.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def get(url, **params):
    return c.get(url, params=params, headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    do(T, "package.install", {"packages": ["hello"]}, ("success", "no_change"))
    o = get("/api/packages/owner", path="/usr/bin/hello")
    check("dpkg -S /usr/bin/hello → hello", o["owners"] == ["hello"], o["output"])
    o = get("/api/packages/owner", path="/tmp/lac-test-none")
    check("unowned path → no owner", o["owners"] == [], o["output"][:80])
    d = get("/api/packages/info/hello")
    check("depends lists libc6", "libc6" in d["depends"])
    check("dpkg --verify clean", d["verify"] and d["verify"]["lines"] == [], str(d["verify"]))
    fixture(["sh", "-c", "echo lac-test >> /usr/share/doc/hello/copyright && rm -f /usr/share/man/man1/hello.1.gz"])
    lines = get("/api/packages/info/hello")["verify"]["lines"]
    check("changed file: 5 (MD5) on copyright", any("5" in x.split()[0] and x.endswith("/usr/share/doc/hello/copyright") for x in lines), str(lines))
    check("deleted file: missing", any(x.startswith("missing") and x.endswith("/usr/share/man/man1/hello.1.gz") for x in lines), str(lines))

    do(T, "package.hold", {"package": "hello"}, "success")
    row = next((p for p in get("/api/packages/installed")["items"] if p["name"] == "hello"), {})
    check("installed list still shows it, marked held", row.get("held") is True, str(row)[:120])
    check("detail: held", get("/api/packages/info/hello")["held"] is True)
    check("dpkg --get-selections: hold", FX.run(["dpkg", "--get-selections", "hello"]).stdout.split()[-1:] == ["hold"])
    do(T, "package.hold", {"package": "hello"}, "no_change", label="(again)")
    do(T, "package.unhold", {"package": "hello"}, "success")
    check("dpkg --get-selections: install", FX.run(["dpkg", "--get-selections", "hello"]).stdout.split()[-1:] == ["install"])
    do(T, "package.hold", {"package": "cowsay"}, "invalid", label="(not installed)")


def cleanup():
    fixture(["sh", "-c", "apt-mark unhold hello >/dev/null 2>&1; true"])
    if T:
        do(T, "package.remove", {"packages": ["hello"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    print("   leftovers:", FX.run(["sh", "-c", "dpkg -l hello 2>/dev/null | grep -c '^[ir]'; apt-mark showhold | wc -l; systemctl is-active mariadb; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
