"""systemd timers: list (systemctl show on every timer unit), OnCalendar check (systemd-analyze calendar), and LAC-owned
timer/service pairs in /etc/systemd/system/lac-NAME.{service,timer}.

systemd.timer(5): a timer activates the unit of the same name (Unit= to override); OnCalendar= uses systemd.time(7) calendar
events; Persistent=true runs a missed event after boot. systemd.service(5): Type=oneshot, User=, ExecStart= (no shell; the
first word is the program, % must be written %%).
"""
from __future__ import annotations

import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step

UNIT_DIR = "/etc/systemd/system"
PROPS = ["Id", "Description", "Triggers", "TimersCalendar", "TimersMonotonic", "NextElapseUSecRealtime", "LastTriggerUSec",
         "UnitFileState", "ActiveState", "FragmentPath"]


def _show(ex, units: list[str], props: list[str]) -> list[dict]:
    if not units:
        return []
    out, cur = [], {}
    for ln in ex.run(["systemctl", "show", "-p", ",".join(props), "--", *units]).stdout.splitlines() + [""]:
        if not ln.strip():
            if cur:
                out.append(cur)
            cur = {}
            continue
        k, _, v = ln.partition("=")
        cur[k] = v
    return out


def timers(ex) -> list[dict]:
    names = [ln.split()[0] for ln in ex.run(["systemctl", "list-unit-files", "--type=timer", "--no-legend", "--no-pager"]).stdout.splitlines() if ln.strip()]
    rows = _show(ex, names, PROPS)
    svc = {r["Id"]: r for r in _show(ex, sorted({r.get("Triggers", "") for r in rows if r.get("Triggers")}), ["Id", "Result", "ActiveState", "ExecMainStatus"])}
    for r in rows:
        r["calendar"] = re.findall(r"OnCalendar=([^;]+?) ;", r.get("TimersCalendar", ""))
        r["monotonic"] = re.findall(r"(On\w+Sec)=([^;]+?) ;", r.get("TimersMonotonic", ""))
        r["lac"] = r.get("Id", "").startswith("lac-") and r.get("FragmentPath", "").startswith(UNIT_DIR + "/")
        r["service"] = svc.get(r.get("Triggers", ""), {})
    return rows


def calendar(ex, expr: str) -> dict:
    r = ex.run(["systemd-analyze", "calendar", "--iterations=3", "--", expr])
    return {"ok": r.returncode == 0, "output": (r.stdout or r.stderr).strip()}


