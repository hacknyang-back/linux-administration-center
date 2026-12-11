"""sudo rights per user: /etc/sudoers.d/lac-user-NAME, checked with visudo before it is put in place.

sudo reads every file in /etc/sudoers.d whose name has no '.' and does not end in '~' (sudoers(5) #includedir), so the
candidate (NAME.lac-new) is ignored until visudo -cf has passed and it is renamed. What a user may run is read back with
`sudo -l -U USER` (root) — that also shows rights from the sudo/admin group and from files LAC did not write.
NOPASSWD is offered only for a list of commands, never for ALL.
"""
from __future__ import annotations

import re

from .. import managed
from .. import policy
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step

DIR = "/etc/sudoers.d"
CMD_RE = re.compile(r"/[A-Za-z0-9/._+-]{1,200}")


def path(user: str) -> str:
    return f"{DIR}/lac-user-{user}"


def _uname(v):
    v = V.name(v, "user")
    if v.endswith("$"):
        raise V.ValidationError("user", "machine accounts (NAME$) are not supported here")
    return v


def lac_files(ex) -> list[str]:
    """users with a LAC sudoers file (the directory is world-readable on Ubuntu, the files are not)."""
    try:
        names = [e["name"] if isinstance(e, dict) else e for e in ex.list_dir(DIR)]
        return sorted(n[len("lac-user-"):] for n in names if n.startswith("lac-user-") and "." not in n)
    except OSError:
        return []


def _user(v, ctx):
    v = _uname(v)
    info = policy.user_info(v, ctx)
    if not info:
        raise V.ValidationError("user", f"no such user: {v} (getent passwd)")
    if info.pw_uid == 0:
        raise V.ValidationError("user", "root already has every right")
    return v


def _commands(v, ctx):
    cmds = [c.strip() for c in str(v or "").split(",") if c.strip()]
    for c in cmds:
        if not CMD_RE.fullmatch(c):
            raise V.ValidationError("commands", f"{c}: absolute path of a program, e.g. /usr/bin/systemctl")
        if not ctx.executor.exists(c):
            raise V.ValidationError("commands", f"{c} does not exist on this server")
    return ",".join(cmds)


def rule(a) -> str:
    if a["scope"] == "all":
        return f"{a['user']} ALL=(ALL:ALL) ALL"
    return f"{a['user']} ALL=(root) {'NOPASSWD: ' if a['nopasswd'] else ''}{', '.join(a['commands'].split(','))}"


def _validate_args(a, ctx):
    if a["scope"] == "commands" and not a["commands"]:
        raise V.ValidationError("commands", "list at least one command")
    if a["scope"] == "all" and a["nopasswd"]:
        raise V.ValidationError("nopasswd", "NOPASSWD is only allowed for a list of commands, not for ALL")


def _grant_guards(a, ctx):
    _validate_args(a, ctx)
    g = policy.account_guards(a["user"], ctx, T("It gets root rights through sudo.", "sudo 로 root 권한을 얻게 됩니다."))
    if a["scope"] == "all":
        g.append(Guard("retype", T(f"{a['user']} may run ANY command as root (with its own password): '{rule(a)}'.",
                                   f"{a['user']} 가 모든 명령을 root 로 실행할 수 있습니다 (자신의 비밀번호로): '{rule(a)}'."), retype=a["user"]))
    else:
        g.append(Guard("confirm", T(f"Adds '{rule(a)}' as {path(a['user'])}." + (" NOPASSWD: no password is asked." if a["nopasswd"] else ""),
                                    f"{path(a['user'])} 에 '{rule(a)}' 를 씁니다." + (" NOPASSWD: 비밀번호를 묻지 않습니다." if a["nopasswd"] else ""))))
    return g


def _grant_plan(a, ctx):
    p, blk = path(a["user"]), rule(a)
    check = ["visudo", "-cf", "%s"]
    if getattr(ctx.executor, "remote", False):
        return [managed.remote_step(ctx, p, "sudo", blk, validate=check, backup=False, mode="0440"), command_step(ctx, ["visudo", "-c"], become=True)]
    return [Step(api=managed.root_api(lambda: managed.apply_local(ctx.executor, p, "sudo", blk, check, mode=0o440)),
                 api_label=f"write {p} (mode 0440), validated with visudo -cf"),
            Step(["visudo", "-c"], note=T("the whole sudo configuration still parses", "전체 sudo 설정이 여전히 올바른지 확인"))]


def _listed(a, present=True):
    want = rule(a).split(" ", 1)[1].replace("ALL=", "").replace("(ALL:ALL)", "(ALL : ALL)") if present else None
    return Check(T(f"sudo -l -U {a['user']} " + ("lists the rule" if present else "no longer lists the LAC rule"),
                   f"sudo -l -U {a['user']} 에 규칙 " + ("표시" if present else "없음")),
                 ["sudo", "-l", "-U", a["user"]], (lambda r: want in " ".join(r.stdout.split())) if present else (lambda r: r.returncode in (0, 1)),
                 privileged=True)


