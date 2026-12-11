"""Remote targets (Phase 4). Stdlib only.

SSHExecutor implements the LocalExecutor interface for one registered server: the same queries,
validators, guards and verification Checks then read the *selected* server, over OpenSSH
(LAC's own key, LAC's own known_hosts, strict host key checking, BatchMode).

Changes on a remote server are Ansible ad-hoc module runs (`ansible <server> -m MODULE -a JSON`).
The ansible process runs on the manager; the step shows that exact command. The Linux command a
human would type is shown separately as the educational CLI equivalent (Action.cli).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import time

from .executor import ExecError, _record, get_executor
from .models import ActionResult, CheckResult, ExecResult, join_argv
from .registry import Step, T, tr


class RemoteError(ExecError):
    """SSH itself failed (not the remote command): unreachable, auth, host key."""

    def __init__(self, kind: str, result: ExecResult):
        super().__init__(f"{kind}: {(result.stderr or '').strip()[-300:]}")
        self.kind, self.result = kind, result


def classify_ssh(r: ExecResult) -> str | None:
    """Exit 255 + an ssh client message = the connection failed. Anything else is the remote command's own result."""
    if r.returncode != 255:
        return None
    e = r.stderr
    if "REMOTE HOST IDENTIFICATION HAS CHANGED" in e:
        return "host_key_changed"
    if "Host key verification failed" in e or "host key is known" in e:
        return "host_key_unknown"
    if "Permission denied" in e or "Too many authentication failures" in e or "no such identity" in e:
        return "auth_failed"
    if any(x in e for x in ("Connection refused", "timed out", "No route to host", "Could not resolve",
                            "Network is unreachable", "Connection reset", "Connection closed by", "kex_exchange")):
        return "unreachable"
    if e.lstrip().startswith("ssh:") or "ssh_" in e or "mux_client" in e:
        return "ssh_error"
    return None


_FTYPE = {"d": "dir", "f": "file", "l": "link"}


