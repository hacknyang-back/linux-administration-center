"""Compression actions: real CLI where safe, internal API where a CLI would leak the password."""
from __future__ import annotations

import json
import os
import shlex

from .. import archive_api as A
from .. import validators as V
from ..remote import ansible_step, command_step
from ..registry import Action, Check, Guard, Param, Step, T, register
from .common import exists_check

FORMAT_CHOICES = list(A.FORMATS)
DEFAULT_LEVEL = {"zip": 6, "zip-aes": 6, "tar": 0, "tar.gz": 6, "tar.bz2": 9, "tar.xz": 6, "7z": 5, "7z-aes": 5}
COMPRESSOR = {"tar.gz": "gzip", "tar.bz2": "bzip2", "tar.xz": "xz"}


def _sources(v, ctx):
    if not v:
        raise V.ValidationError("sources", "select at least one file or folder")
    paths = [V.abs_path(p, "sources") for p in v]
    parents = {os.path.dirname(p) for p in paths}
    if len(parents) != 1:
        raise V.ValidationError("sources", "all selected items must be in the same folder")
    for p in paths:
        if not ctx.executor.exists(p):
            raise V.ValidationError("sources", f"{p} does not exist")
        if not ctx.executor.access(p, "r"):
            raise V.ValidationError("sources", f"{p} is not readable by {ctx.app_user}")
    return paths


def _dest_dir(v, ctx):
    v = V.abs_path(v, "dest_dir")
    if not ctx.executor.is_dir(v):
        raise V.ValidationError("dest_dir", "folder does not exist")
    if not ctx.executor.access(v, "w"):
        raise V.ValidationError("dest_dir", f"not writable by {ctx.app_user}")
    return v


def _archive_name(v, ctx):
    v = str(v).strip()
    if not v or "/" in v or v in (".", "..") or v.startswith("-") or len(v) > 200 or any(ord(c) < 32 or c == "\x7f" for c in v):
        raise V.ValidationError("name", "invalid file name")
    return v


# Remote targets: plain zip / tar formats only (a password would have to travel in Ansible arguments); the archive is
# read ON the target by this fixed program (path as argv) so the zip-slip guard and checks see the target's file.
REMOTE_FORMATS = ("zip", "tar", "tar.gz", "tar.bz2", "tar.xz")
LIST_PY = r'''import json,sys,tarfile,zipfile
p=sys.argv[1];r=[]
if zipfile.is_zipfile(p):
  for i in zipfile.ZipFile(p).infolist():r.append({"name":i.filename,"size":i.file_size,"compressed":i.compress_size,"dir":i.is_dir(),"encrypted":bool(i.flag_bits&1),"method":"AES" if i.compress_type==99 else ("ZipCrypto" if i.flag_bits&1 else "")})
else:
  with tarfile.open(p) as t:
    for m in t.getmembers():r.append({"name":m.name,"size":m.size,"dir":m.isdir(),"encrypted":False,"method":"symlink" if m.issym() else ""})
print(json.dumps(r))'''


ENC_REMOTE = "this archive is encrypted; extracting it needs the password, which LAC does not send to a remote server"


def _remote(ctx) -> bool:
    return getattr(ctx.executor, "remote", False)


def members(ex, path: str, password=None) -> list[dict]:
    """Archive listing from the machine that holds it (local library, or LIST_PY over SSH)."""
    if not getattr(ex, "remote", False):
        return A.list_members(path, password)
    if A.detect(path) not in REMOTE_FORMATS:
        raise V.ValidationError("archive", "on a remote server only zip and tar archives are supported")
    r = ex.run(["python3", "-c", LIST_PY, path], timeout=300)
    if r.returncode:
        raise V.ValidationError("archive", f"cannot read archive: {r.stderr.strip()[-200:]}")
    return json.loads(r.stdout)


def _remote_fmt(a):
    if a.get("password") or a.get("format", "zip") not in REMOTE_FORMATS:
        raise V.ValidationError("format", "on a remote server: zip or tar formats without a password "
                                          "(LAC never puts passwords into Ansible arguments)")


def out_path(a) -> str:
    ext = A.FORMATS[a["format"]]
    name = a["name"]
    if not name.lower().endswith(ext):
        name += ext
    return os.path.join(a["dest_dir"], name)


def _base_names(a):
    base = os.path.dirname(a["sources"][0])
    return base, [os.path.basename(p) for p in a["sources"]]


def _level(a) -> int:
    return DEFAULT_LEVEL[a["format"]] if a["level"] is None else a["level"]


