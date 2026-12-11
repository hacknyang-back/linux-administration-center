"""RAID (/proc/mdstat) and LVM report parsing, device safety validators."""
import json

import pytest

from lac.core.actions import lvm_raid as LR
from lac.core.models import ExecResult

MDSTAT = """Personalities : [raid1] [raid6] [raid5] [raid4]
md1 : active raid5 loop22[3] loop21[1] loop20[0]
      202752 blocks super 1.2 level 5, 512k chunk, algorithm 2 [3/2] [UU_]
      [=====>...............]  recovery = 27.4% (27904/101376) finish=0.1min speed=27904K/sec

md0 : active raid1 loop11[2](F) loop10[0]
      101376 blocks super 1.2 [2/1] [U_]

md2 : active (auto-read-only) raid1 loop31[1] loop30[0]
      101376 blocks super 1.2 [2/2] [UU]

unused devices: <none>
"""


class Ex:
    remote = False

    def __init__(self, files=None, run=None):
        self.files, self._run = files or {}, run or {}

    def exists(self, p):
        return p in self.files

    def read_text(self, p):
        return self.files[p]

    def run(self, argv, **kw):
        return self._run[argv[0]](argv)


def test_mdstat_states():
    arrays = {a["name"]: a for a in LR.mdstat(Ex({"/proc/mdstat": MDSTAT}))}
    md1, md0, md2 = arrays["md1"], arrays["md0"], arrays["md2"]
    assert md1["level"] == "raid5" and md1["degraded"] and "recovery = 27.4%" in md1["progress"]
    assert [m["dev"] for m in md1["members"]] == ["/dev/loop22", "/dev/loop21", "/dev/loop20"]
    assert md0["degraded"] and md0["status"] == "[2/1] [U_]"
    assert next(m for m in md0["members"] if m["dev"] == "/dev/loop11")["faulty"]
    assert not md2["degraded"] and md2["ro"] == "auto-read-only" and md2["level"] == "raid1"
    assert LR.mdstat(Ex({})) == []


def test_lvm_reports():
    rep = lambda key, rows: ExecResult("exec", "x", [], 0, json.dumps({"report": [{key: rows}]}))  # noqa: E731
    st = LR.parse_lvm([rep("pv", [{"pv_name": "/dev/md0", "vg_name": "vg1", "pv_size": "103809024", "pv_free": "0"}]),
                       rep("vg", [{"vg_name": "vg1", "vg_size": "100663296", "vg_free": "0", "pv_count": "1", "lv_count": "1"}]),
                       rep("lv", [{"lv_name": "data", "vg_name": "vg1", "lv_size": "100663296", "lv_path": "/dev/vg1/data"}])])
    assert st["pvs"][0]["vg_name"] == "vg1" and st["lvs"][0]["lv_path"] == "/dev/vg1/data"
    assert LR.parse_lvm([ExecResult("exec", "x", [], 5, "", "err")] * 3)["pvs"] == []


def test_member_devices_refuse_system_disk_and_mounted(monkeypatch):
    devs = [{"name": "sda", "path": "/dev/sda", "type": "disk", "children": [
                {"name": "sda1", "path": "/dev/sda1", "type": "part", "mountpoint": "/"}]},
            {"name": "loop20", "path": "/dev/loop20", "type": "loop"},
            {"name": "loop21", "path": "/dev/loop21", "type": "loop", "fstype": "ext4", "mountpoint": "/mnt/x"},
            {"name": "loop3", "path": "/dev/loop3", "type": "loop", "fstype": "squashfs", "mountpoint": None}]
    monkeypatch.setattr(LR, "lsblk", lambda ex: devs)
    ctx = type("C", (), {"executor": Ex(), "in_helper": False})()
    v = LR._free_device()
    assert v("/dev/loop20", ctx) == "/dev/loop20"
    for bad in ("/dev/sda", "/dev/sda1", "/dev/loop21", "/dev/loop3", "/dev/nope", "/etc/passwd"):
        with pytest.raises(Exception):
            v(bad, ctx)
    with pytest.raises(Exception):
        LR._devices(minimum=2)(["/dev/loop20", "/dev/loop20"], ctx)      # duplicates


def test_names_and_sizes():
    ctx = None
    assert LR._size("100M", ctx) == "100M" and LR._size("+1.5G", ctx) == "+1.5G"
    for bad in ("100", "-5M", "1M;rm", "100 M"):
        with pytest.raises(Exception):
            LR._size(bad, ctx)
    for bad in ("-vg", "a b", "snapshot1", "..", "x" * 70):
        with pytest.raises(Exception):
            LR._name("vg")(bad, ctx)
    assert LR._md("/dev/md0") == "/dev/md0"
    with pytest.raises(Exception):
        LR._md("/dev/sda")


def test_members_and_parents_are_in_use(monkeypatch):
    devs = [{"name": "loop5", "path": "/dev/loop5", "type": "loop", "fstype": "linux_raid_member",
             "children": [{"name": "md90", "path": "/dev/md90", "type": "raid1"}]},
            {"name": "loop6", "path": "/dev/loop6", "type": "loop", "fstype": "LVM2_member"}]
    monkeypatch.setattr(LR, "lsblk", lambda ex: devs)
    ctx = type("C", (), {"executor": Ex(), "in_helper": False})()
    for dv in ("/dev/loop5", "/dev/loop6"):
        with pytest.raises(Exception):
            LR._free_device()(dv, ctx)
    assert LR._free_device(allow_member=True)("/dev/loop6", ctx) == "/dev/loop6"     # zero-superblock after stop


def test_mounted_lv_is_denied_by_the_guard(monkeypatch):
    devs = [{"name": "lac--test--vg-data", "path": "/dev/mapper/lac--test--vg-data", "type": "lvm", "mountpoint": "/mnt/x"}]
    monkeypatch.setattr(LR, "find_dev", lambda ex, p: next((d for d in devs if d["path"] == p), None))
    monkeypatch.setattr(LR, "_subtree_mounts", lambda d: [d["mountpoint"]] if d.get("mountpoint") else [])
    assert LR.lv_mapper("lac-test-vg/data") == "/dev/mapper/lac--test--vg-data"
    ctx = type("C", (), {"executor": Ex(), "in_helper": False})()
    g = LR._lv_remove_guards({"lv": "lac-test-vg/data"}, ctx)
    assert g[0].level == "deny"


def test_candidates_never_offer_the_os_disk():
    devs = [{"name": "sda", "path": "/dev/sda", "type": "disk", "size": 100 << 30, "children": [
                {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 1 << 20},            # BIOS boot: no fs, unmounted
                {"name": "sda2", "path": "/dev/sda2", "type": "part", "size": 99 << 30, "fstype": "ext4", "mountpoint": "/"}]},
            {"name": "loop20", "path": "/dev/loop20", "type": "loop", "size": 128 << 20},
            {"name": "loop21", "path": "/dev/loop21", "type": "loop", "size": 128 << 20, "fstype": "linux_raid_member"},
            {"name": "loop22", "path": "/dev/loop22", "type": "loop", "size": 0}]
    assert LR.candidates(devs) == ["/dev/loop20"]


def test_raid_create_argv_has_devices_after_options():
    from lac.core import registry as R
    R.load_all()
    argv = R.REGISTRY["raid.create"].plan({"array": "/dev/md90", "level": "1", "devices": ["/dev/loop1", "/dev/loop2"]}, None)[0].argv
    assert "--" not in argv and argv[-2:] == ["/dev/loop1", "/dev/loop2"]     # mdadm ignores devices after "--"
