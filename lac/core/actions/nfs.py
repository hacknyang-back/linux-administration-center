"""NFS server exports (exports(5), exportfs(8)) and NFS client mounts.

Exports added by LAC live as managed blocks in /etc/exports.d/lac.exports (one block per exported path); exports the
admin wrote in /etc/exports stay untouched and are shown too. `exportfs -ra` re-syncs /var/lib/nfs/etab with the files;
`exportfs -v` (root) is what the server really exports and is used for verification.
"""
from __future__ import annotations

import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv

LAC_FILE = "/etc/exports.d/lac.exports"
CLIENT_RE = re.compile(r"^(\*|[A-Za-z0-9*?.][A-Za-z0-9*?.-]{0,252}|[0-9.]{7,15}(/\d{1,2})?|[0-9a-fA-F:]{2,39}(/\d{1,3})?|@[A-Za-z0-9_-]+)$")
SYSTEM = {"/", "/etc", "/boot", "/root", "/usr", "/var", "/bin", "/sbin", "/lib", "/proc", "/sys", "/dev", "/run"}


def _dir(v, ctx):
    v = V.abs_path(v, "path").rstrip("/") or "/"
    try:
        is_dir = ctx.executor.stat(v)["type"] == "dir"
    except OSError:
        is_dir = False
    if " " in v or not is_dir:
        raise V.ValidationError("path", f"{v} is not an existing directory (no spaces)")
    return v


def _clients(v, ctx):
    items = v if isinstance(v, list) else str(v or "").replace(",", " ").split()
    if not items:
        raise V.ValidationError("clients", "at least one client (host, IP, network/prefix or *)")
    for c in items:
        if not CLIENT_RE.fullmatch(c):
            raise V.ValidationError("clients", f"'{c}' is not a host, IP, network/prefix, @netgroup or *")
    return items


def options(a) -> str:
    return ",".join([a["access"], "sync" if a["sync"] else "async", a["squash"], "no_subtree_check"])


def line(a) -> str:
    """exports(5): no space between a client and its (options)."""
    return a["path"] + " " + " ".join(f"{c}({options(a)})" for c in a["clients"])


def _mid(path):
    return f"nfs {path}"


def parse_exportfs(text: str) -> list[dict]:
    """exportfs -v: '/srv/x  \t192.168.0.0/24(sync,wdelay,…)' — long paths put the client on the next line."""
    out, cur = [], None
    for ln in text.splitlines():
        if not ln.strip():
            continue
        m = re.match(r"^(/\S*)\s*(.*)$", ln)
        if m:
            cur = m.group(1)
            rest = m.group(2).strip()
        else:
            rest = ln.strip()
        for cm in re.finditer(r"(\S+?)\(([^)]*)\)", rest):
            out.append({"path": cur, "client": cm.group(1), "options": cm.group(2).split(",")})
    return out


def parse_exports_file(text: str) -> list[dict]:
    out = []
    for ln in text.splitlines():
        s = ln.split("#")[0].strip()
        if s.startswith("/"):
            path, *rest = s.split()
            out.append({"path": path, "clients": rest})
    return out


def _exportfs_check(a, present: bool):
    def ok(r):
        hits = [e for e in parse_exportfs(r.stdout) if e["path"] == a["path"]]
        return bool(hits) if present else not hits
    return Check(T(f"exportfs -v {'lists' if present else 'no longer lists'} {a['path']}",
                   f"exportfs -v 에 {a['path']} {'표시' if present else '없음'}"), ["exportfs", "-v"], ok, privileged=True)


def _needs_server(v, ctx):
    if not ctx.executor.which("exportfs"):
        raise V.ValidationError("path", "nfs-kernel-server is not installed (exportfs missing)")
    return _dir(v, ctx)


def _add_plan(a, ctx):
    return [Step(["mkdir", "-p", "/etc/exports.d"]), managed.step(ctx, LAC_FILE, _mid(a["path"]), line(a)), Step(["exportfs", "-ra"])]


def _add_remote(a, ctx):
    run = same_argv(lambda a, c: [Step(["mkdir", "-p", "/etc/exports.d"]), Step(["exportfs", "-ra"])])(a, ctx)
    return [run[0], managed.remote_step(ctx, LAC_FILE, _mid(a["path"]), line(a)), run[1]]


register(Action(
    id="nfs.export_add", area="services", title=T("Add / change NFS export", "NFS 공유(export) 추가·변경"), risk="medium",
    privileged=True, helper=True, commands=["exportfs"],
    summary=T("Adds 'PATH CLIENT(options)' to /etc/exports.d/lac.exports and runs exportfs -ra so the server exports it.",
              "/etc/exports.d/lac.exports 에 '경로 클라이언트(옵션)' 를 쓰고 exportfs -ra 로 실제 공유에 반영합니다."),
    params=[Param("path", kind="path", required=True, validate=_needs_server),
            Param("clients", kind="list", required=True, validate=_clients),
            Param("access", kind="choice", choices=["ro", "rw"], default="ro"),
            Param("sync", kind="bool", default=True),
            Param("squash", kind="choice", choices=["root_squash", "no_root_squash", "all_squash"], default="root_squash")],
    guards=lambda a, ctx: ([Guard("deny", T(f"{a['path']} is a system directory; export a dedicated directory.",
                                            f"{a['path']} 는 시스템 디렉터리입니다. 전용 디렉터리를 공유하세요."))] if a["path"] in SYSTEM else
                           [Guard("confirm", T("no_root_squash lets root on the client act as root on these files.",
                                               "no_root_squash 는 클라이언트의 root 가 이 파일들에 root 로 접근하게 합니다."))]
                           if a["squash"] == "no_root_squash" else []),
    plan=_add_plan, remote=_add_remote,
    cli=lambda a: [f"echo '{line(a)}' | sudo tee -a {LAC_FILE}", "sudo exportfs -ra", "sudo exportfs -v"],
    verify=lambda a, ctx: [_exportfs_check(a, True)],
))


