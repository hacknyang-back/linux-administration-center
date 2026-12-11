"""GPG symmetric encryption of files/folders (runs as the app account; on a remote target gpg runs as root there and the
output is chowned like the destination folder).

Passphrases go through --passphrase-fd 0 (stdin) with --pinentry-mode loopback. Remote: secret_file → --passphrase-file
(never in argv or Ansible arguments); the checks decrypt ON the target over the SSH channel's stdin.
--no-symkey-cache stops gpg-agent from caching the passphrase, otherwise a later
'decrypt with the wrong passphrase' could falsely succeed from the cache.
"""
from __future__ import annotations

import os

from .. import validators as V
from ..models import MASK
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step, secret_file
from .archive import _dest_dir, _sources

GPG_BASE = ["gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", "0", "--no-symkey-cache"]


def _remote(ctx) -> bool:
    return getattr(ctx.executor, "remote", False)


def _outputs(a, ctx) -> list[tuple[str, str, bool]]:
    """(source, output, is_dir)"""
    ext = ".asc" if a["armor"] else ".gpg"
    res = []
    for s in a["sources"]:
        base = os.path.basename(s)
        is_dir = ctx.executor.is_dir(s) and ctx.executor.stat(s).get("type") != "link"
        res.append((s, os.path.join(a["dest_dir"], base + (".tar" if is_dir else "") + ext), is_dir))
    return res


def _enc_plan(a, ctx):
    steps = []
    for src, out, is_dir in _outputs(a, ctx):
        target = src
        if is_dir:
            tmp = os.path.join(a["dest_dir"], f".{os.path.basename(src)}.lac-tmp.tar")
            steps.append(Step(["tar", "-C", os.path.dirname(src), "-cf", tmp, "--", os.path.basename(src)], timeout=3600,
                              note=T("Folders are packed with tar first (gpg encrypts single files)", "폴더는 먼저 tar 로 묶습니다 (gpg 는 파일 단위)")))
            target = tmp
        steps.append(Step(GPG_BASE + ["--symmetric", "--cipher-algo", a["cipher"]] + (["--armor"] if a["armor"] else [])
                          + ["-o", out, "--", target], stdin=a["passphrase"], stdin_display=MASK, timeout=3600))
        if is_dir:
            steps.append(Step(["rm", "-f", "--", target], note=T("Remove the temporary tar", "임시 tar 삭제")))
    return steps


def _in_tmp(ctx, fn):
    """Run fn(tmpdir) in a fresh mktemp -d on the executor's machine (the target for a remote server), then remove it."""
    ex = ctx.executor
    tmp = ex.run(["mktemp", "-d", "/tmp/lac-gpg-verify-XXXXXX"]).stdout.strip()
    if not tmp.startswith("/tmp/lac-gpg-verify-"):
        return False, "mktemp -d failed"
    try:
        return fn(tmp)
    finally:
        ex.run(["rm", "-rf", "--", tmp])


def _decrypt_to(ctx, path, passphrase, out) -> int:
    return ctx.executor.run(GPG_BASE + ["-o", out, "-d", "--", path], stdin=passphrase, stdin_display=MASK, timeout=3600).returncode


def _roundtrip(ctx, src, out, is_dir, passphrase):
    def check(tmp):
        ex, dec = ctx.executor, f"{tmp}/dec"
        if _decrypt_to(ctx, out, passphrase, dec) != 0:
            return False, "decryption with the correct passphrase FAILED"
        if not is_dir:
            h = [ln.split()[0] for ln in ex.run(["sha256sum", "--", src, dec]).stdout.splitlines()]
            return len(h) == 2 and h[0] == h[1], f"original  {h[0] if h else '?'}\ndecrypted {h[1] if len(h) > 1 else '?'}"
        ex.run(["mkdir", f"{tmp}/x"])
        ex.run(["tar", "-xf", dec, "-C", f"{tmp}/x"])
        r = ex.run(["diff", "-r", "--", src, f"{tmp}/x/{os.path.basename(src)}"])
        return r.returncode == 0, "diff -r: identical" if r.returncode == 0 else (r.stdout + r.stderr)[:600]
    return Check(T(f"Decrypt {os.path.basename(out)} (no cache) and compare", f"{os.path.basename(out)} 복호화(캐시 없음) 후 비교"),
                 api=lambda: _in_tmp(ctx, check), api_label="gpg --no-symkey-cache -d → mktemp -d, sha256sum / diff -r")


