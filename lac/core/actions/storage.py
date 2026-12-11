"""Storage actions: mount/umount, loop devices, format (guarded), LUKS open/close."""
from __future__ import annotations

import json

from .. import managed
from .. import validators as V
from ..models import MASK
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step, same_argv, secret_file

SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/home", "/var", "/usr", "/tmp", "/snap"}
FSTYPES = ["ext4", "xfs", "vfat", "btrfs", "ntfs", "iso9660", "auto"]


def lsblk(ex) -> list[dict]:
    r = ex.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,FSTYPE,MOUNTPOINT,LABEL,UUID,MODEL,RO,RM,PKNAME,FSUSE%,FSAVAIL,FSSIZE,PTTYPE"])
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
    summary=T("mount [-t TYPE] [-o ro] DEVICE DIR attaches a filesystem now (not at boot: use Mount at boot for /etc/fstab).",
              "mount [-t 형식] [-o ro] 장치 디렉터리 로 파일시스템을 지금 연결합니다 (부팅 시 마운트는 \"부팅 시 마운트\" 로 /etc/fstab 에 기록)."),
    params=[Param("device", required=True, validate=_device),
            Param("mountpoint", required=True, validate=lambda v, c: V.mountpoint(v)),
            Param("fstype", kind="choice", choices=FSTYPES, default="auto"),
            Param("readonly", kind="bool", default=False)],
    plan=_mount_plan, remote=same_argv(_mount_plan),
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
    remote=same_argv(lambda a, ctx: [Step(["umount", "--", a["mountpoint"]], timeout=60)]),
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
    remote=same_argv(lambda a, ctx: [Step(["truncate", "-s", f"{a['size_mb']}M", "--", a["path"]])], become=False),
    verify=lambda a, ctx: [Check(T("File size", "파일 크기"), ["stat", "-c", "%s %n", a["path"]],
                                 lambda r: r.stdout.split()[0] == str(a["size_mb"] * 1024 * 1024))],
))

register(Action(
    id="storage.loop_attach", area="storage", title=T("Attach image as loop device", "이미지를 루프 장치로 연결"), risk="medium",
    privileged=True, commands=["losetup"],
    summary=T("losetup -f --show --partscan FILE exposes a file as /dev/loopN (a virtual disk); --partscan makes partitions on it appear as /dev/loopNpM.", "losetup -f --show --partscan 파일 은 파일을 /dev/loopN 가상 디스크로 만듭니다. --partscan 은 그 안의 파티션을 /dev/loopNpM 으로 보이게 합니다."),
    params=[Param("image", kind="path", required=True, validate=_image)],
    plan=lambda a, ctx: [Step(["losetup", "-f", "--show", "--partscan", "--", a["image"]])],
    remote=same_argv(lambda a, ctx: [Step(["losetup", "-f", "--show", "--partscan", "--", a["image"]])]),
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
    remote=same_argv(lambda a, ctx: [Step(["losetup", "-d", a["device"]])]),
    verify=lambda a, ctx: [Check(T("No backing file", "연결 해제 확인"), ["losetup", "-n", "-O", "BACK-FILE", a["device"]],
                                 lambda r: r.stdout.strip() == "" or r.returncode != 0, retries=4)],
    guards=_loop_detach_guards,
))


def _format_guards(a, ctx):
    from .lvm_raid import _root_disks          # lazy: lvm_raid imports this module
    devs = lsblk(ctx.executor)
    d = next((x for x in _flatten(devs) if x.get("path") == a["device"]), None)
    if not d:
        return [Guard("deny", T("Device not found.", "장치를 찾을 수 없습니다."))]
    top = next((t for t in devs if any(x.get("path") == a["device"] for x in _flatten([t]))), {})
    if top.get("path") in _root_disks(devs):
        return [Guard("deny", T(f"{a['device']} is on the system disk {top.get('path')} — refused.",
                                f"{a['device']} 는 시스템 디스크 {top.get('path')} 에 있습니다 — 거부."))]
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
    if a["fstype"] == "swap":
        return ["mkswap"] + (["-L", a["label"][:15]] if a["label"] else []) + ["--", a["device"]]
    if a["fstype"] == "vfat":
        return ["mkfs.vfat"] + (["-n", a["label"].upper()[:11]] if a["label"] else []) + ["--", a["device"]]
    return ["mkfs.xfs", "-f"] + (["-L", a["label"][:12]] if a["label"] else []) + ["--", a["device"]]


