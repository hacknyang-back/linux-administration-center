#!/usr/bin/env python3
"""Security Assurance area 06: capture and analyse what LAC sends on the wire (TShark/dumpcap).

Captures (only for the duration of the scenario, narrow filters):
  lo     tcp port 8014           browser ↔ throwaway LAC instance (synthetic admin, no root helper)
  ens32  host <DB-01 address>    LAC manager ↔ DB-01 (SSH for reads, Ansible ping) — read-only commands only
The instance runs under `strace -e trace=connect` so every outbound connection is attributed to the LAC process tree.
Needs dumpcap capture rights (wireshark group; run via `sg wireshark`). Raw pcaps stay in OUTDIR (local only).
Usage: .venv/bin/python scripts/security/capture_traffic.py OUTDIR
"""
import os
import re
import secrets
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
PORT = 8014
URL = f"http://127.0.0.1:{PORT}"
MARK = "LACWIRE" + secrets.token_hex(5)


def cap(iface, filt, pcap):
    return subprocess.Popen(["sg", "wireshark", "-c", f"dumpcap -q -i {iface} -f '{filt}' -w {pcap}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)


def tshark(*a):
    return subprocess.run(["tshark", *a], capture_output=True, text=True).stdout


def main():
    out = Path(sys.argv[1]).resolve(); out.mkdir(parents=True, exist_ok=True)
    from lac.config import load_settings
    from lac.core.inventory import Inventory
    real = load_settings()
    inv = Inventory(real.data_dir, real.ansible_bin)
    db = next(x for x in inv.list() if x["name"] == "DB-01")
    caps = [cap("lo", f"tcp port {PORT}", out / "lo.pcapng"), cap("ens32", f"host {db['host']}", out / "ens32.pcapng")]
    time.sleep(2)
    data = Path(tempfile.mkdtemp(prefix="lac-test-wire-"))
    env = {**os.environ, "LAC_DATA_DIR": str(data), "LAC_CONFIG": str(data / "c.json"), "LAC_PORT": str(PORT),
           "LAC_HELPER": "/nonexistent/lac-helper"}
    srv = subprocess.Popen(["strace", "-f", "-qq", "-e", "trace=connect", "-o", str(out / "connect.log"), str(ROOT / "run.sh")],
                           cwd=ROOT, env=env, stdout=open(out / "instance.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    try:
        for _ in range(120):
            try:
                httpx.get(URL + "/", timeout=1); break
            except httpx.HTTPError:
                time.sleep(0.5)
        c = httpx.Client(base_url=URL, timeout=60)
        pw = MARK + "-Admin1"
        c.headers["X-CSRF-Token"] = c.post("/api/setup", json={"username": "admin", "password": pw}).json()["csrf"]
        for p in ("/api/session", "/api/dashboard", "/api/users", "/api/services", "/api/audit"):
            c.get(p)
        c.post("/api/terminal/ticket", json={"password": pw})
        c.post("/api/logout")
        # manager ↔ DB-01 exactly as LAC does it (SSHExecutor + ansible ping), read-only
        from lac.core.executor import LocalExecutor
        from lac.core.remote import SSHExecutor
        ex = SSHExecutor(db, inv, LocalExecutor())
        r = ex.run(["uname", "-a"])
        print("ssh read rc", r.returncode, r.stdout.strip()[:60])
        from lac.core.remote import test_server
        inv.record_check = lambda *a, **k: None       # read-only: do not write the result into the real inventory
        t = test_server(inv, db)                      # the same read-only connection test the Servers page runs (SSH + Ansible ping)
        print("connection test:", t.status, (t.data or {}).get("status"), "ansible:", (t.data or {}).get("ansible"))
        time.sleep(1)
    finally:
        os.killpg(srv.pid, signal.SIGINT); srv.wait(20)
        for p in caps:
            os.killpg(p.pid, signal.SIGINT); p.wait(10)
        shutil.rmtree(data, ignore_errors=True)
    analyse(out, db["host"])


def analyse(out, dbhost):
    print("\n== lo (browser ↔ LAC, plain HTTP on 127.0.0.1 by design)")
    print(tshark("-r", str(out / "lo.pcapng"), "-q", "-z", "conv,tcp").strip().splitlines()[-3:])
    reqs = tshark("-r", str(out / "lo.pcapng"), "-Y", "http.request", "-T", "fields", "-e", "http.request.method", "-e", "http.request.uri")
    print(f"HTTP requests: {len(reqs.splitlines())}")
    raw = (out / "lo.pcapng").read_bytes()
    print(f"password marker visible on loopback: {MARK.encode() in raw}  (expected: login JSON is HTTP on 127.0.0.1; via Tailscale Serve it is HTTPS)")
    sc = tshark("-r", str(out / "lo.pcapng"), "-Y", "http.set_cookie", "-T", "fields", "-e", "http.set_cookie")
    print("Set-Cookie flags:", sorted({re.sub(r"lac_session=[^;]*", "lac_session=<token>", x) for x in sc.splitlines()})[:3])
    print("\n== ens32 (manager ↔ DB-01)")
    conv = tshark("-r", str(out / "ens32.pcapng"), "-q", "-z", "conv,tcp")
    ports = sorted({m.group(0) for m in re.finditer(rf"{re.escape(dbhost)}:\d+", conv)})
    print("DB-01 endpoints seen:", ports)
    proto = tshark("-r", str(out / "ens32.pcapng"), "-q", "-z", "io,phs")
    print("protocols:", [ln.strip().split()[0] for ln in proto.splitlines() if ln.startswith(" ") and "frames" in ln][:12])
    other = tshark("-r", str(out / "ens32.pcapng"), "-Y", f"not tcp.port == 22", "-T", "fields", "-e", "frame.protocols")
    print("non-SSH frames to/from DB-01:", len([x for x in other.splitlines() if x and "arp" not in x]))
    raw = (out / "ens32.pcapng").read_bytes()
    print(f"plaintext command output on the wire ('Linux' from uname): {b'Linux ' + dbhost.encode() in raw or b'GNU/Linux' in raw}")
    print("\n== outbound connect() by the LAC instance process tree")
    conns = sorted({m.group(1) for m in re.finditer(r'connect\(\d+, \{sa_family=AF_INET6?, sin6?_port=htons\((\d+)\)', (out / "connect.log").read_text())})
    addrs = sorted({m.group(1) for m in re.finditer(r'inet_(?:addr|pton)\((?:AF_INET6, )?"([^"]+)"', (out / "connect.log").read_text())})
    unix = sorted({m.group(1) for m in re.finditer(r'sun_path="([^"]+)"', (out / "connect.log").read_text())})
    print("TCP/UDP destinations:", addrs, "ports:", conns)
    print("unix sockets:", unix[:10])


if __name__ == "__main__":
    main()
