"""Kernel parameters (sysctl(8), sysctl.d(5)) and the time zone (timedatectl(1)).

sysctl: the live value is /proc/sys/<key with . → /> (what `sysctl -n` prints). At boot systemd-sysctl applies
/usr/lib/sysctl.d, /run/sysctl.d, /etc/sysctl.d (*.conf, sorted by file name, later wins) and /etc/sysctl.conf (Ubuntu links it
as 99-sysctl.conf). LAC writes one block per key into /etc/sysctl.d/99-zz-lac.conf — the name sorts after 99-sysctl.conf so the
LAC value is the one that wins at boot; the page shows every other file that sets the same key.
"""
from __future__ import annotations

import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step

LAC_FILE = "/etc/sysctl.d/99-zz-lac.conf"
DIRS = ["/usr/lib/sysctl.d", "/run/sysctl.d", "/etc/sysctl.d"]
KEY_RE = re.compile(r"[a-z0-9_][a-z0-9_.\-]{0,150}")
VAL_RE = re.compile(r"[^\x00-\x1f#;]{1,200}")
COMMON = ["net.ipv4.ip_forward", "net.ipv6.conf.all.forwarding", "net.ipv4.icmp_echo_ignore_all", "net.ipv4.tcp_syncookies",
          "net.ipv4.conf.all.rp_filter", "net.core.somaxconn", "net.ipv4.ip_local_port_range", "vm.swappiness", "vm.dirty_ratio",
          "vm.overcommit_memory", "fs.file-max", "fs.inotify.max_user_watches", "kernel.pid_max", "kernel.dmesg_restrict",
          "kernel.hostname", "kernel.sysrq"]


def norm(key: str) -> str:
    return key.strip().replace("/", ".")


def proc(key: str) -> str:
    return "/proc/sys/" + key.replace(".", "/")


def live(ex, key):
    try:
        return " ".join(ex.read_text(proc(key)).split())
    except OSError:
        return None


def conf_files(ex) -> list[str]:
    names = {}
    for d in DIRS:
        try:
            for e in ex.list_dir(d):
                n = e["name"] if isinstance(e, dict) else e
                if n.endswith(".conf"):
                    names[n] = f"{d}/{n}"           # same name in a later dir masks the earlier one (sysctl.d(5))
        except OSError:
            pass
    files = [names[n] for n in sorted(names)]
    return files + (["/etc/sysctl.conf"] if "99-sysctl.conf" not in names else [])


def settings(ex) -> list[dict]:
    """every key=value in the boot-time files, in the order they are applied."""
    out = []
    for f in conf_files(ex):
        try:
            text = ex.read_text(f)
        except OSError:
            continue
        lac = {b.split("=", 1)[0].strip() for b in managed.blocks(text).values() if "=" in b} if f == LAC_FILE else set()
        for ln in text.splitlines():
            s = ln.strip()
            if not s or s[0] in "#;" or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = norm(k.lstrip("-"))
            out.append({"file": f, "key": k, "value": " ".join(v.split()), "lac": k in lac})
    return out


def state(ex, q: str = "") -> dict:
    conf = settings(ex)
    keys = list(COMMON)
    if q:
        r = ex.run(["sysctl", "-a", "-N"])
        keys = [k for k in r.stdout.split() if q in k][:200]
    for c in conf:
        if c["key"] not in keys and (not q or q in c["key"]):
            keys.append(c["key"])
    rows = [{"key": k, "value": live(ex, k), "boot": [c for c in conf if c["key"] == k]} for k in keys]
    return {"rows": [r for r in rows if r["value"] is not None or r["boot"]], "lac_file": LAC_FILE}


def _key(v, ctx):
    v = norm(str(v or ""))
    if not KEY_RE.fullmatch(v) or ".." in v:
        raise V.ValidationError("key", "e.g. net.ipv4.ip_forward")
    if not ctx.executor.exists(proc(v)):
        raise V.ValidationError("key", f"{v}: no such kernel parameter ({proc(v)})")
    return v


