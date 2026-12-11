"""cron actions: entries are edited by rewriting the user's crontab through `crontab -u USER -` (stdin)."""
from __future__ import annotations

import hashlib

from .. import cronexpr
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step


def _user(v, ctx):
    v = V.name(v, "user")
    if not Q.user(ctx.executor, v):
        raise V.ValidationError("user", f"user '{v}' does not exist")
    return v


def _schedule(v, ctx):
    try:
        return cronexpr.validate(v)
    except cronexpr.CronError as e:
        raise V.ValidationError("schedule", str(e))


def _command(v, ctx):
    v = V.safe_text(v, "command", 1000).strip()
    if not v:
        raise V.ValidationError("command", "required")
    return v


def _remote(ctx) -> bool:
    return getattr(ctx.executor, "remote", False)


def read_crontab(ctx, user: str) -> str:
    argv = ["crontab", "-l"] if user == ctx.app_user else ["crontab", "-l", "-u", user]
    if _remote(ctx) and user != ctx.app_user:
        argv = ["sudo", "-n", "--", *argv]
    r = ctx.executor.run(argv)
    if r.returncode == 0:
        return r.stdout
    # the new crontab is built from this read: an unreadable crontab must stop the action, not become "empty"
    if _remote(ctx) and "no crontab for" not in r.stderr:
        raise V.ValidationError("user", f"cannot read the crontab of {user}: {r.stderr.strip()[:200]}")
    return ""


def _remote_write(a, ctx, content):
    """Whole-crontab replace on the target: the same `crontab -u USER -` fed through ansible.builtin.command stdin."""
    if not content.strip():   # Ansible sends no stdin for "" and `crontab -` would wait forever: remove the crontab instead
        return [command_step(ctx, ["crontab", "-u", a["user"], "-r"], become=_priv(a, ctx))]
    return [command_step(ctx, ["crontab", "-u", a["user"], "-"], become=_priv(a, ctx), stdin=content)]


def _priv(a, ctx):
    return a["user"] != ctx.app_user


def _write_step(ctx, user, content) -> Step:
    argv = ["crontab", "-"] if user == ctx.app_user and not ctx.in_helper else ["crontab", "-u", user, "-"]
    if ctx.in_helper and user == ctx.app_user:
        argv = ["crontab", "-u", user, "-"]
    return Step(argv, stdin=content, stdin_display=f"<new crontab: {len(content.splitlines())} lines>",
                note=T("The whole crontab is replaced with the new content via stdin", "crontab 전체를 stdin 으로 받은 새 내용으로 교체"))


def line_hash(line: str) -> str:
    return hashlib.sha256(line.encode()).hexdigest()[:12]


def _entry_line(a) -> str:
    line = f"{a['schedule']} {a['command']}"
    return line


def _add_plan(a, ctx):
    cur = read_crontab(ctx, a["user"])
    lines = cur.splitlines()
    if a.get("comment"):
        lines.append(f"# {a['comment']}")
    lines.append(_entry_line(a))
    return [_write_step(ctx, a["user"], "\n".join(lines) + "\n")]


def _verify_line(a, ctx, line, present=True):
    own = a["user"] == ctx.app_user
    argv = ["crontab", "-l"] if own else ["crontab", "-l", "-u", a["user"]]
    return Check(T("Entry in crontab -l" if present else "Entry removed from crontab -l",
                   "crontab -l 에 항목 존재" if present else "crontab -l 에서 항목 제거"),
                 argv, lambda r: (line in r.stdout.splitlines()) == present, privileged=not own)


def _percent_guard(a, ctx):
    if "%" in a["command"].replace("\\%", ""):
        return [Guard("warn", T("In cron, an unescaped % becomes a newline. Use \\% for a literal percent sign.",
                                "cron 에서 이스케이프하지 않은 % 는 줄바꿈이 됩니다. 문자 % 는 \\% 로 쓰세요."))]
    return []


COMMON = dict(area="scheduler", privileged=_priv, helper=True, commands=["crontab"])

