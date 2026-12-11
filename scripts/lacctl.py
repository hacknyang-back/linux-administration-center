#!/usr/bin/env python3
"""LAC operations (called by run.sh): start stop restart status logs version service backup restore update rollback.

Runs as the LAC user with this install's venv. Background running uses a systemd *user* unit
(~/.config/systemd/user/<LAC_UNIT or lac>.service) — no root, no new sudo rule. Updates come only from
published GitHub Releases (or a local folder with the same two files), are checksum-verified, installed
side by side (../lac-X.Y.Z) and switched by rewriting the user unit; the old folder stays for rollback.
Root steps (helper reinstall) are printed, never run. Lives outside lac/ so the Trust Center fingerprint is unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lac.config import load_settings  # noqa: E402

REPO = os.environ.get("LAC_REPO", "hacknyang-back/linux-administration-center")
UNIT = os.environ.get("LAC_UNIT", "lac")
UNIT_FILE = Path.home() / f".config/systemd/user/{UNIT}.service"
PASS_ENV = ("LAC_DATA_DIR", "LAC_CONFIG", "LAC_PORT")      # carried into the unit when set at install time
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def die(msg: str, code: int = 1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def run(*argv, check=True, **kw):
    return subprocess.run([str(a) for a in argv], check=check, **kw)


def version(root: Path = ROOT) -> str:
    f = root / "VERSION"
    v = f.read_text().strip() if f.is_file() else "unknown"
    if (root / ".git").exists():
        r = run("git", "-C", root, "describe", "--tags", "--dirty", "--always", check=False,
                capture_output=True, text=True)
        if r.returncode == 0:
            v += f" (git {r.stdout.strip()})"
    return v


def config_path() -> Path:
    return Path(os.environ.get("LAC_CONFIG", Path.home() / ".config/lac/config.json"))


# ---------- systemd user unit ----------
def systemctl(*a, check=True, **kw):
    return run("systemctl", "--user", *a, check=check, **kw)


def unit_root() -> Path | None:
    if not UNIT_FILE.is_file():
        return None
    m = re.search(r"^WorkingDirectory=(.+)$", UNIT_FILE.read_text(), re.M)
    return Path(m.group(1)) if m else None


def service_install(root: Path = ROOT):
    env = "".join(f"Environment={k}={os.environ[k]}\n" for k in PASS_ENV if k in os.environ)
    UNIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    UNIT_FILE.write_text(f"""[Unit]
Description=HackNyang LAC (Linux Administration Center) {version(root).split()[0]}
After=network-online.target

