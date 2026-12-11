"""Logs: test messages (logger), journal disk usage / vacuum, journal storage mode (journald drop-in), logrotate.

journald.conf(5): Storage=persistent|volatile|auto; drop-ins in /etc/systemd/journald.conf.d/*.conf override journald.conf.
journalctl(1): --disk-usage, --vacuum-size/--vacuum-time (archived files only), --flush. logrotate(8): -d dry run, -f force;
state in /var/lib/logrotate/status. logger(1) writes to the system log (journal) with a tag and priority.
"""
from __future__ import annotations

import re
import time

from .. import managed
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step

DROPIN_DIR = "/etc/systemd/journald.conf.d"
DROPIN = f"{DROPIN_DIR}/10-lac.conf"
LR_DIR = "/etc/logrotate.d"
PRIOS = ["err", "warning", "notice", "info", "debug"]      # not emerg/alert/crit: emerg is broadcast to every terminal (wall)


def _remote(ctx) -> bool:
    return getattr(ctx.executor, "remote", False)


def usage_bytes(text: str) -> int | None:
    """'Archived and active journals take up 32.0M in the file system.' → bytes."""
    m = re.search(r"take up ([\d.]+)([BKMGT])", text)
    return int(float(m.group(1)) * 1024 ** "BKMGT".index(m.group(2))) if m else None


def effective_storage(ex) -> str:
    """Last Storage= across journald.conf and its drop-ins (systemd-analyze cat-config shows them in the order systemd reads)."""
    val = "auto"
    for ln in ex.run(["systemd-analyze", "cat-config", "systemd/journald.conf"]).stdout.splitlines():
        m = re.match(r"\s*Storage\s*=\s*(\S+)", ln)
        if m:
            val = m.group(1)
    return val


def _journal_file(ex, where: str) -> str:
    mid = ex.read_text("/etc/machine-id").strip()
    return f"{where}/{mid}/system.journal"


def logrotate_configs(ex) -> list[dict]:
    out = []
    for name in sorted(ex.run(["ls", "-1", LR_DIR]).stdout.split()):
        try:
            text = ex.read_text(f"{LR_DIR}/{name}")
        except OSError:
            continue
        paths = []
        for ln in text.splitlines():
            s = ln.split("#", 1)[0].strip()
            if s.startswith("/"):
                paths += [p for p in s.rstrip("{").split() if p.startswith("/")]
        out.append({"name": name, "paths": paths, "lac": name.startswith("lac-")})
    return out


def status(ex) -> dict:
    boots = [ln for ln in ex.run(["journalctl", "--list-boots", "--no-pager"]).stdout.splitlines() if ln.strip() and not ln.lstrip().startswith("IDX")]
    files = {w: ex.run(["test", "-e", _journal_file(ex, w)]).returncode == 0 for w in ("/var/log/journal", "/run/log/journal")}
    try:
        lac = ex.read_text(DROPIN)
    except OSError:
        lac = ""
    return {"disk_usage": ex.run(["journalctl", "--disk-usage"]).stdout.strip(), "storage": effective_storage(ex),
            "lac_storage": (re.search(r"Storage=(\S+)", lac) or [None, None])[1], "boots": len(boots),
            "persistent_file": files["/var/log/journal"], "volatile_file": files["/run/log/journal"],
            "logrotate": logrotate_configs(ex)}


