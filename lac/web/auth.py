"""App authentication: one LAC admin account (scrypt hash), server-side sessions, CSRF tokens,
login throttling, and short-lived one-time tickets for the web terminal (re-authentication)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS admin (username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, username TEXT, csrf TEXT, created REAL,
                                     last_seen REAL, expires REAL, ip TEXT, ua TEXT);
"""
MAX_FAILS = 5
FAIL_WINDOW = 900
LOCK_SECONDS = 300


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 2 ** 15, 8, 1
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        cand = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                              maxmem=64 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(cand, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def password_problem(pw: str) -> str | None:
    if len(pw) < 8:
        return "min_length"
    if len(pw) > 256:
        return "max_length"
    return None


class AuthStore:
    def __init__(self, db_path: Path, session_hours: int = 12):
        self.db_path = Path(db_path)
        self.session_seconds = session_hours * 3600
        self.idle_seconds = 2 * 3600
        self._fails: dict[str, list[float]] = {}
        self._locked: dict[str, float] = {}
        self._tickets: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)
        try:
            self.db_path.chmod(0o600)
        except OSError:
            pass

    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # ---------------------------------------------------------------- admin account
    def setup_required(self) -> bool:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM admin").fetchone()[0] == 0

    def create_admin(self, username: str, password: str) -> bool:
        with self._conn() as c:
            cursor = c.execute("INSERT INTO admin SELECT ?, ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM admin)",
                               (username, hash_password(password), time.time(), time.time()))
            return cursor.rowcount == 1

    def reset_admin(self, username: str, password: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM admin")
            c.execute("DELETE FROM sessions")
            c.execute("INSERT INTO admin VALUES (?, ?, ?, ?)",
                      (username, hash_password(password), time.time(), time.time()))

    def set_password(self, username: str, password: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE admin SET pw_hash = ?, updated = ? WHERE username = ?", (hash_password(password), time.time(), username))
            c.execute("DELETE FROM sessions WHERE username = ?", (username,))

    def check_password(self, username: str, password: str) -> bool:
        with self._conn() as c:
            row = c.execute("SELECT pw_hash FROM admin WHERE username = ?", (username,)).fetchone()
        if not row:
            verify_password(password, hash_password("dummy-timing"))   # similar timing for unknown users
            return False
        return verify_password(password, row["pw_hash"])

    # ---------------------------------------------------------------- throttling
    def locked_for(self, key: str) -> int:
        until = self._locked.get(key, 0)
        return max(0, int(until - time.time()))

    def register_failure(self, key: str) -> int:
        now = time.time()
        with self._lock:
            fails = [t for t in self._fails.get(key, []) if now - t < FAIL_WINDOW] + [now]
            self._fails[key] = fails
            if len(fails) >= MAX_FAILS:
                self._locked[key] = now + LOCK_SECONDS
                self._fails[key] = []
                return LOCK_SECONDS
        return 0

    def clear_failures(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
            self._locked.pop(key, None)

    # ---------------------------------------------------------------- sessions
    def create_session(self, username: str, ip: str, ua: str) -> tuple[str, str]:
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        now = time.time()
        with self._conn() as c:
            c.execute("DELETE FROM sessions WHERE expires < ?", (now,))
            c.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)",
                      (_h(token), username, csrf, now, now, now + self.session_seconds, ip, ua[:200]))
        return token, csrf

    def get_session(self, token: str | None) -> dict | None:
        if not token:
            return None
        now = time.time()
        with self._conn() as c:
            row = c.execute("SELECT * FROM sessions WHERE token_hash = ?", (_h(token),)).fetchone()
            if not row:
                return None
            if row["expires"] < now or now - row["last_seen"] > self.idle_seconds:
                c.execute("DELETE FROM sessions WHERE token_hash = ?", (_h(token),))
                return None
            if now - row["last_seen"] > 30:
                c.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, _h(token)))
        return dict(row)

    def delete_session(self, token: str | None) -> None:
        if token:
            with self._conn() as c:
                c.execute("DELETE FROM sessions WHERE token_hash = ?", (_h(token),))

    # ---------------------------------------------------------------- terminal tickets
    def issue_ticket(self, session_token: str) -> str:
        t = secrets.token_urlsafe(24)
        with self._lock:
            now = time.time()
            self._tickets = {k: v for k, v in self._tickets.items() if v[1] > now}
            self._tickets[t] = (_h(session_token), now + 60)
        return t

    def redeem_ticket(self, ticket: str, session_token: str) -> bool:
        with self._lock:
            v = self._tickets.pop(ticket, None)
        return bool(v and v[1] > time.time() and hmac.compare_digest(v[0], _h(session_token)))
