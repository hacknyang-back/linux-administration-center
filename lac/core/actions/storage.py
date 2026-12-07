"""Storage actions: mount/umount, loop devices, format (guarded), LUKS open/close."""
from __future__ import annotations

import json

from .. import validators as V
from ..models import MASK
from ..registry import Action, Check, Guard, Param, Step, T, register

SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/home", "/var", "/usr", "/tmp", "/snap"}
FSTYPES = ["ext4", "xfs", "vfat", "btrfs", "ntfs", "iso9660", "auto"]


def lsblk(ex) -> list[dict]:
    r = ex.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,FSTYPE,MOUNTPOINT,LABEL,UUID,MODEL,RO,RM,PKNAME,FSUSE%,FSAVAIL,FSSIZE"])
    try:
        return json.loads(r.stdout).get("blockdevices", [])
    except ValueError:
        return []


def _flatten(devs, parent=None):
    for d in devs:
        d = dict(d)
        d["_parent"] = parent
        yield d
        yield from _flatten(d.get("children") or [], d.get("path"))


def find_dev(ex, path: str) -> dict | None:
    for d in _flatten(lsblk(ex)):
        if d.get("path") == path:
            return d
    return None


def _subtree_mounts(dev: dict) -> list[str]:
    out = []
    def walk(d):
        if d.get("mountpoint"):
            out.append(d["mountpoint"])
        for c in d.get("children") or []:
            walk(c)
    walk(dev)
    return out


def _device(v, ctx):
    v = V.block_device(v)
    if not find_dev(ctx.executor, v):
        raise V.ValidationError("device", "block device not found (lsblk)")
    return v


def _mount_plan(a, ctx):
    steps = []
    if not ctx.executor.exists(a["mountpoint"]):
        steps.append(Step(["mkdir", "-p", "--", a["mountpoint"]]))
    argv = ["mount"]
    if a["fstype"] and a["fstype"] != "auto":
        argv += ["-t", a["fstype"]]
    if a["readonly"]:
        argv += ["-o", "ro"]
    steps.append(Step(argv + ["--", a["device"], a["mountpoint"]], timeout=60))
    return steps


register(Action(
    id="storage.mount", area="storage", title=T("Mount", "마운트"), risk="medium", privileged=True,
    commands=["mount", "findmnt", "mkdir"],
    summary=T("mount [-t TYPE] [-o ro] DEVICE DIR attaches a filesystem (not persistent; /etc/fstab is not changed).",
              "mount [-t 형식] [-o ro] 장치 디렉터리 로 파일시스템을 연결합니다 (일시적, /etc/fstab 변경 없음)."),
    params=[Param("device", required=True, validate=_device),
            Param("mountpoint", required=True, validate=lambda v, c: V.mountpoint(v)),
            Param("fstype", kind="choice", choices=FSTYPES, default="auto"),
            Param("readonly", kind="bool", default=False)],
    plan=_mount_plan,
    verify=lambda a, ctx: [Check(T("findmnt shows the mount", "findmnt 에 마운트 표시"), ["findmnt", "-n", "-o", "SOURCE,TARGET,FSTYPE,OPTIONS", a["mountpoint"]],
                                 lambda r: r.returncode == 0 and a["mountpoint"] in r.stdout, retries=4)],
    guards=lambda a, ctx: [Guard("deny", T("Device is already mounted.", "장치가 이미 마운트되어 있습니다."))]
    if (find_dev(ctx.executor, a["device"]) or {}).get("mountpoint") else [],
))


def _umount_guards(a, ctx):
    if a["mountpoint"] in SYSTEM_MOUNTS:
        return [Guard("deny", T("System mount point; refusing.", "시스템 마운트 지점이므로 거부합니다."))]
    return [Guard("confirm", T(f"Unmount {a['mountpoint']} (open files will make it fail).",
                               f"{a['mountpoint']} 마운트 해제 (사용 중인 파일이 있으면 실패)."))]


