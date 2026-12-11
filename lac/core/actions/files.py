"""File & permission actions. Privilege is chosen automatically:
the app account's own files are changed directly, others go through the helper."""
from __future__ import annotations

import os

from .. import policy
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import ansible_step, command_step, same_argv
from .common import absent_check, check_contains, exists_check


def _remote_chmod(a, ctx):
    if a["recursive"]:   # ansible file recurse= only applies to state=directory; run the same chmod -R as locally
        return [command_step(ctx, ["chmod", "-R", "--", a["mode"], a["path"]], become=_needs_priv_change(a, ctx))]
    return [ansible_step(ctx, "ansible.builtin.file", {"path": a["path"], "mode": a["mode"]}, become=_needs_priv_change(a, ctx))]


def _tree_check(a, test: list[str], what: str, privileged=True):
    """-R only: find lists the first entry below the path that still differs (symlinks are skipped, chown -R does not follow them)."""
    return Check(T(f"find: nothing below {a['path']} with another {what}", f"find: {a['path']} 아래에 다른 {what} 없음"),
                 ["find", a["path"], "!", "-type", "l", *test, "-print", "-quit"],
                 lambda r: r.returncode == 0 and not r.stdout.strip(), privileged=privileged)


def _remote_file(key):
    """chown/chgrp on a remote server: ansible.builtin.file owner/group; -R runs the same chown/chgrp -R as locally."""
    def plan(a, ctx):
        if a["recursive"]:
            if key == "owner":
                return [command_step(ctx, _chown_plan(a, ctx)[0].argv, become=True)]
            return [command_step(ctx, ["chgrp", "-R", "--", a["group"], a["path"]], become=_chgrp_priv(a, ctx))]
        args = {"path": a["path"], "owner": a["owner"]} if key == "owner" else {"path": a["path"]}
        if a.get("group"):
            args["group"] = a["group"]
        become = True if key == "owner" else _chgrp_priv(a, ctx)
        return [ansible_step(ctx, "ansible.builtin.file", args, become=become)]
    return plan


def _existing(v, ctx):
    v = V.abs_path(v, "path")
    if not ctx.executor.exists(v):
        raise V.ValidationError("path", "does not exist")
    return v


def _owned_by_app(ctx, path) -> bool:
    try:
        return ctx.executor.stat(path)["owner"] == ctx.app_user
    except OSError:
        return False


def _home_of_app(ctx) -> str:
    u = Q.user(ctx.executor, ctx.app_user)
    return u["home"] if u else "/nonexistent"


def _needs_priv_change(a, ctx) -> bool:
    p = a["path"]
    if not _owned_by_app(ctx, p):
        return True
    if a.get("recursive") and not policy.is_under(p, _home_of_app(ctx)) and not policy.is_under(p, "/tmp"):
        return True
    return False


def _hard(path, ctx=None, follow=True):
    if policy.hard_denied(path, ctx and ctx.executor, follow):
        real = policy.resolved(path, ctx and ctx.executor, follow)
        shown = f"{path} (→ {real[0]})" if real else path
        return [Guard("deny", T(f"{shown} is protected by LAC.", f"{shown} 는 LAC 보호 경로입니다."))]
    return []


def _stat_check(path, expect_octal: str | None = None, expect_owner: str | None = None, expect_group: str | None = None):
    def expect(r):
        if r.returncode != 0:
            return False
        parts = r.stdout.split()
        if expect_octal and int(parts[0], 8) != int(expect_octal, 8):
            return False
        og = parts[2].split(":") if len(parts) > 2 else ["", ""]
        if expect_owner and og[0] != expect_owner:
            return False
        if expect_group and og[1] != expect_group:
            return False
        return True
    desc = "stat: " + " ".join(x for x in [f"mode {expect_octal}" if expect_octal else "",
                                            f"owner {expect_owner}" if expect_owner else "",
                                            f"group {expect_group}" if expect_group else ""] if x)
    return Check(T(desc, desc.replace("mode", "권한").replace("owner", "소유자").replace("group", "그룹")),
                 ["stat", "-c", "%a %A %U:%G %n", path], expect)