class SSHExecutor:
    remote = True

    def __init__(self, server: dict, inventory, local=None):
        self.server, self.inv = server, inventory
        self.local = local or get_executor()
        self.target = server["name"]
        self.user = server["user"]
        self.address = f"{server['user']}@{server['host']}:{server['port']}"

    def ssh_argv(self, tty: bool = False) -> list[str]:
        s = self.server
        return ["ssh", *self.inv.ssh_options(), *(["-tt"] if tty else []), "-p", str(s["port"]), "-l", s["user"], "--", s["host"]]

    # ---------------------------------------------------------------- processes
    def run(self, argv, *, stdin=None, timeout: float = 60, env: dict | None = None, cwd: str | None = None,
            stdin_display: str | None = None, pass_fds: tuple = (), record: bool = True) -> ExecResult:
        if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
            raise ExecError("argv must be a non-empty list of strings")
        if pass_fds:
            raise ExecError("file descriptors cannot be passed to a remote server")
        argv = list(argv)
        if env:
            argv = ["env", *[f"{k}={v}" for k, v in env.items()], *argv]
        cmd = join_argv(argv)     # quoted for the remote login shell
        # same C locale as LocalExecutor (BASE_ENV), so parsed output (stat %F, ss, passwd -S …) is not translated;
        # like the local BASE_ENV it is left out of the displayed command
        real = "env LC_ALL=C.UTF-8 LANG=C.UTF-8 " + cmd
        if cwd:
            cmd, real = f"cd {shlex.quote(cwd)} && {cmd}", f"cd {shlex.quote(cwd)} && {real}"
        s = self.server
        display = join_argv(["ssh", "-p", str(s["port"]), f"{s['user']}@{s['host']}", cmd])
        if record:
            _record(display)
        r = self.local.run(self.ssh_argv() + [real], stdin=stdin, timeout=timeout, record=False)
        r.display, r.stdin_display = display, stdin_display
        kind = classify_ssh(r)
        if kind:
            raise RemoteError(kind, r)
        return r

    def which(self, name: str) -> str | None:
        r = self.run(["sh", "-c", 'command -v "$1"', "sh", name])
        return r.stdout.strip() or None

    def helper_available(self) -> bool:
        return False      # the manager's root helper never acts on another machine

    def helper(self, payload: dict, timeout: float = 900) -> dict:
        return {"ok": False, "error": "helper_unavailable", "detail": "no LAC helper on remote servers"}

    def spawn_pty(self, *a, **kw):
        raise ExecError("use ssh_argv(tty=True) with the local executor")

    # ---------------------------------------------------------------- file API (as remote commands)
    def _fail(self, r: ExecResult, path: str):
        e = r.stderr
        if "No such file" in e:
            raise FileNotFoundError(path)
        if "Permission denied" in e:
            raise PermissionError(path)
        if "Not a directory" in e:
            raise NotADirectoryError(path)
        raise OSError(f"{path}: {e.strip()[-200:]}")

    def read_bytes(self, path: str, max_bytes: int = 2_000_000) -> bytes:
        return self.read_text(path, max_bytes).encode()

    def read_text(self, path: str, max_bytes: int = 2_000_000) -> str:
        r = self.run(["head", "-c", str(max_bytes), "--", path])
        if r.returncode:
            self._fail(r, path)
        return r.stdout

    def exists(self, path: str) -> bool:
        return self.run(["stat", "-c", "%i", "--", path]).returncode == 0     # like os.path.lexists

    def realpath(self, path: str) -> str:
        r = self.run(["readlink", "-m", "--", path])     # -m: also for paths that do not exist yet
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else path

    def is_dir(self, path: str) -> bool:
        return self.run(["test", "-d", path]).returncode == 0

    def access(self, path: str, mode: str) -> bool:
        return all(self.run(["test", f"-{c}", path]).returncode == 0 for c in mode)

    _STAT = "%s|%Y|%u|%g|%U|%G|%a|%A|%i|%h|%F|%n"

    def _stat_line(self, line: str) -> dict:
        size, mtime, uid, gid, owner, group, mode, sym, ino, nlink, ftype, path = line.split("|", 11)
        t = {"directory": "dir", "symbolic link": "link"}.get(ftype, "file" if "regular" in ftype else "special")
        return {"path": path, "name": path.rstrip("/").rsplit("/", 1)[-1] or "/", "type": t, "size": int(size),
                "mtime": int(mtime), "uid": int(uid), "gid": int(gid), "owner": owner, "group": group,
                "mode_octal": format(int(mode, 8), "04o"), "mode_symbolic": sym, "inode": int(ino), "nlink": int(nlink)}

    def stat(self, path: str, follow: bool = False) -> dict:
        r = self.run(["stat", *(["-L"] if follow else []), "-c", self._STAT, "--", path])
        if r.returncode:
            self._fail(r, path)
        return self._stat_line(r.stdout.rstrip("\n"))

    def list_dir(self, path: str) -> list[dict]:
        r = self.run(["find", path, "-mindepth", "1", "-maxdepth", "1", "-printf",
                      "%s|%T@|%U|%G|%u|%g|%m|%M|%i|%n|%y|%Y|%p|%l\\0"])
        if r.returncode and not r.stdout:
            self._fail(r, path)
        out = []
        for rec in r.stdout.split("\0"):
            if not rec:
                continue
            size, mtime, uid, gid, owner, group, mode, sym, ino, nlink, y, target_y, rest = rec.split("|", 12)
            p, _, link = rest.rpartition("|") if y == "l" else (rest.rsplit("|", 1)[0], "", "")
            d = {"path": p, "name": p.rsplit("/", 1)[-1], "type": _FTYPE.get(y, "special"), "size": int(size),
                 "mtime": int(float(mtime)), "uid": int(uid), "gid": int(gid), "owner": owner, "group": group,
                 "mode_octal": format(int(mode, 8), "04o"), "mode_symbolic": sym, "inode": int(ino), "nlink": int(nlink)}
            if y == "l":
                d["link_target"] = link
                d["link_is_dir"] = target_y == "d"
            out.append(d)
        return out

    def disk_usage(self, path: str) -> dict:
        r = self.run(["df", "-B1", "--output=size,used,avail", "--", path])
        size, used, avail = map(int, r.stdout.splitlines()[-1].split())
        return {"total": size, "free": avail, "used": used}

    def uname(self) -> dict:
        n, r, m = self.run(["uname", "-n", "-r", "-m"]).stdout.split()[:3]
        return {"sysname": "Linux", "nodename": n, "release": r, "version": "", "machine": m}

    def loadavg(self) -> tuple:
        return tuple(float(x) for x in self.read_text("/proc/loadavg").split()[:3])


