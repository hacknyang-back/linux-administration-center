"""SSH/SFTP management: an SFTP-only chroot for a group (sshd_config(5) Match Group + ChrootDirectory + ForceCommand).

The block is LAC-managed (# BEGIN/END LAC sftp-GROUP) at the END of /etc/ssh/sshd_config — a Match block applies until
the next Match or the end of the file, so it must come after every global setting. `sshd -t -f CANDIDATE` validates the
whole configuration before the file is replaced; `systemctl reload ssh` keeps open sessions (only new logins see it).
"""
from __future__ import annotations

import re

from .. import managed
from .. import validators as V
from ..queries import accounts as Q
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step
from .infra import chroot_problems

CONF = "/etc/ssh/sshd_config"
VALIDATE = ["sshd", "-t", "-f", "%s"]
PRIVILEGED_GROUPS = {"root", "sudo", "adm", "wheel", "admin", "lxd", "docker"}
CHROOT_RE = re.compile(r"^/[A-Za-z0-9._/%-]*$")


def _mid(g):
    return f"sftp-{g}"


def members(ex, group: str) -> set[str]:
    g = Q.group(ex, group)
    if not g:
        return set()
    return set(g["members"]) | {u["name"] for u in Q.passwd_entries(ex) if u["gid"] == g["gid"]}


def _group(v, ctx):
    v = V.name(v, "group")
    if not Q.group(ctx.executor, v):
        raise V.ValidationError("group", f"group '{v}' does not exist (create it in Groups first)")
    return v


def _chroot(v, ctx):
    v = str(v).strip().rstrip("/") or "/"
    if not CHROOT_RE.match(v) or ".." in v.split("/") or re.search(r"%[^uh%]", v):
        raise V.ValidationError("chroot", "absolute path; tokens %u (user name) and %h (home) only")
    if v == "/":
        raise V.ValidationError("chroot", "'/' is no chroot")
    return v


def block(a) -> str:
    return "\n".join([f"Match Group {a['group']}",
                      f"    ChrootDirectory {a['chroot']}",
                      "    ForceCommand internal-sftp",
                      "    AllowTcpForwarding no",
                      "    X11Forwarding no",
                      "    PermitTunnel no"])


def _guards(a, ctx):
    me = ctx.executor.user if getattr(ctx.executor, "remote", False) else ctx.app_user
    if a["group"] in PRIVILEGED_GROUPS:
        return [Guard("deny", T(f"'{a['group']}' is an administrative group; use a dedicated SFTP group.",
                                f"'{a['group']}' 는 관리자 그룹입니다. SFTP 전용 그룹을 사용하세요."))]
    if me in members(ctx.executor, a["group"]):
        return [Guard("deny", T(f"{me} (the account LAC uses on this server) is in '{a['group']}': ForceCommand internal-sftp "
                                "would take away its shell and lock LAC out.",
                                f"{me}(LAC 가 이 서버에서 쓰는 계정)가 '{a['group']}' 에 속해 있어 ForceCommand internal-sftp 로 셸을 잃고 "
                                "LAC 가 접속할 수 없게 됩니다."))]
    g = [Guard("confirm", T(f"Members of {a['group']} lose shell access over SSH (SFTP only, locked into {a['chroot']}). "
                            "Open sessions stay; new logins see the change.",
                            f"{a['group']} 멤버는 SSH 셸을 쓸 수 없게 됩니다 (SFTP 만, {a['chroot']} 에 가둠). 열린 세션은 유지되고 새 로그인부터 적용됩니다."))]
    if "%" not in a["chroot"]:
        probs = chroot_problems(ctx.executor, a["chroot"])
        if probs:
            g.insert(0, Guard("warn", T("sshd will refuse these logins until the chroot is fixed: " + "; ".join(probs),
                                        "chroot 를 고치기 전까지 sshd 가 로그인을 거부합니다: " + "; ".join(probs))))
    return g


def _verify(a, ctx, present=True):
    def ok(r):
        txt = r.stdout.lower()
        return (f"chrootdirectory {a['chroot'].lower()}" in txt and "forcecommand internal-sftp" in txt) == present
    who = sorted(members(ctx.executor, a["group"]))
    checks = [Check(T("sshd -t: whole configuration valid", "sshd -t: 전체 설정 유효"), ["sshd", "-t"], privileged=True)]
    if who:     # the effective settings for a real member, as sshd evaluates the Match block
        checks.append(Check(T(f"sshd -T -C user={who[0]}: chroot + internal-sftp {'applied' if present else 'gone'}",
                              f"sshd -T -C user={who[0]}: chroot + internal-sftp {'적용됨' if present else '없음'}"),
                            ["sshd", "-T", "-C", f"user={who[0]},host=localhost,addr=127.0.0.1"], ok, privileged=True))
    return checks