# ------------------------------------------------------------------ LAC timer pair
def _tname(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", v):
        raise V.ValidationError("name", "lower-case letters, digits and - (max 40); the units become lac-NAME.timer/.service")
    return v


def _oncal(v, ctx):
    v = " ".join(str(v or "").split())
    if not v or len(v) > 100 or not re.fullmatch(r"[A-Za-z0-9 *:,./~+-]+", v):
        raise V.ValidationError("on_calendar", "systemd.time(7) calendar event, e.g. daily · Mon..Fri 09:00 · *-*-* 02:30:00 · *:0/15")
    if not calendar(ctx.executor, v)["ok"]:
        raise V.ValidationError("on_calendar", f"systemd-analyze calendar rejects '{v}'")
    return v


def _cmd(v, ctx):
    v = str(v or "").strip()
    if not v.startswith("/") or "\n" in v or len(v) > 400:
        raise V.ValidationError("command", "one line starting with an absolute program path, e.g. /usr/bin/touch /tmp/x (no shell)")
    return v


def _run_as(v, ctx):
    v = V.name(v or "root", "user")
    if ctx.executor.run(["getent", "passwd", v]).returncode != 0:
        raise V.ValidationError("user", f"no such user {v}")
    return v


def _files(name: str) -> tuple[str, str]:
    return f"{UNIT_DIR}/lac-{name}.service", f"{UNIT_DIR}/lac-{name}.timer"


def _units(a) -> tuple[str, str]:
    svc = (f"[Unit]\nDescription=LAC timer job {a['name']}\n\n[Service]\nType=oneshot\nUser={a['user']}\n"
           f"ExecStart={a['command'].replace('%', '%%')}\n")
    tmr = (f"[Unit]\nDescription=LAC timer {a['name']}\n\n[Timer]\nOnCalendar={a['on_calendar']}\nPersistent=true\n\n"
           "[Install]\nWantedBy=timers.target\n")
    return svc, tmr


def _add_plan(a, ctx):
    sf, tf = _files(a["name"])
    svc, tmr = _units(a)
    rem = getattr(ctx.executor, "remote", False)
    w = (lambda p, b: managed.remote_step(ctx, p, "timer-unit", b, backup=False)) if rem else (lambda p, b: managed.step(ctx, p, "timer-unit", b))
    run = (lambda argv: command_step(ctx, argv, become=True)) if rem else Step
    return [w(sf, svc), w(tf, tmr), run(["systemctl", "daemon-reload"]), run(["systemctl", "enable", "--now", f"lac-{a['name']}.timer"])]


def _add_verify(a, ctx):
    t = f"lac-{a['name']}.timer"
    return [Check(T(f"{t} enabled and active", f"{t} 활성화·동작 중"), ["systemctl", "is-enabled", t], lambda r: r.stdout.strip() == "enabled"),
            Check(T(f"{t} active", f"{t} 동작 중"), ["systemctl", "is-active", t], lambda r: r.stdout.strip() == "active"),
            Check(T("systemd computed the next run time", "systemd 가 다음 실행 시각을 계산함"),
                  ["systemctl", "show", "-p", "NextElapseUSecRealtime", "--value", t], lambda r: r.stdout.strip() != ""),
            Check(T("systemd-analyze verify: unit files parse", "systemd-analyze verify: 유닛 파일 문법 정상"),
                  ["systemd-analyze", "verify", f"{UNIT_DIR}/{t}"], lambda r: r.returncode == 0)]


register(Action(
    id="timer.add", area="scheduler", title=T("Create systemd timer", "systemd 타이머 만들기"), risk="medium", privileged=True, helper=True,
    commands=["systemctl", "systemd-analyze"],
    summary=T("Writes /etc/systemd/system/lac-NAME.service (Type=oneshot, User=, ExecStart=) and lac-NAME.timer (OnCalendar=, "
              "Persistent=true), then systemctl daemon-reload and enable --now the timer. Unlike cron: logs in the journal, a "
              "missed run is caught up after boot, and the job runs as a unit (systemctl status, resource limits).",
              "/etc/systemd/system/lac-이름.service (Type=oneshot, User=, ExecStart=) 와 lac-이름.timer (OnCalendar=, Persistent=true) "
              "를 쓰고 daemon-reload 후 타이머를 enable --now 합니다. cron 과 달리 실행 로그가 저널에 남고, 꺼져 있던 동안 놓친 실행을 "
              "부팅 후 따라잡으며, 작업이 하나의 유닛으로 실행됩니다 (systemctl status, 자원 제한)."),
    params=[Param("name", required=True, validate=_tname), Param("on_calendar", required=True, validate=_oncal),
            Param("command", required=True, validate=_cmd), Param("user", default="root", validate=_run_as)],
    guards=lambda a, ctx: ([Guard("confirm", T("The job runs as root.", "작업이 root 권한으로 실행됩니다."))] if a["user"] == "root" else [])
    + ([Guard("deny", T(f"lac-{a['name']}.timer already exists.", f"lac-{a['name']}.timer 가 이미 있습니다."))]
       if ctx.executor.run(["test", "-e", _files(a["name"])[1]]).returncode == 0 else []),
    plan=_add_plan, remote=_add_plan, verify=_add_verify,
    cli=lambda a: [f"sudoedit {_files(a['name'])[0]}", f"sudoedit {_files(a['name'])[1]}", "sudo systemctl daemon-reload",
                   f"sudo systemctl enable --now lac-{a['name']}.timer", "systemctl list-timers lac-*"],
))


def _lac_timer(v, ctx):
    v = _tname(v, ctx)
    if ctx.executor.run(["test", "-e", _files(v)[1]]).returncode != 0:
        raise V.ValidationError("name", f"no {_files(v)[1]}")
    return v


def _rm_plan(a, ctx):
    rem = getattr(ctx.executor, "remote", False)
    run = (lambda argv: command_step(ctx, argv, become=True)) if rem else Step
    return [run(["systemctl", "disable", "--now", f"lac-{a['name']}.timer"]), run(["rm", "-f", "--", *_files(a["name"])]),
            run(["systemctl", "daemon-reload"])]


register(Action(
    id="timer.remove", area="scheduler", title=T("Remove LAC timer", "LAC 타이머 삭제"), risk="medium", privileged=True, helper=True,
    commands=["systemctl", "rm"],
    summary=T("systemctl disable --now lac-NAME.timer, delete both unit files, daemon-reload.",
              "systemctl disable --now lac-이름.timer, 유닛 파일 두 개 삭제, daemon-reload."),
    params=[Param("name", required=True, validate=_lac_timer)],
    plan=_rm_plan, remote=_rm_plan,
    verify=lambda a, ctx: [Check(T("unit files gone", "유닛 파일 삭제됨"), ["ls", *_files(a["name"])], lambda r: r.returncode != 0),
                           Check(T("systemd no longer knows the timer", "systemd 에 타이머 없음"),
                                 ["systemctl", "show", "-p", "LoadState", f"lac-{a['name']}.timer"], lambda r: "not-found" in r.stdout)],
))


def _timer_unit(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9@_.:-]+\.timer", v) or v not in {r["Id"] for r in timers(ctx.executor)}:
        raise V.ValidationError("timer", "not a timer unit")
    return v


def _triggers(ex, timer: str) -> str:
    return ex.run(["systemctl", "show", "-p", "Triggers", "--value", timer]).stdout.strip()


def _run_plan(a, ctx):
    svc = _triggers(ctx.executor, a["timer"])
    argv = ["systemctl", "start", svc]
    return [command_step(ctx, argv, become=True) if getattr(ctx.executor, "remote", False) else Step(argv, timeout=300)]


register(Action(
    id="timer.run", area="scheduler", title=T("Run the timer's job now", "타이머 작업 지금 실행"), risk="medium", privileged=True,
    helper=True, commands=["systemctl"],
    summary=T("systemctl start SERVICE runs the unit the timer triggers once, now (the schedule is unchanged). For Type=oneshot the "
              "command waits until the job ends; Result= and the journal show how it went.",
              "systemctl start 서비스 는 타이머가 실행하는 유닛을 지금 한 번 실행합니다 (일정은 그대로). Type=oneshot 이면 작업이 끝날 때까지 "
              "기다리며, Result= 와 저널에 결과가 남습니다."),
    params=[Param("timer", required=True, validate=_timer_unit)],
    guards=lambda a, ctx: [Guard("confirm", T(f"Runs {_triggers(ctx.executor, a['timer'])} now.", f"{_triggers(ctx.executor, a['timer'])} 를 지금 실행합니다."))],
    plan=_run_plan, remote=_run_plan,
    verify=lambda a, ctx: [Check(T("Result=success (systemctl show)", "Result=success (systemctl show)"),
                                 ["systemctl", "show", "-p", "Result", "--value", _triggers(ctx.executor, a["timer"])],
                                 lambda r: r.stdout.strip() == "success", retries=3)],
))
