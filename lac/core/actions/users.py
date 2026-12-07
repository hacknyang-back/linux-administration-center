"""User account actions (useradd / usermod / userdel / chpasswd / passwd -S)."""
from __future__ import annotations

from .. import policy
from .. import validators as V
from ..models import MASK
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register
from .common import check_contains, check_rc, csv_names


def _shell(v, ctx):
    return V.shell(v, Q.shells(ctx.executor))


def _existing_user(v, ctx):
    v = V.name(v, "username")
    if not Q.user(ctx.executor, v):
        raise V.ValidationError("username", f"user '{v}' does not exist")
    return v


def _new_user(v, ctx):
    v = V.name(v, "username")
    if Q.user(ctx.executor, v):
        raise V.ValidationError("username", f"user '{v}' already exists")
    return v


def _groups(v, ctx):
    names = csv_names(v, V.name, "groups")
    for g in names:
        if not Q.group(ctx.executor, g):
            raise V.ValidationError("groups", f"group '{g}' does not exist")
    return names


def _group_exists(v, ctx):
    v = V.name(v, "group")
    if not Q.group(ctx.executor, v):
        raise V.ValidationError("group", f"group '{v}' does not exist")
    return v


def _uid(v, ctx):
    return V.int_range(v, 0, 2**31 - 2, "uid")


def _home(v, ctx):
    v = V.abs_path(v, "home")
    if policy.hard_denied(v) or v in ("/", "/etc", "/usr", "/bin", "/root"):
        raise V.ValidationError("home", "not allowed as a home directory")
    return v


def _priv_group_guards(groups: list[str], ctx, user: str) -> list[Guard]:
    g = []
    for grp in groups or []:
        g += policy.group_guard(grp, ctx, T(f"Members of '{grp}' get elevated rights.",
                                            f"'{grp}' 멤버는 높은 권한을 얻습니다."))
    return g


# ------------------------------------------------------------------ user.create
def _create_plan(a, ctx):
    argv = ["useradd"]
    argv += ["-m"] if a["create_home"] else ["-M"]
    if a["home"]:
        argv += ["-d", a["home"]]
    if a["shell"]:
        argv += ["-s", a["shell"]]
    if a["uid"] is not None:
        argv += ["-u", str(a["uid"])]
    if a["primary_group"]:
        argv += ["-g", a["primary_group"]]
    else:
        argv += ["-U"]
    if a["groups"]:
        argv += ["-G", ",".join(a["groups"])]
    if a["comment"]:
        argv += ["-c", a["comment"]]
    if a["system"]:
        argv += ["-r"]
    argv += ["--", a["username"]]
    steps = [Step(argv, note=T("Create the account", "계정 생성"))]
    if a["password"]:
        steps.append(Step(["chpasswd"], stdin=f"{a['username']}:{a['password']}\n",
                          stdin_display=f"{a['username']}:{MASK}",
                          note=T("Set password via stdin (never on the command line)",
                                 "비밀번호는 명령줄이 아닌 stdin으로 전달")))
    return steps


def _create_verify(a, ctx):
    u = a["username"]
    checks = [check_contains(T("Account exists in passwd database", "passwd 데이터베이스에 계정 존재"),
                             ["getent", "passwd", u], f"{u}:"),
              check_rc(T("id resolves the user", "id 로 사용자 확인"), ["id", u])]
    for g in a["groups"] or []:
        checks.append(check_contains(T(f"Member of {g}", f"{g} 그룹 소속 확인"), ["id", "-nG", u], g, word=True))
    if a["create_home"]:
        checks.append(check_rc(T("Home directory created", "홈 디렉터리 생성 확인"),
                               ["stat", "-c", "%A %U:%G %n", a["home"] or f"/home/{u}"]))
    if a["password"]:
        checks.append(check_regex_status(u, "P"))
    return checks


def check_regex_status(user: str, code: str) -> Check:
    names = {"P": T("Password set (status P)", "비밀번호 설정됨 (상태 P)"),
             "L": T("Account locked (status L)", "계정 잠김 (상태 L)")}
    return Check(names[code], ["passwd", "-S", user],
                 lambda r: r.returncode == 0 and len(r.stdout.split()) > 1 and r.stdout.split()[1] == code,
                 privileged=True)


register(Action(
    id="user.create", area="users", title=T("Create user", "사용자 생성"), risk="medium", privileged=True,
    commands=["useradd", "chpasswd", "getent", "id"],
    summary=T("Creates a Linux account with useradd; the password is fed to chpasswd on stdin.",
              "useradd 로 계정을 만들고 비밀번호는 chpasswd 의 stdin 으로 전달합니다."),
    params=[Param("username", required=True, validate=_new_user, label=T("Username", "사용자 이름")),
            Param("comment", validate=lambda v, c: V.gecos(v), default="", label=T("Full name / comment", "이름/설명")),
            Param("password", kind="secret", label=T("Password", "비밀번호")),
            Param("shell", default="/bin/bash", validate=_shell, label=T("Login shell", "로그인 셸")),
            Param("create_home", kind="bool", default=True, label=T("Create home directory", "홈 디렉터리 생성")),
            Param("home", validate=_home, label=T("Home directory", "홈 디렉터리")),
            Param("uid", kind="int", validate=_uid, label=T("UID (auto if empty)", "UID (비우면 자동)")),
            Param("primary_group", validate=_group_exists, label=T("Primary group (new group if empty)", "기본 그룹 (비우면 같은 이름 새 그룹)")),
            Param("groups", kind="list", default=[], validate=_groups, label=T("Supplementary groups", "보조 그룹")),
            Param("system", kind="bool", default=False, label=T("System account", "시스템 계정"))],
    plan=_create_plan, verify=_create_verify,
    guards=lambda a, ctx: _priv_group_guards(a["groups"], ctx, a["username"]),
))


