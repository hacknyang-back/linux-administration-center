#!/usr/bin/env python3
"""Run real unprivileged actions through the Runner on lac-test-* objects, print status + verification, clean up.
usage: .venv/bin/python scripts/verify_unprivileged.py   (uses a throwaway audit DB)"""
import getpass, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lac.core import registry as R
from lac.core.audit import AuditLog
from lac.core.executor import LocalExecutor
from lac.core.runner import Runner

R.load_all()
tmp = tempfile.mkdtemp(prefix="lac-test-verify-")
run = Runner(LocalExecutor("/nonexistent"), AuditLog(os.path.join(tmp, "a.db")), getpass.getuser(), os.path.join(tmp, "st"), None)
B = os.path.join(tmp, "lac-test-data"); os.makedirs(B + "/sub"); [os.makedirs(os.path.join(tmp, d)) for d in ("x1", "x2", "bk", "restore")]; open(B + "/f.txt", "w").write("data\n" * 50); open(B + "/sub/g.txt", "w").write("g")
results = []
import subprocess
HAD_CRONTAB = subprocess.run(["crontab", "-l"], capture_output=True).returncode == 0


def do(aid, args, **kw):
    r = run.run(aid, args, source="verify", **kw)
    ok = r.status == "success" and r.verified is not False
    results.append((aid, r.status, r.verified))
    print(f"{'OK  ' if ok else 'FAIL'} {aid:28} {r.status:20} verified={r.verified} {'' if ok else r.message}")
    for c in r.checks:
        if not c.passed:
            print("      check failed:", c.description, c.output[:200])
    return r

do("file.mkdir", {"path": B + "/lac-test-dir"})
do("file.touch", {"path": B + "/lac-test-dir/x.txt"})
do("file.chmod", {"path": B + "/lac-test-dir", "mode": "2750"})
do("file.rename", {"path": B + "/lac-test-dir/x.txt", "target": B + "/lac-test-dir/y.txt"})
do("file.delete", {"path": B + "/lac-test-dir/y.txt"}, confirm=True)
r = do("archive.create", {"sources": [B], "format": "tar.xz", "dest_dir": tmp, "name": "lac-test-a", "level": 6})
do("archive.extract", {"archive": r.data["output"], "dest_dir": tmp + "/x1"})
r = do("archive.create", {"sources": [B], "format": "7z-aes", "dest_dir": tmp, "name": "lac-test-b", "level": 5, "password": "Pw-Test-123"})
do("archive.extract", {"archive": r.data["output"], "dest_dir": tmp + "/x2", "password": "Pw-Test-123"})
r = do("gpg.encrypt", {"sources": [B + "/f.txt"], "dest_dir": tmp, "passphrase": "Gpg-Test-456"})
gpgfile = (r.data or {}).get("output") or os.path.join(tmp, "f.txt.gpg")
do("gpg.decrypt", {"source": gpgfile, "dest_dir": tmp + "/dec" if os.path.isdir(tmp + "/dec") else tmp, "passphrase": "Gpg-Test-456"}, confirm=True)
do("gpg.encrypt", {"sources": [B + "/sub"], "dest_dir": tmp, "passphrase": "Gpg-Test-456"})
r = do("backup.create", {"sources": [B], "dest_dir": tmp + "/bk", "label": "lac-test-backup", "compression": "gz"})
arc = [os.path.join(tmp, "bk", f) for f in os.listdir(tmp + "/bk") if f.endswith(".tar.gz")][0]
do("backup.verify", {"archive": arc})
do("backup.restore", {"archive": arc, "target": tmp + "/restore"}, confirm=True)
do("integrity.hash", {"paths": [B + "/f.txt"], "save_to": tmp + "/SUMS"})
do("integrity.baseline_create", {"directory": B, "baseline": tmp + "/base.sha256"})
do("integrity.baseline_check", {"baseline": tmp + "/base.sha256"})
open(B + "/f.txt", "a").write("tamper\n")
r = run.run("integrity.baseline_check", {"baseline": tmp + "/base.sha256"}, source="verify")
print(f"{'OK  ' if r.verified is False else 'FAIL'} baseline detects tampering    verified={r.verified} (expected False)")
do("cron.add", {"user": getpass.getuser(), "schedule": "17 3 * * *", "command": "/bin/true # lac-test-cron", "comment": "lac-test"})
import subprocess
lines = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout.splitlines()
idx = next(i for i, l in enumerate(lines, 1) if "lac-test-cron" in l)
import hashlib
h = hashlib.sha256(lines[idx - 1].encode()).hexdigest()[:12]
q = run.ctx("en")
from lac.core.queries import ops as QO
ent = [e for e in QO.parse_crontab("\n".join(lines), "en") if "lac-test-cron" in e.get("command", "")][0]
do("cron.toggle", {"user": getpass.getuser(), "line": ent["line"], "line_hash": ent["hash"]})
lines = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
ent = [e for e in QO.parse_crontab(lines, "en") if "lac-test-cron" in e.get("command", "")][0]
do("cron.delete", {"user": getpass.getuser(), "line": ent["line"], "line_hash": ent["hash"]}, confirm=True)
for e in [e for e in QO.parse_crontab(subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout, "en") if e["raw"] == "# lac-test"][:1]:
    do("cron.delete", {"user": getpass.getuser(), "line": e["line"], "line_hash": e["hash"]}, confirm=True)
if not subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout.strip() and not HAD_CRONTAB:
    subprocess.run(["crontab", "-r"], capture_output=True)
print("crontab now:", repr(subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout[-200:]))
shutil.rmtree(tmp)
print(f"\n{sum(1 for _, s, v in results if s == 'success' and v is not False)}/{len(results)} succeeded and verified")
