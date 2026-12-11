#!/usr/bin/env python3
"""Tomcat .war deployment on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_tomcat.py SERVER_NAME

A. tomcat9 installed through LAC (removed again at the end if it was not there before).
B. A .war placed in webapps by hand (CLI) appears in the panel as deployed + unpacked.
C. LAC deploys a .war that is on the server: the unpacked folder appears, Tomcat answers the page (real HTTP body).
D. Redeploy with a new version (confirm) → the new content is served. Undeploy → folder removed, 404.
E. Refusals: a missing / non-.war file, a bad context name, undeploying an app that has no .war (ROOT folder).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

W = "/var/lib/tomcat9/webapps"
SRC = "/tmp/lac-test-war"
WAR_PY = ("import sys,zipfile;p,body=sys.argv[1],sys.argv[2];z=zipfile.ZipFile(p,'w');"
          "z.writestr('index.html',body);z.writestr('WEB-INF/web.xml','<web-app xmlns=\"http://xmlns.jcp.org/xml/ns/javaee\" version=\"3.1\"/>');z.close()")
T = None
installed_before = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def body(path):
    return FX.run(["curl", "-s", "-m", "5", f"http://127.0.0.1:8080{path}"]).stdout


def panel():
    return {w["name"]: w for w in c.get("/api/infra/tomcat", headers={"X-LAC-Target": str(T)}).json()["webapps"]}


def wait(cond, n=60):
    import time
    for _ in range(n):
        if cond():
            return True
        time.sleep(1)
    return False


def main():
    global T, installed_before
    T = add_server(NAME, srv["user"])
    installed_before = FX.run(["dpkg-query", "-W", "-f", "${Status}", "tomcat9"]).stdout.strip() == "install ok installed"

    print("\n== A. install")
    do(T, "package.install", {"packages": ["tomcat9"]}, ("success", "no_change"))
    check("tomcat9 answers on 8080", wait(lambda: FX.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://127.0.0.1:8080/"]).stdout == "200"))
    fixture(["sh", "-c", f"mkdir -p {SRC} && chmod 755 {SRC}"])
    for name, text in (("cli", "LAC-CLI-APP"), ("v1", "LAC-APP-V1"), ("v2", "LAC-APP-V2")):
        fixture(["python3", "-c", WAR_PY, f"{SRC}/{name}.war", text])
    fixture(["sh", "-c", f"chmod 644 {SRC}/*.war; echo x > {SRC}/not-a-war.txt"])

    print("\n== B. deployed with the CLI → shown")
    fixture(["install", "-o", "tomcat", "-g", "tomcat", "-m", "0644", f"{SRC}/cli.war", f"{W}/lac-test-cli.war"])
    check("CLI .war unpacked and served", wait(lambda: "LAC-CLI-APP" in body("/lac-test-cli/")))
    p = panel().get("lac-test-cli", {})
    check("panel: lac-test-cli has .war and is unpacked", p.get("war") and p.get("unpacked"), str(p))

    print("\n== C. deploy through LAC")
    r = do(T, "tomcat.deploy", {"war": f"{SRC}/v1.war", "app": "lac-test-app"}, "success")
    check("checks: unpacked folder + HTTP", len(r.get("checks", [])) == 2 and all(x["passed"] for x in r["checks"]), " | ".join(x["display"][:60] for x in r.get("checks", [])))
    check("page body is the deployed one", "LAC-APP-V1" in body("/lac-test-app/"))

    print("\n== D. redeploy, undeploy")
    do(T, "tomcat.deploy", {"war": f"{SRC}/v2.war", "app": "lac-test-app"}, "confirmation_required", label="(exists → confirm)")
    do(T, "tomcat.deploy", {"war": f"{SRC}/v2.war", "app": "lac-test-app"}, "success", confirm=True)
    check("new version served after redeploy", wait(lambda: "LAC-APP-V2" in body("/lac-test-app/"), 40))
    do(T, "tomcat.undeploy", {"app": "lac-test-app"}, "success", confirm=True)
    check("folder gone, panel no longer lists it", "lac-test-app" not in panel() and FX.run(["test", "-e", f"{W}/lac-test-app"]).returncode != 0)

    print("\n== E. refusals")
    do(T, "tomcat.deploy", {"war": f"{SRC}/missing.war", "app": "x"}, "invalid", label="(missing file)")
    do(T, "tomcat.deploy", {"war": f"{SRC}/not-a-war.txt", "app": "x"}, "invalid", label="(not .war)")
    do(T, "tomcat.deploy", {"war": f"{SRC}/v1.war", "app": "../etc"}, "invalid", label="(bad name)")
    do(T, "tomcat.undeploy", {"app": "ROOT"}, "invalid", confirm=True, label="(ROOT has no .war)")
    check("ROOT still served", FX.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://127.0.0.1:8080/"]).stdout == "200")


def cleanup():
    fixture(["sh", "-c", f"rm -f {W}/lac-test-*.war; rm -rf {SRC}; true"])
    wait(lambda: FX.run(["sh", "-c", f"ls {W} 2>/dev/null | grep -c lac-test"]).stdout.strip() in ("0", ""), 40)
    if installed_before is False and T:
        do(T, "package.remove", {"packages": ["tomcat9", "tomcat9-common"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"ls {W} 2>/dev/null | grep -c lac-test; ls -d {SRC} 2>/dev/null | wc -l; systemctl is-active mariadb"])
    print("   leftovers (webapps, src), mariadb:", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
