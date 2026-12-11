"""Read models for network, firewall, processes, ports, services, logs, packages, cron, storage."""
from __future__ import annotations

import json
import re

from .. import cronexpr
from ..actions import network as NET
from ..actions import scheduler as CRON
from ..actions import storage as STO


def _json(ex, argv, default):
    r = ex.run(argv)
    try:
        return json.loads(r.stdout) if r.stdout.strip() else default
    except ValueError:
        return default


# ------------------------------------------------------------------ network
def network(ex) -> dict:
    addrs = _json(ex, ["ip", "-j", "addr", "show"], [])
    routes4 = _json(ex, ["ip", "-j", "route", "show"], [])
    routes6 = _json(ex, ["ip", "-j", "-6", "route", "show"], [])
    r = ex.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
    devs = {}
    for line in r.stdout.splitlines():
        p = NET._split_t(line)
        if len(p) >= 4:
            devs[p[0]] = {"type": p[1], "state": p[2], "connection": p[3]}
    ifaces = []
    for a in addrs:
        name = a.get("ifname")
        ifaces.append({
            "name": name, "mac": a.get("address"), "mtu": a.get("mtu"), "state": a.get("operstate"),
            "flags": a.get("flags", []), "link_type": a.get("link_type"),
            "ipv4": [f"{x['local']}/{x['prefixlen']}" for x in a.get("addr_info", []) if x.get("family") == "inet"],
            "ipv6": [f"{x['local']}/{x['prefixlen']}" for x in a.get("addr_info", []) if x.get("family") == "inet6"],
            "dynamic": any(x.get("dynamic") for x in a.get("addr_info", []) if x.get("family") == "inet"),
            "nm": devs.get(name),
        })
    r = ex.run(["resolvectl", "dns"])
    dns = []
    for line in r.stdout.splitlines():
        m = re.match(r"^(Global|Link \d+ \(([^)]+)\)):\s*(.*)$", line)
        if m:
            dns.append({"scope": m.group(2) or "global", "servers": m.group(3).split()})
    try:
        resolv = ex.read_text("/etc/resolv.conf")
    except OSError:
        resolv = ""
    r = ex.run(["ls", "-l", "/etc/netplan"])
    return {"interfaces": ifaces, "routes4": routes4, "routes6": routes6, "connections": NET.connections(ex),
            "default_devices": sorted(NET.default_route_devices(ex)), "dns": dns,
            "resolv_conf": "\n".join(l for l in resolv.splitlines() if l and not l.startswith("#")),
            "netplan_files": r.stdout, "manager": "NetworkManager" if devs else "unknown",
            "nm_running": ex.run(["systemctl", "is-active", "NetworkManager"]).stdout.strip() == "active",
            "hostname": ex.run(["hostname"]).stdout.strip(), "hosts": NET.hosts_entries(ex)}


CONN_PROPS = ["connection.id", "connection.uuid", "connection.type", "connection.interface-name", "connection.autoconnect",
              "ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns", "ipv4.ignore-auto-dns",
              "ipv6.method", "GENERAL.STATE", "IP4.ADDRESS", "IP4.GATEWAY", "IP4.DNS"]


