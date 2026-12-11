"""LVM2 (pvs/vgs/lvs, pvcreate/vgcreate/lvcreate/lvextend/…) and Linux software RAID (mdadm, /proc/mdstat).

Data safety: every member device must exist (lsblk), have nothing mounted below it and must not be on the disk that
holds "/". Creating a PV/array or removing an LV/array asks the admin to retype the name. Shrinking (lvreduce) is not
offered. raid.persist records an array in /etc/mdadm/mdadm.conf (ARRAY line + update-initramfs) so it is assembled under
the same name at boot; without it the kernel's superblock scan may name it /dev/md127.
"""
from __future__ import annotations

import json
import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step, same_argv
from .storage import _flatten, _subtree_mounts, find_dev, lsblk

NAME_RE = re.compile(r"[A-Za-z0-9+_][A-Za-z0-9+_.-]{0,62}")          # lvm(8): VG/LV names
SIZE_RE = re.compile(r"\+?[0-9]+(\.[0-9]+)?[KMGTkmgt]")                # lvcreate -L 100M / lvextend -L +50M
MD_RE = re.compile(r"/dev/md[0-9]{1,3}")
RAID_LEVELS = {"0": 2, "1": 2, "5": 3, "6": 4, "10": 2}                 # minimum member count per level


def _name(field):
    def f(v, ctx):
        v = str(v).strip()
        if not NAME_RE.fullmatch(v) or v in (".", "..") or v.startswith("snapshot") or v.startswith("pvmove"):
            raise V.ValidationError(field, "letters, digits, + _ . - (lvm(8) naming rules)")
        return v
    return f


def _size(v, ctx):
    v = str(v).strip()
    if not SIZE_RE.fullmatch(v):
        raise V.ValidationError("size", "number + unit, e.g. 100M, 1G, +50M")
    return v


def _root_disks(devs) -> set[str]:
    """Top-level disks that carry a system mount anywhere below them (the OS disk)."""
    out = set()
    for d in devs:
        if any(m in ("/", "/boot", "/boot/efi", "/usr", "/var", "/home") or m.startswith("[SWAP]") for m in _subtree_mounts(d)):
            out.add(d.get("path"))
    return out


def device_problem(v: str, devs, allow_member=False) -> str | None:
    """Why block device v must not be used for a new RAID/PV (None = usable). Shared by validators and the UI candidates."""
    hit = next((d for d in _flatten(devs) if d.get("path") == v), None)
    if not hit:
        return f"{v}: block device not found (lsblk)"
    top = hit
    while top.get("_parent"):
        top = next(d for d in _flatten(devs) if d.get("path") == top["_parent"])
    if top.get("path") in _root_disks(devs):
        return f"{v} is on the system disk {top['path']} — refused"
    if _subtree_mounts(hit):
        return f"{v} (or a device on it) is mounted: {', '.join(_subtree_mounts(hit))}"
    if hit.get("type") in ("rom",) or (hit.get("type") == "loop" and hit.get("fstype") == "squashfs"):
        return f"{v} is a {hit.get('fstype') or hit.get('type')} device"
    if not allow_member and (hit.get("children") or hit.get("fstype") in ("linux_raid_member", "LVM2_member")):
        used = ", ".join(c.get("path") or c.get("name") for c in hit.get("children") or []) or hit.get("fstype")
        return f"{v} is in use ({used})"
    return None


def candidates(devs) -> list[str]:
    """Empty, unused disks/partitions/loops a RAID or PV may be built on (same rules as the validators, plus no fs)."""
    return [d["path"] for d in _flatten(devs) if d.get("type") in ("disk", "part", "loop") and not d.get("fstype")
            and int(d.get("size") or 0) > 0 and device_problem(d["path"], devs) is None]


def _free_device(field="device", allow_member=False):
    def f(v, ctx):
        v = V.block_device(v, field)
        why = device_problem(v, lsblk(ctx.executor), allow_member)
        if why:
            raise V.ValidationError(field, why)
        return v
    return f


def _devices(field="devices", minimum=1):
    one = _free_device(field)

    def f(v, ctx):
        devs = [one(x, ctx) for x in (v or [])]
        if len(devs) < minimum or len(set(devs)) != len(devs):
            raise V.ValidationError(field, f"choose at least {minimum} different devices")
        return devs
    return f


def _json_report(r, key) -> list[dict]:
    try:
        return json.loads(r.stdout)["report"][0][key]
    except (ValueError, KeyError, IndexError):
        return []


_REP = ["--reportformat", "json", "--units", "b", "--nosuffix"]
LVM_READ = [["pvs", *_REP, "-o", "pv_name,vg_name,pv_size,pv_free,pv_attr"],
            ["vgs", *_REP, "-o", "vg_name,vg_size,vg_free,pv_count,lv_count"],
            ["lvs", *_REP, "-o", "lv_name,vg_name,lv_size,lv_path,lv_attr,devices,origin,data_percent"]]


def parse_lvm(outputs) -> dict:
    """outputs: ExecResults of LVM_READ in order."""
    pv, vg, lv = outputs
    return {"installed": True, "pvs": _json_report(pv, "pv"), "vgs": _json_report(vg, "vg"), "lvs": _json_report(lv, "lv")}


def lvm_state(ex, root_argv) -> dict:
    """pvs/vgs/lvs need root: root_argv() adds `sudo -n` on a remote target; locally only call this inside the helper."""
    if not ex.which("pvs"):
        return {"installed": False}
    return parse_lvm([ex.run(root_argv(argv)) for argv in LVM_READ])