register(Action(
    id="storage.format", area="storage", title=T("Format (create filesystem)", "포맷 (파일시스템 생성)"), risk="critical", privileged=True,
    commands=["mkfs.ext4", "mkfs.vfat", "mkfs.xfs", "mkswap", "blkid"],
    summary=T("mkfs.TYPE writes a new, empty filesystem. Existing data is destroyed.", "mkfs.형식 은 새 빈 파일시스템을 만듭니다. 기존 데이터는 삭제됩니다."),
    params=[Param("device", required=True, validate=_device),
            Param("fstype", kind="choice", choices=["ext4", "vfat", "xfs", "swap"], default="ext4"),
            Param("label", validate=lambda v, c: V.mapper(v, "label"))],
    plan=lambda a, ctx: [Step(_mkfs(a), timeout=600)],
    remote=same_argv(lambda a, ctx: [Step(_mkfs(a), timeout=600)]),
    verify=lambda a, ctx: [Check(T(f"blkid reports {a['fstype']}", f"blkid 가 {a['fstype']} 로 표시"), ["blkid", "-o", "export", a["device"]],
                                 lambda r: f"TYPE={a['fstype']}" in r.stdout, privileged=True)],
    guards=_format_guards,
))


# ------------------------------------------------------------------ LUKS
def _with_keyfile(build):
    """Remote: the passphrase reaches cryptsetup as a 0600 root file (--key-file FILE, read whole, like --key-file=- locally:
    no newline is added), never in argv / Ansible args; the file is removed afterwards (plan end + undo)."""
    def remote(a, ctx):
        send, cleanup, path = secret_file(ctx, a, a["passphrase"], "luks")
        return send + [command_step(ctx, build(a, path), become=True)] + cleanup
    return remote


def _keyfile_undo(a, ctx):
    return secret_file(ctx, a, "", "luks")[1] if getattr(ctx.executor, "remote", False) else []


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
    remote=_with_keyfile(lambda a, kf: ["cryptsetup", "open", "--type", "luks", "--key-file", kf, a["device"], a["name"]]), undo=_keyfile_undo,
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
    remote=same_argv(lambda a, ctx: [Step(["cryptsetup", "close", a["name"]])]),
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
    remote=_with_keyfile(lambda a, kf: ["cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2", "--pbkdf-memory", "262144",
                                        "--key-file", kf, a["device"]]), undo=_keyfile_undo,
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


# ------------------------------------------------------------------ /etc/fstab (mount at boot)
FSTAB = "/etc/fstab"


def fstab_entries(ex) -> list[dict]:
    """fstab(5) lines: source target type options dump pass; lac=True for entries inside a LAC block."""
    try:
        text = ex.read_text(FSTAB)
    except OSError:
        return []
    lac, out, inblk = set(), [], False
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("# BEGIN LAC"):
            inblk = True
            continue
        if s.startswith("# END LAC"):
            inblk = False
            continue
        if not s or s.startswith("#"):
            continue
        f = s.split()
        if len(f) >= 4:
            out.append({"source": f[0], "target": f[1].replace("\\040", " "), "fstype": f[2], "options": f[3],
                        "dump": f[4] if len(f) > 4 else "0", "pass": f[5] if len(f) > 5 else "0", "lac": inblk})
    return out


def _fstab_mid(mp: str) -> str:
    return "mount" + mp.replace("/", "-")


def fstab_line(a, uuid: str, fstype: str) -> str:
    opts = ("ro," if a["readonly"] else "") + "defaults,nofail"
    return f"UUID={uuid}  {a['mountpoint']}  {fstype}  {opts}  0  2"


def _fstab_src(a, ctx) -> tuple[str, str]:
    d = find_dev(ctx.executor, a["device"]) or {}
    if not d.get("uuid") or not d.get("fstype") or d["fstype"] in ("crypto_LUKS", "linux_raid_member", "LVM2_member", "swap"):
        raise V.ValidationError("device", f"{a['device']} has no mountable filesystem with a UUID (lsblk UUID/FSTYPE)")
    return d["uuid"], d["fstype"]


def _fstab_guards(a, ctx):
    if a["mountpoint"] in SYSTEM_MOUNTS:
        return [Guard("deny", T("System mount point; refusing.", "시스템 마운트 지점이므로 거부합니다."))]
    other = [e for e in fstab_entries(ctx.executor) if e["target"] == a["mountpoint"] and not e["lac"]]
    if other:
        return [Guard("deny", T(f"/etc/fstab already has an entry for {a['mountpoint']} that LAC did not write ({other[0]['source']}).",
                                f"/etc/fstab 에 LAC 가 쓰지 않은 {a['mountpoint']} 항목이 이미 있습니다 ({other[0]['source']})."))]
    uuid, fstype = _fstab_src(a, ctx)
    return [Guard("confirm", T(f"Adds '{fstab_line(a, uuid, fstype)}' to /etc/fstab. nofail: if the device is missing at boot, the boot "
                               "continues instead of stopping in emergency mode.",
                               f"/etc/fstab 에 '{fstab_line(a, uuid, fstype)}' 를 추가합니다. nofail: 부팅 시 장치가 없어도 응급 모드로 멈추지 않고 "
                               "계속 부팅합니다."))]


