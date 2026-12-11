"""SSH public keys per user: ~USER/.ssh/authorized_keys (sshd(8) AUTHORIZED_KEYS FILE FORMAT).

Each key LAC adds is its own block `# BEGIN LAC key-<fp>` … so keys written by hand stay untouched and only LAC's keys can be
removed here. ~/.ssh (0700) and the file (0600) belong to the user — sshd's StrictModes refuses group/other-writable ones.
Fingerprints are SHA256 of the base64 key blob, the same value `ssh-keygen -lf` prints.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re

from .. import managed
from .. import policy
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step

TYPES = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
         "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com")
COMMENT_RE = re.compile(r"[^\x00-\x1f]{0,200}")


def fingerprint(blob_b64: str) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(blob_b64)).digest()).decode().rstrip("=")


def parse_line(line: str) -> dict | None:
    """type, fingerprint, comment, options of one authorized_keys line (None for blanks, comments, garbage)."""
    f = line.strip().split()
    if not f or f[0].startswith("#"):
        return None
    i = next((k for k, x in enumerate(f) if x in TYPES), None)
    if i is None or i + 1 >= len(f):
        return None
    try:
        fp = fingerprint(f[i + 1])
    except (binascii.Error, ValueError):
        return None
    return {"type": f[i], "fingerprint": fp, "comment": " ".join(f[i + 2:]), "options": " ".join(f[:i])}


def parse(text: str) -> list[dict]:
    lac = {b.strip() for b in managed.blocks(text).values()}
    out = []
    for ln in text.splitlines():
        k = parse_line(ln)
        if k:
            k["lac"] = ln.strip() in lac
            out.append(k)
    return out


def mid(fp: str) -> str:
    return "key-" + re.sub(r"[^A-Za-z0-9]", "_", fp[7:27])


def _key(v, ctx):
    v = " ".join(str(v or "").split())
    f = v.split(" ")
    if len(f) < 2 or f[0] not in TYPES:
        raise V.ValidationError("key", f"one public key line: TYPE BASE64 [comment], TYPE one of {', '.join(TYPES[:3])}, … (no options)")
    try:
        if not base64.b64decode(f[1], validate=True)[4:4 + len(f[0])] == f[0].encode():
            raise ValueError
    except (binascii.Error, ValueError):
        raise V.ValidationError("key", "the base64 part is not a key of that type (paste the .pub file content)")
    if not COMMENT_RE.fullmatch(" ".join(f[2:])):
        raise V.ValidationError("key", "comment has control characters")
    return v


def _user(v, ctx):
    v = V.name(v, "user")
    info = policy.user_info(v, ctx)
    if not info:
        raise V.ValidationError("user", f"no such user: {v} (getent passwd)")
    if not info.pw_dir.startswith("/") or info.pw_dir == "/":
        raise V.ValidationError("user", f"{v} has no usable home directory ({info.pw_dir})")
    return v


def files(ctx, user):
    info = policy.user_info(user, ctx)
    return info, f"{info.pw_dir}/.ssh", f"{info.pw_dir}/.ssh/authorized_keys"


def _owner(info) -> str:
    return f"{info.pw_uid}:{info.pw_gid}"


def _plan(a, ctx, block):
    info, d, f = files(ctx, a["user"])
    m = mid(fingerprint(a["key"].split()[1]) if block else a["fingerprint"])
    if getattr(ctx.executor, "remote", False):
        return ([command_step(ctx, ["install", "-d", "-m", "700", "-o", str(info.pw_uid), "-g", str(info.pw_gid), "--", d], become=True)] if block else []) + [
            managed.remote_step(ctx, f, m, block, backup=False, mode="0600"),
            command_step(ctx, ["chown", _owner(info), "--", f], become=True)]
    return ([Step(["install", "-d", "-m", "700", "-o", str(info.pw_uid), "-g", str(info.pw_gid), "--", d],
                  note=T("~/.ssh must belong to the user, mode 700 (sshd StrictModes)", "~/.ssh 는 사용자 소유, 권한 700 이어야 합니다 (sshd StrictModes)"))] if block else []) + [
        Step(api=managed.root_api(lambda: managed.apply_local(ctx.executor, f, m, block, None, mode=0o600)),
             api_label=f"{'write' if block else 'remove'} LAC block '{m}' in {f} (mode 0600)"),
        Step(["chown", _owner(info), "--", f])]


def _has(a, ctx, fp, present=True):
    _, _, f = files(ctx, a["user"])
    return Check(T(f"ssh-keygen -lf {f}: {fp} {'listed' if present else 'gone'}", f"ssh-keygen -lf {f}: {fp} {'있음' if present else '없음'}"),
                 ["ssh-keygen", "-lf", f], lambda r: (fp in r.stdout) == present, privileged=True)


def _read_plan(a, ctx):
    _, _, f = files(ctx, a["user"])
    return [Step(["cat", "--", f], ok_codes=(0, 1))]


register(Action(
    id="sshkey.read", area="users", title=T("SSH keys (authorized_keys)", "SSH 키 (authorized_keys)"), risk="read", privileged=True,
    readonly=True, commands=["cat"], summary=T("~USER/.ssh/authorized_keys: the public keys that may log in as USER.",
                                              "~사용자/.ssh/authorized_keys: 그 사용자로 로그인할 수 있는 공개 키 목록."),
    params=[Param("user", required=True, validate=_user)], plan=_read_plan,
))


def _current(ctx, user) -> list[dict] | None:
    """keys in the file; None = unknown (locally outside the helper the app user cannot read another user's file — the helper,
    running as root, re-evaluates the guards with the real content and its deny is final)."""
    _, _, f = files(ctx, user)
    remote = getattr(ctx.executor, "remote", False)
    r = ctx.executor.run((["sudo", "-n"] if remote else []) + ["cat", "--", f])
    if r.returncode == 0:
        return parse(r.stdout)
    return [] if remote or getattr(ctx, "in_helper", False) else None


register(Action(
    id="sshkey.add", area="users", title=T("Add SSH key", "SSH 키 추가"), risk="medium", privileged=True, helper=True,
    commands=["install", "chown", "ssh-keygen"],
    summary=T("Adds one public key line (the content of id_ed25519.pub) to ~USER/.ssh/authorized_keys; whoever holds the matching "
              "private key can then log in as USER without a password.",
              "공개 키 한 줄 (id_ed25519.pub 내용) 을 ~사용자/.ssh/authorized_keys 에 추가합니다. 짝이 되는 개인 키를 가진 사람은 "
              "비밀번호 없이 그 사용자로 로그인할 수 있습니다."),
    params=[Param("user", required=True, validate=_user), Param("key", required=True, validate=_key)],
    precheck=lambda a, ctx: T("This key is already authorized.", "이 키는 이미 등록되어 있습니다.")
    if any(k["fingerprint"] == fingerprint(a["key"].split()[1]) for k in (_current(ctx, a["user"]) or [])) else None,
    guards=lambda a, ctx: policy.account_guards(a["user"], ctx, T("A key lets someone log in as this account.", "키로 이 계정에 로그인할 수 있게 됩니다."))
    + [Guard("confirm", T(f"Authorize {fingerprint(a['key'].split()[1])} ({a['key'].split()[0]}) for {a['user']}.",
                          f"{a['user']} 에 {fingerprint(a['key'].split()[1])} ({a['key'].split()[0]}) 키를 등록합니다."))],
    plan=lambda a, ctx: _plan(a, ctx, a["key"]), remote=lambda a, ctx: _plan(a, ctx, a["key"]),
    verify=lambda a, ctx: [_has(a, ctx, fingerprint(a["key"].split()[1])),
                           Check(T("owner and mode (sshd StrictModes)", "소유자와 권한 (sshd StrictModes)"),
                                 ["stat", "-c", "%a %U", files(ctx, a["user"])[2]], lambda r: r.stdout.split() == ["600", a["user"]], privileged=True)],
    cli=lambda a: [f"sudo install -d -m 700 -o {a['user']} -g {a['user']} ~{a['user']}/.ssh",
                   f"echo '{a['key']}' | sudo tee -a ~{a['user']}/.ssh/authorized_keys", f"sudo chown {a['user']}: ~{a['user']}/.ssh/authorized_keys",
                   f"sudo chmod 600 ~{a['user']}/.ssh/authorized_keys", f"sudo ssh-keygen -lf ~{a['user']}/.ssh/authorized_keys"],
))


def _remove_fp(v, ctx):
    v = str(v or "").strip()
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", v):
        raise V.ValidationError("fingerprint", "SHA256:… as shown in the key list")
    return v


def _remove_guards(a, ctx):
    cur = _current(ctx, a["user"])
    k = next((k for k in cur or [] if k["fingerprint"] == a["fingerprint"]), None)
    if cur is not None and not k:
        return [Guard("deny", T("No such key in authorized_keys.", "authorized_keys 에 그 키가 없습니다."))]
    if k and not k["lac"]:
        return [Guard("deny", T("This key was not added by LAC; edit authorized_keys by hand to remove it.",
                                "LAC 가 추가한 키가 아닙니다. 지우려면 authorized_keys 를 직접 편집하세요."))]
    return [Guard("confirm", T(f"Remove {a['fingerprint']} from {a['user']}: that key can no longer log in.",
                               f"{a['user']} 에서 {a['fingerprint']} 를 지웁니다. 그 키로는 더 이상 로그인할 수 없습니다."))]


register(Action(
    id="sshkey.remove", area="users", title=T("Remove SSH key", "SSH 키 삭제"), risk="medium", privileged=True, helper=True,
    commands=["chown", "ssh-keygen"], summary=T("Removes a key LAC added from ~USER/.ssh/authorized_keys.",
                                                "LAC 가 추가한 키를 ~사용자/.ssh/authorized_keys 에서 지웁니다."),
    params=[Param("user", required=True, validate=_user), Param("fingerprint", required=True, validate=_remove_fp)],
    guards=_remove_guards,
    plan=lambda a, ctx: _plan(a, ctx, None), remote=lambda a, ctx: _plan(a, ctx, None),
    verify=lambda a, ctx: [_has(a, ctx, a["fingerprint"], False)],
))
