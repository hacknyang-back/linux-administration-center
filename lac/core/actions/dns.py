"""BIND9 authoritative DNS: zones and resource records (named.conf(5), named-checkconf(1), named-checkzone(1), rndc(8), dig(1)).

- Zones are discovered from `named-checkconf -p` (the whole effective configuration) and their records from
  `named-checkzone -D` (the zone as BIND would load it), so zones written by hand appear the same as LAC's.
- LAC zones: `zone "Z" { type master; file "/etc/bind/db.lac.Z"; };` as a managed block in named.conf.local (validated with
  named-checkconf) + a zone file whose SOA/NS header is a managed block (validated with named-checkzone), then rndc reconfig.
- Records (in any primary zone with a file): one managed block per record (`; BEGIN LAC rr …`, zone files comment with ';'),
  validated with named-checkzone; the SOA serial is increased by one (ansible.builtin.replace remotely) and the zone is
  reloaded with `rndc reload Z`. Verification asks the server itself: `dig @127.0.0.1 NAME TYPE`.
"""
from __future__ import annotations

import ipaddress
import os
import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import ansible_step, same_argv

LOCAL_CONF = "/etc/bind/named.conf.local"
ZONE_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
LABEL_RE = re.compile(r"^(@|\*|[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_]([A-Za-z0-9_-]{0,62}))*)$")
HOST_RE = re.compile(r"^([A-Za-z0-9_]([A-Za-z0-9_-]{0,62})\.)*[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})\.?$")
SOA_SERIAL = r"(\bSOA\s+\S+\s+\S+\s*\(?\s*)"
TYPES = ["A", "AAAA", "CNAME", "MX", "TXT", "PTR", "NS"]
BUILTIN = {"/etc/bind/db.local", "/etc/bind/db.127", "/etc/bind/db.0", "/etc/bind/db.255", "/etc/bind/db.empty"}


# ------------------------------------------------------------------ parsing
def parse_zones(conf: str) -> list[dict]:
    """named-checkconf -p: zone "x" [IN] { type primary; file "/etc/bind/db.x"; … };"""
    out = []
    for m in re.finditer(r'^\s*zone\s+"([^"]+)"(?:\s+\w+)?\s*\{(.*?)^\s*\};', conf, re.S | re.M):
        body = m.group(2)
        typ = re.search(r"\btype\s+(\w+);", body)
        f = re.search(r'\bfile\s+"([^"]+)";', body)
        out.append({"zone": m.group(1).rstrip(".") or ".", "type": typ.group(1) if typ else "", "file": f.group(1) if f else None})
    return out


def parse_dump(text: str) -> list[dict]:
    """named-checkzone -D -o -: 'name. TTL IN TYPE rdata' (canonical, one record per line)."""
    out = []
    for ln in text.splitlines():
        p = ln.split(None, 4)
        if len(p) == 5 and p[2] == "IN" and p[1].isdigit():
            out.append({"name": p[0], "ttl": int(p[1]), "type": p[3], "value": p[4]})
    return out


def parse_dig(text: str) -> dict:
    st = re.search(r"status: (\w+)", text)
    ans = [ln for ln in text.splitlines() if ln and not ln.startswith(";")]
    return {"status": st.group(1) if st else None, "answer": ans}


def primary(t: str) -> bool:
    return t in ("master", "primary")


def zone_file(z: str) -> str:
    return f"/etc/bind/db.lac.{z}"


def fqdn(name: str, zone: str) -> str:
    return zone + "." if name == "@" else (name if name.endswith(".") else f"{name}.{zone}.")


# ------------------------------------------------------------------ validation
def _zones(ex) -> list[dict]:
    r = ex.run(["named-checkconf", "-p"])
    return parse_zones(r.stdout) if r.returncode == 0 else []


def _new_zone(v, ctx):
    v = (v or "").strip().lower().rstrip(".")
    if not ZONE_RE.fullmatch(v):
        raise V.ValidationError("zone", "a domain name such as lac-test.lan or 111.168.192.in-addr.arpa")
    if not ctx.executor.which("named-checkconf"):
        raise V.ValidationError("zone", "BIND9 is not installed (named-checkconf missing)")
    if any(z["zone"] == v for z in _zones(ctx.executor)):
        raise V.ValidationError("zone", f"zone {v} already exists in named.conf")
    return v


