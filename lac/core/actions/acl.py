"""POSIX ACLs (acl(5), setfacl(1), getfacl(1)).

Entries are user:NAME, group:NAME (named entries), mask:: (upper bound for named entries and the owning group) and
other::. A "default" entry on a directory is inherited by new files in it. The file's owner may change its own ACLs;
other paths go through the helper, like chmod. Remote targets run the same setfacl argv through ansible.builtin.command
(ansible.posix.acl is not part of ansible-core).
"""
from __future__ import annotations

import re

from .. import policy
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv
from .files import _existing, _hard, _needs_priv_change

PERM_RE = re.compile(r"^[rwxX-]{0,4}$")


def parse(text: str) -> list[dict]:
    """getfacl output -> [{scope, tag, name, perms, effective}] ('#effective:' = after the mask)."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        body, _, comment = line.partition("#")
        parts = body.strip().split(":")
        scope = "access"
        if parts[0] == "default":
            scope, parts = "default", parts[1:]
        if len(parts) != 3:
            continue
        eff = re.search(r"effective:([rwx-]{3})", comment)
        out.append({"scope": scope, "tag": parts[0], "name": parts[1], "perms": parts[2],
                    "effective": eff.group(1) if eff else parts[2]})
    return out


def norm(perms: str) -> str:
    """'rx' / 'r-x' / '' -> 'r-x' / '---' (getfacl always prints three characters)."""
    p = perms.replace("-", "").replace("X", "x")
    return "".join(c if c in p else "-" for c in "rwx")


def _perms(v, ctx):
    v = (v or "").strip()
    if not PERM_RE.fullmatch(v):
        raise V.ValidationError("perms", "use r, w, x (e.g. rw, r-x) or - for none")
    return v or "-"


def _qualifier(a, ctx):
    if a["tag"] in ("user", "group"):
        if not a["name"]:
            raise V.ValidationError("name", f"a {a['tag']} name is required")
        V.name(a["name"], "name")
        if not (Q.user if a["tag"] == "user" else Q.group)(ctx.executor, a["name"]):
            raise V.ValidationError("name", f"{a['tag']} '{a['name']}' does not exist")
    elif a["name"]:
        raise V.ValidationError("name", f"{a['tag']} entries have no name")


def _entry(a, with_perms=True) -> str:
    tag = {"user": "u", "group": "g", "mask": "m", "other": "o"}[a["tag"]]
    return f"{tag}:{a['name']}" + (f":{a['perms']}" if with_perms else "")


def _getfacl(path):
    return ["getfacl", "-p", "-c", path]


def _set_verify(a, ctx):
    want = ("default:" if a["default"] else "") + f"{a['tag']}:{a['name']}:{norm(a['perms'])}"
    return [Check(T(f"getfacl shows {want}", f"getfacl 에 {want} 표시"), _getfacl(a["path"]),
                  lambda r: any(ln.split("#")[0].strip() == want for ln in r.stdout.splitlines()))]


def _remove_verify(a, ctx):
    gone = ("default:" if a["default"] else "") + f"{a['tag']}:{a['name']}:"
    return [Check(T(f"getfacl no longer lists {gone}", f"getfacl 에서 {gone} 사라짐"), _getfacl(a["path"]),
                  lambda r: r.returncode == 0 and not any(ln.startswith(gone) for ln in r.stdout.splitlines()))]


def _set_precheck(a, ctx):
    r = ctx.executor.run(_getfacl(a["path"]))
    want = ("default:" if a["default"] else "") + f"{a['tag']}:{a['name']}:{norm(a['perms'])}"
    if r.returncode == 0 and any(ln.split("#")[0].strip() == want for ln in r.stdout.splitlines()):
        return T(f"getfacl already shows {want}", f"getfacl 에 이미 {want} 가 있습니다.")
    return None


def _guards(a, ctx):
    if a.get("default") and ctx.executor.stat(a["path"])["type"] != "dir":
        return [Guard("deny", T("Default ACLs exist only on directories.", "기본(default) ACL 은 디렉터리에만 있습니다."))]
    return _hard(a["path"], ctx) or policy.path_guards(a["path"], T("Changing the ACL of", "ACL 을 변경하면"), False, ctx.executor)


def _validated(fn):
    def guards(a, ctx):
        _qualifier(a, ctx)
        return fn(a, ctx)
    return guards


def _set_plan(a, ctx):
    return [Step(["setfacl"] + (["-d"] if a["default"] else []) + ["-m", _entry(a), a["path"]])]


def _remove_plan(a, ctx):
    return [Step(["setfacl"] + (["-d"] if a["default"] else []) + ["-x", _entry(a, False), a["path"]])]


PATH = Param("path", kind="path", required=True, validate=_existing)
TAG = Param("tag", kind="choice", choices=["user", "group", "mask", "other"], default="user")
NAME = Param("name", default="")
DEFAULT = Param("default", kind="bool", default=False)

register(Action(
    id="acl.set", area="permissions", title=T("Set ACL entry (setfacl -m)", "ACL 항목 설정 (setfacl -m)"), risk="medium",
    privileged=_needs_priv_change, helper=True, commands=["setfacl", "getfacl"],
    summary=T("setfacl -m u:NAME:rwx FILE gives one more user/group its own permissions; the mask limits named entries. "
              "-d sets a default ACL on a directory (inherited by new files).",
              "setfacl -m u:이름:rwx 파일 로 특정 사용자/그룹에 별도 권한을 줍니다. mask 는 이름 있는 항목의 상한입니다. "
              "-d 는 디렉터리의 기본 ACL(새 파일이 상속)을 설정합니다."),
    params=[PATH, TAG, NAME, Param("perms", required=True, validate=_perms), DEFAULT],
    guards=_validated(_guards), plan=_set_plan, remote=same_argv(_set_plan, become=_needs_priv_change), verify=_set_verify,
    precheck=_set_precheck,
))

register(Action(
    id="acl.remove", area="permissions", title=T("Remove ACL entry (setfacl -x)", "ACL 항목 삭제 (setfacl -x)"), risk="medium",
    privileged=_needs_priv_change, helper=True, commands=["setfacl", "getfacl"],
    summary=T("setfacl -x u:NAME FILE removes one named entry (mask/other cannot be removed).",
              "setfacl -x u:이름 파일 로 이름 있는 항목 하나를 지웁니다 (mask/other 는 지울 수 없음)."),
    params=[PATH, Param("tag", kind="choice", choices=["user", "group"], default="user"), NAME, DEFAULT],
    guards=_validated(_guards), plan=_remove_plan, remote=same_argv(_remove_plan, become=_needs_priv_change),
    verify=_remove_verify,
))


def _clear_plan(a, ctx):
    return [Step(["setfacl", "-b", a["path"]])]


register(Action(
    id="acl.clear", area="permissions", title=T("Remove all ACL entries (setfacl -b)", "ACL 전체 삭제 (setfacl -b)"),
    risk="medium", privileged=_needs_priv_change, helper=True, commands=["setfacl", "getfacl"],
    summary=T("setfacl -b FILE removes every extended entry (and the default ACL); only owner/group/other bits remain.",
              "setfacl -b 파일 은 확장 항목과 기본 ACL 을 모두 지우고 소유자/그룹/기타 비트만 남깁니다."),
    params=[PATH],
    guards=lambda a, ctx: _hard(a["path"], ctx) or [Guard("confirm", T(f"All ACL entries of {a['path']} will be removed.",
                                                                   f"{a['path']} 의 모든 ACL 항목이 삭제됩니다."))],
    plan=_clear_plan, remote=same_argv(_clear_plan, become=_needs_priv_change),
    verify=lambda a, ctx: [Check(T("getfacl shows only user::/group::/other::", "getfacl 에 user::/group::/other:: 만 남음"),
                                 _getfacl(a["path"]),
                                 lambda r: r.returncode == 0 and all(p["name"] == "" and p["tag"] in ("user", "group", "other")
                                                                     for p in parse(r.stdout)))],
))