register(Action(
    id="storage.umount", area="storage", title=T("Unmount", "마운트 해제"), risk="medium", privileged=True,
    commands=["umount", "findmnt"], summary=T("umount DIR detaches the filesystem.", "umount 디렉터리 로 파일시스템을 분리합니다."),
    params=[Param("mountpoint", required=True, validate=lambda v, c: V.abs_path(v, "mountpoint"))],
    plan=lambda a, ctx: [Step(["umount", "--", a["mountpoint"]], timeout=60)],
    verify=lambda a, ctx: [Check(T("findmnt no longer shows it", "findmnt 에서 사라짐"), ["findmnt", "-n", a["mountpoint"]], lambda r: r.returncode != 0)],
    guards=_umount_guards,
))


def _image(v, ctx):
    v = V.abs_path(v, "image")
    if not ctx.executor.exists(v):
        raise V.ValidationError("image", "file does not exist")
    st = ctx.executor.stat(v)
    if st["type"] != "file" or st["owner"] != ctx.app_user:
        raise V.ValidationError("image", f"must be a regular file owned by {ctx.app_user}")
    return v


def _new_image(v, ctx):
    if ctx.executor.exists(v):
        raise V.ValidationError("path", "already exists")
    import os
    if not ctx.executor.access(os.path.dirname(v), "w"):
        raise V.ValidationError("path", f"folder not writable by {ctx.app_user}")
    return v


register(Action(
    id="storage.image_create", area="storage", title=T("Create disk image file", "디스크 이미지 파일 생성"), risk="low",
    commands=["truncate"], summary=T("truncate -s SIZE FILE creates a sparse file usable as a virtual disk.",
                                     "truncate -s 크기 파일 로 가상 디스크용 희소 파일을 만듭니다."),
    params=[Param("path", kind="path", required=True, validate=_new_image),
            Param("size_mb", kind="int", default=64, validate=lambda v, c: V.int_range(v, 1, 10240, "size_mb"))],
    plan=lambda a, ctx: [Step(["truncate", "-s", f"{a['size_mb']}M", "--", a["path"]])],
    verify=lambda a, ctx: [Check(T("File size", "파일 크기"), ["stat", "-c", "%s %n", a["path"]],
                                 lambda r: r.stdout.split()[0] == str(a["size_mb"] * 1024 * 1024))],
))

register(Action(
    id="storage.loop_attach", area="storage", title=T("Attach image as loop device", "이미지를 루프 장치로 연결"), risk="medium",
    privileged=True, commands=["losetup"],
    summary=T("losetup -f --show FILE exposes a file as /dev/loopN (a virtual disk).", "losetup -f --show 파일 은 파일을 /dev/loopN 가상 디스크로 만듭니다."),
    params=[Param("image", kind="path", required=True, validate=_image)],
    plan=lambda a, ctx: [Step(["losetup", "-f", "--show", "--", a["image"]])],
    verify=lambda a, ctx: [Check(T("losetup lists the image", "losetup 목록에 표시"), ["losetup", "-j", a["image"]], lambda r: "/dev/loop" in r.stdout)],
))


def _loop(v, ctx):
    v = V.block_device(v)
    if not v.startswith("/dev/loop"):
        raise V.ValidationError("device", "not a loop device")
    return v


def _loop_detach_guards(a, ctx):
    r = ctx.executor.run(["losetup", "-n", "-O", "BACK-FILE", a["device"]])
    back = r.stdout.strip()
    if "/snapd/" in back or back.endswith(".snap"):
        return [Guard("deny", T("This loop device belongs to a snap package.", "snap 패키지의 루프 장치입니다."))]
    d = find_dev(ctx.executor, a["device"])
    if d and _subtree_mounts(d):
        return [Guard("deny", T("Unmount it first.", "먼저 마운트를 해제하세요."))]
    return []


register(Action(
    id="storage.loop_detach", area="storage", title=T("Detach loop device", "루프 장치 분리"), risk="medium", privileged=True,
    commands=["losetup"], summary=T("losetup -d /dev/loopN", "losetup -d /dev/loopN"),
    params=[Param("device", required=True, validate=_loop)],
    plan=lambda a, ctx: [Step(["losetup", "-d", a["device"]])],
    verify=lambda a, ctx: [Check(T("No backing file", "연결 해제 확인"), ["losetup", "-n", "-O", "BACK-FILE", a["device"]],
                                 lambda r: r.stdout.strip() == "" or r.returncode != 0, retries=4)],
    guards=_loop_detach_guards,
))


