"""Audit log (SQLite). Stores masked arguments, real commands, outputs, checks. Never secrets."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from .models import ActionResult

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  actor TEXT, source TEXT, target TEXT, action TEXT, area TEXT, title TEXT,
  args TEXT, status TEXT, privileged INTEGER, verified INTEGER,
  duration_ms INTEGER, message TEXT, steps TEXT, checks TEXT, cli TEXT
);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
"""


class AuditLog:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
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

    def record(self, res: ActionResult, area: str, actor: str, source: str, secrets: list[str]) -> int:
        d = res.to_dict()
        row = {
            "ts": time.time(), "actor": actor, "source": source, "target": res.target,
            "action": res.action, "area": area, "title": res.title,
            "args": json.dumps(d["args"], ensure_ascii=False), "status": res.status,
            "privileged": int(res.privileged),
            "verified": None if res.verified is None else int(res.verified),
            "duration_ms": res.duration_ms, "message": res.message,
            "steps": json.dumps(d["steps"], ensure_ascii=False),
            "checks": json.dumps(d["checks"], ensure_ascii=False),
            "cli": json.dumps(d["cli_equivalent"], ensure_ascii=False),
        }
        # Defence in depth: scrub any secret value that might have slipped into output.
        for k in ("args", "steps", "checks", "message", "cli"):
            for s in secrets:
                if s and len(s) >= 3 and row[k]:
                    row[k] = row[k].replace(s, "********")
        with _lock, self._conn() as c:
            cur = c.execute(f"INSERT INTO audit ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
            return cur.lastrowid

    def query(self, limit: int = 200, offset: int = 0, area: str | None = None, status: str | None = None,
              q: str | None = None, since: float | None = None) -> list[dict]:
        sql, params = "SELECT * FROM audit WHERE 1=1", []
        if area:
            sql += " AND area = ?"
            params.append(area)
        if status:
            sql += " AND status = ?"
            params.append(status)
        if since:
            sql += " AND ts >= ?"
            params.append(since)
        if q:
            sql += " AND (title LIKE ? OR action LIKE ? OR args LIKE ? OR steps LIKE ?)"
            params += [f"%{q}%"] * 4
        sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        with self._conn() as c:
            rows = c.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("args", "steps", "checks", "cli"):
                d[k] = json.loads(d[k]) if d[k] else ([] if k != "args" else {})
            out.append(d)
        return out

    def get(self, audit_id: int) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM audit WHERE id = ?", (audit_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("args", "steps", "checks", "cli"):
            d[k] = json.loads(d[k]) if d[k] else []
        return d

    def stats(self) -> dict:
        with self._conn() as c:
            rows = c.execute("SELECT status, COUNT(*) n FROM audit GROUP BY status").fetchall()
            total = c.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
        return {"total": total, "by_status": {r["status"]: r["n"] for r in rows}}