def mdstat(ex) -> list[dict]:
    """Parse /proc/mdstat (md(4)): name, state, level, members with roles/flags, [n/m] [UU_] and resync progress."""
    text = ex.read_text("/proc/mdstat") if ex.exists("/proc/mdstat") else ""
    arrays, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^(md\d+) : (\w+) (?:\(([\w-]+)\) )?(raid\d+|linear)? ?(.*)$", line)
        if m:
            members = []
            for x in m.group(5).split():
                mm = re.match(r"([\w/-]+)\[(\d+)\]((?:\([A-Z]\))*)", x)
                if mm:
                    members.append({"dev": "/dev/" + mm.group(1), "role": int(mm.group(2)),
                                    "faulty": "(F)" in mm.group(3), "spare": "(S)" in mm.group(3)})
            cur = {"name": m.group(1), "path": "/dev/" + m.group(1), "state": m.group(2), "ro": m.group(3) or "",
                   "level": m.group(4) or "", "members": members, "status": "", "progress": ""}
            arrays.append(cur)
        elif cur and re.search(r"\[\d+/\d+\]", line):
            cur["status"] = re.search(r"\[\d+/\d+\] \[[U_]+\]", line).group(0) if re.search(r"\[\d+/\d+\] \[[U_]+\]", line) else line.strip()
        elif cur and re.search(r"(resync|recovery|reshape|check)\s*=", line):
            cur["progress"] = line.strip()
        elif not line.strip():
            cur = None
    for a in arrays:
        n = re.search(r"\[(\d+)/(\d+)\]", a["status"])
        a["degraded"] = bool(n and int(n.group(2)) < int(n.group(1)))
    return arrays


# ------------------------------------------------------------------ reads
register(Action(
    id="lvm.read", area="storage", title=T("Read LVM (pvs, vgs, lvs)", "LVM 조회 (pvs, vgs, lvs)"), risk="read", privileged=True,
    readonly=True, commands=["pvs", "vgs", "lvs"],
    summary=T("pvs/vgs/lvs report physical volumes, volume groups and logical volumes (root reads the device metadata).",
              "pvs/vgs/lvs 는 물리 볼륨, 볼륨 그룹, 논리 볼륨을 보여줍니다 (장치 메타데이터는 root 가 읽음)."),
    params=[], plan=lambda a, ctx: [Step(argv) for argv in LVM_READ],
))
register(Action(
    id="raid.detail", area="storage", title=T("mdadm --detail", "mdadm --detail"), risk="read", privileged=True, readonly=True,
    commands=["mdadm"], summary=T("mdadm --detail /dev/mdN: state, members, failed/spare devices, rebuild status.",
                                  "mdadm --detail /dev/mdN: 상태, 구성 장치, 실패/예비 장치, 재구성 상태."),
    params=[Param("array", required=True, validate=lambda v, c: _md(v))],
    plan=lambda a, ctx: [Step(["mdadm", "--detail", a["array"]])],
))


def _md(v, field="array"):
    v = str(v).strip()
    if not MD_RE.fullmatch(v):
        raise V.ValidationError(field, "/dev/mdN (N = 0..999)")
    return v


def _existing_md(v, ctx):
    v = _md(v)
    if not any(a["path"] == v for a in mdstat(ctx.executor)):
        raise V.ValidationError("array", f"{v} is not in /proc/mdstat")
    return v


def _new_md(v, ctx):
    v = _md(v)
    if any(a["path"] == v for a in mdstat(ctx.executor)):
        raise V.ValidationError("array", f"{v} already exists")
    return v


def _not_mounted(dev, ctx, what):
    d = find_dev(ctx.executor, dev)
    if d and _subtree_mounts(d):
        return [Guard("deny", T(f"{what} {dev} is mounted ({', '.join(_subtree_mounts(d))}); unmount it first.",
                                f"{what} {dev} 가 마운트되어 있습니다 ({', '.join(_subtree_mounts(d))}). 먼저 해제하세요."))]
    return []


def _wipe_guard(devs: list[str], ctx, what: dict) -> list[Guard]:
    sigs = []
    for dv in devs:
        d = find_dev(ctx.executor, dv) or {}
        if d.get("fstype"):
            sigs.append(f"{dv}={d['fstype']}")
    detail = f" Existing signatures: {', '.join(sigs)}." if sigs else ""
    detail_ko = f" 기존 서명: {', '.join(sigs)}." if sigs else ""
    return [Guard("retype", T(what["en"] + detail, what["ko"] + detail_ko), retype=devs[0])]


# ------------------------------------------------------------------ LVM changes
def _pv_plan(a, ctx):
    return [Step(["pvcreate", "--yes", "--", a["device"]])]


register(Action(
    id="lvm.pv_create", area="storage", title=T("Create physical volume", "물리 볼륨(PV) 생성"), risk="critical", privileged=True,
    commands=["pvcreate", "pvs"], summary=T("pvcreate DEVICE writes an LVM label so the device can join a volume group.",
                                            "pvcreate 장치 는 LVM 레이블을 써서 볼륨 그룹에 넣을 수 있게 합니다."),
    params=[Param("device", required=True, validate=_free_device())],
    plan=_pv_plan, remote=same_argv(_pv_plan),
    verify=lambda a, ctx: [Check(T("pvs lists the device", "pvs 에 장치 표시"), ["pvs", "--noheadings", "-o", "pv_name", a["device"]],
                                 lambda r: a["device"] in r.stdout, privileged=True)],
    guards=lambda a, ctx: _wipe_guard([a["device"]], ctx, T(f"{a['device']} becomes an LVM physical volume; its current content is lost.",
                                                                f"{a['device']} 가 LVM 물리 볼륨이 되며 기존 내용은 사라집니다.")),
))


def _lvm(ctx) -> dict | None:
    """LVM state for validators/guards. Remote: `sudo -n` on the target. Local: only inside the root helper (pvs needs
    root); in the unprivileged app process it is unknown (None) and the helper re-validates with real data."""
    from ..remote import root_argv
    if getattr(ctx.executor, "remote", False) or ctx.in_helper:
        return lvm_state(ctx.executor, lambda argv: root_argv(ctx, argv))
    return None


def _vg_pvs(v, ctx):
    st = _lvm(ctx)
    pvs = {p["pv_name"]: p["vg_name"] for p in (st or {}).get("pvs", [])}
    out = []
    for x in v or []:
        x = V.block_device(x, "devices")
        if st is None:
            out.append(x)
            continue
        if x not in pvs:
            raise V.ValidationError("devices", f"{x} is not a physical volume (run pvcreate first)")
        if pvs[x]:
            raise V.ValidationError("devices", f"{x} already belongs to VG {pvs[x]}")
        out.append(x)
    if not out:
        raise V.ValidationError("devices", "choose at least one free physical volume")
    return out


