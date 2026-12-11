"""systemd service, process and package actions."""
from __future__ import annotations

import time

from .. import policy
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import ansible_step, command_step
from .common import check_contains

# Ansible module arguments per systemctl verb (remote servers)
SVC_ANSIBLE = {"start": {"state": "started"}, "stop": {"state": "stopped"}, "restart": {"state": "restarted"},
               "reload": {"state": "reloaded"}, "enable": {"enabled": True}, "disable": {"enabled": False}}


def _unit(v, ctx):
    v = V.unit(v)
    r = ctx.executor.run(["systemctl", "show", "-p", "LoadState", "--value", v])
    if r.stdout.strip() in ("not-found", ""):
        raise V.ValidationError("unit", f"unit {v} not found")
    return v


def _svc_guards(verb):
    def g(a, ctx):
        u = a["unit"]
        if u in ("lac.service",) and verb in ("stop", "disable", "mask"):
            return [Guard("retype", T("This stops LAC itself.", "LAC 자체가 중지됩니다."), retype=u)]
        if u in policy.CRITICAL_SERVICES and verb in ("stop", "restart", "disable", "mask"):
            return [Guard("retype", T(f"{u} is a critical service. '{verb}' may cut access or break the desktop.",
                                      f"{u} 는 핵심 서비스입니다. '{verb}' 는 접속이 끊기거나 데스크톱이 멈출 수 있습니다."), retype=u)]
        return []
    return g


SVC_VERBS = {
    "start": (T("Start service", "서비스 시작"), "is-active", "active"),
    "stop": (T("Stop service", "서비스 중지"), "is-active", "inactive"),
    "restart": (T("Restart service", "서비스 재시작"), "is-active", "active"),
    "reload": (T("Reload service", "서비스 설정 다시 읽기"), "is-active", "active"),
    "enable": (T("Enable at boot", "부팅 시 자동 시작"), "is-enabled", "enabled"),
    "disable": (T("Disable at boot", "부팅 시 자동 시작 해제"), "is-enabled", "disabled"),
}


def _svc_check(query, expected):
    def check(a, ctx):
        def expect(r):
            # give units a moment to settle (activating -> active)
            return r.stdout.strip() == expected
        return [Check(T(f"systemctl {query} = {expected}", f"systemctl {query} = {expected}"),
                      ["systemctl", query, a["unit"]], expect, retries=10),
                Check(T("Status summary", "상태 요약"), ["systemctl", "status", "--no-pager", "-n", "5", a["unit"]],
                      lambda r: True)]
    return check


def _settle(verb):
    def plan(a, ctx):
        steps = [Step(["systemctl", verb, a["unit"]], timeout=120)]
        return steps
    return plan


for _verb, (_title, _q, _exp) in SVC_VERBS.items():
    register(Action(
        id=f"service.{_verb}", area="services", title=_title, risk="medium", privileged=True,
        commands=["systemctl"],
        summary=T(f"systemctl {_verb} UNIT", f"systemctl {_verb} 유닛"),
        params=[Param("unit", required=True, validate=_unit)],
        plan=_settle(_verb), verify=_svc_check(_q, _exp), guards=_svc_guards(_verb),
        remote=(lambda verb: lambda a, ctx: [ansible_step(ctx, "ansible.builtin.systemd_service",
                                                          {"name": a["unit"], **SVC_ANSIBLE[verb]}, become=True)])(_verb),
        precheck=(lambda q, exp, verb: lambda a, ctx: (
            T(f"Already {exp}.", f"이미 {exp} 상태입니다.")
            if verb in ("start", "stop", "enable", "disable")
            and ctx.executor.run(["systemctl", q, a["unit"]]).stdout.strip() == exp else None))(_q, _exp, _verb),
    ))


