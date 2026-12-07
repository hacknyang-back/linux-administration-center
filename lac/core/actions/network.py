"""NetworkManager (nmcli) actions. Ubuntu 22.04 Desktop: netplan renders to NetworkManager,
so nmcli is the right tool; changes persist in /etc/NetworkManager/system-connections.

Every modify computes a rollback (old values) BEFORE the change; the runner arms a timer
that restores them unless the user confirms within N seconds (netplan try principle)."""
from __future__ import annotations

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register

MTU_PROP = {"802-3-ethernet": "802-3-ethernet.mtu", "802-11-wireless": "802-11-wireless.mtu"}


def connections(ex) -> list[dict]:
    r = ex.run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE,ACTIVE", "connection", "show"])
    out = []
    for line in r.stdout.splitlines():
        parts = _split_t(line)
        if len(parts) >= 5:
            out.append({"name": parts[0], "uuid": parts[1], "type": parts[2], "device": parts[3], "active": parts[4] == "yes"})
    return out


def _split_t(line: str) -> list[str]:
    """Split nmcli -t output (':' separated, '\\:' escaped)."""
    parts, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += ch
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def conn_props(ex, conn: str, props: list[str]) -> dict:
    r = ex.run(["nmcli", "-g", ",".join(props), "connection", "show", conn])
    vals = r.stdout.split("\n")
    return {p: (vals[i].replace("\\:", ":") if i < len(vals) else "") for i, p in enumerate(props)}


def default_route_devices(ex) -> set[str]:
    import json
    r = ex.run(["ip", "-j", "route", "show", "default"])
    try:
        return {x.get("dev") for x in json.loads(r.stdout or "[]")}
    except ValueError:
        return set()


def _conn(v, ctx):
    v = V.conn_name(v)
    for c in connections(ctx.executor):
        if v in (c["name"], c["uuid"]):
            return c["uuid"]
    raise V.ValidationError("connection", f"connection '{v}' not found")


def _conn_info(ctx, uuid) -> dict:
    for c in connections(ctx.executor):
        if c["uuid"] == uuid:
            return c
    return {}


def _mgmt_guard(ctx, uuid, what: dict) -> list[Guard]:
    c = _conn_info(ctx, uuid)
    devs = default_route_devices(ctx.executor)
    if c.get("device") and c["device"] in devs:
        return [Guard("retype", T(f"'{c['name']}' carries the DEFAULT ROUTE ({c['device']}). {what['en']} "
                                  "This can disconnect this machine; the change is rolled back automatically unless you confirm.",
                                  f"'{c['name']}' 는 기본 경로({c['device']})를 담당합니다. {what['ko']} "
                                  "이 컴퓨터의 연결이 끊길 수 있으며, 확인하지 않으면 자동으로 롤백됩니다."),
                      retype=c["name"])]
    return [Guard("confirm", T(f"{what['en']} ({c.get('name', uuid)})", f"{what['ko']} ({c.get('name', uuid)})"))]


def _cidrs(v, ctx):
    return [V.cidr(x, "addresses") for x in v]


def _ips(v, ctx):
    return [V.ip(x, "dns") for x in v]


def _modify_argv(a, ctx) -> list[str]:
    info = _conn_info(ctx, a["connection"])
    argv = ["nmcli", "connection", "modify", a["connection"]]
    if a["method"]:
        argv += ["ipv4.method", a["method"]]
        if a["method"] in ("auto", "disabled") and not a["addresses"]:
            argv += ["ipv4.addresses", "", "ipv4.gateway", ""]
    if a["addresses"] is not None:
        argv += ["ipv4.addresses", ",".join(a["addresses"])]
    if a["gateway"] is not None:
        argv += ["ipv4.gateway", a["gateway"]]
    if a["dns"] is not None:
        argv += ["ipv4.dns", ",".join(a["dns"])]
    if a["mtu"] is not None:
        prop = MTU_PROP.get(info.get("type", ""))
        if not prop:
            raise V.ValidationError("mtu", f"MTU is not configurable for connection type {info.get('type')}")
        argv += [prop, str(a["mtu"]) if a["mtu"] else "auto"]
    if a["autoconnect"] is not None:
        argv += ["connection.autoconnect", "yes" if a["autoconnect"] else "no"]
    return argv


def _modify_plan(a, ctx):
    argv = _modify_argv(a, ctx)
    if len(argv) == 4:
        return []
    steps = [Step(argv, note=T("Save the profile (persistent)", "프로필 저장 (영구)"))]
    if a["apply"]:
        steps.append(Step(["nmcli", "connection", "up", a["connection"]], timeout=60,
                          note=T("Re-activate so the new settings take effect", "새 설정을 적용하기 위해 다시 활성화")))
    return steps


def _gw(v, ctx):
    return "" if str(v).strip() in ("", "none") else V.ip(v, "gateway")