def _setid_guards(a, ctx):
    m = a["mode"]
    g = []
    special = (len(m) == 4 and m[0] in "4567" and m[0] != "1") or ("s" in m and "+" in m) or ("s" in m and "=" in m)
    if special:
        st = ctx.executor.stat(a["path"])
        if st["uid"] == 0 and st["type"] != "dir":
            g.append(Guard("deny", T("Setting SetUID/SetGID on a root-owned file creates a root backdoor; LAC refuses this.",
                                     "root 소유 파일에 SetUID/SetGID 를 설정하면 root 권한 통로가 되므로 LAC 는 거부합니다.")))
        else:
            g.append(Guard("confirm", T("SetUID/SetGID makes the program run with the owner's/group's rights.",
                                        "SetUID/SetGID 는 프로그램을 소유자/그룹 권한으로 실행되게 합니다.")))
    return g


register(Action(
    id="file.chmod", area="permissions", title=T("Change permissions (chmod)", "권한 변경 (chmod)"), risk="medium",
    privileged=_needs_priv_change, helper=True, commands=["chmod", "stat", "ls"],
    summary=T("chmod sets read/write/execute bits for user, group, others, plus SetUID(4)/SetGID(2)/Sticky(1).",
              "chmod 는 사용자·그룹·기타의 읽기/쓰기/실행 비트와 SetUID(4)/SetGID(2)/Sticky(1)를 설정합니다."),
    params=[Param("path", kind="path", required=True, validate=_existing),
            Param("mode", required=True, validate=lambda v, c: V.mode(v)),
            Param("recursive", kind="bool", default=False)],
    plan=lambda a, ctx: [Step(["chmod"] + (["-R"] if a["recursive"] else []) + ["--", a["mode"], a["path"]])],
    verify=lambda a, ctx: [_stat_check(a["path"], a["mode"] if a["mode"].isdigit() else None),
                           Check(T("ls -ld view", "ls -ld 확인"), ["ls", "-ld", "--", a["path"]])]
    + ([_tree_check(a, ["!", "-perm", a["mode"].zfill(4)], "mode", _needs_priv_change(a, ctx))] if a["recursive"] and a["mode"].isdigit() else []),
    guards=lambda a, ctx: _hard(a["path"], ctx) or (policy.path_guards(a["path"], T("Changing permissions of", "권한을 변경하면"), a["recursive"], ctx.executor)
                                               + _setid_guards(a, ctx)),
    precheck=lambda a, ctx: (T("Mode is already " + a["mode"], "이미 권한이 " + a["mode"] + " 입니다.")
                             if a["mode"].isdigit() and not a["recursive"]
                             and int(ctx.executor.stat(a["path"])["mode_octal"], 8) == int(a["mode"], 8) else None),
    remote=_remote_chmod,
))


def _owner(v, ctx):
    v = V.name(v, "owner")
    if not Q.user(ctx.executor, v):
        raise V.ValidationError("owner", f"user '{v}' does not exist")
    return v


def _group(v, ctx):
    v = V.name(v, "group")
    if not Q.group(ctx.executor, v):
        raise V.ValidationError("group", f"group '{v}' does not exist")
    return v


def _chown_plan(a, ctx):
    spec = a["owner"] + (f":{a['group']}" if a["group"] else "")
    return [Step(["chown"] + (["-R"] if a["recursive"] else []) + ["--", spec, a["path"]])]


register(Action(
    id="file.chown", area="permissions", title=T("Change owner (chown)", "소유자 변경 (chown)"), risk="medium",
    privileged=True, commands=["chown", "stat"],
    summary=T("chown changes the owning user (and optionally group). Only root may give files away.",
              "chown 은 소유 사용자(및 그룹)를 바꿉니다. 파일 소유권 양도는 root 만 가능합니다."),
    params=[Param("path", kind="path", required=True, validate=_existing),
            Param("owner", required=True, validate=_owner),
            Param("group", validate=_group),
            Param("recursive", kind="bool", default=False)],
    plan=_chown_plan, remote=_remote_file("owner"),
    verify=lambda a, ctx: [_stat_check(a["path"], None, a["owner"], a["group"])]
    + ([_tree_check(a, ["(", "!", "-user", a["owner"], *(["-o", "!", "-group", a["group"]] if a["group"] else []), ")"], "owner")] if a["recursive"] else []),
    guards=lambda a, ctx: _hard(a["path"], ctx) or policy.path_guards(a["path"], T("Changing ownership of", "소유자를 변경하면"), a["recursive"], ctx.executor),
))