def _vgs(ctx) -> dict | None:
    st = _lvm(ctx)
    return None if st is None else {g["vg_name"]: g for g in st.get("vgs", [])}


def _lvs(ctx) -> dict | None:
    st = _lvm(ctx)
    return None if st is None else {f"{x['vg_name']}/{x['lv_name']}": x for x in st.get("lvs", [])}


def _new_vg(v, ctx):
    v = _name("vg")(v, ctx)
    if v in (_vgs(ctx) or {}):
        raise V.ValidationError("vg", f"volume group {v} exists")
    return v


def _existing_vg(v, ctx):
    v = _name("vg")(v, ctx)
    vgs = _vgs(ctx)
    if vgs is not None and v not in vgs:
        raise V.ValidationError("vg", f"volume group {v} not found (vgs)")
    return v


def _existing_lv(v, ctx):
    v = str(v).strip()
    _name("lv")(v.split("/")[-1], ctx)
    lvs = _lvs(ctx)
    if v.count("/") != 1 or (lvs is not None and v not in lvs):
        raise V.ValidationError("lv", "VG/LV of an existing logical volume (lvs)")
    return v


register(Action(
    id="lvm.vg_create", area="storage", title=T("Create volume group", "볼륨 그룹(VG) 생성"), risk="medium", privileged=True,
    commands=["vgcreate", "vgs"], summary=T("vgcreate VG PV… pools physical volumes into one volume group.",
                                            "vgcreate VG PV… 는 물리 볼륨을 하나의 볼륨 그룹으로 묶습니다."),
    params=[Param("vg", required=True, validate=_new_vg), Param("devices", kind="list", required=True, validate=_vg_pvs)],
    plan=lambda a, ctx: [Step(["vgcreate", "--", a["vg"], *a["devices"]])],
    remote=same_argv(lambda a, ctx: [Step(["vgcreate", "--", a["vg"], *a["devices"]])]),
    verify=lambda a, ctx: [Check(T("vgs shows the VG with its PVs", "vgs 에 VG 와 PV 표시"), ["pvs", "--noheadings", "-o", "pv_name,vg_name"],
                                 lambda r: all(any(d in ln and a["vg"] in ln for ln in r.stdout.splitlines()) for d in a["devices"]), privileged=True)],
))


def _new_lv(v, ctx):
    return _name("name")(v, ctx)


register(Action(
    id="lvm.lv_create", area="storage", title=T("Create logical volume", "논리 볼륨(LV) 생성"), risk="medium", privileged=True,
    commands=["lvcreate", "lvs"], summary=T("lvcreate -n NAME -L SIZE VG carves a logical volume (/dev/VG/NAME) out of the VG's free space.",
                                            "lvcreate -n 이름 -L 크기 VG 는 VG 의 여유 공간에서 논리 볼륨(/dev/VG/이름)을 만듭니다."),
    params=[Param("vg", required=True, validate=_existing_vg), Param("name", required=True, validate=_new_lv),
            Param("size", required=True, validate=lambda v, c: _size(v, c).lstrip("+"))],
    plan=lambda a, ctx: [Step(["lvcreate", "--yes", "-n", a["name"], "-L", a["size"], "--", a["vg"]])],
    remote=same_argv(lambda a, ctx: [Step(["lvcreate", "--yes", "-n", a["name"], "-L", a["size"], "--", a["vg"]])]),
    verify=lambda a, ctx: [Check(T("lvs shows the LV", "lvs 에 LV 표시"), ["lvs", "--noheadings", "-o", "lv_name,lv_size", f"{a['vg']}/{a['name']}"],
                                 lambda r: a["name"] in r.stdout, privileged=True)],
    precheck=lambda a, ctx: T(f"{a['vg']}/{a['name']} exists", f"{a['vg']}/{a['name']} 가 이미 있습니다") if f"{a['vg']}/{a['name']}" in (_lvs(ctx) or {}) else None,
))


def _extend_plan(a, ctx):
    return [Step(["lvextend", "-L", a["size"]] + (["--resizefs"] if a["resizefs"] else []) + ["--", a["lv"]], timeout=600)]


register(Action(
    id="lvm.lv_extend", area="storage", title=T("Extend logical volume", "논리 볼륨 확장"), risk="medium", privileged=True,
    commands=["lvextend", "lvs", "resize2fs"],
    summary=T("lvextend -L +SIZE [--resizefs] VG/LV grows the LV; --resizefs also grows the filesystem on it (online for ext4/xfs).",
              "lvextend -L +크기 [--resizefs] VG/LV 는 LV 를 늘리고, --resizefs 는 그 위 파일시스템도 늘립니다 (ext4/xfs 는 온라인)."),
    params=[Param("lv", required=True, validate=_existing_lv),
            Param("size", required=True, validate=lambda v, c: "+" + _size(v, c).lstrip("+")),
            Param("resizefs", kind="bool", default=True)],
    plan=_extend_plan, remote=same_argv(_extend_plan),
    verify=lambda a, ctx: [Check(T("lvs size grew", "lvs 크기 증가 확인"), ["lvs", "--noheadings", "--units", "b", "--nosuffix", "-o", "lv_size", a["lv"]],
                                 lambda r, before=int((_lvs(ctx) or {}).get(a["lv"], {}).get("lv_size", 0) or 0): r.stdout.strip().isdigit() and int(r.stdout.strip()) > before,
                                 privileged=True)],
))


def lv_mapper(lv: str) -> str:
    """VG/LV -> /dev/mapper/VG-LV with '-' doubled (device-mapper name; lsblk lists LVs only by this path)."""
    vg, name = lv.split("/", 1)
    return f"/dev/mapper/{vg.replace('-', '--')}-{name.replace('-', '--')}"


