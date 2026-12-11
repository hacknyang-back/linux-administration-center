"""File explorer read model: listing with permission analysis ('can read / can change / why not')."""
from __future__ import annotations

import os

from .. import policy


def _perm_info(ex, e: dict, app_user: str, app_groups: set[str]) -> dict:
    path = e["path"]
    readable = ex.access(path, "r")
    writable_parent = ex.access(os.path.dirname(path) or "/", "w")
    own = e["owner"] == app_user
    reasons = []
    if policy.hard_denied(path):
        reasons.append("protected")
    can_chmod_direct = own
    if not own:
        reasons.append("not_owner")
    return {"readable": readable, "writable": ex.access(path, "w"), "owner_is_app": own,
            "change_direct": can_chmod_direct and not policy.hard_denied(path),
            "change_via_helper": not policy.hard_denied(path),
            "delete_direct": writable_parent and not policy.hard_denied(path),
            "reasons": reasons, "in_group": e["group"] in app_groups}


def listing(ex, path: str, app_user: str, app_groups: set[str], show_hidden: bool = True) -> dict:
    path = os.path.normpath(path) or "/"
    st = ex.stat(path, follow=True)
    if st["type"] != "dir":
        raise NotADirectoryError(path)
    if not ex.access(path, "r") or not ex.access(path, "x"):
        return {"path": path, "parent": os.path.dirname(path) if path != "/" else None, "entries": [],
                "self": st | _perm_info(ex, st, app_user, app_groups), "error": "permission_denied"}
    entries = []
    for e in ex.list_dir(path):
        if not show_hidden and e["name"].startswith("."):
            continue
        e.update(_perm_info(ex, e, app_user, app_groups))
        e["special"] = {"setuid": e["mode_symbolic"][3] in "sS", "setgid": e["mode_symbolic"][6] in "sS",
                        "sticky": e["mode_symbolic"][9] in "tT"}
        entries.append(e)
    entries.sort(key=lambda x: (not (x["type"] == "dir" or x.get("link_is_dir")), x["name"].lower()))
    me = dict(st)
    me.update(_perm_info(ex, st, app_user, app_groups))
    return {"path": path, "parent": os.path.dirname(path) if path != "/" else None, "entries": entries, "self": me}


def detail(ex, path: str, app_user: str, app_groups: set[str]) -> dict:
    st = ex.stat(path)
    st.update(_perm_info(ex, st, app_user, app_groups))
    r = ex.run(["stat", "--", path])
    st["stat_output"] = r.stdout
    r = ex.run(["ls", "-ld", "--", path])
    st["ls_output"] = r.stdout.strip()
    r = ex.run(["getfacl", "-p", "--", path])
    st["acl"] = r.stdout.strip() if r.returncode == 0 else None
    if st["acl"]:
        from ..actions.acl import parse
        st["acl_entries"] = parse(st["acl"])
    if st["type"] == "file":
        r = ex.run(["file", "-b", "--", path])
        st["file_type"] = r.stdout.strip() if r.returncode == 0 else ""
    return st