def _existing_zone(v, ctx):
    v = (v or "").strip().lower().rstrip(".")
    z = next((z for z in _zones(ctx.executor) if z["zone"] == v), None)
    if not z or not primary(z["type"]) or not z["file"]:
        raise V.ValidationError("zone", f"{v} is not a primary zone with a zone file on this server")
    return v


def _lac_zone(v, ctx):
    v = _existing_zone(v, ctx)
    if next(z for z in _zones(ctx.executor) if z["zone"] == v)["file"] != zone_file(v):
        raise V.ValidationError("zone", f"{v} was not created by LAC; remove it in named.conf by hand")
    return v


def _label(v, ctx):
    if not LABEL_RE.fullmatch(v or ""):
        raise V.ValidationError("name", "@, * or a host label such as www")
    return v


def _ns(v, ctx):
    if not HOST_RE.fullmatch(v or ""):
        raise V.ValidationError("ns", "name server host, e.g. ns (inside the zone) or ns1.example.com.")
    return v


def _ip4(v, ctx):
    if not v:
        return ""
    try:
        return str(ipaddress.IPv4Address(v))
    except ValueError:
        raise V.ValidationError("ns_ip", "IPv4 address")


def rdata(t: str, v: str) -> str:
    """Validated record data as it is written to the zone file."""
    v = (v or "").strip()
    try:
        if t == "A":
            return str(ipaddress.IPv4Address(v))
        if t == "AAAA":
            return str(ipaddress.IPv6Address(v))
    except ValueError:
        raise V.ValidationError("value", f"{t} needs an IP{'v4' if t == 'A' else 'v6'} address")
    if t == "MX":
        m = re.fullmatch(r"(\d{1,5})\s+(\S+)", v)
        if not m or not HOST_RE.fullmatch(m.group(2)):
            raise V.ValidationError("value", "MX: 'preference host', e.g. 10 mail")
        return f"{m.group(1)} {m.group(2)}"
    if t == "TXT":
        if not re.fullmatch(r'[ -~]{1,255}', v) or '"' in v or "\\" in v:
            raise V.ValidationError("value", "TXT: printable ASCII, no quotes or backslashes, max 255")
        return f'"{v}"'
    if not HOST_RE.fullmatch(v):
        raise V.ValidationError("value", f"{t}: a host name (relative to the zone, or absolute ending with '.')")
    return v


def _rr_id(a) -> str:
    return f"rr {a['name']} {a['type']} {rdata(a['type'], a['value'])}"


def _rr_line(a) -> str:
    return f"{a['name']}\t{a['ttl'] or ''}\tIN\t{a['type']}\t{rdata(a['type'], a['value'])}".replace("\t\tIN", "\tIN")


# ------------------------------------------------------------------ serial bump
def _serial(ex, path) -> int:
    m = re.search(SOA_SERIAL + r"(\d+)", ex.read_text(path), re.S)
    if not m:
        raise V.ValidationError("zone", f"no SOA serial found in {path}")
    return int(m.group(2))


def bump_local(ex, path: str, old: int, zone: str) -> str:
    """Serial +1, written only if the whole candidate file passes named-checkzone (a broken file is never half-changed)."""
    text = open(path).read()
    new, n = re.subn(SOA_SERIAL + str(old) + r"\b", lambda m: m.group(1) + str(old + 1), text, count=1, flags=re.S)
    if not n:
        raise RuntimeError(f"SOA serial {old} not found in {path} (changed meanwhile?)")
    st = os.stat(path)
    tmp = path + ".lac-new"
    with open(tmp, "w") as f:
        f.write(new)
    os.chmod(tmp, st.st_mode & 0o7777)
    os.chown(tmp, st.st_uid, st.st_gid)
    r = ex.run(["named-checkzone", zone, tmp])
    if r.returncode != 0:
        os.unlink(tmp)
        raise RuntimeError(f"named-checkzone failed, file not changed:\n{(r.stdout + r.stderr).strip()}")
    os.replace(tmp, path)
    return f"{path}: SOA serial {old} -> {old + 1}"


def _bump(ctx, path, zone, remote):
    old = _serial(ctx.executor, path)
    if remote:
        return ansible_step(ctx, "ansible.builtin.replace",
                            {"path": path, "regexp": SOA_SERIAL + str(old) + r"\b", "replace": r"\g<1>" + str(old + 1),
                             "validate": f"named-checkzone {zone} %s"}, become=True)
    return Step(api=managed.root_api(lambda: bump_local(ctx.executor, path, old, zone)),
                api_label=f"SOA serial {old} -> {old + 1} in {path}, validated with named-checkzone {zone}")