def _mask_guards(a, ctx):
    if ctx.executor.run(["systemctl", "is-enabled", a["unit"]]).stdout.strip() == "masked":
        return []                       # already masked: its FragmentPath is the /dev/null link itself; precheck reports no_change
    path = ctx.executor.run(["systemctl", "show", "-p", "FragmentPath", "--value", a["unit"]]).stdout.strip()
    if path.startswith("/etc/systemd/system/"):
        return [Guard("deny", T(f"The unit file itself is {path}: a mask is a /dev/null link at that same path, so systemctl "
                                "refuses. Disable it or remove the file instead.",
                                f"유닛 파일 자체가 {path} 입니다: 마스크는 같은 경로의 /dev/null 링크라서 systemctl 이 거부합니다. "
                                "대신 비활성화하거나 파일을 지우세요."))]
    return _svc_guards("mask")(a, ctx) or [Guard("confirm", T(f"{a['unit']} can no longer be started (also not as a dependency) until unmasked.",
                                                             f"마스크를 해제할 때까지 {a['unit']} 는 시작할 수 없습니다 (의존성으로도)."))]


for _verb, _title in (("mask", T("Mask unit (block every start)", "유닛 마스크 (모든 시작 차단)")),
                      ("unmask", T("Unmask unit", "유닛 마스크 해제"))):
    register(Action(
        id=f"service.{_verb}", area="services", title=_title, risk="medium", privileged=True, commands=["systemctl"],
        summary=T("systemctl mask links the unit file to /dev/null: it can no longer be started, not even as a dependency; "
                  "a running instance keeps running until stopped. unmask removes the link."
                  if _verb == "mask" else "systemctl unmask removes the /dev/null link, so the unit can be started/enabled again.",
                  "systemctl mask 는 유닛 파일을 /dev/null 로 연결해 의존성으로도 시작되지 않게 합니다. 실행 중인 인스턴스는 중지할 때까지 "
                  "계속 실행됩니다. unmask 는 그 연결을 지웁니다." if _verb == "mask" else "systemctl unmask 는 /dev/null 연결을 지워 다시 시작/활성화할 수 있게 합니다."),
        params=[Param("unit", required=True, validate=_unit)],
        plan=(lambda verb: lambda a, ctx: [Step(["systemctl", verb, a["unit"]])])(_verb),
        remote=(lambda m: lambda a, ctx: [ansible_step(ctx, "ansible.builtin.systemd_service", {"name": a["unit"], "masked": m}, become=True)])(_verb == "mask"),
        verify=(lambda m: lambda a, ctx: [Check(T(f"systemctl is-enabled {'= masked' if m else '≠ masked'}", f"systemctl is-enabled {'= masked' if m else '≠ masked'}"),
                                                ["systemctl", "is-enabled", a["unit"]], lambda r: (r.stdout.strip() == "masked") == m)])(_verb == "mask"),
        precheck=(lambda m: lambda a, ctx: T("Already masked." if m else "Not masked.", "이미 마스크됨." if m else "마스크되어 있지 않습니다.")
                  if (ctx.executor.run(["systemctl", "is-enabled", a["unit"]]).stdout.strip() == "masked") == m else None)(_verb == "mask"),
        guards=_mask_guards if _verb == "mask" else None,
    ))

TARGETS = ["multi-user.target", "graphical.target"]


register(Action(
    id="service.set_default", area="services", title=T("Default boot target", "기본 부팅 타깃"), risk="medium", privileged=True,
    commands=["systemctl"],
    summary=T("systemctl set-default TARGET points default.target at multi-user.target (text console, like runlevel 3) or "
              "graphical.target (desktop, runlevel 5). It takes effect at the next boot; `systemctl isolate` would switch now.",
              "systemctl set-default 타깃 은 default.target 을 multi-user.target (텍스트 콘솔, 런레벨 3) 또는 graphical.target "
              "(데스크톱, 런레벨 5) 로 연결합니다. 다음 부팅부터 적용되며, 즉시 바꾸려면 systemctl isolate 를 씁니다."),
    params=[Param("target", kind="choice", choices=TARGETS, required=True)],
    precheck=lambda a, ctx: T(f"Default is already {a['target']}.", f"이미 기본값이 {a['target']} 입니다.")
    if ctx.executor.run(["systemctl", "get-default"]).stdout.strip() == a["target"] else None,
    guards=lambda a, ctx: [Guard("confirm", T(f"At the next boot the system starts {a['target']}"
                                              + (" (no desktop login screen)." if a["target"] == "multi-user.target" else "."),
                                              f"다음 부팅부터 {a['target']} 로 시작합니다"
                                              + (" (데스크톱 로그인 화면 없음)." if a["target"] == "multi-user.target" else ".")))],
    plan=lambda a, ctx: [Step(["systemctl", "set-default", a["target"]])],
    remote=lambda a, ctx: [command_step(ctx, ["systemctl", "set-default", a["target"]], become=True)],
    verify=lambda a, ctx: [Check(T(f"systemctl get-default = {a['target']}", f"systemctl get-default = {a['target']}"),
                                 ["systemctl", "get-default"], lambda r: r.stdout.strip() == a["target"])],
))


