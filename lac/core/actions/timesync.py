"""Time synchronisation: systemd-timesyncd / chrony (timedatectl(1), chronyc(1), chrony.conf(5)).

Status is read without root: `timedatectl show`, `timedatectl timesync-status` (timesyncd), `chronyc -N -c sources` and
`chronyc -c tracking` (chronyc monitoring commands work over 127.0.0.1:323 for any user).
Changes (chrony): NTP sources as managed blocks in /etc/chrony/sources.d/lac.sources (+ `chronyc reload sources`, no
restart); serving time to clients = `allow <network>` blocks in /etc/chrony/conf.d/lac.conf (+ restart chrony, then chronyd
listens on 123/udp). `timedatectl set-ntp` switches the NTP service on/off.
"""
from __future__ import annotations

import ipaddress
import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Param, Step, T, register
from ..remote import same_argv

SOURCES = "/etc/chrony/sources.d/lac.sources"
CONFD = "/etc/chrony/conf.d/lac.conf"
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,252})$|^[0-9a-fA-F:]{2,39}$")
STATE = {"*": "selected", "+": "combined", "-": "not combined", "?": "unreachable", "x": "falseticker", "~": "too variable"}


def parse_kv(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        m = re.match(r"^\s*([A-Za-z][\w ]*?)\s*[=:]\s*(.*)$", ln)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def parse_sources(text: str) -> list[dict]:
    out = []
    for ln in text.splitlines():
        p = ln.split(",")
        if len(p) >= 10:
            out.append({"mode": p[0], "state": p[1], "state_text": STATE.get(p[1], p[1]), "name": p[2], "stratum": int(p[3] or 0),
                        "poll": int(p[4] or 0), "reach": int(p[5] or "0", 8), "last_rx": p[6], "offset": float(p[7] or 0), "error": float(p[9] or 0)})
    return out


def parse_tracking(text: str) -> dict:
    p = text.strip().split(",")
    if len(p) < 14:
        return {}
    return {"ref_id": p[0], "ref_name": p[1], "stratum": int(p[2] or 0), "system_offset": float(p[4] or 0), "last_offset": float(p[5] or 0),
            "rms_offset": float(p[6] or 0), "frequency_ppm": float(p[7] or 0), "root_delay": float(p[10] or 0), "leap": p[13]}


def _chrony(v, ctx):
    if not ctx.executor.which("chronyc"):
        raise V.ValidationError("host", "chrony is not installed")
    return v


def _host(v, ctx):
    v = (v or "").strip()
    if not HOST_RE.fullmatch(v):
        raise V.ValidationError("host", "NTP server host name or IP address")
    return _chrony(v, ctx)


def _net(v, ctx):
    try:
        v = str(ipaddress.ip_network((v or "").strip(), strict=False))
    except ValueError:
        raise V.ValidationError("network", "network such as 192.168.111.0/24 or 127.0.0.1/32")
    return _chrony(v, ctx)


def _src_line(a):
    return f"{a['kind']} {a['host']}" + (" iburst" if a["iburst"] else "")


def _sources_check(a, present):
    return Check(T(f"chronyc -N sources {'lists' if present else 'no longer lists'} {a['host']}",
                   f"chronyc -N sources 에 {a['host']} {'표시' if present else '없음'}"), ["chronyc", "-N", "-c", "sources"],
                 lambda r: any(s["name"] == a["host"] for s in parse_sources(r.stdout)) == present, retries=3)


def _src_steps(ctx, a, remote, remove=False):
    w = managed.remote_step if remote else managed.step
    block = w(ctx, SOURCES, f"ntp {a['host']}", None if remove else _src_line(a))
    pre, post = [Step(["mkdir", "-p", "/etc/chrony/sources.d"])], [Step(["chronyc", "reload", "sources"])]
    if remote:
        pre, post = same_argv(lambda a_, c_: pre)(a, ctx), same_argv(lambda a_, c_: post)(a, ctx)
    return pre + [block] + post


register(Action(
    id="time.source_add", area="services", title=T("Add NTP source (chrony)", "NTP 소스 추가 (chrony)"), risk="low", privileged=True,
    helper=True, commands=["chronyc"],
    summary=T("Adds 'server|pool HOST iburst' to /etc/chrony/sources.d/lac.sources and runs chronyc reload sources (no restart).",
              "/etc/chrony/sources.d/lac.sources 에 'server|pool 호스트 iburst' 를 쓰고 chronyc reload sources 를 실행합니다 (재시작 없음)."),
    params=[Param("host", required=True, validate=_host), Param("kind", kind="choice", choices=["server", "pool"], default="server"),
            Param("iburst", kind="bool", default=True)],
    plan=lambda a, ctx: _src_steps(ctx, a, False), remote=lambda a, ctx: _src_steps(ctx, a, True),
    cli=lambda a: [f"echo '{_src_line(a)}' | sudo tee -a {SOURCES}", "sudo chronyc reload sources", "chronyc -N sources -v"],
    verify=lambda a, ctx: [_sources_check(a, True)],
))

register(Action(
    id="time.source_remove", area="services", title=T("Remove NTP source", "NTP 소스 삭제"), risk="low", privileged=True, helper=True,
    commands=["chronyc"],
    summary=T("Removes the LAC source line and reloads chrony's sources.", "LAC 가 추가한 소스 줄을 지우고 chrony 소스를 다시 읽습니다."),
    params=[Param("host", required=True, validate=_host)],
    plan=lambda a, ctx: _src_steps(ctx, {**a, "kind": "server", "iburst": True}, False, True),
    remote=lambda a, ctx: _src_steps(ctx, {**a, "kind": "server", "iburst": True}, True, True),
    verify=lambda a, ctx: [_sources_check(a, False)],
))


def _allow_steps(ctx, a, remote, remove=False):
    w = managed.remote_step if remote else managed.step
    block = w(ctx, CONFD, f"ntp allow {a['network']}", None if remove else f"allow {a['network']}")
    pre, post = [Step(["mkdir", "-p", "/etc/chrony/conf.d"])], [Step(["systemctl", "restart", "chrony"])]
    if remote:
        pre, post = same_argv(lambda a_, c_: pre)(a, ctx), same_argv(lambda a_, c_: post)(a, ctx)
    return pre + [block] + post


def _ntp_port(present):
    return Check(T(f"123/udp {'open (chronyd serves time)' if present else 'closed (no clients allowed)'}",
                   f"123/udp {'열림 (chronyd 가 시간 제공)' if present else '닫힘 (허용된 클라이언트 없음)'}"),
                 ["ss", "-Hlun", "sport = :123"], lambda r: (":123" in r.stdout) == present, retries=3)


register(Action(
    id="time.allow_add", area="services", title=T("Serve time to a network (chrony allow)", "네트워크에 시간 제공 (chrony allow)"),
    risk="medium", privileged=True, helper=True, commands=["chronyc", "systemctl", "ss"],
    summary=T("Adds 'allow NETWORK' to /etc/chrony/conf.d/lac.conf and restarts chrony: chronyd then answers NTP clients of "
              "that network on 123/udp (the firewall must allow 123/udp too).",
              "/etc/chrony/conf.d/lac.conf 에 'allow 네트워크' 를 쓰고 chrony 를 재시작합니다. chronyd 가 123/udp 로 그 네트워크의 "
              "NTP 클라이언트에 응답합니다 (방화벽에서도 123/udp 허용 필요)."),
    params=[Param("network", required=True, validate=_net)],
    plan=lambda a, ctx: _allow_steps(ctx, a, False), remote=lambda a, ctx: _allow_steps(ctx, a, True),
    cli=lambda a: [f"echo 'allow {a['network']}' | sudo tee -a {CONFD}", "sudo systemctl restart chrony", "ss -lun 'sport = :123'"],
    verify=lambda a, ctx: [_ntp_port(True)],
))

register(Action(
    id="time.allow_remove", area="services", title=T("Stop serving time to a network", "네트워크 시간 제공 중지"), risk="medium",
    privileged=True, helper=True, commands=["systemctl"],
    summary=T("Removes the LAC 'allow NETWORK' line and restarts chrony.", "LAC 가 추가한 'allow 네트워크' 줄을 지우고 chrony 를 재시작합니다."),
    params=[Param("network", required=True, validate=_net)],
    plan=lambda a, ctx: _allow_steps(ctx, a, False, True), remote=lambda a, ctx: _allow_steps(ctx, a, True, True),
    verify=lambda a, ctx: [],
))


def _can_ntp(ctx):
    """timedatectl set-ntp only controls services listed in ntp-units.d; Ubuntu 22.04's chrony is not (CanNTP=no)."""
    if ctx.executor.run(["timedatectl", "show", "-p", "CanNTP", "--value"]).stdout.strip() != "yes":
        raise V.ValidationError("enabled", "timedatectl reports CanNTP=no (e.g. chrony on Ubuntu 22.04): start/stop the chrony "
                                           "service instead (Services: systemctl start|stop chrony)")
    return []


def _ntp_plan(a, ctx):
    return [Step(["timedatectl", "set-ntp", "true" if a["enabled"] else "false"])]


register(Action(
    id="time.set_ntp", area="services", title=T("Automatic time sync on/off", "자동 시간 동기화 켜기/끄기"), risk="low", privileged=True,
    helper=True, commands=["timedatectl"],
    summary=T("timedatectl set-ntp starts/stops the installed NTP service (systemd-timesyncd or chrony).",
              "timedatectl set-ntp 로 설치된 NTP 서비스(systemd-timesyncd 또는 chrony)를 켜거나 끕니다."),
    params=[Param("enabled", kind="bool", default=True)],
    guards=lambda a, ctx: _can_ntp(ctx),
    plan=_ntp_plan, remote=same_argv(_ntp_plan),
    verify=lambda a, ctx: [Check(T(f"timedatectl show: NTP={'yes' if a['enabled'] else 'no'}", f"timedatectl show: NTP={'yes' if a['enabled'] else 'no'}"),
                                 ["timedatectl", "show", "-p", "NTP", "--value"], lambda r: r.stdout.strip() == ("yes" if a["enabled"] else "no"), retries=3)],
))
