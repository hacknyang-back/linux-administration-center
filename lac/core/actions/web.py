"""Web / application / database tier: Nginx sites, Tomcat webapps, MariaDB status (nginx(8), mariadb(1)).

- Nginx: `nginx -T` (root) is the whole effective configuration with the file each part comes from; server blocks are
  parsed from it, so sites written by hand appear the same as LAC's. LAC sites are files
  /etc/nginx/sites-available/lac-NAME (+ symlink in sites-enabled). A single site file cannot be validated alone, so the
  plan writes it, runs `nginx -t` on the whole configuration and only then reloads; if any step fails, the action's undo
  puts the previous file and link back (running nginx is never reloaded with a broken configuration).
- MariaDB: version, databases, accounts, bind address/port and Galera (wsrep) status, as root over the unix socket.
- Tomcat: deployed webapps (/var/lib/tomcat9/webapps) — HTTP answers come from the generic HTTP check.
"""
from __future__ import annotations

import os
import re

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import ansible_step, command_step, same_argv
from .nfs import SYSTEM

AVAIL, ENABLED = "/etc/nginx/sites-available", "/etc/nginx/sites-enabled"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
SERVER_NAME_RE = re.compile(r"^(_|[A-Za-z0-9*]([A-Za-z0-9.-]{0,252}))$")
URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]{1,253}(:\d{1,5})?(/[A-Za-z0-9._~/-]*)?$")


# ------------------------------------------------------------------ nginx -T parsing
def split_files(dump: str) -> dict[str, str]:
    out, cur = {}, None
    for ln in dump.splitlines():
        m = re.match(r"^# configuration file (.+):$", ln)
        if m:
            cur = m.group(1)
            out[cur] = ""
        elif cur:
            out[cur] += ln + "\n"
    return out


