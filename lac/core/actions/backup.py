"""Backup (tar + SHA-256 sidecar + JSON manifest) and integrity (sha*sum) actions."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import socket
import tarfile

from .. import archive_api as A
from .. import policy
from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import ansible_step, command_step

# Remote: the work of the local API steps done ON the target by fixed python3 programs (values only as argv, no shell).
META_PY = r'''import hashlib,json,os,socket,sys,tarfile,datetime as d
a,label,src=sys.argv[1],sys.argv[2],json.loads(sys.argv[3]);h=hashlib.sha256()
with open(a,"rb") as f:
  for c in iter(lambda:f.read(1<<20),b""):h.update(c)
h=h.hexdigest();open(a+".sha256","w").write(h+"  "+os.path.basename(a)+"\n")
with tarfile.open(a) as t:m=t.getmembers()
j={"format":"lac-backup/1","label":label,"created":d.datetime.now().isoformat(timespec="seconds"),"host":socket.gethostname(),"sources":src,"archive":os.path.basename(a),"sha256":h,"size":os.path.getsize(a),"files":sum(1 for x in m if x.isfile()),"entries":len(m)}
j.update(json.loads(sys.argv[4]) if len(sys.argv)>4 else {})
json.dump(j,open(a+".lac.json","w"),indent=2)
print("sha256",h)'''
SUMS_PY = r'''import hashlib,os,sys
algo,out,mode,args=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4:]
def walk(d):
  for r,ds,fs in os.walk(d):
    ds.sort()
    for f in sorted(fs):
      p=os.path.join(r,f)
      if os.path.isfile(p) and not os.path.islink(p) and os.access(p,os.R_OK):yield p
ps=args if mode=="files" else list(walk(args[0]))
with open(out,"w") as o:
  for p in ps:
    h=hashlib.new(algo)
    with open(p,"rb") as f:
      for c in iter(lambda:f.read(1<<20),b""):h.update(c)
    o.write(h.hexdigest()+"  "+p+"\n")
print(len(ps),"line(s) written to",out)'''


def _remote_backup(a, ctx):
    p = backup_paths(a)
    return [command_step(ctx, s.argv) for s in _bk_plan(a, ctx) if s.argv] + \
        [command_step(ctx, ["python3", "-c", META_PY, p["archive"], a["label"], json.dumps(a["sources"]), json.dumps(_inc_meta(a, ctx))])]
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


def _inc(a, ctx) -> dict:
    """Incremental chain state (tar --listed-incremental): LABEL.snar next to the backups records what was saved; no snar
    (or new_chain) = level 0, a full dump; otherwise only what changed since the previous backup of the chain."""
    if "_inc" not in a:
        snar = os.path.join(a["dest_dir"], f"{a['label']}.snar")
        prev = None
        if not a["new_chain"] and ctx.executor.exists(snar):
            names = sorted(e["name"] for e in ctx.executor.list_dir(a["dest_dir"])
                           if e["name"].startswith(a["label"] + "-") and e["name"].endswith(".lac.json"))
            for n in reversed(names):
                try:
                    m = json.loads(ctx.executor.read_text(os.path.join(a["dest_dir"], n)))
                except (ValueError, OSError):
                    continue
                if m.get("incremental"):
                    prev = m
                    break
        a["_inc"] = {"snar": snar, "level": int(prev.get("level", 0)) + 1 if prev else 0, "reset": bool(prev is None and ctx.executor.exists(snar))}
    return a["_inc"]


def _inc_meta(a, ctx) -> dict:
    if not a["incremental"]:
        return {}
    i = _inc(a, ctx)
    return {"incremental": True, "level": i["level"], "snar": os.path.basename(i["snar"])}


def _write_meta(a, p, ctx):
    def api():
        h = A.sha256_file(p["archive"])
        with open(p["sha"], "w") as f:
            f.write(f"{h}  {os.path.basename(p['archive'])}\n")
        with tarfile.open(p["archive"]) as tf:
            members = tf.getmembers()
        manifest = {"format": "lac-backup/1", "label": a["label"], "created": dt.datetime.now().isoformat(timespec="seconds"),
                    "host": socket.gethostname(), "sources": a["sources"], "archive": os.path.basename(p["archive"]),
                    "sha256": h, "size": os.path.getsize(p["archive"]),
                    "files": sum(1 for m in members if m.isfile()), "entries": len(members)} | _inc_meta(a, ctx)
        with open(p["manifest"], "w") as f:
            json.dump(manifest, f, indent=2)
        return f"sha256 {h}\nwrote {os.path.basename(p['sha'])} and {os.path.basename(p['manifest'])}"
    return api


def _bk_plan(a, ctx):
    p = backup_paths(a)
    rel = [s.lstrip("/") or "." for s in a["sources"]]
    flag = COMP[a["compression"]][0]
    steps, inc = [], []
    if a["incremental"]:
        i = _inc(a, ctx)
        if i["reset"]:
            steps.append(Step(["rm", "-f", "--", i["snar"]], note=T("New chain: forget what was saved (the next dump is level 0)",
                                                                   "새 체인: 저장 기록을 지움 (다음 덤프는 레벨 0)")))
        inc = [f"--listed-incremental={i['snar']}"]
    return steps + [Step(["tar", f"-c{flag}f", p["archive"], *inc, "-C", "/", "--"] + rel, timeout=7200, ok_codes=(0, 1),
                         note=T("Paths are stored relative to / so they can be restored to their original location"
                                + ("" if not inc else f"; level {_inc(a, ctx)['level']}" + (" (full)" if _inc(a, ctx)['level'] == 0 else " (only changes since the previous one)")),
                                "경로를 / 기준 상대경로로 저장해 원래 위치로 복원할 수 있습니다"
                                + ("" if not inc else f"; 레벨 {_inc(a, ctx)['level']}" + (" (전체)" if _inc(a, ctx)['level'] == 0 else " (이전 백업 이후 변경분만)")))),
                    Step(api=_write_meta(a, p, ctx), api_label="hashlib.sha256 + write .sha256 and .lac.json manifest")]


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
            Param("compression", kind="choice", choices=list(COMP), default="gz"),
            Param("incremental", kind="bool", default=False), Param("new_chain", kind="bool", default=False)],
    plan=_bk_plan, verify=lambda a, ctx: _bk_verify(a, ctx) + ([Check(T("snapshot file (.snar) written", "스냅숏 파일(.snar) 기록됨"),
                                                                       ["stat", "-c", "%s bytes %n", _inc(a, ctx)["snar"]])] if a["incremental"] else []),
    remote=_remote_backup,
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
    id="backup.verify", area="backup", title=T("Verify backup", "백업 검증"), risk="read", readonly=True, commands=["sha256sum", "tar"],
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


def _restore_check(a, ctx):
    def check():
        r = ctx.executor.run(["tar", "--compare", "-f", a["archive"], "-C", a["target"]], timeout=7200)
        bad = sorted({ln.split(": ", 1)[0] for ln in (r.stdout + r.stderr).splitlines()
                      if any(k in ln for k in ("Contents differ", "Size differs", "No such file", "File type differs"))})
        ok = r.returncode in (0, 1) and not bad     # rc 1 also for mtime/owner differences, which restore may change
        return ok, ("no content differences between the archive and " + a["target"]) if ok else \
            ("differ: " + ", ".join(bad[:10]) if bad else (r.stderr.strip()[-300:] or f"rc={r.returncode}"))
    return Check(T("Restored files match the archive", "복원 파일이 백업과 일치"), api=check,
                 api_label=f"tar --compare -f {a['archive']} -C {a['target']} (content, size, missing)")


def _manifest(ctx, archive) -> dict:
    try:
        return json.loads(ctx.executor.read_text(archive + ".lac.json"))
    except (ValueError, OSError):
        return {}


def _extract(a, ctx) -> list[str]:
    inc = ["--listed-incremental=/dev/null"] if _manifest(ctx, a["archive"]).get("incremental") else []
    return ["tar", "-xf", a["archive"], *inc, "-C", a["target"], "--no-same-owner"]


def _restore_guards(a, ctx):
    r = ctx.executor.run(["tar", "-tf", a["archive"]], timeout=600)
    bad = [n for n in r.stdout.splitlines() if n.startswith("/") or ".." in n.split("/")]
    if r.returncode or bad:
        msg = "unsafe member paths: " + ", ".join(bad[:10]) if bad else f"cannot read archive: {r.stderr.strip()[-200:]}"
        return [Guard("deny", T(msg, msg))]
    m = _manifest(ctx, a["archive"])
    g = [Guard("warn", T(f"Incremental level {m.get('level')}: restore level 0 first, then every later level of the chain in order. "
                         "tar -g /dev/null also deletes files in the saved folders that were deleted before this backup.",
                         f"증분 레벨 {m.get('level')}: 레벨 0 부터 체인의 다음 레벨을 순서대로 복원하세요. "
                         "tar -g /dev/null 은 이 백업 전에 지워진 파일을 저장된 폴더에서 다시 지웁니다."))] if m.get("incremental") else []
    if a["target"] == "/":
        return g + [Guard("retype", T("Restore to ORIGINAL locations: existing files with the same path are overwritten.",
                                      "원래 위치로 복원: 같은 경로의 기존 파일을 덮어씁니다."), retype="restore")]
    return g + [Guard("confirm", T(f"Restore into {a['target']}.", f"{a['target']} 에 복원합니다."))]


register(Action(
    id="backup.restore", area="backup", title=T("Restore backup", "백업 복원"), risk="high", commands=["tar"],
    summary=T("tar -xf ARCHIVE -C TARGET. Target '/' restores original paths.", "tar -xf 백업 -C 대상. 대상이 '/' 이면 원래 경로로 복원합니다."),
    params=[Param("archive", kind="path", required=True, validate=_bk_archive),
            Param("target", kind="path", required=True, validate=_restore_dir)],
    plan=lambda a, ctx: [Step(["sha256sum", "-c", "--", a["archive"] + ".sha256"], cwd=os.path.dirname(a["archive"]),
                              note=T("Verify integrity before restoring", "복원 전 무결성 확인")),
                         Step(_extract(a, ctx), timeout=7200)],
    verify=lambda a, ctx: [_restore_check(a, ctx)], guards=_restore_guards,
    remote=lambda a, ctx: [ansible_step(ctx, "ansible.builtin.command", {"argv": ["sha256sum", "-c", "--", os.path.basename(a["archive"]) + ".sha256"],
                                                                         "chdir": os.path.dirname(a["archive"])}),
                           command_step(ctx, _extract(a, ctx))],
))


# ------------------------------------------------------------------ rsync mirror
def _sync_src(v, ctx):
    v = V.abs_path(v, "source").rstrip("/") or "/"
    if not ctx.executor.is_dir(v) or not ctx.executor.access(v, "r"):
        raise V.ValidationError("source", f"{v} is not a readable folder")
    return v


def _sync_dest(v, ctx):
    v = V.abs_path(v, "dest").rstrip("/")
    if not v or policy.hard_denied(v, ctx.executor) or v in ("/", "/etc", "/usr", "/var", "/home", "/root", "/boot"):
        raise V.ValidationError("dest", f"{v or '/'} is not allowed as a mirror target")
    parent = os.path.dirname(v)
    writable = v if ctx.executor.is_dir(v) else parent    # rsync creates the last component itself
    if not ctx.executor.is_dir(parent) or not ctx.executor.access(writable, "w"):
        raise V.ValidationError("dest", f"{v}: the folder (or its parent) must exist and be writable by {ctx.app_user}")
    return v


def _rsync(a, dry: bool) -> list[str]:
    # trailing slash on the source = copy its CONTENTS into dest (without it rsync would create dest/NAME)
    return ["rsync", "-a", "--itemize-changes", *(["--delete"] if a["delete"] else []), *(["--dry-run"] if dry else []),
            "--", a["source"].rstrip("/") + "/", a["dest"] + "/"]


def _pending(a, ctx) -> list[str]:
    """What rsync would still do (dry run): itemized lines; empty = mirror in sync."""
    r = ctx.executor.run(_rsync(a, True), timeout=600)
    return [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith(".d..t")] if r.returncode == 0 else [f"rsync rc={r.returncode}"]


def _sync_guards(a, ctx):
    if a["source"] == a["dest"] or policy.is_under(a["dest"], a["source"]) or policy.is_under(a["source"], a["dest"]):
        return [Guard("deny", T("Source and destination must not contain each other.", "원본과 대상이 서로를 포함하면 안 됩니다."))]
    gone = [ln.split(" ", 1)[1] for ln in _pending(a, ctx) if ln.startswith("*deleting")] if a["delete"] and not a["dry_run"] else []
    return [Guard("confirm", T(f"--delete removes {len(gone)} item(s) in {a['dest']} that are not in the source: " + ", ".join(gone[:8]),
                               f"--delete 가 원본에 없는 {a['dest']} 의 항목 {len(gone)}개를 지웁니다: " + ", ".join(gone[:8])))] if gone else []


register(Action(
    id="backup.sync", area="backup", title=T("Mirror folder (rsync)", "폴더 미러링 (rsync)"), risk="medium", commands=["rsync"],
    summary=T("rsync -a SRC/ DEST/ copies only what differs (archive mode keeps permissions, times, links); --delete also removes "
              "files that no longer exist in SRC; --dry-run -i lists what would change without changing anything.",
              "rsync -a 원본/ 대상/ 은 다른 부분만 복사합니다 (아카이브 모드: 권한·시각·링크 유지). --delete 는 원본에 없는 파일도 지우고, "
              "--dry-run -i 는 아무것도 바꾸지 않고 바뀔 내용만 보여줍니다."),
    params=[Param("source", kind="path", required=True, validate=_sync_src), Param("dest", kind="path", required=True, validate=_sync_dest),
            Param("delete", kind="bool", default=False), Param("dry_run", kind="bool", default=True)],
    plan=lambda a, ctx: [Step(_rsync(a, a["dry_run"]), timeout=7200, note=T("--dry-run: nothing is changed", "--dry-run: 아무것도 바뀌지 않음") if a["dry_run"] else None)],
    remote=lambda a, ctx: [command_step(ctx, _rsync(a, a["dry_run"]))],
    precheck=lambda a, ctx: None if a["dry_run"] or not ctx.executor.is_dir(a["dest"]) or _pending(a, ctx)
    else T("Already in sync (rsync --dry-run lists nothing).", "이미 동기화됨 (rsync --dry-run 결과 없음)."),
    verify=lambda a, ctx: [] if a["dry_run"] else [
        Check(T("rsync --dry-run lists nothing left to do", "rsync --dry-run 에 남은 작업 없음"), _rsync(a, True),
              lambda r: r.returncode == 0 and not [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith(".d..t")])],
    guards=_sync_guards,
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
    remote=lambda a, ctx: [command_step(ctx, [ALGOS[a["algorithm"]], "--"] + a["paths"])]
    + ([command_step(ctx, ["python3", "-c", SUMS_PY, a["algorithm"], a["save_to"], "files"] + a["paths"])] if a["save_to"] else []),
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
    id="integrity.compare", area="integrity", title=T("Compare with expected hash", "기존 해시와 비교"), risk="read", readonly=True,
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
    remote=lambda a, ctx: [command_step(ctx, ["python3", "-c", SUMS_PY, "sha256", a["baseline"], "tree", a["directory"]])],
    guards=lambda a, ctx: [Guard("confirm", T("Overwrite the existing baseline file.", "기존 기준선 파일을 덮어씁니다."))] if ctx.executor.exists(a["baseline"]) else [],
))


def _baseline_file(v, ctx):
    v = V.abs_path(v, "baseline")
    if not ctx.executor.exists(v):
        raise V.ValidationError("baseline", "does not exist")
    return v


def _new_files_check(a, ctx):
    def check():
        known = {e["path"] for e in _parse_sums(ctx.executor.read_text(a["baseline"]))}
        root = os.path.commonpath(sorted({os.path.dirname(p) for p in known})) if known else os.path.dirname(a["baseline"])
        r = ctx.executor.run(["find", root, "-type", "f"], timeout=600)
        new = [p for p in r.stdout.splitlines() if p not in known and p != a["baseline"]]
        return not new, (f"{len(new)} new file(s) under {root}:\n" + "\n".join(new[:50])) if new else f"no new files under {root}"
    return Check(T("No new files since the baseline", "기준선 이후 새 파일 없음"), api=check, api_label="find <baseline folder> -type f vs the baseline list")


register(Action(
    id="integrity.baseline_check", area="integrity", title=T("Check against baseline", "기준선과 비교"), risk="read", readonly=True,
    commands=["sha256sum"],
    summary=T("sha256sum -c BASELINE reports OK / FAILED (modified) / missing files.", "sha256sum -c 기준선 은 OK / FAILED(변경) / 누락 파일을 보고합니다."),
    params=[Param("baseline", kind="path", required=True, validate=_baseline_file)],
    plan=lambda a, ctx: [Step(["sha256sum", "-c", "--", a["baseline"]], ok_codes=(0, 1), timeout=3600)],
    verify=lambda a, ctx: [Check(T("All files unchanged", "모든 파일 변경 없음"), ["sha256sum", "-c", "--quiet", "--", a["baseline"]]),
                           _new_files_check(a, ctx)],
    result=lambda a, ctx, steps: {"lines": [{"path": l.rsplit(": ", 1)[0], "state": l.rsplit(": ", 1)[1]}
                                            for l in (steps[0].stdout.splitlines() if steps else []) if ": " in l]},
))
