"""Group actions (groupadd / groupmod / groupdel / gpasswd)."""
from __future__ import annotations

from .. import policy
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Guard, Param, Step, T, register
from ..remote import ansible_step, command_step
from .common import check_contains, check_rc, csv_names


def _existing_group(v, ctx):
    v = V.name(v, "group")
    if not Q.group(ctx.executor, v):
        raise V.ValidationError("group", f"group '{v}' does not exist")
    return v


def _new_group(v, ctx):
    v = V.name(v, "group")
    if Q.group(ctx.executor, v):
        raise V.ValidationError("group", f"group '{v}' already exists")
    return v


def _existing_user(v, ctx):
    v = V.name(v, "username")
    if not Q.user(ctx.executor, v):
        raise V.ValidationError("username", f"user '{v}' does not exist")
    return v


def _users(v, ctx):
    names = csv_names(v, V.name, "members")
    for u in names:
        if not Q.user(ctx.executor, u):
            raise V.ValidationError("members", f"user '{u}' does not exist")
    return names


def _system_group_guard(name, ctx, what):
    g = Q.group(ctx.executor, name)
    defs = Q.login_defs(ctx.executor)
    out = []
    if g and (g["gid"] < defs["GID_MIN"]):
        out.append(Guard("retype", T(f"'{name}' is a system group (GID {g['gid']}). {what['en']}",
                                     f"'{name}' 는 시스템 그룹입니다 (GID {g['gid']}). {what['ko']}"), retype=name))
    out += policy.group_guard(name, ctx, what)
    return out


register(Action(
    id="group.create", area="groups", title=T("Create group", "그룹 생성"), risk="low", privileged=True,
    commands=["groupadd", "getent"],
    summary=T("Creates a group with groupadd.", "groupadd 로 그룹을 만듭니다."),
    params=[Param("group", required=True, validate=_new_group, label=T("Group name", "그룹 이름")),
            Param("gid", kind="int", validate=lambda v, c: V.int_range(v, 1, 2**31 - 2, "gid"), label=T("GID (auto if empty)", "GID (비우면 자동)")),
            Param("system", kind="bool", default=False, label=T("System group", "시스템 그룹")),
            Param("members", kind="list", default=[], validate=_users, label=T("Initial members", "초기 멤버"))],
    plan=lambda a, ctx: [Step(["groupadd"] + (["-g", str(a["gid"])] if a["gid"] else []) + (["-r"] if a["system"] else [])
                              + ["--", a["group"]])]
    + ([Step(["gpasswd", "-M", ",".join(a["members"]), a["group"]], note=T("Set member list", "멤버 목록 설정"))] if a["members"] else []),
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.group", {"name": a["group"], "state": "present", "system": a["system"],
                                                                       **({"gid": a["gid"]} if a["gid"] else {})}, become=True)]
    + ([command_step(ctx, ["gpasswd", "-M", ",".join(a["members"]), a["group"]], become=True)] if a["members"] else []),
    verify=lambda a, ctx: [check_contains(T("Group exists", "그룹 존재 확인"), ["getent", "group", a["group"]], f"{a['group']}:")]
    + [check_contains(T(f"{m} is a member", f"{m} 멤버 확인"), ["id", "-nG", m], a["group"], word=True) for m in a["members"]],
))


def _gmod_plan(a, ctx):
    cur = Q.group(ctx.executor, a["group"])
    argv = ["groupmod"]
    if a["gid"] is not None and a["gid"] != cur["gid"]:
        argv += ["-g", str(a["gid"])]
    if a["new_name"] and a["new_name"] != a["group"]:
        argv += ["-n", a["new_name"]]
    return [Step(argv + ["--", a["group"]])] if len(argv) > 1 else []


