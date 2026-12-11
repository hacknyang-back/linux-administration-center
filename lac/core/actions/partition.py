"""Partitions with parted: partition table (mklabel gpt|msdos), add (mkpart), remove (rm).

The system disk (anything carrying /, /boot, /usr, /var, /home or swap) is always refused; a partition that is mounted, or a
RAID/LVM member, cannot be removed. lsblk gives the tree and PTTYPE; /sys/class/block/NAME/{partition,start} gives the
partition number and start sector (512-byte units) without root.
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv
from .lvm_raid import _root_disks, device_problem
from .storage import _flatten, lsblk

POS_RE = re.compile(r"\d+(\.\d+)?(MiB|GiB|MB|GB|%)")


def _find(ctx, v):
    devs = lsblk(ctx.executor)
    return devs, next((d for d in _flatten(devs) if d.get("path") == v), None)


def _disk(empty: bool):
    def f(v, ctx):
        v = V.block_device(v, "device")
        devs, d = _find(ctx, v)
        if not d or d.get("type") not in ("disk", "loop"):
            raise V.ValidationError("device", f"{v}: not a disk or loop device (lsblk)")
        if v in _root_disks(devs):
            raise V.ValidationError("device", f"{v} is the system disk — refused")
        if str(d.get("ro")) in ("1", "True", "true"):
            raise V.ValidationError("device", f"{v} is read-only")
        if empty and (d.get("children") or d.get("fstype")):
            raise V.ValidationError("device", f"{v} is in use ({d.get('fstype') or 'has partitions'}); remove them first")
        if not empty and not d.get("pttype"):
            raise V.ValidationError("device", f"{v} has no partition table yet (create one first)")
        if not empty and d.get("fstype"):
            raise V.ValidationError("device", f"{v} holds a {d['fstype']} directly, not partitions")
        return v
    return f


def _pos(field):
    def f(v, ctx):
        v = str(v).strip()
        if not POS_RE.fullmatch(v):
            raise V.ValidationError(field, "e.g. 1MiB, 200MiB, 1GiB, 100%")
        return v
    return f


def part_info(ex, name: str) -> dict:
    """partition number and start (bytes) from sysfs."""
    try:
        return {"number": int(ex.read_text(f"/sys/class/block/{name}/partition").strip()),
                "start": int(ex.read_text(f"/sys/class/block/{name}/start").strip()) * 512}
    except (OSError, ValueError):
        return {}


def _partition(v, ctx):
    v = V.block_device(v, "partition")
    devs, d = _find(ctx, v)
    if not d or d.get("type") != "part":
        raise V.ValidationError("partition", f"{v}: not a partition (lsblk)")
    why = device_problem(v, devs)
    if why:
        raise V.ValidationError("partition", why)
    return v


def _parent(ctx, part) -> str:
    _, d = _find(ctx, part)
    return f"/dev/{d.get('pkname')}" if d and d.get("pkname") else ""


def _count(ctx, disk) -> int:
    _, d = _find(ctx, disk)
    return len([c for c in (d or {}).get("children") or [] if c.get("type") == "part"])


def _settle(argv):
    return [Step(argv), Step(["udevadm", "settle"], note=T("wait until udev has created the device nodes", "udev 가 장치 파일을 만들 때까지 대기"))]


register(Action(
    id="part.mklabel", area="storage", title=T("Create partition table", "파티션 테이블 만들기"), risk="critical", privileged=True,
    helper=True, commands=["parted", "lsblk"],
    summary=T("parted -s DISK mklabel gpt|msdos writes an empty partition table. GPT is the modern default (up to 128 partitions, "
              "disks over 2 TiB); msdos (MBR) is the old BIOS layout with 4 primary partitions.",
              "parted -s 디스크 mklabel gpt|msdos 는 빈 파티션 테이블을 씁니다. GPT 가 현재 기본 (파티션 128개, 2 TiB 초과 디스크), "
              "msdos(MBR) 는 주 파티션 4개의 예전 BIOS 방식입니다."),
    params=[Param("device", required=True, validate=_disk(True)), Param("label", kind="choice", choices=["gpt", "msdos"], default="gpt")],
    guards=lambda a, ctx: [Guard("retype", T(f"Writes a new, empty partition table on {a['device']}.", f"{a['device']} 에 새 빈 파티션 테이블을 씁니다."),
                                 retype=a["device"])],
    plan=lambda a, ctx: _settle(["parted", "-s", "--", a["device"], "mklabel", a["label"]]),
    remote=same_argv(lambda a, ctx: _settle(["parted", "-s", "--", a["device"], "mklabel", a["label"]])),
    verify=lambda a, ctx: [Check(T(f"lsblk: partition table {a['label'].replace('msdos', 'dos')}", f"lsblk: 파티션 테이블 {a['label'].replace('msdos', 'dos')}"),
                                 ["lsblk", "-dn", "-o", "PTTYPE", a["device"]], lambda r: r.stdout.strip() == a["label"].replace("msdos", "dos"))],
))


register(Action(
    id="part.add", area="storage", title=T("Add partition", "파티션 추가"), risk="medium", privileged=True, helper=True,
    commands=["parted", "lsblk"],
    summary=T("parted -s -a optimal DISK mkpart primary START END adds a partition aligned for performance; END 100% means up "
              "to the end of the disk. Then mkfs formats it and mount / fstab use it.",
              "parted -s -a optimal 디스크 mkpart primary 시작 끝 은 성능에 맞게 정렬된 파티션을 추가합니다. 끝 100% 는 디스크 끝까지. "
              "그다음 mkfs 로 포맷하고 mount / fstab 으로 씁니다."),
    params=[Param("device", required=True, validate=_disk(False)), Param("start", default="1MiB", validate=_pos("start")),
            Param("end", default="100%", validate=_pos("end"))],
    plan=lambda a, ctx: _settle(["parted", "-s", "-a", "optimal", "--", a["device"], "mkpart", "primary", a["start"], a["end"]]),
    remote=same_argv(lambda a, ctx: _settle(["parted", "-s", "-a", "optimal", "--", a["device"], "mkpart", "primary", a["start"], a["end"]])),
    verify=lambda a, ctx: [Check(T("lsblk shows one more partition", "lsblk 에 파티션이 하나 늘어남"),
                                              ["lsblk", "-nr", "-o", "TYPE", a["device"]],
                                              lambda r, n=_count(ctx, a["device"]): r.stdout.split().count("part") == n + 1)],
))


register(Action(
    id="part.remove", area="storage", title=T("Delete partition", "파티션 삭제"), risk="critical", privileged=True, helper=True,
    commands=["parted", "lsblk"],
    summary=T("parted -s DISK rm NUMBER deletes the partition entry; the data on it is no longer reachable.",
              "parted -s 디스크 rm 번호 는 파티션 항목을 지웁니다. 그 안의 데이터에는 더 이상 접근할 수 없습니다."),
    params=[Param("partition", required=True, validate=_partition)],
    guards=lambda a, ctx: [Guard("retype", T(f"Delete {a['partition']} and everything on it.", f"{a['partition']} 와 그 안의 모든 데이터를 지웁니다."),
                                 retype=a["partition"])],
    plan=lambda a, ctx: _settle(["parted", "-s", "--", _parent(ctx, a["partition"]), "rm",
                                 str(part_info(ctx.executor, a["partition"].rsplit("/", 1)[1]).get("number", "?"))]),
    remote=same_argv(lambda a, ctx: _settle(["parted", "-s", "--", _parent(ctx, a["partition"]), "rm",
                                             str(part_info(ctx.executor, a["partition"].rsplit("/", 1)[1]).get("number", "?"))])),
    verify=lambda a, ctx: [Check(T("lsblk no longer lists it", "lsblk 에서 사라짐"), ["lsblk", "-n", "-o", "NAME", a["partition"]],
                                 lambda r: r.returncode != 0 or not r.stdout.strip(), retries=3)],
))