def _file_of(ctx, zone) -> str:
    return next(z["file"] for z in _zones(ctx.executor) if z["zone"] == zone)


def _dig_check(a, present: bool):
    want = rdata(a["type"], a["value"]).strip('"').rstrip(".").lower()

    def ok(r):
        vals = [x.strip('"').rstrip(".").lower() for x in r.stdout.split("\n") if x.strip()]
        hit = any(x == want or x.endswith(" " + want) or x == f"{want}.{a['zone']}" or x.endswith(f" {want}.{a['zone']}") for x in vals)
        return hit == present
    return Check(T(f"dig @127.0.0.1 {fqdn(a['name'], a['zone'])} {a['type']} {'answers' if present else 'no longer answers'} {want}",
                   f"dig @127.0.0.1 {fqdn(a['name'], a['zone'])} {a['type']} 응답에 {want} {'있음' if present else '없음'}"),
                 ["dig", "@127.0.0.1", "+short", "+norecurse", fqdn(a["name"], a["zone"]), a["type"]], ok, retries=3)


# ------------------------------------------------------------------ zones
def _header(a) -> str:
    z, ns = a["zone"], a["ns"].rstrip(".")
    nsf = ns if "." in ns else f"{ns}.{z}"
    lines = ["$TTL 3600", f"@\tIN\tSOA\t{nsf}. hostmaster.{z}. ( 1 3600 900 604800 300 )", f"@\tIN\tNS\t{nsf}."]
    if a["ns_ip"] and (nsf == z or nsf.endswith("." + z)):
        lines.append(f"{nsf}.\tIN\tA\t{a['ns_ip']}")
    return "\n".join(lines)


def _zone_conf(a) -> str:
    return f'zone "{a["zone"]}" {{ type master; file "{zone_file(a["zone"])}"; }};'


def _zone_steps(ctx, a, remote, remove=False):
    w = managed.remote_step if remote else managed.step
    f = zone_file(a["zone"])
    if remove:
        steps = [w(ctx, LOCAL_CONF, f"dns zone {a['zone']}", None, ["named-checkconf", "%s"])]
        tail = [Step(["rndc", "reconfig"]), Step(["rm", "-f", "--", f])]
    else:
        steps = [w(ctx, f, "zone header", _header(a), ["named-checkzone", a["zone"], "%s"], c=";"),
                 w(ctx, LOCAL_CONF, f"dns zone {a['zone']}", _zone_conf(a), ["named-checkconf", "%s"])]
        tail = [Step(["rndc", "reconfig"])]
    return steps + (same_argv(lambda a_, c_: tail)(a, ctx) if remote else tail)


register(Action(
    id="dns.zone_add", area="services", title=T("Add DNS zone (BIND9)", "DNS 영역 추가 (BIND9)"), risk="medium", privileged=True,
    helper=True, commands=["named-checkzone", "named-checkconf", "rndc", "dig"],
    summary=T("Creates /etc/bind/db.lac.ZONE (SOA + NS, checked with named-checkzone), declares the zone in named.conf.local "
              "(checked with named-checkconf) and runs rndc reconfig. The server then answers for the zone.",
              "/etc/bind/db.lac.영역 파일(SOA + NS, named-checkzone 검사)을 만들고 named.conf.local 에 영역을 선언(named-checkconf 검사)한 뒤 "
              "rndc reconfig 를 실행합니다. 그 뒤 서버가 이 영역에 응답합니다."),
    params=[Param("zone", required=True, validate=_new_zone),
            Param("ns", default="ns", validate=_ns),
            Param("ns_ip", default="", validate=_ip4)],
    plan=lambda a, ctx: _zone_steps(ctx, a, False), remote=lambda a, ctx: _zone_steps(ctx, a, True),
    cli=lambda a: [f"sudoedit {zone_file(a['zone'])}", f"named-checkzone {a['zone']} {zone_file(a['zone'])}",
                   f"sudoedit {LOCAL_CONF}   # {_zone_conf(a)}", "sudo named-checkconf", "sudo rndc reconfig"],
    verify=lambda a, ctx: [Check(T(f"dig @127.0.0.1 {a['zone']} SOA answers (aa)", f"dig @127.0.0.1 {a['zone']} SOA 권한 응답"),
                                 ["dig", "@127.0.0.1", "+norecurse", a["zone"], "SOA"],
                                 lambda r: "status: NOERROR" in r.stdout and " aa" in r.stdout and "SOA" in r.stdout, retries=3)],
))

