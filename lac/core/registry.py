"""Action registry: the single place where every management action is defined.

From each Action definition we derive:
  * argument validation (app side AND again inside the root helper)
  * the planned command preview (GUI "will run")
  * the privileged helper's allow-list (only actions with helper=True)
  * verification commands
  * risk level / high-impact guards
  * educational CLI equivalents (for internal-API actions)
  * Command Guide entries
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from . import validators as V
from .models import MASK, ExecResult, join_argv


def T(en: str, ko: str) -> dict:
    """Bilingual text."""
    return {"en": en, "ko": ko}


def tr(text: dict | str | None, lang: str) -> str:
    if text is None:
        return ""
    if isinstance(text, str):
        return text
    return text.get(lang) or text.get("en", "")


@dataclass
class Context:
    executor: Any
    app_user: str = ""
    lang: str = "en"
    in_helper: bool = False
    state_dir: str = ""


@dataclass
class Param:
    name: str
    kind: str = "str"            # str int bool list secret choice path
    required: bool = False
    default: Any = None
    validate: Callable[[Any, Context], Any] | None = None
    choices: list | None = None
    label: dict | None = None
    help: dict | None = None

    @property
    def secret(self) -> bool:
        return self.kind == "secret"

    def to_schema(self, lang: str) -> dict:
        return {"name": self.name, "kind": self.kind, "required": self.required,
                "default": self.default, "choices": self.choices,
                "label": tr(self.label, lang) or self.name, "help": tr(self.help, lang)}


@dataclass
class Step:
    """One unit of planned work: a process (argv) or an internal API call."""
    argv: list[str] | None = None
    stdin: str | None = None
    stdin_display: str | None = None        # masked, shown to users
    api: Callable[[], str] | None = None    # internal API: returns output text, raises on failure
    api_label: str = ""                     # e.g. "pyzipper.AESZipFile(write, AES-256)"
    note: dict | None = None
    ok_codes: tuple = (0,)
    continue_on_fail: bool = False
    timeout: float = 120
    env: dict | None = None
    cwd: str | None = None

    @property
    def display(self) -> str:
        if self.argv:
            s = join_argv(self.argv)
            if self.cwd:
                s = f"cd {join_argv([self.cwd])} && {s}"
            if self.stdin_display:
                s += f"   # stdin: {self.stdin_display}"
            return s
        return f"[internal API] {self.api_label}"

    def preview(self, lang: str) -> dict:
        return {"kind": "exec" if self.argv else "api", "display": self.display,
                "command": join_argv(self.argv) if self.argv else None,
                "stdin": self.stdin_display, "note": tr(self.note, lang)}


@dataclass
class Check:
    """Verification after the change."""
    description: dict | str
    argv: list[str] | None = None
    expect: Callable[[ExecResult], bool] | None = None   # default: returncode == 0
    api: Callable[[], tuple[bool, str]] | None = None
    api_label: str = ""
    privileged: bool = False                             # run inside the helper
    retries: int = 0                                     # re-run argv until it passes (state settling)
    cwd: str | None = None

    @property
    def display(self) -> str:
        if not self.argv:
            return f"[internal API] {self.api_label}"
        return (f"cd {join_argv([self.cwd])} && " if self.cwd else "") + join_argv(self.argv)


@dataclass
class Guard:
    """High-impact warning. level: warn | confirm | retype | deny"""
    level: str
    message: dict
    retype: str | None = None

    def to_dict(self, lang: str) -> dict:
        return {"level": self.level, "message": tr(self.message, lang), "retype": self.retype}


@dataclass
class Action:
    id: str
    area: str
    title: dict
    params: list[Param]
    plan: Callable[[dict, Context], list[Step]]
    verify: Callable[[dict, Context], list[Check]] | None = None
    guards: Callable[[dict, Context], list[Guard]] | None = None
    precheck: Callable[[dict, Context], str | dict | None] | None = None   # -> "no change" message
    cli: Callable[[dict], list[str]] | None = None     # educational equivalents (not executed)
    risk: str = "low"                                  # read low medium high critical
    privileged: bool | Callable[[dict, Context], bool] = False
    helper: bool | None = None                          # allowed through the root helper
    commands: list[str] = field(default_factory=list)   # command names (for Command Guide)
    summary: dict | None = None
    result: Callable[[dict, Context, list[ExecResult]], dict] | None = None   # extra data for the UI
    readonly: bool = False
    # Network/firewall: computed BEFORE the change, returns (action_id, args) that restores the old state.
    rollback: Callable[[dict, Context], tuple[str, dict] | None] | None = None
    # Phase 4: plan for a registered remote server (Ansible module steps via remote.ansible_step). None = local only.
    remote: Callable[[dict, Context], list[Step]] | None = None
    # steps that put things back when a step of the plan failed (built before the change; same path: local/helper/Ansible)
    undo: Callable[[dict, Context], list[Step]] | None = None

    def __post_init__(self):
        if self.helper is None:
            self.helper = bool(self.privileged)

    def all_guards(self, args: dict, ctx: Context) -> list[Guard]:
        from . import policy      # policy imports this module
        return policy.symlink_guards(self, args, ctx) + (self.guards(args, ctx) if self.guards else [])

    def needs_privilege(self, args: dict, ctx: Context) -> bool:
        if callable(self.privileged):
            return bool(self.privileged(args, ctx))
        return bool(self.privileged)

    def validate(self, raw: dict, ctx: Context) -> dict:
        if not isinstance(raw, dict):
            raise V.ValidationError("args", "must be an object")
        known = {p.name for p in self.params}
        extra = set(raw) - known
        if extra:
            raise V.ValidationError(sorted(extra)[0], "unknown argument")
        out: dict[str, Any] = {}
        for p in self.params:
            v = raw.get(p.name, None)
            if v is None or v == "" or v == []:
                if p.required:
                    raise V.ValidationError(p.name, "required")
                out[p.name] = p.default
                continue
            if p.kind == "int":
                v = V.int_range(v, -2**31, 2**31, p.name)
            elif p.kind == "bool":
                if not isinstance(v, bool):
                    raise V.ValidationError(p.name, "must be true/false")
            elif p.kind == "list":
                if not isinstance(v, list) or not all(isinstance(x, (str, int)) for x in v):
                    raise V.ValidationError(p.name, "must be a list")
                v = [str(x) for x in v]
            elif p.kind == "choice":
                v = V.choice(v, p.choices or [], p.name)
            elif p.kind in ("str", "secret", "path"):
                if not isinstance(v, str):
                    raise V.ValidationError(p.name, "must be a string")
                if p.kind == "path":
                    v = V.abs_path(v, p.name)
                if p.kind == "secret" and ("\n" in v or "\x00" in v or len(v) > 1024):
                    raise V.ValidationError(p.name, "invalid characters")
            if p.validate:
                v = p.validate(v, ctx)
            out[p.name] = v
        return out

    def masked(self, args: dict) -> dict:
        res = {}
        for p in self.params:
            if p.name in args:
                res[p.name] = MASK if (p.secret and args[p.name]) else args[p.name]
        return res

    def secrets(self, args: dict) -> list[str]:
        return [args[p.name] for p in self.params if p.secret and args.get(p.name)]

    def describe(self, lang: str) -> dict:
        return {"id": self.id, "area": self.area, "title": tr(self.title, lang),
                "summary": tr(self.summary, lang), "risk": self.risk,
                "privileged": self.privileged if isinstance(self.privileged, bool) else "auto",
                "helper": self.helper, "commands": self.commands, "readonly": self.readonly, "remote": self.remote is not None,
                "params": [p.to_schema(lang) for p in self.params]}


REGISTRY: dict[str, Action] = {}


def register(action: Action) -> Action:
    if action.id in REGISTRY:
        raise RuntimeError(f"duplicate action id {action.id}")
    REGISTRY[action.id] = action
    return action


def get(action_id: str) -> Action:
    try:
        return REGISTRY[action_id]
    except KeyError:
        raise V.ValidationError("action", f"unknown action {action_id}")


def load_all() -> dict[str, Action]:
    from . import actions  # noqa: F401  (registers everything)
    return REGISTRY