def _lv_remove_guards(a, ctx):
    return _not_mounted(lv_mapper(a["lv"]), ctx, "LV") or [Guard("retype", T(f"Logical volume {a['lv']} and ALL data on it will be removed.",
                                                                f"논리 볼륨 {a['lv']} 와 그 안의 모든 데이터가 삭제됩니다."), retype=a["lv"])]


register(Action(
    id="lvm.lv_remove", area="storage", title=T("Remove logical volume", "논리 볼륨 삭제"), risk="critical", privileged=True,
    commands=["lvremove", "lvs"], summary=T("lvremove VG/LV deletes the logical volume.", "lvremove VG/LV 는 논리 볼륨을 삭제합니다."),
    params=[Param("lv", required=True, validate=_existing_lv)],
    plan=lambda a, ctx: [Step(["lvremove", "--yes", "--", a["lv"]])],
    remote=same_argv(lambda a, ctx: [Step(["lvremove", "--yes", "--", a["lv"]])]),
    verify=lambda a, ctx: [Check(T("lvs no longer lists it", "lvs 에서 사라짐"), ["lvs", "--noheadings", "-o", "lv_name", a["lv"]],
                                 lambda r: r.returncode != 0 or not r.stdout.strip(), privileged=True)],
    guards=_lv_remove_guards,
))


def _vg_remove_guards(a, ctx):
    n = int(((_vgs(ctx) or {}).get(a["vg"]) or {}).get("lv_count", 0) or 0)
    if n:
        return [Guard("deny", T(f"{a['vg']} still has {n} logical volume(s); remove them first.", f"{a['vg']} 에 논리 볼륨 {n}개가 남아 있습니다. 먼저 삭제하세요."))]
    return [Guard("confirm", T(f"Remove volume group {a['vg']} (its PVs stay labelled).", f"볼륨 그룹 {a['vg']} 삭제 (PV 레이블은 유지)."))]


register(Action(
    id="lvm.vg_remove", area="storage", title=T("Remove volume group", "볼륨 그룹 삭제"), risk="high", privileged=True,
    commands=["vgremove", "vgs"], summary=T("vgremove VG removes an empty volume group.", "vgremove VG 는 빈 볼륨 그룹을 삭제합니다."),
    params=[Param("vg", required=True, validate=_existing_vg)],
    plan=lambda a, ctx: [Step(["vgremove", "--", a["vg"]])], remote=same_argv(lambda a, ctx: [Step(["vgremove", "--", a["vg"]])]),
    verify=lambda a, ctx: [Check(T("vgs no longer lists it", "vgs 에서 사라짐"), ["vgs", "--noheadings", "-o", "vg_name", a["vg"]],
                                 lambda r: r.returncode != 0 or not r.stdout.strip(), privileged=True)],
    guards=_vg_remove_guards,
))


def _pv_existing_free(v, ctx):
    v = V.block_device(v)
    st = _lvm(ctx)
    if st is None:
        return v
    pvs = {p["pv_name"]: p["vg_name"] for p in st.get("pvs", [])}
    if v not in pvs:
        raise V.ValidationError("device", f"{v} is not a physical volume")
    if pvs[v]:
        raise V.ValidationError("device", f"{v} still belongs to VG {pvs[v]}")
    return v


register(Action(
    id="lvm.pv_remove", area="storage", title=T("Remove physical volume label", "물리 볼륨 레이블 제거"), risk="medium", privileged=True,
    commands=["pvremove", "pvs"], summary=T("pvremove DEVICE wipes the LVM label of a PV that is in no VG.", "pvremove 장치 는 VG 에 속하지 않은 PV 의 LVM 레이블을 지웁니다."),
    params=[Param("device", required=True, validate=_pv_existing_free)],
    plan=lambda a, ctx: [Step(["pvremove", "--yes", "--", a["device"]])], remote=same_argv(lambda a, ctx: [Step(["pvremove", "--yes", "--", a["device"]])]),
    verify=lambda a, ctx: [Check(T("pvs no longer lists it", "pvs 에서 사라짐"), ["pvs", "--noheadings", "-o", "pv_name"],
                                 lambda r: a["device"] not in r.stdout.split(), privileged=True)],
    guards=lambda a, ctx: [Guard("confirm", T(f"Remove the LVM label from {a['device']}.", f"{a['device']} 의 LVM 레이블을 지웁니다."))],
))


# ------------------------------------------------------------------ RAID changes
def _raid_create_validate_level(v, ctx):
    v = str(v)
    if v not in RAID_LEVELS:
        raise V.ValidationError("level", "0, 1, 5, 6 or 10")
    return v


def _raid_create_plan(a, ctx):
    return [Step(["mdadm", "--create", a["array"], f"--level={a['level']}", f"--raid-devices={len(a['devices'])}",
                  "--metadata=1.2", "--run", *a["devices"]], timeout=300)]   # no "--": mdadm then sees no devices; paths are /dev/-validated


def _raid_create_guards(a, ctx):
    need = RAID_LEVELS[a["level"]]
    if len(a["devices"]) < need:
        return [Guard("deny", T(f"RAID {a['level']} needs at least {need} devices.", f"RAID {a['level']} 에는 최소 {need}개 장치가 필요합니다."))]
    return _wipe_guard(a["devices"], ctx, T(f"Create RAID {a['level']} {a['array']} from {', '.join(a['devices'])}; their current content is lost.",
                                            f"{', '.join(a['devices'])} 로 RAID {a['level']} {a['array']} 를 만듭니다. 기존 내용은 사라집니다."))


register(Action(
    id="raid.create", area="storage", title=T("Create software RAID", "소프트웨어 RAID 생성"), risk="critical", privileged=True,
    commands=["mdadm", "cat /proc/mdstat"],
    summary=T("mdadm --create /dev/mdN --level=L --raid-devices=N DEV… builds a Linux software RAID array (md driver).",
              "mdadm --create /dev/mdN --level=L --raid-devices=N 장치… 로 리눅스 소프트웨어 RAID(md)를 만듭니다."),
    params=[Param("array", required=True, validate=_new_md),
            Param("level", kind="choice", choices=list(RAID_LEVELS), default="1", validate=_raid_create_validate_level),
            Param("devices", kind="list", required=True, validate=_devices(minimum=2))],
    plan=_raid_create_plan, remote=same_argv(_raid_create_plan),
    verify=lambda a, ctx: [Check(T(f"/proc/mdstat shows {a['array']} active", f"/proc/mdstat 에 {a['array']} active"), ["cat", "/proc/mdstat"],
                                 lambda r: re.search(rf"^{a['array'][5:]} : active", r.stdout, re.M) is not None, retries=4)],
    guards=_raid_create_guards,
))