def _wrong_pw(ctx, out, passphrase):
    def check(tmp):
        rc = _decrypt_to(ctx, out, passphrase + "-wrong", f"{tmp}/x")
        return rc != 0, f"wrong passphrase → exit code {rc} ({'rejected as expected' if rc else 'ACCEPTED — passphrase caching problem!'})"
    return Check(T("A wrong passphrase is rejected", "틀린 비밀번호는 거부됨"), api=lambda: _in_tmp(ctx, check),
                 api_label="gpg -d with a wrong passphrase must fail")


def _gpg_remote(a) -> list[str]:
    """gpg argv for the target: same options, the passphrase read from the secret file instead of fd 0."""
    return [x for x in GPG_BASE if x not in ("--passphrase-fd", "0")] + ["--passphrase-file", a["_pwfile"]]


def _enc_remote(a, ctx):
    send, cleanup, a["_pwfile"] = secret_file(ctx, a, a["passphrase"], "gpg")
    steps = list(send)
    for src, out, is_dir in _outputs(a, ctx):
        target = src
        if is_dir:
            target = os.path.join(a["dest_dir"], f".{os.path.basename(src)}.lac-tmp.tar")
            steps.append(command_step(ctx, ["tar", "-C", os.path.dirname(src), "-cf", target, "--", os.path.basename(src)]))
        steps.append(command_step(ctx, _gpg_remote(a) + ["--symmetric", "--cipher-algo", a["cipher"]] + (["--armor"] if a["armor"] else [])
                                  + ["-o", out, "--", target], become=True))
        steps.append(command_step(ctx, ["chown", f"--reference={a['dest_dir']}", "--", out], become=True))
        if is_dir:
            steps.append(command_step(ctx, ["rm", "-f", "--", target]))
    return steps + cleanup


def _enc_verify(a, ctx):
    checks = []
    for src, out, is_dir in _outputs(a, ctx):
        checks.append(Check(T(f"{os.path.basename(out)}: OpenPGP symmetric packet", f"{os.path.basename(out)}: OpenPGP 대칭키 패킷"),
                            ["gpg", "--batch", "--pinentry-mode", "cancel", "--list-packets", "--", out],
                            lambda r: "symkey enc packet" in (r.stdout + r.stderr)))
        checks.append(_roundtrip(ctx, src, out, is_dir, a["passphrase"]))
    if a["sources"]:
        checks.append(_wrong_pw(ctx, _outputs(a, ctx)[0][1], a["passphrase"]))
    return checks


def _enc_guards(a, ctx):
    exist = [o for _, o, _ in _outputs(a, ctx) if ctx.executor.exists(o)]
    if exist:
        return [Guard("confirm", T(f"Overwrite existing: {', '.join(os.path.basename(x) for x in exist)}",
                                   f"기존 파일 덮어쓰기: {', '.join(os.path.basename(x) for x in exist)}"))]
    return []