register(Action(
    id="cron.add", title=T("Add cron job", "cron 작업 추가"), risk="low",
    summary=T("Adds a line 'MIN HOUR DOM MON DOW command' to the user's crontab.", "사용자 crontab 에 '분 시 일 월 요일 명령' 줄을 추가합니다."),
    params=[Param("user", required=True, validate=_user), Param("schedule", required=True, validate=_schedule),
            Param("command", required=True, validate=_command),
            Param("comment", validate=lambda v, c: V.safe_text(v, "comment", 200))],
    plan=_add_plan, verify=lambda a, ctx: [_verify_line(a, ctx, _entry_line(a))], guards=_percent_guard,
    remote=lambda a, ctx: _remote_write(a, ctx, _add_plan(a, ctx)[0].stdin),
    cli=lambda a: [f"crontab -e{'' if a['user'] == '' else ' -u ' + a['user']}   # then add: {_entry_line(a)}"],
    **COMMON,
))


def _locate(ctx, a) -> tuple[list[str], int]:
    lines = read_crontab(ctx, a["user"]).splitlines()
    idx = a["line"] - 1
    if not (0 <= idx < len(lines)) or line_hash(lines[idx]) != a["line_hash"]:
        raise V.ValidationError("line", "the crontab changed since it was displayed; reload and retry")
    return lines, idx


def _new_content(a, ctx, op: str) -> str:
    lines, idx = _locate(ctx, a)
    if op == "update":
        lines[idx] = _entry_line(a)
    elif op == "delete":
        del lines[idx]
    else:  # toggle
        ln = lines[idx]
        lines[idx] = ln[1:].lstrip() if ln.startswith("#") else "#" + ln
    return "\n".join(lines) + ("\n" if lines else "")


def _content_check(a, ctx, op: str) -> Check:
    """crontab -l must now return exactly the content LAC wrote."""
    want = _new_content(a, ctx, op).splitlines()
    own = a["user"] == ctx.app_user
    argv = ["crontab", "-l"] if own else ["crontab", "-l", "-u", a["user"]]
    return Check(T("crontab -l matches the new content", "crontab -l 이 새 내용과 일치"), argv,
                 lambda r: r.stdout.splitlines() == want or (not want and r.returncode != 0), privileged=not own)


def _update_plan(a, ctx):
    return [_write_step(ctx, a["user"], _new_content(a, ctx, "update"))]


def _delete_plan(a, ctx):
    return [_write_step(ctx, a["user"], _new_content(a, ctx, "delete"))]


def _toggle_plan(a, ctx):
    return [_write_step(ctx, a["user"], _new_content(a, ctx, "toggle"))]


LOC = [Param("user", required=True, validate=_user),
       Param("line", kind="int", required=True, validate=lambda v, c: V.int_range(v, 1, 100000, "line")),
       Param("line_hash", required=True, validate=lambda v, c: V.safe_text(v, "line_hash", 64))]

register(Action(
    id="cron.update", title=T("Edit cron job", "cron 작업 수정"), risk="low",
    summary=T("Replaces one crontab line.", "crontab 의 한 줄을 교체합니다."),
    params=LOC + [Param("schedule", required=True, validate=_schedule), Param("command", required=True, validate=_command)],
    plan=_update_plan, remote=lambda a, ctx: _remote_write(a, ctx, _new_content(a, ctx, "update")), verify=lambda a, ctx: [_content_check(a, ctx, "update")], guards=_percent_guard, **COMMON,
))
register(Action(
    id="cron.delete", title=T("Delete cron job", "cron 작업 삭제"), risk="medium",
    summary=T("Removes one crontab line.", "crontab 의 한 줄을 삭제합니다."),
    params=LOC, plan=_delete_plan, remote=lambda a, ctx: _remote_write(a, ctx, _new_content(a, ctx, "delete")), verify=lambda a, ctx: [_content_check(a, ctx, "delete")],
    cli=lambda a: [f"crontab -e{'' if a['user'] == '' else ' -u ' + a['user']}   # then delete line {a['line']}"],
    guards=lambda a, ctx: [Guard("confirm", T("Delete this cron entry.", "이 cron 항목을 삭제합니다."))], **COMMON,
))
register(Action(
    id="cron.toggle", title=T("Enable/disable cron job", "cron 작업 사용/중지"), risk="low",
    summary=T("Comments or uncomments a crontab line (# disables it).", "crontab 줄을 주석 처리/해제합니다 (# 은 비활성)."),
    params=LOC, plan=_toggle_plan, remote=lambda a, ctx: _remote_write(a, ctx, _new_content(a, ctx, "toggle")), verify=lambda a, ctx: [_content_check(a, ctx, "toggle")], **COMMON,
))
register(Action(
    id="cron.read", area="scheduler", title=T("Read crontab", "crontab 읽기"), risk="read", privileged=True, readonly=True,
    commands=["crontab"], summary=T("crontab -l -u USER (root needed for other users)", "crontab -l -u 사용자 (다른 사용자는 root 필요)"),
    params=[Param("user", required=True, validate=_user)],
    plan=lambda a, ctx: [Step(["crontab", "-l", "-u", a["user"]], ok_codes=(0, 1))],
))


