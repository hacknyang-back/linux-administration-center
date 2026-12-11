"""Login history: last (wtmp: logins, reboots), lastb (btmp: failed logins, root only).

Both with -i (addresses, not names), -w (full user names) and --time-format iso (locale-independent), so the same parser works
on every target. A line is USER  [TTY]  HOST  START  [- END (DURATION) | still logged in | gone - no logout | crash | down].
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Param, Step, T, register

ISO = re.compile(r"\s(\d{4}-\d\d-\d\dT[\d:+-]+)(\s|$)")
ARGS = ["-i", "-w", "--time-format", "iso"]


def parse(text: str) -> dict:
    rows, since = [], None
    for ln in text.splitlines():
        if re.match(r"^[wb]tmp begins ", ln):
            since = ln.split()[-1]
            continue
        m = ISO.search(ln)              # the first ISO time is the start; the tty column may be empty
        left = ln[:m.start()].split() if m else []
        if len(left) < 2:
            continue
        user, host, tty, start, rest = left[0], left[-1], " ".join(left[1:-1]), m.group(1), ln[m.end():].strip()
        end = re.match(r"-\s+(.+?)\s+\((.+)\)$", rest)
        fin = end.group(1).strip() if end else None
        iso = bool(fin and ISO.search(" " + fin))
        rows.append({"user": user, "tty": tty, "host": host, "start": start, "end": fin if iso else None,
                     "duration": end.group(2) if end else None,
                     "state": "active" if rest.startswith("still logged in") else (fin if end and not iso else "" if end else rest.strip("- ")),
                     "kind": "boot" if user in ("reboot", "shutdown") else "login"})
    return {"rows": rows, "since": since}


def _n(v, ctx):
    return V.int_range(v, 1, 1000, "count")


register(Action(
    id="logins.failed", area="logs", title=T("Failed logins (lastb)", "로그인 실패 (lastb)"), risk="read", privileged=True, readonly=True,
    commands=["lastb"], summary=T("lastb reads /var/log/btmp (root only): every failed login with user, terminal and source address.",
                                  "lastb 는 /var/log/btmp (root 만 읽기) 를 읽습니다: 실패한 로그인의 사용자, 터미널, 접속 주소."),
    params=[Param("count", kind="int", default=50, validate=_n)],
    plan=lambda a, ctx: [Step(["lastb", *ARGS, "-n", str(a["count"])], ok_codes=(0, 1))],
))
