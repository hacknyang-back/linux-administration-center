#!/usr/bin/env python3
"""Apache virtual hosts on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_apache.py SERVER_NAME

A. apache2 installed through LAC (removed again at the end if it was not there before).
B. A site written by hand (CLI: own Listen 8091, DocumentRoot) shows in apache2ctl -S → panel, marked manual.
C. LAC static site on :8092 (own Listen line), LAC reverse proxy on :8093 → an upstream on the node (mod_proxy_http enabled).
D. Name-based host on port 80 (ports.conf opens it: no Listen added): the Host header picks the site, other names get the
   default site. A second LAC site on :8093 is refused (its Listen belongs to the proxy site).
E. A broken file dropped into sites-enabled by hand: the next apache.site_set fails at configtest, nothing of it stays,
   Apache keeps serving. Removal of LAC sites; a manual file is not removable through LAC.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

AV, EN = "/etc/apache2/sites-available", "/etc/apache2/sites-enabled"
PKGS = ["apache2", "apache2-bin", "apache2-data", "apache2-utils"]
T = None
installed_before = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def get(port, host=None):
    argv = ["curl", "-s", "-m", "5"] + (["-H", f"Host: {host}"] if host else []) + [f"http://127.0.0.1:{port}/"]
    return FX.run(argv).stdout


def panel():
    return c.get("/api/infra/apache", headers={"X-LAC-Target": str(T)}).json()


def vh(p, port):
    return [v for v in p.get("vhosts", []) if v["addr"].endswith(f":{port}")]


def main():
    global T, installed_before
    T = add_server(NAME, srv["user"])
    installed_before = FX.run(["dpkg-query", "-W", "-f", "${Status}", "apache2"]).stdout.strip() == "install ok installed"

    print("\n== A. install + fixtures")
    do(T, "package.install", {"packages": ["apache2"]}, ("success", "no_change"))
    for d, text in (("cli", "AP-CLI"), ("www", "AP-STATIC"), ("name", "AP-NAMEHOST"), ("up", "AP-UPSTREAM")):
        fixture(["sh", "-c", f"mkdir -p /srv/lac-test-ap-{d} && echo {text} > /srv/lac-test-ap-{d}/index.html && chmod -R a+rX /srv/lac-test-ap-{d}"])
    fixture(["systemd-run", "--unit", "lac-test-ap-up", "python3", "-m", "http.server", "9081", "--bind", "127.0.0.1", "--directory", "/srv/lac-test-ap-up"])

    print("\n== B. site written with the CLI → shown")
    fixture(["sh", "-c", f"printf 'Listen 8091\\n<VirtualHost *:8091>\\n    DocumentRoot /srv/lac-test-ap-cli\\n    <Directory /srv/lac-test-ap-cli>\\n"
                         f"        Require all granted\\n    </Directory>\\n</VirtualHost>\\n' > {AV}/lac-test-cli.conf && a2ensite -q lac-test-cli && systemctl reload apache2"])
    p = panel()
    v = vh(p, 8091)
    check("apache2ctl -S → panel: *:8091 with DocumentRoot, manual", v and v[0]["root"] == "/srv/lac-test-ap-cli" and not v[0]["lac"] and p["check"]["ok"], str(v))
    check("served", "AP-CLI" in get(8091))
    do(T, "apache.site_remove", {"name": "test-cli"}, "invalid", confirm=True, label="(manual file → not LAC's)")

    print("\n== C. LAC static + reverse proxy")
    do(T, "apache.site_set", {"name": "test-st", "port": 8092, "mode": "static", "root": "/srv/lac-test-ap-www"}, "success")
    check("static :8092 served", "AP-STATIC" in get(8092))
    check("own Listen 8092 in the site file", "Listen 8092" in FX.run(["cat", f"{AV}/lac-test-st.conf"]).stdout)
    r = do(T, "apache.site_set", {"name": "test-px", "port": 8093, "mode": "proxy", "upstream": "http://127.0.0.1:9081"}, "success")
    check("plan enables mod_proxy_http, then configtest + reload", any("a2enmod" in s["display"] for s in r["steps"]) and any("configtest" in s["display"] for s in r["steps"]))
    check("proxy :8093 → upstream :9081", "AP-UPSTREAM" in get(8093))
    check("proxy_http module loaded", "proxy_http_module" in FX.run(["apache2ctl", "-M"]).stdout)
    v = vh(panel(), 8093)
    check("panel: LAC, ProxyPass", v and v[0]["lac"] and v[0]["proxy"] == ["http://127.0.0.1:9081/"], str(v))
    do(T, "apache.site_set", {"name": "test-st", "port": 8092, "mode": "static", "root": "/srv/lac-test-ap-www"}, "confirmation_required", label="(exists → confirm)")

    print("\n== D. name-based host on :80, Listen ownership")
    do(T, "apache.site_set", {"name": "test-name", "port": 80, "server_names": ["lac-test.example", "www.lac-test.example"], "mode": "static",
                              "root": "/srv/lac-test-ap-name"}, "success")
    check("no Listen line (ports.conf opens 80)", "Listen" not in FX.run(["cat", f"{AV}/lac-test-name.conf"]).stdout)
    check("Host: lac-test.example → this site; alias too", "AP-NAMEHOST" in get(80, "lac-test.example") and "AP-NAMEHOST" in get(80, "www.lac-test.example"))
    check("other Host → default site", "AP-NAMEHOST" not in get(80, "other.example"))
    v = [x for x in vh(panel(), 80) if x["name"] == "lac-test.example"]
    check("panel: namevhost with alias", v and v[0]["aliases"] == ["www.lac-test.example"], str(v))
    do(T, "apache.site_set", {"name": "test-px2", "port": 8093, "mode": "proxy", "upstream": "http://127.0.0.1:9081"}, "invalid", label="(port owned by test-px)")

    print("\n== E. broken config → undone; removal")
    fixture(["sh", "-c", f"echo 'ThisIsNotADirective on' > {EN}/lac-test-broken.conf"])
    r = do(T, "apache.site_set", {"name": "test-bad", "port": 8094, "mode": "static", "root": "/srv/lac-test-ap-www"}, "failed")
    check("configtest failed, the new site is gone again", FX.run(["test", "-e", f"{AV}/lac-test-bad.conf"]).returncode != 0
          and FX.run(["test", "-e", f"{EN}/lac-test-bad.conf"]).returncode != 0, (r.get("message") or "")[:90])
    check("Apache still serves the old configuration", "AP-STATIC" in get(8092))
    fixture(["rm", "-f", f"{EN}/lac-test-broken.conf"])
    for n in ("test-st", "test-px", "test-name"):
        do(T, "apache.site_remove", {"name": n}, "success", confirm=True)
    time.sleep(1)
    check(":8092 and :8093 closed, name host gone", not get(8092) and not get(8093) and "AP-NAMEHOST" not in get(80, "lac-test.example"))
    check("panel lists only the manual site of the test", not [x for x in panel()["vhosts"] if x["lac"]])


def cleanup():
    fixture(["sh", "-c", f"rm -f {EN}/lac-test-broken.conf; a2dissite -q lac-test-cli lac-test-st lac-test-px lac-test-name lac-test-bad 2>/dev/null; "
                         f"rm -f {AV}/lac-test-*; systemctl stop lac-test-ap-up 2>/dev/null; rm -rf /srv/lac-test-ap-*; "
                         "apache2ctl configtest 2>/dev/null && systemctl reload apache2 2>/dev/null; true"])
    if installed_before is False and T:
        do(T, "package.remove", {"packages": PKGS, "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"ls {AV} {EN} 2>/dev/null | grep -c lac-test; ls -d /srv/lac-test-* 2>/dev/null | wc -l; "
                               "systemctl is-active lac-test-ap-up; systemctl is-active mariadb"])
    print("   leftovers (apache files, srv dirs, upstream unit), mariadb:", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
