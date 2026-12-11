"""Swap: swap files (dd → chmod 600 → mkswap → swapon, optional /etc/fstab line), swapon / swapoff, removal.

State from `swapon --show --bytes --raw` (what the kernel uses) and /etc/fstab (what comes back at boot). A swap partition is
made with storage.format fstype=swap (mkswap). Turning off a swap that LAC did not create (e.g. the installer's /swapfile)
needs the path retyped: the kernel must move its pages back into RAM first.
"""
from __future__ import annotations

import os

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step
from .storage import FSTAB, fstab_entries

SHOW = ["swapon", "--show=NAME,TYPE,SIZE,USED,PRIO", "--bytes", "--raw", "--noheadings"]   # -o would be --options


def active(ex) -> list[dict]:
    out = []
    for ln in ex.run(SHOW).stdout.splitlines():
        f = ln.split()
        if len(f) >= 5:
            out.append({"name": f[0].replace("\\x20", " "), "type": f[1], "size": int(f[2]), "used": int(f[3]), "prio": int(f[4])})
    return out


def state(ex) -> dict:
    act = {s["name"]: s for s in active(ex)}
    fst = [e for e in fstab_entries(ex) if e["fstype"] == "swap"]
    mem = {}
    try:
        for ln in ex.read_text("/proc/meminfo").splitlines():
            k, v = ln.split(":", 1)
            if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                mem[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    try:
        swappiness = int(ex.read_text("/proc/sys/vm/swappiness").strip())
    except (OSError, ValueError):
        swappiness = None
    return {"active": list(act.values()), "fstab": fst, "mem": mem, "swappiness": swappiness,
            "_note": "swapon --show (kernel), /etc/fstab (boot), /proc/meminfo, /proc/sys/vm/swappiness"}


def _mid(path: str) -> str:
    return "swap" + path.replace("/", "-")


def _lac_made(ex, path) -> bool:
    return any(e["lac"] and e["source"] == path for e in fstab_entries(ex)) or os.path.basename(path).startswith("lac-")


def _new_file(v, ctx):
    v = V.abs_path(v, "path")
    if ctx.executor.exists(v):
        raise V.ValidationError("path", f"{v} already exists")
    parent = os.path.dirname(v)
    if not ctx.executor.is_dir(parent):
        raise V.ValidationError("path", f"folder {parent} does not exist")
    if any(v.startswith(p) for p in ("/proc/", "/sys/", "/dev/", "/run/", "/tmp/")):
        raise V.ValidationError("path", "not on a pseudo or temporary filesystem (/proc, /sys, /dev, /run, /tmp)")
    return v


def _size(v, ctx):
    v = int(v)
    if not 16 <= v <= 65536:
        raise V.ValidationError("size_mb", "16 – 65536 MiB")
    return v


def _create_guards(a, ctx):
    free = ctx.executor.disk_usage(os.path.dirname(a["path"])).get("free", 0)
    if a["size_mb"] * 1048576 > free * 0.9:
        return [Guard("deny", T(f"Only {free // 1048576} MiB free on that filesystem.", f"그 파일시스템의 여유 공간이 {free // 1048576} MiB 뿐입니다."))]
    return [Guard("confirm", T(f"Writes {a['size_mb']} MiB of zeros to {a['path']} and turns it on as swap"
                               + (", plus a line in /etc/fstab." if a["persist"] else "."),
                               f"{a['path']} 에 0 을 {a['size_mb']} MiB 쓰고 스왑으로 켭니다" + (", /etc/fstab 에도 줄을 추가합니다." if a["persist"] else ".")))]


def _fstab_step(ctx, path, present: bool):
    blk = f"{path}  none  swap  sw  0  0" if present else None
    check = ["findmnt", "--verify", "--tab-file", "%s"]
    if getattr(ctx.executor, "remote", False):
        return managed.remote_step(ctx, FSTAB, _mid(path), blk, validate=check, backup=False)
    return managed.step(ctx, FSTAB, _mid(path), blk, validate=check)


def _create_plan(a, ctx):
    p = a["path"]
    argvs = [["dd", "if=/dev/zero", f"of={p}", "bs=1M", f"count={a['size_mb']}", "status=none"],
             ["chmod", "600", "--", p], ["mkswap", "--", p], ["swapon", "--", p]]
    if getattr(ctx.executor, "remote", False):
        return [command_step(ctx, x, become=True) for x in argvs] + ([_fstab_step(ctx, p, True)] if a["persist"] else [])
    notes = [T("a swap file must be fully allocated (no holes), so dd writes zeros", "스왑 파일은 빈 곳 없이 할당돼야 하므로 dd 로 0 을 씁니다"),
             T("only root may read swap: it can hold any process's memory", "스왑에는 모든 프로세스의 메모리가 담길 수 있어 root 만 읽게 합니다"),
             T("write the swap signature", "스왑 서명을 씁니다"), T("the kernel starts using it", "커널이 사용을 시작합니다")]
    return [Step(x, note=n, timeout=1800) for x, n in zip(argvs, notes)] + ([_fstab_step(ctx, p, True)] if a["persist"] else [])


def _listed(path, present=True):
    return Check(T(f"swapon --show {'lists' if present else 'no longer lists'} {path}", f"swapon --show 에 {path} {'표시' if present else '없음'}"),
                 SHOW, lambda r: any(ln.split()[:1] == [path] for ln in r.stdout.splitlines()) == present)


def _in_fstab(path, present=True):
    return Check(T(f"/etc/fstab {'has' if present else 'has no'} a swap line for {path}", f"/etc/fstab 에 {path} 스왑 줄 {'있음' if present else '없음'}"),
                 ["findmnt", "--fstab", "-n", "-o", "SOURCE,FSTYPE"],
                 lambda r: any(ln.split() == [path, "swap"] for ln in r.stdout.splitlines()) == present)


register(Action(
    id="swap.file_create", area="storage", title=T("Create swap file", "스왑 파일 만들기"), risk="medium", privileged=True, helper=True,
    commands=["dd", "chmod", "mkswap", "swapon", "findmnt"],
    summary=T("dd if=/dev/zero of=FILE bs=1M count=N; chmod 600 FILE; mkswap FILE; swapon FILE — and FILE none swap sw 0 0 in "
              "/etc/fstab to keep it after a reboot.",
              "dd if=/dev/zero of=파일 bs=1M count=N; chmod 600 파일; mkswap 파일; swapon 파일 — 재부팅 후에도 쓰려면 /etc/fstab 에 "
              "파일 none swap sw 0 0 을 추가합니다."),
    params=[Param("path", kind="path", required=True, validate=_new_file), Param("size_mb", kind="int", default=256, validate=_size),
            Param("persist", kind="bool", default=False)],
    guards=_create_guards, plan=_create_plan, remote=_create_plan,
    verify=lambda a, ctx: [_listed(a["path"]), Check(T("mode 600, owner root", "권한 600, 소유자 root"), ["stat", "-c", "%a %U", a["path"]],
                                                     lambda r: r.stdout.split() == ["600", "root"])] + ([_in_fstab(a["path"])] if a["persist"] else []),
))


def _swap_target(active_wanted: bool | None):
    def f(v, ctx):
        v = V.abs_path(v, "path")
        names = {s["name"] for s in active(ctx.executor)}
        if active_wanted is True and v not in names:
            raise V.ValidationError("path", f"{v} is not active swap (swapon --show)")
        if active_wanted is False and v in names:
            raise V.ValidationError("path", f"{v} is in use as swap — swapoff first")
        if not ctx.executor.exists(v):
            raise V.ValidationError("path", f"{v} does not exist")
        return v
    return f


register(Action(
    id="swap.on", area="storage", title=T("Turn swap on", "스왑 켜기"), risk="low", privileged=True, helper=True, commands=["swapon"],
    summary=T("swapon FILE|DEVICE starts using a prepared swap area (made by mkswap).", "swapon 파일|장치 는 mkswap 으로 준비된 스왑 영역을 사용하기 시작합니다."),
    params=[Param("path", kind="path", required=True, validate=_swap_target(False))],
    plan=lambda a, ctx: [Step(["swapon", "--", a["path"]])],
    remote=lambda a, ctx: [command_step(ctx, ["swapon", "--", a["path"]], become=True)],
    verify=lambda a, ctx: [_listed(a["path"])],
))


register(Action(
    id="swap.off", area="storage", title=T("Turn swap off", "스왑 끄기"), risk="medium", privileged=True, helper=True, commands=["swapoff"],
    summary=T("swapoff moves the pages stored there back into RAM, then stops using it; it fails if RAM is too small.",
              "swapoff 는 그 안의 페이지를 RAM 으로 되돌린 뒤 사용을 멈춥니다. RAM 이 모자라면 실패합니다."),
    params=[Param("path", kind="path", required=True, validate=_swap_target(True))],
    guards=lambda a, ctx: [] if _lac_made(ctx.executor, a["path"]) else [Guard("retype", T(
        f"{a['path']} was not created by LAC (system swap). Its pages move back into RAM.",
        f"{a['path']} 는 LAC 가 만든 것이 아닙니다 (시스템 스왑). 그 페이지가 RAM 으로 돌아옵니다."), retype=a["path"])],
    plan=lambda a, ctx: [Step(["swapoff", "--", a["path"]], timeout=1800)],
    remote=lambda a, ctx: [command_step(ctx, ["swapoff", "--", a["path"]], become=True)],
    verify=lambda a, ctx: [_listed(a["path"], False)],
))


def _rm_file(v, ctx):
    v = _swap_target(False)(v, ctx)
    if not _lac_made(ctx.executor, v):
        raise V.ValidationError("path", "only swap files created by LAC (lac-… name or a LAC /etc/fstab line) can be removed here")
    if ctx.executor.stat(v).get("type") != "file":
        raise V.ValidationError("path", f"{v} is not a file")
    return v


def _rm_plan(a, ctx):
    lac_line = any(e["lac"] and e["source"] == a["path"] for e in fstab_entries(ctx.executor))
    rm = ["rm", "-f", "--", a["path"]]
    if getattr(ctx.executor, "remote", False):
        return ([_fstab_step(ctx, a["path"], False)] if lac_line else []) + [command_step(ctx, rm, become=True)]
    return ([_fstab_step(ctx, a["path"], False)] if lac_line else []) + [Step(rm)]


register(Action(
    id="swap.file_remove", area="storage", title=T("Delete swap file", "스왑 파일 삭제"), risk="medium", privileged=True, helper=True,
    commands=["rm", "findmnt"], summary=T("Removes the LAC /etc/fstab line (if any) and the file; turn it off first.",
                                          "LAC /etc/fstab 줄(있으면)과 파일을 지웁니다. 먼저 꺼야 합니다."),
    params=[Param("path", kind="path", required=True, validate=_rm_file)],
    guards=lambda a, ctx: [Guard("confirm", T(f"Delete {a['path']}.", f"{a['path']} 를 삭제합니다."))],
    plan=_rm_plan, remote=_rm_plan,
    verify=lambda a, ctx: [Check(T("file gone", "파일 없음"), ["test", "-e", a["path"]], lambda r: r.returncode != 0), _in_fstab(a["path"], False)],
))
