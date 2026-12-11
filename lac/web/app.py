"""LAC web application (FastAPI + uvicorn). Routes only orchestrate: every system read goes
through lac.core.queries (executor) and every change through lac.core.runner (registry)."""
from __future__ import annotations

import json
import os
import asyncio
import re
from contextlib import asynccontextmanager
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config import Settings, settings as get_settings
from ..core import cronexpr, guide
from ..core import registry as R
from ..core import validators as V
from ..core.audit import AuditLog
from ..core.executor import LocalExecutor, trace
from ..core.inventory import ROLES, Inventory, parse_keyscan
from ..core.models import ActionResult
from ..core import remote as RM
from ..core.queries import accounts as QA
from ..core.queries import files as QF
from ..core.queries import ops as QO
from ..core.queries import topology as QT
from ..core.queries import system as QS
from ..core.rollback import RollbackManager
from ..core.runner import Runner, core_version
from .auth import AuthStore, password_problem

STATIC = Path(__file__).resolve().parent.parent / "static"
COOKIE = "lac_session"
TARGET_HEADER = "x-lac-target"
# With a remote target selected, only these API paths may run; they read through ex_for()/runner_for().
# Everything else answers 409 so the manager's own data is never shown as a remote server's.
REMOTE_OK = ("/api/dashboard", "/api/metrics", "/api/services", "/api/logs", "/api/packages", "/api/actions/",
             "/api/users", "/api/groups", "/api/files", "/api/processes", "/api/ports", "/api/cron", "/api/storage",
             "/api/firewall", "/api/network", "/api/infra", "/api/sysconf", "/api/backups", "/api/archive/list", "/api/luks/dump")
TARGET_FREE = ("/api/session", "/api/login", "/api/logout", "/api/setup", "/api/password", "/api/meta", "/api/servers",
               "/api/audit", "/api/guide", "/api/security", "/api/rollbacks", "/api/cron/describe", "/api/terminal/ticket",
               "/api/topology")


@dataclass
class State:
    settings: Settings
    executor: LocalExecutor
    audit: AuditLog
    auth: AuthStore
    runner: Runner
    sampler: QS.Sampler
    rollbacks: RollbackManager
    inventory: Inventory


