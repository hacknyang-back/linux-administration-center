"""ISC DHCP server (dhcpd.conf(5), dhcpd(8), dhcpd.leases(5)).

- Read: /etc/dhcp/dhcpd.conf (subnets, ranges, options, host reservations), INTERFACESv4 in /etc/default/isc-dhcp-server,
  the lease database /var/lib/dhcp/dhcpd.leases (the latest entry per address wins) and `dhcpd -t` for syntax.
- LAC subnet = one managed block per interface; the subnet is taken from that interface's IPv4 address, so a declaration
  never refers to a network the server is not on. INTERFACESv4 is a managed block listing the interfaces of the LAC
  subnets. Every dhcpd.conf change is validated with `dhcpd -t -4 -cf <candidate>` before it replaces the file, then the
  service is restarted. Serving DHCP on the interface that carries the default route needs the interface name retyped:
  another DHCP server (e.g. VMware NAT / the LAN router) usually already answers there.
"""
from __future__ import annotations

import ipaddress
import json
import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv

CONF = "/etc/dhcp/dhcpd.conf"
DEFAULTS = "/etc/default/isc-dhcp-server"
LEASES = "/var/lib/dhcp/dhcpd.leases"
VALIDATE = ["dhcpd", "-t", "-4", "-cf", "%s"]
MAC_RE = re.compile(r"^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,62}$")


# ------------------------------------------------------------------ parsing
def parse_conf(text: str) -> dict:
    text = re.sub(r"#[^\n]*", "", text)
    subnets, hosts = [], []
    for m in re.finditer(r"\bsubnet\s+(\S+)\s+netmask\s+(\S+)\s*\{(.*?)\}", text, re.S):
        body = m.group(3)
        rng = re.search(r"\brange\s+(\S+)\s+(\S+?)\s*;", body)
        opt = lambda k: (re.search(rf"\boption\s+{k}\s+([^;]+);", body) or [None, None])[1]
        net = ipaddress.IPv4Network(f"{m.group(1)}/{m.group(2)}", strict=False)
        subnets.append({"subnet": str(net), "range": [rng.group(1), rng.group(2)] if rng else None,
                        "routers": opt("routers"), "dns": opt("domain-name-servers"),
                        "lease_time": (re.search(r"\bdefault-lease-time\s+(\d+);", body) or [None, None])[1]})
    for m in re.finditer(r"\bhost\s+(\S+)\s*\{(.*?)\}", text, re.S):
        mac = re.search(r"hardware\s+ethernet\s+([0-9a-fA-F:]+)\s*;", m.group(2))
        ip = re.search(r"fixed-address\s+([^;]+);", m.group(2))
        hosts.append({"name": m.group(1), "mac": mac.group(1).lower() if mac else None, "ip": ip.group(1).strip() if ip else None})
    return {"subnets": subnets, "hosts": hosts}


def parse_leases(text: str) -> list[dict]:
    out = {}
    for m in re.finditer(r"lease\s+(\S+)\s*\{(.*?)\}", text, re.S):
        b = m.group(2)
        g = lambda rx: (re.search(rx, b) or [None, None])[1]
        out[m.group(1)] = {"ip": m.group(1), "starts": g(r"starts\s+\d\s+([^;]+);"), "ends": g(r"ends\s+\d\s+([^;]+);"),
                           "state": g(r"\bbinding state\s+(\w+);"), "mac": (g(r"hardware ethernet\s+([0-9a-fA-F:]+);") or "").lower(),
                           "hostname": g(r'client-hostname\s+"([^"]*)";')}
    return list(out.values())


def parse_interfaces(text: str) -> list[str]:
    vals = re.findall(r'^\s*INTERFACESv4="([^"]*)"', text, re.M)
    return vals[-1].split() if vals else []