def _create_plan(a, ctx):
    out = out_path(a)
    base, names = _base_names(a)
    fmt, lvl, pw = a["format"], _level(a), a["password"]
    if fmt in ("zip-aes", "7z-aes") and not pw:
        raise V.ValidationError("password", "required for encrypted formats")
    if fmt == "zip":
        return [Step(["zip", "-r", "-q", "-X", f"-{lvl}", out, "--"] + names, cwd=base, timeout=3600,
                     note=T(f"Run in {base}", f"{base} 에서 실행"))]
    if fmt == "tar":
        return [Step(["tar", "-C", base, "-cf", out, "--"] + names, timeout=3600)]
    if fmt in COMPRESSOR:
        return [Step(["tar", "-I", f"{COMPRESSOR[fmt]} -{lvl}", "-C", base, "-cf", out, "--"] + names, timeout=3600,
                     note=T(f"-I runs '{COMPRESSOR[fmt]} -{lvl}' as the compressor (level {lvl})",
                            f"-I 로 압축 프로그램 '{COMPRESSOR[fmt]} -{lvl}' 지정 (수준 {lvl})"))]
    if fmt == "7z" and ctx.executor.which("7z"):
        return [Step(["7z", "a", f"-mx={lvl}", "-bd", "-y", out, "--"] + names, cwd=base, timeout=3600)]
    if fmt == "7z":
        return [Step(api=lambda: A.create_7z(out, base, names, None, lvl),
                     api_label=f"py7zr.SevenZipFile('{out}', 'w', LZMA2 preset {lvl})",
                     note=T("7z CLI (p7zip-full) not installed: using py7zr", "7z CLI(p7zip-full) 미설치: py7zr 사용"))]
    if fmt == "zip-aes":
        return [Step(api=lambda: A.create_zip_aes(out, base, names, pw, lvl),
                     api_label=f"pyzipper.AESZipFile('{out}', 'w', encryption=WZ_AES, nbits=256)",
                     note=T("Internal API: no CLI ran, so the password never appears in the process list. "
                            "(zip -e would produce weak ZipCrypto, not AES.)",
                            "내부 API: CLI 를 실행하지 않아 비밀번호가 프로세스 목록에 노출되지 않습니다. "
                            "(zip -e 는 AES 가 아닌 약한 ZipCrypto 입니다.)"))]
    if fmt == "7z-aes":
        return [Step(api=lambda: A.create_7z(out, base, names, pw, lvl),
                     api_label=f"py7zr.SevenZipFile('{out}', 'w', AES-256-SHA256, header_encryption=True)",
                     note=T("Internal API: 7z -pPASSWORD would expose the password in ps.",
                            "내부 API: 7z -p비밀번호 는 ps 에 비밀번호가 노출됩니다."))]
    raise V.ValidationError("format", "unsupported")


def _create_cli(a):
    out = out_path(a)
    base, names = _base_names(a)
    q = " ".join(shlex.quote(n) for n in names)
    lvl = _level(a)
    if a["format"] == "zip-aes":
        return [f"cd {shlex.quote(base)} && 7z a -tzip -mem=AES256 -mx={lvl} -p {shlex.quote(out)} {q}   # -p alone prompts for the password",
                f"# NOT AES: zip -e -r {shlex.quote(out)} {q}   (ZipCrypto, easily cracked)"]
    if a["format"] == "7z-aes":
        return [f"cd {shlex.quote(base)} && 7z a -mhe=on -mx={lvl} -p {shlex.quote(out)} {q}   # prompts; never write -pSECRET"]
    if a["format"] == "7z":
        return [f"cd {shlex.quote(base)} && 7z a -mx={lvl} {shlex.quote(out)} {q}"]
    return []


def _create_verify(a, ctx):
    out = out_path(a)
    base, names = _base_names(a)
    pw = a["password"]
    checks = [exists_check(out)]
    if a["format"] == "zip-aes":
        checks.append(Check(T("Every entry is WinZip AES-256 (method 99), not ZipCrypto", "모든 항목이 ZipCrypto 가 아닌 WinZip AES-256(방식 99)"),
                            api=lambda: A.zip_aes_report(out), api_label="zipfile: inspect compress_type & AE-x extra field"))
        if ctx.executor.which("7z"):
            checks.append(Check(T("7z reports AES-256", "7z 가 AES-256 으로 표시"), ["7z", "l", "-slt", out],
                                lambda r: "AES-256" in r.stdout))
    elif a["format"] == "7z-aes":
        checks.append(Check(T("Archive requires a password", "압축 파일에 비밀번호 필요"),
                            api=lambda: (A.is_encrypted(out), "needs_password() = %s" % A.is_encrypted(out)),
                            api_label="py7zr.SevenZipFile.needs_password()"))
    elif a["format"] == "zip":
        checks.append(Check(T("unzip integrity test", "unzip 무결성 테스트"), ["unzip", "-tq", out]))
    elif a["format"].startswith("tar"):
        checks.append(Check(T("tar can list the archive", "tar 목록 확인"), ["tar", "-tf", out]))
    elif a["format"] == "7z" and ctx.executor.which("7z"):
        checks.append(Check(T("7z integrity test", "7z 무결성 테스트"), ["7z", "t", out]))
    if _remote(ctx):
        if a["format"].startswith("tar"):
            checks.append(Check(T("Archive content equals the originals (tar --compare)", "압축 내용이 원본과 같음 (tar --compare)"),
                                ["tar", "--compare", "-f", out, "-C", base]))
        return checks
    checks.append(Check(T("Test-extract to a temp dir and compare SHA-256 with originals", "임시 폴더에 해제 후 원본과 SHA-256 비교"),
                        api=lambda: A.roundtrip_check(out, base, names, pw), api_label="extract + hashlib.sha256 compare"))
    return checks


