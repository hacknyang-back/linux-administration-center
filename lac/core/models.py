"""Common result model shared by Web GUI, TUI, helper and audit."""
from __future__ import annotations

import shlex
from dataclasses import asdict, dataclass, field
from typing import Any

STATUSES = ("success", "failed", "no_change", "permission_required", "unsupported",
            "confirmation_required", "invalid")

MASK = "********"


def join_argv(argv: list[str]) -> str:
    return shlex.join(argv)


@dataclass
class ExecResult:
    """One real execution (a process, or an internal API call)."""
    kind: str                      # "exec" | "api" | "helper"
    display: str                   # human readable command (never contains secrets)
    argv: list[str] = field(default_factory=list)
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    privileged: bool = False
    stdin_display: str | None = None   # masked description of stdin, if any
    api: str | None = None             # e.g. "pyzipper.AESZipFile" for kind == "api"

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        d["stdout"] = _trim(self.stdout)
        d["stderr"] = _trim(self.stderr)
        return d


@dataclass
class CheckResult:
    """A verification: command + expectation + outcome."""
    description: str
    display: str
    passed: bool
    output: str = ""
    returncode: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["output"] = _trim(self.output, 4000)
        return d


@dataclass
class ActionResult:
    action: str
    status: str
    target: str = "local"
    title: str = ""
    args: dict[str, Any] = field(default_factory=dict)       # masked
    steps: list[ExecResult] = field(default_factory=list)    # what really ran
    planned: list[dict] = field(default_factory=list)        # preview of what would run
    checks: list[CheckResult] = field(default_factory=list)
    cli_equivalent: list[str] = field(default_factory=list)  # educational only (not executed)
    guards: list[dict] = field(default_factory=list)
    message: str = ""
    duration_ms: int = 0
    privileged: bool = False
    data: dict[str, Any] = field(default_factory=dict)
    audit_id: int | None = None

    @property
    def verified(self) -> bool | None:
        if not self.checks:
            return None
        return all(c.passed for c in self.checks)

    def to_dict(self) -> dict:
        return {
            "action": self.action, "status": self.status, "target": self.target,
            "title": self.title, "args": self.args, "message": self.message,
            "steps": [s.to_dict() for s in self.steps], "planned": self.planned,
            "checks": [c.to_dict() for c in self.checks], "verified": self.verified,
            "cli_equivalent": self.cli_equivalent, "guards": self.guards,
            "duration_ms": self.duration_ms, "privileged": self.privileged,
            "data": self.data, "audit_id": self.audit_id,
        }


def _trim(s: str, limit: int = 20000) -> str:
    if s and len(s) > limit:
        return s[:limit] + f"\n… ({len(s) - limit} more characters truncated)"
    return s