def _md_member(v, ctx):
    return V.block_device(v, "device")


def _manage(op):
    flags = {"fail": ["--fail"], "remove": ["--remove"], "add": ["--add"]}[op]
    return lambda a, ctx: [Step(["mdadm", "--manage", a["array"], *flags, a["device"]])]


def _member_check(op):
    def chk(a, ctx):
        dev = a["device"].removeprefix("/dev/")

        def ok(r):
            line = next((ln for ln in r.stdout.splitlines() if ln.startswith(a["array"][5:] + " :")), "")
            if op == "fail":
                return f"{dev}[" in line and "(F)" in line.split(f"{dev}[", 1)[1].split()[0]
            if op == "remove":
                return f"{dev}[" not in line
            return f"{dev}[" in line
        return [Check(T(f"/proc/mdstat: {a['device']} {op}", f"/proc/mdstat: {a['device']} {op}"), ["cat", "/proc/mdstat"], ok, retries=4)]
    return chk


for _op, _t in (("fail", T("Mark RAID member failed", "RAID 구성 장치 실패 처리")),
                ("remove", T("Remove RAID member", "RAID 구성 장치 제거")),
                ("add", T("Add device to RAID", "RAID 에 장치 추가"))):
    register(Action(
        id=f"raid.{_op}", area="storage", title=_t, risk="high", privileged=True, commands=["mdadm"],
        summary=T(f"mdadm --manage /dev/mdN --{_op} DEVICE", f"mdadm --manage /dev/mdN --{_op} 장치"),
        params=[Param("array", required=True, validate=_existing_md),
                Param("device", required=True, validate=_free_device() if _op == "add" else _md_member)],
        plan=_manage(_op), remote=same_argv(_manage(_op)), verify=_member_check(_op),
        guards=(lambda op: lambda a, ctx: [Guard("confirm", T(
            {"fail": f"{a['device']} is marked faulty; {a['array']} runs degraded until a device is added.",
             "remove": f"{a['device']} leaves {a['array']} (it must be faulty or spare).",
             "add": f"{a['device']} joins {a['array']}; a rebuild (recovery) starts if the array is degraded — its content is lost."}[op],
            {"fail": f"{a['device']} 를 실패로 표시합니다. 장치를 추가할 때까지 {a['array']} 는 degraded 로 동작합니다.",
             "remove": f"{a['device']} 를 {a['array']} 에서 뺍니다 (실패 또는 예비 장치여야 함).",
             "add": f"{a['device']} 를 {a['array']} 에 넣습니다. degraded 이면 재구성(recovery)이 시작되며 기존 내용은 사라집니다."}[op]))])(_op),
    ))


def _raid_stop_guards(a, ctx):
    return _not_mounted(a["array"], ctx, "RAID") or [Guard("retype", T(f"Stop {a['array']}: the array disappears until re-assembled.",
                                                                       f"{a['array']} 를 중지합니다. 다시 조립할 때까지 사라집니다."), retype=a["array"])]


register(Action(
    id="raid.stop", area="storage", title=T("Stop RAID array", "RAID 중지"), risk="critical", privileged=True, commands=["mdadm"],
    summary=T("mdadm --stop /dev/mdN deactivates the array (member superblocks stay).", "mdadm --stop /dev/mdN 은 배열을 비활성화합니다 (구성 장치의 superblock 은 유지)."),
    params=[Param("array", required=True, validate=_existing_md)],
    plan=lambda a, ctx: [Step(["mdadm", "--stop", a["array"]])], remote=same_argv(lambda a, ctx: [Step(["mdadm", "--stop", a["array"]])]),
    verify=lambda a, ctx: [Check(T("gone from /proc/mdstat", "/proc/mdstat 에서 사라짐"), ["cat", "/proc/mdstat"],
                                 lambda r: re.search(rf"^{a['array'][5:]} :", r.stdout, re.M) is None, retries=4)],
    guards=_raid_stop_guards,
))
def _zero_steps(a):
    return [Step(["mdadm", "--zero-superblock", a["device"]]),
            Step(["udevadm", "trigger", "--action=change", "--settle", a["device"]],
                 note=T("make udev re-read the device so lsblk shows the change", "udev 가 장치를 다시 읽어 lsblk 에 변경이 보이게 함"))]


register(Action(
    id="raid.zero_superblock", area="storage", title=T("Erase RAID superblock", "RAID superblock 지우기"), risk="critical", privileged=True,
    commands=["mdadm", "udevadm"], summary=T("mdadm --zero-superblock DEVICE removes the md metadata so the device is no longer a RAID member.",
                                  "mdadm --zero-superblock 장치 는 md 메타데이터를 지워 더 이상 RAID 구성 장치가 아니게 합니다."),
    params=[Param("device", required=True, validate=_free_device(allow_member=True))],
    # lsblk/blkid answers come from udev's database: without the change event it keeps saying linux_raid_member for a while
    plan=lambda a, ctx: _zero_steps(a),
    remote=same_argv(lambda a, ctx: _zero_steps(a)),
    verify=lambda a, ctx: [Check(T("mdadm --examine finds no superblock", "mdadm --examine 에 superblock 없음"), ["mdadm", "--examine", a["device"]],
                                 lambda r: r.returncode != 0, privileged=True),
                           Check(T("lsblk no longer reports linux_raid_member", "lsblk 가 더 이상 linux_raid_member 로 보고하지 않음"),
                                 ["lsblk", "-dno", "FSTYPE", a["device"]], lambda r: "linux_raid_member" not in r.stdout, retries=4)],
    guards=lambda a, ctx: ([Guard("deny", T(f"{a['device']} is still a member of an active array.", f"{a['device']} 는 아직 활성 배열의 구성 장치입니다."))]
                           if any(m["dev"] == a["device"] for x in mdstat(ctx.executor) for m in x["members"]) else
                           [Guard("retype", T(f"Erase the RAID metadata on {a['device']}.", f"{a['device']} 의 RAID 메타데이터를 지웁니다."), retype=a["device"])]),
))