def _blocks(text: str, keyword: str) -> list[str]:
    """Bodies of `keyword { … }` blocks (brace matching, comments removed)."""
    text = re.sub(r"#[^\n]*", "", text)
    out = []
    for m in re.finditer(rf"\b{keyword}\s*\{{", text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        out.append(text[m.end():i - 1])
    return out


def parse_servers(dump: str) -> list[dict]:
    out = []
    for f, text in split_files(dump).items():
        for body in _blocks(text, "server"):
            top = re.sub(r"\{[^{}]*\}", "", body)        # directives of the server itself, not of its locations
            g = lambda k, src=top: [x.strip() for x in re.findall(rf"(?:^|;|\s){k}\s+([^;]+);", src)]
            out.append({"file": f, "listen": g("listen"), "server_name": " ".join(g("server_name")).split(),
                        "root": (g("root") or [None])[0], "proxy_pass": sorted(set(g("proxy_pass", body)))})
    return out


def site_paths(name: str) -> tuple[str, str]:
    return f"{AVAIL}/lac-{name}", f"{ENABLED}/lac-{name}"


TLS_DIR = "/etc/ssl/lac"


def tls_paths(name: str) -> tuple[str, str]:
    return f"{TLS_DIR}/nginx-{name}.crt", f"{TLS_DIR}/nginx-{name}.key"


def site_conf(a) -> str:
    ssl = " ssl" if a.get("tls") == "self-signed" else ""
    lines = ["server {", f"    listen {a['port']}{ssl};", f"    listen [::]:{a['port']}{ssl};", f"    server_name {' '.join(a['server_names'])};"]
    if ssl:
        crt, key = tls_paths(a["name"])
        lines += [f"    ssl_certificate {crt};", f"    ssl_certificate_key {key};"]
    if a["mode"] == "static":
        lines += [f"    root {a['root']};", "    index index.html index.htm;", "    location / {", "        try_files $uri $uri/ =404;", "    }"]
    else:
        lines += ["    location / {", f"        proxy_pass {a['upstream']};", "        proxy_set_header Host $host;",
                  "        proxy_set_header X-Real-IP $remote_addr;", "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
                  "        proxy_set_header X-Forwarded-Proto $scheme;", "    }"]
    lines += [f"    access_log /var/log/nginx/lac-{a['name']}.access.log;", f"    error_log /var/log/nginx/lac-{a['name']}.error.log;", "}"]
    return "\n".join(lines)


# ------------------------------------------------------------------ validation
def _name(v, ctx):
    if not NAME_RE.fullmatch(v or ""):
        raise V.ValidationError("name", "lower-case letters, digits, - (max 31)")
    if not ctx.executor.which("nginx"):
        raise V.ValidationError("name", "nginx is not installed")
    return v


def _server_names(v, ctx):
    items = v if isinstance(v, list) else str(v or "").replace(",", " ").split()
    for x in items or ["_"]:
        if not SERVER_NAME_RE.fullmatch(x):
            raise V.ValidationError("server_names", f"'{x}' is not a host name (or _)")
    return items or ["_"]


def _root(v, ctx):
    if not v:
        return ""
    v = V.abs_path(v, "root").rstrip("/")
    try:
        ok = ctx.executor.stat(v)["type"] == "dir"
    except OSError:
        ok = False
    if not ok or v in SYSTEM or " " in v:
        raise V.ValidationError("root", f"{v}: an existing, non-system directory without spaces")
    return v


def _upstream(v, ctx):
    if v and not URL_RE.fullmatch(v):
        raise V.ValidationError("upstream", "http://host:port[/path]")
    return v or ""


def _site_guards(a, ctx):
    if a["mode"] == "static" and not a["root"]:
        raise V.ValidationError("root", "a static site needs a document root")
    if a["mode"] == "proxy" and not a["upstream"]:
        raise V.ValidationError("upstream", "a reverse proxy needs an upstream URL (e.g. http://10.0.0.5:8080)")
    return []


# ------------------------------------------------------------------ plan / undo
def _remote(ctx) -> bool:
    return bool(getattr(ctx.executor, "remote", False))


def snapshot(ctx, path, link):
    try:
        old = ctx.executor.read_text(path)
    except OSError:
        old = None
    return old, ctx.executor.exists(link)


def restore_local(path: str, content: str | None) -> str:
    if content is None:
        if os.path.exists(path):
            os.unlink(path)
        return f"{path}: removed (did not exist before)"
    with open(path, "w") as f:
        f.write(content)
    return f"{path}: previous content restored"


def restore_steps(ctx, path, link, old, linked):
    if _remote(ctx):
        st = [ansible_step(ctx, "ansible.builtin.copy", {"dest": path, "content": old}, become=True) if old is not None
              else command_step(ctx, ["rm", "-f", "--", path], become=True)]
        st.append(command_step(ctx, ["ln", "-sfn", path, link] if linked else ["rm", "-f", "--", link], become=True))
        return st
    return [Step(api=lambda: restore_local(path, old), api_label=f"restore {path}"),
            Step(["ln", "-sfn", path, link] if linked else ["rm", "-f", "--", link])]


def tail(ctx, a, test=("nginx", "-t"), service="nginx"):
    st = [Step(list(test)), Step(["systemctl", "reload", service])]
    return same_argv(lambda a_, c_: st)(a, ctx) if _remote(ctx) else st


def _cn(a) -> str:
    host = a["server_names"][0]
    return "localhost" if host in ("_", "") or "*" in host else host


def _cert_steps(a, ctx) -> list[Step]:
    """Self-signed certificate (openssl req -x509), made once per site; an existing one is kept (renewal = remove + add)."""
    crt, key = tls_paths(a["name"])
    if a.get("tls") != "self-signed" or ctx.executor.exists(crt):
        return []
    return [Step(["mkdir", "-p", "-m", "0755", TLS_DIR]),
            Step(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365", "-subj", f"/CN={_cn(a)}",
                  "-addext", f"subjectAltName=DNS:{_cn(a)}", "-keyout", key, "-out", crt], timeout=60),
            Step(["chmod", "0600", key])]


