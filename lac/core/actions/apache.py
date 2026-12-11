"""Apache HTTP Server (Ubuntu apache2) virtual hosts: a static site or a reverse proxy (mod_proxy_http) per LAC site.

Ubuntu layout: /etc/apache2/sites-available/NAME.conf, enabled by a2ensite (a symlink in sites-enabled), checked with
`apache2ctl configtest`, applied with `systemctl reload apache2` (graceful). A port other than those already opened by a
`Listen` line (ports.conf: 80) gets its own `Listen` in the site file — declaring the same port twice stops Apache.
The read side is `apache2ctl -S` (the virtual hosts Apache really loaded).
"""
from __future__ import annotations

import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import same_argv
from . import web as W

AVAIL, ENABLED = "/etc/apache2/sites-available", "/etc/apache2/sites-enabled"
LISTEN_SCAN = ["/etc/apache2/ports.conf", ENABLED, "/etc/apache2/conf-enabled"]


def paths(name: str) -> tuple[str, str]:
    return f"{AVAIL}/lac-{name}.conf", f"{ENABLED}/lac-{name}.conf"


def listen_elsewhere(ex, name: str, port: int) -> list[str]:
    """Files other than this site's that already open `port` (grep -R follows the sites-enabled symlinks)."""
    r = ex.run(["grep", "-RlE", rf"^\s*Listen\s+([^ ]+:)?{port}(\s|$)", *LISTEN_SCAN])
    return [f for f in r.stdout.split() if f not in paths(name)]


def site_conf(a, listen: bool) -> str:
    names = [n for n in a["server_names"] if n != "_"]
    lines = [f"Listen {a['port']}"] if listen else []
    lines += [f"<VirtualHost *:{a['port']}>"]
    if names:
        lines += [f"    ServerName {names[0]}"] + ([f"    ServerAlias {' '.join(names[1:])}"] if names[1:] else [])
    if a["mode"] == "static":
        lines += [f"    DocumentRoot {a['root']}", f"    <Directory {a['root']}>", "        Require all granted", "    </Directory>"]
    else:
        up = a["upstream"].rstrip("/") + "/"
        lines += ["    ProxyPreserveHost On", f"    ProxyPass / {up}", f"    ProxyPassReverse / {up}"]
    lines += [f"    ErrorLog ${{APACHE_LOG_DIR}}/lac-{a['name']}.error.log",
              f"    CustomLog ${{APACHE_LOG_DIR}}/lac-{a['name']}.access.log combined", "</VirtualHost>"]
    return "\n".join(lines)


def _name(v, ctx):
    if not W.NAME_RE.fullmatch(v or ""):
        raise V.ValidationError("name", "lower-case letters, digits, - (max 31)")
    if not ctx.executor.which("apache2ctl"):
        raise V.ValidationError("name", "apache2 is not installed")
    return v


def _port(v, ctx):
    if not 1 <= int(v) <= 65535:
        raise V.ValidationError("port", "1–65535")
    return int(v)


def is_lac(text: str) -> bool:
    return "# BEGIN LAC site" in text


def _lac_file(ex, path) -> bool:
    try:
        return is_lac(ex.read_text(path))
    except OSError:
        return False


def _guards(a, ctx):
    W._site_guards(a, ctx)
    owners = [f for f in listen_elsewhere(ctx.executor, a["name"], a["port"]) if f.startswith(ENABLED + "/") and _lac_file(ctx.executor, f)]
    if owners:   # its Listen would vanish with that site and silently take this one down too
        raise V.ValidationError("port", f"port {a['port']} is opened by another LAC site ({owners[0]}): use another port, "
                                "or port 80 (ports.conf) for several names on one port")
    path = paths(a["name"])[0]
    g = []
    if ctx.executor.exists(path):
        g.append(Guard("confirm", T(f"lac-{a['name']} exists: its configuration is replaced.", f"lac-{a['name']} 가 이미 있어 설정을 바꿉니다.")))
    return g