def _value(v, ctx):
    v = " ".join(str(v or "").split())
    if not VAL_RE.fullmatch(v):
        raise V.ValidationError("value", "one line, no # or ;")
    return v


def _set_guards(a, ctx):
    cur = live(ctx.executor, a["key"])
    msg = T(f"{a['key']}: {cur} → {a['value']}" + (" (also at boot)" if a["persist"] else " (until reboot)"),
            f"{a['key']}: {cur} → {a['value']}" + (" (부팅 후에도)" if a["persist"] else " (재부팅 전까지)"))
    if a["key"].startswith("net.") and getattr(ctx.executor, "remote", False):
        return [Guard("retype", T(msg["en"] + " A network parameter can cut LAC's SSH connection to this server.",
                                  msg["ko"] + " 네트워크 파라미터는 이 서버로의 LAC SSH 연결을 끊을 수 있습니다."), retype=a["key"])]
    return [Guard("confirm", msg)]


def _set_plan(a, ctx):
    w = ["sysctl", "-w", f"{a['key']}={a['value']}"]
    remote = getattr(ctx.executor, "remote", False)
    steps = []
    if a["persist"]:
        blk = f"{a['key']} = {a['value']}"
        steps.append(managed.remote_step(ctx, LAC_FILE, "sysctl-" + a["key"], blk, backup=False) if remote
                     else managed.step(ctx, LAC_FILE, "sysctl-" + a["key"], blk))
    return steps + [command_step(ctx, w, become=True) if remote else Step(w, note=T("change the running kernel now", "실행 중인 커널 값을 지금 변경"))]


def _same(a, b) -> bool:
    return " ".join(str(a).split()) == " ".join(str(b).split())


register(Action(
    id="sysctl.set", area="system", title=T("Set kernel parameter", "커널 파라미터 설정"), risk="medium", privileged=True, helper=True,
    commands=["sysctl"],
    summary=T("sysctl -w KEY=VALUE changes the running kernel (gone after a reboot); with 'at boot' LAC also writes KEY = VALUE into "
              f"{LAC_FILE}, which systemd-sysctl applies at every boot.",
              f"sysctl -w 키=값 은 실행 중인 커널을 바꿉니다 (재부팅하면 사라짐). '부팅 시에도' 를 고르면 {LAC_FILE} 에도 키 = 값 을 써서 "
              "부팅할 때마다 systemd-sysctl 이 적용합니다."),
    params=[Param("key", required=True, validate=_key), Param("value", required=True, validate=_value), Param("persist", kind="bool", default=False)],
    precheck=lambda a, ctx: T("Already this value" + (" (and in the LAC file)" if a["persist"] else "") + ".", "이미 이 값입니다.")
    if _same(live(ctx.executor, a["key"]), a["value"]) and (not a["persist"] or any(
        c["lac"] and c["key"] == a["key"] and _same(c["value"], a["value"]) for c in settings(ctx.executor))) else None,
    guards=_set_guards, plan=_set_plan, remote=_set_plan,
    verify=lambda a, ctx: [Check(T(f"sysctl -n {a['key']} = {a['value']}", f"sysctl -n {a['key']} = {a['value']}"), ["sysctl", "-n", a["key"]],
                                 lambda r: _same(r.stdout, a["value"]))]
    + ([Check(T(f"{LAC_FILE} has {a['key']}", f"{LAC_FILE} 에 {a['key']}"), ["grep", "-x", f"{a['key']} = {a['value']}", LAC_FILE],
              lambda r: r.returncode == 0)] if a["persist"] else []),
    cli=lambda a: [f"sudo sysctl -w {a['key']}={a['value']}"] + ([f"echo '{a['key']} = {a['value']}' | sudo tee -a {LAC_FILE}", "sudo sysctl --system"] if a["persist"] else [])
    + [f"sysctl {a['key']}"],
))


def _lac_key(v, ctx):
    v = _key(v, ctx)
    if not any(c["lac"] and c["key"] == v for c in settings(ctx.executor)):
        raise V.ValidationError("key", f"{v} is not in {LAC_FILE}")
    return v