# ------------------------------------------------------------------ at (one-off jobs, the connecting/app user's own queue)
AT_TIME_RE = __import__("re").compile(r"(now \+ \d{1,4} (minutes?|hours?|days?|weeks?)|\d{1,2}:\d{2}( \d{4}-\d{2}-\d{2})?|noon|midnight|teatime|tomorrow)")


def _at_time(v, ctx):
    v = " ".join(str(v or "").split())
    if not AT_TIME_RE.fullmatch(v):
        raise V.ValidationError("when", "e.g. now + 5 minutes · 14:30 · 14:30 2027-01-31 · noon · midnight · teatime · tomorrow")
    return v


def _at_command(v, ctx):
    v = str(v or "").strip()
    if not v or "\n" in v or len(v) > 500:
        raise V.ValidationError("command", "one line, 1-500 characters")
    return v


def at_jobs(ex) -> list[dict]:
    """atq (own jobs; root sees all) + the last line of `at -c N` (the command)."""
    out = []
    for ln in ex.run(["atq"]).stdout.splitlines():
        f = ln.split("\t")
        if len(f) < 2:
            continue
        rest = f[1].split()
        job = {"id": f[0].strip(), "when": " ".join(rest[:5]), "queue": rest[5] if len(rest) > 5 else "", "user": rest[6] if len(rest) > 6 else ""}
        body = [x for x in ex.run(["at", "-c", job["id"]]).stdout.splitlines() if x.strip()]
        job["command"] = body[-1] if body else ""
        out.append(job)
    return out


def _at_installed(v, ctx):
    if not ctx.executor.which("at"):
        raise V.ValidationError("when", "the at package is not installed (Packages → at)")
    return _at_time(v, ctx)


def _at_listed(cmd):
    return Check(T("atq + at -c: a job runs this command", "atq + at -c: 이 명령을 실행하는 작업 있음"),
                 ["sh", "-c", 'for j in $(atq | cut -f1); do at -c "$j" | sed "/^$/d" | tail -n 1; done'], lambda r: cmd in r.stdout.splitlines())


register(Action(
    id="at.add", area="scheduler", title=T("One-off job (at)", "한 번 실행 작업 (at)"), risk="low", privileged=False, commands=["at", "atq"],
    summary=T("echo COMMAND | at TIME queues a job that runs once (atd), as the user who queued it. atq lists, atrm removes.",
              "echo 명령 | at 시각 은 한 번 실행할 작업을 등록합니다 (atd, 등록한 사용자 권한으로 실행). atq 로 목록, atrm 으로 삭제."),
    params=[Param("when", required=True, validate=_at_installed), Param("command", required=True, validate=_at_command)],
    plan=lambda a, ctx: [Step(["at", *a["when"].split()], stdin=a["command"] + "\n", stdin_display=a["command"])],
    remote=lambda a, ctx: [command_step(ctx, ["at", *a["when"].split()], stdin=a["command"] + "\n")],
    verify=lambda a, ctx: [_at_listed(a["command"])],
    cli=lambda a: [f"echo '{a['command']}' | at {a['when']}", "atq"],
))


def _at_job(v, ctx):
    v = str(v).strip()
    if not v.isdigit() or v not in {j["id"] for j in at_jobs(ctx.executor)}:
        raise V.ValidationError("job", "not in atq")
    return v


register(Action(
    id="at.remove", area="scheduler", title=T("Remove at job", "at 작업 삭제"), risk="low", privileged=False, commands=["atrm", "atq"],
    summary=T("atrm N removes the queued job N.", "atrm N 은 대기 중인 작업 N 을 지웁니다."),
    params=[Param("job", required=True, validate=_at_job)],
    plan=lambda a, ctx: [Step(["atrm", a["job"]])], remote=lambda a, ctx: [command_step(ctx, ["atrm", a["job"]])],
    verify=lambda a, ctx: [Check(T(f"job {a['job']} gone from atq", f"atq 에서 작업 {a['job']} 사라짐"), ["atq"],
                                 lambda r: not any(ln.split("\t")[0] == a["job"] for ln in r.stdout.splitlines()))],
))