register(Action(
    id="group.modify", area="groups", title=T("Modify group", "그룹 수정"), risk="medium", privileged=True,
    commands=["groupmod"],
    summary=T("Renames a group or changes its GID with groupmod.", "groupmod 로 그룹 이름이나 GID 를 바꿉니다."),
    params=[Param("group", required=True, validate=_existing_group),
            Param("new_name", validate=_new_group, label=T("New name", "새 이름")),
            Param("gid", kind="int", validate=lambda v, c: V.int_range(v, 1, 2**31 - 2, "gid"))],
    plan=_gmod_plan,
    # ansible.builtin.group cannot rename, so the same groupmod argv runs through ansible.builtin.command
    remote=lambda a, ctx: [command_step(ctx, st.argv, become=True) for st in _gmod_plan(a, ctx)],
    precheck=lambda a, ctx: None if _gmod_plan(a, ctx) else T("Nothing to change.", "변경할 내용이 없습니다."),
    verify=lambda a, ctx: [check_contains(T("Group entry", "그룹 항목 확인"), ["getent", "group", a["new_name"] or a["group"]],
                                          f"{a['new_name'] or a['group']}:{'x'}:{a['gid'] if a['gid'] else ''}")],
    guards=lambda a, ctx: _system_group_guard(a["group"], ctx, T("Changing it may break software.", "변경하면 소프트웨어가 동작하지 않을 수 있습니다.")),
))


def _gdel_guards(a, ctx):
    g = Q.group(ctx.executor, a["group"])
    users = [u["name"] for u in Q.passwd_entries(ctx.executor) if g and u["gid"] == g["gid"]]
    if users:
        return [Guard("deny", T(f"'{a['group']}' is the primary group of {', '.join(users)}. Change their primary group first.",
                                f"'{a['group']}' 는 {', '.join(users)} 의 기본 그룹입니다. 먼저 기본 그룹을 변경하세요."))]
    out = _system_group_guard(a["group"], ctx, T("Deleting it may break software.", "삭제하면 소프트웨어가 동작하지 않을 수 있습니다."))
    return out or [Guard("confirm", T(f"Delete group '{a['group']}'?", f"'{a['group']}' 그룹을 삭제합니다."))]


register(Action(
    id="group.delete", area="groups", title=T("Delete group", "그룹 삭제"), risk="high", privileged=True,
    commands=["groupdel"],
    summary=T("Deletes a group with groupdel. A group that is someone's primary group cannot be deleted.",
              "groupdel 로 그룹을 삭제합니다. 누군가의 기본 그룹이면 삭제할 수 없습니다."),
    params=[Param("group", required=True, validate=_existing_group)],
    plan=lambda a, ctx: [Step(["groupdel", "--", a["group"]])],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.group", {"name": a["group"], "state": "absent"}, become=True)],
    verify=lambda a, ctx: [check_rc(T("Group no longer resolves", "그룹이 더 이상 조회되지 않음"), ["getent", "group", a["group"]], ok=False)],
    guards=_gdel_guards,
))


def _primary_of(ctx, user, group):
    u = Q.user(ctx.executor, user)
    g = Q.group(ctx.executor, group)
    return bool(u and g and u["gid"] == g["gid"])


def _add_precheck(a, ctx):
    g = Q.group(ctx.executor, a["group"])
    if a["username"] in g["members"]:
        return T(f"{a['username']} is already a member of {a['group']}.", f"{a['username']} 는 이미 {a['group']} 멤버입니다.")
    if _primary_of(ctx, a["username"], a["group"]):
        return T(f"{a['group']} is already the primary group of {a['username']}.", f"{a['group']} 는 이미 {a['username']} 의 기본 그룹입니다.")
    return None


def _member_guards(a, ctx, adding: bool):
    out = policy.group_guard(a["group"], ctx, T("Membership changes privileges.", "멤버십이 권한을 바꿉니다."))
    if not adding and a["username"] == ctx.app_user and a["group"] in ("sudo",):
        out.append(Guard("retype", T("The LAC account loses sudo rights.", "LAC 실행 계정이 sudo 권한을 잃습니다."), retype=a["username"]))
    return out