def _create_guards(a, ctx):
    out = out_path(a)
    if ctx.executor.exists(out):
        return [Guard("deny", T(f"{out} already exists. Choose another name.", f"{out} 가 이미 있습니다. 다른 이름을 선택하세요."))]
    if a["format"] == "zip" and a["password"]:
        return [Guard("deny", T("Plain ZIP has no password option here; choose 'ZIP (AES-256)'.",
                                "일반 ZIP 에는 비밀번호를 쓰지 않습니다. 'ZIP (AES-256)' 을 선택하세요."))]
    for s in a["sources"]:
        if os.path.normpath(out).startswith(s.rstrip("/") + "/"):
            return [Guard("warn", T("The archive is being written inside a folder that is being compressed.",
                                    "압축 대상 폴더 안에 결과 파일을 저장합니다."))]
    return []


def _create_result(a, ctx, steps):
    out = out_path(a)
    try:
        st = ctx.executor.stat(out)
        return {"output": out, "size": st["size"]}
    except OSError:
        return {"output": out}


register(Action(
    id="archive.create", area="compression", title=T("Compress", "압축"), risk="low",
    commands=["zip", "tar", "gzip", "bzip2", "xz", "7z", "unzip"],
    summary=T("Creates ZIP / TAR(.gz/.bz2/.xz) / 7z archives. Encrypted ZIP uses real AES-256 (pyzipper), encrypted 7z uses py7zr.",
              "ZIP / TAR(.gz/.bz2/.xz) / 7z 압축을 만듭니다. 암호화 ZIP 은 실제 AES-256(pyzipper), 암호화 7z 는 py7zr 을 사용합니다."),
    params=[Param("sources", kind="list", required=True, validate=_sources),
            Param("dest_dir", kind="path", required=True, validate=_dest_dir),
            Param("name", required=True, validate=_archive_name),
            Param("format", kind="choice", choices=FORMAT_CHOICES, default="zip"),
            Param("level", kind="int", validate=lambda v, c: V.int_range(v, 0, 9, "level")),
            Param("password", kind="secret")],
    plan=_create_plan, verify=_create_verify, guards=_create_guards, cli=_create_cli, result=_create_result,
    remote=lambda a, ctx: _remote_fmt(a) or [ansible_step(ctx, "ansible.builtin.command", {"argv": st.argv, "chdir": st.cwd}) if st.cwd
                                             else command_step(ctx, st.argv) for st in _create_plan(a, ctx)],
))


# ----------------------------------------------------------------- extract
def _archive(v, ctx):
    v = V.abs_path(v, "archive")
    if not ctx.executor.exists(v):
        raise V.ValidationError("archive", "does not exist")
    if not A.detect(v):
        raise V.ValidationError("archive", "unsupported archive type (zip, tar, tar.gz, tar.bz2, tar.xz, 7z)")
    return v


def _needs_api(a, ctx) -> bool:
    fmt = A.detect(a["archive"])
    if _remote(ctx):
        return any(m["encrypted"] for m in members(ctx.executor, a["archive"]))
    if fmt in ("zip", "7z"):
        try:
            if A.is_encrypted(a["archive"]):
                return True
        except Exception:  # noqa: BLE001
            return True
    return fmt == "7z" and not ctx.executor.which("7z")


def _extract_plan(a, ctx):
    arc, dest = a["archive"], a["dest_dir"]
    fmt = A.detect(arc)
    if _needs_api(a, ctx):
        if fmt == "zip" or fmt == "7z":
            enc = A.is_encrypted(arc)
            if enc and not a["password"]:
                raise V.ValidationError("password", "this archive is encrypted; enter the password")
            lib = "pyzipper.AESZipFile" if fmt == "zip" else "py7zr.SevenZipFile"
            return [Step(api=lambda: A.extract_api(arc, dest, a["password"]), api_label=f"{lib}('{arc}').extractall('{dest}')",
                         note=T("Internal API keeps the password out of the process list.",
                                "내부 API 로 비밀번호가 프로세스 목록에 노출되지 않습니다."))]
    if fmt == "zip":
        return [Step(["unzip", "-q", "-o", arc, "-d", dest], timeout=3600)]
    if fmt == "7z":
        return [Step(["7z", "x", "-y", "-bd", f"-o{dest}", arc], timeout=3600)]
    return [Step(["tar", "-xf", arc, "-C", dest, "--no-same-owner"], timeout=3600,
                 note=T("tar detects gzip/bzip2/xz automatically", "tar 가 gzip/bzip2/xz 를 자동 감지"))]


