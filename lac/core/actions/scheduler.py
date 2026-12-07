"""cron actions: entries are edited by rewriting the user's crontab through `crontab -u USER -` (stdin)."""
from __future__ import annotations

import hashlib

from .. import cronexpr
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register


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


def read_crontab(ctx, user: str) -> str:
    argv = ["crontab", "-l"] if user == ctx.app_user else ["crontab", "-l", "-u", user]
    r = ctx.executor.run(argv)
    return r.stdout if r.returncode == 0 else ""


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
    plan=_update_plan, verify=lambda a, ctx: [_content_check(a, ctx, "update")], guards=_percent_guard, **COMMON,
))
register(Action(
    id="cron.delete", title=T("Delete cron job", "cron 작업 삭제"), risk="medium",
    summary=T("Removes one crontab line.", "crontab 의 한 줄을 삭제합니다."),
    params=LOC, plan=_delete_plan, verify=lambda a, ctx: [_content_check(a, ctx, "delete")],
    cli=lambda a: [f"crontab -e{'' if a['user'] == '' else ' -u ' + a['user']}   # then delete line {a['line']}"],
    guards=lambda a, ctx: [Guard("confirm", T("Delete this cron entry.", "이 cron 항목을 삭제합니다."))], **COMMON,
))
register(Action(
    id="cron.toggle", title=T("Enable/disable cron job", "cron 작업 사용/중지"), risk="low",
    summary=T("Comments or uncomments a crontab line (# disables it).", "crontab 줄을 주석 처리/해제합니다 (# 은 비활성)."),
    params=LOC, plan=_toggle_plan, verify=lambda a, ctx: [_content_check(a, ctx, "toggle")], **COMMON,
))
register(Action(
    id="cron.read", area="scheduler", title=T("Read crontab", "crontab 읽기"), risk="read", privileged=True, readonly=True,
    commands=["crontab"], summary=T("crontab -l -u USER (root needed for other users)", "crontab -l -u 사용자 (다른 사용자는 root 필요)"),
    params=[Param("user", required=True, validate=_user)],
    plan=lambda a, ctx: [Step(["crontab", "-l", "-u", a["user"]], ok_codes=(0, 1))],
))