def connection(ex, uuid: str) -> dict:
    r = ex.run(["nmcli", "-t", "connection", "show", uuid])          # default fields: settings + GENERAL + IP4 (runtime); -f all omits IP4
    props = {}
    for line in r.stdout.splitlines():
        k, _, v = line.partition(":")
        props.setdefault(k, v)
        if k.startswith("IP4.ADDRESS") or k.startswith("IP4.DNS"):
            props.setdefault(k.split("[")[0] + "_all", []).append(v)
    ctype = props.get("connection.type", "")
    mtu_prop = NET.MTU_PROP.get(ctype)
    return {"uuid": uuid, "id": props.get("connection.id"), "type": ctype,
            "interface": props.get("connection.interface-name"), "autoconnect": props.get("connection.autoconnect") == "yes",
            "method": props.get("ipv4.method"), "addresses": [x for x in props.get("ipv4.addresses", "").split(",") if x.strip()],
            "gateway": props.get("ipv4.gateway", "").replace("--", ""), "dns": [x for x in props.get("ipv4.dns", "").split(",") if x.strip()],
            "mtu": props.get(mtu_prop, "") if mtu_prop else None, "mtu_supported": bool(mtu_prop),
            "state": props.get("GENERAL.STATE", ""), "runtime_addresses": props.get("IP4.ADDRESS_all", []),
            "runtime_gateway": props.get("IP4.GATEWAY", ""), "runtime_dns": props.get("IP4.DNS_all", []),
            "routes": NET.split_routes(props.get("ipv4.routes", "")), "ipv6_method": props.get("ipv6.method")}


# ------------------------------------------------------------------ firewall
def firewall(ex, read_result=None) -> dict:
    """read_result: ActionResult of firewall.read (privileged) or None if unavailable."""
    ver = ex.run(["iptables", "--version"]).stdout.strip()
    alt = ex.run(["update-alternatives", "--query", "iptables"]).stdout
    link = re.search(r"^Value:\s*(\S+)", alt, re.M)
    try:
        ufw_conf = ex.read_text("/etc/ufw/ufw.conf")
        ufw_boot = re.search(r"^ENABLED=(\w+)", ufw_conf, re.M)
    except OSError:
        ufw_boot = None
    info = {"iptables_version": ver, "iptables_backend": "nf_tables" if "nf_tables" in ver else ("legacy" if "legacy" in ver else "?"),
            "iptables_link": link.group(1) if link else "",
            "ufw_installed": ex.which("ufw") is not None, "nft_installed": ex.which("nft") is not None,
            "ufw_enabled_at_boot": (ufw_boot.group(1) == "yes") if ufw_boot else None,
            "nftables_service": ex.run(["systemctl", "is-active", "nftables"]).stdout.strip(),
            "ufw_service": ex.run(["systemctl", "is-active", "ufw"]).stdout.strip(), "privileged": False}
    if not read_result or read_result.status != "success" and not read_result.steps:
        return info
    outs = {s.display: s for s in read_result.steps}
    get = lambda k: next((s.stdout for d, s in outs.items() if d.startswith(k)), "")  # noqa: E731
    verbose, numbered, nft, ipt, ip6t = get("ufw status verbose"), get("ufw status numbered"), get("nft list ruleset"), get("iptables -S"), get("ip6tables -S")
    legacy = get("iptables-legacy -S")
    info["privileged"] = True
    info["ufw_active"] = "Status: active" in verbose
    m = re.search(r"Default: (.*)", verbose)
    info["ufw_defaults"] = m.group(1) if m else ""
    m = re.search(r"Logging: (.*)", verbose)
    info["ufw_logging"] = m.group(1) if m else ""
    rules = []
    for line in numbered.splitlines():
        m = re.match(r"^\[\s*(\d+)\]\s+(.*)$", line)
        if m:
            text = re.sub(r"\s+", " ", m.group(2)).strip()
            parts = re.split(r"\s{2,}", m.group(2).strip())
            rules.append({"number": int(m.group(1)), "text": text, "to": parts[0] if parts else "",
                          "action": parts[1] if len(parts) > 1 else "", "from": parts[2] if len(parts) > 2 else "",
                          "v6": "(v6)" in text})
    info["ufw_rules"] = rules
    tables = re.findall(r"^table (\w+) (\S+) \{", nft, re.M)
    info["nft_tables"] = [{"family": f, "name": n, "ufw_chains": len(re.findall(r"chain ufw6?-", _table_block(nft, f, n)))} for f, n in tables]
    info["nft_ruleset"] = nft
    info["nft_lac_table"] = _table_block(nft, "inet", "lac_filter")
    info["iptables_rules"] = ipt
    info["ip6tables_rules"] = ip6t
    info["iptables_ufw_chains"] = sorted(set(re.findall(r"^-N (ufw-\S+)", ipt, re.M)))
    info["iptables_legacy_rules"] = legacy.strip()
    info["nft_ufw_chain_count"] = len(re.findall(r"chain ufw6?-", nft))
    return info


