"""systemd service, process and package actions."""
from __future__ import annotations

import time

from .. import policy
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from .common import check_contains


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
        precheck=(lambda q, exp, verb: lambda a, ctx: (
            T(f"Already {exp}.", f"이미 {exp} 상태입니다.")
            if verb in ("start", "stop", "enable", "disable")
            and ctx.executor.run(["systemctl", q, a["unit"]]).stdout.strip() == exp else None))(_q, _exp, _verb),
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
    if pid == os.getpid() or pid == os.getppid():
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
    verify=_kill_verify, guards=_kill_guards,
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
))
register(Action(
    id="package.remove", area="packages", title=T("Remove packages", "패키지 제거"), risk="high", privileged=True,
    commands=["apt-get", "dpkg-query"],
    summary=T("apt-get remove -y removes packages (purge also deletes their config).", "apt-get remove -y 로 패키지를 제거합니다 (purge 는 설정까지 삭제)."),
    params=[Param("packages", kind="list", required=True, validate=_pkgs), Param("purge", kind="bool", default=False)],
    plan=lambda a, ctx: [Step(["apt-get", "purge" if a["purge"] else "remove", "-y", "--"] + a["packages"], env=APT_ENV, timeout=1800)],
    verify=lambda a, ctx: _pkg_status_checks(a["packages"], False),
    guards=_remove_guards,
))
register(Action(
    id="package.upgrade", area="packages", title=T("Upgrade packages", "패키지 업그레이드"), risk="medium", privileged=True,
    commands=["apt-get"],
    summary=T("apt-get install --only-upgrade upgrades the selected packages; without selection, apt-get upgrade upgrades all.",
              "apt-get install --only-upgrade 로 선택 패키지를, 선택이 없으면 apt-get upgrade 로 전체를 업그레이드합니다."),
    params=[Param("packages", kind="list", default=[], validate=lambda v, c: [V.package(p) for p in v])],
    plan=lambda a, ctx: [Step(["apt-get", "install", "-y", "--only-upgrade", "--"] + a["packages"], env=APT_ENV, timeout=3600)]
    if a["packages"] else [Step(["apt-get", "upgrade", "-y"], env=APT_ENV, timeout=3600)],
    verify=lambda a, ctx: [Check(T("Remaining upgradable", "남은 업그레이드 대상"), ["apt", "list", "--upgradable"],
                                 (lambda r: not any(r.stdout.find(p + "/") >= 0 for p in a["packages"])) if a["packages"] else (lambda r: True))],
    guards=lambda a, ctx: [] if a["packages"] else [Guard("confirm", T("Upgrade ALL upgradable packages.", "업그레이드 가능한 모든 패키지를 업그레이드합니다."))],
))
register(Action(
    id="package.update_index", area="packages", title=T("Refresh package index", "패키지 목록 새로고침"), risk="low", privileged=True,
    commands=["apt-get"],
    summary=T("apt-get update downloads the latest package lists from the configured repositories.",
              "apt-get update 는 저장소에서 최신 패키지 목록을 받습니다."),
    params=[], plan=lambda a, ctx: [Step(["apt-get", "update"], env=APT_ENV, timeout=900)],
    verify=lambda a, ctx: [check_contains(T("Package lists present", "패키지 목록 존재"), ["ls", "/var/lib/apt/lists"], "_Packages")],
))
