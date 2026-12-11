"""Server inventory for central management (Phase 4). Stdlib only.

* Servers live in the `servers` table of lac.db (next to audit), never in the source tree.
* From that table LAC generates, under DATA_DIR:
    ssh/id_ed25519(.pub)     LAC's own SSH key (created on request, never shipped in an image)
    ssh/known_hosts          only host keys the administrator explicitly trusted (no TOFU)
    ansible/inventory.ini    Ansible inventory (groups = roles), usable from a terminal as well
    ansible/ansible.cfg      key, known_hosts, strict host key checking, local tmp/home
* Registering a server does not mean it is reachable or trusted: status comes only from real tests.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from . import validators as V

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS servers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL DEFAULT 22, user TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'GENERAL', note TEXT NOT NULL DEFAULT '',
  host_keys TEXT NOT NULL DEFAULT '',
  created REAL, updated REAL,
  status TEXT NOT NULL DEFAULT 'new', status_detail TEXT NOT NULL DEFAULT '',
  checked_at REAL, last_ok_at REAL,
  become TEXT NOT NULL DEFAULT 'unknown', ansible TEXT NOT NULL DEFAULT 'unknown',
  facts TEXT NOT NULL DEFAULT '', facts_at REAL
);
"""

ROLES = ["WEB", "WAS", "DB", "INFRA", "DEV", "GENERAL"]
RESERVED = {"local", "localhost", "all", "ungrouped"}

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}|[0-9A-Fa-f:]{2,39}")   # DNS name, IPv4 or IPv6; never starts with '-'
_USER = re.compile(r"[a-z_][a-z0-9_.-]{0,31}")
_ROLE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")


def validate_server(d: dict) -> dict:
    if not isinstance(d, dict):
        raise V.ValidationError("server", "must be an object")
    out = {}
    name = str(d.get("name", "")).strip()
    if not _NAME.fullmatch(name) or name.lower() in RESERVED:
        raise V.ValidationError("name", "1-63 letters, digits, . _ - (not local/all/localhost)")
    host = str(d.get("host", "")).strip()
    if not _HOST.fullmatch(host) or ".." in host:
        raise V.ValidationError("host", "hostname or IP address")
    user = str(d.get("user", "")).strip()
    if not _USER.fullmatch(user):
        raise V.ValidationError("user", "Linux account name")
    role = str(d.get("role") or "GENERAL").strip().upper()
    if not _ROLE.fullmatch(role):
        raise V.ValidationError("role", "letters, digits, _ (e.g. WEB, WAS, DB)")
    note = str(d.get("note") or "").strip()
    if len(note) > 200 or any(c in note for c in "\n\r\x00"):
        raise V.ValidationError("note", "one line, max 200 characters")
    out.update(name=name, host=host, user=user, role=role, note=note,
               port=V.int_range(d.get("port") or 22, 1, 65535, "port"))
    return out


def fingerprint(key_b64: str) -> str:
    """OpenSSH SHA256 fingerprint of a base64 public key blob (same as ssh-keygen -lf)."""
    digest = hashlib.sha256(base64.b64decode(key_b64)).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def parse_keyscan(text: str) -> list[dict]:
    keys = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        try:
            keys.append({"type": parts[1], "fingerprint": fingerprint(parts[2]), "line": " ".join(parts[:3])})
        except (ValueError, base64.binascii.Error):
            continue
    return keys