def _set_plan(a, ctx):
    path, link = site_paths(a["name"])
    w = managed.remote_step if _remote(ctx) else managed.step
    pre = _cert_steps(a, ctx) + [Step(["ln", "-sfn", path, link])]
    pre = same_argv(lambda a_, c_: pre)(a, ctx) if _remote(ctx) else pre
    return pre[:-1] + [w(ctx, path, "site", site_conf(a)), pre[-1]] + tail(ctx, a)


def _rm_plan(a, ctx):
    path, link = site_paths(a["name"])
    rm = [Step(["rm", "-f", "--", link]), Step(["rm", "-f", "--", path]), Step(["rm", "-f", "--", *tls_paths(a["name"])])]
    return (same_argv(lambda a_, c_: rm)(a, ctx) if _remote(ctx) else rm) + tail(ctx, a)


def undo_steps(ctx, path, link, service):
    """Put the site file + link back as they were before the plan ran (snapshot taken when the plan is built), then reload."""
    old, linked = snapshot(ctx, path, link)
    reload = ["systemctl", "reload", service]
    return restore_steps(ctx, path, link, old, linked) + [command_step(ctx, reload, become=True) if _remote(ctx) else Step(reload)]


def _undo(a, ctx):
    return undo_steps(ctx, *site_paths(a["name"]), "nginx")


def _answers(a, present=True):
    host = _cn(a) if a.get("server_names") else "localhost"
    if a.get("tls") == "self-signed":
        # -k: the certificate is self-signed; the check still proves TLS works and which certificate nginx serves
        return Check(T(f"nginx answers https://127.0.0.1:{a['port']}/ with the certificate for CN={host}",
                       f"nginx 가 https://127.0.0.1:{a['port']}/ 에 CN={host} 인증서로 응답"),
                     ["curl", "-sSkv", "-o", "/dev/null", "-D", "-", "-m", "5", "--resolve", f"{host}:{a['port']}:127.0.0.1", f"https://{host}:{a['port']}/"],
                     lambda r: ("Server: nginx" in r.stdout and f"CN={host}" in r.stderr.replace(" = ", "=")) == present, retries=2)
    return Check(T(f"nginx answers http://127.0.0.1:{a['port']}/ (Host: {host})", f"nginx 가 http://127.0.0.1:{a['port']}/ 에 응답 (Host: {host})"),
                 ["curl", "-sS", "-o", "/dev/null", "-D", "-", "-m", "5", "-H", f"Host: {host}", f"http://127.0.0.1:{a['port']}/"],
                 lambda r: ("Server: nginx" in r.stdout) == present, retries=2)


register(Action(
    id="web.site_set", area="services", title=T("Nginx site (static or reverse proxy)", "Nginx 사이트 (정적 또는 리버스 프록시)"),
    risk="medium", privileged=True, helper=True, commands=["nginx", "systemctl", "curl"],
    summary=T("Writes /etc/nginx/sites-available/lac-NAME, links it into sites-enabled, checks the whole configuration with nginx -t "
              "and reloads nginx. If a step fails, the previous file and link are put back (nginx keeps running the old configuration).",
              "/etc/nginx/sites-available/lac-이름 을 쓰고 sites-enabled 에 연결한 뒤 nginx -t 로 전체 설정을 검사하고 nginx 를 reload 합니다. "
              "단계가 실패하면 이전 파일과 링크를 되돌립니다 (nginx 는 기존 설정으로 계속 동작)."),
    params=[Param("name", required=True, validate=_name), Param("port", kind="int", default=80),
            Param("server_names", kind="list", default=["_"], validate=_server_names),
            Param("mode", kind="choice", choices=["static", "proxy"], default="static"),
            Param("root", kind="path", default="", validate=_root), Param("upstream", default="", validate=_upstream),
            Param("tls", kind="choice", choices=["off", "self-signed"], default="off")],
    guards=_site_guards, plan=_set_plan, remote=_set_plan, undo=_undo,
    cli=lambda a: ([f"sudo openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN={_cn(a)} -keyout {tls_paths(a['name'])[1]} -out {tls_paths(a['name'])[0]}"]
                   if a.get("tls") == "self-signed" else [])
    + [f"sudoedit {site_paths(a['name'])[0]}", f"sudo ln -s {site_paths(a['name'])[0]} {site_paths(a['name'])[1]}",
       "sudo nginx -t", "sudo systemctl reload nginx", f"curl -I{'k' if a.get('tls') == 'self-signed' else ''} http{'s' if a.get('tls') == 'self-signed' else ''}://127.0.0.1:{a['port']}/"],
    verify=lambda a, ctx: [_answers(a)],
))