register(Action(
    id="sudo.read", area="users", title=T("sudo rights (sudo -l)", "sudo 권한 (sudo -l)"), risk="read", privileged=True, readonly=True,
    commands=["sudo"], summary=T("sudo -l -U USER lists what USER may run as root, from /etc/sudoers, /etc/sudoers.d and groups.",
                                  "sudo -l -U 사용자 는 그 사용자가 root 로 실행할 수 있는 것을 /etc/sudoers, /etc/sudoers.d, 그룹 기준으로 보여줍니다."),
    params=[Param("user", required=True, validate=lambda v, c: _uname(v))],
    plan=lambda a, ctx: [Step(["sudo", "-l", "-U", a["user"]])],
))

register(Action(
    id="sudo.grant", area="users", title=T("Grant sudo rights", "sudo 권한 주기"), risk="high", privileged=True, helper=True,
    commands=["visudo", "sudo"],
    summary=T("Writes USER ALL=(ALL:ALL) ALL (everything, with the user's password) or USER ALL=(root) [NOPASSWD:] CMD, … into "
              "/etc/sudoers.d/lac-user-USER (0440), checked with visudo -cf first. Adding the user to the sudo group is the other way.",
              "/etc/sudoers.d/lac-user-사용자 (0440) 에 사용자 ALL=(ALL:ALL) ALL (모든 명령, 자신의 비밀번호) 또는 "
              "사용자 ALL=(root) [NOPASSWD:] 명령, … 를 씁니다. 먼저 visudo -cf 로 검사합니다. sudo 그룹에 넣는 것이 다른 방법입니다."),
    params=[Param("user", required=True, validate=_user), Param("scope", kind="choice", choices=["commands", "all"], default="commands"),
            Param("commands", default="", validate=_commands), Param("nopasswd", kind="bool", default=False)],
    precheck=lambda a, ctx: T("The same rule is already there.", "같은 규칙이 이미 있습니다.")
    if a["user"] in lac_files(ctx.executor) and _current(ctx, a["user"]) == rule(a) else None,
    guards=_grant_guards, plan=_grant_plan, remote=_grant_plan,
    verify=lambda a, ctx: [_listed(a), Check(T(f"{path(a['user'])}: 0440 root", f"{path(a['user'])}: 0440 root"), ["stat", "-c", "%a %U", path(a["user"])],
                                             lambda r: r.stdout.split() == ["440", "root"], privileged=True)],
    cli=lambda a: [f"echo '{rule(a)}' | sudo tee {path(a['user'])}.new", f"sudo visudo -cf {path(a['user'])}.new",
                   f"sudo chmod 0440 {path(a['user'])}.new && sudo mv {path(a['user'])}.new {path(a['user'])}", f"sudo -l -U {a['user']}"],
))


def _current(ctx, user) -> str | None:
    """the rule line in the LAC file (root-only file: read through sudo -n remotely, directly in the helper)."""
    r = ctx.executor.run((["sudo", "-n"] if getattr(ctx.executor, "remote", False) else []) + ["cat", "--", path(user)])
    blk = managed.blocks(r.stdout).get("sudo") if r.returncode == 0 else None
    return blk.strip() if blk else None


def _revoke_user(v, ctx):
    v = _uname(v)
    if v not in lac_files(ctx.executor):
        raise V.ValidationError("user", f"{path(v)} does not exist — LAC only removes the files it wrote")
    return v


register(Action(
    id="sudo.revoke", area="users", title=T("Remove LAC sudo rule", "LAC sudo 규칙 삭제"), risk="medium", privileged=True, helper=True,
    commands=["rm", "visudo", "sudo"],
    summary=T("Deletes /etc/sudoers.d/lac-user-USER. Rights from the sudo group or other files stay (sudo -l shows them).",
              "/etc/sudoers.d/lac-user-사용자 를 지웁니다. sudo 그룹이나 다른 파일의 권한은 남습니다 (sudo -l 로 확인)."),
    params=[Param("user", required=True, validate=_revoke_user)],
    guards=lambda a, ctx: [Guard("confirm", T(f"Delete {path(a['user'])}.", f"{path(a['user'])} 를 삭제합니다."))],
    plan=lambda a, ctx: [Step(["rm", "-f", "--", path(a["user"])]), Step(["visudo", "-c"])],
    remote=lambda a, ctx: [command_step(ctx, ["rm", "-f", "--", path(a["user"])], become=True), command_step(ctx, ["visudo", "-c"], become=True)],
    verify=lambda a, ctx: [Check(T(f"{path(a['user'])} gone", f"{path(a['user'])} 없음"), ["test", "-e", path(a["user"])], lambda r: r.returncode != 0)],
))