# ------------------------------------------------------------------ processes
def _pid(v, ctx):
    v = V.int_range(v, 2, 4194304, "pid")
    if not ctx.executor.exists(f"/proc/{v}"):
        raise V.ValidationError("pid", "no such process")
    return v


def _proc_owner(ctx, pid) -> str:
    try:
        return ctx.executor.stat(f"/proc/{pid}")["owner"]
    except OSError:
        return ""


def _kill_guards(a, ctx):
    import os
    pid = a["pid"]
    if not getattr(ctx.executor, "remote", False) and pid in (os.getpid(), os.getppid()):
        return [Guard("deny", T("This is the LAC server process.", "LAC 서버 프로세스입니다."))]
    r = ctx.executor.run(["ps", "-o", "comm=,user=", "-p", str(pid)])
    parts = r.stdout.split()
    comm = parts[0] if parts else "?"
    user = parts[1] if len(parts) > 1 else "?"
    if comm in ("systemd", "init", "sshd", "NetworkManager", "dbus-daemon", "Xorg", "gnome-shell", "gdm3",
                "systemd-journal", "systemd-logind", "polkitd", "Xwayland"):
        return [Guard("retype", T(f"{comm} (PID {pid}) is a core system process. Killing it may crash the session or system.",
                                  f"{comm} (PID {pid}) 는 핵심 시스템 프로세스입니다. 종료하면 세션이나 시스템이 멈출 수 있습니다."),
                      retype=comm)]
    return [Guard("confirm", T(f"Send SIG{a['signal']} to {comm} (PID {pid}, user {user}).",
                               f"{comm} (PID {pid}, 사용자 {user}) 에 SIG{a['signal']} 전송."))]


def _kill_verify(a, ctx):
    def gone():
        if a["signal"] not in ("TERM", "KILL", "INT"):
            return True, "signal delivered (process is expected to keep running)"
        for _ in range(20):
            if not ctx.executor.exists(f"/proc/{a['pid']}"):
                return True, f"PID {a['pid']} has exited"
            time.sleep(0.15)
        return False, f"PID {a['pid']} is still running (it may ignore SIG{a['signal']}; try KILL)"
    return [Check(T("Process has exited", "프로세스 종료 확인"), api=gone, api_label=f"poll /proc/{a['pid']} (ps -p {a['pid']})")]


register(Action(
    id="process.kill", area="processes", title=T("Send signal / end process", "프로세스 종료 (시그널)"), risk="medium",
    privileged=lambda a, ctx: _proc_owner(ctx, a["pid"]) != ctx.app_user, helper=True,
    commands=["kill", "ps"],
    summary=T("kill -s SIGNAL PID. TERM asks politely, KILL cannot be ignored, HUP often reloads config.",
              "kill -s 시그널 PID. TERM 은 정상 종료 요청, KILL 은 강제 종료, HUP 은 보통 설정 다시 읽기."),
    params=[Param("pid", kind="int", required=True, validate=_pid),
            Param("signal", kind="choice", choices=["TERM", "KILL", "HUP", "INT", "STOP", "CONT"], default="TERM")],
    plan=lambda a, ctx: [Step(["kill", "-s", a["signal"], str(a["pid"])])],
    remote=lambda a, ctx: [command_step(ctx, ["kill", "-s", a["signal"], str(a["pid"])],
                                        become=_proc_owner(ctx, a["pid"]) != ctx.app_user)],
    verify=_kill_verify, guards=_kill_guards,
))