def iface_net(ex, iface: str) -> ipaddress.IPv4Interface | None:
    r = ex.run(["ip", "-j", "-4", "addr", "show", "dev", iface])
    try:
        info = json.loads(r.stdout or "[]")
        a = info[0]["addr_info"][0]
        return ipaddress.IPv4Interface(f"{a['local']}/{a['prefixlen']}")
    except (ValueError, IndexError, KeyError):
        return None


def default_ifaces(ex) -> set[str]:
    try:
        return {r.get("dev") for r in json.loads(ex.run(["ip", "-j", "route", "show", "default"]).stdout or "[]")}
    except ValueError:
        return set()


def _lac_ifaces(ex) -> list[str]:
    try:
        text = ex.read_text(CONF)
    except OSError:
        return []
    return sorted(k.split()[2] for k in managed.blocks(text) if k.startswith("dhcp subnet "))


# ------------------------------------------------------------------ validation
def _iface(v, ctx):
    if not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,15}", v or ""):
        raise V.ValidationError("interface", "interface name")
    if not ctx.executor.which("dhcpd"):
        raise V.ValidationError("interface", "isc-dhcp-server is not installed (dhcpd missing)")
    if iface_net(ctx.executor, v) is None:
        raise V.ValidationError("interface", f"{v} has no IPv4 address on this server")
    return v


def _ip(field):
    def f(v, ctx):
        if not v:
            return ""
        try:
            return str(ipaddress.IPv4Address(v.strip()))
        except ValueError:
            raise V.ValidationError(field, "IPv4 address")
    return f


def _dns_list(v, ctx):
    items = v if isinstance(v, list) else str(v or "").replace(",", " ").split()
    return [_ip("dns")(x, ctx) for x in items]


def _subnet_guards(a, ctx):
    net = iface_net(ctx.executor, a["interface"])
    for k in ("range_start", "range_end") + (("routers",) if a["routers"] else ()):
        if ipaddress.IPv4Address(a[k]) not in net.network:
            raise V.ValidationError(k, f"{a[k]} is outside {net.network} (the network of {a['interface']})")
    if ipaddress.IPv4Address(a["range_start"]) > ipaddress.IPv4Address(a["range_end"]):
        raise V.ValidationError("range_end", "range end must not be lower than range start")
    if net.ip and ipaddress.IPv4Address(a["range_start"]) <= net.ip <= ipaddress.IPv4Address(a["range_end"]):
        raise V.ValidationError("range_start", f"the range contains this server's own address {net.ip}")
    if a["interface"] in default_ifaces(ctx.executor):
        return [Guard("retype", T(f"{a['interface']} carries the default route: a DHCP server (VMware NAT, the LAN router) probably already "
                                  "answers there and two servers hand out conflicting addresses.",
                                  f"{a['interface']} 는 기본 경로 인터페이스입니다. 이미 DHCP 서버(VMware NAT, 공유기)가 있을 가능성이 크며 "
                                  "두 서버가 충돌하는 주소를 나눠 줍니다."), retype=a["interface"])]
    return [Guard("confirm", T(f"Clients on {a['interface']} ({net.network}) will get addresses from this server.",
                               f"{a['interface']} ({net.network}) 의 클라이언트가 이 서버에서 주소를 받습니다."))]


def subnet_block(a, net) -> str:
    lines = [f"subnet {net.network.network_address} netmask {net.network.netmask} {{", f"  range {a['range_start']} {a['range_end']};"]
    if a["routers"]:
        lines.append(f"  option routers {a['routers']};")
    if a["dns"]:
        lines.append(f"  option domain-name-servers {', '.join(a['dns'])};")
    lines += [f"  default-lease-time {a['lease_time']};", f"  max-lease-time {a['lease_time'] * 2};", "}"]
    return "\n".join(lines)


def _ifaces_block(ifaces):
    return f'INTERFACESv4="{" ".join(ifaces)}"' if ifaces else None