# ------------------------------------------------------------------ mdadm.conf (assembly at boot)
MDADM_CONF = "/etc/mdadm/mdadm.conf"


def md_uuids(ex) -> dict[str, str]:
    """{"/dev/md90": "uuid:uuid:uuid:uuid"} from the /dev/disk/by-id/md-uuid-* links (readable without root)."""
    out = {}
    try:
        for e in ex.list_dir("/dev/disk/by-id"):
            if e["name"].startswith("md-uuid-") and e.get("link_target"):
                out["/dev/" + e["link_target"].rsplit("/", 1)[-1]] = e["name"][len("md-uuid-"):]
    except OSError:
        pass
    return out


def conf_uuids(ex) -> set[str]:
    try:
        text = ex.read_text(MDADM_CONF)
    except OSError:
        return set()
    return set(re.findall(r"^ARRAY\s.*\bUUID=([0-9a-f:]+)", text, re.M | re.I))


def array_line(ex, array: str) -> str:
    uuid = md_uuids(ex).get(array)
    if not uuid:
        raise V.ValidationError("array", f"no /dev/disk/by-id/md-uuid-* link for {array}")
    try:
        meta = ex.read_text(f"/sys/block/{array[5:]}/md/metadata_version").strip() or "1.2"
    except OSError:
        meta = "1.2"
    return f"ARRAY {array} metadata={meta} UUID={uuid}"


def _persist_plan(a, ctx, present=True):
    remote = getattr(ctx.executor, "remote", False)
    mid, blk = f"array-{a['array'][5:]}", (array_line(ctx.executor, a["array"]) if present else None)
    initramfs = ["update-initramfs", "-u"]
    if remote:
        return [managed.remote_step(ctx, MDADM_CONF, mid, blk), command_step(ctx, initramfs, become=True)]
    return [managed.step(ctx, MDADM_CONF, mid, blk), Step(initramfs, timeout=600,
                                                           note=T("the boot environment reads its own copy of mdadm.conf", "부팅 환경(initramfs)은 mdadm.conf 사본을 따로 읽습니다"))]


def _persist_check(a, ctx, present=True):
    uuid = md_uuids(ctx.executor).get(a["array"], "?")
    return [Check(T(f"{MDADM_CONF}: ARRAY line with UUID={uuid} {'present' if present else 'gone'}",
                    f"{MDADM_CONF}: UUID={uuid} ARRAY 줄 {'있음' if present else '없음'}"),
                  ["grep", "-ciE", f"^ARRAY .*UUID={uuid}", MDADM_CONF], lambda r: (r.stdout.strip() not in ("", "0")) == present),
            Check(T("initramfs rebuilt after the change (initrd newer than mdadm.conf)", "변경 후 initramfs 재생성 (initrd 가 mdadm.conf 보다 새로움)"),
                  ["sh", "-c", f'find "/boot/initrd.img-$(uname -r)" -newer {MDADM_CONF}'], lambda r: bool(r.stdout.strip()))]


register(Action(
    id="raid.persist", area="storage", title=T("Record array in mdadm.conf", "mdadm.conf 에 배열 기록"), risk="medium", privileged=True,
    helper=True, commands=["update-initramfs"],
    summary=T("Writes ARRAY /dev/mdN metadata=… UUID=… into /etc/mdadm/mdadm.conf (as mdadm --detail --scan prints it) and runs "
              "update-initramfs -u: at boot the array is assembled under the same name (otherwise often /dev/md127).",
              "ARRAY /dev/mdN metadata=… UUID=… 줄을 /etc/mdadm/mdadm.conf 에 쓰고 (mdadm --detail --scan 형식) update-initramfs -u 를 "
              "실행합니다: 부팅 시 같은 이름으로 조립됩니다 (없으면 흔히 /dev/md127)."),
    params=[Param("array", required=True, validate=_existing_md)],
    precheck=lambda a, ctx: T("This array's UUID is already in mdadm.conf.", "이 배열의 UUID 가 이미 mdadm.conf 에 있습니다.")
    if md_uuids(ctx.executor).get(a["array"]) in conf_uuids(ctx.executor) else None,
    plan=_persist_plan, remote=_persist_plan, verify=_persist_check,
    cli=lambda a: [f"sudo mdadm --detail --scan {a['array']} | sudo tee -a {MDADM_CONF}", "sudo update-initramfs -u"],
))

register(Action(
    id="raid.unpersist", area="storage", title=T("Remove array from mdadm.conf", "mdadm.conf 에서 배열 제거"), risk="medium", privileged=True,
    helper=True, commands=["update-initramfs"],
    summary=T("Removes LAC's ARRAY line for this array and updates the initramfs (do this before destroying an array).",
              "이 배열의 LAC ARRAY 줄을 지우고 initramfs 를 갱신합니다 (배열을 없애기 전에 실행)."),
    params=[Param("array", required=True, validate=lambda v, c: _md(v))],
    guards=lambda a, ctx: [Guard("confirm", T(f"At boot {a['array']} is no longer assembled by name (superblock scan only).",
                                              f"부팅 시 {a['array']} 가 이름으로 조립되지 않습니다 (superblock 검색만)."))],
    precheck=lambda a, ctx: None if f"array-{a['array'][5:]}" in managed.blocks(_conf_text(ctx)) else T("LAC has not recorded this array.", "LAC 가 기록한 배열이 아닙니다."),
    plan=lambda a, ctx: _persist_plan(a, ctx, False), remote=lambda a, ctx: _persist_plan(a, ctx, False),
    verify=lambda a, ctx: [Check(T(f"LAC block for {a['array']} gone", f"{a['array']} LAC 블록 제거됨"),
                                 ["grep", "-c", f"BEGIN LAC array-{a['array'][5:]}$", MDADM_CONF], lambda r: r.stdout.strip() in ("", "0"))],
    cli=lambda a: [f"sudoedit {MDADM_CONF}   # delete the ARRAY {a['array']} line", "sudo update-initramfs -u"],
))