def _table_block(nft: str, fam: str, name: str) -> str:
    m = re.search(rf"^table {fam} {re.escape(name)} \{{.*?^\}}", nft, re.M | re.S)
    return m.group(0) if m else ""


# ------------------------------------------------------------------ processes & ports
def processes(ex) -> list[dict]:
    r = ex.run(["ps", "-eo", "pid,ppid,user:32,pcpu,pmem,rss,stat,ni,etimes,comm,args", "--no-headers", "--sort=-pcpu"])
    out = []
    for line in r.stdout.splitlines():
        p = line.split(None, 10)
        if len(p) < 10:
            continue
        out.append({"pid": int(p[0]), "ppid": int(p[1]), "user": p[2], "cpu": float(p[3]), "mem": float(p[4]),
                    "rss": int(p[5]) * 1024, "stat": p[6], "ni": p[7], "elapsed": int(p[8]), "comm": p[9],
                    "args": p[10] if len(p) > 10 else p[9], "kernel": p[10].startswith("[") if len(p) > 10 else False})
    return out


def unit_of_cgroup(text: str) -> str | None:
    """/proc/PID/cgroup (v2: '0::/system.slice/ssh.service') → the innermost .service/.scope unit."""
    path = next((ln.split("::", 1)[1] for ln in text.splitlines() if ln.startswith("0::")), "")
    return next((p for p in reversed(path.split("/")) if p.endswith((".service", ".scope"))), None)


def process_detail(ex, pid: int) -> dict:
    """/proc/PID/{status,cmdline,cgroup,limits} + parent chain and children from one ps listing (like pstree -s / --ppid)."""
    def rd(name):
        try:
            return ex.read_text(f"/proc/{pid}/{name}")
        except OSError:
            return ""
    status = dict((k.strip(), v.strip()) for k, _, v in (ln.partition(":") for ln in rd("status").splitlines()) if k)
    if not status:
        return {"pid": pid, "exists": False}
    rows = {}
    for ln in ex.run(["ps", "-eo", "pid=,ppid=,user=,comm="]).stdout.splitlines():
        f = ln.split(None, 3)
        if len(f) == 4:
            rows[int(f[0])] = {"pid": int(f[0]), "ppid": int(f[1]), "user": f[2], "comm": f[3]}
    chain, cur = [], rows.get(pid, {}).get("ppid")
    while cur and cur in rows and len(chain) < 30:
        chain.append(rows[cur])
        cur = rows[cur]["ppid"]
    keep = ("Name", "State", "PPid", "Uid", "Gid", "Threads", "VmRSS", "VmSize", "voluntary_ctxt_switches", "nonvoluntary_ctxt_switches")
    limits = [ln for ln in rd("limits").splitlines() if ln.startswith(("Max open files", "Max processes", "Max core file size", "Max cpu time"))]
    cg = rd("cgroup")
    return {"pid": pid, "exists": True, "status": {k: status.get(k, "") for k in keep},
            "cmdline": rd("cmdline").replace("\0", " ").strip(), "unit": unit_of_cgroup(cg),
            "cgroup": next((ln.split("::", 1)[1] for ln in cg.splitlines() if ln.startswith("0::")), ""),
            "ancestors": list(reversed(chain)), "children": [r for r in rows.values() if r["ppid"] == pid][:100], "limits": limits}