def _write(ctx, remote, path, mid, block, validate=None) -> list:
    if not remote:
        return [managed.step(ctx, path, mid, block, validate)]
    # dhcpd's AppArmor profile only reads /etc/dhcp/**: validate a staged copy there, not blockinfile's temp file
    return managed.remote_staged(ctx, path, mid, block, validate) if validate else [managed.remote_step(ctx, path, mid, block)]


def _svc(ctx, a, remote, verb):
    st = [Step(["systemctl", verb, "isc-dhcp-server"])]
    return same_argv(lambda a_, c_: st)(a, ctx) if remote else st


def _subnet_steps(ctx, a, remote, remove=False):
    ifaces = set(_lac_ifaces(ctx.executor))
    ifaces = ifaces - {a["interface"]} if remove else ifaces | {a["interface"]}
    block = None if remove else subnet_block(a, iface_net(ctx.executor, a["interface"]))
    steps = (_write(ctx, remote, CONF, f"dhcp subnet {a['interface']}", block, VALIDATE)
             + _write(ctx, remote, DEFAULTS, "dhcp interfaces", _ifaces_block(sorted(ifaces))))
    return steps + _svc(ctx, a, remote, "restart" if ifaces else "stop")


def _active(want):
    return Check(T(f"isc-dhcp-server is {'active' if want else 'stopped'}", f"isc-dhcp-server {'실행 중' if want else '중지됨'}"),
                 ["systemctl", "is-active", "isc-dhcp-server"], lambda r: (r.stdout.strip() == "active") == want, retries=3)


def _in_conf(text, present):
    return Check(T(f"dhcpd.conf {'contains' if present else 'no longer contains'} {text}", f"dhcpd.conf 에 {text} {'있음' if present else '없음'}"),
                 ["grep", "-c", "--", text, CONF], lambda r: (r.returncode == 0) == present)


register(Action(
    id="dhcp.subnet_set", area="services", title=T("Serve DHCP on an interface", "인터페이스에 DHCP 제공"), risk="high", privileged=True,
    helper=True, commands=["dhcpd", "systemctl"],
    summary=T("Declares the interface's IPv4 network in dhcpd.conf with an address range (checked with dhcpd -t), adds the interface to "
              "INTERFACESv4 and restarts isc-dhcp-server.",
              "인터페이스의 IPv4 네트워크를 주소 범위와 함께 dhcpd.conf 에 선언하고(dhcpd -t 검사) INTERFACESv4 에 추가한 뒤 "
              "isc-dhcp-server 를 재시작합니다."),
    params=[Param("interface", required=True, validate=_iface),
            Param("range_start", required=True, validate=_ip("range_start")), Param("range_end", required=True, validate=_ip("range_end")),
            Param("routers", default="", validate=_ip("routers")), Param("dns", kind="list", default=[], validate=_dns_list),
            Param("lease_time", kind="int", default=600)],
    guards=_subnet_guards,
    plan=lambda a, ctx: _subnet_steps(ctx, a, False), remote=lambda a, ctx: _subnet_steps(ctx, a, True),
    cli=lambda a: [f"sudoedit {CONF}   # subnet … {{ range {a['range_start']} {a['range_end']}; }}", f"sudo dhcpd -t -4 -cf {CONF}",
                   f"sudoedit {DEFAULTS}   # INTERFACESv4=\"{a['interface']}\"", "sudo systemctl restart isc-dhcp-server"],
    verify=lambda a, ctx: [_in_conf(f"range {a['range_start']} {a['range_end']};", True), _active(True)],
))


def _lac_iface(v, ctx):
    if v not in _lac_ifaces(ctx.executor):
        raise V.ValidationError("interface", f"no LAC DHCP subnet for {v}")
    return v