def _chgrp_priv(a, ctx):
    if _needs_priv_change(a, ctx):
        return True
    r = ctx.executor.run(["id", "-nG", ctx.app_user])
    return a["group"] not in r.stdout.split()


register(Action(
    id="file.chgrp", area="permissions", title=T("Change group (chgrp)", "그룹 변경 (chgrp)"), risk="medium",
    privileged=_chgrp_priv, helper=True, commands=["chgrp", "stat"],
    summary=T("chgrp changes the owning group. An owner may choose any group they belong to.",
              "chgrp 은 소유 그룹을 바꿉니다. 소유자는 자신이 속한 그룹으로만 바꿀 수 있습니다."),
    params=[Param("path", kind="path", required=True, validate=_existing),
            Param("group", required=True, validate=_group),
            Param("recursive", kind="bool", default=False)],
    plan=lambda a, ctx: [Step(["chgrp"] + (["-R"] if a["recursive"] else []) + ["--", a["group"], a["path"]])],
    remote=_remote_file("group"),
    verify=lambda a, ctx: [_stat_check(a["path"], None, None, a["group"])]
    + ([_tree_check(a, ["!", "-group", a["group"]], "group", _chgrp_priv(a, ctx))] if a["recursive"] else []),
    guards=lambda a, ctx: _hard(a["path"], ctx) or policy.path_guards(a["path"], T("Changing the group of", "그룹을 변경하면"), a["recursive"], ctx.executor),
))


def _parent_writable_priv(a, ctx) -> bool:
    return not ctx.executor.access(os.path.dirname(a["path"]) or "/", "w")


def _new_path(v, ctx):
    v = V.abs_path(v, "path")
    name = os.path.basename(v)
    if not name or name in (".", "..") or "/" in name:
        raise V.ValidationError("path", "invalid name")
    if ctx.executor.exists(v):
        raise V.ValidationError("path", "already exists")
    if not ctx.executor.is_dir(os.path.dirname(v)):
        raise V.ValidationError("path", "parent directory does not exist")
    return v


register(Action(
    id="file.mkdir", area="permissions", title=T("Create folder", "폴더 생성"), risk="low",
    privileged=_parent_writable_priv, helper=True, commands=["mkdir"],
    summary=T("mkdir creates a directory; its mode is 0777 minus the umask.", "mkdir 는 디렉터리를 만듭니다 (권한 = 0777 - umask)."),
    params=[Param("path", kind="path", required=True, validate=_new_path)],
    plan=lambda a, ctx: [Step(["mkdir", "--", a["path"]])],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.file", {"path": a["path"], "state": "directory"},
                                        become=_parent_writable_priv(a, ctx))],
    verify=lambda a, ctx: [exists_check(a["path"])],
    guards=lambda a, ctx: _hard(a["path"], ctx) or policy.path_guards(a["path"], T("Creating files in", "파일을 생성하면"), ex=ctx.executor)
    if _parent_writable_priv(a, ctx) else [],
))

register(Action(
    id="file.touch", area="permissions", title=T("Create empty file", "빈 파일 생성"), risk="low",
    privileged=_parent_writable_priv, helper=True, commands=["touch"],
    summary=T("touch creates an empty file (or updates timestamps of an existing one).",
              "touch 는 빈 파일을 만듭니다 (이미 있으면 시간만 갱신)."),
    params=[Param("path", kind="path", required=True, validate=_new_path)],
    plan=lambda a, ctx: [Step(["touch", "--", a["path"]])],
    remote=same_argv(lambda a, ctx: [Step(["touch", "--", a["path"]])], become=_parent_writable_priv),
    verify=lambda a, ctx: [exists_check(a["path"])],
    guards=lambda a, ctx: _hard(a["path"], ctx) or policy.path_guards(a["path"], T("Creating files in", "파일을 생성하면"), ex=ctx.executor)
    if _parent_writable_priv(a, ctx) else [],
))