def _nice(v, ctx):
    return V.int_range(v, -20, 19, "nice")


def _cur_nice(ctx, pid) -> int | None:
    r = ctx.executor.run(["ps", "-o", "ni=", "-p", str(pid)])
    try:
        return int(r.stdout.strip())
    except ValueError:
        return None


def _renice_needs_root(a, ctx) -> bool:
    cur = _cur_nice(ctx, a["pid"])
    # renice(1): only root may lower a nice value or change another user's process
    return _proc_owner(ctx, a["pid"]) != ctx.app_user or cur is None or a["nice"] < cur


def _renice_guards(a, ctx):
    r = ctx.executor.run(["ps", "-o", "comm=,user=", "-p", str(a["pid"])])
    comm, user = (r.stdout.split() + ["?", "?"])[:2]
    cur = _cur_nice(ctx, a["pid"])
    if a["nice"] == cur:
        return []
    return [Guard("confirm", T(f"{comm} (PID {a['pid']}, user {user}): nice {cur} → {a['nice']} "
                               f"({'more CPU share when busy' if a['nice'] < (cur or 0) else 'less CPU share when busy'}).",
                               f"{comm} (PID {a['pid']}, 사용자 {user}): nice {cur} → {a['nice']} "
                               f"({'CPU 경쟁 시 더 많은 몫' if a['nice'] < (cur or 0) else 'CPU 경쟁 시 더 적은 몫'})."))]


def _renice_argv(a):
    return ["renice", "-n", str(a["nice"]), "-p", str(a["pid"])]


register(Action(
    id="process.renice", area="processes", title=T("Change priority (renice)", "우선순위 변경 (renice)"), risk="low",
    privileged=_renice_needs_root, helper=True, commands=["renice", "ps"],
    summary=T("renice -n N -p PID sets the nice value (-20 highest … 19 lowest priority). Only root may lower it.",
              "renice -n N -p PID 는 nice 값을 정합니다 (-20 가장 높음 … 19 가장 낮은 우선순위). 낮추는 것은 root 만 가능합니다."),
    params=[Param("pid", kind="int", required=True, validate=_pid), Param("nice", kind="int", required=True, validate=_nice)],
    precheck=lambda a, ctx: T(f"PID {a['pid']} already runs at nice {a['nice']}.", f"PID {a['pid']} 는 이미 nice {a['nice']} 입니다.")
    if _cur_nice(ctx, a["pid"]) == a["nice"] else None,
    plan=lambda a, ctx: [Step(_renice_argv(a))],
    remote=lambda a, ctx: [command_step(ctx, _renice_argv(a), become=_renice_needs_root(a, ctx))],
    verify=lambda a, ctx: [Check(T(f"ps: nice of PID {a['pid']} is {a['nice']}", f"ps: PID {a['pid']} 의 nice 가 {a['nice']}"),
                                 ["ps", "-o", "ni=", "-p", str(a["pid"])], lambda r: r.stdout.strip() == str(a["nice"]))],
    guards=_renice_guards,
))


# ------------------------------------------------------------------ packages
APT_ENV = {"DEBIAN_FRONTEND": "noninteractive", "APT_LISTCHANGES_FRONTEND": "none"}


def _pkgs(v, ctx):
    if not v:
        raise V.ValidationError("packages", "select at least one package")
    return [V.package(p) for p in v]


def _pkg_status_checks(pkgs, installed: bool):
    out = []
    for p in pkgs:
        out.append(Check(T(f"{p} {'installed' if installed else 'not installed'} (dpkg-query)",
                           f"{p} {'설치됨' if installed else '제거됨'} (dpkg-query)"),
                         ["dpkg-query", "-W", "-f=${Status} ${Version}", p],
                         (lambda r: r.returncode == 0 and "install ok installed" in r.stdout) if installed
                         else (lambda r: "install ok installed" not in r.stdout)))
    return out