# -------------------------------------------------------------------- Ansible
def ansible_step(ctx, module: str, args: dict, become: bool = False, timeout: float = 600) -> Step:
    """One Ansible ad-hoc module run against the selected server (ctx.executor is its SSHExecutor)."""
    ex = ctx.executor
    inv = ex.inv
    argv = [inv.ansible_bin or "ansible", ex.target, "-i", str(inv.inventory_file), "-m", module]
    if args:      # ansible rejects an empty '-a {}' as "extra params"
        argv += ["-a", json.dumps(args, ensure_ascii=False, separators=(", ", ": "))]
    argv += ["--become"] if become else []
    note = T(f"Runs on the manager with ANSIBLE_CONFIG={inv.ansible_cfg}; Ansible connects over SSH to {ex.address}"
             + (" and uses sudo (--become) there." if become else "."),
             f"관리 서버에서 ANSIBLE_CONFIG={inv.ansible_cfg} 로 실행되며, Ansible 이 SSH 로 {ex.address} 에 접속"
             + ("하여 그곳에서 sudo(--become)를 사용합니다." if become else "합니다."))
    return Step(argv, env={"ANSIBLE_CONFIG": str(inv.ansible_cfg)}, timeout=timeout, note=note)


# '=> {json}' for most modules; 'rc=N >>' + raw output for command/shell
_ANS_LINE = re.compile(r"^(\S+) \| (SUCCESS|CHANGED|FAILED!?|UNREACHABLE!)(?: \| rc=\d+)? (=>|>>)", re.M)


def command_step(ctx, argv: list[str], become: bool = False, stdin: str | None = None) -> Step:
    """ansible.builtin.command with an argv list (no shell) — for tools without an idempotent module (gpasswd, kill).
    stdin travels inside the module arguments, so it must never carry a secret."""
    args = {"argv": argv}
    if stdin is not None:
        assert stdin, "Ansible passes no stdin for an empty string; the command would wait on an open stdin"
        args |= {"stdin": stdin, "stdin_add_newline": False}
    return ansible_step(ctx, "ansible.builtin.command", args, become=become)


def root_argv(ctx, argv: list[str]) -> list[str]:
    """A root-only read inside an action helper: as-is locally (the helper re-plans as root), `sudo -n` on a remote target."""
    return ["sudo", "-n", "--", *argv] if getattr(ctx.executor, "remote", False) else argv


def same_argv(plan, become=True):
    """Remote plan = the local plan's argv steps, each through ansible.builtin.command (no shell).
    Only for steps without stdin: secrets (LUKS/GPG passphrases) never go into Ansible arguments."""
    def remote(a, ctx):
        steps = plan(a, ctx)
        assert all(st.argv and st.stdin is None for st in steps), "same_argv: API or stdin step"
        b = become(a, ctx) if callable(become) else become
        return [command_step(ctx, st.argv, become=b) for st in steps]
    return remote


def ansible_outcome(stdout: str) -> dict:
    """Parse the default (minimal) ad-hoc output: 'host | CHANGED => {json}'."""
    m = _ANS_LINE.search(stdout or "")
    if not m:
        return {"state": None, "changed": False, "msg": ""}
    state = m.group(2).rstrip("!").lower()
    if m.group(3) == ">>":
        return {"state": state, "changed": state == "changed", "msg": stdout[m.end():].strip()[:500], "host": m.group(1)}
    try:
        data, _ = json.JSONDecoder().raw_decode(stdout, m.end() + 1)
    except ValueError:
        data = {}
    return {"state": state, "changed": bool(data.get("changed")),
            # MODULE FAILURE hides the cause (e.g. "sudo: a password is required") in module_stdout/stderr
            "msg": " ".join(str(data[k]).strip() for k in ("msg", "stderr", "module_stderr", "module_stdout")
                            if data.get(k))[:500], "host": m.group(1)}