def runtime_dir() -> str:
    """Short private directory for SSH ControlMaster sockets (unix socket paths must be < 108 bytes)."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    d = os.path.join(base, "lac-ssh") if base and os.path.isdir(base) else f"/tmp/lac-ssh-{os.getuid()}"
    os.makedirs(d, mode=0o700, exist_ok=True)
    st = os.lstat(d)
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError(f"{d} must be a private directory owned by this account")
    return d


class Inventory:
    def __init__(self, data_dir: Path, ansible_bin: str | None = None):
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "lac.db"
        self.ssh_dir = self.data_dir / "ssh"
        self.key_path = self.ssh_dir / "id_ed25519"
        self.known_hosts = self.ssh_dir / "known_hosts"
        self.ansible_dir = self.data_dir / "ansible"
        self.inventory_file = self.ansible_dir / "inventory.ini"
        self.ansible_cfg = self.ansible_dir / "ansible.cfg"
        self.ansible_bin = ansible_bin if ansible_bin and os.access(ansible_bin, os.X_OK) else None
        self.cm_dir = runtime_dir()
        for d in (self.ssh_dir, self.ansible_dir, self.ansible_dir / "tmp", self.ansible_dir / "home"):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self._conn() as c:
            c.executescript(SCHEMA)
        self.write_files()

    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # ------------------------------------------------------------------ rows
    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["facts"] = json.loads(d["facts"]) if d["facts"] else None
        d["host_key_fps"] = [k["fingerprint"] + " (" + k["type"] + ")" for k in parse_keyscan(d["host_keys"])]
        return d

    def list(self) -> list[dict]:
        with self._conn() as c:
            return [self._row(r) for r in c.execute("SELECT * FROM servers ORDER BY role, name")]

    def get(self, sid) -> dict | None:
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            return None
        with self._conn() as c:
            r = c.execute("SELECT * FROM servers WHERE id = ?", (sid,)).fetchone()
        return self._row(r) if r else None

    def add(self, raw: dict) -> dict:
        d = validate_server(raw)
        now = time.time()
        with _lock, self._conn() as c:
            try:
                cur = c.execute("INSERT INTO servers (name, host, port, user, role, note, created, updated) VALUES (?,?,?,?,?,?,?,?)",
                                (d["name"], d["host"], d["port"], d["user"], d["role"], d["note"], now, now))
            except sqlite3.IntegrityError:
                raise V.ValidationError("name", "a server with this name already exists")
            sid = cur.lastrowid
        self.write_files()
        return self.get(sid)

    def update(self, sid, raw: dict) -> dict:
        old = self.get(sid)
        if not old:
            raise KeyError(sid)
        d = validate_server(raw)
        moved = (d["host"], d["port"]) != (old["host"], old["port"])
        with _lock, self._conn() as c:
            try:
                c.execute("UPDATE servers SET name=?, host=?, port=?, user=?, role=?, note=?, updated=? WHERE id=?",
                          (d["name"], d["host"], d["port"], d["user"], d["role"], d["note"], time.time(), old["id"]))
            except sqlite3.IntegrityError:
                raise V.ValidationError("name", "a server with this name already exists")
            if moved or d["user"] != old["user"]:
                # a different address means a different machine until proven otherwise: trust and status start over
                c.execute("UPDATE servers SET status='new', status_detail='', become='unknown', ansible='unknown'"
                          + (", host_keys=''" if moved else "") + " WHERE id=?", (old["id"],))
        self.write_files()
        return self.get(sid)

    def delete(self, sid) -> dict | None:
        old = self.get(sid)
        if old:
            with _lock, self._conn() as c:
                c.execute("DELETE FROM servers WHERE id = ?", (old["id"],))
            self.write_files()
        return old

    def set_host_keys(self, sid, lines: list[str]) -> None:
        with _lock, self._conn() as c:
            c.execute("UPDATE servers SET host_keys=?, status=CASE WHEN status IN ('host_key_unknown','host_key_changed') "
                      "THEN 'new' ELSE status END, updated=? WHERE id=?", ("\n".join(lines), time.time(), int(sid)))
        self.write_files()

    def record_check(self, sid, status: str, detail: str, become: str, ansible: str, facts: dict | None) -> None:
        now = time.time()
        with _lock, self._conn() as c:
            c.execute("UPDATE servers SET status=?, status_detail=?, checked_at=?, become=?, ansible=? WHERE id=?",
                      (status, detail[-500:], now, become, ansible, int(sid)))
            if status == "ok":
                c.execute("UPDATE servers SET last_ok_at=? WHERE id=?", (now, int(sid)))
            if facts:
                c.execute("UPDATE servers SET facts=?, facts_at=? WHERE id=?", (json.dumps(facts), now, int(sid)))

    # ------------------------------------------------------------------ generated files
    def ssh_options(self) -> list[str]:
        """Options for every LAC ssh call: our key only, our known_hosts only, never prompt, never auto-trust."""
        return ["-F", "/dev/null", "-i", str(self.key_path), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={self.known_hosts}",
                "-o", "GlobalKnownHostsFile=/dev/null", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15",
                "-o", "ControlMaster=auto", "-o", f"ControlPath={self.cm_dir}/%C", "-o", "ControlPersist=60"]

    def public_key(self) -> str | None:
        p = self.key_path.with_suffix(".pub")
        return p.read_text().strip() if p.is_file() else None

    def write_files(self) -> None:
        servers = self.list()
        _atomic(self.known_hosts, "".join(s["host_keys"].strip() + "\n" for s in servers if s["host_keys"].strip()))
        groups: dict[str, list[str]] = {}
        for s in servers:
            groups.setdefault(s["role"].lower(), []).append(
                f"{s['name']} ansible_host={s['host']} ansible_port={s['port']} ansible_user={s['user']}")
        inv = "# Generated by LAC from its server inventory (Servers page). Manual edits are overwritten.\n"
        inv += "".join(f"\n[{g}]\n" + "\n".join(lines) + "\n" for g, lines in sorted(groups.items()))
        _atomic(self.inventory_file, inv)
        # same trust rules as ssh_options(); Ansible passes the key itself and manages its own ControlPath
        ssh_args = (f"-F /dev/null -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes "
                    f"-o UserKnownHostsFile={self.known_hosts} -o GlobalKnownHostsFile=/dev/null "
                    f"-o ControlMaster=auto -o ControlPersist=60s")
        _atomic(self.ansible_cfg, f"""# Generated by LAC. Use: ANSIBLE_CONFIG={self.ansible_cfg} ansible <server> -m ansible.builtin.ping
[defaults]
inventory = {self.inventory_file}
private_key_file = {self.key_path}
host_key_checking = True
interpreter_python = auto_silent
retry_files_enabled = False
nocolor = True
timeout = 10
home = {self.ansible_dir / 'home'}
local_tmp = {self.ansible_dir / 'tmp'}

[ssh_connection]
ssh_args = {ssh_args}
control_path_dir = {self.cm_dir}/ans
""")


def _atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
