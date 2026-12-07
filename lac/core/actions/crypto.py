"""GPG symmetric encryption of files/folders (runs as the app account).

Passphrases go through --passphrase-fd 0 (stdin) with --pinentry-mode loopback.
--no-symkey-cache stops gpg-agent from caching the passphrase, otherwise a later
'decrypt with the wrong passphrase' could falsely succeed from the cache.
"""
from __future__ import annotations

import os
import tempfile

from .. import archive_api as A
from .. import validators as V
from ..models import MASK
from ..registry import Action, Check, Guard, Param, Step, T, register
from .archive import _dest_dir, _sources

GPG_BASE = ["gpg", "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback", "--passphrase-fd", "0", "--no-symkey-cache"]


def _outputs(a) -> list[tuple[str, str, bool]]:
    """(source, output, is_dir)"""
    ext = ".asc" if a["armor"] else ".gpg"
    res = []
    for s in a["sources"]:
        base = os.path.basename(s)
        is_dir = os.path.isdir(s) and not os.path.islink(s)
        res.append((s, os.path.join(a["dest_dir"], base + (".tar" if is_dir else "") + ext), is_dir))
    return res


def _enc_plan(a, ctx):
    steps = []
    for src, out, is_dir in _outputs(a):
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


def _decrypt_to(ctx, path, passphrase, out) -> int:
    r = ctx.executor.run(GPG_BASE + ["-o", out, "-d", "--", path], stdin=passphrase, timeout=3600)
    return r.returncode


def _roundtrip(ctx, src, out, is_dir, passphrase):
    def check():
        with tempfile.TemporaryDirectory(prefix="lac-gpg-verify-") as tmp:
            dec = os.path.join(tmp, "dec")
            if _decrypt_to(ctx, out, passphrase, dec) != 0:
                return False, "decryption with the correct passphrase FAILED"
            if not is_dir:
                a, b = A.sha256_file(src), A.sha256_file(dec)
                return a == b, f"original  {a}\ndecrypted {b}"
            ex_dir = os.path.join(tmp, "x")
            os.mkdir(ex_dir)
            ctx.executor.run(["tar", "-xf", dec, "-C", ex_dir])
            base = os.path.dirname(src)
            orig = A.walk_files(base, [os.path.basename(src)])
            bad = [rel for rel, ab in orig.items()
                   if not os.path.isfile(os.path.join(ex_dir, rel)) or A.sha256_file(ab) != A.sha256_file(os.path.join(ex_dir, rel))]
            return not bad, f"{len(orig) - len(bad)}/{len(orig)} files identical (SHA-256)" + ("\ndiffer: " + ", ".join(bad[:10]) if bad else "")
    return Check(T(f"Decrypt {os.path.basename(out)} (no cache) and compare SHA-256", f"{os.path.basename(out)} 복호화(캐시 없음) 후 SHA-256 비교"),
                 api=check, api_label="gpg --no-symkey-cache -d → temp, sha256 compare")


def _wrong_pw(ctx, out, passphrase):
    def check():
        with tempfile.TemporaryDirectory(prefix="lac-gpg-neg-") as tmp:
            rc = _decrypt_to(ctx, out, passphrase + "-wrong", os.path.join(tmp, "x"))
            return rc != 0, f"wrong passphrase → exit code {rc} ({'rejected as expected' if rc else 'ACCEPTED — passphrase caching problem!'})"
    return Check(T("A wrong passphrase is rejected", "틀린 비밀번호는 거부됨"), api=check, api_label="gpg -d with a wrong passphrase must fail")


def _enc_verify(a, ctx):
    checks = []
    for src, out, is_dir in _outputs(a):
        checks.append(Check(T(f"{os.path.basename(out)}: OpenPGP symmetric packet", f"{os.path.basename(out)}: OpenPGP 대칭키 패킷"),
                            ["gpg", "--batch", "--pinentry-mode", "cancel", "--list-packets", "--", out],
                            lambda r: "symkey enc packet" in (r.stdout + r.stderr)))
        checks.append(_roundtrip(ctx, src, out, is_dir, a["passphrase"]))
    if a["sources"]:
        checks.append(_wrong_pw(ctx, _outputs(a)[0][1], a["passphrase"]))
    return checks


def _enc_guards(a, ctx):
    exist = [o for _, o, _ in _outputs(a) if ctx.executor.exists(o)]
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
    plan=_enc_plan, verify=_enc_verify, guards=_enc_guards,
    result=lambda a, ctx, steps: {"outputs": [o for _, o, _ in _outputs(a)]},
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
    plan=_dec_plan, verify=_dec_verify,
    guards=lambda a, ctx: [Guard("confirm", T(f"{_dec_out(a)} exists and will be overwritten.", f"{_dec_out(a)} 가 있어 덮어씁니다."))]
    if ctx.executor.exists(_dec_out(a)) else [],
))