def _remove_guards(a, ctx):
    ess = [p for p in a["packages"] if p.split(":")[0] in policy.ESSENTIAL_PACKAGES]
    if ess:
        return [Guard("retype", T(f"Essential package(s): {', '.join(ess)}. Removing them can break the system or cut access.",
                                  f"필수 패키지: {', '.join(ess)}. 제거하면 시스템이 손상되거나 접속이 끊길 수 있습니다."),
                      retype=ess[0])]
    return [Guard("confirm", T("Remove packages (configuration files are kept unless purge).",
                               "패키지를 제거합니다 (purge 가 아니면 설정 파일은 유지)."))]


register(Action(
    id="package.install", area="packages", title=T("Install packages", "패키지 설치"), risk="medium", privileged=True,
    commands=["apt-get", "dpkg-query"],
    summary=T("apt-get install -y installs packages and their dependencies.", "apt-get install -y 로 패키지와 의존성을 설치합니다."),
    params=[Param("packages", kind="list", required=True, validate=_pkgs)],
    plan=lambda a, ctx: [Step(["apt-get", "install", "-y", "--no-install-recommends", "--"] + a["packages"], env=APT_ENV, timeout=1800)],
    verify=lambda a, ctx: _pkg_status_checks(a["packages"], True),
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.apt", {"name": a["packages"], "state": "present",
                                                                     "install_recommends": False}, become=True, timeout=1800)],
))
register(Action(
    id="package.remove", area="packages", title=T("Remove packages", "패키지 제거"), risk="high", privileged=True,
    commands=["apt-get", "dpkg-query"],
    summary=T("apt-get remove -y removes packages (purge also deletes their config).", "apt-get remove -y 로 패키지를 제거합니다 (purge 는 설정까지 삭제)."),
    params=[Param("packages", kind="list", required=True, validate=_pkgs), Param("purge", kind="bool", default=False)],
    plan=lambda a, ctx: [Step(["apt-get", "purge" if a["purge"] else "remove", "-y", "--"] + a["packages"], env=APT_ENV, timeout=1800)],
    verify=lambda a, ctx: _pkg_status_checks(a["packages"], False),
    guards=_remove_guards,
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.apt", {"name": a["packages"], "state": "absent", "purge": a["purge"]},
                                        become=True, timeout=1800)],
))
def _upgradable(ex) -> set[str]:
    return {ln.split("/", 1)[0] for ln in ex.run(["apt", "list", "--upgradable"]).stdout.splitlines() if "/" in ln and "[" in ln}


def _upgrade_verify(a, ctx):
    before = _upgradable(ctx.executor) - _held(ctx.executor)
    if a["packages"]:
        return [Check(T("apt list --upgradable no longer lists them", "apt list --upgradable 에서 사라짐"), ["apt", "list", "--upgradable"],
                      lambda r: not ({ln.split("/", 1)[0] for ln in r.stdout.splitlines() if "/" in ln} & set(a["packages"])))]
    return [Check(T(f"of the {len(before)} not-held upgradable packages, fewer remain (phased updates may stay)",
                    f"고정되지 않은 업그레이드 대상 {len(before)}개 중 남은 것이 줄어듦 (단계적 배포 패키지는 남을 수 있음)"),
                  ["apt", "list", "--upgradable"], lambda r: len({ln.split("/", 1)[0] for ln in r.stdout.splitlines() if "/" in ln and "[" in ln} & before) < len(before))]