def _modify_verify(a, ctx):
    checks = []
    uuid = a["connection"]
    props = ["ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns"]

    def expect_props(r):
        vals = dict(zip(props, r.stdout.split("\n")))
        ok = True
        if a["method"]:
            ok &= vals.get("ipv4.method") == a["method"]
        if a["addresses"] is not None:
            ok &= sorted(x.strip() for x in vals.get("ipv4.addresses", "").split(",") if x.strip()) == sorted(a["addresses"])
        if a["gateway"] is not None:
            ok &= vals.get("ipv4.gateway", "") == a["gateway"]
        if a["dns"] is not None:
            ok &= sorted(x.strip() for x in vals.get("ipv4.dns", "").split(",") if x.strip()) == sorted(a["dns"])
        return ok
    checks.append(Check(T("Saved profile values (nmcli)", "저장된 프로필 값 (nmcli)"),
                        ["nmcli", "-g", ",".join(props), "connection", "show", uuid], expect_props))
    info = _conn_info(ctx, uuid)
    if a["apply"] and info.get("device") and a["addresses"]:
        dev = info["device"]
        for addr in a["addresses"]:
            checks.append(Check(T(f"Kernel has {addr} on {dev} (ip addr)", f"커널에 {addr} 적용됨 ({dev}, ip addr)"),
                                ["ip", "-4", "-o", "addr", "show", "dev", dev], (lambda x: lambda r: x in r.stdout)(addr), retries=6))
    if a["mtu"] is not None and info.get("type") in MTU_PROP:
        checks.append(Check(T(f"MTU property = {a['mtu'] or 'auto'}", f"MTU 속성 = {a['mtu'] or 'auto'}"),
                            ["nmcli", "-g", MTU_PROP[info["type"]], "connection", "show", uuid],
                            lambda r: r.stdout.strip() in ((str(a["mtu"]),) if a["mtu"] else ("auto", "0"))))
    return checks


def _modify_rollback(a, ctx):
    info = _conn_info(ctx, a["connection"])
    props = ["ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns", "connection.autoconnect"]
    mtu_prop = MTU_PROP.get(info.get("type", ""))
    if mtu_prop:
        props.append(mtu_prop)
    old = conn_props(ctx.executor, a["connection"], props)
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
    mtu = old.get(mtu_prop, "") if mtu_prop else None
    return ("network.modify", {
        "connection": a["connection"], "method": old["ipv4.method"] or None,
        "addresses": split(old["ipv4.addresses"]), "gateway": old["ipv4.gateway"],
        "dns": split(old["ipv4.dns"]), "autoconnect": old["connection.autoconnect"] == "yes",
        "mtu": (int(mtu) if mtu and mtu.isdigit() else 0) if mtu_prop else None,
        "apply": bool(info.get("active")),
    })


register(Action(
    id="network.modify", area="network", title=T("Change IPv4 settings", "IPv4 설정 변경"), risk="high", privileged=True,
    commands=["nmcli", "ip"],
    summary=T("nmcli connection modify saves the profile; nmcli connection up applies it. "
              "Auto-rollback restores the previous values unless confirmed.",
              "nmcli connection modify 로 프로필을 저장하고 nmcli connection up 으로 적용합니다. "
              "확인하지 않으면 이전 값으로 자동 롤백됩니다."),
    params=[Param("connection", required=True, validate=_conn),
            Param("method", kind="choice", choices=["auto", "manual", "disabled", "link-local"]),
            Param("addresses", kind="list", validate=_cidrs),
            Param("gateway", validate=_gw),
            Param("dns", kind="list", validate=_ips),
            Param("mtu", kind="int", validate=lambda v, c: 0 if int(v) == 0 else V.int_range(v, 576, 9000, "mtu")),
            Param("autoconnect", kind="bool"),
            Param("apply", kind="bool", default=True)],
    plan=_modify_plan, verify=_modify_verify, rollback=_modify_rollback,
    guards=lambda a, ctx: _mgmt_guard(ctx, a["connection"], T("Changing IP settings.", "IP 설정을 변경합니다."))
    + ([Guard("deny", T("Manual method needs at least one address.", "manual 방식에는 주소가 하나 이상 필요합니다."))]
       if a["method"] == "manual" and a["addresses"] == [] else []),
    precheck=lambda a, ctx: None if _modify_plan(a, ctx) else T("Nothing to change.", "변경할 내용이 없습니다."),
))