def _fstab_plan(a, ctx, present=True):
    remote = getattr(ctx.executor, "remote", False)
    mid = _fstab_mid(a["mountpoint"])
    blk = fstab_line(a, *_fstab_src(a, ctx)) if present else None
    check = ["findmnt", "--verify", "--tab-file", "%s"]
    if remote:
        pre = [command_step(ctx, ["mkdir", "-p", "--", a["mountpoint"]], become=True)] if present else []
        return pre + [managed.remote_step(ctx, FSTAB, mid, blk, validate=check), command_step(ctx, ["systemctl", "daemon-reload"], become=True)]
    pre = [Step(["mkdir", "-p", "--", a["mountpoint"]])] if present else []
    return pre + [managed.step(ctx, FSTAB, mid, blk, validate=check), Step(["systemctl", "daemon-reload"],
                  note=T("systemd turns fstab lines into .mount units (systemd-fstab-generator)", "systemd 는 fstab 줄을 .mount 유닛으로 만듭니다 (systemd-fstab-generator)"))]


def _fstab_check(a, ctx, present=True):
    def ok(r):
        return (r.returncode == 0 and r.stdout.strip().startswith("UUID=")) == present
    return [Check(T(f"findmnt --fstab: {a['mountpoint']} {'listed (UUID=…)' if present else 'gone'}",
                    f"findmnt --fstab: {a['mountpoint']} {'항목 있음 (UUID=…)' if present else '없음'}"),
                  ["findmnt", "--fstab", "-n", "-o", "SOURCE,TARGET,FSTYPE,OPTIONS", "--mountpoint", a["mountpoint"]], ok)]


register(Action(
    id="storage.fstab_add", area="storage", title=T("Mount at boot (/etc/fstab)", "부팅 시 마운트 (/etc/fstab)"), risk="medium",
    privileged=True, helper=True, commands=["findmnt", "systemctl", "mkdir"],
    summary=T("Writes 'UUID=… DIR TYPE defaults,nofail 0 2' into /etc/fstab (UUID survives device renames, nofail keeps the boot going), "
              "checks the file with findmnt --verify first and runs systemctl daemon-reload. Mounting now is separate (Mount).",
              "/etc/fstab 에 'UUID=… 디렉터리 형식 defaults,nofail 0 2' 를 씁니다 (UUID 는 장치 이름이 바뀌어도 유지, nofail 은 부팅 유지). "
              "먼저 findmnt --verify 로 파일을 검사하고 systemctl daemon-reload 를 실행합니다. 지금 마운트하는 것은 별도(마운트)입니다."),
    params=[Param("device", required=True, validate=_device), Param("mountpoint", required=True, validate=lambda v, c: V.mountpoint(v)),
            Param("readonly", kind="bool", default=False)],
    precheck=lambda a, ctx: T("This exact line is already in /etc/fstab.", "같은 줄이 이미 /etc/fstab 에 있습니다.")
    if any(e["lac"] and e["target"] == a["mountpoint"] and e["source"] == "UUID=" + ((find_dev(ctx.executor, a["device"]) or {}).get("uuid") or "?")
           and e["options"].startswith("ro,") == bool(a["readonly"]) for e in fstab_entries(ctx.executor)) else None,
    guards=_fstab_guards, plan=_fstab_plan, remote=_fstab_plan, verify=_fstab_check,
    cli=lambda a: [f"sudo blkid {a['device']}   # UUID", f"echo 'UUID=…  {a['mountpoint']}  TYPE  defaults,nofail  0  2' | sudo tee -a /etc/fstab",
                   "sudo findmnt --verify", "sudo systemctl daemon-reload", f"sudo mount {a['mountpoint']}   # test the line"],
))


def _lac_fstab(v, ctx):
    v = V.abs_path(v, "mountpoint")
    if not any(e["lac"] and e["target"] == v for e in fstab_entries(ctx.executor)):
        raise V.ValidationError("mountpoint", f"no LAC entry for {v} in /etc/fstab")
    return v


register(Action(
    id="storage.fstab_remove", area="storage", title=T("Remove from /etc/fstab", "/etc/fstab 에서 제거"), risk="medium",
    privileged=True, helper=True, commands=["findmnt", "systemctl"],
    summary=T("Removes LAC's line for this mount point from /etc/fstab and runs systemctl daemon-reload (a current mount stays).",
              "이 마운트 지점의 LAC 줄을 /etc/fstab 에서 지우고 systemctl daemon-reload 를 실행합니다 (현재 마운트는 유지)."),
    params=[Param("mountpoint", required=True, validate=_lac_fstab)],
    guards=lambda a, ctx: [Guard("confirm", T(f"{a['mountpoint']} is no longer mounted at boot.", f"부팅 시 {a['mountpoint']} 가 더 이상 마운트되지 않습니다."))],
    plan=lambda a, ctx: _fstab_plan(a, ctx, False), remote=lambda a, ctx: _fstab_plan(a, ctx, False),
    verify=lambda a, ctx: _fstab_check(a, ctx, False),
    cli=lambda a: [f"sudoedit /etc/fstab   # delete the {a['mountpoint']} line", "sudo findmnt --verify", "sudo systemctl daemon-reload"],
))