def _plan(a, ctx, present=True):
    return [managed.step(ctx, CONF, _mid(a["group"]), block(a) if present else None, VALIDATE),
            Step(["systemctl", "reload", "ssh"])]


def _remote(a, ctx, present=True):
    return [managed.remote_step(ctx, CONF, _mid(a["group"]), block(a) if present else None, VALIDATE),
            command_step(ctx, ["systemctl", "reload", "ssh"], become=True)]


def _present(a, ctx):
    try:
        cur = managed.blocks(ctx.executor.read_text(CONF)).get(_mid(a["group"]))
    except OSError:
        return None
    return cur


register(Action(
    id="ssh.sftp_jail_set", area="services", title=T("SFTP-only chroot for a group", "그룹 SFTP 전용 chroot"), risk="high",
    privileged=True, helper=True, commands=["sshd", "systemctl"],
    summary=T("Match Group G → ChrootDirectory DIR, ForceCommand internal-sftp: members can only use SFTP inside DIR. "
              "DIR and every parent must be root-owned and not group/other-writable; give users a writable subfolder.",
              "Match Group 그룹 → ChrootDirectory 경로, ForceCommand internal-sftp: 멤버는 경로 안에서 SFTP 만 쓸 수 있습니다. "
              "경로와 모든 상위 폴더는 root 소유이고 그룹/기타 쓰기 권한이 없어야 하며, 사용자에게는 쓰기 가능한 하위 폴더를 줍니다."),
    params=[Param("group", required=True, validate=_group), Param("chroot", required=True, default="/srv/sftp/%u", validate=_chroot)],
    guards=_guards, plan=_plan, remote=_remote, verify=_verify,
    precheck=lambda a, ctx: T("The same block is already in sshd_config.", "같은 블록이 이미 sshd_config 에 있습니다.")
    if (_present(a, ctx) or "").strip() == block(a) else None,
    cli=lambda a: [f"sudo vi {CONF}   # {managed.cli_note(CONF, _mid(a['group']))['en']}",
                   f"sudo sshd -t && sudo systemctl reload ssh",
                   f"sudo sshd -T -C user=MEMBER,host=localhost,addr=127.0.0.1 | grep -E 'chrootdirectory|forcecommand'",
                   "sftp MEMBER@SERVER   # ssh MEMBER@SERVER → 'This service allows sftp connections only.'"],
))

register(Action(
    id="ssh.sftp_jail_remove", area="services", title=T("Remove SFTP-only chroot", "SFTP 전용 chroot 제거"), risk="high",
    privileged=True, helper=True, commands=["sshd", "systemctl"],
    summary=T("Removes LAC's Match Group block; members get their normal SSH login back.",
              "LAC 의 Match Group 블록을 지웁니다. 멤버는 일반 SSH 로그인을 다시 쓸 수 있습니다."),
    params=[Param("group", required=True, validate=lambda v, c: V.name(v, "group")), Param("chroot", default="", validate=lambda v, c: str(v))],
    guards=lambda a, ctx: [Guard("confirm", T(f"Members of {a['group']} get shell access over SSH again.", f"{a['group']} 멤버가 다시 SSH 셸을 쓸 수 있게 됩니다."))],
    plan=lambda a, ctx: _plan(a, ctx, False), remote=lambda a, ctx: _remote(a, ctx, False),
    cli=lambda a: [f"sudo vi {CONF}   # delete the lines of {managed.cli_note(CONF, _mid(a['group']))['en']}", "sudo sshd -t && sudo systemctl reload ssh"],
    verify=lambda a, ctx: [Check(T("sshd -t: whole configuration valid", "sshd -t: 전체 설정 유효"), ["sshd", "-t"], privileged=True),
                           Check(T("LAC block gone from sshd_config", "sshd_config 에서 LAC 블록 제거됨"), ["grep", "-c", f"BEGIN LAC {_mid(a['group'])}$", CONF],
                                 lambda r: r.stdout.strip() == "0", privileged=True)],
    precheck=lambda a, ctx: None if _present(a, ctx) is not None else T("No LAC block for this group.", "이 그룹의 LAC 블록이 없습니다."),
))


# ------------------------------------------------------------------ global settings (drop-in, first value wins)
DROPIN_DIR = "/etc/ssh/sshd_config.d"
DROPIN = f"{DROPIN_DIR}/10-lac.conf"    # sshd_config includes sshd_config.d/*.conf at its top, in name order; the first value wins
SETTINGS = {
    "PasswordAuthentication": ["yes", "no"], "PermitRootLogin": ["prohibit-password", "no", "yes"],
    "PubkeyAuthentication": ["yes", "no"], "KbdInteractiveAuthentication": ["yes", "no"],
    "X11Forwarding": ["yes", "no"], "AllowTcpForwarding": ["yes", "no"],
    "MaxAuthTries": (1, 10), "LoginGraceTime": (10, 600), "ClientAliveInterval": (0, 3600),
}
ALIASES = {"prohibit-password": {"prohibit-password", "without-password"}}   # sshd -T prints the old name


