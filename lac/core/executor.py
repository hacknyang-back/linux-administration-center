"""The single execution layer.

Every read or change of the system goes through an Executor:
  * run(argv)            -> process execution, argv list only, never shell=True
  * file primitives      -> internal API (os/stat calls), recorded like commands
  * helper(payload)      -> privileged action through the root-owned helper (sudo -n)

Only LocalExecutor exists today. A future SSH/agent executor implements the same
interface; nothing above this layer should need to change.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import pwd
import grp
import stat as statmod
import subprocess
import time
from pathlib import Path

from .models import ExecResult, join_argv

_trace: contextvars.ContextVar[list | None] = contextvars.ContextVar("lac_trace", default=None)

BASE_ENV = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "LC_ALL": "C.UTF-8",
    "LANG": "C.UTF-8",
}


class ExecError(Exception):
    pass


@contextlib.contextmanager
def trace():
    """Collect every command/API call made inside the block (for 'data source' display)."""
    calls: list[str] = []
    token = _trace.set(calls)
    try:
        yield calls
    finally:
        _trace.reset(token)


def _record(display: str) -> None:
    calls = _trace.get()
    if calls is not None and display not in calls:
        calls.append(display)


class LocalExecutor:
    target = "local"

    def __init__(self, helper_path: str = "/usr/local/libexec/lac/lac-helper"):
        self.helper_path = helper_path

    # ---------------------------------------------------------------- processes
    def run(self, argv: list[str], *, stdin: str | bytes | None = None, timeout: float = 60,
            env: dict | None = None, cwd: str | None = None, stdin_display: str | None = None,
            pass_fds: tuple = (), record: bool = True) -> ExecResult:
        if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
            raise ExecError("argv must be a non-empty list of strings")
        display = join_argv(list(argv))
        if record:
            _record(display)
        full_env = dict(BASE_ENV)
        full_env["HOME"] = os.environ.get("HOME", "/tmp")
        if env:
            full_env.update(env)
        data = stdin.encode() if isinstance(stdin, str) else stdin
        t0 = time.monotonic()
        try:
            p = subprocess.run(list(argv), input=data, capture_output=True, timeout=timeout,
                               env=full_env, cwd=cwd, shell=False, pass_fds=pass_fds,
                               stdin=None if data is not None else subprocess.DEVNULL)
            rc, out, err = p.returncode, p.stdout, p.stderr
        except FileNotFoundError:
            rc, out, err = 127, b"", f"{argv[0]}: command not found".encode()
        except subprocess.TimeoutExpired as e:
            rc, out, err = 124, e.stdout or b"", (e.stderr or b"") + f"\ntimeout after {timeout}s".encode()
        return ExecResult(kind="exec", display=display, argv=list(argv), returncode=rc,
                          stdout=out.decode(errors="replace"), stderr=err.decode(errors="replace"),
                          duration_ms=int((time.monotonic() - t0) * 1000), stdin_display=stdin_display)

    def which(self, name: str) -> str | None:
        for d in BASE_ENV["PATH"].split(":"):
            p = os.path.join(d, name)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
        return None

    def spawn_pty(self, argv: list[str], env: dict, cwd: str) -> tuple[int, int]:
        """Start an interactive program on a new pseudo-terminal (web terminal).
        Returns (pid, master_fd). Runs as the app account; never elevates."""
        import pty
        pid, fd = pty.fork()
        if pid == 0:  # child
            try:
                os.chdir(cwd)
            except OSError:
                os.chdir("/")
            os.execvpe(argv[0], argv, env)
        return pid, fd

    # ---------------------------------------------------------------- helper
    def helper_available(self) -> bool:
        return os.path.isfile(self.helper_path)

    def helper(self, payload: dict, timeout: float = 900) -> dict:
        """Run a registered action through the privileged helper.

        Secrets travel inside the JSON on stdin, never on the command line."""
        argv = ["sudo", "-n", self.helper_path]
        r = self.run(argv, stdin=json.dumps(payload), timeout=timeout, record=False)
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            msg = (r.stderr or r.stdout).strip()
            return {"ok": False, "error": "helper_unavailable" if "password" in msg or "sudo" in msg
                    or r.returncode in (1, 127) else "helper_error", "detail": msg[-2000:],
                    "returncode": r.returncode}

    # ---------------------------------------------------------------- file API
    # These are "internal API" operations. They are recorded with a pseudo-command
    # so the GUI can show where data came from without pretending a CLI ran.
    def read_text(self, path: str, max_bytes: int = 2_000_000) -> str:
        _record(f"[api] read {path}")
        with open(path, "rb") as f:
            return f.read(max_bytes).decode(errors="replace")

    def read_bytes(self, path: str, max_bytes: int = 2_000_000) -> bytes:
        _record(f"[api] read {path}")
        with open(path, "rb") as f:
            return f.read(max_bytes)

    def exists(self, path: str) -> bool:
        return os.path.lexists(path)

    def realpath(self, path: str) -> str:
        return os.path.realpath(path)

    def is_dir(self, path: str) -> bool:
        return os.path.isdir(path)

    def stat(self, path: str, follow: bool = False) -> dict:
        _record(f"[api] stat {path}")
        st = os.stat(path) if follow else os.lstat(path)
        return stat_dict(path, st)

    def list_dir(self, path: str) -> list[dict]:
        _record(f"[api] listdir {path}")
        out = []
        with os.scandir(path) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                d = stat_dict(e.path, st)
                if statmod.S_ISLNK(st.st_mode):
                    try:
                        d["link_target"] = os.readlink(e.path)
                        d["link_is_dir"] = os.path.isdir(e.path)
                    except OSError:
                        pass
                out.append(d)
        return out

    def access(self, path: str, mode: str) -> bool:
        flags = {"r": os.R_OK, "w": os.W_OK, "x": os.X_OK}
        m = 0
        for c in mode:
            m |= flags[c]
        return os.access(path, m)

    def mkdir(self, path: str, mode: int = 0o755) -> None:
        os.mkdir(path, mode)

    def create_file(self, path: str, mode: int = 0o644) -> None:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        os.close(fd)

    def disk_usage(self, path: str) -> dict:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return {"total": total, "free": free, "used": total - st.f_bfree * st.f_frsize}

    def uname(self) -> dict:
        u = os.uname()
        return {"sysname": u.sysname, "nodename": u.nodename, "release": u.release,
                "version": u.version, "machine": u.machine}

    def loadavg(self) -> tuple:
        return os.getloadavg()


def stat_dict(path: str, st: os.stat_result) -> dict:
    mode = st.st_mode
    try:
        owner = pwd.getpwuid(st.st_uid).pw_name
    except KeyError:
        owner = str(st.st_uid)
    try:
        group = grp.getgrgid(st.st_gid).gr_name
    except KeyError:
        group = str(st.st_gid)
    if statmod.S_ISDIR(mode):
        ftype = "dir"
    elif statmod.S_ISLNK(mode):
        ftype = "link"
    elif statmod.S_ISREG(mode):
        ftype = "file"
    else:
        ftype = "special"
    return {
        "path": path, "name": os.path.basename(path.rstrip("/")) or "/", "type": ftype,
        "size": st.st_size, "mtime": int(st.st_mtime), "uid": st.st_uid, "gid": st.st_gid,
        "owner": owner, "group": group, "mode_octal": format(statmod.S_IMODE(mode), "04o"),
        "mode_symbolic": statmod.filemode(mode), "inode": st.st_ino, "nlink": st.st_nlink,
    }


_default: LocalExecutor | None = None


def get_executor() -> LocalExecutor:
    global _default
    if _default is None:
        _default = LocalExecutor(os.environ.get("LAC_HELPER", "/usr/local/libexec/lac/lac-helper"))
    return _default
