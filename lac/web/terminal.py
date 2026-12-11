"""Web terminal: PTY <-> WebSocket bridge.

* Requires a valid session AND a one-time ticket obtained by re-entering the admin password.
* The shell runs as the LAC account (never root). sudo still asks for that account's password;
  only the LAC helper is NOPASSWD, and it accepts registered actions only.
* Session start/end is written to the audit log (keystrokes are not recorded).
"""
from __future__ import annotations

import asyncio
import fcntl
import json
import os
import signal
import struct
import termios
import threading
import time

from fastapi import WebSocket, WebSocketDisconnect

from ..core.models import ActionResult

MAX_SESSIONS = 4
_active: set[int] = set()


def _set_size(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", max(rows, 2), max(cols, 10), 0, 0))


async def terminal_session(ws: WebSocket, state, user_info: dict, actor: str, remote=None):
    """remote: an SSHExecutor -> the PTY runs `ssh -tt` to that server (as its configured account) instead of a local shell."""
    if len(_active) >= MAX_SESSIONS:
        await ws.close(code=4429, reason="too many terminal sessions")
        return
    home = user_info.get("home") or "/"
    shell = user_info.get("shell") or "/bin/bash"
    if shell.endswith(("nologin", "false")):
        shell = "/bin/bash"
    env = {"HOME": home, "USER": state.settings.app_user, "LOGNAME": state.settings.app_user, "SHELL": shell,
           "TERM": "xterm-256color", "COLORTERM": "truecolor", "LANG": os.environ.get("LANG", "C.UTF-8"),
           "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin", "LAC_TERMINAL": "1"}
    argv = remote.ssh_argv(tty=True) if remote else [shell, "-l"]
    target = remote.target if remote else "local"
    pid, fd = state.executor.spawn_pty(argv, env, home)
    _active.add(pid)
    started = time.time()
    _audit(state, actor, "started", f"pid {pid}, " + (f"ssh {remote.address}" if remote else f"shell {shell}"), 0, target)
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def on_read():
        try:
            data = os.read(fd, 65536)
        except OSError:
            data = b""
        queue.put_nowait(data if data else None)
        if not data:
            loop.remove_reader(fd)

    loop.add_reader(fd, on_read)
    banner = (f"\x1b[36m[LAC] SSH to {remote.target} ({remote.address}) with LAC's key; trusted host keys only. "
              f"Idle timeout {state.settings.terminal_idle_minutes} min.\x1b[0m\r\n" if remote else
              f"\x1b[36m[LAC] Shell for '{state.settings.app_user}' (not root). sudo asks for the account password. "
              f"Idle timeout {state.settings.terminal_idle_minutes} min.\x1b[0m\r\n")
    await ws.send_text(banner)
    last_input = time.time()

    async def pump_out():
        while True:
            data = await queue.get()
            if data is None:
                await ws.close(code=1000, reason="shell exited")
                return
            await ws.send_bytes(data)

    async def pump_in():
        nonlocal last_input
        while True:
            msg = await ws.receive_text()
            try:
                m = json.loads(msg)
            except ValueError:
                continue
            if m.get("t") == "i":
                last_input = time.time()
                os.write(fd, str(m.get("d", "")).encode())
            elif m.get("t") == "r":
                _set_size(fd, int(m.get("r", 24)), int(m.get("c", 80)))

    async def idle_watch():
        limit = state.settings.terminal_idle_minutes * 60
        while True:
            await asyncio.sleep(15)
            if not state.auth.get_session(ws.cookies.get("lac_session")):
                await ws.close(code=4401, reason="session expired")
                return
            if time.time() - last_input > limit:
                await ws.send_text("\r\n\x1b[33m[LAC] idle timeout — session closed\x1b[0m\r\n")
                await ws.close(code=1000, reason="idle timeout")
                return

    tasks = [asyncio.create_task(pump_out()), asyncio.create_task(pump_in()), asyncio.create_task(idle_watch())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        try:
            loop.remove_reader(fd)
        except (ValueError, OSError):
            pass
        try:
            os.kill(pid, signal.SIGHUP)
        except ProcessLookupError:
            pass
        os.close(fd)
        threading.Thread(target=_reap, args=(pid,), daemon=True).start()   # avoid zombies
        _active.discard(pid)
        _audit(state, actor, "ended", f"pid {pid}", int((time.time() - started) * 1000), target)


def _reap(pid):
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass


def _audit(state, actor, what, detail, ms, target="local"):
    res = ActionResult(action="terminal.session", status="success", title=f"Web terminal {what}", target=target,
                       message=detail, duration_ms=ms)
    state.audit.record(res, "terminal", actor, "web", [])
