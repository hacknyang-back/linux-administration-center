"""Backup (tar + SHA-256 sidecar + JSON manifest) and integrity (sha*sum) actions."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import socket
import tarfile

from .. import archive_api as A
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from .archive import _dest_dir

COMP = {"gz": ("z", ".tar.gz"), "xz": ("J", ".tar.xz"), "none": ("", ".tar")}


def _paths(v, ctx):
    if not v:
        raise V.ValidationError("sources", "select at least one item")
    out = []
    for p in v:
        p = V.abs_path(p, "sources")
        if not ctx.executor.exists(p):
            raise V.ValidationError("sources", f"{p} does not exist")
        if not ctx.executor.access(p, "r"):
            raise V.ValidationError("sources", f"{p} is not readable by {ctx.app_user}")
        out.append(p)
    return out


def _label(v, ctx):
    v = str(v).strip()
    if not v or not all(c.isalnum() or c in "-_." for c in v) or len(v) > 60:
        raise V.ValidationError("label", "letters, digits, '-', '_', '.' (max 60)")
    return v


def backup_paths(a) -> dict:
    stamp = a.get("_stamp") or dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    a["_stamp"] = stamp
    name = f"{a['label']}-{stamp}{COMP[a['compression']][1]}"
    arc = os.path.join(a["dest_dir"], name)
    return {"archive": arc, "sha": arc + ".sha256", "manifest": arc + ".lac.json"}


def _write_meta(a, p):
    def api():
        h = A.sha256_file(p["archive"])
        with open(p["sha"], "w") as f:
            f.write(f"{h}  {os.path.basename(p['archive'])}\n")
        with tarfile.open(p["archive"]) as tf:
            members = tf.getmembers()
        manifest = {"format": "lac-backup/1", "label": a["label"], "created": dt.datetime.now().isoformat(timespec="seconds"),
                    "host": socket.gethostname(), "sources": a["sources"], "archive": os.path.basename(p["archive"]),
                    "sha256": h, "size": os.path.getsize(p["archive"]),
                    "files": sum(1 for m in members if m.isfile()), "entries": len(members)}
        with open(p["manifest"], "w") as f:
            json.dump(manifest, f, indent=2)
        return f"sha256 {h}\nwrote {os.path.basename(p['sha'])} and {os.path.basename(p['manifest'])}"
    return api


def _bk_plan(a, ctx):
    p = backup_paths(a)
    rel = [s.lstrip("/") or "." for s in a["sources"]]
    flag = COMP[a["compression"]][0]
    return [Step(["tar", f"-c{flag}f", p["archive"], "-C", "/", "--"] + rel, timeout=7200, ok_codes=(0, 1),
                 note=T("Paths are stored relative to / so they can be restored to their original location",
                        "경로를 / 기준 상대경로로 저장해 원래 위치로 복원할 수 있습니다")),
            Step(api=_write_meta(a, p), api_label="hashlib.sha256 + write .sha256 and .lac.json manifest")]


def _bk_verify(a, ctx):
    p = backup_paths(a)
    return [Check(T("sha256sum -c (archive integrity)", "sha256sum -c (무결성)"), ["sha256sum", "-c", "--", p["sha"]],
                  lambda r: r.returncode == 0 and ": OK" in r.stdout, cwd=os.path.dirname(p["archive"])),
            Check(T("tar can read every entry", "tar 로 전체 항목 읽기"), ["tar", "-tf", p["archive"]])]


register(Action(
    id="backup.create", area="backup", title=T("Create backup", "백업 생성"), risk="low", commands=["tar", "sha256sum"],
    summary=T("tar -czf LABEL-DATE.tar.gz -C / paths…, then a .sha256 sidecar and JSON manifest for verification.",
              "tar -czf 라벨-날짜.tar.gz -C / 경로… 후 검증용 .sha256 파일과 JSON 매니페스트를 만듭니다."),
    params=[Param("sources", kind="list", required=True, validate=_paths),
            Param("dest_dir", kind="path", required=True, validate=_dest_dir),
            Param("label", required=True, validate=_label),
            Param("compression", kind="choice", choices=list(COMP), default="gz")],
    plan=_bk_plan, verify=_bk_verify,
    cli=lambda a: [f"sha256sum {os.path.basename(backup_paths(a)['archive'])} > {os.path.basename(backup_paths(a)['sha'])}"],
    guards=lambda a, ctx: [Guard("warn", T("The backup folder is inside a source; the backup may include itself.",
                                           "백업 폴더가 백업 대상 안에 있어 자기 자신을 포함할 수 있습니다."))]
    if any(os.path.normpath(a["dest_dir"]).startswith(s.rstrip("/") + "/") or a["dest_dir"] == s for s in a["sources"]) else [],
    result=lambda a, ctx, steps: backup_paths(a),
))


def _bk_archive(v, ctx):
    v = V.abs_path(v, "archive")
    if not ctx.executor.exists(v) or not A.detect(v) or not A.detect(v).startswith("tar"):
        raise V.ValidationError("archive", "not a tar backup")
    return v


register(Action(
    id="backup.verify", area="backup", title=T("Verify backup", "백업 검증"), risk="low", commands=["sha256sum", "tar"],
    summary=T("sha256sum -c compares the archive with the stored checksum; tar -t reads every entry.",
              "sha256sum -c 로 저장된 체크섬과 비교하고 tar -t 로 전체 항목을 읽습니다."),
    params=[Param("archive", kind="path", required=True, validate=_bk_archive)],
    plan=lambda a, ctx: [Step(["sha256sum", "-c", "--", a["archive"] + ".sha256"], cwd=os.path.dirname(a["archive"])),
                         Step(["tar", "-tvf", a["archive"]])],
    verify=lambda a, ctx: [Check(T("Checksum OK", "체크섬 일치"), ["sha256sum", "-c", "--", a["archive"] + ".sha256"],
                                 lambda r: ": OK" in r.stdout, cwd=os.path.dirname(a["archive"]))],
))


def _restore_dir(v, ctx):
    v = V.abs_path(v, "target")
    if v != "/" and not ctx.executor.is_dir(v):
        raise V.ValidationError("target", "folder does not exist")
    return v


def _restore_check(a):
    def check():
        target = a["target"]
        bad, n = [], 0
        with tarfile.open(a["archive"]) as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                n += 1
                f = tf.extractfile(m)
                h = hashlib.sha256()
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
                dest = os.path.join(target, m.name)
                if not os.path.isfile(dest) or A.sha256_file(dest) != h.hexdigest():
                    bad.append(m.name)
        return not bad, f"{n - len(bad)}/{n} restored files match the archive (SHA-256)" + ("\ndiffer: " + ", ".join(bad[:10]) if bad else "")
    return Check(T("Restored files match the archive", "복원 파일이 백업과 일치"), api=check, api_label="tarfile + hashlib.sha256 per file")


def _restore_guards(a, ctx):
    ok, msg = A.safe_member_names(a["archive"])
    if not ok:
        return [Guard("deny", T(msg, msg))]
    if a["target"] == "/":
        return [Guard("retype", T("Restore to ORIGINAL locations: existing files with the same path are overwritten.",
                                  "원래 위치로 복원: 같은 경로의 기존 파일을 덮어씁니다."), retype="restore")]
    return [Guard("confirm", T(f"Restore into {a['target']}.", f"{a['target']} 에 복원합니다."))]


register(Action(
    id="backup.restore", area="backup", title=T("Restore backup", "백업 복원"), risk="high", commands=["tar"],
    summary=T("tar -xf ARCHIVE -C TARGET. Target '/' restores original paths.", "tar -xf 백업 -C 대상. 대상이 '/' 이면 원래 경로로 복원합니다."),
    params=[Param("archive", kind="path", required=True, validate=_bk_archive),
            Param("target", kind="path", required=True, validate=_restore_dir)],
    plan=lambda a, ctx: [Step(["sha256sum", "-c", "--", a["archive"] + ".sha256"], cwd=os.path.dirname(a["archive"]),
                              note=T("Verify integrity before restoring", "복원 전 무결성 확인")),
                         Step(["tar", "-xf", a["archive"], "-C", a["target"], "--no-same-owner"], timeout=7200)],
    verify=lambda a, ctx: [_restore_check(a)], guards=_restore_guards,
))


# ------------------------------------------------------------------ integrity
ALGOS = {"sha256": "sha256sum", "sha512": "sha512sum", "sha1": "sha1sum", "md5": "md5sum"}


def _files(v, ctx):
    if not v:
        raise V.ValidationError("paths", "select at least one file")
    out = []
    for p in v:
        p = V.abs_path(p, "paths")
        if not ctx.executor.exists(p) or ctx.executor.stat(p, follow=True)["type"] != "file":
            raise V.ValidationError("paths", f"{p} is not a regular file")
        if not ctx.executor.access(p, "r"):
            raise V.ValidationError("paths", f"{p} is not readable")
        out.append(p)
    return out


def _parse_sums(text: str) -> list[dict]:
    res = []
    for line in text.splitlines():
        if "  " in line:
            h, f = line.split("  ", 1)
            res.append({"hash": h.lstrip("\\"), "path": f})
    return res


def _save_sums(a):
    def api():
        lines = []
        for p in a["paths"]:
            h = hashlib.new(a["algorithm"])
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            lines.append(f"{h.hexdigest()}  {p}")
        with open(a["save_to"], "w") as f:
            f.write("\n".join(lines) + "\n")
        return f"wrote {len(lines)} line(s) to {a['save_to']}"
    return api


register(Action(
    id="integrity.hash", area="integrity", title=T("Compute hashes", "해시 계산"), risk="read", commands=list(ALGOS.values()),
    summary=T("sha256sum FILE… prints one 'HASH  PATH' line per file.", "sha256sum 파일… 은 파일마다 '해시  경로' 한 줄을 출력합니다."),
    params=[Param("paths", kind="list", required=True, validate=_files),
            Param("algorithm", kind="choice", choices=list(ALGOS), default="sha256"),
            Param("save_to", kind="path", validate=lambda v, c: V.abs_path(v, "save_to"))],
    plan=lambda a, ctx: [Step([ALGOS[a["algorithm"]], "--"] + a["paths"], timeout=3600)]
    + ([Step(api=_save_sums(a), api_label=f"hashlib.{a['algorithm']} → write {a['save_to']}")] if a["save_to"] else []),
    verify=lambda a, ctx: [Check(T("Checksum file verifies", "체크섬 파일 검증"), [ALGOS[a["algorithm"]], "-c", "--", a["save_to"]])] if a["save_to"] else [],
    cli=lambda a: [f"{ALGOS[a['algorithm']]} {' '.join(a['paths'])} > {a['save_to']}"] if a["save_to"] else [],
    result=lambda a, ctx, steps: {"hashes": _parse_sums(steps[0].stdout) if steps else []},
))


def _hex(v, ctx):
    v = str(v).strip().lower()
    if not v or not all(c in "0123456789abcdef" for c in v) or len(v) not in (32, 40, 64, 128):
        raise V.ValidationError("expected", "expected a hex digest (MD5 32, SHA-1 40, SHA-256 64, SHA-512 128 chars)")
    return v


def _compare_plan(a, ctx):
    return [Step([ALGOS[a["algorithm"]], "--", a["path"]])]


register(Action(
    id="integrity.compare", area="integrity", title=T("Compare with expected hash", "기존 해시와 비교"), risk="read",
    commands=list(ALGOS.values()),
    summary=T("Computes the hash and compares it with the expected value (e.g. from a download page).",
              "해시를 계산해 기대 값(예: 다운로드 페이지의 값)과 비교합니다."),
    params=[Param("path", kind="path", required=True, validate=lambda v, c: _files([v], c)[0]),
            Param("expected", required=True, validate=_hex),
            Param("algorithm", kind="choice", choices=list(ALGOS), default="sha256")],
    plan=_compare_plan,
    verify=lambda a, ctx: [Check(T("Hash matches the expected value", "해시가 기대 값과 일치"), [ALGOS[a["algorithm"]], "--", a["path"]],
                                 lambda r: r.stdout.split()[0].lstrip("\\") == a["expected"] if r.stdout else False)],
    cli=lambda a: [f"echo '{a['expected']}  {a['path']}' | {ALGOS[a['algorithm']]} -c"],
))


def _baseline_api(a):
    def api():
        n = 0
        with open(a["baseline"], "w") as out:
            for root, dirs, files in os.walk(a["directory"]):
                dirs.sort()
                for f in sorted(files):
                    p = os.path.join(root, f)
                    if os.path.isfile(p) and not os.path.islink(p) and os.access(p, os.R_OK):
                        out.write(f"{A.sha256_file(p)}  {p}\n")
                        n += 1
        return f"{n} files hashed into {a['baseline']}"
    return api


def _dir(v, ctx):
    v = V.abs_path(v, "directory")
    if not ctx.executor.is_dir(v):
        raise V.ValidationError("directory", "not a folder")
    return v


register(Action(
    id="integrity.baseline_create", area="integrity", title=T("Create baseline", "기준선 생성"), risk="low", commands=["find", "sha256sum"],
    summary=T("Records the SHA-256 of every file in a folder, to detect later changes (like a tiny Tripwire/AIDE).",
              "폴더 내 모든 파일의 SHA-256 을 기록해 이후 변경을 탐지합니다 (작은 Tripwire/AIDE)."),
    params=[Param("directory", kind="path", required=True, validate=_dir),
            Param("baseline", kind="path", required=True, validate=lambda v, c: V.abs_path(v, "baseline"))],
    plan=lambda a, ctx: [Step(api=_baseline_api(a), api_label=f"os.walk + hashlib.sha256 → {a['baseline']}")],
    verify=lambda a, ctx: [Check(T("sha256sum -c accepts the baseline", "sha256sum -c 로 기준선 확인"), ["sha256sum", "-c", "--quiet", "--", a["baseline"]])],
    cli=lambda a: [f"find {a['directory']} -type f -exec sha256sum {{}} + > {a['baseline']}"],
    guards=lambda a, ctx: [Guard("confirm", T("Overwrite the existing baseline file.", "기존 기준선 파일을 덮어씁니다."))] if ctx.executor.exists(a["baseline"]) else [],
))


def _baseline_file(v, ctx):
    v = V.abs_path(v, "baseline")
    if not ctx.executor.exists(v):
        raise V.ValidationError("baseline", "does not exist")
    return v


def _new_files_check(a):
    def check():
        known = {e["path"] for e in _parse_sums(open(a["baseline"]).read())}
        dirs = {os.path.dirname(p) for p in known}
        root = os.path.commonpath(list(dirs)) if dirs else "/"
        new = []
        for r, ds, fs in os.walk(root):
            for f in fs:
                p = os.path.join(r, f)
                if p not in known and p != a["baseline"] and os.path.isfile(p) and not os.path.islink(p):
                    new.append(p)
        return not new, (f"{len(new)} new file(s):\n" + "\n".join(new[:50])) if new else "no new files"
    return Check(T("No new files since the baseline", "기준선 이후 새 파일 없음"), api=check, api_label="os.walk vs baseline list")


register(Action(
    id="integrity.baseline_check", area="integrity", title=T("Check against baseline", "기준선과 비교"), risk="read",
    commands=["sha256sum"],
    summary=T("sha256sum -c BASELINE reports OK / FAILED (modified) / missing files.", "sha256sum -c 기준선 은 OK / FAILED(변경) / 누락 파일을 보고합니다."),
    params=[Param("baseline", kind="path", required=True, validate=_baseline_file)],
    plan=lambda a, ctx: [Step(["sha256sum", "-c", "--", a["baseline"]], ok_codes=(0, 1), timeout=3600)],
    verify=lambda a, ctx: [Check(T("All files unchanged", "모든 파일 변경 없음"), ["sha256sum", "-c", "--quiet", "--", a["baseline"]]),
                           _new_files_check(a)],
    result=lambda a, ctx, steps: {"lines": [{"path": l.rsplit(": ", 1)[0], "state": l.rsplit(": ", 1)[1]}
                                            for l in (steps[0].stdout.splitlines() if steps else []) if ": " in l]},
))