# ------------------------------------------------------------------ user.modify
def _modify_plan(a, ctx):
    cur = Q.user(ctx.executor, a["username"])
    argv = ["usermod"]
    if a["comment"] is not None and a["comment"] != cur["comment"]:
        argv += ["-c", a["comment"]]
    if a["shell"] and a["shell"] != cur["shell"]:
        argv += ["-s", a["shell"]]
    if a["home"] and a["home"] != cur["home"]:
        argv += ["-d", a["home"]] + (["-m"] if a["move_home"] else [])
    if a["uid"] is not None and a["uid"] != cur["uid"]:
        argv += ["-u", str(a["uid"])]
    if a["primary_group"]:
        g = Q.group(ctx.executor, a["primary_group"])
        if g and g["gid"] != cur["gid"]:
            argv += ["-g", a["primary_group"]]
    if a["groups"] is not None:
        current = sorted(_supp(ctx, a["username"]))
        if sorted(a["groups"]) != current:
            argv += ["-G", ",".join(a["groups"])]
    if len(argv) == 1:
        return []
    return [Step(argv + ["--", a["username"]], note=T("Modify account", "계정 수정"))]


def _supp(ctx, user):
    cur = Q.user(ctx.executor, user)
    pg = None
    for g in Q.group_entries(ctx.executor):
        if g["gid"] == cur["gid"]:
            pg = g["name"]
    return [g["name"] for g in Q.group_entries(ctx.executor) if user in g["members"] and g["name"] != pg]


def _modify_guards(a, ctx):
    g = policy.account_guards(a["username"], ctx, T("Modifying it can break the system.", "수정하면 시스템이 손상될 수 있습니다."))
    if a["groups"] is not None:
        current = set(_supp(ctx, a["username"]))
        added = set(a["groups"]) - current
        removed = current - set(a["groups"])
        g += _priv_group_guards(sorted(added), ctx, a["username"])
        for grp in sorted(removed & policy.PRIVILEGED_GROUPS):
            g.append(Guard("confirm", T(f"Removing '{a['username']}' from privileged group '{grp}'.",
                                        f"'{a['username']}' 를 특권 그룹 '{grp}' 에서 제거합니다.")))
            if a["username"] == ctx.app_user and grp == "sudo":
                g.append(Guard("retype", T("The LAC account loses sudo rights.", "LAC 실행 계정이 sudo 권한을 잃습니다."),
                               retype=a["username"]))
    return g


def _modify_verify(a, ctx):
    u = a["username"]
    checks = [check_contains(T("passwd entry", "passwd 항목 확인"), ["getent", "passwd", u], f"{u}:")]
    if a["shell"]:
        checks.append(check_contains(T(f"Shell is {a['shell']}", f"셸 = {a['shell']}"), ["getent", "passwd", u], ":" + a["shell"]))
    if a["groups"] is not None:
        for grp in a["groups"]:
            checks.append(check_contains(T(f"Member of {grp}", f"{grp} 소속"), ["id", "-nG", u], grp, word=True))
    if a["primary_group"]:
        checks.append(check_contains(T(f"Primary group {a['primary_group']}", f"기본 그룹 {a['primary_group']}"),
                                     ["id", "-gn", u], a["primary_group"], word=True))
    return checks


register(Action(
    id="user.modify", area="users", title=T("Modify user", "사용자 수정"), risk="medium", privileged=True,
    commands=["usermod", "getent", "id"],
    summary=T("Changes account properties with usermod (only the fields that differ).",
              "usermod 로 달라진 항목만 변경합니다."),
    params=[Param("username", required=True, validate=_existing_user),
            Param("comment", validate=lambda v, c: V.gecos(v)),
            Param("shell", validate=_shell),
            Param("home", validate=_home),
            Param("move_home", kind="bool", default=True),
            Param("uid", kind="int", validate=_uid),
            Param("primary_group", validate=_group_exists),
            Param("groups", kind="list", validate=_groups,
                  help=T("Full list of supplementary groups (replaces current)", "보조 그룹 전체 목록 (현재 목록을 대체)"))],
    plan=_modify_plan, verify=_modify_verify, guards=_modify_guards,
    precheck=lambda a, ctx: None if _modify_plan(a, ctx) else T("Nothing to change.", "변경할 내용이 없습니다."),
))