def _conf_text(ctx) -> str:
    try:
        return ctx.executor.read_text(MDADM_CONF)
    except OSError:
        return ""


# ------------------------------------------------------------------ hot replace / grow (md(4): --replace, --grow --raid-devices)
def _active_member(a, ctx) -> dict | None:
    arr = next((x for x in mdstat(ctx.executor) if x["path"] == a["array"]), None)
    return next((m for m in (arr or {}).get("members", []) if m["dev"] == a["device"] and not m["faulty"] and not m["spare"]), None)


def _replace_guards(a, ctx):
    arr = next(x for x in mdstat(ctx.executor) if x["path"] == a["array"])
    if arr["level"] not in ("raid1", "raid4", "raid5", "raid6", "raid10"):
        return [Guard("deny", T(f"--replace needs a redundant level ({arr['level']}).", f"--replace 는 중복 레벨에서만 가능합니다 ({arr['level']})."))]
    if not _active_member(a, ctx):
        return [Guard("deny", T(f"{a['device']} is not an active member of {a['array']}.", f"{a['device']} 는 {a['array']} 의 활성 구성 장치가 아닙니다."))]
    if arr["progress"]:
        return [Guard("deny", T("A resync/recovery is running; wait until it finishes.", "재동기화/복구가 진행 중입니다. 끝날 때까지 기다리세요."))]
    return [Guard("confirm", T(f"{a['with']} is added as a spare and rebuilt from {a['device']} while it stays active (no degraded window); "
                               f"afterwards {a['device']} is marked faulty and can be removed. {a['with']}'s content is lost.",
                               f"{a['with']} 를 예비로 넣고 {a['device']} 가 활성인 채로 복사합니다 (degraded 구간 없음). 끝나면 {a['device']} 는 "
                               f"faulty 로 표시되어 제거할 수 있습니다. {a['with']} 의 기존 내용은 사라집니다."))]


def _replace_plan(a, ctx):
    return [Step(["mdadm", "--manage", a["array"], "--add-spare", a["with"]]),
            Step(["mdadm", "--manage", a["array"], "--replace", a["device"], "--with", a["with"]])]


def _replace_check(a, ctx):
    old, new = a["device"][5:], a["with"][5:]

    def ok(r):
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith(a["array"][5:] + " :")), "")
        toks = {t.split("[")[0]: t for t in line.split() if "[" in t}
        return new in toks and "(" not in toks[new] and (old not in toks or "(F)" in toks[old]) and "recovery" not in r.stdout
    return [Check(T(f"/proc/mdstat: {a['with']} active, {a['device']} faulty or gone (copy finished)",
                    f"/proc/mdstat: {a['with']} 활성, {a['device']} faulty 또는 제거 (복사 완료)"), ["cat", "/proc/mdstat"], ok, retries=240)]


register(Action(
    id="raid.replace", area="storage", title=T("Hot-replace RAID member", "RAID 구성 장치 무중단 교체"), risk="high", privileged=True,
    helper=True, commands=["mdadm"],
    summary=T("mdadm --replace OLD --with NEW copies OLD onto NEW while OLD stays in service, so the array never runs degraded; "
              "then OLD is marked faulty (remove it with --remove).",
              "mdadm --replace 기존 --with 새장치 는 기존 장치를 계속 쓰면서 새 장치로 복사하므로 배열이 degraded 상태가 되지 않습니다. "
              "끝나면 기존 장치가 faulty 로 표시됩니다 (--remove 로 제거)."),
    params=[Param("array", required=True, validate=_existing_md), Param("device", required=True, validate=_md_member),
            Param("with", required=True, validate=_free_device("with"))],
    guards=_replace_guards, plan=_replace_plan, remote=same_argv(_replace_plan), verify=_replace_check,
))


def _grow_guards(a, ctx):
    arr = next(x for x in mdstat(ctx.executor) if x["path"] == a["array"])
    n = re.search(r"\[(\d+)/(\d+)\]", arr["status"])
    cur = int(n.group(1)) if n else 0
    spares = sum(1 for m in arr["members"] if m["spare"])
    if arr["level"] != "raid1":
        return [Guard("deny", T("LAC grows RAID 1 only (adds mirrors); reshaping RAID 5/6/10 needs a backup plan.",
                                "LAC 는 RAID 1 만 확장합니다 (미러 추가). RAID 5/6/10 reshape 는 백업 계획이 필요합니다."))]
    if a["devices"] <= cur:
        return [Guard("deny", T(f"{a['array']} already has {cur} devices; shrinking is not offered.", f"{a['array']} 는 이미 {cur}개입니다. 축소는 지원하지 않습니다."))]
    if a["devices"] - cur > spares:
        return [Guard("deny", T(f"Add {a['devices'] - cur - spares} more spare device(s) first (now {spares}).",
                                f"먼저 예비 장치를 {a['devices'] - cur - spares}개 더 추가하세요 (현재 {spares}개)."))]
    return [Guard("confirm", T(f"{a['array']} goes from {cur} to {a['devices']} mirrors; the spare(s) are synced (recovery).",
                               f"{a['array']} 를 미러 {cur}개에서 {a['devices']}개로 늘립니다. 예비 장치가 동기화됩니다 (recovery)."))]


def _grow_plan(a, ctx):
    return [Step(["mdadm", "--grow", a["array"], f"--raid-devices={a['devices']}"])]


