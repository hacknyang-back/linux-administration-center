#!/usr/bin/env python3
"""Security Assurance area 04: OWASP ZAP against a THROWAWAY LAC instance (never the real :8000 or DB-01).

Instance: port 8013, fresh data dir, synthetic admin, helper path /nonexistent (no root possible), no servers.
ZAP: Automation Framework — authenticated requestor seeds every GET API route + spider + passive scan, then an
active scan limited to GET/query parameters. State-changing endpoints (action run, servers, terminal, logout,
password, rollbacks) are EXCLUDED from the scan; they are covered by tests/security instead.
Usage: .venv/bin/python scripts/security/run_dast.py OUTDIR [--no-active]
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
PORT = 8013
URL = f"http://127.0.0.1:{PORT}"
PW = "Dast-Only-Pass-7"
EXCLUDE = [r".*/api/actions/.*/run.*", r".*/api/servers.*", r".*/api/terminal.*", r".*/ws/.*", r".*/api/logout.*",
           r".*/api/password.*", r".*/api/rollbacks/.*", r".*/api/setup.*", r".*/api/topology/check.*"]
SAMPLE = {"path": "/tmp", "unit": "ssh.service", "name": "root", "pid": "1", "uuid": "x", "audit_id": "1", "sid": "1",
          "rid": "x", "device": "/dev/loop0", "q": "ls", "file": "/var/log/syslog"}


def seed_urls():
    from lac.config import load_settings
    from lac.web.app import create_app
    from starlette.routing import Route
    with tempfile.TemporaryDirectory(prefix="lac-test-dast-routes-") as tmp:   # app only built to list routes; removed afterwards
        old = os.environ.get("LAC_DATA_DIR")
        os.environ["LAC_DATA_DIR"] = tmp
        try:
            app = create_app(load_settings())
        finally:
            os.environ.pop("LAC_DATA_DIR") if old is None else os.environ.__setitem__("LAC_DATA_DIR", old)
    urls = []
    for r in app.routes:
        if isinstance(r, Route) and r.path.startswith("/api/") and "GET" in r.methods:
            u = re.sub(r"\{(\w+)\}", lambda m: SAMPLE.get(m.group(1), "x"), r.path)
            if not any(re.fullmatch(x, URL + u) for x in EXCLUDE):
                urls.append(URL + u + ("?path=/tmp" if u in ("/api/files", "/api/files/detail") else ""))
    return urls


def main():
    out = Path(sys.argv[1]).resolve(); out.mkdir(parents=True, exist_ok=True)
    zap = shutil.which("zaproxy") or "/snap/bin/zaproxy"
    if not os.path.exists(zap):
        sys.exit("ZAP not installed (sudo snap install zaproxy --classic)")
    data = Path(tempfile.mkdtemp(prefix="lac-test-dast-"))
    env = {**os.environ, "LAC_DATA_DIR": str(data), "LAC_CONFIG": str(data / "c.json"), "LAC_PORT": str(PORT),
           "LAC_HELPER": "/nonexistent/lac-helper"}
    srv = subprocess.Popen([str(ROOT / "run.sh")], cwd=ROOT, env=env, stdout=open(out / "instance.log", "w"),
                           stderr=subprocess.STDOUT, start_new_session=True)
    try:
        for _ in range(120):
            try:
                httpx.get(URL + "/", timeout=1); break
            except httpx.HTTPError:
                time.sleep(0.5)
        c = httpx.Client(base_url=URL, timeout=30)
        csrf = c.post("/api/setup", json={"username": "admin", "password": PW}).json()["csrf"]
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
        urls = seed_urls()
        plan = {
            "env": {"contexts": [{"name": "lac", "urls": [URL], "includePaths": [URL + ".*"], "excludePaths": EXCLUDE}],
                    "parameters": {"failOnError": False, "progressToStdout": True}},
            "jobs": [
                {"type": "replacer", "rules": [
                    {"description": "session", "matchType": "req_header", "matchString": "Cookie", "replacementString": cookie},
                    {"description": "csrf", "matchType": "req_header", "matchString": "X-CSRF-Token", "replacementString": csrf}]},
                {"type": "requestor", "requests": [{"url": u, "method": "GET"} for u in [URL + "/", *urls]]},
                {"type": "spider", "parameters": {"context": "lac", "maxDuration": 2}},
                {"type": "passiveScan-wait", "parameters": {"maxDuration": 5}},
                *([] if "--no-active" in sys.argv else [{"type": "activeScan", "parameters": {"context": "lac", "maxScanDurationInMins": 20,
                                                                                               "maxRuleDurationInMins": 2}}]),
                {"type": "report", "parameters": {"template": "traditional-json", "reportDir": str(out), "reportFile": "zap-report.json"}},
                {"type": "report", "parameters": {"template": "traditional-html", "reportDir": str(out), "reportFile": "zap-report.html"}},
            ]}
        (out / "zap-plan.yaml").write_text(json.dumps(plan, indent=1).replace(csrf, "<CSRF>").replace(cookie, "<COOKIE>"))
        planfile = data / "plan.yaml"                      # real plan with the throwaway session, deleted with the instance
        planfile.write_text(json.dumps(plan))
        print(f"seeded {len(urls)} GET API URLs; running ZAP …", flush=True)
        r = subprocess.run([zap, "-cmd", "-autorun", str(planfile)], capture_output=True, text=True, timeout=3600)
        (out / "zap-stdout.txt").write_text((r.stdout + r.stderr).replace(csrf, "<CSRF>").replace(cookie, "<COOKIE>"))
        print("zap rc", r.returncode)
    finally:
        os.killpg(srv.pid, signal.SIGINT)
        srv.wait(20)
        shutil.rmtree(data, ignore_errors=True)
    rep = out / "zap-report.json"
    if rep.exists():
        d = json.loads(rep.read_text())
        print("ZAP", d.get("@version"), d.get("@generated"))
        for site in d.get("site", []):
            for a in sorted(site.get("alerts", []), key=lambda a: -int(a["riskcode"])):
                print(f"  risk={a['riskdesc']:28} {a['name'][:60]:60} instances={len(a.get('instances', []))}")


if __name__ == "__main__":
    main()