# ------------------------------------------------------------------ user.password
register(Action(
    id="user.password", area="users", title=T("Set password", "비밀번호 설정"), risk="medium", privileged=True,
    commands=["chpasswd", "passwd"],
    summary=T("Sets the password through chpasswd stdin; passwd -S verifies status.",
              "chpasswd stdin 으로 비밀번호를 설정하고 passwd -S 로 상태를 확인합니다."),
    params=[Param("username", required=True, validate=_existing_user),
            Param("password", kind="secret", required=True)],
    plan=lambda a, ctx: [Step(["chpasswd"], stdin=f"{a['username']}:{a['password']}\n",
                              stdin_display=f"{a['username']}:{MASK}")],
    verify=lambda a, ctx: [Check(T("Password status is P (usable password)", "비밀번호 상태 P (사용 가능)"),
                                 ["passwd", "-S", a["username"]],
                                 lambda r: r.returncode == 0 and r.stdout.split()[1:2] in (["P"], ["L"]), privileged=True)],
    guards=lambda a, ctx: policy.account_guards(a["username"], ctx, T("Its password will change.", "비밀번호가 변경됩니다.")),
    cli=lambda a: [f"sudo passwd {a['username']}", f"echo '{a['username']}:NEWPASS' | sudo chpasswd   # avoid: shell history"],
))


# ------------------------------------------------------------------ lock / unlock
for _verb, _flag, _code, _title in (("lock", "-L", "L", T("Lock user", "사용자 잠금")),
                                    ("unlock", "-U", "P", T("Unlock user", "사용자 잠금 해제"))):
    register(Action(
        id=f"user.{_verb}", area="users", title=_title, risk="medium", privileged=True,
        commands=["usermod", "passwd"],
        summary=T(f"usermod {_flag} {'prefixes' if _verb == 'lock' else 'removes'} '!' in the shadow password field.",
                  f"usermod {_flag} 는 shadow 비밀번호 필드 앞의 '!' 를 {'추가' if _verb == 'lock' else '제거'}합니다."),
        params=[Param("username", required=True, validate=_existing_user)],
        plan=(lambda flag: lambda a, ctx: [Step(["usermod", flag, "--", a["username"]])])(_flag),
        verify=(lambda code: lambda a, ctx: [check_regex_status(a["username"], code)])(_code),
        guards=lambda a, ctx: policy.account_guards(a["username"], ctx, T("Login may become impossible.", "로그인이 불가능해질 수 있습니다.")),
    ))


# ------------------------------------------------------------------ user.delete
def _delete_guards(a, ctx):
    u = a["username"]
    info = Q.user(ctx.executor, u)
    if u == "root" or (info and info["uid"] == 0) or u == ctx.app_user:
        return [Guard("deny", T(f"Deleting '{u}' is not allowed (root or the LAC account).",
                                f"'{u}' 삭제는 허용되지 않습니다 (root 또는 LAC 실행 계정)."))]
    g = policy.account_guards(u, ctx, T("Deleting it can break installed software.", "삭제하면 설치된 소프트웨어가 동작하지 않을 수 있습니다."))
    if a["remove_home"]:
        g.append(Guard("retype", T(f"The home directory {info['home'] if info else ''} and mail spool will be deleted permanently.",
                                   f"홈 디렉터리 {info['home'] if info else ''} 와 메일 스풀이 영구 삭제됩니다."), retype=u))
    elif not g:
        g.append(Guard("confirm", T(f"Delete account '{u}'?", f"'{u}' 계정을 삭제합니다.")))
    return g


register(Action(
    id="user.delete", area="users", title=T("Delete user", "사용자 삭제"), risk="high", privileged=True,
    commands=["userdel", "getent"],
    summary=T("Removes the account with userdel (-r also removes home and mail spool).",
              "userdel 로 계정을 삭제합니다 (-r 은 홈 디렉터리와 메일 스풀도 삭제)."),
    params=[Param("username", required=True, validate=_existing_user),
            Param("remove_home", kind="bool", default=False)],
    plan=lambda a, ctx: [Step(["userdel"] + (["-r"] if a["remove_home"] else []) + ["--", a["username"]],
                              ok_codes=(0, 12) if a["remove_home"] else (0,))],
    verify=lambda a, ctx: [check_rc(T("Account no longer resolves", "계정이 더 이상 조회되지 않음"),
                                    ["getent", "passwd", a["username"]], ok=False)],
    guards=_delete_guards,
))


# ------------------------------------------------------------------ read: lock status of all accounts
register(Action(
    id="user.status_all", area="users", title=T("Read password status", "비밀번호 상태 조회"),
    risk="read", privileged=True, readonly=True, commands=["passwd"],
    summary=T("passwd -S -a reads /etc/shadow (root only) to show P/L/NP status.",
              "passwd -S -a 는 /etc/shadow(root 전용)를 읽어 P/L/NP 상태를 보여줍니다."),
    params=[], plan=lambda a, ctx: [Step(["passwd", "-S", "-a"])],
))