register(Action(
    id="raid.grow", area="storage", title=T("Grow RAID 1 (more mirrors)", "RAID 1 확장 (미러 추가)"), risk="high", privileged=True,
    helper=True, commands=["mdadm"],
    summary=T("mdadm --grow /dev/mdN --raid-devices=N turns spare devices into active mirrors.",
              "mdadm --grow /dev/mdN --raid-devices=N 은 예비 장치를 활성 미러로 바꿉니다."),
    params=[Param("array", required=True, validate=_existing_md), Param("devices", kind="int", required=True)],
    guards=_grow_guards, plan=_grow_plan, remote=same_argv(_grow_plan),
    verify=lambda a, ctx: [Check(T(f"/proc/mdstat: [{a['devices']}/{a['devices']}] after the sync", f"/proc/mdstat: 동기화 후 [{a['devices']}/{a['devices']}]"),
                                 ["cat", "/proc/mdstat"], lambda r: f"[{a['devices']}/{a['devices']}]" in r.stdout.split(a["array"][5:] + " :", 1)[-1].split("\n\n")[0]
                                 and "recovery" not in r.stdout, retries=240)],
))


# ------------------------------------------------------------------ snapshots (copy-on-write)
def _is_snap(ctx, lv: str) -> bool:
    return str((_lvs(ctx) or {}).get(lv, {}).get("lv_attr", "")).startswith("s")


def _snap_origin(v, ctx):
    v = _existing_lv(v, ctx)
    if _is_snap(ctx, v):
        raise V.ValidationError("lv", "this is a snapshot; take a snapshot of the origin LV")
    return v


def _snap_lv(v, ctx):
    v = _existing_lv(v, ctx)
    lvs = _lvs(ctx)
    if lvs is not None and not _is_snap(ctx, v):
        raise V.ValidationError("lv", "not a snapshot (lv_attr does not start with s)")
    return v


register(Action(
    id="lvm.snapshot", area="storage", title=T("Snapshot logical volume", "논리 볼륨 스냅숏"), risk="medium", privileged=True,
    commands=["lvcreate", "lvs"],
    summary=T("lvcreate -s -n NAME -L SIZE VG/LV makes a copy-on-write snapshot: it stores only the blocks that change on the origin "
              "afterwards, so SIZE is the room for changes (Data% in lvs). A full snapshot becomes invalid. Mount it read-only to "
              "copy files from that moment, or merge it back to roll the origin back.",
              "lvcreate -s -n 이름 -L 크기 VG/LV 는 쓰기 시 복사(COW) 스냅숏을 만듭니다: 이후 원본에서 바뀌는 블록만 저장하므로 크기는 "
              "변경분을 담을 공간입니다 (lvs 의 Data%). 가득 차면 스냅숏은 무효가 됩니다. 읽기 전용으로 마운트해 그 시점 파일을 꺼내거나, "
              "병합(merge)해 원본을 그 시점으로 되돌립니다."),
    params=[Param("lv", required=True, validate=_snap_origin), Param("name", required=True, validate=_new_lv),
            Param("size", required=True, validate=lambda v, c: _size(v, c).lstrip("+"))],
    precheck=lambda a, ctx: T("An LV with this name exists.", "같은 이름의 LV 가 있습니다.")
    if f"{a['lv'].split('/')[0]}/{a['name']}" in (_lvs(ctx) or {}) else None,
    plan=lambda a, ctx: [Step(["lvcreate", "--yes", "-s", "-n", a["name"], "-L", a["size"], "--", a["lv"]])],
    remote=same_argv(lambda a, ctx: [Step(["lvcreate", "--yes", "-s", "-n", a["name"], "-L", a["size"], "--", a["lv"]])]),
    verify=lambda a, ctx: [Check(T(f"lvs: {a['name']} is a snapshot of {a['lv'].split('/')[1]}", f"lvs: {a['name']} 는 {a['lv'].split('/')[1]} 의 스냅숏"),
                                 ["lvs", "--noheadings", "-o", "origin,lv_attr", f"{a['lv'].split('/')[0]}/{a['name']}"],
                                 lambda r: r.stdout.split()[:1] == [a["lv"].split("/")[1]] and r.stdout.split()[1].startswith("s"), privileged=True)],
))


def _merge_guards(a, ctx):
    lv = (_lvs(ctx) or {}).get(a["lv"], {})
    origin = f"{a['lv'].split('/')[0]}/{lv.get('origin', '')}" if lv.get("origin") else None
    g = []
    for x in filter(None, [a["lv"], origin]):
        g += _not_mounted(lv_mapper(x), ctx, "LV")
    return g or [Guard("retype", T(f"{origin or 'The origin'} returns to the moment of the snapshot: every change since then is lost, "
                                   "and the snapshot disappears.",
                                   f"{origin or '원본'} 이 스냅숏 시점으로 돌아갑니다: 그 뒤의 변경은 모두 사라지고 스냅숏도 없어집니다."), retype=a["lv"])]


register(Action(
    id="lvm.snapshot_merge", area="storage", title=T("Roll back to snapshot (merge)", "스냅숏으로 되돌리기 (병합)"), risk="critical",
    privileged=True, commands=["lvconvert", "lvs"],
    summary=T("lvconvert --merge VG/SNAP writes the snapshot's blocks back into the origin and removes the snapshot. LAC requires "
              "both to be unmounted, so the merge happens now (an open origin would merge only at its next activation).",
              "lvconvert --merge VG/스냅숏 은 스냅숏의 블록을 원본에 되돌려 쓰고 스냅숏을 지웁니다. LAC 는 둘 다 마운트 해제된 상태를 "
              "요구해 지금 병합되게 합니다 (원본이 열려 있으면 다음 활성화 때 병합됨)."),
    params=[Param("lv", required=True, validate=_snap_lv)], guards=_merge_guards,
    plan=lambda a, ctx: [Step(["lvconvert", "--merge", "--", a["lv"]], timeout=900)],
    remote=same_argv(lambda a, ctx: [Step(["lvconvert", "--merge", "--", a["lv"]], timeout=900)]),
    verify=lambda a, ctx: [Check(T("lvs no longer lists the snapshot", "lvs 에서 스냅숏이 사라짐"), ["lvs", "--noheadings", "-o", "lv_name", a["lv"]],
                                 lambda r: r.returncode != 0 or not r.stdout.strip(), privileged=True, retries=5)],
))