def parse_ss(text: str, with_state: bool = True) -> list[dict]:
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) < 5:
            continue
        if with_state:
            netid, state, rq, sq, local, peer = p[:6]
            rest = " ".join(p[6:])
        else:
            netid, rq, sq, local, peer = p[:5]
            state, rest = "ESTAB", " ".join(p[5:])
        host, _, port = local.rpartition(":")
        procs = [{"name": m.group(1), "pid": int(m.group(2))} for m in re.finditer(r'\("([^"]+)",pid=(\d+)', rest)]
        out.append({"proto": netid, "state": state, "local": local, "address": host.strip("[]"), "port": port,
                    "peer": peer, "processes": procs})
    return out


def ports(ex, priv_result=None) -> dict:
    if priv_result and priv_result.status == "success" and len(priv_result.steps) >= 2:
        listen, estab, priv = priv_result.steps[0].stdout, priv_result.steps[1].stdout, True
    else:
        listen = ex.run(["ss", "-H", "-tulpn"]).stdout
        estab = ex.run(["ss", "-H", "-tunp", "state", "established"]).stdout
        priv = False
    return {"listening": parse_ss(listen), "established": parse_ss(estab, with_state=False), "privileged": priv}


# ------------------------------------------------------------------ services
def default_target(ex) -> str:
    return ex.run(["systemctl", "get-default"]).stdout.strip()


def services(ex) -> list[dict]:
    r = ex.run(["systemctl", "list-units", "--type=service", "--all", "--no-legend", "--plain", "--no-pager"])
    units = {}
    for line in r.stdout.splitlines():
        p = line.split(None, 4)
        if len(p) >= 4:
            units[p[0]] = {"unit": p[0], "load": p[1], "active": p[2], "sub": p[3], "description": p[4] if len(p) > 4 else "",
                           "enabled": ""}
    r = ex.run(["systemctl", "list-unit-files", "--type=service", "--no-legend", "--no-pager"])
    for line in r.stdout.splitlines():
        p = line.split()
        if len(p) >= 2:
            u = units.setdefault(p[0], {"unit": p[0], "load": "", "active": "inactive", "sub": "dead", "description": ""})
            u["enabled"] = p[1]
    return sorted(units.values(), key=lambda u: u["unit"])


SHOW_PROPS = ["Id", "Description", "LoadState", "ActiveState", "SubState", "UnitFileState", "UnitFilePreset", "FragmentPath",
              "MainPID", "ExecMainStartTimestamp", "MemoryCurrent", "CPUUsageNSec", "TasksCurrent", "User", "Restart", "Type",
              "Wants", "After", "WantedBy", "Documentation", "ActiveEnterTimestamp"]


def service_detail(ex, unit: str) -> dict:
    r = ex.run(["systemctl", "show", unit, "-p", ",".join(SHOW_PROPS), "--no-pager"])
    props = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    status = ex.run(["systemctl", "status", unit, "--no-pager", "-n", "0"]).stdout
    cat = ex.run(["systemctl", "cat", unit, "--no-pager"])
    return {"unit": unit, "props": props, "status": status, "unit_file": cat.stdout if cat.returncode == 0 else ""}


# ------------------------------------------------------------------ logs
PRIORITIES = ["emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"]
SINCE_RE = re.compile(r"^(today|yesterday|now|-\d+(s|min|m|h|d|w)|\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?)$")


def journal(ex, unit=None, priority=None, since=None, until=None, grep=None, lines=200, kernel=False, boot=False,
            identifier=None) -> dict:
    argv = ["journalctl", "--no-pager", "-o", "json", "-n", str(max(1, min(int(lines), 5000)))]
    if unit:
        argv += ["-u", unit]
    if identifier:
        argv += ["-t", identifier]
    if priority:
        argv += ["-p", priority]
    if since:
        argv += ["--since", since]
    if until:
        argv += ["--until", until]
    if grep:
        argv += ["-g", grep, "--case-sensitive=false"]
    if kernel:
        argv += ["-k"]
    if boot:
        argv += ["-b"]
    r = ex.run(argv, timeout=60)
    entries = []
    for line in r.stdout.splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        msg = j.get("MESSAGE", "")
        if isinstance(msg, list):
            msg = bytes(msg).decode(errors="replace")
        entries.append({"ts": int(j.get("__REALTIME_TIMESTAMP", 0)) / 1e6, "priority": int(j.get("PRIORITY", 6) or 6),
                        "ident": j.get("SYSLOG_IDENTIFIER") or j.get("_COMM", ""), "unit": j.get("_SYSTEMD_UNIT", ""),
                        "pid": j.get("_PID", ""), "message": msg, "host": j.get("_HOSTNAME", "")})
    entries.reverse()
    return {"entries": entries, "command": argv, "returncode": r.returncode, "stderr": r.stderr.strip()[:500]}