def _extract_guards(a, ctx):
    if _remote(ctx):
        _remote_fmt({"password": a["password"], "format": A.detect(a["archive"])})
        if _needs_api(a, ctx):     # encrypted: the password would have to travel in Ansible arguments
            raise V.ValidationError("archive", ENC_REMOTE)
    elif _needs_api(a, ctx) and A.is_encrypted(a["archive"]) and not a["password"]:
        raise V.ValidationError("password", "this archive is encrypted; enter the password")
    if _remote(ctx):
        ms = members(ctx.executor, a["archive"])
        bad = [m["name"] for m in ms if m["name"].startswith("/") or ".." in m["name"].replace("\\", "/").split("/")]
        ok, msg = not bad, "unsafe member paths: " + ", ".join(bad[:10])
    else:
        ok, msg = A.safe_member_names(a["archive"], a["password"])
    if not ok:
        return [Guard("deny", T(f"Refusing to extract: {msg}", f"해제 거부: {msg}"))]
    try:
        names = {m["name"].split("/")[0] for m in members(ctx.executor, a["archive"], a["password"])}
    except Exception:  # noqa: BLE001
        names = set()
    clash = [n for n in names if n and ctx.executor.exists(os.path.join(a["dest_dir"], n))]
    if clash:
        return [Guard("confirm", T(f"Existing items will be overwritten in {a['dest_dir']}: {', '.join(sorted(clash)[:5])}",
                                   f"{a['dest_dir']} 의 기존 항목을 덮어씁니다: {', '.join(sorted(clash)[:5])}"))]
    return []


def _extract_verify(a, ctx):
    def check():
        try:
            ms = members(ctx.executor, a["archive"], a["password"])
        except Exception as e:  # noqa: BLE001
            return False, str(e)
        paths = [os.path.join(a["dest_dir"], m["name"].rstrip("/")) for m in ms]
        if _remote(ctx):   # shortcut: lists the whole destination once; fine for test folders, slow for huge trees
            have = set(ctx.executor.run(["find", a["dest_dir"]], timeout=600).stdout.splitlines())
            missing = [m["name"] for m, p in zip(ms, paths) if p not in have]
        else:
            missing = [m["name"] for m, p in zip(ms, paths) if not os.path.lexists(p)]
        return (not missing, f"{len(ms) - len(missing)}/{len(ms)} entries present in {a['dest_dir']}"
                + ("\nmissing: " + ", ".join(missing[:10]) if missing else ""))
    return [Check(T("Every archive entry exists in the destination", "모든 항목이 대상 폴더에 존재"), api=check,
                  api_label="compare archive listing with destination"),
            Check(T("Destination listing", "대상 폴더 목록"), ["ls", "-la", "--", a["dest_dir"]])]


def _remote_extract(a, ctx):
    if _needs_api(a, ctx):
        raise V.ValidationError("archive", ENC_REMOTE)
    return [command_step(ctx, st.argv) for st in _extract_plan(a, ctx)]


def _extract_cli(a):
    arc, dest = shlex.quote(a["archive"]), shlex.quote(a["dest_dir"])
    fmt = A.detect(a["archive"])
    if fmt == "zip":
        return [f"7z x -o{dest} {arc}   # prompts for the password if encrypted (unzip cannot open AES zips)"]
    if fmt == "7z":
        return [f"7z x -o{dest} {arc}   # prompts for the password if encrypted"]
    return []


register(Action(
    id="archive.extract", area="compression", title=T("Extract", "압축 해제"), risk="medium",
    commands=["unzip", "tar", "7z"],
    summary=T("Extracts an archive. Member paths are checked for '..' and absolute paths first (zip-slip).",
              "압축을 해제합니다. 먼저 '..' 이나 절대 경로 항목이 없는지 검사합니다 (zip-slip 방지)."),
    params=[Param("archive", kind="path", required=True, validate=_archive),
            Param("dest_dir", kind="path", required=True, validate=_dest_dir),
            Param("password", kind="secret")],
    plan=_extract_plan, verify=_extract_verify, guards=_extract_guards, cli=_extract_cli,
    remote=lambda a, ctx: _remote_fmt({"password": a["password"], "format": A.detect(a["archive"])}) or _remote_extract(a, ctx),
))