def _plan(a, ctx):
    path, link = paths(a["name"])
    conf = site_conf(a, listen=not listen_elsewhere(ctx.executor, a["name"], a["port"]))
    write = managed.remote_step(ctx, path, "site", conf) if W._remote(ctx) else managed.step(ctx, path, "site", conf)
    pre = ([Step(["a2enmod", "-q", "proxy", "proxy_http"], note=T("ProxyPass needs mod_proxy + mod_proxy_http", "ProxyPass 에는 mod_proxy + mod_proxy_http 가 필요"))]
           if a["mode"] == "proxy" else [])
    cmds = pre + [Step(["a2ensite", "-q", f"lac-{a['name']}"])]
    return [write] + (same_argv(lambda a_, c_: cmds)(a, ctx) if W._remote(ctx) else cmds) + W.tail(ctx, a, ("apache2ctl", "configtest"), "apache2")


def answers(a) -> list[Check]:
    host = next((n for n in a.get("server_names", []) if n != "_" and "*" not in n), "localhost")
    url = ["curl", "-sS", "-o", "/dev/null", "-D", "-", "-m", "5", "-H", f"Host: {host}", f"http://127.0.0.1:{a['port']}/"]
    if a["mode"] == "static":
        return [Check(T(f"Apache answers http://127.0.0.1:{a['port']}/ (Host: {host})", f"Apache 가 http://127.0.0.1:{a['port']}/ 에 응답 (Host: {host})"),
                      url, lambda r: "Server: Apache" in r.stdout, retries=4)]
    # a proxied answer carries the upstream's Server header: prove Apache owns the port, and that it is not 502/503 (upstream down)
    return [Check(T(f"apache2 listens on :{a['port']}", f"apache2 가 :{a['port']} 에서 LISTEN"), ["ss", "-ltnpH", f"sport = :{a['port']}"],
                  lambda r: "apache2" in r.stdout, privileged=True, retries=4),
            Check(T(f"http://127.0.0.1:{a['port']}/ answered through the proxy (not 502/503)", f"http://127.0.0.1:{a['port']}/ 가 프록시를 거쳐 응답 (502/503 아님)"),
                  url, lambda r: bool(re.match(r"HTTP/\S+ [1-4]\d\d", r.stdout)), retries=4)]


register(Action(
    id="apache.site_set", area="services", title=T("Apache site (static or reverse proxy)", "Apache 사이트 (정적 또는 리버스 프록시)"),
    risk="medium", privileged=True, helper=True, commands=["a2ensite", "a2enmod", "apache2ctl", "systemctl", "curl"],
    summary=T("Writes /etc/apache2/sites-available/lac-NAME.conf (a <VirtualHost>, plus a Listen line when no other file opens the "
              "port), enables it with a2ensite, checks the configuration with apache2ctl configtest and reloads apache2. If a step "
              "fails, the previous file and link are put back.",
              "/etc/apache2/sites-available/lac-이름.conf (<VirtualHost>, 다른 파일이 포트를 열지 않았으면 Listen 줄 포함)를 쓰고 a2ensite 로 "
              "활성화한 뒤 apache2ctl configtest 로 검사하고 apache2 를 reload 합니다. 단계가 실패하면 이전 파일과 링크를 되돌립니다."),
    params=[Param("name", required=True, validate=_name), Param("port", kind="int", default=80, validate=_port),
            Param("server_names", kind="list", default=["_"], validate=W._server_names),
            Param("mode", kind="choice", choices=["static", "proxy"], default="static"),
            Param("root", kind="path", default="", validate=W._root), Param("upstream", default="", validate=W._upstream)],
    guards=_guards, plan=_plan, remote=_plan, undo=lambda a, ctx: W.undo_steps(ctx, *paths(a["name"]), "apache2"),
    cli=lambda a: [f"sudoedit {paths(a['name'])[0]}", f"sudo a2ensite lac-{a['name']}", "sudo apache2ctl configtest",
                   "sudo systemctl reload apache2", "apache2ctl -S", f"curl -I http://127.0.0.1:{a['port']}/"],
    verify=lambda a, ctx: answers(a),
))


def _lac_site(v, ctx):
    v = _name(v, ctx)
    if not _lac_file(ctx.executor, paths(v)[0]):
        raise V.ValidationError("name", f"no LAC site lac-{v} (a file without the LAC block is not removed here)")
    return v