def _key(v, ctx):
    if v not in SETTINGS:
        raise V.ValidationError("key", "one of: " + ", ".join(SETTINGS))
    return v


def _value(v, ctx):
    return str(v).strip()


def _check_value(a):
    allowed = SETTINGS[a["key"]]
    if isinstance(allowed, list):
        if a["value"] not in allowed:
            raise V.ValidationError("value", " / ".join(allowed))
    elif not (a["value"].isdigit() and allowed[0] <= int(a["value"]) <= allowed[1]):
        raise V.ValidationError("value", f"{allowed[0]}–{allowed[1]}")


def _earlier(ex, key) -> list[str]:
    """Drop-ins read before ours that set the same key (they win)."""
    out = []
    try:
        names = sorted(e["name"] for e in ex.list_dir(DROPIN_DIR) if e["name"].endswith(".conf") and e["name"] < "10-lac.conf")
    except OSError:
        return out
    for n in names:
        try:
            if re.search(rf"^\s*{key}\s", ex.read_text(f"{DROPIN_DIR}/{n}"), re.M | re.I):
                out.append(f"{DROPIN_DIR}/{n}")
        except OSError:
            pass
    return out


def _set_guards(a, ctx):
    _check_value(a)
    ex, remote = ctx.executor, getattr(ctx.executor, "remote", False)
    try:
        conf = ex.read_text(CONF)
    except OSError:
        conf = ""
    if not re.search(r"^\s*Include\s+/etc/ssh/sshd_config\.d/\*\.conf", conf, re.M):
        return [Guard("deny", T(f"{CONF} does not include {DROPIN_DIR}/*.conf, so a drop-in would not apply.",
                                f"{CONF} 가 {DROPIN_DIR}/*.conf 를 포함하지 않아 드롭인 설정이 적용되지 않습니다."))]
    me = ex.user if remote else ctx.app_user
    k, v = a["key"], a["value"]
    if remote and k == "PubkeyAuthentication" and v == "no":
        return [Guard("deny", T("LAC logs in to this server with its SSH key: turning off public-key login would lock LAC out.",
                                "LAC 는 이 서버에 SSH 키로 접속합니다: 공개키 로그인을 끄면 LAC 가 접속할 수 없게 됩니다."))]
    if remote and me == "root" and k == "PermitRootLogin" and v == "no":
        return [Guard("deny", T("LAC logs in to this server as root: PermitRootLogin no would lock LAC out.",
                                "LAC 가 이 서버에 root 로 접속합니다: PermitRootLogin no 는 LAC 를 차단합니다."))]
    g = []
    for f in _earlier(ex, k):
        g.append(Guard("warn", T(f"{f} sets {k} too and is read first: its value wins (verification will show it).",
                                 f"{f} 에도 {k} 가 있고 먼저 읽히므로 그 값이 적용됩니다 (검증에서 확인됩니다).")))
    msg = {("PasswordAuthentication", "no"): T("Accounts without an SSH key can no longer log in over SSH (LAC itself uses a key).",
                                               "SSH 키가 없는 계정은 SSH 로그인할 수 없게 됩니다 (LAC 는 키를 사용)."),
           ("PubkeyAuthentication", "no"): T("Key-based SSH logins stop working on this machine.", "이 컴퓨터에서 키 기반 SSH 로그인이 동작하지 않게 됩니다.")}
    g.append(Guard("confirm", msg.get((k, v), T(f"New SSH logins use {k} {v}; open sessions stay.", f"새 SSH 로그인부터 {k} {v} 가 적용되고 열린 세션은 유지됩니다."))))
    return g


def _snapshot(ctx):
    try:
        return ctx.executor.read_text(DROPIN)
    except OSError:
        return None


def _setting_plan(a, ctx, present=True):
    remote = getattr(ctx.executor, "remote", False)
    mid, blk = f"set-{a['key']}", (f"{a['key']} {a['value']}" if present else None)
    if remote:
        # no blockinfile backup: copies would pile up in sshd_config.d; Action.undo keeps its own snapshot
        return [managed.remote_step(ctx, DROPIN, mid, blk, backup=False), command_step(ctx, ["sshd", "-t"], become=True),
                command_step(ctx, ["systemctl", "reload", "ssh"], become=True)]
    return [managed.step(ctx, DROPIN, mid, blk), Step(["sshd", "-t"], note=T("whole configuration, drop-ins included", "드롭인을 포함한 전체 설정")),
            Step(["systemctl", "reload", "ssh"])]