def _rename_target(v, ctx):
    v = V.abs_path(v, "target")
    if ctx.executor.exists(v):
        raise V.ValidationError("target", "already exists")
    return v


register(Action(
    id="file.rename", area="permissions", title=T("Rename / move", "이름 변경 / 이동"), risk="medium",
    privileged=lambda a, ctx: not ctx.executor.access(os.path.dirname(a["path"]), "w")
    or not ctx.executor.access(os.path.dirname(a["target"]), "w"), helper=True, commands=["mv"],
    summary=T("mv renames or moves; -n never overwrites, -T treats the target as a name.",
              "mv 는 이름을 바꾸거나 이동합니다. -n 은 덮어쓰지 않고 -T 는 대상을 이름으로 취급합니다."),
    params=[Param("path", kind="path", required=True, validate=_existing),
            Param("target", kind="path", required=True, validate=_rename_target)],
    plan=lambda a, ctx: [Step(["mv", "-n", "-T", "--", a["path"], a["target"]])],
    remote=same_argv(lambda a, ctx: [Step(["mv", "-n", "-T", "--", a["path"], a["target"]])],
                     become=lambda a, ctx: not ctx.executor.access(os.path.dirname(a["path"]), "w") or not ctx.executor.access(os.path.dirname(a["target"]), "w")),
    verify=lambda a, ctx: [exists_check(a["target"]), absent_check(a["path"])],
    guards=lambda a, ctx: _hard(a["path"], ctx, False) or _hard(a["target"], ctx, False) or policy.path_guards(a["path"], T("Moving", "이동하면"), ex=ctx.executor, follow=False),
))


def _del_guards(a, ctx):
    p = a["path"]
    if _hard(p, ctx, False):
        return _hard(p, ctx, False)
    if p in ("/", ) or p.count("/") == 1:
        return [Guard("deny", T("Deleting a top-level directory is not allowed.", "최상위 디렉터리 삭제는 허용되지 않습니다."))]
    u = Q.user(ctx.executor, ctx.app_user)
    if u and p == u["home"]:
        return [Guard("deny", T("Deleting the LAC account's home is not allowed.", "LAC 실행 계정의 홈은 삭제할 수 없습니다."))]
    g = policy.path_guards(p, T("Deleting", "삭제하면"), ex=ctx.executor, follow=False)
    if not g:
        is_dir = ctx.executor.stat(p)["type"] == "dir"
        g.append(Guard("retype" if is_dir else "confirm",
                       T(f"Permanently delete {'the folder and everything inside' if is_dir else 'the file'} {p}.",
                         f"{'폴더와 내부 전체' if is_dir else '파일'} {p} 을(를) 영구 삭제합니다."),
                       retype=os.path.basename(p) if is_dir else None))
    return g


register(Action(
    id="file.delete", area="permissions", title=T("Delete", "삭제"), risk="high",
    privileged=lambda a, ctx: not ctx.executor.access(os.path.dirname(a["path"]), "w") or
    (ctx.executor.is_dir(a["path"]) and not _owned_by_app(ctx, a["path"])), helper=True, commands=["rm"],
    summary=T("rm removes files; -r recurses into directories. There is no recycle bin.",
              "rm 은 파일을 삭제합니다. -r 은 디렉터리를 재귀 삭제합니다. 휴지통은 없습니다."),
    params=[Param("path", kind="path", required=True, validate=_existing)],
    plan=lambda a, ctx: [Step(["rm", "-r", "-f", "--", a["path"]] if ctx.executor.stat(a["path"])["type"] == "dir"
                              else ["rm", "-f", "--", a["path"]])],
    verify=lambda a, ctx: [absent_check(a["path"])],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.file", {"path": a["path"], "state": "absent"},
                                        become=not ctx.executor.access(os.path.dirname(a["path"]), "w") or
                                        (ctx.executor.is_dir(a["path"]) and not _owned_by_app(ctx, a["path"])))],
    guards=_del_guards,
))