def is_ansible_step(r: ExecResult) -> bool:
    return bool(r.argv) and r.argv[0].rsplit("/", 1)[-1] == "ansible"


# -------------------------------------------------------------------- connection test & facts
REMOTE_SERVICES = ["ssh.service", "sshd.service", "cron.service", "systemd-journald.service", "rsyslog.service", "ufw.service",
                   "nginx.service", "apache2.service", "tomcat9.service", "tomcat10.service", "mariadb.service", "mysql.service",
                   "named.service", "isc-dhcp-server.service", "chrony.service", "nfs-server.service", "smbd.service",
                   "docker.service", "lac.service"]


def collect_facts(ex) -> dict:
    """Overview of one server from its own /proc and tools (same query code as the local dashboard)."""
    from .queries import system as QS
    s = QS.Sampler(ex)
    s.sample()
    time.sleep(1)
    point = s.sample() or {}
    ifaces = []
    for line in ex.run(["ip", "-br", "addr"]).stdout.splitlines():
        p = line.split()
        if len(p) >= 2 and p[0] != "lo":
            ifaces.append({"name": p[0], "state": p[1], "addrs": p[2:]})
    return {"info": QS.static_info(ex), "uptime": QS.uptime(ex), "memory": QS.meminfo(ex), "disks": QS.disks(ex),
            "load": list(ex.loadavg()), "cpu": point.get("cpu"), "mem_pct": point.get("mem"),
            "services": QS.services_status(ex, REMOTE_SERVICES), "ifaces": ifaces}


STATUS_TEXT = {
    "ok": T("SSH connection and public-key authentication work.", "SSH 연결과 공개키 인증이 정상입니다."),
    "auth_failed": T("The server answered but rejected LAC's key. Install the LAC public key for this account (ssh-copy-id).",
                     "서버는 응답했지만 LAC 키를 거부했습니다. 해당 계정에 LAC 공개키를 등록하세요 (ssh-copy-id)."),
    "unreachable": T("No SSH connection (address, port, firewall or the server is down).",
                     "SSH 연결 불가 (주소, 포트, 방화벽 또는 서버 중지)."),
    "host_key_unknown": T("The host key is not trusted yet. Scan it and compare the fingerprint on the server before trusting.",
                          "호스트 키가 아직 신뢰되지 않았습니다. 스캔 후 서버에서 지문을 비교하고 신뢰하세요."),
    "host_key_changed": T("The host key CHANGED since it was trusted. Possible reinstall or man-in-the-middle: LAC refuses to connect.",
                          "신뢰한 이후 호스트 키가 바뀌었습니다. 재설치 또는 중간자 공격일 수 있어 LAC 는 접속을 거부합니다."),
    "ssh_error": T("SSH failed.", "SSH 오류."),
}


