"""Auto-rollback for network/firewall changes (the 'netplan try' principle).

After a risky change succeeds, the old state (computed BEFORE the change) is armed with
a deadline. If the user does not confirm in time, the restore action runs automatically.
Pending rollbacks are persisted to the state dir, so a server restart still rolls back.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path


class RollbackManager:
    def __init__(self, state_dir: Path):
        self.dir = Path(state_dir) / "rollbacks"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runner = None
        self.timers: dict[str, threading.Timer] = {}
        self.history: list[dict] = []
        self._lock = threading.Lock()

    def attach(self, runner):
        self.runner = runner
        for f in self.dir.glob("*.json"):           # recover after restart
            try:
                item = json.loads(f.read_text())
            except ValueError:
                f.unlink(missing_ok=True)
                continue
            if not item.get("remote"):              # remote rollbacks are timed by systemd on the target itself
                self._schedule(item, max(0.0, item["deadline"] - time.time()))

    def arm(self, spec: tuple[str, dict], seconds: int, title: str, actor: str) -> dict:
        rid = secrets.token_hex(6)
        item = {"id": rid, "action": spec[0], "args": spec[1], "title": title, "actor": actor,
                "created": time.time(), "deadline": time.time() + seconds}
        (self.dir / f"{rid}.json").write_text(json.dumps(item))
        self._schedule(item, seconds)
        return {"id": rid, "deadline": item["deadline"], "seconds": seconds, "restore_action": spec[0]}

    def arm_remote(self, rid: str, server: dict, unit: str, seconds: int, title: str, actor: str, restore: str,
                   armed_at: float | None = None) -> dict:
        """Record a rollback that a systemd timer ON THE TARGET runs (armed before the change, so it works even if the
        change cuts the manager's SSH). Keep = stop the timer there; revert now = start its service there."""
        armed_at = armed_at or time.time()     # the target's timer started when the arm step ran, not now
        item = {"id": rid, "title": title, "actor": actor, "created": armed_at, "deadline": armed_at + seconds,
                "remote": {"id": server["id"], "name": server["name"]}, "unit": unit, "restore": restore}
        (self.dir / f"{rid}.json").write_text(json.dumps(item))
        return {"id": rid, "deadline": item["deadline"], "seconds": seconds, "restore_action": restore,
                "remote": server["name"], "unit": unit}

    def get(self, rid: str) -> dict | None:
        if not re.fullmatch(r"[0-9a-f]{12}", rid or ""):     # ids come from the URL; never build other paths
            return None
        f = self.dir / f"{rid}.json"
        try:
            return json.loads(f.read_text()) if f.exists() else None
        except ValueError:
            return None

    def forget(self, rid: str, status: str) -> None:
        item = self.get(rid)
        if item:
            (self.dir / f"{rid}.json").unlink(missing_ok=True)
            self.history.append({"id": rid, "title": item["title"], "time": time.time(), "status": status,
                                 "audit_id": None, "message": f"{item['remote']['name']}: {item['unit']}"})

    def _schedule(self, item, delay):
        t = threading.Timer(delay, self._fire, args=(item["id"],))
        t.daemon = True
        with self._lock:
            self.timers[item["id"]] = t
        t.start()

    def _fire(self, rid):
        f = self.dir / f"{rid}.json"
        with self._lock:
            self.timers.pop(rid, None)
            if not f.exists():
                return
            item = json.loads(f.read_text())
            f.unlink(missing_ok=True)
        res = self.runner.run(item["action"], item["args"], lang="en", confirm=True,
                              confirm_text=self._retype_value(item), actor=item.get("actor", ""), source="auto-rollback")
        self.history.append({"id": rid, "title": item["title"], "time": time.time(), "status": res.status,
                             "audit_id": res.audit_id, "message": res.message})

    def _retype_value(self, item):
        """Rollback restores a previous state the user already had; satisfy its re-type guard automatically."""
        from . import registry as R
        action = R.get(item["action"])
        ctx = self.runner.ctx()
        try:
            args = action.validate(item["args"], ctx)
            for g in action.all_guards(args, ctx):
                if g.level == "retype":
                    return g.retype
        except Exception:  # noqa: BLE001
            pass
        return None

    def confirm(self, rid: str) -> bool:
        with self._lock:
            t = self.timers.pop(rid, None)
            f = self.dir / f"{rid}.json"
            existed = f.exists()
            f.unlink(missing_ok=True)
        if t:
            t.cancel()
        return existed

    def rollback_now(self, rid: str) -> bool:
        with self._lock:
            t = self.timers.get(rid)
        if not t:
            return False
        t.cancel()
        self._fire(rid)
        return True

    def pending(self) -> list[dict]:
        out = []
        for f in self.dir.glob("*.json"):
            try:
                item = json.loads(f.read_text())
                if item.get("remote") and time.time() > item["deadline"] + 30:
                    self.forget(item["id"], "fired_on_target")   # the target's timer ran the restore
                    continue
                out.append({"id": item["id"], "title": item["title"], "deadline": item["deadline"],
                            "remaining": max(0, int(item["deadline"] - time.time())),
                            "remote": (item.get("remote") or {}).get("name")})
            except ValueError:
                pass
        return out