[Service]
Type=simple
WorkingDirectory={root}
{env}ExecStart={root}/run.sh serve
KillSignal=SIGINT
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
""")
    systemctl("daemon-reload")
    systemctl("enable", "--quiet", UNIT)
    print(f"user unit {UNIT_FILE} -> {root}")


def active() -> bool:
    return systemctl("is-active", "--quiet", UNIT, check=False).returncode == 0


def health(port: int, wait: float = 0) -> dict | None:
    end = time.time() + wait
    while True:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/session", timeout=3) as r:
                return json.load(r)
        except (OSError, ValueError):
            if time.time() >= end:
                return None
            time.sleep(1)


def start(root: Path = ROOT) -> bool:
    if unit_root() != root:
        service_install(root)
    systemctl("start", UNIT)
    h = health(load_settings().port, wait=40)
    print(f"LAC {version(root)}: {'running' if h else 'NOT answering'} on http://127.0.0.1:{load_settings().port}")
    return bool(h)


# ---------- data ----------
def db_counts(db: Path) -> dict:
    if not db.is_file():
        return {}
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {"integrity": c.execute("PRAGMA integrity_check").fetchone()[0]}
        for t, q in (("admin", "SELECT COUNT(*) FROM admin"), ("servers", "SELECT COUNT(*) FROM servers"),
                     ("audit", "SELECT COUNT(*) FROM audit")):
            try:
                out[t] = c.execute(q).fetchone()[0]
            except sqlite3.OperationalError:
                out[t] = 0
        return out
    finally:
        c.close()


def backup(label: str = "") -> Path:
    s = load_settings()
    dest = s.data_dir / "backups" / (time.strftime("%Y%m%d-%H%M%S") + f"-v{version().split()[0]}" + (f"-{label}" if label else ""))
    dest.mkdir(parents=True, mode=0o700)
    os.chmod(dest.parent, 0o700)
    if s.db_path.is_file():
        src, dst = sqlite3.connect(s.db_path), sqlite3.connect(dest / "lac.db")
        with dst:
            src.backup(dst)                       # consistent copy even while LAC is running
        src.close(); dst.close()
    for d in ("ssh", "state", "ansible"):
        if (s.data_dir / d).is_dir():
            shutil.copytree(s.data_dir / d, dest / d, symlinks=True)
    if config_path().is_file():
        shutil.copy2(config_path(), dest / "config.json")
    print(f"backup: {dest}")
    return dest


def restore(src: Path):
    s = load_settings()
    if not (src / "lac.db").is_file():
        die(f"{src} has no lac.db")
    was = active()
    if was:
        systemctl("stop", UNIT)
    backup("before-restore")
    tmp = s.db_path.with_suffix(".restore")
    shutil.copy2(src / "lac.db", tmp)
    os.replace(tmp, s.db_path)
    for d in ("ssh", "state", "ansible"):
        if (src / d).is_dir():
            shutil.rmtree(s.data_dir / d, ignore_errors=True)
            shutil.copytree(src / d, s.data_dir / d, symlinks=True)
    if (src / "config.json").is_file():
        config_path().parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "config.json", config_path())
    print(f"restored from {src}")
    if was:
        start(unit_root() or ROOT)


# ---------- release download / verify ----------
def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "lac-update"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def get_release(want: str | None, src: Path | None) -> tuple[str, Path]:
    """-> (X.Y.Z, folder holding lac-X.Y.Z.tar.gz and SHA256SUMS)."""
    if want and not TAG.fullmatch("v" + want.lstrip("v")):
        die(f"bad version {want} (expected X.Y.Z)")
    if src:
        tars = sorted(src.glob("lac-*.tar.gz"))
        ver = want.lstrip("v") if want else (tars[-1].name[4:-7] if tars else die(f"no lac-*.tar.gz in {src}"))
        return ver, src
    url = f"https://api.github.com/repos/{REPO}/releases/" + (f"tags/v{want.lstrip('v')}" if want else "latest")
    d = fetch_json(url)
    if d.get("draft") or d.get("prerelease") or not TAG.fullmatch(d.get("tag_name", "")):
        die(f"{d.get('tag_name')} is not a published stable release")
    ver = d["tag_name"][1:]
    assets = {a["name"]: a["browser_download_url"] for a in d.get("assets", [])}
    cache = Path.home() / ".cache/lac/releases" / ver
    cache.mkdir(parents=True, exist_ok=True)
    for name in (f"lac-{ver}.tar.gz", "SHA256SUMS"):
        if not assets.get(name, "").startswith("https://"):
            die(f"release v{ver} has no https asset {name}")
        print(f"download {assets[name]}")
        req = urllib.request.Request(assets[name], headers={"User-Agent": "lac-update"})
        with urllib.request.urlopen(req, timeout=120) as r, open(cache / name, "wb") as f:
            shutil.copyfileobj(r, f)
    return ver, cache


def verify(ver: str, folder: Path) -> Path:
    tar = folder / f"lac-{ver}.tar.gz"
    sums = {}
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1].lstrip("*")] = parts[0]
    got = hashlib.sha256(tar.read_bytes()).hexdigest()
    if sums.get(tar.name) != got:
        die(f"SHA-256 mismatch for {tar.name}: expected {sums.get(tar.name)}, got {got} — not installed")
    print(f"SHA-256 OK {tar.name} {got}  (checks the download matches the release's SHA256SUMS; not a signature)")
    return tar


def extract(tar: Path, ver: str) -> Path:
    dest = ROOT.parent / f"lac-{ver}"
    if dest.exists():
        die(f"{dest} already exists — remove it first or use `./run.sh rollback`")
    prefix = f"lac-{ver}/"
    with tarfile.open(tar) as t:
        bad = [m.name for m in t.getmembers() if not (os.path.normpath(m.name) + "/").startswith(prefix)]
        if bad:
            die(f"archive contains paths outside {prefix}: {bad[:3]}")
        try:
            t.extractall(ROOT.parent, filter="data")   # data filter: no absolute paths, '..', devices or escaping links
        except tarfile.FilterError as exc:
            die(f"unsafe archive member: {exc}")
    return dest


# ---------- deploy state (data dir, survives code swaps) ----------
def state_file() -> Path:
    return load_settings().data_dir / "deploy.json"


def save_state(**kw):
    state_file().write_text(json.dumps(kw, indent=1))


def helper_hint(root: Path):
    r = run(root / ".venv/bin/python", "-m", "lac", "helper-status", check=False, capture_output=True, text=True, cwd=root)
    print(f"root helper: {r.stdout.strip()}")
    if "'installed': True" in r.stdout and "'current': False" in r.stdout:
        print(f"  -> root actions stay refused until you run:  sudo bash {root}/scripts/setup-privileged.sh")


def update(a):
    s = load_settings()
    cur = version().split()[0]
    ver, folder = get_release(a.version, Path(a.from_dir).resolve() if a.from_dir else None)
    if not TAG.fullmatch("v" + ver):
        die(f"bad version {ver}")
    if ver == cur and not a.force:
        print(f"already at {cur}")
        return
    tar = verify(ver, folder)
    if not a.yes and input(f"Update LAC {cur} -> {ver}? [y/N] ").strip().lower() != "y":
        die("cancelled", 2)
    new = extract(tar, ver)
    flags = ["--with-ansible"] if (ROOT / ".venv-ansible").exists() else []
    if run(new / "install.sh", *flags, check=False).returncode != 0:
        die(f"install of {ver} failed; nothing switched, LAC {cur} unchanged. Inspect or remove {new}")
    before = db_counts(s.db_path)
    bk = backup(f"pre-{ver}")
    save_state(current=str(new), previous=str(ROOT), backup=str(bk), at=time.time())
    if not (UNIT_FILE.is_file() and active()):
        print(f"\n{ver} is installed in {new}. LAC is not running as a service, so switch by hand:\n"
              f"  stop the running server (Ctrl+C), then:  cd {new} && ./run.sh start")
        helper_hint(new)
        return
    systemctl("stop", UNIT)
    ok = start(new)
    after = db_counts(s.db_path)
    same = {k: after.get(k) for k in ("admin", "servers")} == {k: before.get(k) for k in ("admin", "servers")}
    if ok and same:
        print(f"updated {cur} -> {ver}; admin/servers preserved ({after.get('admin')}/{after.get('servers')}), "
              f"audit {before.get('audit')} -> {after.get('audit')}")
        helper_hint(new)
        return
    print(f"health check failed (running={ok}, data preserved={same}) — rolling back to {cur}")
    systemctl("stop", UNIT, check=False)
    shutil.copy2(bk / "lac.db", s.db_path)
    save_state(current=str(ROOT), previous=str(new), backup=str(bk), at=time.time(), failed=ver)
    start(ROOT)
    die(f"update to {ver} failed and was rolled back to {cur} (DB restored from {bk}); {new} kept for inspection")


def rollback(a):
    st = json.loads(state_file().read_text()) if state_file().is_file() else die("no previous update recorded")
    prev, cur = Path(st["previous"]), Path(st["current"])
    if not (prev / "run.sh").is_file():
        die(f"previous install {prev} is gone")
    if not a.yes and input(f"Switch LAC {version(cur)} -> {version(prev)}? [y/N] ").strip().lower() != "y":
        die("cancelled", 2)
    systemctl("stop", UNIT, check=False)
    backup("before-rollback")
    if a.restore_db:
        shutil.copy2(Path(st["backup"]) / "lac.db", load_settings().db_path)
        print(f"DB restored from {st['backup']} (changes made after the update are in the before-rollback backup)")
    save_state(current=str(prev), previous=str(cur), backup=st["backup"], at=time.time())
    ok = start(prev)
    helper_hint(prev)
    sys.exit(0 if ok else 1)


def status():
    s = load_settings()
    print(f"version   {version()}  ({ROOT})")
    ur = unit_root()
    print(f"service   {UNIT}.service " + (f"{'active' if active() else 'inactive'} -> {ur}" if ur else "not installed (foreground ./run.sh)"))
    h = health(s.port)
    print(f"web       http://127.0.0.1:{s.port} " + (f"answering (admin set: {not h.get('setup_required')})" if h else "not answering"))
    c = db_counts(s.db_path)
    print(f"database  {s.db_path} " + (f"integrity={c['integrity']} admin={c['admin']} servers={c['servers']} audit={c['audit']}" if c else "not created yet"))
    if c.get("servers"):
        db = sqlite3.connect(f"file:{s.db_path}?mode=ro", uri=True)
        for name, host, st, at in db.execute("SELECT name, host, status, checked_at FROM servers ORDER BY name"):
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(at)) if at else "never"
            print(f"  server  {name:<16} {host:<24} {st} (last test {when})")
        db.close()
    sys.stdout.flush()
    os.execv(str(ROOT / ".venv/bin/python"), [str(ROOT / ".venv/bin/python"), "-m", "lac", "helper-status"])  # last line, as before


def main():
    p = argparse.ArgumentParser(prog="run.sh", description="HackNyang LAC operations")
    sub = p.add_subparsers(dest="cmd", required=True)
    for c in ("start", "stop", "restart", "status", "version"):
        sub.add_parser(c)
    lg = sub.add_parser("logs"); lg.add_argument("-f", action="store_true"); lg.add_argument("-n", default="200")
    sv = sub.add_parser("service"); sv.add_argument("action", choices=["install", "remove"])
    bk = sub.add_parser("backup"); bk.add_argument("--label", default="")
    rs = sub.add_parser("restore"); rs.add_argument("dir")
    up = sub.add_parser("update")
    up.add_argument("version", nargs="?", help="X.Y.Z (default: latest published release)")
    up.add_argument("--from", dest="from_dir", help="folder with lac-X.Y.Z.tar.gz and SHA256SUMS (offline)")
    up.add_argument("--yes", action="store_true"); up.add_argument("--force", action="store_true")
    rb = sub.add_parser("rollback"); rb.add_argument("--restore-db", action="store_true"); rb.add_argument("--yes", action="store_true")
    a = p.parse_args()
    if os.geteuid() == 0:
        die("run as the LAC user, not root")
    if a.cmd == "version":
        print(version())
    elif a.cmd == "start":
        sys.exit(0 if start() else 1)
    elif a.cmd == "stop":
        systemctl("stop", UNIT, check=False)
        print("stopped" if not active() else "still active")
    elif a.cmd == "restart":
        systemctl("stop", UNIT, check=False)
        sys.exit(0 if start(unit_root() or ROOT) else 1)
    elif a.cmd == "logs":
        os.execvp("journalctl", ["journalctl", "--user", "-u", UNIT, "-n", a.n, "--no-pager"] + (["-f"] if a.f else []))
    elif a.cmd == "service":
        if a.action == "install":
            service_install()
        else:
            systemctl("disable", "--now", UNIT, check=False)
            UNIT_FILE.unlink(missing_ok=True)
            systemctl("daemon-reload")
            print(f"removed {UNIT_FILE}")
    elif a.cmd == "backup":
        backup(a.label)
    elif a.cmd == "restore":
        restore(Path(a.dir).expanduser().resolve())
    elif a.cmd == "update":
        update(a)
    elif a.cmd == "rollback":
        rollback(a)
    elif a.cmd == "status":
        status()


if __name__ == "__main__":
    main()