def create_app(s: Settings | None = None) -> FastAPI:
    if os.geteuid() == 0:
        raise RuntimeError("Run LAC as a non-root user.")
    s = s or get_settings()
    ex = LocalExecutor(s.helper_path)
    audit = AuditLog(s.db_path)
    rollbacks = RollbackManager(s.state_dir)
    runner = Runner(ex, audit, s.app_user, str(s.state_dir), rollbacks)
    rollbacks.attach(runner)
    inv = Inventory(s.data_dir, s.ansible_bin)
    st = State(s, ex, audit, AuthStore(s.db_path, s.session_hours), runner, QS.Sampler(ex), rollbacks, inv)
    remote_samplers: dict = {}
    @asynccontextmanager
    async def lifespan(_app):
        st.sampler.start()
        try:
            yield
        finally:
            st.sampler.stop()

    app = FastAPI(title="Linux Administration Center", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.lac = st
    allowed_hosts = {f"127.0.0.1:{s.port}", f"localhost:{s.port}", "127.0.0.1", "localhost", *s.allowed_hosts}

    @app.middleware("http")
    async def security(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts:   # DNS-rebinding protection for a localhost-bound admin tool
            return JSONResponse({"detail": "host not allowed"}, status_code=421)
        target = request.headers.get(TARGET_HEADER, "local") or "local"
        request.state.server = None
        if target != "local" and request.url.path.startswith("/api/") and not request.url.path.startswith(TARGET_FREE):
            if not request.url.path.startswith(REMOTE_OK):
                return JSONResponse({"detail": "target_unsupported"}, status_code=409)
            request.state.server = st.inventory.get(target)
            if not request.state.server:
                return JSONResponse({"detail": "unknown target"}, status_code=404)
        if request.url.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE") \
                and request.url.path not in ("/api/login", "/api/setup"):
            sess = st.auth.get_session(request.cookies.get(COOKIE))
            if not sess or request.headers.get("x-csrf-token") != sess["csrf"]:
                return JSONResponse({"detail": "csrf"}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                   "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------------ deps
    def lang_of(request: Request) -> str:
        lang = request.headers.get("x-lac-lang", "en")
        return lang if lang in ("en", "ko") else "en"

    def require(request: Request) -> dict:
        sess = st.auth.get_session(request.cookies.get(COOKIE))
        if not sess:
            raise HTTPException(401, "login required")
        return sess

    def ex_for(request: Request):
        srv = getattr(request.state, "server", None)
        return RM.SSHExecutor(srv, st.inventory, st.executor) if srv else st.executor

    def runner_for(request: Request) -> Runner:
        srv = getattr(request.state, "server", None)
        if not srv:
            return st.runner
        return Runner(RM.SSHExecutor(srv, st.inventory, st.executor), audit, s.app_user, str(s.state_dir), st.rollbacks,
                      manager=st.executor)

    def sampler_for(request: Request):
        srv = getattr(request.state, "server", None)
        if not srv:
            return st.sampler
        key = (srv["id"], srv["updated"])
        if key not in remote_samplers:
            remote_samplers[key] = QS.Sampler(ex_for(request))
        return remote_samplers[key]

    @app.exception_handler(RM.RemoteError)
    async def remote_error(request: Request, exc: RM.RemoteError):
        return JSONResponse({"detail": f"remote:{exc.kind}", "message": str(exc)}, status_code=502)

    def traced(fn, *a, **kw) -> dict:
        with trace() as calls:
            data = fn(*a, **kw)
        if isinstance(data, dict):
            data["_source"] = calls
            return data
        return {"items": data, "_source": calls}

    # ------------------------------------------------------------------ auth
    @app.get("/api/session")
    def session(request: Request):
        sess = st.auth.get_session(request.cookies.get(COOKIE))
        return {"authenticated": bool(sess), "setup_required": st.auth.setup_required(),
                "user": sess["username"] if sess else None, "csrf": sess["csrf"] if sess else None}

    def _login_response(username, request, response):
        token, csrf = st.auth.create_session(username, request.client.host if request.client else "", request.headers.get("user-agent", ""))
        # behind Tailscale Serve (HTTPS → http://127.0.0.1) the browser talks HTTPS: mark the cookie Secure there.
        # Only local processes can reach the 127.0.0.1 bind, so the header cannot come from the network.
        https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/", max_age=s.session_hours * 3600,
                            secure=https)
        return {"ok": True, "user": username, "csrf": csrf}

    @app.post("/api/setup")
    def setup(body: dict, request: Request, response: Response):
        if not st.auth.setup_required():
            raise HTTPException(409, "already set up")
        username = str(body.get("username", "")).strip()
        pw = str(body.get("password", ""))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            raise HTTPException(400, "username: 3-32 letters, digits, . _ -")
        prob = password_problem(pw)
        if prob:
            raise HTTPException(400, f"password: {prob}")
        if not st.auth.create_admin(username, pw):
            raise HTTPException(409, "already set up")
        return _login_response(username, request, response)

    @app.post("/api/login")
    def login(body: dict, request: Request, response: Response):
        username = str(body.get("username", ""))[:64]
        key = f"{username}|{request.client.host if request.client else ''}"
        wait = st.auth.locked_for(key)
        if wait:
            raise HTTPException(429, f"locked:{wait}")
        if not st.auth.check_password(username, str(body.get("password", ""))):
            lock = st.auth.register_failure(key)
            time.sleep(0.4)
            raise HTTPException(429 if lock else 401, f"locked:{lock}" if lock else "invalid credentials")
        st.auth.clear_failures(key)
        return _login_response(username, request, response)

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        st.auth.delete_session(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.post("/api/password")
    def change_password(body: dict, sess=Depends(require)):
        if not st.auth.check_password(sess["username"], str(body.get("current", ""))):
            raise HTTPException(403, "current password is wrong")
        prob = password_problem(str(body.get("new", "")))
        if prob:
            raise HTTPException(400, f"password: {prob}")
        st.auth.set_password(sess["username"], str(body["new"]))
        return {"ok": True}

    # ------------------------------------------------------------------ meta & actions
    @app.get("/api/meta")
    def meta(request: Request, sess=Depends(require)):
        lang = lang_of(request)
        info = QS.static_info(st.executor)
        return {"host": info["hostname"], "os": info["os"], "app_user": s.app_user, "target": st.executor.target,
                "helper": st.runner.helper_status(), "core_version": core_version(),
                "bind": f"{s.host}:{s.port}", "data_dir": str(s.data_dir), "rollback_seconds": s.rollback_seconds,
                "actions": {a.id: a.describe(lang) for a in R.REGISTRY.values()}}

    @app.post("/api/actions/{action_id}/preview")
    def preview(action_id: str, body: dict, request: Request, sess=Depends(require)):
        try:
            return runner_for(request).preview(action_id, body.get("args") or {}, lang_of(request), rollback_seconds=s.rollback_seconds)
        except V.ValidationError as e:
            raise HTTPException(404, e.message)

    @app.post("/api/actions/{action_id}/run")
    def run_action(action_id: str, body: dict, request: Request, sess=Depends(require)):
        try:
            R.get(action_id)
        except V.ValidationError as e:
            raise HTTPException(404, e.message)
        res = runner_for(request).run(action_id, body.get("args") or {}, lang=lang_of(request), confirm=bool(body.get("confirm")),
                            confirm_text=body.get("confirm_text"), actor=sess["username"], source="web",
                            rollback_seconds=s.rollback_seconds if body.get("rollback", True) else None)
        return res.to_dict()

    @app.get("/api/rollbacks")
    def rollbacks_list(sess=Depends(require)):
        return {"pending": st.rollbacks.pending(), "history": st.rollbacks.history[-20:]}

    def _remote_rollback(rid: str, op: str):
        item = st.rollbacks.get(rid)
        if not item or not item.get("remote"):
            return None
        srv = st.inventory.get(item["remote"]["id"])
        if not srv:
            raise HTTPException(404, "unknown target")
        run = Runner(RM.SSHExecutor(srv, st.inventory, st.executor), audit, s.app_user, str(s.state_dir), None, manager=st.executor)
        r = run.remote_timer(item["unit"], op)
        ok = r.returncode == 0
        if ok:
            st.rollbacks.forget(rid, "kept" if op == "confirm" else "reverted_on_target")
        return {"ok": ok, "command": r.display, "output": (r.stdout + r.stderr)[-500:], "history": st.rollbacks.history[-1:]}

    @app.post("/api/rollbacks/{rid}/confirm")
    def rollback_confirm(rid: str, sess=Depends(require)):
        return _remote_rollback(rid, "confirm") or {"ok": st.rollbacks.confirm(rid)}

    @app.post("/api/rollbacks/{rid}/revert")
    def rollback_revert(rid: str, sess=Depends(require)):
        return _remote_rollback(rid, "revert") or {"ok": st.rollbacks.rollback_now(rid), "history": st.rollbacks.history[-1:]}

    # ------------------------------------------------------------------ dashboard
    @app.get("/api/dashboard")
    def dashboard(request: Request, sess=Depends(require)):
        ex, smp = ex_for(request), sampler_for(request)
        def q():
            if ex is not st.executor and not smp.snapshot():
                smp.sample()          # remote: no background thread; two samples 1 s apart give the first point
                time.sleep(1)
                smp.sample()
            return QS.dashboard(ex, smp)
        return traced(q)

    @app.get("/api/metrics")
    def metrics(request: Request, sess=Depends(require)):
        ex, smp = ex_for(request), sampler_for(request)
        if ex is not st.executor:
            smp.sample()              # remote: sampled on each poll (the page polls every 2 s)
        h = smp.snapshot()
        return {"latest": h[-1] if h else None, "memory": QS.meminfo(ex), "load": ex.loadavg(), "uptime": QS.uptime(ex)}

    # ------------------------------------------------------------------ users & groups
    def _lock_status(runner, lang):
        r = runner.read("user.status_all", {}, lang)
        if r.status == "success" and r.steps:
            return QA.parse_passwd_status(r.steps[0].stdout)
        return None

    @app.get("/api/users/{name}/keys")
    def user_keys(name: str, request: Request, sess=Depends(require)):
        """~NAME/.ssh/authorized_keys (root read) parsed into type / SHA256 fingerprint / comment / added by LAC."""
        from ..core.actions import sshkeys as SK
        r = runner_for(request).read("sshkey.read", {"user": name}, lang_of(request))
        text = r.steps[0].stdout if r.steps and r.status == "success" else ""
        return {"status": r.status, "message": r.message, "keys": SK.parse(text), "exists": bool(r.steps and r.steps[0].returncode == 0),
                "_source": [st_.display for st_ in r.steps]}

    @app.get("/api/users/{name}/sudo")
    def user_sudo(name: str, request: Request, sess=Depends(require)):
        """sudo -l -U NAME (root: helper locally, sudo -n remotely) + whether LAC wrote /etc/sudoers.d/lac-user-NAME."""
        from ..core.actions import sudo as SU
        ex = ex_for(request)
        with trace() as calls:
            lac = name in SU.lac_files(ex)
        r = runner_for(request).read("sudo.read", {"user": name}, lang_of(request))
        calls += [st_.display for st_ in r.steps]
        out = r.steps[0].stdout if r.steps and r.status == "success" else ""
        return {"status": r.status, "message": r.message, "output": out.strip(), "lac_file": lac, "path": SU.path(name), "_source": calls}

    @app.get("/api/users")
    def users(request: Request, sess=Depends(require)):
        ex = ex_for(request)
        def q():
            data = QA.list_users(ex, _lock_status(runner_for(request), lang_of(request)))
            data["shells"] = QA.shells(ex)
            data["groups"] = [g["name"] for g in QA.group_entries(ex)]
            return data
        return traced(q)

    @app.get("/api/groups")
    def groups(request: Request, sess=Depends(require)):
        ex = ex_for(request)
        def q():
            data = QA.list_groups(ex)
            data["users"] = [{"name": u["name"], "uid": u["uid"]} for u in QA.passwd_entries(ex)]
            return data
        return traced(q)

    # ------------------------------------------------------------------ files
    def _who(request):
        """(executor, account whose access is evaluated, its groups): the LAC user locally, the SSH account remotely."""
        ex = ex_for(request)
        user = ex.user if getattr(ex, "remote", False) else s.app_user
        return ex, user, set(ex.run(["id", "-nG", user]).stdout.split())

    @app.get("/api/files")
    def files(request: Request, path: str = "", hidden: bool = True, sess=Depends(require)):
        ex, user, groups_ = _who(request)
        if not path:
            u = QA.user(ex, user)
            path = u["home"] if u else "/"
        try:
            path = V.abs_path(path)
            return traced(QF.listing, ex, path, user, groups_, hidden)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        except FileNotFoundError:
            raise HTTPException(404, "not_found")
        except NotADirectoryError:
            raise HTTPException(400, "not_a_directory")
        except PermissionError:
            raise HTTPException(403, "permission_denied")

    @app.get("/api/files/detail")
    def file_detail(path: str, request: Request, sess=Depends(require)):
        ex, user, groups_ = _who(request)
        try:
            return traced(QF.detail, ex, V.abs_path(path), user, groups_)
        except (FileNotFoundError, V.ValidationError):
            raise HTTPException(404, "not_found")
        except PermissionError:
            raise HTTPException(403, "permission_denied")

    @app.get("/api/archive/list")
    def archive_list(path: str, request: Request, sess=Depends(require)):
        from ..core import archive_api as A
        from ..core.actions import archive as AR
        ex = ex_for(request)
        if getattr(ex, "remote", False):
            try:
                ms = AR.members(ex, V.abs_path(path))
                return {"path": path, "format": A.detect(path), "encrypted": any(m["encrypted"] for m in ms), "members": ms,
                        "aes": None, "_source": [f"python3 -c LIST_PY {path}  (zipfile/tarfile on {ex.target})"]}
            except V.ValidationError as e:
                return {"path": path, "format": A.detect(path), "encrypted": False, "members": [], "error": e.message}
        try:
            p = V.abs_path(path)
            enc = A.is_encrypted(p)
            return {"path": p, "format": A.detect(p), "encrypted": enc, "members": A.list_members(p),
                    "aes": A.zip_aes_report(p)[1] if A.detect(p) == "zip" and enc else None}
        except Exception as e:  # noqa: BLE001
            return {"path": path, "format": A.detect(path), "encrypted": True, "members": [], "error": str(e)}

    # ------------------------------------------------------------------ network & firewall
    @app.get("/api/network")
    def network(request: Request, sess=Depends(require)):
        return traced(QO.network, ex_for(request))

    @app.get("/api/network/connection/{uuid}")
    def network_conn(uuid: str, request: Request, sess=Depends(require)):
        try:
            V.conn_name(uuid)
        except V.ValidationError:
            raise HTTPException(400, "bad id")
        return traced(QO.connection, ex_for(request), uuid)

    @app.get("/api/network/netplan")
    def netplan(request: Request, sess=Depends(require)):
        r = runner_for(request).read("network.read_netplan", {}, lang_of(request))
        return {"status": r.status, "content": r.steps[0].stdout if r.steps else "", "message": r.message,
                "command": r.steps[0].display if r.steps else ""}

    @app.get("/api/firewall")
    def firewall(request: Request, sess=Depends(require)):
        def q():
            r = runner_for(request).read("firewall.read", {}, lang_of(request))
            data = QO.firewall(ex_for(request), r)
            data["read_status"] = r.status
            data["read_message"] = r.message
            data["read_commands"] = [x.display for x in r.steps]
            return data
        return traced(q)

    # ------------------------------------------------------------------ processes & ports
    @app.get("/api/processes")
    def processes(request: Request, sess=Depends(require)):
        return traced(QO.processes, ex_for(request))

    @app.get("/api/processes/{pid}")
    def process_detail(pid: int, request: Request, sess=Depends(require)):
        if not 0 < pid < 2 ** 22:
            raise HTTPException(400, "pid")
        return traced(QO.process_detail, ex_for(request), pid)

    @app.get("/api/ports")
    def ports(request: Request, sess=Depends(require)):
        def q():
            r = runner_for(request).read("storage.read_ports", {}, lang_of(request))
            return QO.ports(ex_for(request), r)
        return traced(q)

    # ------------------------------------------------------------------ services & logs
    @app.get("/api/services")
    def services(request: Request, sess=Depends(require)):
        ex = ex_for(request)
        return traced(lambda: {"items": QO.services(ex), "default_target": QO.default_target(ex)})

    @app.get("/api/services/{unit}")
    def service_detail(unit: str, request: Request, sess=Depends(require)):
        try:
            unit = V.unit(unit)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        return traced(QO.service_detail, ex_for(request), unit)

    @app.get("/api/logs")
    def logs(request: Request, unit: str = "", priority: str = "", since: str = "", until: str = "", q: str = "", lines: int = 200,
             kernel: bool = False, boot: bool = False, ident: str = "", sess=Depends(require)):
        try:
            unit = V.unit(unit) if unit else None
            if priority and priority not in QO.PRIORITIES:
                raise V.ValidationError("priority", "invalid")
            for name, val in (("since", since), ("until", until)):
                if val and not QO.SINCE_RE.match(val):
                    raise V.ValidationError(name, "use today, yesterday, -1h, -30min, YYYY-MM-DD [HH:MM]")
            if q:
                V.safe_text(q, "q", 200)
            if ident and not re.fullmatch(r"[A-Za-z0-9_.@-]{1,64}", ident):
                raise V.ValidationError("ident", "invalid")
        except V.ValidationError as e:
            raise HTTPException(400, f"{e.field}: {e.message}")
        return traced(QO.journal, ex_for(request), unit, priority or None, since or None, until or None, q or None, lines,
                      kernel, boot, ident or None)

    @app.get("/api/packages/sources")
    def package_sources(request: Request, sess=Depends(require)):
        """APT sources: /etc/apt/sources.list, sources.list.d/*.list (one-line) and *.sources (deb822)."""
        from ..core.queries import aptsrc
        return traced(aptsrc.sources, ex_for(request))

    @app.get("/api/sysconf/sysctl")
    def sysconf_sysctl(request: Request, sess=Depends(require), q: str = ""):
        """Live kernel parameters (/proc/sys) with every boot-time file that sets them (sysctl.d order); q searches sysctl -a -N."""
        from ..core.actions import sysconf as SC
        if q and not SC.KEY_RE.fullmatch(q.replace("/", ".")):
            raise HTTPException(400, "bad query")
        return traced(SC.state, ex_for(request), q.replace("/", "."))

    @app.get("/api/sysconf/time")
    def sysconf_time(request: Request, sess=Depends(require)):
        """timedatectl show + date (local and UTC) + timedatectl list-timezones."""
        from ..core.actions import sysconf as SC
        ex = ex_for(request)
        return traced(lambda: {**SC.tz_state(ex), "zones": SC.zones(ex)})

    @app.get("/api/logs/logins")
    def logs_logins(request: Request, sess=Depends(require), n: int = 100):
        """last (wtmp, readable by all) + lastb (btmp, root: helper locally, sudo -n remotely), parsed; failed logins summed per
        source address and per user."""
        from collections import Counter
        from ..core.actions import logins as LI
        n = max(1, min(n, 1000))
        ex = ex_for(request)
        with trace() as calls:
            last = LI.parse(ex.run(["last", *LI.ARGS, "-n", str(n)]).stdout)
        r = runner_for(request).read("logins.failed", {"count": n}, lang_of(request))
        calls += [st_.display for st_ in r.steps]
        failed = LI.parse(r.steps[0].stdout) if r.status == "success" and r.steps else {"rows": [], "since": None}
        return {"last": last, "failed": failed, "failed_status": {"status": r.status, "message": r.message},
                "by_host": Counter(x["host"] for x in failed["rows"]).most_common(8),
                "by_user": Counter(x["user"] for x in failed["rows"]).most_common(8), "_source": calls}

    @app.get("/api/logs/maint")
    def logs_maint(request: Request, sess=Depends(require)):
        from ..core.actions import logs as LG
        return traced(LG.status, ex_for(request))

    @app.get("/api/logs/files")
    def log_files(request: Request, sess=Depends(require)):
        return traced(QO.log_files, ex_for(request))

    @app.get("/api/logs/file")
    def log_file(path: str, request: Request, lines: int = 300, q: str = "", sess=Depends(require)):
        try:
            p = V.abs_path(path)
            if not p.startswith("/var/log/"):
                raise V.ValidationError("path", "only /var/log")
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        def read():
            r = ex_for(request).run(["tail", "-n", str(max(1, min(lines, 5000))), "--", p])
            text = r.stdout
            if q:
                text = "\n".join(l for l in text.splitlines() if q.lower() in l.lower())
            return {"path": p, "content": text, "error": r.stderr.strip(), "returncode": r.returncode}
        return traced(read)

    # ------------------------------------------------------------------ packages
    @app.get("/api/packages/installed")
    def pkg_installed(request: Request, sess=Depends(require)):
        return traced(QO.installed_packages, ex_for(request))

    @app.get("/api/packages/search")
    def pkg_search(q: str, request: Request, sess=Depends(require)):
        if not re.fullmatch(r"[A-Za-z0-9+.\-]{2,64}", q):
            raise HTTPException(400, "2-64 chars: letters, digits, + . -")
        return traced(QO.search_packages, ex_for(request), q)

    @app.get("/api/packages/upgradable")
    def pkg_upgradable(request: Request, sess=Depends(require)):
        return traced(QO.upgradable, ex_for(request))

    @app.get("/api/packages/owner")
    def pkg_owner(path: str, request: Request, sess=Depends(require)):
        if not path.startswith("/") or "\x00" in path or len(path) > 1024:
            raise HTTPException(400, "absolute path")
        return traced(QO.package_owner, ex_for(request), path)

    @app.get("/api/packages/info/{name}")
    def pkg_info(name: str, request: Request, sess=Depends(require)):
        try:
            name = V.package(name)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        return traced(QO.package_detail, ex_for(request), name)

    # ------------------------------------------------------------------ scheduler
    @app.get("/api/cron/timers")
    def cron_timers(request: Request, sess=Depends(require)):
        from ..core.actions import timers as TM
        return traced(lambda: {"items": TM.timers(ex_for(request))})

    @app.get("/api/cron/calendar")
    def cron_calendar(expr: str, request: Request, sess=Depends(require)):
        from ..core.actions import timers as TM
        if len(expr) > 100 or not re.fullmatch(r"[A-Za-z0-9 *:,./~+-]+", expr):
            raise HTTPException(400, "calendar expression")
        return traced(TM.calendar, ex_for(request), expr)

    @app.get("/api/cron/at")
    def cron_at(request: Request, sess=Depends(require)):
        from ..core.actions import scheduler as SC
        ex = ex_for(request)
        return traced(lambda: {"installed": ex.which("at") is not None, "active": ex.run(["systemctl", "is-active", "atd"]).stdout.strip(),
                               "jobs": SC.at_jobs(ex) if ex.which("at") else []})

    @app.get("/api/cron")
    def cron(request: Request, user: str = "", sess=Depends(require)):
        lang = lang_of(request)
        ex = ex_for(request)
        me = ex.user if getattr(ex, "remote", False) else s.app_user
        user = user or me
        try:
            V.name(user, "user")
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        def q():
            if user == me:
                r = ex.run(["crontab", "-l"])
                text, status, msg = (r.stdout if r.returncode == 0 else ""), "success", ""
            else:
                rr = runner_for(request).read("cron.read", {"user": user}, lang)
                text = rr.steps[0].stdout if rr.steps else ""
                status, msg = rr.status, rr.message
            return {"user": user, "entries": QO.parse_crontab(text, lang), "raw": text, "status": status, "message": msg,
                    "users": [u["name"] for u in QA.passwd_entries(ex)], "me": me}
        return traced(q)

    @app.get("/api/cron/system")
    def cron_system(request: Request, sess=Depends(require)):
        return traced(QO.system_cron, ex_for(request), lang_of(request))

    @app.post("/api/cron/describe")
    def cron_describe(body: dict, request: Request, sess=Depends(require)):
        expr = str(body.get("expr", ""))
        try:
            cronexpr.validate(expr)
            return {"ok": True, "description": cronexpr.describe(expr, lang_of(request)), "next": cronexpr.next_runs(expr, 5)}
        except cronexpr.CronError as e:
            return {"ok": False, "error": str(e)}

    # ------------------------------------------------------------------ storage
    @app.get("/api/storage")
    def storage(request: Request, sess=Depends(require)):
        return traced(QO.storage, ex_for(request))

    def _listdir(ex, path):
        try:
            return [e["name"] for e in ex.list_dir(path)]
        except OSError:
            return []

    def _read(ex, path):
        try:
            return ex.read_text(path)
        except OSError:
            return ""

    @app.get("/api/infra")
    def infra_status(request: Request, sess=Depends(require)):
        """Infrastructure services: package (dpkg-query), unit (systemctl show), listening ports (ss) — on the target."""
        from ..core.actions import infra as IN
        ex, lang = ex_for(request), lang_of(request)
        r = runner_for(request).read("infra.sockets", {}, lang)     # root: socket owners (helper locally, sudo -n remotely)
        ss_text = r.steps[0].stdout if r.status == "success" and r.steps else None
        out = traced(IN.status, ex, ss_text)
        out["_source"] = [st_.display for st_ in r.steps] + out.get("_source", [])
        return out

    @app.get("/api/infra/ssh")
    def infra_ssh(request: Request, user: str = "", sess=Depends(require)):
        """SSH/SFTP: effective settings (sshd -T as root), Match blocks from sshd_config(.d), ChrootDirectory ownership check."""
        from ..core.actions import infra as IN
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            files = ["/etc/ssh/sshd_config"] + sorted(f"/etc/ssh/sshd_config.d/{n}" for n in _listdir(ex, "/etc/ssh/sshd_config.d") if n.endswith(".conf"))
            text = "\n".join(_read(ex, f) for f in files)
        from ..core import managed as MG
        out = {"files": files, "match": IN.parse_match(text),
               "lac": {k[len("sftp-"):]: IN.parse_match(v)[0]["settings"] for k, v in MG.blocks(_read(ex, "/etc/ssh/sshd_config")).items()
                       if k.startswith("sftp-") and IN.parse_match(v)}}
        r = runner_for(request).read("ssh.effective", {"user": user}, lang)
        calls += [st_.display for st_ in r.steps]
        out["effective"] = IN.parse_sshd_T(r.steps[0].stdout) if r.status == "success" and r.steps else {}
        if r.status != "success":
            out["error"] = {"status": r.status, "message": r.message}
        with trace() as more:
            chroots = {b["settings"].get("ChrootDirectory") for b in out["match"]} | {out["effective"].get("chrootdirectory")}
            u = QA.user(ex, user) if user else None      # sshd expands %u / %h per login; check that user's real path
            expand = lambda p: p.replace("%u", u["name"]).replace("%h", u["home"]).replace("%%", "%") if u else p
            out["chroot"] = {p: IN.chroot_problems(ex, expand(p)) for p in chroots if p and p != "none" and "%" not in expand(p)}
        out["sftp"] = bool(IN.SFTP_RE.search(out["effective"].get("subsystem", "")))
        from ..core.actions import sshd as SD
        out["lac_settings"] = {k[len("set-"):]: v.split(None, 1)[1].strip() for k, v in MG.blocks(_read(ex, SD.DROPIN)).items()
                               if k.startswith("set-") and len(v.split(None, 1)) == 2}
        out["setting_choices"] = {k: (v if isinstance(v, list) else list(v)) for k, v in SD.SETTINGS.items()}
        out["_source"] = calls + more
        return out

    @app.get("/api/infra/nfs")
    def infra_nfs(request: Request, sess=Depends(require)):
        """NFS: exports in /etc/exports + /etc/exports.d (LAC blocks marked), what exportfs -v really exports (root),
        NFS client connections on 2049 (ss) and NFS mounts on this machine (findmnt)."""
        from ..core import managed as MG
        from ..core.actions import nfs as NF
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            files = ["/etc/exports"] + sorted(f"/etc/exports.d/{n}" for n in _listdir(ex, "/etc/exports.d") if n.endswith(".exports"))
            configured = []
            for f in files:
                text = _read(ex, f)
                lac = {b.split("\n")[0].split()[0] for b in MG.blocks(text).values() if b.strip()}
                configured += [{**e, "file": f, "lac": e["path"] in lac and f == NF.LAC_FILE} for e in NF.parse_exports_file(text)]
            peers = sorted({ln.split()[-1].rsplit(":", 1)[0].strip("[]") for ln in ex.run(["ss", "-Htn", "state", "established", "( sport = :2049 )"]).stdout.splitlines() if ln.strip()})
            mounts = ex.run(["findmnt", "-J", "-t", "nfs,nfs4", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"]).stdout
        out = {"installed": ex.which("exportfs") is not None, "configured": configured, "peers": peers,
               "mounts": (json.loads(mounts).get("filesystems", []) if mounts.strip() else []), "active": []}
        if out["installed"]:
            r = runner_for(request).read("nfs.read", {}, lang)
            calls += [st_.display for st_ in r.steps]
            out["active"] = NF.parse_exportfs(r.steps[0].stdout) if r.status == "success" and r.steps else []
            if r.status != "success":
                out["error"] = {"status": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/infra/samba")
    def infra_samba(request: Request, sess=Depends(require)):
        """Samba: effective shares (testparm -s), which are LAC blocks in smb.conf, users (pdbedit -L) and open
        connections (smbstatus -S), both as root."""
        from ..core import managed as MG
        from ..core.actions import samba as SB
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            installed = ex.which("testparm") is not None
            shares = SB.parse_testparm(ex.run(["testparm", "-s", "--suppress-prompt"]).stdout) if installed else {}
            lac = {k.split(" ", 1)[1] for k in MG.blocks(_read(ex, SB.CONF)) if k.startswith("samba ")} if installed else set()
        out = {"installed": installed, "global": shares.pop("global", {}), "lac": sorted(lac), "users": [], "connections": [],
               "shares": [{"name": k, **v} for k, v in shares.items()]}
        if installed:
            r = runner_for(request).read("samba.read", {}, lang)
            calls += [st_.display for st_ in r.steps]
            if r.status == "success" and len(r.steps) == 2:
                out["users"] = SB.parse_pdbedit(r.steps[0].stdout)
                out["connections"] = SB.parse_smbstatus_shares(r.steps[1].stdout)
            else:
                out["error"] = {"status": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/infra/dns")
    def infra_dns(request: Request, sess=Depends(require)):
        """BIND9: zones from named-checkconf -p, records of each primary zone from named-checkzone -D (as BIND loads
        them), LAC-added records = LAC blocks in the zone file."""
        from ..core import managed as MG
        from ..core.actions import dns as DN
        ex = ex_for(request)
        with trace() as calls:
            installed = ex.which("named") is not None or ex.which("named-checkconf") is not None
            r = ex.run(["named-checkconf", "-p"]) if installed else None
            zones = DN.parse_zones(r.stdout) if r is not None and r.returncode == 0 else []
            for z in zones:
                z["builtin"] = z["file"] in DN.BUILTIN or not DN.primary(z["type"])
                z["lac"] = z["file"] == DN.zone_file(z["zone"])
                if z["builtin"] or not z["file"]:
                    continue
                d = ex.run(["named-checkzone", "-D", "-o", "-", z["zone"], z["file"]])
                z["records"] = DN.parse_dump(d.stdout)
                z["check"] = {"ok": d.returncode == 0, "output": (d.stderr or "").strip()[-400:]}
                try:
                    z["lac_records"] = [k[3:] for k in MG.blocks(ex.read_text(z["file"]), ";") if k.startswith("rr ")]
                except OSError:
                    z["lac_records"] = []
        out = {"installed": installed, "zones": zones, "error": (r.stderr.strip()[-400:] if r is not None and r.returncode else None),
               "_source": calls}
        return out

    @app.get("/api/infra/dns/query")
    def infra_dns_query(request: Request, name: str, type: str = "A", server: str = "127.0.0.1", sess=Depends(require)):
        """Real DNS query from the selected server: dig @SERVER NAME TYPE (no recursion flag change)."""
        from ..core.actions import dns as DN
        import ipaddress as _ip
        if type not in DN.TYPES + ["SOA", "ANY"] or not DN.HOST_RE.fullmatch(name.strip(".") + ".") and not re.fullmatch(r"[0-9.:a-fA-F]+", name):
            raise HTTPException(400, "invalid name or type")
        try:
            _ip.ip_address(server)
        except ValueError:
            if not DN.HOST_RE.fullmatch(server):
                raise HTTPException(400, "invalid server")
        argv = ["dig", f"@{server}", name, type, "+nocmd", "+noquestion", "+nostats", "+noadditional", "+time=2", "+tries=1"]
        if re.fullmatch(r"[0-9.:a-fA-F]+", name) and type == "PTR":
            argv = ["dig", f"@{server}", "-x", name, "+nocmd", "+noquestion", "+nostats", "+noadditional", "+time=2", "+tries=1"]
        with trace() as calls:
            r = ex_for(request).run(argv)
        return {**DN.parse_dig(r.stdout), "raw": r.stdout[-3000:], "returncode": r.returncode, "_source": calls}

    @app.get("/api/infra/time")
    def infra_time(request: Request, sess=Depends(require)):
        """Time sync: timedatectl show, the active NTP daemon, timesyncd status or chrony sources/tracking (no root needed),
        configured allow lines and LAC blocks, and whether 123/udp is open."""
        from ..core import managed as MG
        from ..core.actions import timesync as TS
        ex = ex_for(request)
        with trace() as calls:
            show = TS.parse_kv(ex.run(["timedatectl", "show"]).stdout)
            act = {u: ex.run(["systemctl", "is-active", u]).stdout.strip() for u in ("chrony", "systemd-timesyncd")}
            daemon = next((u for u, s_ in act.items() if s_ == "active"), None)
            out = {"show": show, "daemon": daemon, "units": act, "chrony_installed": ex.which("chronyc") is not None,
                   "port123": bool(ex.run(["ss", "-Hlun", "sport = :123"]).stdout.strip())}
            if daemon == "systemd-timesyncd":
                out["timesync"] = TS.parse_kv(ex.run(["timedatectl", "timesync-status"]).stdout)
            if daemon == "chrony":
                out["sources"] = TS.parse_sources(ex.run(["chronyc", "-N", "-c", "sources"]).stdout)
                out["tracking"] = TS.parse_tracking(ex.run(["chronyc", "-c", "tracking"]).stdout)
                files = ["/etc/chrony/chrony.conf"] + [f"/etc/chrony/conf.d/{n}" for n in sorted(_listdir(ex, "/etc/chrony/conf.d")) if n.endswith(".conf")]
                out["allow"] = [ln.split(None, 1)[1].strip() if " " in ln.strip() else "all" for f in files for ln in _read(ex, f).splitlines() if ln.strip().startswith("allow")]
                out["lac_sources"] = [k[4:] for k in MG.blocks(_read(ex, TS.SOURCES))]
                out["lac_allow"] = [k[10:] for k in MG.blocks(_read(ex, TS.CONFD))]
        out["_source"] = calls
        return out

    @app.get("/api/infra/dhcp")
    def infra_dhcp(request: Request, sess=Depends(require)):
        """ISC DHCP: dhcpd.conf (subnets, reservations; LAC blocks marked), INTERFACESv4, dhcpd -t, lease database,
        the server's IPv4 interfaces and which one carries the default route."""
        from ..core import managed as MG
        from ..core.actions import dhcp as DH
        ex = ex_for(request)
        with trace() as calls:
            installed = ex.which("dhcpd") is not None
            conf = _read(ex, DH.CONF)
            ifaces = []
            try:
                for i in json.loads(ex.run(["ip", "-j", "-4", "addr"]).stdout or "[]"):
                    for a_ in i.get("addr_info", []):
                        ifaces.append({"name": i["ifname"], "cidr": f"{a_['local']}/{a_['prefixlen']}"})
            except ValueError:
                pass
            out = {"installed": installed, **DH.parse_conf(conf), "interfaces": DH.parse_interfaces(_read(ex, DH.DEFAULTS)),
                   "lac": [k for k in MG.blocks(conf)], "leases": DH.parse_leases(_read(ex, DH.LEASES)), "ifaces": ifaces,
                   "default_ifaces": sorted(DH.default_ifaces(ex)),
                   "active": ex.run(["systemctl", "is-active", "isc-dhcp-server"]).stdout.strip()}
            if installed:
                t_ = ex.run(["dhcpd", "-t", "-4", "-cf", DH.CONF])
                out["check"] = {"ok": t_.returncode == 0, "output": (t_.stdout + t_.stderr).strip()[-600:]}
        for sn in out["subnets"]:
            net = __import__("ipaddress").IPv4Network(sn["subnet"])
            sn["iface"] = next((i["name"] for i in ifaces if __import__("ipaddress").IPv4Interface(i["cidr"]).network == net), None)
            sn["lac"] = f"dhcp subnet {sn['iface']}" in out["lac"]
        for hst in out["hosts"]:
            hst["lac"] = f"dhcp host {hst['name']}" in out["lac"]
        out["_source"] = calls
        return out

    @app.get("/api/infra/nginx")
    def infra_nginx(request: Request, sess=Depends(require)):
        """Nginx: server blocks from nginx -T (root; every loaded file), sites-available / sites-enabled, LAC sites."""
        from ..core.actions import web as WB
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            avail = sorted(_listdir(ex, WB.AVAIL))
            enabled = sorted(_listdir(ex, WB.ENABLED))
        out = {"installed": ex.which("nginx") is not None, "available": avail, "enabled": enabled, "servers": [], "check": None}
        if out["installed"]:
            r = runner_for(request).read("web.nginx_dump", {}, lang)
            calls += [st_.display for st_ in r.steps]
            if r.steps:
                dump = r.steps[0]
                out["servers"] = WB.parse_servers(dump.stdout)
                out["check"] = {"ok": dump.returncode == 0, "output": dump.stderr.strip()[-600:]}
            if r.status not in ("success",) and not r.steps:
                out["error"] = {"status": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/infra/apache")
    def infra_apache(request: Request, sess=Depends(require)):
        """Apache: virtual hosts Apache really loaded (apache2ctl -S, root), per file DocumentRoot / ProxyPass / Listen, LAC sites."""
        from ..core.actions import apache as AP
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            avail = sorted(_listdir(ex, AP.AVAIL))
            enabled = sorted(_listdir(ex, AP.ENABLED))
        out = {"installed": ex.which("apache2ctl") is not None, "available": avail, "enabled": enabled, "vhosts": [], "check": None}
        if out["installed"]:
            r = runner_for(request).read("apache.vhosts", {}, lang)
            calls += [st_.display for st_ in r.steps]
            if r.steps:
                st_ = r.steps[0]
                out["check"] = {"ok": st_.returncode == 0, "output": st_.stderr.strip()[-600:]}
                with trace() as more:
                    for v in AP.parse_vhosts(st_.stdout):
                        text = _read(ex, v["file"]) or ""
                        out["vhosts"].append({**v, **AP.site_info(text), "lac": AP.is_lac(text)})
                calls += more
            elif r.status != "success":
                out["error"] = {"status": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/infra/mariadb")
    def infra_mariadb(request: Request, sess=Depends(require)):
        from ..core.actions import web as WB
        ex, lang = ex_for(request), lang_of(request)
        out = {"installed": ex.which("mariadb") is not None}
        if out["installed"]:
            r = runner_for(request).read("db.mariadb_read", {}, lang)
            rows = [[ln.split("\t") for ln in st_.stdout.splitlines() if ln] for st_ in r.steps]
            if r.status == "success" and len(rows) == len(WB.MARIADB_SQL):
                out.update({"version": rows[0][0][0] if rows[0] else None, "databases": [x[0] for x in rows[1]],
                            "users": [{"user": x[0], "host": x[1]} for x in rows[2] if len(x) > 1],
                            "variables": {x[0]: x[1] for x in rows[3] if len(x) > 1}, "status": {x[0]: x[1] for x in rows[4] if len(x) > 1},
                            "grants": [{"user": x[0], "host": x[1], "db": x[2], "level": x[3]} for x in rows[5] if len(x) > 3]})
            else:
                out["error"] = {"status": r.status, "message": r.message or next((st_.stderr for st_ in r.steps if st_.returncode), "")}
            out["_source"] = [st_.display for st_ in r.steps]
        return out

    @app.get("/api/infra/tomcat")
    def infra_tomcat(request: Request, sess=Depends(require)):
        ex = ex_for(request)
        with trace() as calls:
            names = set(_listdir(ex, "/var/lib/tomcat9/webapps"))
            active = ex.run(["systemctl", "is-active", "tomcat9"]).stdout.strip() if ex.exists("/var/lib/tomcat9") else None
        apps = sorted({n[:-4] if n.endswith(".war") else n for n in names})
        return {"installed": ex.exists("/var/lib/tomcat9"), "active": active,
                "webapps": [{"name": n, "war": f"{n}.war" in names, "unpacked": n in names} for n in apps], "_source": calls}

    @app.get("/api/infra/http")
    def infra_http(request: Request, url: str, host: str = "", sess=Depends(require)):
        """A real HTTP request made FROM the selected server (curl): status, time, server header, where it connected."""
        from ..core.actions import web as WB
        if not WB.URL_RE.fullmatch(url) or (host and not WB.SERVER_NAME_RE.fullmatch(host)):
            raise HTTPException(400, "invalid url or host")
        argv = ["curl", "-sS", "-o", "/dev/null", "-D", "-", "-m", "5", "-w", "\nLAC %{http_code} %{time_total} %{remote_ip}:%{remote_port}"]
        if host:
            argv += ["-H", f"Host: {host}"]
        with trace() as calls:
            r = ex_for(request).run(argv + [url])
        m = re.search(r"^LAC (\d{3}) ([\d.]+) (\S*)$", r.stdout, re.M)
        server = re.search(r"^Server: (.+?)\r?$", r.stdout, re.M | re.I)
        return {"ok": bool(m) and m.group(1) != "000", "code": int(m.group(1)) if m else 0, "seconds": float(m.group(2)) if m else None,
                "connected": m.group(3) if m else None, "server": server.group(1) if server else None,
                "error": r.stderr.strip()[-300:], "_source": calls}

    @app.get("/api/storage/quota")
    def storage_quota(request: Request, sess=Depends(require)):
        """Disk quota: mounts with their quota options (findmnt) + quotaon -p / repquota per quota mount (root)."""
        from ..core.actions import quota as QT
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            out = {"installed": ex.which("repquota") is not None, "mounts": QT.mounts(ex), "quota": {}}
            now = ex.run(["date", "+%s"]).stdout.strip()
            out["now"] = int(now) if now.isdigit() else None       # target clock, for grace times
        if out["installed"] and any(m["quota_opts"] for m in out["mounts"]):
            r = runner_for(request).read("quota.read", {}, lang)
            calls += [st_.display for st_ in r.steps]
            if r.status == "success":
                out["quota"] = QT.parse_read(r.steps, out["mounts"])
            else:
                out["error"] = {"status": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/storage/swap")
    def storage_swap(request: Request, sess=Depends(require)):
        """Swap: swapon --show (kernel), /etc/fstab swap lines (boot), /proc/meminfo, vm.swappiness."""
        from ..core.actions import swap as SW
        with trace() as calls:
            out = SW.state(ex_for(request))
        out["_source"] = calls
        return out

    @app.get("/api/storage/volumes")
    def storage_volumes(request: Request, sess=Depends(require)):
        """RAID (/proc/mdstat, md(4)) + LVM (pvs/vgs/lvs as root: helper locally, sudo -n remotely) + lsblk tree."""
        from ..core.actions import lvm_raid as LR
        ex, lang = ex_for(request), lang_of(request)
        with trace() as calls:
            out = {"raid": LR.mdstat(ex), "mdadm": ex.which("mdadm") is not None, "lvm": {"installed": ex.which("pvs") is not None}}
            uu, conf = LR.md_uuids(ex), LR.conf_uuids(ex)
            for arr in out["raid"]:
                arr["uuid"] = uu.get(arr["path"])
                arr["in_conf"] = bool(arr["uuid"]) and arr["uuid"] in conf
            out["devices"] = QO.storage(ex)["devices"]
            out["candidates"] = LR.candidates(LR.lsblk(ex))
        if out["lvm"]["installed"]:
            r = runner_for(request).read("lvm.read", {}, lang)
            calls += [st_.display for st_ in r.steps]
            if r.status == "success":
                out["lvm"] = LR.parse_lvm(r.steps)
            else:
                out["lvm"] = {"installed": True, "error": r.status, "message": r.message}
        out["_source"] = calls
        return out

    @app.get("/api/luks/dump")
    def luks_dump(device: str, request: Request, sess=Depends(require)):
        r = runner_for(request).read("luks.dump", {"device": device}, lang_of(request))
        return {"status": r.status, "message": r.message, "output": r.steps[0].stdout if r.steps else "",
                "command": r.steps[0].display if r.steps else ""}

    # ------------------------------------------------------------------ backups
    @app.get("/api/backups")
    def backups(request: Request, dir: str = "", sess=Depends(require)):
        import json as _json
        ex = ex_for(request)
        u = QA.user(ex, ex.user if getattr(ex, "remote", False) else s.app_user)
        d = V.abs_path(dir) if dir else f"{u['home'] if u else '/tmp'}/LAC-Backups"
        def q():
            items = []
            if ex.is_dir(d):
                for e in ex.list_dir(d):
                    if e["name"].endswith(".lac.json"):
                        try:
                            m = _json.loads(ex.read_text(e["path"]))
                            m["manifest_path"] = e["path"]
                            m["archive_path"] = e["path"][: -len(".lac.json")]
                            m["archive_exists"] = ex.exists(m["archive_path"])
                            items.append(m)
                        except (ValueError, OSError):
                            pass
            items.sort(key=lambda m: m.get("created", ""), reverse=True)
            return {"dir": d, "exists": ex.is_dir(d), "backups": items}
        return traced(q)

    # ------------------------------------------------------------------ audit & guide
    @app.get("/api/audit")
    def audit_list(limit: int = 200, offset: int = 0, area: str = "", status: str = "", q: str = "", sess=Depends(require)):
        rows = st.audit.query(min(limit, 1000), offset, area or None, status or None, q or None)
        return {"items": rows, "stats": st.audit.stats()}

    @app.get("/api/audit/{audit_id}")
    def audit_get(audit_id: int, sess=Depends(require)):
        row = st.audit.get(audit_id)
        if not row:
            raise HTTPException(404, "not found")
        return row

    @app.get("/api/guide")
    def guide_list(request: Request, sess=Depends(require)):
        return guide.build(lang_of(request))

    @app.get("/api/security")
    def security_assurance(sess=Depends(require)):
        """Security & Trust Center: stored assurance evidence only (read-only; never runs a scanner)."""
        from . import assurance
        return assurance.assurance()

    # ------------------------------------------------------------------ servers (Phase 4 inventory)
    def _server(sid) -> dict:
        srv = st.inventory.get(sid)
        if not srv:
            raise HTTPException(404, "unknown server")
        return srv

    def _audit_inventory(action, title, srv, actor, message="", steps=(), status="success"):
        res = ActionResult(action=action, status=status, target=srv["name"] if srv else "local", title=title,
                           args={k: srv[k] for k in ("name", "host", "port", "user", "role")} if srv else {},
                           message=message, steps=list(steps))
        return st.audit.record(res, "servers", actor, "web", [])

    @app.get("/api/topology")
    def topology(sess=Depends(require)):
        return QT.configured(st.inventory.list())

    @app.post("/api/topology/check")
    def topology_check(body: dict, sess=Depends(require)):
        """Real TCP connects, each run ON the source machine (manager for Client, SSH for a server)."""
        try:
            ports = {k: V.int_range(v, 1, 65535, f"port {k}") for k, v in (body.get("ports") or {}).items() if k in QT.TIERS and v}
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        return QT.check(st.inventory.list(), ports,
                        lambda src: st.executor if src == "client" else RM.SSHExecutor(src, st.inventory, st.executor))

    @app.get("/api/servers")
    def servers_list(sess=Depends(require)):
        info = QS.static_info(st.executor)
        return {"items": st.inventory.list(), "roles": ROLES,
                "local": {"name": info["hostname"], "os": info["os"], "user": s.app_user},
                "manager": {"public_key": st.inventory.public_key(), "key_path": str(st.inventory.key_path),
                            "known_hosts": str(st.inventory.known_hosts), "inventory_file": str(st.inventory.inventory_file),
                            "ansible_cfg": str(st.inventory.ansible_cfg), "ansible_bin": st.inventory.ansible_bin}}

    @app.post("/api/servers")
    def servers_add(body: dict, sess=Depends(require)):
        try:
            srv = st.inventory.add(body)
        except V.ValidationError as e:
            raise HTTPException(400, f"{e.field}: {e.message}")
        _audit_inventory("server.add", f"Register server {srv['name']}", srv, sess["username"],
                         "Registered only: not tested and no host key trusted yet.")
        return srv

    @app.post("/api/servers/key")
    def servers_key(request: Request, sess=Depends(require)):
        if st.inventory.public_key():
            return {"status": "no_change", "public_key": st.inventory.public_key()}
        argv = ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"lac@{QS.static_info(st.executor)['hostname']}",
                "-f", str(st.inventory.key_path)]
        r = st.executor.run(argv)
        res = ActionResult(action="server.keygen", status="success" if r.ok else "failed", title="Create LAC SSH key",
                           steps=[r], message=r.stderr.strip())
        res.audit_id = st.audit.record(res, "servers", sess["username"], "web", [])
        d = res.to_dict()
        d["public_key"] = st.inventory.public_key()
        return d

    @app.post("/api/servers/test")
    def servers_test_many(body: dict, request: Request, sess=Depends(require)):
        from concurrent.futures import ThreadPoolExecutor
        srvs = [_server(i) for i in (body.get("ids") or [])][:50]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda x: RM.test_server(st.inventory, x, lang_of(request), st.executor), srvs))
        for r in results:
            r.audit_id = st.audit.record(r, "servers", sess["username"], "web", [])
        return {"results": [r.to_dict() for r in results]}

    @app.post("/api/servers/{sid}/update")
    def servers_update(sid: int, body: dict, sess=Depends(require)):
        _server(sid)
        try:
            srv = st.inventory.update(sid, body)
        except V.ValidationError as e:
            raise HTTPException(400, f"{e.field}: {e.message}")
        _audit_inventory("server.update", f"Update server {srv['name']}", srv, sess["username"])
        return srv

    @app.post("/api/servers/{sid}/delete")
    def servers_delete(sid: int, sess=Depends(require)):
        srv = st.inventory.delete(_server(sid)["id"])
        _audit_inventory("server.delete", f"Remove server {srv['name']}", srv, sess["username"],
                         "Removed from LAC inventory and known_hosts. Nothing was changed on the server itself.")
        return {"ok": True}

    def _scan(srv):
        r = st.executor.run(["ssh-keyscan", "-T", "5", "-p", str(srv["port"]), "--", srv["host"]], timeout=20)
        return r, parse_keyscan(r.stdout)

    @app.post("/api/servers/{sid}/hostkey/scan")
    def servers_scan(sid: int, sess=Depends(require)):
        srv = _server(sid)
        r, keys = _scan(srv)
        trusted = set(srv["host_keys"].splitlines())
        for k in keys:
            k["trusted"] = k["line"] in trusted
        return {"step": r.to_dict(), "keys": keys, "changed": bool(trusted) and not any(k["trusted"] for k in keys)}

    @app.post("/api/servers/{sid}/hostkey/trust")
    def servers_trust(sid: int, body: dict, sess=Depends(require)):
        srv = _server(sid)
        want = {str(x) for x in body.get("fingerprints") or []}
        r, keys = _scan(srv)        # re-scan: trust only keys that still match what the admin compared
        lines = [k["line"] for k in keys if k["fingerprint"] in want]
        if not want or not lines:
            raise HTTPException(409, "fingerprint_mismatch")
        st.inventory.set_host_keys(srv["id"], lines)
        aid = _audit_inventory("server.trust_hostkey", f"Trust host key of {srv['name']}", srv, sess["username"],
                               "Trusted: " + ", ".join(sorted(want)), [r])
        return {"ok": True, "trusted": len(lines), "audit_id": aid}

    @app.post("/api/servers/{sid}/test")
    def servers_test(sid: int, request: Request, sess=Depends(require)):
        res = RM.test_server(st.inventory, _server(sid), lang_of(request), st.executor)
        res.audit_id = st.audit.record(res, "servers", sess["username"], "web", [])
        return res.to_dict()

    # ------------------------------------------------------------------ terminal
    @app.post("/api/terminal/ticket")
    def terminal_ticket(body: dict, request: Request, sess=Depends(require)):
        key = f"terminal|{sess['username']}"
        if st.auth.locked_for(key):
            raise HTTPException(429, f"locked:{st.auth.locked_for(key)}")
        if not st.auth.check_password(sess["username"], str(body.get("password", ""))):
            st.auth.register_failure(key)
            raise HTTPException(403, "invalid password")
        st.auth.clear_failures(key)
        return {"ticket": st.auth.issue_ticket(request.cookies.get(COOKIE))}

    @app.websocket("/ws/terminal")
    async def ws_terminal(ws: WebSocket):
        from .terminal import terminal_session
        token = ws.cookies.get(COOKIE)
        sess = st.auth.get_session(token)
        origin = ws.headers.get("origin", "")
        host = ws.headers.get("host", "")
        if not sess or host not in allowed_hosts or origin not in (f"http://{host}", f"https://{host}"):
            await ws.close(code=4401)
            return
        await ws.accept()
        try:
            ticket = await asyncio.wait_for(ws.receive_text(), timeout=5)
        except WebSocketDisconnect:
            return
        except asyncio.TimeoutError:
            await ws.close(code=4401)
            return
        if not st.auth.redeem_ticket(ticket, token) or not st.auth.get_session(token):
            await ws.close(code=4401)
            return
        info = QA.user(st.executor, s.app_user) or {}
        target = ws.query_params.get("target", "local")
        srv = st.inventory.get(target) if target != "local" else None
        if target != "local" and not srv:
            await ws.close(code=4404)
            return
        await terminal_session(ws, st, info, sess["username"], RM.SSHExecutor(srv, st.inventory, st.executor) if srv else None)

    # ------------------------------------------------------------------ static SPA
    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