def log_files(ex) -> list[dict]:
    out = []
    for e in ex.list_dir("/var/log"):
        if e["type"] == "file" and not re.search(r"\.(gz|\d+)$", e["name"]):
            out.append({"path": e["path"], "name": e["name"], "size": e["size"], "mtime": e["mtime"],
                        "readable": ex.access(e["path"], "r"), "owner": e["owner"], "group": e["group"]})
    return sorted(out, key=lambda x: x["name"])


# ------------------------------------------------------------------ packages
def installed_packages(ex) -> list[dict]:
    r = ex.run(["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Installed-Size}\t${db:Status-Abbrev}\t${Architecture}\t${Priority}\t${Section}\t${binary:Summary}\n"])
    out = []
    for line in r.stdout.splitlines():
        p = line.split("\t")
        if len(p) >= 8 and p[3][1:2] == "i":          # ii installed, hi installed + held (apt-mark hold)
            out.append({"name": p[0], "version": p[1], "size_kb": int(p[2] or 0), "arch": p[4], "priority": p[5],
                        "section": p[6], "summary": p[7], "held": p[3][:1] == "h"})
    return out


def search_packages(ex, term: str) -> list[dict]:
    r = ex.run(["apt-cache", "search", "--names-only", "--", term])
    out = []
    for line in r.stdout.splitlines()[:300]:
        name, _, summary = line.partition(" - ")
        out.append({"name": name.strip(), "summary": summary.strip()})
    return out


def upgradable(ex) -> list[dict]:
    r = ex.run(["apt", "list", "--upgradable"])
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"^([^/]+)/(\S+)\s+(\S+)\s+(\S+)\s+\[upgradable from: ([^\]]+)\]", line)
        if m:
            out.append({"name": m.group(1), "suite": m.group(2), "new": m.group(3), "arch": m.group(4), "old": m.group(5)})
    return out


def package_detail(ex, name: str) -> dict:
    pol = ex.run(["apt-cache", "policy", "--", name]).stdout
    show = ex.run(["apt-cache", "show", "--no-all-versions", "--", name]).stdout
    files = ex.run(["dpkg", "-L", "--", name])
    inst = files.returncode == 0
    # dpkg --verify: one line per file whose content/metadata differs from the package (e.g. '??5??????  c /etc/x'; c = conffile)
    ver = ex.run(["dpkg", "--verify", "--", name]) if inst else None
    return {"name": name, "policy": pol, "show": show, "files": files.stdout.splitlines()[:400] if inst else [],
            "held": name in ex.run(["apt-mark", "showhold"]).stdout.split(),
            "depends": ex.run(["apt-cache", "depends", "--no-recommends", "--no-suggests", "--", name]).stdout,
            "rdepends": ex.run(["apt-cache", "rdepends", "--installed", "--", name]).stdout if inst else "",
            "verify": None if ver is None else {"rc": ver.returncode, "lines": [x for x in ver.stdout.splitlines() if x.strip()][:200]}}


def package_owner(ex, path: str) -> dict:
    r = ex.run(["dpkg", "-S", "--", path])
    owners = [o.strip() for ln in r.stdout.splitlines() if ":" in ln and not ln.startswith("diversion by")
              for o in ln.split(": ", 1)[0].split(",")]           # 'a, b: /path' when several packages share a directory
    return {"path": path, "owners": owners, "output": (r.stdout or r.stderr).strip()}


