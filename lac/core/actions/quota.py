"""Disk quota (quota tools 4.x: quotacheck, quotaon/quotaoff, setquota, repquota).

Enabling remounts an ext4 filesystem with usrquota,grpquota (not persisted in /etc/fstab), creates aquota.user/aquota.group
(quotacheck -cugm) and switches enforcement on (quotaon -ug). System mounts (/, /boot, /usr, /var) are refused. Limits are
in 1 KiB blocks (setquota also accepts K/M/G/T suffixes). Reports use `repquota -O csv -p` (grace = epoch end time).
"""
from __future__ import annotations

import csv
import io
import json
import re

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv
from .groups import _existing_group, _existing_user

SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/usr", "/var"}
QUOTA_OPTS = {"usrquota", "grpquota", "quota", "usrjquota", "grpjquota"}
LIMIT_RE = re.compile(r"^\d{1,15}[KMGT]?$")
UNIT = {"": 1, "K": 1, "M": 1024, "G": 1024 ** 2, "T": 1024 ** 3}


def mounts(ex) -> list[dict]:
    """Real filesystems (ext4/xfs/ext3/ext2) with their quota mount options."""
    r = ex.run(["findmnt", "-J", "-l", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS", "-t", "ext4,ext3,ext2,xfs"])
    try:
        rows = json.loads(r.stdout or "{}").get("filesystems", [])
    except ValueError:
        return []
    for m in rows:
        opts = set((m.get("options") or "").split(","))
        m["quota_opts"] = sorted(opts & QUOTA_OPTS)
        m["system"] = m["target"] in SYSTEM_MOUNTS
    return rows


def kib(v: str) -> int:
    m = re.fullmatch(r"(\d+)([KMGT]?)", v)
    return int(m.group(1)) * UNIT[m.group(2)]


def parse_report(text: str) -> list[dict]:
    """repquota -O csv: User|Group,BlockStatus,FileStatus,BlockUsed,BlockSoftLimit,BlockHardLimit,BlockGrace,FileUsed,…"""
    rows = list(csv.reader(io.StringIO(text.strip())))
    if not rows or rows[0][0] not in ("User", "Group"):
        return []
    out = []
    for r in rows[1:]:
        if len(r) < 11:
            continue
        n = [int(x) if x.lstrip("-").isdigit() else 0 for x in r[3:11]]
        out.append({"name": r[0], "block_status": r[1], "file_status": r[2], "block_used": n[0], "block_soft": n[1],
                    "block_hard": n[2], "block_grace": n[3], "file_used": n[4], "file_soft": n[5], "file_hard": n[6],
                    "file_grace": n[7]})
    return out


def parse_state(text: str) -> dict:
    """quotaon -p MNT: 'user quota on /mnt (/dev/x) is on' per kind."""
    return {k: v == "on" for k, v in re.findall(r"^(user|group|project) quota on .* is (on|off)", text, re.M)}


def _mount(v, ctx, want_quota=None):
    v = V.abs_path(v, "mountpoint")
    m = next((x for x in mounts(ctx.executor) if x["target"] == v), None)
    if not m:
        raise V.ValidationError("mountpoint", f"{v} is not a mounted ext2/3/4 or xfs filesystem (findmnt)")
    if want_quota is True and not m["quota_opts"]:
        raise V.ValidationError("mountpoint", f"{v} is not mounted with usrquota/grpquota — enable quota first")
    return v


def _enable_target(v, ctx):
    v = _mount(v, ctx)
    m = next(x for x in mounts(ctx.executor) if x["target"] == v)
    if m["fstype"] == "xfs":
        raise V.ValidationError("mountpoint", "xfs quota must be given at mount time (uquota,gquota); remount is not supported")
    return v


def _limit(field):
    def f(v, ctx):
        v = str(v if v not in (None, "") else "0").strip().upper()
        if not LIMIT_RE.fullmatch(v):
            raise V.ValidationError(field, "a number of KiB, optionally with K/M/G/T (0 = no limit)")
        return v
    return f


def _set_name(v, ctx):
    return V.name(v, "name")   # existence is checked in _set_guards, where the kind (user or group) is known


def _kind_name(a, ctx):
    (_existing_user if a["kind"] == "user" else _existing_group)(a["name"], ctx)


def _set_guards(a, ctx):
    _kind_name(a, ctx)
    for s, h in (("block_soft", "block_hard"), ("inode_soft", "inode_hard")):
        if kib(a[h]) and kib(a[s]) > kib(a[h]):
            return [Guard("deny", T(f"{s} is larger than {h}.", f"{s} 가 {h} 보다 큽니다."))]
    return []


def _report_argv(kind, mp):
    return ["repquota", "-u" if kind == "user" else "-g", "-v", "-p", "-O", "csv", mp]


def _set_verify(a, ctx):
    want = (kib(a["block_soft"]), kib(a["block_hard"]), int(a["inode_soft"]), int(a["inode_hard"]))

    def ok(r):
        row = next((x for x in parse_report(r.stdout) if x["name"] == a["name"]), None)
        return bool(row) and (row["block_soft"], row["block_hard"], row["file_soft"], row["file_hard"]) == want
    return [Check(T(f"repquota shows the limits for {a['name']}", f"repquota 에 {a['name']} 한도 표시"),
                  _report_argv(a["kind"], a["mountpoint"]), ok, privileged=True)]


def _state_check(mp, on: bool):
    return Check(T(f"quotaon -p reports user+group quota {'on' if on else 'off'}", f"quotaon -p: 사용자·그룹 쿼터 {'켜짐' if on else '꺼짐'}"),
                 ["quotaon", "-p", mp], lambda r: (lambda s: s.get("user") is on and s.get("group") is on)(parse_state(r.stdout)),
                 privileged=True)


def _read_plan(a, ctx):
    steps = []
    for m in mounts(ctx.executor):
        if m["quota_opts"]:
            steps += [Step(["quotaon", "-p", m["target"]], ok_codes=(0, 1, 2, 3)),   # exit status = number of quota types on
                      Step(_report_argv("user", m["target"])),
                      Step(_report_argv("group", m["target"]))]
    return steps


def parse_read(steps, mounts_: list[dict]) -> dict:
    """Results of quota.read -> {mountpoint: {state, users, groups}}. Steps come in plan order: 3 per quota mount
    (remote steps carry the whole ssh command line, so the mountpoint is taken from the mount list, not from argv)."""
    out = {}
    targets = [m["target"] for m in mounts_ if m["quota_opts"]]
    for i, mp in enumerate(targets):
        part = steps[3 * i:3 * i + 3]
        if len(part) < 3:
            break
        out[mp] = {"state": parse_state(part[0].stdout), "users": parse_report(part[1].stdout), "groups": parse_report(part[2].stdout)}
    return out


register(Action(
    id="quota.read", area="storage", title=T("Read disk quotas (repquota)", "디스크 쿼터 조회 (repquota)"), risk="read",
    privileged=True, readonly=True, commands=["quotaon", "repquota"],
    summary=T("quotaon -p shows whether enforcement is on; repquota lists usage, soft/hard limits and grace per user/group.",
              "quotaon -p 로 적용 여부를, repquota 로 사용자·그룹별 사용량, soft/hard 한도, 유예 시간을 봅니다."),
    params=[], plan=_read_plan,
))

register(Action(
    id="quota.enable", area="storage", title=T("Enable user/group quota", "사용자·그룹 쿼터 켜기"), risk="medium", privileged=True,
    helper=True, commands=["mount", "quotacheck", "quotaon"],
    summary=T("mount -o remount,usrquota,grpquota; quotacheck -cugm creates aquota.user/aquota.group; quotaon -ug starts enforcement.",
              "mount -o remount,usrquota,grpquota 후 quotacheck -cugm 으로 aquota.user/aquota.group 을 만들고 quotaon -ug 로 적용합니다."),
    params=[Param("mountpoint", required=True, validate=_enable_target)],
    guards=lambda a, ctx: ([Guard("deny", T(f"{a['mountpoint']} is a system mount; practise on a separate filesystem.",
                                            f"{a['mountpoint']} 는 시스템 마운트입니다. 별도 파일시스템에서 실습하세요."))]
                           if a["mountpoint"] in SYSTEM_MOUNTS else
                           [Guard("confirm", T("The remount is not written to /etc/fstab: after a reboot quota is off until enabled again.",
                                               "remount 는 /etc/fstab 에 기록되지 않습니다. 재부팅 후에는 다시 켜야 합니다."))]),
    plan=lambda a, ctx: [Step(["mount", "-o", "remount,usrquota,grpquota", a["mountpoint"]]),
                         Step(["quotacheck", "-cugm", a["mountpoint"]], timeout=600),
                         Step(["quotaon", "-ug", a["mountpoint"]])],
    remote=same_argv(lambda a, ctx: [Step(["mount", "-o", "remount,usrquota,grpquota", a["mountpoint"]]),
                                     Step(["quotacheck", "-cugm", a["mountpoint"]], timeout=600),
                                     Step(["quotaon", "-ug", a["mountpoint"]])]),
    verify=lambda a, ctx: [Check(T("findmnt shows usrquota,grpquota", "findmnt 에 usrquota,grpquota 표시"),
                                 ["findmnt", "-n", "-o", "OPTIONS", a["mountpoint"]],
                                 lambda r: {"usrquota", "grpquota"} <= set(r.stdout.strip().split(","))),
                           _state_check(a["mountpoint"], True)],
))

register(Action(
    id="quota.disable", area="storage", title=T("Turn quota enforcement off", "쿼터 적용 끄기"), risk="medium", privileged=True,
    helper=True, commands=["quotaoff"], summary=T("quotaoff -ug stops enforcing limits (the limits stay in aquota.*).",
                                                  "quotaoff -ug 는 한도 적용을 멈춥니다 (한도 값은 aquota.* 에 남음)."),
    params=[Param("mountpoint", required=True, validate=lambda v, c: _mount(v, c, want_quota=True))],
    guards=lambda a, ctx: [Guard("confirm", T("Users can then exceed their limits.", "사용자가 한도를 넘어 쓸 수 있게 됩니다."))],
    plan=lambda a, ctx: [Step(["quotaoff", "-ug", a["mountpoint"]])],
    remote=same_argv(lambda a, ctx: [Step(["quotaoff", "-ug", a["mountpoint"]])]),
    verify=lambda a, ctx: [_state_check(a["mountpoint"], False)],
))

register(Action(
    id="quota.set", area="storage", title=T("Set quota limits", "쿼터 한도 설정"), risk="medium", privileged=True, helper=True,
    commands=["setquota", "repquota"],
    summary=T("setquota -u|-g NAME block-soft block-hard inode-soft inode-hard MOUNT (blocks in KiB, 0 = no limit).",
              "setquota -u|-g 이름 블록soft 블록hard 아이노드soft 아이노드hard 마운트 (블록은 KiB, 0 = 무제한)."),
    params=[Param("kind", kind="choice", choices=["user", "group"], default="user"),
            Param("name", required=True, validate=_set_name),
            Param("mountpoint", required=True, validate=lambda v, c: _mount(v, c, want_quota=True)),
            Param("block_soft", default="0", validate=_limit("block_soft")),
            Param("block_hard", default="0", validate=_limit("block_hard")),
            Param("inode_soft", kind="int", default=0, validate=lambda v, c: str(V.int_range(v, 0, 10 ** 12, "inode_soft"))),
            Param("inode_hard", kind="int", default=0, validate=lambda v, c: str(V.int_range(v, 0, 10 ** 12, "inode_hard")))],
    guards=_set_guards,
    plan=lambda a, ctx: [Step(["setquota", "-u" if a["kind"] == "user" else "-g", a["name"], a["block_soft"], a["block_hard"],
                               str(a["inode_soft"]), str(a["inode_hard"]), a["mountpoint"]])],
    remote=same_argv(lambda a, ctx: [Step(["setquota", "-u" if a["kind"] == "user" else "-g", a["name"], a["block_soft"],
                                           a["block_hard"], str(a["inode_soft"]), str(a["inode_hard"]), a["mountpoint"]])]),
    verify=_set_verify,
))