def test_server(inv, server: dict, lang: str = "en", local=None) -> ActionResult:
    """Real connection test: ssh + key auth, remote account, passwordless sudo, Ansible ping, facts."""
    from .executor import trace
    t0 = time.monotonic()
    local = local or get_executor()
    ex = SSHExecutor(server, inv, local)
    res = ActionResult(action="server.test", status="failed", target=server["name"],
                       title=tr(T("Connection test", "연결 테스트"), lang) + f": {server['name']}",
                       args={"server": server["name"], "address": ex.address})
    res.cli_equivalent = [f"ssh -p {server['port']} {server['user']}@{server['host']} id -un",
                          f"ssh -p {server['port']} {server['user']}@{server['host']} sudo -n true",
                          f"ansible {server['name']} -m ansible.builtin.ping"]
    become, ansible, facts, status = "unknown", "unknown", None, "ok"
    if not inv.public_key():
        res.status, res.message = "failed", tr(T("LAC has no SSH key yet. Create it on the Servers page first.",
                                                 "LAC SSH 키가 아직 없습니다. 서버 화면에서 먼저 생성하세요."), lang)
        inv.record_check(server["id"], "auth_failed", res.message, become, ansible, None)
        return res
    try:
        r = ex.run(["id", "-un"])
        res.steps.append(r)
        res.checks.append(CheckResult(tr(T("SSH public-key login as the configured account", "설정한 계정으로 SSH 공개키 로그인"), lang),
                                      r.display, r.returncode == 0 and r.stdout.strip() == server["user"], r.stdout.strip(), r.returncode))
        r = ex.run(["sudo", "-n", "true"])
        res.steps.append(r)
        become = "yes" if r.returncode == 0 else "no"
        if inv.ansible_bin:
            st = ansible_step(type("C", (), {"executor": ex})(), "ansible.builtin.ping", {}, timeout=90)
            a = local.run(st.argv, env=st.env, timeout=st.timeout)
            res.steps.append(a)
            o = ansible_outcome(a.stdout)
            ansible = "ok" if a.returncode == 0 and o["state"] == "success" else "failed"
            res.checks.append(CheckResult(tr(T("Ansible ping (module runs with the server's Python)", "Ansible ping (서버의 Python 으로 모듈 실행)"), lang),
                                          a.display, ansible == "ok", (a.stdout + a.stderr).strip()[-1500:], a.returncode))
        else:
            ansible = "missing"
        with trace() as calls:
            facts = collect_facts(ex)
        res.data["facts_source"] = calls
    except RemoteError as e:
        res.steps.append(e.result)
        status = e.kind
    res.duration_ms = int((time.monotonic() - t0) * 1000)
    res.data.update(status=status, become=become, ansible=ansible, facts=facts)
    msg = tr(STATUS_TEXT.get(status, STATUS_TEXT["ssh_error"]), lang)
    if status == "ok":
        msg += " " + tr(T("Passwordless sudo: available." if become == "yes" else
                          "Passwordless sudo: NOT available — read-only and unprivileged actions only.",
                          "비밀번호 없는 sudo: 사용 가능." if become == "yes" else
                          "비밀번호 없는 sudo: 사용 불가 — 조회와 일반 권한 작업만 가능합니다."), lang)
        if ansible != "ok":
            msg += " " + tr(T("Ansible: " + ("not installed on the manager (./install.sh --with-ansible)." if ansible == "missing" else "failed."),
                              "Ansible: " + ("관리 서버에 설치되지 않음 (./install.sh --with-ansible)." if ansible == "missing" else "실패.")), lang)
    res.message = msg
    res.status = "success" if status == "ok" and res.verified is not False else "failed"
    detail = msg if status != "ok" else ""
    if status != "ok" and res.steps:
        detail = (res.steps[-1].stderr or "").strip()[-300:] or msg
    inv.record_check(server["id"], status, detail, become, ansible, facts)
    return res


def secret_file(ctx, a: dict, content: str, tag: str) -> tuple[list[Step], list[Step], str]:
    """Get a secret to a remote command without any command line or Ansible argument holding it: the manager writes it to
    a 0600 file in its state dir, ansible.builtin.copy (src=path) sends the file over SSH to a 0600 root file on the target.
    Returns (send_steps, cleanup_steps, remote_path); put cleanup at the end of the plan AND into Action.undo.
    The random name is kept in `a` so plan and undo (built separately) agree on it."""
    import secrets as _s
    name = a.setdefault("_secret_name", f"lac-secret-{tag}-{_s.token_hex(6)}")
    local, remote = os.path.join(ctx.state_dir, name), f"/root/{name}"

    def write():
        os.makedirs(ctx.state_dir, mode=0o700, exist_ok=True)
        fd = os.open(local, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(content)
        return f"wrote {local} (0600, content not shown)"

    def unlink():
        if os.path.exists(local):
            os.unlink(local)
        return f"removed {local}"
    send = [Step(api=write, api_label=f"write the secret to {local} (0600 on the manager, not shown)"),
            ansible_step(ctx, "ansible.builtin.copy", {"src": local, "dest": remote, "mode": "0600", "owner": "root", "group": "root"}, become=True)]
    cleanup = [ansible_step(ctx, "ansible.builtin.file", {"path": remote, "state": "absent"}, become=True),
               Step(api=unlink, api_label=f"remove {local}")]
    return send, cleanup, remote