# ------------------------------------------------------------------ cron
def parse_crontab(text: str, lang: str) -> list[dict]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        raw = line
        s = line.strip()
        entry = {"line": i, "raw": raw, "hash": CRON.line_hash(raw), "kind": "other"}
        if not s:
            entry["kind"] = "blank"
        elif re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", s):
            entry["kind"] = "env"
        else:
            disabled = s.startswith("#")
            body = s.lstrip("#").strip() if disabled else s
            sched, cmd = _split_sched(body)
            if sched:
                entry.update(kind="job", enabled=not disabled, schedule=sched, command=cmd,
                             description=cronexpr.describe(sched, lang))
                try:
                    entry["next"] = cronexpr.next_runs(sched, 3)
                except cronexpr.CronError:
                    entry["next"] = []
            elif s.startswith("#"):
                entry["kind"] = "comment"
        out.append(entry)
    return out


def _split_sched(body: str):
    if body.startswith("@"):
        p = body.split(None, 1)
        if p[0] in cronexpr.MACROS or p[0] == "@reboot":
            return p[0], p[1] if len(p) > 1 else ""
        return None, None
    p = body.split(None, 5)
    if len(p) == 6:
        try:
            cronexpr.validate(" ".join(p[:5]))
            return " ".join(p[:5]), p[5]
        except cronexpr.CronError:
            return None, None
    return None, None


def system_cron(ex, lang: str) -> dict:
    files = []
    for path in ["/etc/crontab"] + [e["path"] for e in (ex.list_dir("/etc/cron.d") if ex.exists("/etc/cron.d") else [])]:
        try:
            text = ex.read_text(path)
        except OSError:
            continue
        jobs = []
        for e in parse_crontab(text, lang):
            if e["kind"] == "other":
                p = e["raw"].split(None, 6)
                if len(p) == 7:
                    try:
                        cronexpr.validate(" ".join(p[:5]))
                        jobs.append({"line": e["line"], "schedule": " ".join(p[:5]), "user": p[5], "command": p[6],
                                     "description": cronexpr.describe(" ".join(p[:5]), lang)})
                    except cronexpr.CronError:
                        pass
        files.append({"path": path, "jobs": jobs})
    periodic = {}
    for d in ("hourly", "daily", "weekly", "monthly"):
        path = f"/etc/cron.{d}"
        periodic[d] = sorted(e["name"] for e in ex.list_dir(path) if not e["name"].startswith(".")) if ex.exists(path) else []
    timers = ex.run(["systemctl", "list-timers", "--all", "--no-pager"]).stdout
    return {"files": files, "periodic": periodic, "timers": timers}


# ------------------------------------------------------------------ storage
def storage(ex) -> dict:
    from ..actions.partition import part_info
    devs = STO.lsblk(ex)

    def add_parts(nodes):          # in place: number and start (bytes) of every partition, for the next-free default
        for n in nodes:
            if n.get("type") == "part":
                n.update(part_info(ex, n.get("name", "")))
            add_parts(n.get("children") or [])
    add_parts(devs)
    mounts = _json(ex, ["findmnt", "-J", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS,SIZE,USED,AVAIL,USE%"], {}).get("filesystems", [])
    loops = _json(ex, ["losetup", "-J", "-l"], {}).get("loopdevices", [])
    luks = [d for d in STO._flatten(devs) if d.get("fstype") == "crypto_LUKS"]
    for l in luks:
        l["opened_as"] = [c.get("path") for c in (l.get("children") or [])]
    mappers = []
    if ex.exists("/dev/mapper"):
        mappers = [e["name"] for e in ex.list_dir("/dev/mapper") if e["name"] != "control"]
    return {"devices": devs, "mounts": mounts, "loops": loops, "luks": luks, "mappers": mappers, "fstab": STO.fstab_entries(ex)}
