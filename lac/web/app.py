"""LAC web application (FastAPI + uvicorn). Routes only orchestrate: every system read goes
through lac.core.queries (executor) and every change through lac.core.runner (registry)."""
from __future__ import annotations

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
from ..core.queries import accounts as QA
from ..core.queries import files as QF
from ..core.queries import ops as QO
from ..core.queries import system as QS
from ..core.rollback import RollbackManager
from ..core.runner import Runner, core_version
from .auth import AuthStore, password_problem

STATIC = Path(__file__).resolve().parent.parent / "static"
COOKIE = "lac_session"


@dataclass
class State:
    settings: Settings
    executor: LocalExecutor
    audit: AuditLog
    auth: AuthStore
    runner: Runner
    sampler: QS.Sampler
    rollbacks: RollbackManager


def create_app(s: Settings | None = None) -> FastAPI:
    if os.geteuid() == 0:
        raise RuntimeError("Run LAC as a non-root user.")
    s = s or get_settings()
    ex = LocalExecutor(s.helper_path)
    audit = AuditLog(s.db_path)
    rollbacks = RollbackManager(s.state_dir)
    runner = Runner(ex, audit, s.app_user, str(s.state_dir), rollbacks)
    rollbacks.attach(runner)
    st = State(s, ex, audit, AuthStore(s.db_path, s.session_hours), runner, QS.Sampler(ex), rollbacks)
    @asynccontextmanager
    async def lifespan(_app):
        st.sampler.start()
        try:
            yield
        finally:
            st.sampler.stop()

    app = FastAPI(title="Linux Administration Center", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.lac = st
    allowed_hosts = {f"127.0.0.1:{s.port}", f"localhost:{s.port}", "127.0.0.1", "localhost",
                     *getattr(s, "allowed_hosts", [])}

    @app.middleware("http")
    async def security(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts:   # DNS-rebinding protection for a localhost-bound admin tool
            return JSONResponse({"detail": "host not allowed"}, status_code=421)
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
                                                   "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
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
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/", max_age=s.session_hours * 3600)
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
            return st.runner.preview(action_id, body.get("args") or {}, lang_of(request))
        except V.ValidationError as e:
            raise HTTPException(404, e.message)

    @app.post("/api/actions/{action_id}/run")
    def run_action(action_id: str, body: dict, request: Request, sess=Depends(require)):
        try:
            R.get(action_id)
        except V.ValidationError as e:
            raise HTTPException(404, e.message)
        res = st.runner.run(action_id, body.get("args") or {}, lang=lang_of(request), confirm=bool(body.get("confirm")),
                            confirm_text=body.get("confirm_text"), actor=sess["username"], source="web",
                            rollback_seconds=s.rollback_seconds if body.get("rollback", True) else None)
        return res.to_dict()

    @app.get("/api/rollbacks")
    def rollbacks_list(sess=Depends(require)):
        return {"pending": st.rollbacks.pending(), "history": st.rollbacks.history[-20:]}

    @app.post("/api/rollbacks/{rid}/confirm")
    def rollback_confirm(rid: str, sess=Depends(require)):
        return {"ok": st.rollbacks.confirm(rid)}

    @app.post("/api/rollbacks/{rid}/revert")
    def rollback_revert(rid: str, sess=Depends(require)):
        return {"ok": st.rollbacks.rollback_now(rid), "history": st.rollbacks.history[-1:]}

    # ------------------------------------------------------------------ dashboard
    @app.get("/api/dashboard")
    def dashboard(sess=Depends(require)):
        return traced(QS.dashboard, st.executor, st.sampler)

    @app.get("/api/metrics")
    def metrics(sess=Depends(require)):
        h = st.sampler.snapshot()
        return {"latest": h[-1] if h else None, "memory": QS.meminfo(st.executor), "load": st.executor.loadavg(),
                "uptime": QS.uptime(st.executor)}

    # ------------------------------------------------------------------ users & groups
    def _lock_status(lang):
        r = st.runner.read("user.status_all", {}, lang)
        if r.status == "success" and r.steps:
            return QA.parse_passwd_status(r.steps[0].stdout)
        return None

    @app.get("/api/users")
    def users(request: Request, sess=Depends(require)):
        def q():
            data = QA.list_users(st.executor, _lock_status(lang_of(request)))
            data["shells"] = QA.shells(st.executor)
            data["groups"] = [g["name"] for g in QA.group_entries(st.executor)]
            return data
        return traced(q)

    @app.get("/api/groups")
    def groups(sess=Depends(require)):
        def q():
            data = QA.list_groups(st.executor)
            data["users"] = [{"name": u["name"], "uid": u["uid"]} for u in QA.passwd_entries(st.executor)]
            return data
        return traced(q)

    # ------------------------------------------------------------------ files
    def _app_groups():
        r = st.executor.run(["id", "-nG", s.app_user])
        return set(r.stdout.split())

    @app.get("/api/files")
    def files(path: str = "", hidden: bool = True, sess=Depends(require)):
        if not path:
            u = QA.user(st.executor, s.app_user)
            path = u["home"] if u else "/"
        try:
            path = V.abs_path(path)
            return traced(QF.listing, st.executor, path, s.app_user, _app_groups(), hidden)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        except FileNotFoundError:
            raise HTTPException(404, "not_found")
        except NotADirectoryError:
            raise HTTPException(400, "not_a_directory")
        except PermissionError:
            raise HTTPException(403, "permission_denied")

    @app.get("/api/files/detail")
    def file_detail(path: str, sess=Depends(require)):
        try:
            return traced(QF.detail, st.executor, V.abs_path(path), s.app_user, _app_groups())
        except (FileNotFoundError, V.ValidationError):
            raise HTTPException(404, "not_found")

    @app.get("/api/archive/list")
    def archive_list(path: str, sess=Depends(require)):
        from ..core import archive_api as A
        try:
            p = V.abs_path(path)
            enc = A.is_encrypted(p)
            return {"path": p, "format": A.detect(p), "encrypted": enc, "members": A.list_members(p),
                    "aes": A.zip_aes_report(p)[1] if A.detect(p) == "zip" and enc else None}
        except Exception as e:  # noqa: BLE001
            return {"path": path, "format": A.detect(path), "encrypted": True, "members": [], "error": str(e)}

    # ------------------------------------------------------------------ network & firewall
    @app.get("/api/network")
    def network(sess=Depends(require)):
        return traced(QO.network, st.executor)

    @app.get("/api/network/connection/{uuid}")
    def network_conn(uuid: str, sess=Depends(require)):
        try:
            V.conn_name(uuid)
        except V.ValidationError:
            raise HTTPException(400, "bad id")
        return traced(QO.connection, st.executor, uuid)

    @app.get("/api/network/netplan")
    def netplan(request: Request, sess=Depends(require)):
        r = st.runner.read("network.read_netplan", {}, lang_of(request))
        return {"status": r.status, "content": r.steps[0].stdout if r.steps else "", "message": r.message,
                "command": r.steps[0].display if r.steps else ""}

    @app.get("/api/firewall")
    def firewall(request: Request, sess=Depends(require)):
        def q():
            r = st.runner.read("firewall.read", {}, lang_of(request))
            data = QO.firewall(st.executor, r)
            data["read_status"] = r.status
            data["read_message"] = r.message
            data["read_commands"] = [x.display for x in r.steps]
            return data
        return traced(q)

    # ------------------------------------------------------------------ processes & ports
    @app.get("/api/processes")
    def processes(sess=Depends(require)):
        return traced(QO.processes, st.executor)

    @app.get("/api/ports")
    def ports(request: Request, sess=Depends(require)):
        def q():
            r = st.runner.read("storage.read_ports", {}, lang_of(request))
            return QO.ports(st.executor, r)
        return traced(q)

    # ------------------------------------------------------------------ services & logs
    @app.get("/api/services")
    def services(sess=Depends(require)):
        return traced(QO.services, st.executor)

    @app.get("/api/services/{unit}")
    def service_detail(unit: str, sess=Depends(require)):
        try:
            unit = V.unit(unit)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        return traced(QO.service_detail, st.executor, unit)

    @app.get("/api/logs")
    def logs(unit: str = "", priority: str = "", since: str = "", until: str = "", q: str = "", lines: int = 200,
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
        return traced(QO.journal, st.executor, unit, priority or None, since or None, until or None, q or None, lines,
                      kernel, boot, ident or None)

    @app.get("/api/logs/files")
    def log_files(sess=Depends(require)):
        return traced(QO.log_files, st.executor)

    @app.get("/api/logs/file")
    def log_file(path: str, lines: int = 300, q: str = "", sess=Depends(require)):
        try:
            p = V.abs_path(path)
            if not p.startswith("/var/log/"):
                raise V.ValidationError("path", "only /var/log")
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        def read():
            r = st.executor.run(["tail", "-n", str(max(1, min(lines, 5000))), "--", p])
            text = r.stdout
            if q:
                text = "\n".join(l for l in text.splitlines() if q.lower() in l.lower())
            return {"path": p, "content": text, "error": r.stderr.strip(), "returncode": r.returncode}
        return traced(read)

    # ------------------------------------------------------------------ packages
    @app.get("/api/packages/installed")
    def pkg_installed(sess=Depends(require)):
        return traced(QO.installed_packages, st.executor)

    @app.get("/api/packages/search")
    def pkg_search(q: str, sess=Depends(require)):
        if not re.fullmatch(r"[A-Za-z0-9+.\-]{2,64}", q):
            raise HTTPException(400, "2-64 chars: letters, digits, + . -")
        return traced(QO.search_packages, st.executor, q)

    @app.get("/api/packages/upgradable")
    def pkg_upgradable(sess=Depends(require)):
        return traced(QO.upgradable, st.executor)

    @app.get("/api/packages/info/{name}")
    def pkg_info(name: str, sess=Depends(require)):
        try:
            name = V.package(name)
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        return traced(QO.package_detail, st.executor, name)

    # ------------------------------------------------------------------ scheduler
    @app.get("/api/cron")
    def cron(request: Request, user: str = "", sess=Depends(require)):
        lang = lang_of(request)
        user = user or s.app_user
        try:
            V.name(user, "user")
        except V.ValidationError as e:
            raise HTTPException(400, e.message)
        def q():
            if user == s.app_user:
                r = st.executor.run(["crontab", "-l"])
                text, status, msg = (r.stdout if r.returncode == 0 else ""), "success", ""
            else:
                rr = st.runner.read("cron.read", {"user": user}, lang)
                text = rr.steps[0].stdout if rr.steps else ""
                status, msg = rr.status, rr.message
            return {"user": user, "entries": QO.parse_crontab(text, lang), "raw": text, "status": status, "message": msg,
                    "users": [u["name"] for u in QA.passwd_entries(st.executor)]}
        return traced(q)

    @app.get("/api/cron/system")
    def cron_system(request: Request, sess=Depends(require)):
        return traced(QO.system_cron, st.executor, lang_of(request))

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
    def storage(sess=Depends(require)):
        return traced(QO.storage, st.executor)

    @app.get("/api/luks/dump")
    def luks_dump(device: str, request: Request, sess=Depends(require)):
        r = st.runner.read("luks.dump", {"device": device}, lang_of(request))
        return {"status": r.status, "message": r.message, "output": r.steps[0].stdout if r.steps else "",
                "command": r.steps[0].display if r.steps else ""}

    # ------------------------------------------------------------------ backups
    @app.get("/api/backups")
    def backups(dir: str = "", sess=Depends(require)):
        import json as _json
        u = QA.user(st.executor, s.app_user)
        d = V.abs_path(dir) if dir else f"{u['home'] if u else '/tmp'}/LAC-Backups"
        def q():
            items = []
            if st.executor.is_dir(d):
                for e in st.executor.list_dir(d):
                    if e["name"].endswith(".lac.json"):
                        try:
                            m = _json.loads(st.executor.read_text(e["path"]))
                            m["manifest_path"] = e["path"]
                            m["archive_path"] = e["path"][: -len(".lac.json")]
                            m["archive_exists"] = st.executor.exists(m["archive_path"])
                            items.append(m)
                        except (ValueError, OSError):
                            pass
            items.sort(key=lambda m: m.get("created", ""), reverse=True)
            return {"dir": d, "exists": st.executor.is_dir(d), "backups": items}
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
        if not sess or host not in allowed_hosts or origin != f"http://{host}":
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
        await terminal_session(ws, st, info, sess["username"])

    # ------------------------------------------------------------------ static SPA
    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