def _rm_plan(a, ctx):
    return [managed.step(ctx, LAC_FILE, _mid(a["path"]), None), Step(["exportfs", "-ra"])]


def _rm_remote(a, ctx):
    return [managed.remote_step(ctx, LAC_FILE, _mid(a["path"]), None)] + same_argv(lambda a, c: [Step(["exportfs", "-ra"])])(a, ctx)


register(Action(
    id="nfs.export_remove", area="services", title=T("Remove NFS export", "NFS 공유 삭제"), risk="medium", privileged=True,
    helper=True, commands=["exportfs"],
    summary=T("Removes the LAC export of PATH from /etc/exports.d/lac.exports and runs exportfs -ra (clients lose access).",
              "/etc/exports.d/lac.exports 에서 그 경로의 공유를 지우고 exportfs -ra 를 실행합니다 (클라이언트 접근 끊김)."),
    params=[Param("path", kind="path", required=True, validate=lambda v, c: V.abs_path(v, "path").rstrip("/") or "/")],
    guards=lambda a, ctx: [Guard("confirm", T("Clients that mounted this export get errors (stale file handle).",
                                              "이 공유를 마운트한 클라이언트는 오류(stale file handle)가 납니다."))],
    plan=_rm_plan, remote=_rm_remote,
    cli=lambda a: [f"sudoedit {LAC_FILE}   # delete the line for {a['path']}", "sudo exportfs -ra"],
    verify=lambda a, ctx: [_exportfs_check(a, False)],
))


# ---------------------------------------------------------------- client side
HOST_RE = re.compile(r"^[A-Za-z0-9.][A-Za-z0-9.-]{0,252}$|^[0-9a-fA-F:]{2,39}$")     # never a leading "-": mount would read it as an option


def _host(v, ctx):
    if not HOST_RE.fullmatch(v or ""):
        raise V.ValidationError("server", "host name or IP address")
    return v


def _mp(v, ctx):
    v = V.abs_path(v, "mountpoint")
    if not re.match(r"^/(mnt|media|srv)/", v):
        raise V.ValidationError("mountpoint", "use a directory under /mnt, /media or /srv")
    r = ctx.executor.run(["findmnt", "-n", v])
    if r.returncode == 0:
        raise V.ValidationError("mountpoint", f"{v} is already a mount point")
    return v


def _mount_plan(a, ctx):
    opts = f"vers={a['version']},{'ro' if a['readonly'] else 'rw'},soft,timeo=50"
    return [Step(["mkdir", "-p", a["mountpoint"]]),
            Step(["mount", "-t", "nfs", "-o", opts, f"{a['server']}:{a['export']}", a["mountpoint"]], timeout=60)]


register(Action(
    id="nfs.mount", area="storage", title=T("Mount an NFS export (client)", "NFS 공유 마운트 (클라이언트)"), risk="low",
    privileged=True, helper=True, commands=["mount", "findmnt"],
    summary=T("mount -t nfs SERVER:/PATH /mnt/DIR attaches a remote export (not written to /etc/fstab).",
              "mount -t nfs 서버:/경로 /mnt/디렉터리 로 원격 공유를 붙입니다 (/etc/fstab 에는 기록하지 않음)."),
    params=[Param("server", required=True, validate=_host),
            Param("export", kind="path", required=True, validate=lambda v, c: V.abs_path(v, "export")),
            Param("mountpoint", kind="path", required=True, validate=_mp),
            Param("version", kind="choice", choices=["4", "3"], default="4"),
            Param("readonly", kind="bool", default=False)],
    plan=_mount_plan, remote=same_argv(_mount_plan),
    verify=lambda a, ctx: [Check(T("findmnt shows the NFS mount", "findmnt 에 NFS 마운트 표시"),
                                 ["findmnt", "-n", "-o", "SOURCE,FSTYPE,OPTIONS", a["mountpoint"]],
                                 lambda r: r.returncode == 0 and f"{a['server']}:{a['export']}" in r.stdout and " nfs" in r.stdout)],
))


register(Action(
    id="nfs.read", area="services", title=T("Read NFS exports (exportfs -v)", "NFS 공유 조회 (exportfs -v)"), risk="read",
    privileged=True, readonly=True, commands=["exportfs"],
    summary=T("exportfs -v shows what the NFS server exports right now, with the effective options.",
              "exportfs -v 는 NFS 서버가 지금 실제로 공유 중인 경로와 적용 옵션을 보여줍니다."),
    params=[], plan=lambda a, ctx: [Step(["exportfs", "-v"])],
))
