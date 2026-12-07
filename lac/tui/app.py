"""Textual TUI for LAC. Reuses the same core as the web app: queries, action registry, Runner
(preview → guards → execute → verify → audit) and the privileged helper. Runs as the invoking account."""
from __future__ import annotations

import getpass
import os

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, Checkbox, DataTable, Footer, Header, Input, Label, Static, TabbedContent,
                             TabPane)

from ..config import settings as get_settings
from ..core import registry as R
from ..core.audit import AuditLog
from ..core.executor import LocalExecutor
from ..core.models import join_argv
from ..core.queries import accounts as QA
from ..core.queries import ops as QO
from ..core.queries import system as QS
from ..core.runner import Runner

LANG = "ko" if os.environ.get("LANG", "").startswith("ko") else "en"


def L(en: str, ko: str) -> str:
    return ko if LANG == "ko" else en


class ActionScreen(ModalScreen):
    """Form → live command preview → guards → run → result (steps, exit codes, verification)."""
    CSS = """
    ActionScreen { align: center middle; }
    #box { width: 110; max-height: 90%; border: round $accent; background: $surface; padding: 1 2; }
    .cmd { color: $success; } .api { color: $warning; } .bad { color: $error; } .muted { color: $text-muted; }
    Input { margin-bottom: 1; }
    #buttons { height: 3; align-horizontal: right; }
    """
    BINDINGS = [Binding("escape", "dismiss_none", L("Close", "닫기"))]

    def __init__(self, runner: Runner, action_id: str, fields: list[tuple[str, str, str]], fixed: dict | None = None,
                 title: str | None = None):
        super().__init__()
        self.runner, self.action_id, self.fields, self.fixed = runner, action_id, fields, fixed or {}
        self.action_def = R.get(action_id)
        self.title_text = title or R.tr(self.action_def.title, LANG)
        self.guards: list[dict] = []

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="box"):
            yield Label(f"[b]{self.title_text}[/b]  [dim]{self.action_id}[/dim]")
            for name, label, kind in self.fields:
                if kind == "bool":
                    yield Checkbox(label, id=f"f_{name}")
                else:
                    yield Label(label)
                    yield Input(id=f"f_{name}", password=kind == "secret")
            yield Static(id="preview")
            yield Static(id="guards")
            yield Input(id="retype", placeholder=L("type the name to confirm", "확인을 위해 이름 입력"))
            yield Checkbox(L("I understand the impact", "영향을 이해했습니다"), id="confirm")
            yield Static(id="result")
            with Horizontal(id="buttons"):
                yield Button(L("Cancel", "취소"), id="cancel")
                yield Button(L("Run", "실행"), id="run", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#retype").display = False
        self.query_one("#confirm").display = False
        self.refresh_preview()

    def args(self) -> dict:
        a = dict(self.fixed)
        for name, _, kind in self.fields:
            w = self.query_one(f"#f_{name}")
            v = w.value
            if kind == "list":
                v = [x.strip() for x in v.split(",") if x.strip()]
            elif kind == "int":
                v = int(v) if str(v).strip().isdigit() else None
            if v not in ("", None, []) or kind == "bool":
                a[name] = v
        return a

    @on(Input.Changed)
    @on(Checkbox.Changed)
    def _changed(self, event) -> None:
        if event.control.id not in ("retype", "confirm"):
            self.refresh_preview()

    def refresh_preview(self) -> None:
        p = self.runner.preview(self.action_id, self.args(), LANG)
        lines = []
        if not p.get("ok"):
            lines.append(f"[red]{p.get('field', '')}: {p.get('error', '')}[/red]")
        else:
            lines.append(f"[b]{L('Will run', '실행 예정')}[/b] " + (L("(root via LAC helper)", "(LAC 헬퍼로 root 실행)") if p.get("privileged") else ""))
            for s in p.get("planned", []):
                prompt = "API" if s.get("kind") == "api" else ("#" if p.get("privileged") else "$")
                lines.append(f"  [{'yellow' if prompt == 'API' else 'green'}]{prompt} {s['display']}[/]" + (f"  [dim](stdin: {s['stdin']})[/dim]" if s.get("stdin") else ""))
            if p.get("checks"):
                lines.append(f"[b]{L('Will verify with', '검증 명령')}[/b]")
                lines += [f"  [dim]{c['display']}[/dim]" for c in p["checks"]]
            if p.get("cli_equivalent"):
                lines.append(f"[b]{L('Educational CLI equivalent (not executed)', '교육용 CLI 대응 (실행되지 않음)')}[/b]")
                lines += [f"  [dim]$ {c}[/dim]" for c in p["cli_equivalent"]]
        self.query_one("#preview", Static).update("\n".join(lines))
        self.guards = p.get("guards", []) if p.get("ok") else []
        g_lines = [f"[{'red' if g['level'] in ('deny', 'retype') else 'yellow'}]⚠ {g['level']}: {g['message']}[/]" for g in self.guards]
        self.query_one("#guards", Static).update("\n".join(g_lines))
        retype = next((g for g in self.guards if g["level"] == "retype"), None)
        self.query_one("#retype").display = bool(retype)
        if retype:
            self.query_one("#retype", Input).placeholder = retype.get("retype") or ""
        self.query_one("#confirm").display = any(g["level"] == "confirm" for g in self.guards)
        self.query_one("#run", Button).disabled = not p.get("ok") or any(g["level"] == "deny" for g in self.guards)

    @on(Button.Pressed, "#cancel")
    def action_dismiss_none(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#run")
    def _run(self) -> None:
        self.query_one("#run", Button).disabled = True
        self.execute()

    @work(thread=True)
    def execute(self) -> None:
        needs = any(g["level"] in ("confirm", "retype") for g in self.guards)
        confirm = needs and (self.query_one("#confirm", Checkbox).value or self.query_one("#retype").display)
        res = self.runner.run(self.action_id, self.args(), LANG, confirm=confirm,
                              confirm_text=self.query_one("#retype", Input).value.strip() or None,
                              actor=f"tui:{getpass.getuser()}", source="tui")
        self.app.call_from_thread(self.show_result, res)

    def show_result(self, res) -> None:
        color = {"success": "green", "no_change": "cyan"}.get(res.status, "red")
        out = [f"[b {color}]{res.status.upper()}[/]  {res.message or ''}  [dim]{res.duration_ms} ms"
               + (f" · audit #{res.audit_id}" if res.audit_id else "") + "[/dim]"]
        if res.steps:
            out.append(f"[b]{L('Actually executed', '실제 실행됨')}[/b]")
            for s in res.steps:
                tag = L("internal API", "내부 API") if s.kind == "api" else f"exit {s.returncode}"
                out.append(f"  [{'green' if s.ok else 'red'}]{tag}[/] {'#' if s.privileged else '$'} {s.display}")
                body = (s.stdout or s.stderr or "").strip()
                if body:
                    out += [f"    [dim]{line}[/dim]" for line in body.splitlines()[:12]]
        if res.checks:
            out.append(f"[b]{L('Verification', '검증 결과')}[/b]")
            out += [f"  [{'green' if c.passed else 'red'}]{'✔' if c.passed else '✘'}[/] {c.description}  [dim]{c.display}[/dim]" for c in res.checks]
        self.query_one("#result", Static).update("\n".join(out))
        self.query_one("#cancel", Button).label = L("Close", "닫기")


class LacTUI(App):
    TITLE = "Linux Administration Center"
    CSS = """
    DataTable { height: 1fr; }
    #dash { padding: 1 2; }
    .bar { height: 3; padding: 0 1; }
    .bar Button { margin-right: 1; min-width: 12; }
    """
    BINDINGS = [Binding("q", "quit", L("Quit", "종료")), Binding("r", "reload", L("Reload", "새로고침"))]

    def __init__(self):
        super().__init__()
        s = get_settings()
        self.ex = LocalExecutor(s.helper_path)
        self.runner = Runner(self.ex, AuditLog(s.db_path), s.app_user, str(s.state_dir), None)
        self.sampler = QS.Sampler(self.ex)
        R.load_all()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with TabbedContent():
            with TabPane(L("Dashboard", "대시보드"), id="t_dash"):
                yield Static(id="dash")
            with TabPane(L("Users", "사용자"), id="t_users"):
                with Horizontal(classes="bar"):
                    yield Button(L("Create user", "사용자 생성"), id="b_user_create", variant="primary")
                    yield Button(L("Add to group", "그룹에 추가"), id="b_user_addgrp")
                    yield Button(L("Lock", "잠금"), id="b_user_lock")
                    yield Button(L("Delete", "삭제"), id="b_user_delete", variant="error")
                yield DataTable(id="users", cursor_type="row")
            with TabPane(L("Groups", "그룹"), id="t_groups"):
                with Horizontal(classes="bar"):
                    yield Button(L("Create group", "그룹 생성"), id="b_group_create", variant="primary")
                    yield Button(L("Remove member", "멤버 제거"), id="b_group_rm")
                    yield Button(L("Delete", "삭제"), id="b_group_delete", variant="error")
                yield DataTable(id="groups", cursor_type="row")
            with TabPane(L("Services", "서비스"), id="t_services"):
                with Horizontal(classes="bar"):
                    for verb in ("start", "stop", "restart", "enable", "disable"):
                        yield Button(verb, id=f"b_svc_{verb}")
                yield DataTable(id="services", cursor_type="row")
            with TabPane(L("Processes", "프로세스"), id="t_procs"):
                yield DataTable(id="procs", cursor_type="row")
            with TabPane(L("Audit", "감사"), id="t_audit"):
                yield DataTable(id="audit", cursor_type="row")
        yield Footer()

    def on_mount(self) -> None:
        self.sampler.start()
        self.action_reload()
        self.set_interval(2, self.update_dash)

    def on_unmount(self) -> None:
        self.sampler.stop()

    # ------------------------------------------------------------------ data
    def update_dash(self) -> None:
        d = QS.dashboard(self.ex, self.sampler)
        last = (d.get("history") or [{}])[-1]
        hs = self.runner.helper_status() if not hasattr(self, "_hs") else self._hs
        self._hs = hs
        i = d["info"]

        def bar(p):
            p = max(0.0, min(100.0, float(p or 0)))
            n = int(p / 5)
            return f"[{'red' if p > 85 else 'green'}]{'█' * n}[/][dim]{'░' * (20 - n)}[/dim] {p:5.1f}%"
        lines = [f"[b]{i['hostname']}[/b]  {i['os']}  ·  {i['kernel']}  ·  {i['cores']} cores  ·  up {int(d['uptime'] // 3600)} h",
                 "", f"CPU     {bar(last.get('cpu'))}", f"Memory  {bar(last.get('mem'))}", f"Swap    {bar(last.get('swap'))}",
                 f"Load    {' '.join(f'{x:.2f}' for x in d['load'])}", "", "[b]Filesystems[/b]"]
        lines += [f"  {x['target'][:28]:<28} {bar(x['percent'])}" for x in d["disks"]]
        lines += ["", "[b]Services[/b]"] + [f"  {'[green]●[/]' if s['active'] == 'active' else '[red]●[/]'} {s['unit']:<28} {s['active']}" for s in d["services"]]
        lines += ["", f"[b]Helper[/b]  {'[green]ready[/]' if hs.get('usable') else '[yellow]not installed — sudo bash scripts/setup-privileged.sh[/]'}"]
        self.query_one("#dash", Static).update("\n".join(lines))

    def _fill(self, table_id: str, cols: list[str], rows: list[list], keys: list[str]) -> None:
        t = self.query_one(f"#{table_id}", DataTable)
        t.clear(columns=True)
        t.add_columns(*cols)
        for r, k in zip(rows, keys):
            t.add_row(*[str(x) for x in r], key=k)

    def action_reload(self) -> None:
        self.update_dash()
        us = QA.list_users(self.ex)["users"]
        self._fill("users", ["user", "UID", "primary", "groups", "home", "shell"],
                   [[u["name"], u["uid"], u["primary_group"], ",".join(u["groups"]), u["home"], u["shell"]] for u in us], [u["name"] for u in us])
        gs = QA.list_groups(self.ex)["groups"]
        self._fill("groups", ["group", "GID", L("primary members", "기본 멤버"), L("supplementary", "보조 멤버")],
                   [[g["name"], g["gid"], ",".join(g["primary_members"]), ",".join(g["members"])] for g in gs], [g["name"] for g in gs])
        sv = QO.services(self.ex)
        self._fill("services", ["unit", "active", "sub", "boot", "description"],
                   [[s["unit"], s["active"], s["sub"], s["enabled"], s["description"]] for s in sv], [s["unit"] for s in sv])
        ps = sorted(QO.processes(self.ex), key=lambda p: -p["cpu"])[:300]
        self._fill("procs", ["PID", "user", "CPU%", "MEM%", "command"], [[p["pid"], p["user"], p["cpu"], p["mem"], p["args"][:90]] for p in ps],
                   [str(p["pid"]) for p in ps])
        au = self.runner.audit.query(200)
        self._fill("audit", ["#", "time", "action", "target", "status", "actor"],
                   [[a["id"], __import__("time").strftime("%m-%d %H:%M:%S", __import__("time").localtime(a["ts"])), a["action"], a["target"], a["status"], a["actor"]] for a in au],
                   [str(a["id"]) for a in au])

    def _selected(self, table_id: str) -> str | None:
        t = self.query_one(f"#{table_id}", DataTable)
        if not t.row_count:
            return None
        return t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value

    def _open(self, action_id, fields, fixed=None, title=None):
        self.push_screen(ActionScreen(self.runner, action_id, fields, fixed, title), lambda _: self.action_reload())

    # ------------------------------------------------------------------ buttons
    @on(Button.Pressed)
    def _buttons(self, e: Button.Pressed) -> None:
        bid = e.button.id or ""
        user, group, unit = self._selected("users"), self._selected("groups"), self._selected("services")
        if bid == "b_user_create":
            self._open("user.create", [("username", L("Username", "사용자 이름"), "str"), ("comment", L("Full name", "이름"), "str"),
                                       ("groups", L("Groups (comma separated)", "그룹 (쉼표 구분)"), "list"),
                                       ("password", L("Password (stdin to chpasswd)", "비밀번호 (chpasswd stdin)"), "secret"),
                                       ("create_home", L("Create home", "홈 생성"), "bool")])
        elif bid == "b_user_addgrp" and user:
            self._open("group.add_member", [("group", L("Group", "그룹"), "str")], {"username": user})
        elif bid == "b_user_lock" and user:
            self._open("user.lock", [], {"username": user})
        elif bid == "b_user_delete" and user:
            self._open("user.delete", [("remove_home", L("Remove home (-r)", "홈 삭제 (-r)"), "bool")], {"username": user})
        elif bid == "b_group_create":
            self._open("group.create", [("group", L("Group name", "그룹 이름"), "str"), ("members", L("Members (comma separated)", "멤버 (쉼표 구분)"), "list")])
        elif bid == "b_group_rm" and group:
            self._open("group.remove_member", [("username", L("User", "사용자"), "str")], {"group": group})
        elif bid == "b_group_delete" and group:
            self._open("group.delete", [], {"group": group})
        elif bid.startswith("b_svc_") and unit:
            self._open(f"service.{bid[6:]}", [], {"unit": unit})


def run() -> None:
    LacTUI().run()