register(Action(
    id="sysctl.unpersist", area="system", title=T("Remove kernel parameter from boot", "커널 파라미터 부팅 설정 삭제"), risk="low",
    privileged=True, helper=True, commands=["sysctl"],
    summary=T(f"Removes KEY from {LAC_FILE}. The running value stays until the next boot (or set it now with sysctl -w).",
              f"{LAC_FILE} 에서 키를 지웁니다. 실행 중인 값은 다음 부팅까지 그대로입니다 (지금 바꾸려면 sysctl -w)."),
    params=[Param("key", required=True, validate=_lac_key)],
    plan=lambda a, ctx: [managed.step(ctx, LAC_FILE, "sysctl-" + a["key"], None)],
    remote=lambda a, ctx: [managed.remote_step(ctx, LAC_FILE, "sysctl-" + a["key"], None, backup=False)],
    verify=lambda a, ctx: [Check(T(f"{LAC_FILE} no longer sets {a['key']}", f"{LAC_FILE} 에 {a['key']} 없음"),
                                 ["grep", "-E", f"^{re.escape(a['key'])} =", LAC_FILE], lambda r: r.returncode != 0)],
))


# ------------------------------------------------------------------ time zone
def tz_state(ex) -> dict:
    kv = dict(ln.split("=", 1) for ln in ex.run(["timedatectl", "show"]).stdout.splitlines() if "=" in ln)
    return {"timezone": kv.get("Timezone"), "local_rtc": kv.get("LocalRTC"), "ntp": kv.get("NTP"), "synced": kv.get("NTPSynchronized"),
            "now": ex.run(["date", "+%Y-%m-%d %H:%M:%S %Z (%z)"]).stdout.strip(), "utc": ex.run(["date", "-u", "+%Y-%m-%d %H:%M:%S UTC"]).stdout.strip()}


def zones(ex) -> list[str]:
    return ex.run(["timedatectl", "list-timezones"]).stdout.split()


def _zone(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", v) or v not in zones(ctx.executor):
        raise V.ValidationError("timezone", f"{v}: not in timedatectl list-timezones")
    return v


register(Action(
    id="timezone.set", area="system", title=T("Set time zone", "시간대 설정"), risk="low", privileged=True, helper=True,
    commands=["timedatectl"],
    summary=T("timedatectl set-timezone ZONE points /etc/localtime at /usr/share/zoneinfo/ZONE. The clock itself (UTC) does not "
              "change, only how local time is shown; services that read the zone at start may need a restart.",
              "timedatectl set-timezone 시간대 는 /etc/localtime 이 /usr/share/zoneinfo/시간대 를 가리키게 합니다. 시계 자체(UTC) 는 "
              "그대로이고 지역 시간 표시만 바뀝니다. 시작할 때 시간대를 읽는 서비스는 재시작이 필요할 수 있습니다."),
    params=[Param("timezone", required=True, validate=_zone)],
    precheck=lambda a, ctx: T("Already this time zone.", "이미 이 시간대입니다.") if tz_state(ctx.executor)["timezone"] == a["timezone"] else None,
    guards=lambda a, ctx: [Guard("confirm", T(f"Time zone {tz_state(ctx.executor)['timezone']} → {a['timezone']}.",
                                              f"시간대 {tz_state(ctx.executor)['timezone']} → {a['timezone']}."))],
    plan=lambda a, ctx: [Step(["timedatectl", "set-timezone", a["timezone"]])],
    remote=lambda a, ctx: [command_step(ctx, ["timedatectl", "set-timezone", a["timezone"]], become=True)],
    verify=lambda a, ctx: [Check(T(f"timedatectl: Timezone={a['timezone']}", f"timedatectl: Timezone={a['timezone']}"),
                                 ["timedatectl", "show", "-p", "Timezone", "--value"], lambda r: r.stdout.strip() == a["timezone"]),
                           Check(T("/etc/localtime points at it", "/etc/localtime 이 가리킴"), ["readlink", "-f", "/etc/localtime"],
                                 lambda r: r.stdout.strip().endswith("/" + a["timezone"]))],
))