for _verb, _title in (("up", T("Activate connection", "연결 활성화")), ("down", T("Deactivate connection", "연결 비활성화"))):
    register(Action(
        id=f"network.{_verb}", area="network", title=_title, risk="high", privileged=True, commands=["nmcli"],
        summary=T(f"nmcli connection {_verb} NAME", f"nmcli connection {_verb} 이름"),
        params=[Param("connection", required=True, validate=_conn)],
        plan=(lambda verb: lambda a, ctx: [Step(["nmcli", "connection", verb, a["connection"]], timeout=60)])(_verb),
        verify=(lambda verb: lambda a, ctx: [Check(T("Active state", "활성 상태"),
                                                   ["nmcli", "-g", "GENERAL.STATE", "connection", "show", a["connection"]],
                                                   (lambda r: "activated" in r.stdout) if verb == "up" else (lambda r: "activated" not in r.stdout),
                                                   retries=6)])(_verb),
        guards=(lambda verb: lambda a, ctx: _mgmt_guard(ctx, a["connection"], T(f"Connection goes {verb}.", f"연결을 {verb} 합니다.")))(_verb),
        rollback=(lambda verb: lambda a, ctx: (f"network.{'up' if verb == 'down' else 'down'}", {"connection": a["connection"]})
                  if (_conn_info(ctx, a["connection"]).get("active") == (verb == "down")) else None)(_verb),
    ))


def _new_conn(v, ctx):
    v = V.conn_name(v)
    if any(c["name"] == v for c in connections(ctx.executor)):
        raise V.ValidationError("name", "a connection with this name exists")
    return v


def _add_plan(a, ctx):
    argv = ["nmcli", "connection", "add", "type", a["type"], "ifname", a["ifname"], "con-name", a["name"],
            "ipv4.method", a["method"], "connection.autoconnect", "yes" if a["autoconnect"] else "no"]
    if a["addresses"]:
        argv += ["ipv4.addresses", ",".join(a["addresses"])]
    if a["gateway"]:
        argv += ["ipv4.gateway", a["gateway"]]
    if a["dns"]:
        argv += ["ipv4.dns", ",".join(a["dns"])]
    if a["type"] == "dummy":
        argv += ["ipv6.method", "disabled"]
    return [Step(argv)]


register(Action(
    id="network.add", area="network", title=T("Add connection profile", "연결 프로필 추가"), risk="medium", privileged=True,
    commands=["nmcli"],
    summary=T("nmcli connection add creates a profile (dummy interfaces are safe for practice).",
              "nmcli connection add 로 프로필을 만듭니다 (dummy 인터페이스는 연습용으로 안전)."),
    params=[Param("name", required=True, validate=_new_conn),
            Param("type", kind="choice", choices=["dummy", "ethernet"], default="dummy"),
            Param("ifname", required=True, validate=lambda v, c: V.iface(v)),
            Param("method", kind="choice", choices=["auto", "manual", "disabled"], default="manual"),
            Param("addresses", kind="list", default=[], validate=_cidrs),
            Param("gateway", validate=_gw), Param("dns", kind="list", default=[], validate=_ips),
            Param("autoconnect", kind="bool", default=False)],
    plan=_add_plan,
    verify=lambda a, ctx: [Check(T("Profile exists", "프로필 존재"), ["nmcli", "-g", "connection.id,ipv4.method,ipv4.addresses", "connection", "show", a["name"]],
                                 lambda r: r.returncode == 0 and a["name"] in r.stdout)],
    guards=lambda a, ctx: [Guard("confirm", T(f"Gateway/DNS on an extra profile for {a['ifname']} can change routing when activated.",
                                              f"{a['ifname']} 용 추가 프로필의 게이트웨이/DNS 는 활성화 시 라우팅을 바꿀 수 있습니다."))]
    if a["type"] == "ethernet" and (a["gateway"] or a["autoconnect"]) else [],
))


def _del_guards(a, ctx):
    c = _conn_info(ctx, a["connection"])
    if c.get("device") and c["device"] in default_route_devices(ctx.executor):
        return [Guard("deny", T("This profile carries the default route; deleting it would disconnect the machine.",
                                "이 프로필은 기본 경로를 담당하므로 삭제하면 연결이 끊깁니다."))]
    return [Guard("confirm", T(f"Delete connection profile '{c.get('name')}'.", f"연결 프로필 '{c.get('name')}' 삭제."))]


register(Action(
    id="network.delete", area="network", title=T("Delete connection profile", "연결 프로필 삭제"), risk="high", privileged=True,
    commands=["nmcli"], summary=T("nmcli connection delete NAME", "nmcli connection delete 이름"),
    params=[Param("connection", required=True, validate=_conn)],
    plan=lambda a, ctx: [Step(["nmcli", "connection", "delete", a["connection"]])],
    verify=lambda a, ctx: [Check(T("Profile gone", "프로필 삭제 확인"), ["nmcli", "connection", "show", a["connection"]], lambda r: r.returncode != 0)],
    guards=_del_guards,
))

register(Action(
    id="network.read_netplan", area="network", title=T("Read netplan files", "netplan 파일 읽기"), risk="read",
    privileged=True, readonly=True, commands=["cat", "netplan"],
    summary=T("/etc/netplan/*.yaml is root-only (0600) on 22.04.", "22.04 의 /etc/netplan/*.yaml 은 root 전용(0600)입니다."),
    params=[],
    plan=lambda a, ctx: [Step(["find", "/etc/netplan", "-maxdepth", "1", "-name", "*.yaml",
                               "-exec", "head", "-v", "-c", "20000", "--", "{}", "+"])],
))
