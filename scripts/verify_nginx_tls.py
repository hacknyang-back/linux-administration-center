#!/usr/bin/env python3
"""Nginx HTTPS site with a self-signed certificate on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_nginx_tls.py SERVER_NAME

web.site_set tls=self-signed on 8443 → openssl makes /etc/ssl/lac/nginx-NAME.crt/.key (key 0600, root), nginx serves the
static page over TLS; checked on the target (LAC's check) and from the manager as a real client (openssl s_client: subject +
SAN; curl without -k refuses the untrusted certificate, with -k gets the page). Plain HTTP to the TLS port fails. A second
web.site_set keeps the same certificate. web.site_remove deletes site, link and certificate; port closed.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

PORT, HOST, ROOT = 8443, "tls.lac-test.example", "/srv/lac-test-tls"
CRT, KEY = "/etc/ssl/lac/nginx-tlstest.crt", "/etc/ssl/lac/nginx-tlstest.key"
T, was = None, None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def local(*argv, stdin=""):
    return subprocess.run(list(argv), input=stdin, capture_output=True, text=True, timeout=20)


def main():
    global T, was
    T = add_server(NAME, srv["user"])
    was = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' nginx 2>/dev/null | grep -c 'install ok installed'; true"]).stdout.strip() == "1"
    do(T, "package.install", {"packages": ["nginx"]}, ("success", "no_change"))
    fixture(["sh", "-c", f"install -d {ROOT} && echo lac-tls-ok > {ROOT}/index.html"])
    site = {"name": "tlstest", "port": PORT, "server_names": [HOST], "mode": "static", "root": ROOT, "upstream": "", "tls": "self-signed"}

    r = do(T, "web.site_set", site, "success")
    check("plan: openssl req -x509 before the site file", any("openssl" in s["display"] and "-x509" in s["display"] for s in r["steps"]))
    st = FX.run(["sudo", "-n", "stat", "-c", "%a %U", KEY, CRT]).stdout.split()
    check("key 0600 root, certificate present", st[:2] == ["600", "root"] and len(st) == 4, " ".join(st))
    sub = local("sh", "-c", f"openssl s_client -connect {srv['host']}:{PORT} -servername {HOST} </dev/null 2>/dev/null | openssl x509 -noout -subject -ext subjectAltName")
    check(f"client sees CN={HOST} + SAN", f"CN = {HOST}" in sub.stdout and f"DNS:{HOST}" in sub.stdout, sub.stdout.replace("\n", " ")[:120])
    strict = local("curl", "-sS", "-m", "5", "--resolve", f"{HOST}:{PORT}:{srv['host']}", f"https://{HOST}:{PORT}/")
    check("curl without -k refuses the self-signed certificate", strict.returncode == 60, f"rc={strict.returncode}")
    ok = local("curl", "-sSk", "-m", "5", "--resolve", f"{HOST}:{PORT}:{srv['host']}", f"https://{HOST}:{PORT}/")
    check("curl -k gets the page over TLS", ok.stdout.strip() == "lac-tls-ok", ok.stdout.strip() or ok.stderr.strip()[:80])
    plain = local("curl", "-sS", "-m", "5", f"http://{srv['host']}:{PORT}/")
    check("plain HTTP to the TLS port gets nginx's 400 (not the page)", "lac-tls-ok" not in plain.stdout and "400" in plain.stdout, plain.stdout[:60])
    fp1 = FX.run(["sudo", "-n", "openssl", "x509", "-noout", "-fingerprint", "-in", CRT]).stdout

    r = do(T, "web.site_set", site, "success", label="(again: certificate kept)")
    check("no second openssl run; same fingerprint", not any("openssl" in s["display"] and "-x509" in s["display"] for s in r["steps"])
          and FX.run(["sudo", "-n", "openssl", "x509", "-noout", "-fingerprint", "-in", CRT]).stdout == fp1)
    ngx = c.get("/api/infra/nginx", headers={"X-LAC-Target": str(T)}).json()
    sv = next((x for x in ngx.get("servers", []) if HOST in x["server_name"]), {})
    check("panel: listen shows ssl", any("ssl" in l for l in sv.get("listen", [])), str(sv.get("listen")))

    do(T, "web.site_remove", {"name": "tlstest"}, "success", confirm=True)
    gone = FX.run(["sudo", "-n", "sh", "-c", f"ls {CRT} {KEY} /etc/nginx/sites-enabled/lac-tlstest 2>/dev/null | wc -l"]).stdout.strip()
    check("site, link, certificate and key gone", gone == "0", gone)
    check("port closed", local("curl", "-sSk", "-m", "5", f"https://{srv['host']}:{PORT}/").returncode != 0)


def cleanup():
    fixture(["sh", "-c", f"rm -f /etc/nginx/sites-enabled/lac-tlstest /etc/nginx/sites-available/lac-tlstest {CRT} {KEY}; rm -rf {ROOT}; "
                         "rmdir /etc/ssl/lac 2>/dev/null; nginx -t 2>/dev/null && systemctl reload nginx 2>/dev/null; true"])
    if was is False and T:
        do(T, "package.remove", {"packages": ["nginx", "nginx-common", "nginx-core"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    print("   leftovers:", FX.run(["sh", "-c", "ls /srv | grep -c lac-test; ls -d /etc/ssl/lac 2>/dev/null | wc -l; systemctl is-active mariadb"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