register(Action(
    id="group.add_member", area="groups", title=T("Add member to group", "그룹에 멤버 추가"), risk="low", privileged=True,
    commands=["gpasswd", "id"],
    summary=T("gpasswd -a adds a supplementary member (equivalent: usermod -aG GROUP USER).",
              "gpasswd -a 로 보조 그룹 멤버를 추가합니다 (동일: usermod -aG 그룹 사용자)."),
    params=[Param("group", required=True, validate=_existing_group),
            Param("username", required=True, validate=_existing_user)],
    plan=lambda a, ctx: [Step(["gpasswd", "-a", a["username"], a["group"]])],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.user", {"name": a["username"], "groups": [a["group"]], "append": True},
                                        become=True)],
    precheck=_add_precheck,
    verify=lambda a, ctx: [check_contains(T(f"id shows {a['group']}", f"id 에 {a['group']} 표시"), ["id", "-nG", a["username"]], a["group"], word=True),
                           check_contains(T("Listed in group database", "group 데이터베이스에 표시"), ["getent", "group", a["group"]], a["username"], word=True)],
    guards=lambda a, ctx: _member_guards(a, ctx, True),
    cli=lambda a: [f"sudo usermod -aG {a['group']} {a['username']}"],
))


def _remove_precheck(a, ctx):
    if _primary_of(ctx, a["username"], a["group"]):
        return {"status": "failed", "message": T(
            f"{a['group']} is the PRIMARY group of {a['username']} (passwd GID), not a supplementary membership. Change the primary group instead.",
            f"{a['group']} 는 {a['username']} 의 기본 그룹(passwd 의 GID)이라 보조 그룹 탈퇴로 제거할 수 없습니다. 기본 그룹을 변경하세요.")}
    g = Q.group(ctx.executor, a["group"])
    if a["username"] not in g["members"]:
        return T(f"{a['username']} is not a member of {a['group']}.", f"{a['username']} 는 {a['group']} 멤버가 아닙니다.")
    return None


register(Action(
    id="group.remove_member", area="groups", title=T("Remove member from group", "그룹에서 멤버 제거"), risk="low", privileged=True,
    commands=["gpasswd", "id"],
    summary=T("gpasswd -d removes a supplementary member.", "gpasswd -d 로 보조 그룹 멤버를 제거합니다."),
    params=[Param("group", required=True, validate=_existing_group),
            Param("username", required=True, validate=_existing_user)],
    plan=lambda a, ctx: [Step(["gpasswd", "-d", a["username"], a["group"]])],
    remote=lambda a, ctx: [command_step(ctx, ["gpasswd", "-d", a["username"], a["group"]], become=True)],
    precheck=_remove_precheck,
    verify=lambda a, ctx: [check_contains(T(f"id no longer shows {a['group']}", f"id 에 {a['group']} 없음"), ["id", "-nG", a["username"]], a["group"], present=False, word=True)],
    guards=lambda a, ctx: _member_guards(a, ctx, False),
))


register(Action(
    id="user.set_primary_group", area="groups", title=T("Change primary group", "기본 그룹 변경"), risk="medium", privileged=True,
    commands=["usermod", "id"],
    summary=T("usermod -g changes the primary group (the GID field in /etc/passwd).",
              "usermod -g 는 기본 그룹(/etc/passwd 의 GID 필드)을 바꿉니다."),
    params=[Param("username", required=True, validate=_existing_user),
            Param("group", required=True, validate=_existing_group)],
    plan=lambda a, ctx: [Step(["usermod", "-g", a["group"], "--", a["username"]])],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.user", {"name": a["username"], "group": a["group"]}, become=True)],
    precheck=lambda a, ctx: T("Already the primary group.", "이미 기본 그룹입니다.") if _primary_of(ctx, a["username"], a["group"]) else None,
    verify=lambda a, ctx: [check_contains(T(f"Primary group is {a['group']}", f"기본 그룹 = {a['group']}"), ["id", "-gn", a["username"]], a["group"], word=True)],
    guards=lambda a, ctx: policy.account_guards(a["username"], ctx, T("Its primary group changes.", "기본 그룹이 변경됩니다."))
    + policy.group_guard(a["group"], ctx, T("Files created by this user will belong to it.", "이 사용자가 만드는 파일이 이 그룹 소유가 됩니다.")),
))
