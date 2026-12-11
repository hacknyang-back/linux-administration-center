#!/usr/bin/env python3
"""Security Assurance area 07: observe what a throwaway LAC instance really executes (strace -f).

Fresh data dir + synthetic admin (never the real DB/SSH key), port 8012, work only under a new /tmp/lac-test-strace-*.
Every secret is a unique marker, so any leak into argv / environment / file names is found by plain text search.
Usage: .venv/bin/python scripts/security/strace_scenario.py OUTDIR
Writes OUTDIR/strace.log (raw, LOCAL ONLY — not for commit) and prints the analysis.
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
PORT = 8012
URL = f"http://127.0.0.1:{PORT}"
MARK = "LACSECRET" + secrets.token_hex(6)          # admin password, archive password, passphrase, user password all contain it
ADMIN_PW = MARK + "-admin-A1"


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="lac-test-strace-data-"))
    work = Path(tempfile.mkdtemp(prefix="lac-test-strace-"))
    (work / "src").mkdir(); (work / "src" / "a.txt").write_text("hello\n"); (work / "out").mkdir()
    log = out / "strace.log"
    env = {**os.environ, "LAC_DATA_DIR": str(data), "LAC_CONFIG": str(data / "c.json"), "LAC_PORT": str(PORT)}
    proc = subprocess.Popen(["strace", "-f", "-qq", "-v", "-s", "1024", "-o", str(log),
                             "-e", "trace=execve,openat,unlink,unlinkat,rename,renameat2,chmod,fchmodat,mkdir,rmdir",
                             str(ROOT / "run.sh")], cwd=ROOT, env=env, stdout=open(out / "server.log", "w"),
                            stderr=subprocess.STDOUT, start_new_session=True)
    try:
        for _ in range(120):
            try:
                httpx.get(URL + "/", timeout=1); break
            except httpx.HTTPError:
                time.sleep(0.5)
        c = httpx.Client(base_url=URL, timeout=120)
        c.headers["X-CSRF-Token"] = c.post("/api/setup", json={"username": "admin", "password": ADMIN_PW}).json()["csrf"]
        c.post("/api/logout"); c.headers["X-CSRF-Token"] = c.post("/api/login", json={"username": "admin", "password": ADMIN_PW}).json()["csrf"]
        results = {}

        def run(aid, args, **kw):
            r = c.post(f"/api/actions/{aid}/run", json={"args": args, "confirm": True, **kw}).json()
            results[aid + (f"#{len(results)}")] = r.get("status")
            return r
        src, o = str(work / "src"), str(work / "out")
        run("archive.create", {"sources": [src], "dest_dir": o, "name": "s.zip", "format": "zip-aes", "password": MARK + "-zip"})
        run("archive.create", {"sources": [src], "dest_dir": o, "name": "s.7z", "format": "7z-aes", "password": MARK + "-7z"})
        (work / "x").mkdir()
        run("archive.extract", {"archive": f"{o}/s.zip", "dest_dir": str(work / "x"), "password": MARK + "-zip"})
        run("gpg.encrypt", {"sources": [f"{src}/a.txt"], "dest_dir": o, "passphrase": MARK + "-gpg"})
        (work / "d").mkdir()
        gp = next(p for p in os.listdir(o) if p.endswith(".gpg"))
        run("gpg.decrypt", {"source": f"{o}/{gp}", "dest_dir": str(work / "d"), "passphrase": MARK + "-gpg"})
        run("gpg.decrypt", {"source": f"{o}/{gp}", "dest_dir": str(work / "d"), "passphrase": "wrong-" + MARK})   # failure path cleanup
        run("file.chmod", {"path": f"{src}/a.txt", "mode": "0640"})
        run("backup.create", {"sources": [src], "dest_dir": o, "label": "lac-test"})
        run("user.create", {"username": "lac-test-strace", "password": MARK + "-user", "create_home": False})  # privileged: helper path
        c.post("/api/terminal/ticket", json={"password": ADMIN_PW})
        print("results:", results)
    finally:
        os.killpg(proc.pid, signal.SIGINT)
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    analyse(log, work, data)
    shutil.rmtree(work, ignore_errors=True); shutil.rmtree(data, ignore_errors=True)


def analyse(log: Path, work: Path, data: Path):
    text = log.read_text(errors="replace")
    execs = [ln for ln in text.splitlines() if " execve(" in ln and "= 0" in ln.rsplit(")", 1)[-1] + " "]
    progs = {}
    for ln in execs:
        m = re.search(r'execve\("([^"]+)", \[(.*?)\]', ln)
        if m:
            progs.setdefault(m.group(1), []).append(m.group(2)[:200])
    print(f"\nexecve calls (successful): {len(execs)}; distinct programs: {len(progs)}")
    for p, argvs in sorted(progs.items()):
        print(f"  {len(argvs):4}x {p}   e.g. [{argvs[0][:150]}]")
    leaks = [ln for ln in text.splitlines() if MARK in ln and (" execve(" in ln or " openat(" in ln or "rename" in ln)]
    print(f"\nsecret marker in execve argv/env or file names: {len(leaks)}")
    for ln in leaks[:10]:
        print("   LEAK:", re.sub(MARK + r"[\w-]*", "<SECRET>", ln)[:220])
    shells = [ln for ln in execs if re.search(r'execve\("[^"]*/(sh|bash|dash|zsh)"', ln)]
    print(f"shell executions: {len(shells)}")
    for ln in shells[:10]:
        print("   ", ln[:200])
    writes = sorted({m.group(1) for m in re.finditer(r'openat\([^,]+, "([^"]+)", [^)]*O_(?:WRONLY|RDWR)[^)]*\) = \d', text)})
    unexpected = [w for w in writes if not (w.startswith(("/tmp/", "/dev/", "/proc/", str(data))) or "__pycache__" in w)]
    print(f"\nfiles opened for writing: {len(writes)}; outside /tmp, /dev, /proc, the instance data dir: {len(unexpected)}")
    for w in unexpected[:20]:
        print("   ", w)
    stored = [str(f) for f in [*data.rglob("*"), log.parent / "server.log"] if f.is_file() and MARK.encode() in f.read_bytes()]
    print(f"secret marker in the instance's stored files (DB/audit/sessions/inventory/server log): {stored or 0}")
    tmp_left = [p for p in Path("/tmp").glob("lac-*") if p.name.startswith(("lac-verify-", "lac-gpg-", "lac-secret"))]
    print(f"LAC temp files/dirs left in /tmp after the run: {[str(p) for p in tmp_left]}")
    sudo = [ln for ln in execs if "/sudo" in ln.split('"')[1]]
    print(f"sudo executions: {len(sudo)}  " + "; ".join(sorted({re.search(r'\[(.*?)\]', ln).group(1)[:90] for ln in sudo}))[:300])


if __name__ == "__main__":
    main()