# ------------------------------------------------------------------ logger
def _tag(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", v):
        raise V.ValidationError("tag", "1-32 letters, digits, _ . -")
    return v


def _message(v, ctx):
    v = str(v or "").strip()
    if not v or "\n" in v or len(v) > 300:
        raise V.ValidationError("message", "one line, 1-300 characters")
    return v


register(Action(
    id="log.logger", area="logs", title=T("Write a test log message", "테스트 로그 메시지 기록"), risk="low", privileged=False,
    commands=["logger", "journalctl"],
    summary=T("logger -t TAG -p user.PRIORITY MESSAGE writes one entry to the system log; journalctl -t TAG shows it. Useful to "
              "check that logging (and any forwarding or filter) works end to end.",
              "logger -t 태그 -p user.우선순위 메시지 는 시스템 로그에 한 줄을 남깁니다. journalctl -t 태그 로 확인합니다. "
              "로그 기록(전달·필터 포함)이 끝까지 동작하는지 확인할 때 씁니다."),
    params=[Param("tag", required=True, default="lac-test", validate=_tag),
            Param("priority", kind="choice", choices=PRIOS, default="notice"),
            Param("message", required=True, validate=_message)],
    plan=lambda a, ctx: [Step(["logger", "-t", a["tag"], "-p", f"user.{a['priority']}", "--", a["message"]])],
    remote=lambda a, ctx: [command_step(ctx, ["logger", "-t", a["tag"], "-p", f"user.{a['priority']}", "--", a["message"]])],
    verify=lambda a, ctx: [Check(T(f"journalctl -t {a['tag']} shows the message", f"journalctl -t {a['tag']} 에 메시지가 보임"),
                                 ["journalctl", "-t", a["tag"], "--since", "-10min", "-o", "cat", "--no-pager"],
                                 lambda r: a["message"] in r.stdout.splitlines(), retries=5)],
))


# ------------------------------------------------------------------ journal vacuum
def _vacuum_args(a) -> list[str]:
    return ([f"--vacuum-size={a['size_mb']}M"] if a.get("size_mb") else []) + ([f"--vacuum-time={a['days']}d"] if a.get("days") else [])


def _vacuum_guards(a, ctx):
    if not _vacuum_args(a):
        raise V.ValidationError("size_mb", "give a size limit or an age limit (or both)")
    return [Guard("confirm", T("Deletes archived journal files beyond the limit; those older entries cannot be recovered. "
                               "The active files are kept.",
                               "한도를 넘는 보관(archived) 저널 파일을 지웁니다. 지운 예전 기록은 되살릴 수 없습니다. 현재 쓰는 파일은 남습니다."))]


def _vacuum_verify(a, ctx):
    before = usage_bytes(ctx.executor.run(["journalctl", "--disk-usage"]).stdout)
    return [Check(T("journalctl --disk-usage: not larger than before", "journalctl --disk-usage: 이전보다 크지 않음"),
                  ["journalctl", "--disk-usage"], lambda r: before is not None and (usage_bytes(r.stdout) or 0) <= before)]


register(Action(
    id="log.vacuum", area="logs", title=T("Clean up journal files", "저널 파일 정리"), risk="medium", privileged=True, helper=True,
    commands=["journalctl"],
    summary=T("journalctl --vacuum-size=NM / --vacuum-time=Nd deletes archived journal files until the limit is met. "
              "A permanent limit is SystemMaxUse= in journald.conf.",
              "journalctl --vacuum-size=NM / --vacuum-time=Nd 는 한도에 맞을 때까지 보관 저널 파일을 지웁니다. "
              "상시 한도는 journald.conf 의 SystemMaxUse= 입니다."),
    params=[Param("size_mb", kind="int", validate=lambda v, c: V.int_range(v, 16, 100000, "size_mb")),
            Param("days", kind="int", validate=lambda v, c: V.int_range(v, 1, 3650, "days"))],
    guards=_vacuum_guards,
    plan=lambda a, ctx: [Step(["journalctl", *_vacuum_args(a)], timeout=300)],
    remote=lambda a, ctx: [command_step(ctx, ["journalctl", *_vacuum_args(a)], become=True)],
    verify=_vacuum_verify,
))


# ------------------------------------------------------------------ journal storage mode
def _storage_plan(a, ctx):
    blk = None if a["storage"] == "default" else f"[Journal]\nStorage={a['storage']}"
    rem = _remote(ctx)
    steps = [command_step(ctx, ["mkdir", "-p", DROPIN_DIR], become=True) if rem else Step(["mkdir", "-p", DROPIN_DIR]),
             managed.remote_step(ctx, DROPIN, "journal-storage", blk, backup=False) if rem else managed.step(ctx, DROPIN, "journal-storage", blk)]
    tail = [["systemctl", "restart", "systemd-journald"]] + ([["journalctl", "--flush"]] if a["storage"] == "persistent" else [])
    return steps + [command_step(ctx, x, become=True) if rem else Step(x) for x in tail]


def _storage_guards(a, ctx):
    if a["storage"] == "volatile":
        return [Guard("confirm" if _remote(ctx) else "retype",
                      T("volatile keeps the journal only in RAM (/run/log/journal): every log is lost at the next reboot, and "
                        "journalctl --list-boots will show only the current boot.",
                        "volatile 은 저널을 메모리(/run/log/journal)에만 둡니다: 다음 재부팅 때 모든 로그가 사라지고 "
                        "journalctl --list-boots 에 현재 부팅만 보입니다."), retype="volatile")]
    return []


def _storage_verify(a, ctx):
    want = "auto" if a["storage"] == "default" else a["storage"]
    checks = [Check(T(f"effective Storage={want} (systemd-analyze cat-config)", f"적용된 Storage={want} (systemd-analyze cat-config)"),
                    ["systemd-analyze", "cat-config", "systemd/journald.conf"],
                    lambda r: ([m.group(1) for m in re.finditer(r"(?m)^\s*Storage\s*=\s*(\S+)", r.stdout)] or ["auto"])[-1] == want)]
    if want in ("persistent", "volatile"):
        where = "/var/log/journal" if want == "persistent" else "/run/log/journal"
        f = _journal_file(ctx.executor, where)
        checks.append(Check(T(f"journald writes {f}", f"journald 가 {f} 에 기록"), ["test", "-e", f], lambda r: r.returncode == 0, retries=3))
    return checks


register(Action(
    id="log.storage", area="logs", title=T("Journal storage mode", "저널 저장 방식"), risk="medium", privileged=True, helper=True,
    commands=["systemctl", "journalctl", "systemd-analyze"],
    summary=T("Writes Storage= to /etc/systemd/journald.conf.d/10-lac.conf and restarts systemd-journald. persistent: "
              "/var/log/journal (kept across reboots); volatile: /run/log/journal (RAM); auto (default): persistent only if "
              "/var/log/journal exists.",
              "/etc/systemd/journald.conf.d/10-lac.conf 에 Storage= 를 쓰고 systemd-journald 를 재시작합니다. persistent: "
              "/var/log/journal (재부팅 후에도 유지), volatile: /run/log/journal (메모리), auto (기본): /var/log/journal 이 있으면 persistent."),
    params=[Param("storage", kind="choice", choices=["persistent", "volatile", "default"], required=True)],
    precheck=lambda a, ctx: T("This storage mode is already in effect.", "이미 이 저장 방식입니다.")
    if (effective_storage(ctx.executor) == ("auto" if a["storage"] == "default" else a["storage"])
        and (a["storage"] != "default" or "BEGIN LAC journal-storage" not in ctx.executor.run(["cat", DROPIN]).stdout)) else None,
    guards=_storage_guards, plan=_storage_plan, remote=_storage_plan, verify=_storage_verify,
    cli=lambda a: [f"sudo mkdir -p {DROPIN_DIR}", f"printf '[Journal]\\nStorage={a['storage']}\\n' | sudo tee {DROPIN}"
                   if a["storage"] != "default" else f"sudo rm {DROPIN}", "sudo systemctl restart systemd-journald",
                   "systemd-analyze cat-config systemd/journald.conf | grep Storage", "journalctl --list-boots"],
))


# ------------------------------------------------------------------ logrotate
def _lr_name(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", v) or v not in {c["name"] for c in logrotate_configs(ctx.executor)}:
        raise V.ValidationError("config", f"not a file in {LR_DIR}")
    return v


register(Action(
    id="log.rotate_check", area="logs", title=T("logrotate dry run", "logrotate 시험 실행"), risk="read", privileged=True, readonly=True,
    commands=["logrotate"],
    summary=T("logrotate -d shows what would be rotated and why (debug, changes nothing). /etc/logrotate.conf is what cron.daily "
              "runs: its defaults (e.g. su root adm) plus every file in /etc/logrotate.d. A single file alone is read without those defaults.",
              "logrotate -d 는 무엇을 왜 순환할지 보여줍니다 (디버그, 아무것도 바꾸지 않음). /etc/logrotate.conf 는 cron.daily 가 실행하는 "
              "전체입니다: 기본값 (예: su root adm) + /etc/logrotate.d 의 모든 파일. 파일 하나만 주면 그 기본값 없이 읽습니다."),
    params=[Param("config", required=True, validate=lambda v, c: "logrotate.conf" if str(v).strip() == "logrotate.conf" else _lr_name(v, c))],
    plan=lambda a, ctx: [Step(["logrotate", "-d", "/etc/logrotate.conf" if a["config"] == "logrotate.conf" else f"{LR_DIR}/{a['config']}"], timeout=60)],
))


def _rotate_verify(a, ctx):
    today = time.strftime("%Y-%-m-%-d")
    paths = next((c["paths"] for c in logrotate_configs(ctx.executor) if c["name"] == a["config"]), [])
    lits = [p for p in paths if not any(x in p for x in "*?[")]
    def ok(r):
        rows = [ln for ln in r.stdout.splitlines() if f" {today}-" in ln]
        return any(any(f'"{p}"' in ln for p in lits) or any(ln.startswith(f'"{p.rsplit("/", 1)[0]}/') for p in paths) for ln in rows)
    return [Check(T("/var/lib/logrotate/status: rotated today", "/var/lib/logrotate/status: 오늘 순환됨"),
                  ["cat", "/var/lib/logrotate/status"], ok, privileged=True)]


register(Action(
    id="log.rotate_force", area="logs", title=T("Rotate now (logrotate -f)", "지금 순환 (logrotate -f)"), risk="medium",
    privileged=True, helper=True, commands=["logrotate"],
    summary=T("logrotate -f rotates the logs of this config now, regardless of the schedule (daily/weekly) and size.",
              "logrotate -f 는 주기(daily/weekly)와 크기에 상관없이 이 설정의 로그를 지금 순환합니다."),
    params=[Param("config", required=True, validate=_lr_name)],
    guards=lambda a, ctx: [Guard("confirm", T("Current log files are renamed (.1, then compressed by the config) and the oldest "
                                              "rotated file beyond 'rotate N' is deleted.",
                                              "현재 로그 파일 이름이 바뀌고 (.1, 설정에 따라 압축) 'rotate N' 을 넘는 가장 오래된 파일은 지워집니다."))],
    plan=lambda a, ctx: [Step(["logrotate", "-f", f"{LR_DIR}/{a['config']}"], timeout=300)],
    remote=lambda a, ctx: [command_step(ctx, ["logrotate", "-f", f"{LR_DIR}/{a['config']}"], become=True)],
    verify=_rotate_verify,
))