def _format_guards(a, ctx):
    d = find_dev(ctx.executor, a["device"])
    if not d:
        return [Guard("deny", T("Device not found.", "장치를 찾을 수 없습니다."))]
    if _subtree_mounts(d):
        return [Guard("deny", T(f"{a['device']} (or a partition on it) is mounted: {', '.join(_subtree_mounts(d))}",
                                f"{a['device']} (또는 하위 파티션)가 마운트되어 있습니다: {', '.join(_subtree_mounts(d))}"))]
    if d.get("type") == "disk" and d.get("children"):
        return [Guard("deny", T("Whole disk with partitions; format a partition instead.", "파티션이 있는 디스크 전체입니다. 파티션을 선택하세요."))]
    return [Guard("retype", T(f"ALL DATA on {a['device']} ({d.get('fstype') or 'no filesystem'}, {int(d.get('size') or 0) // 1048576} MiB) will be destroyed.",
                              f"{a['device']} ({d.get('fstype') or '파일시스템 없음'}, {int(d.get('size') or 0) // 1048576} MiB) 의 모든 데이터가 삭제됩니다."),
                  retype=a["device"])]


def _mkfs(a):
    if a["fstype"] == "ext4":
        return ["mkfs.ext4", "-F", "-q"] + (["-L", a["label"]] if a["label"] else []) + ["--", a["device"]]
    if a["fstype"] == "vfat":
        return ["mkfs.vfat"] + (["-n", a["label"].upper()[:11]] if a["label"] else []) + ["--", a["device"]]
    return ["mkfs.xfs", "-f"] + (["-L", a["label"][:12]] if a["label"] else []) + ["--", a["device"]]


register(Action(
    id="storage.format", area="storage", title=T("Format (create filesystem)", "포맷 (파일시스템 생성)"), risk="critical", privileged=True,
    commands=["mkfs.ext4", "mkfs.vfat", "mkfs.xfs", "blkid"],
    summary=T("mkfs.TYPE writes a new, empty filesystem. Existing data is destroyed.", "mkfs.형식 은 새 빈 파일시스템을 만듭니다. 기존 데이터는 삭제됩니다."),
    params=[Param("device", required=True, validate=_device),
            Param("fstype", kind="choice", choices=["ext4", "vfat", "xfs"], default="ext4"),
            Param("label", validate=lambda v, c: V.mapper(v, "label"))],
    plan=lambda a, ctx: [Step(_mkfs(a), timeout=600)],
    verify=lambda a, ctx: [Check(T(f"blkid reports {a['fstype']}", f"blkid 가 {a['fstype']} 로 표시"), ["blkid", "-o", "export", a["device"]],
                                 lambda r: f"TYPE={a['fstype']}" in r.stdout, privileged=True)],
    guards=_format_guards,
))


# ------------------------------------------------------------------ LUKS
def _luks_device(v, ctx):
    v = _device(v, ctx)
    d = find_dev(ctx.executor, v)
    if d.get("fstype") != "crypto_LUKS":
        raise V.ValidationError("device", "not a LUKS device (lsblk FSTYPE != crypto_LUKS)")
    return v


register(Action(
    id="luks.open", area="encryption", title=T("Open LUKS device", "LUKS 장치 열기"), risk="medium", privileged=True,
    commands=["cryptsetup"],
    summary=T("cryptsetup open --type luks DEVICE NAME creates /dev/mapper/NAME. The passphrase goes through --key-file=- (stdin).",
              "cryptsetup open --type luks 장치 이름 은 /dev/mapper/이름 을 만듭니다. 비밀번호는 --key-file=- (stdin) 으로 전달합니다."),
    params=[Param("device", required=True, validate=_luks_device),
            Param("name", required=True, validate=lambda v, c: V.mapper(v)),
            Param("passphrase", kind="secret", required=True)],
    plan=lambda a, ctx: [Step(["cryptsetup", "open", "--type", "luks", "--key-file=-", a["device"], a["name"]],
                              stdin=a["passphrase"], stdin_display=MASK, timeout=120)],
    verify=lambda a, ctx: [Check(T("Mapping is active", "매핑 활성화 확인"), ["cryptsetup", "status", a["name"]],
                                 lambda r: "is active" in r.stdout, privileged=True)],
    guards=lambda a, ctx: [Guard("deny", T(f"/dev/mapper/{a['name']} already exists.", f"/dev/mapper/{a['name']} 가 이미 있습니다."))]
    if ctx.executor.exists(f"/dev/mapper/{a['name']}") else [],
))


