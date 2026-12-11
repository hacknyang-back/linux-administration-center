#!/usr/bin/env python3
"""Web / WAS / DB tiers on one registered test node through the LAC HTTP API: nginx → Tomcat 9 → MariaDB.

usage: .venv/bin/python scripts/verify_web.py SERVER_NAME

  A. MariaDB read as root over the unix socket (version, databases, accounts, bind, Galera/wsrep state when on).
  B. nginx + tomcat9 installed through LAC; Tomcat answers on 8080 (HTTP request made on the node).
  C. A site written by hand (FIXTURE, static, :8082) is discovered from nginx -T and is not LAC's.
  D. LAC reverse proxy lac-test :8081 → http://127.0.0.1:8080: the HTTP check through nginx returns Tomcat's page (200).
  E. WAS down (systemctl stop tomcat9) → 502 through nginx; started again → 200.
  F. A broken file dropped into sites-enabled by hand makes the next web.site_set fail at nginx -t → the undo puts the
     previous site file back (byte-identical) and nginx keeps serving :8081; removing the broken file recovers.
  G. Static LAC site with its own root; H. sites removed → :8081 no longer answers. Packages removed if not there before.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
installed_before = {}


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def get(path, **params):
    return c.get(path, params=params, headers={"X-LAC-Target": str(T)}).json()


def http(url, host=""):
    return get("/api/infra/http", url=url, host=host)


def proxy(**k):
    return {"name": "lac-test", "port": 8081, "server_names": ["_"], "mode": "proxy", "root": "", "upstream": "http://127.0.0.1:8080", **k}


def main():
    global T
    T = add_server(NAME, srv["user"])
    for p in ("nginx", "tomcat9"):
        installed_before[p] = FX.run(["sh", "-c", f"dpkg-query -W -f '${{Status}}' {p} 2>/dev/null | grep -q 'ok installed'"]).returncode == 0

    print("\n== A. MariaDB")
    m = get("/api/infra/mariadb")
    check("version, databases, accounts read as root", m.get("version") and "mysql" in m.get("databases", []) and m.get("users"),
          f"{m.get('version')} dbs={len(m.get('databases', []))} err={m.get('error')}")
    v, st = m.get("variables", {}), m.get("status", {})
    check("bind/port and Galera state read", v.get("port") and (v.get("wsrep_on") != "ON" or st.get("wsrep_cluster_status")),
          f"bind {v.get('bind_address')}:{v.get('port')} wsrep={v.get('wsrep_on')} {st.get('wsrep_cluster_status')} size={st.get('wsrep_cluster_size')} {st.get('wsrep_local_state_comment')}")

    print("\n== B. install WEB + WAS")
    do(T, "package.install", {"packages": ["nginx", "tomcat9"]}, ("success", "no_change"))
    for _ in range(30):
        r = http("http://127.0.0.1:8080/")
        if r["ok"]:
            break
        time.sleep(3)
    check("Tomcat answers on 8080", r["ok"] and r["code"] == 200, f"{r['code']} {r['server']} {r['error']}")
    check("ROOT webapp listed", "ROOT" in [w["name"] for w in get("/api/infra/tomcat")["webapps"]])

    print("\n== C. hand-written site")
    fixture(["sh", "-c", "install -d /srv/lac-test-cli && echo cli-site > /srv/lac-test-cli/index.html && "
                         "printf 'server {\\n  listen 8082;\\n  root /srv/lac-test-cli;\\n}\\n' > /etc/nginx/sites-available/lac-test-cli.conf && "
                         "ln -sf /etc/nginx/sites-available/lac-test-cli.conf /etc/nginx/sites-enabled/ && nginx -t && systemctl reload nginx"])
    n = get("/api/infra/nginx")
    cli = [x for x in n["servers"] if x["file"].endswith("lac-test-cli.conf")]
    check("hand site from nginx -T, root shown, nginx -t OK", cli and cli[0]["root"] == "/srv/lac-test-cli" and n["check"]["ok"], str(cli))

    print("\n== D. reverse proxy WEB → WAS")
    do(T, "web.site_set", proxy(), "success")
    r = http("http://127.0.0.1:8081/")
    check("through nginx :8081 → Tomcat: 200", r["ok"] and r["code"] == 200, f"{r['code']} {r['server']}")
    n = get("/api/infra/nginx")
    mine = [x for x in n["servers"] if x["file"] == "/etc/nginx/sites-enabled/lac-lac-test"]
    check("LAC site shown with proxy_pass", mine and mine[0]["proxy_pass"] == ["http://127.0.0.1:8080"], str(mine))

    print("\n== E. WAS down / up")
    do(T, "service.stop", {"unit": "tomcat9"}, "success", confirm=True)
    r = http("http://127.0.0.1:8081/")
    check("WAS down → 502 Bad Gateway through nginx", r["code"] == 502, str(r["code"]))
    do(T, "service.start", {"unit": "tomcat9"}, "success")
    for _ in range(30):
        r = http("http://127.0.0.1:8081/")
        if r["code"] == 200:
            break
        time.sleep(3)
    check("WAS up again → 200", r["code"] == 200, str(r["code"]))

    print("\n== F. failing change is undone")
    before = FX.run(["md5sum", "/etc/nginx/sites-available/lac-lac-test"]).stdout.split()[0]
    fixture(["sh", "-c", "echo 'this_is_broken;' > /etc/nginx/sites-enabled/lac-test-broken"])
    r = do(T, "web.site_set", proxy(upstream="http://127.0.0.1:9090"), "failed", label="(nginx -t fails)")
    undo = [st for st in r.get("steps", []) if st["display"].startswith("[undo]")]
    after = FX.run(["md5sum", "/etc/nginx/sites-available/lac-lac-test"]).stdout.split()[0]
    check("undo steps ran and restored the previous site file", undo and before == after, f"{len(undo)} undo steps")
    check("nginx still serves :8081 (old config)", http("http://127.0.0.1:8081/")["code"] == 200)
    fixture(["rm", "-f", "/etc/nginx/sites-enabled/lac-test-broken"])

    print("\n== G. static site")
    fixture(["sh", "-c", "install -d /srv/lac-test-www && echo lac-static-ok > /srv/lac-test-www/index.html"])
    do(T, "web.site_set", {"name": "lac-static", "port": 8083, "server_names": ["_"], "mode": "static", "root": "/srv/lac-test-www", "upstream": ""}, "success")
    body = FX.run(["curl", "-s", "http://127.0.0.1:8083/"]).stdout.strip()
    check("static site serves its root", body == "lac-static-ok", body)

    print("\n== H. remove")
    do(T, "web.site_remove", {"name": "lac-static"}, "success", confirm=True)
    do(T, "web.site_remove", {"name": "lac-test"}, "success", confirm=True)
    check(":8081 no longer answers", not http("http://127.0.0.1:8081/")["ok"])


def cleanup():
    fixture(["sh", "-c", "rm -f /etc/nginx/sites-enabled/lac-test-broken /etc/nginx/sites-enabled/lac-test-cli.conf /etc/nginx/sites-available/lac-test-cli.conf "
                         "/etc/nginx/sites-enabled/lac-lac-* /etc/nginx/sites-available/lac-lac-*; rm -rf /srv/lac-test-cli /srv/lac-test-www; "
                         "nginx -t 2>/dev/null && systemctl reload nginx 2>/dev/null; true"])
    rm = [p for p, was in installed_before.items() if not was]
    if rm and T:
        do(T, "package.remove", {"packages": rm + (["nginx-common", "nginx-core"] if "nginx" in rm else []) + (["tomcat9-common"] if "tomcat9" in rm else []), "purge": True},
           ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", "ls /srv | grep -c lac-test; ls /etc/nginx/sites-enabled 2>/dev/null | grep -c lac; systemctl is-active mariadb"])
    print("   leftovers (srv dirs, nginx lac files), mariadb:", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