register(Action(
    id="gpg.encrypt", area="encryption", title=T("Encrypt with GPG", "GPG 암호화"), risk="low",
    commands=["gpg", "tar"],
    summary=T("gpg --symmetric --cipher-algo AES256 encrypts with a passphrase. Original files are kept.",
              "gpg --symmetric --cipher-algo AES256 으로 비밀번호 암호화합니다. 원본은 유지됩니다."),
    params=[Param("sources", kind="list", required=True, validate=_sources),
            Param("dest_dir", kind="path", required=True, validate=_dest_dir),
            Param("passphrase", kind="secret", required=True),
            Param("cipher", kind="choice", choices=["AES256", "AES192", "AES", "CAMELLIA256", "TWOFISH"], default="AES256"),
            Param("armor", kind="bool", default=False)],
    plan=_enc_plan, verify=_enc_verify, guards=_enc_guards, remote=_enc_remote,
    undo=lambda a, ctx: secret_file(ctx, a, "", "gpg")[1] if _remote(ctx) else [],
    result=lambda a, ctx, steps: {"outputs": [o for _, o, _ in _outputs(a, ctx)]},
))


def _gpg_file(v, ctx):
    v = V.abs_path(v, "source")
    if not ctx.executor.exists(v):
        raise V.ValidationError("source", "does not exist")
    if not v.endswith((".gpg", ".asc", ".pgp")):
        raise V.ValidationError("source", "expected a .gpg / .asc / .pgp file")
    return v


def _dec_out(a) -> str:
    base = os.path.basename(a["source"])
    for ext in (".gpg", ".asc", ".pgp"):
        if base.endswith(ext):
            base = base[: -len(ext)]
    return os.path.join(a["dest_dir"], base)


def _dec_plan(a, ctx):
    out = _dec_out(a)
    steps = [Step(GPG_BASE + ["-o", out, "-d", "--", a["source"]], stdin=a["passphrase"], stdin_display=MASK, timeout=3600)]
    if a["extract_tar"] and out.endswith(".tar"):
        steps.append(Step(["tar", "-xf", out, "-C", a["dest_dir"], "--no-same-owner"]))
        steps.append(Step(["rm", "-f", "--", out]))
    return steps


def _dec_remote(a, ctx):
    out = _dec_out(a)
    send, cleanup, a["_pwfile"] = secret_file(ctx, a, a["passphrase"], "gpg")
    steps = send + [command_step(ctx, _gpg_remote(a) + ["-o", out, "-d", "--", a["source"]], become=True),
                    command_step(ctx, ["chown", f"--reference={a['dest_dir']}", "--", out], become=True)]
    if a["extract_tar"] and out.endswith(".tar"):
        steps += [command_step(ctx, ["tar", "-xf", out, "-C", a["dest_dir"], "--no-same-owner"]), command_step(ctx, ["rm", "-f", "--", out])]
    return steps + cleanup


def _dec_verify(a, ctx):
    out = _dec_out(a)
    if a["extract_tar"] and out.endswith(".tar"):
        return [Check(T("Extracted folder exists", "해제된 폴더 존재"), ["ls", "-la", "--", a["dest_dir"]])]
    return [Check(T("Decrypted file exists", "복호화 파일 존재"), ["stat", "-c", "%s bytes %n", out]),
            Check(T("File type", "파일 형식"), ["file", "-b", "--", out], lambda r: True)]


register(Action(
    id="gpg.decrypt", area="encryption", title=T("Decrypt with GPG", "GPG 복호화"), risk="low", commands=["gpg", "tar"],
    summary=T("gpg -d decrypts; a wrong passphrase fails with 'Bad session key'.", "gpg -d 로 복호화합니다. 비밀번호가 틀리면 'Bad session key' 로 실패합니다."),
    params=[Param("source", kind="path", required=True, validate=_gpg_file),
            Param("dest_dir", kind="path", required=True, validate=_dest_dir),
            Param("passphrase", kind="secret", required=True),
            Param("extract_tar", kind="bool", default=True)],
    plan=_dec_plan, verify=_dec_verify, remote=_dec_remote,
    undo=lambda a, ctx: secret_file(ctx, a, "", "gpg")[1] if _remote(ctx) else [],
    guards=lambda a, ctx: [Guard("confirm", T(f"{_dec_out(a)} exists and will be overwritten.", f"{_dec_out(a)} 가 있어 덮어씁니다."))]
    if ctx.executor.exists(_dec_out(a)) else [],
))