def _setting_undo(a, ctx):
    """Put 10-lac.conf back as it was when the plan was built (sshd -t failed → nothing reloaded with the bad file)."""
    from .web import restore_local
    old = _snapshot(ctx)
    if getattr(ctx.executor, "remote", False):
        from ..remote import ansible_step
        st = [ansible_step(ctx, "ansible.builtin.copy", {"dest": DROPIN, "content": old}, become=True) if old is not None
              else command_step(ctx, ["rm", "-f", "--", DROPIN], become=True)]
        return st + [command_step(ctx, ["systemctl", "reload", "ssh"], become=True)]
    return [Step(api=lambda: restore_local(DROPIN, old), api_label=f"restore {DROPIN}"), Step(["systemctl", "reload", "ssh"])]


def effective_check(key, want: set[str] | None, desc) -> Check:
    def ok(r):
        m = re.search(rf"^{key.lower()} (\S+)", r.stdout, re.M)
        return bool(m) and (want is None or m.group(1) in want)
    return Check(desc, ["sshd", "-T"], ok, privileged=True)


register(Action(
    id="ssh.setting_set", area="services", title=T("Change an sshd setting", "sshd 설정 변경"), risk="high",
    privileged=True, helper=True, commands=["sshd", "systemctl"],
    summary=T(f"Writes the setting into {DROPIN} (read at the top of sshd_config: the first value sshd reads wins), checks the whole "
              "configuration with sshd -t and reloads ssh (open sessions stay). If sshd -t fails, the drop-in is put back.",
              f"설정을 {DROPIN} 에 씁니다 (sshd_config 맨 위에서 읽히며 sshd 는 처음 읽은 값을 씀). sshd -t 로 전체 설정을 검사한 뒤 "
              "ssh 를 reload 합니다 (열린 세션 유지). sshd -t 가 실패하면 드롭인을 되돌립니다."),
    params=[Param("key", kind="choice", choices=list(SETTINGS), required=True, validate=_key), Param("value", required=True, validate=_value)],
    guards=_set_guards, plan=_setting_plan, remote=_setting_plan, undo=_setting_undo,
    precheck=lambda a, ctx: T("Already set to this value by LAC.", "LAC 가 이미 이 값으로 설정했습니다.")
    if managed.blocks(_snapshot(ctx) or "").get(f"set-{a['key']}", "").strip() == f"{a['key']} {a['value']}" else None,
    verify=lambda a, ctx: [effective_check(a["key"], ALIASES.get(a["value"], {a["value"]}),
                                           T(f"sshd -T: {a['key'].lower()} {a['value']}", f"sshd -T: {a['key'].lower()} {a['value']}"))],
    cli=lambda a: [f"echo '{a['key']} {a['value']}' | sudo tee -a {DROPIN}", "sudo sshd -t && sudo systemctl reload ssh",
                   f"sudo sshd -T | grep -i '^{a['key'].lower()} '"],
))

register(Action(
    id="ssh.setting_reset", area="services", title=T("Reset an sshd setting", "sshd 설정 되돌리기"), risk="medium",
    privileged=True, helper=True, commands=["sshd", "systemctl"],
    summary=T(f"Removes LAC's line for this setting from {DROPIN}; sshd falls back to sshd_config or its built-in default.",
              f"{DROPIN} 에서 이 설정의 LAC 줄을 지웁니다. sshd 는 sshd_config 값이나 기본값으로 돌아갑니다."),
    params=[Param("key", kind="choice", choices=list(SETTINGS), required=True, validate=_key)],
    guards=lambda a, ctx: [Guard("confirm", T(f"New SSH logins use the {a['key']} value from sshd_config or the default.",
                                              f"새 SSH 로그인부터 sshd_config 의 {a['key']} 값이나 기본값이 적용됩니다."))],
    precheck=lambda a, ctx: None if f"set-{a['key']}" in managed.blocks(_snapshot(ctx) or "") else T("LAC has not set this.", "LAC 가 설정한 값이 없습니다."),
    plan=lambda a, ctx: _setting_plan(a, ctx, False), remote=lambda a, ctx: _setting_plan(a, ctx, False), undo=_setting_undo,
    cli=lambda a: [f"sudoedit {DROPIN}   # delete the {a['key']} line", "sudo sshd -t && sudo systemctl reload ssh", f"sudo sshd -T | grep -i '^{a['key'].lower()} '"],
    verify=lambda a, ctx: [Check(T(f"LAC line gone from {DROPIN}", f"{DROPIN} 에서 LAC 줄 제거됨"), ["grep", "-c", f"BEGIN LAC set-{a['key']}$", DROPIN],
                                 lambda r: r.stdout.strip() in ("0", ""), privileged=True),
                           effective_check(a["key"], None, T(f"sshd -T still reports {a['key'].lower()}", f"sshd -T 가 {a['key'].lower()} 보고"))],
))