register(Action(
    id="dhcp.subnet_remove", area="services", title=T("Stop serving DHCP on an interface", "인터페이스 DHCP 제공 중지"), risk="medium",
    privileged=True, helper=True, commands=["dhcpd", "systemctl"],
    summary=T("Removes the LAC subnet of the interface; restarts the service (or stops it when no LAC subnet is left).",
              "그 인터페이스의 LAC 서브넷을 지우고 서비스를 재시작합니다 (LAC 서브넷이 남지 않으면 중지)."),
    params=[Param("interface", required=True, validate=_lac_iface)],
    guards=lambda a, ctx: [Guard("confirm", T("Clients keep their leases until they expire, then get no address from this server.",
                                              "클라이언트는 임대가 끝날 때까지 주소를 유지하고, 그 뒤에는 이 서버에서 주소를 받지 못합니다."))],
    plan=lambda a, ctx: _subnet_steps(ctx, a, False, True), remote=lambda a, ctx: _subnet_steps(ctx, a, True, True),
    verify=lambda a, ctx: [Check(T(f"no LAC subnet for {a['interface']} left", f"{a['interface']} 의 LAC 서브넷 없음"),
                                 ["grep", "-c", "--", f"BEGIN LAC dhcp subnet {a['interface']}", CONF], lambda r: r.returncode != 0)],
))


def _host_name(v, ctx):
    if not HOSTNAME_RE.fullmatch(v or ""):
        raise V.ValidationError("name", "host label: letters, digits, -")
    return v


def _mac(v, ctx):
    if not MAC_RE.fullmatch(v or ""):
        raise V.ValidationError("mac", "MAC address aa:bb:cc:dd:ee:ff")
    return v.lower()


def _host_steps(ctx, a, remote, remove=False):
    block = None if remove else f"host {a['name']} {{\n  hardware ethernet {a['mac']};\n  fixed-address {a['ip']};\n}}"
    return _write(ctx, remote, CONF, f"dhcp host {a['name']}", block, VALIDATE) + _svc(ctx, a, remote, "restart")


register(Action(
    id="dhcp.host_set", area="services", title=T("DHCP reservation (fixed address)", "DHCP 고정 할당"), risk="medium", privileged=True,
    helper=True, commands=["dhcpd", "systemctl"],
    summary=T("host NAME { hardware ethernet MAC; fixed-address IP; } — that client always gets IP (checked with dhcpd -t, service restarted).",
              "host 이름 { hardware ethernet MAC; fixed-address IP; } — 그 클라이언트는 항상 IP 를 받습니다 (dhcpd -t 검사, 서비스 재시작)."),
    params=[Param("name", required=True, validate=_host_name), Param("mac", required=True, validate=_mac),
            Param("ip", required=True, validate=_ip("ip"))],
    plan=lambda a, ctx: _host_steps(ctx, a, False), remote=lambda a, ctx: _host_steps(ctx, a, True),
    cli=lambda a: [f"sudoedit {CONF}   # host {a['name']} {{ hardware ethernet {a['mac']}; fixed-address {a['ip']}; }}", "sudo systemctl restart isc-dhcp-server"],
    verify=lambda a, ctx: [_in_conf(f"fixed-address {a['ip']};", True), _active(True)],
))

register(Action(
    id="dhcp.host_remove", area="services", title=T("Remove DHCP reservation", "DHCP 고정 할당 삭제"), risk="low", privileged=True,
    helper=True, commands=["dhcpd", "systemctl"],
    summary=T("Removes the LAC host reservation and restarts the service.", "LAC 고정 할당을 지우고 서비스를 재시작합니다."),
    params=[Param("name", required=True, validate=_host_name)],
    plan=lambda a, ctx: _host_steps(ctx, a, False, True), remote=lambda a, ctx: _host_steps(ctx, a, True, True),
    verify=lambda a, ctx: [Check(T(f"reservation {a['name']} gone", f"고정 할당 {a['name']} 없음"),
                                 ["grep", "-c", "--", f"BEGIN LAC dhcp host {a['name']}", CONF], lambda r: r.returncode != 0)],
))