def _lac_site(v, ctx):
    v = _name(v, ctx)
    if not ctx.executor.exists(site_paths(v)[0]):
        raise V.ValidationError("name", f"no LAC site lac-{v}")
    return v


register(Action(
    id="web.site_remove", area="services", title=T("Remove Nginx site", "Nginx 사이트 삭제"), risk="medium", privileged=True, helper=True,
    commands=["nginx", "systemctl"],
    summary=T("Removes the LAC site (link + file), checks with nginx -t and reloads; on failure the site is put back.",
              "LAC 사이트(링크 + 파일)를 지우고 nginx -t 검사 후 reload 합니다. 실패하면 사이트를 되돌립니다."),
    params=[Param("name", required=True, validate=_lac_site)],
    guards=lambda a, ctx: [Guard("confirm", T("Clients of this site get no answer (or another site's) after the reload.",
                                              "reload 후 이 사이트의 클라이언트는 응답을 받지 못하거나 다른 사이트의 응답을 받습니다."))],
    plan=_rm_plan, remote=_rm_plan, undo=_undo,
    cli=lambda a: [f"sudo rm {site_paths(a['name'])[1]} {site_paths(a['name'])[0]}", "sudo nginx -t", "sudo systemctl reload nginx"],
    verify=lambda a, ctx: [Check(T(f"lac-{a['name']} gone from sites-enabled", f"sites-enabled 에 lac-{a['name']} 없음"),
                                 ["test", "-e", site_paths(a["name"])[1]], lambda r: r.returncode != 0)],
))

register(Action(
    id="web.nginx_dump", area="services", title=T("Read the effective Nginx configuration (nginx -T)", "Nginx 실제 설정 조회 (nginx -T)"),
    risk="read", privileged=True, readonly=True, commands=["nginx"],
    summary=T("nginx -T tests the configuration and prints every file it loaded.", "nginx -T 는 설정을 검사하고 읽은 모든 파일을 출력합니다."),
    params=[], plan=lambda a, ctx: [Step(["nginx", "-T"], ok_codes=(0, 1))],
))

MARIADB_SQL = [
    "SELECT VERSION()",
    "SHOW DATABASES",
    "SELECT user, host FROM mysql.user ORDER BY user, host",
    "SHOW GLOBAL VARIABLES WHERE Variable_name IN ('bind_address','port','wsrep_on','wsrep_cluster_name','wsrep_cluster_address','wsrep_node_name')",
    "SHOW GLOBAL STATUS WHERE Variable_name IN ('Uptime','Threads_connected','wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready','wsrep_incoming_addresses')",
    "SELECT User, Host, Db, IF(Select_priv='Y' AND Insert_priv='Y' AND Update_priv='Y' AND Delete_priv='Y' AND Create_priv='Y' AND Drop_priv='Y', 'all', "
    "IF(Insert_priv='Y', 'readwrite', IF(Select_priv='Y', 'read', 'other'))) FROM mysql.db ORDER BY Db, User, Host",
]

register(Action(
    id="db.mariadb_read", area="services", title=T("Read MariaDB status", "MariaDB 상태 조회"), risk="read", privileged=True, readonly=True,
    commands=["mariadb"],
    summary=T("As root over the unix socket: version, databases, accounts, bind address/port and Galera (wsrep) status.",
              "root 로 unix 소켓 접속: 버전, 데이터베이스, 계정, bind 주소/포트, Galera(wsrep) 상태."),
    params=[], plan=lambda a, ctx: [Step(["mariadb", "-N", "-B", "-e", q], ok_codes=(0, 1)) for q in MARIADB_SQL],
))