register(Action(
    id="dns.zone_remove", area="services", title=T("Remove DNS zone", "DNS 영역 삭제"), risk="high", privileged=True, helper=True,
    commands=["named-checkconf", "rndc", "dig"],
    summary=T("Removes a LAC zone from named.conf.local, runs rndc reconfig and deletes its zone file (all its records).",
              "LAC 가 만든 영역을 named.conf.local 에서 지우고 rndc reconfig 후 영역 파일(모든 레코드)을 삭제합니다."),
    params=[Param("zone", required=True, validate=_lac_zone)],
    guards=lambda a, ctx: [Guard("retype", T("All records of this zone are deleted.", "이 영역의 모든 레코드가 삭제됩니다."), retype=a["zone"])],
    plan=lambda a, ctx: _zone_steps(ctx, a, False, True), remote=lambda a, ctx: _zone_steps(ctx, a, True, True),
    verify=lambda a, ctx: [Check(T(f"the server no longer answers for {a['zone']}", f"서버가 {a['zone']} 에 더 이상 권한 응답하지 않음"),
                                 ["dig", "@127.0.0.1", "+norecurse", a["zone"], "SOA"],
                                 lambda r: not ("status: NOERROR" in r.stdout and " aa" in r.stdout), retries=3)],
))


# ------------------------------------------------------------------ records
def _rr_steps(ctx, a, remote, remove=False):
    f = _file_of(ctx, a["zone"])
    w = managed.remote_step if remote else managed.step
    block = w(ctx, f, _rr_id(a), None if remove else _rr_line(a), ["named-checkzone", a["zone"], "%s"], c=";")
    reload = [Step(["rndc", "reload", a["zone"]])]
    return [_bump(ctx, f, a["zone"], remote), block] + (same_argv(lambda a_, c_: reload)(a, ctx) if remote else reload)


RR_PARAMS = [Param("zone", required=True, validate=_existing_zone), Param("name", required=True, validate=_label),
             Param("type", kind="choice", choices=TYPES, default="A"), Param("value", required=True)]


def _rr_guards(a, ctx):
    rdata(a["type"], a["value"])        # raises ValidationError → invalid
    return []


register(Action(
    id="dns.record_add", area="services", title=T("Add DNS record", "DNS 레코드 추가"), risk="medium", privileged=True, helper=True,
    commands=["named-checkzone", "rndc", "dig"],
    summary=T("Adds 'NAME TTL IN TYPE VALUE' to the zone file (checked with named-checkzone), increases the SOA serial and "
              "runs rndc reload ZONE; verified by asking the server with dig.",
              "영역 파일에 '이름 TTL IN 형식 값' 을 추가하고(named-checkzone 검사) SOA serial 을 올린 뒤 rndc reload 영역 을 실행합니다. "
              "dig 로 서버에 직접 질의해 확인합니다."),
    params=RR_PARAMS + [Param("ttl", kind="int", default=0)],
    guards=_rr_guards,
    plan=lambda a, ctx: _rr_steps(ctx, a, False), remote=lambda a, ctx: _rr_steps(ctx, a, True),
    cli=lambda a: [f"sudoedit {zone_file(a['zone'])}   # {_rr_line(a)} ; serial +1", f"named-checkzone {a['zone']} {zone_file(a['zone'])}",
                   f"sudo rndc reload {a['zone']}", f"dig @127.0.0.1 {fqdn(a['name'], a['zone'])} {a['type']}"],
    verify=lambda a, ctx: [_dig_check(a, True)],
))

register(Action(
    id="dns.record_remove", area="services", title=T("Remove DNS record", "DNS 레코드 삭제"), risk="medium", privileged=True,
    helper=True, commands=["named-checkzone", "rndc", "dig"],
    summary=T("Removes a LAC-added record from the zone file, increases the SOA serial and reloads the zone.",
              "LAC 가 추가한 레코드를 영역 파일에서 지우고 SOA serial 을 올린 뒤 영역을 다시 읽습니다."),
    params=RR_PARAMS + [Param("ttl", kind="int", default=0)],
    guards=lambda a, ctx: _rr_guards(a, ctx) + [Guard("confirm", T("Clients will no longer resolve this record.", "클라이언트가 이 레코드를 더 이상 조회하지 못합니다."))],
    plan=lambda a, ctx: _rr_steps(ctx, a, False, True), remote=lambda a, ctx: _rr_steps(ctx, a, True, True),
    verify=lambda a, ctx: [_dig_check(a, False)],
))