register(Action(
    id="package.upgrade", area="packages", title=T("Upgrade packages", "패키지 업그레이드"), risk="medium", privileged=True,
    commands=["apt-get"],
    summary=T("apt-get install --only-upgrade upgrades the selected packages; without selection, apt-get upgrade upgrades all.",
              "apt-get install --only-upgrade 로 선택 패키지를, 선택이 없으면 apt-get upgrade 로 전체를 업그레이드합니다."),
    params=[Param("packages", kind="list", default=[], validate=lambda v, c: [V.package(p) for p in v])],
    plan=lambda a, ctx: [Step(["apt-get", "install", "-y", "--only-upgrade", "--"] + a["packages"], env=APT_ENV, timeout=3600)]
    if a["packages"] else [Step(["apt-get", "upgrade", "-y"], env=APT_ENV, timeout=3600)],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.apt", {"name": a["packages"], "state": "latest", "only_upgrade": True}
                                        if a["packages"] else {"upgrade": "yes"}, become=True, timeout=3600)],
    verify=_upgrade_verify,
    precheck=lambda a, ctx: None if (set(a["packages"]) & _upgradable(ctx.executor) if a["packages"] else _upgradable(ctx.executor) - _held(ctx.executor))
    else T("Nothing to upgrade (apt list --upgradable; held packages are kept back).", "업그레이드할 것이 없습니다 (apt list --upgradable; 고정된 패키지는 제외)."),
    guards=lambda a, ctx: ([] if a["packages"] else [Guard("confirm", T("Upgrade ALL upgradable packages.", "업그레이드 가능한 모든 패키지를 업그레이드합니다."))])
    + [Guard("warn", T(f"Held (apt-mark hold): {', '.join(sorted(h))} — apt keeps them back"
                       + ("; naming one explicitly makes apt-get refuse ('Held packages were changed')." if a["packages"] else "."),
                       f"고정됨 (apt-mark hold): {', '.join(sorted(h))} — apt 가 업그레이드하지 않습니다"
                       + ("; 직접 지정하면 apt-get 이 거부합니다 ('Held packages were changed')." if a["packages"] else ".")))
       for h in [(set(a["packages"]) or _upgradable(ctx.executor)) & _held(ctx.executor)] if h],
))
register(Action(
    id="package.update_index", area="packages", title=T("Refresh package index", "패키지 목록 새로고침"), risk="low", privileged=True,
    commands=["apt-get"],
    summary=T("apt-get update downloads the latest package lists from the configured repositories.",
              "apt-get update 는 저장소에서 최신 패키지 목록을 받습니다."),
    params=[], plan=lambda a, ctx: [Step(["apt-get", "update"], env=APT_ENV, timeout=900)],
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.apt", {"update_cache": True}, become=True, timeout=900)],
    verify=lambda a, ctx: [check_contains(T("Package lists present", "패키지 목록 존재"), ["ls", "/var/lib/apt/lists"], "_Packages")],
))


# ------------------------------------------------------------------ apt-mark hold / unhold
def _held(ex) -> set[str]:
    return set(ex.run(["apt-mark", "showhold"]).stdout.split())


def _installed_pkg(v, ctx):
    v = V.package(v)
    if ctx.executor.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}", "--", v]).stdout[1:2] != "i":
        raise V.ValidationError("package", "not installed")
    return v


for _verb, _title in (("hold", T("Hold package version", "패키지 버전 고정")), ("unhold", T("Release hold", "버전 고정 해제"))):
    register(Action(
        id=f"package.{_verb}", area="packages", title=_title, risk="low", privileged=True, commands=["apt-mark"],
        summary=T(f"apt-mark {_verb} PKG. A held package is not upgraded (apt upgrade lists it as 'kept back') until released.",
                  f"apt-mark {_verb} 패키지. 고정된 패키지는 해제할 때까지 업그레이드되지 않습니다 (apt upgrade 에서 'kept back')."),
        params=[Param("package", required=True, validate=_installed_pkg)],
        precheck=(lambda verb: lambda a, ctx: T("Already in that state.", "이미 그 상태입니다.")
                  if (a["package"] in _held(ctx.executor)) == (verb == "hold") else None)(_verb),
        plan=(lambda verb: lambda a, ctx: [Step(["apt-mark", verb, a["package"]])])(_verb),
        remote=(lambda verb: lambda a, ctx: [command_step(ctx, ["apt-mark", verb, a["package"]], become=True)])(_verb),
        verify=(lambda verb: lambda a, ctx: [Check(T(f"apt-mark showhold {'lists' if verb == 'hold' else 'does not list'} it",
                                                     f"apt-mark showhold 에 {'있음' if verb == 'hold' else '없음'}"),
                                                   ["apt-mark", "showhold"], lambda r: (a["package"] in r.stdout.split()) == (verb == "hold"))])(_verb),
    ))