def _rm_plan(a, ctx):
    cmds = [Step(["a2dissite", "-q", f"lac-{a['name']}"]), Step(["rm", "-f", "--", paths(a["name"])[0]])]
    return (same_argv(lambda a_, c_: cmds)(a, ctx) if W._remote(ctx) else cmds) + W.tail(ctx, a, ("apache2ctl", "configtest"), "apache2")


register(Action(
    id="apache.site_remove", area="services", title=T("Remove Apache site", "Apache 사이트 삭제"), risk="medium", privileged=True, helper=True,
    commands=["a2dissite", "apache2ctl", "systemctl"],
    summary=T("a2dissite + removes the LAC site file, checks with apache2ctl configtest and reloads; on failure the site is put back.",
              "a2dissite 후 LAC 사이트 파일을 지우고 apache2ctl configtest 검사 후 reload 합니다. 실패하면 사이트를 되돌립니다."),
    params=[Param("name", required=True, validate=_lac_site)],
    guards=lambda a, ctx: [Guard("confirm", T("Clients of this site get no answer (or another site's) after the reload.",
                                              "reload 후 이 사이트의 클라이언트는 응답을 받지 못하거나 다른 사이트의 응답을 받습니다."))],
    plan=_rm_plan, remote=_rm_plan, undo=lambda a, ctx: W.undo_steps(ctx, *paths(a["name"]), "apache2"),
    cli=lambda a: [f"sudo a2dissite lac-{a['name']}", f"sudo rm {paths(a['name'])[0]}", "sudo apache2ctl configtest", "sudo systemctl reload apache2"],
    verify=lambda a, ctx: [Check(T(f"lac-{a['name']}.conf gone from sites-enabled", f"sites-enabled 에 lac-{a['name']}.conf 없음"),
                                 ["test", "-e", paths(a["name"])[1]], lambda r: r.returncode != 0)],
))

register(Action(
    id="apache.vhosts", area="services", title=T("Read Apache virtual hosts (apache2ctl -S)", "Apache 가상 호스트 조회 (apache2ctl -S)"),
    risk="read", privileged=True, readonly=True, commands=["apache2ctl"],
    summary=T("apache2ctl -S parses the configuration and lists every virtual host with its address, name and file.",
              "apache2ctl -S 는 설정을 해석해 가상 호스트마다 주소, 이름, 파일을 보여줍니다."),
    params=[], plan=lambda a, ctx: [Step(["apache2ctl", "-S"], ok_codes=(0, 1))],
))

VH_RE = re.compile(r"^(?:(\S+:\d+)\s+(?!is a NameVirtualHost)|\s+(?:default server|port (\d+) namevhost)\s+)(\S+) \((.+):(\d+)\)$")


def parse_vhosts(out: str) -> list[dict]:
    """`apache2ctl -S` → [{addr, name, file, line, aliases}] (one entry per file:line)."""
    seen, res, cur_addr = {}, [], None
    for ln in out.splitlines():
        m = re.match(r"^(\S+:\d+)\s+is a NameVirtualHost", ln)
        if m:
            cur_addr = m.group(1)
            continue
        m = VH_RE.match(ln)
        if m:
            addr = m.group(1) or (f"*:{m.group(2)}" if m.group(2) else cur_addr)
            key = (m.group(4), m.group(5))
            if key not in seen:
                seen[key] = {"addr": addr, "name": m.group(3), "file": m.group(4), "line": int(m.group(5)), "aliases": []}
                res.append(seen[key])
            last = seen[key]
            continue
        m = re.match(r"^\s+alias (\S+)$", ln)
        if m and res:
            last["aliases"].append(m.group(1))
    return res


def site_info(text: str) -> dict:
    g = lambda k: [x.strip() for x in re.findall(rf"^\s*{k}\s+(.+)$", re.sub(r"#[^\n]*", "", text), re.M | re.I)]
    return {"root": (g("DocumentRoot") or [None])[0], "proxy": [p.split()[-1] for p in g("ProxyPass")], "listen": g("Listen")}