def _mapper_name(v, ctx):
    v = V.mapper(v)
    if not ctx.executor.exists(f"/dev/mapper/{v}"):
        raise V.ValidationError("name", "no such mapping")
    return v


register(Action(
    id="luks.close", area="encryption", title=T("Close LUKS device", "LUKS 장치 닫기"), risk="medium", privileged=True,
    commands=["cryptsetup"], summary=T("cryptsetup close NAME (unmount first).", "cryptsetup close 이름 (먼저 마운트 해제)."),
    params=[Param("name", required=True, validate=_mapper_name)],
    plan=lambda a, ctx: [Step(["cryptsetup", "close", a["name"]])],
    verify=lambda a, ctx: [Check(T("Mapping removed", "매핑 제거 확인"), ["ls", "/dev/mapper"], lambda r: a["name"] not in r.stdout.split())],
    guards=lambda a, ctx: [Guard("deny", T("Mounted; unmount first.", "마운트되어 있습니다. 먼저 해제하세요."))]
    if (find_dev(ctx.executor, f"/dev/mapper/{a['name']}") or {}).get("mountpoint") else [],
))


def _luks_format_guards(a, ctx):
    g = _format_guards(a, ctx)
    if g and g[0].level == "retype":
        g[0] = Guard("retype", T(f"{a['device']} will be overwritten with a new LUKS2 header. ALL DATA is lost.",
                                 f"{a['device']} 에 새 LUKS2 헤더를 씁니다. 모든 데이터가 사라집니다."), retype=a["device"])
    return g


register(Action(
    id="luks.format", area="encryption", title=T("Create LUKS volume", "LUKS 볼륨 생성"), risk="critical", privileged=True,
    commands=["cryptsetup"],
    summary=T("cryptsetup luksFormat --type luks2 DEVICE (passphrase via --key-file=-). Destroys existing data.",
              "cryptsetup luksFormat --type luks2 장치 (비밀번호는 --key-file=-). 기존 데이터가 삭제됩니다."),
    params=[Param("device", required=True, validate=_device), Param("passphrase", kind="secret", required=True)],
    plan=lambda a, ctx: [Step(["cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2", "--pbkdf-memory", "262144",
                               "--key-file=-", a["device"]], stdin=a["passphrase"], stdin_display=MASK, timeout=300)],
    verify=lambda a, ctx: [Check(T("isLuks", "LUKS 헤더 확인"), ["cryptsetup", "isLuks", "-v", a["device"]], privileged=True)],
    guards=_luks_format_guards,
))

register(Action(
    id="luks.dump", area="encryption", title=T("Show LUKS header", "LUKS 헤더 보기"), risk="read", privileged=True, readonly=True,
    commands=["cryptsetup"], summary=T("cryptsetup luksDump shows header, key slots and cipher (no secrets).",
                                       "cryptsetup luksDump 은 헤더, 키 슬롯, 암호 방식을 보여줍니다 (비밀 정보 없음)."),
    params=[Param("device", required=True, validate=_luks_device)],
    plan=lambda a, ctx: [Step(["cryptsetup", "luksDump", a["device"]])],
))

register(Action(
    id="storage.read_ports", area="processes", title=T("Read sockets with process info", "프로세스 정보 포함 소켓 조회"), risk="read",
    privileged=True, readonly=True, commands=["ss"],
    summary=T("ss -tulpn shows the owning process for every socket only when run as root.", "ss -tulpn 은 root 로 실행해야 모든 소켓의 프로세스를 보여줍니다."),
    params=[], plan=lambda a, ctx: [Step(["ss", "-H", "-tulpn"]), Step(["ss", "-H", "-tunp", "state", "established"])],
))
