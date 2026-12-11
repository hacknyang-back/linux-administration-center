#!/usr/bin/env python3
"""Backup, integrity and file operations on a registered test node through the LAC HTTP API (remote target).

usage: .venv/bin/python scripts/verify_data.py SERVER_NAME

Everything must happen ON the node: the archive, sidecar and manifest are created there (manifest host = the node's
hostname, the same path does not appear on the manager), restore is compared with tar --compare there, and integrity
baselines list the node's files. Includes failures: corrupted archive, wrong expected hash, modified + new files after a
baseline, and an archive with a '../' member that restore must refuse.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

HOME = FX.run(["sh", "-c", "echo $HOME"]).stdout.strip()
B, D, R = f"{HOME}/lac-test-data", f"{HOME}/lac-test-bk", f"{HOME}/lac-test-restore"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def sh(cmd):
    return fixture(["sh", "-c", cmd], sudo=False)


def main():
    global T
    T = add_server(NAME, srv["user"])
    host = FX.run(["hostname"]).stdout.strip()

    print("\n== A. data made with the CLI on the node")
    sh(f"mkdir -p {B}/sub {D} {R} && echo alpha > {B}/a.txt && echo beta > {B}/sub/b.txt")

    print("\n== B. backup.create (tar + sidecar + manifest written on the node)")
    r = do(T, "backup.create", {"sources": [B], "dest_dir": D, "label": "lac-test-bk", "compression": "gz"}, "success")
    arc = r["data"]["archive"]
    ls = FX.run(["ls", arc, arc + ".sha256", arc + ".lac.json"])
    check("archive, .sha256 and .lac.json exist on the node", ls.returncode == 0, ls.stdout.replace("\n", " "))
    check("nothing written on the manager", not os.path.exists(arc), arc)

    print("\n== C. backup list read from the node")
    bl = c.get("/api/backups", params={"dir": D}, headers={"X-LAC-Target": str(T)}).json()
    m = bl["backups"][0] if bl.get("backups") else {}
    check("manifest: host is the node, 2 files", m.get("host") == host and m.get("files") == 2 and m.get("archive_exists"), f"{m.get('host')} files={m.get('files')}")

    print("\n== D. verify / corrupted archive")
    r = do(T, "backup.verify", {"archive": arc}, "success")
    check("verify ran over SSH on the node", r["steps"][0]["display"].startswith("ssh "), r["steps"][0]["display"][:80])
    sh(f"cp {arc} {arc}.orig && printf x >> {arc}")
    do(T, "backup.verify", {"archive": arc}, "failed", label="(corrupted)")
    sh(f"mv {arc}.orig {arc}")

    print("\n== E. restore")
    do(T, "backup.restore", {"archive": arc, "target": R}, "success", confirm=True)
    got = FX.run(["cat", f"{R}{B}/a.txt"]).stdout.strip()
    check("restored file content on the node", got == "alpha", got)

    print("\n== F. unsafe archive is refused")
    sh(f"cd {D} && python3 -c 'import tarfile,io,sys;t=tarfile.open(sys.argv[1],\"w\");i=tarfile.TarInfo(\"../lac-test-evil\");i.size=1;t.addfile(i,io.BytesIO(b\"x\"));t.close()' evil.tar && "
       f"cp evil.tar evil.tar.x && sha256sum evil.tar > evil.tar.sha256")
    do(T, "backup.restore", {"archive": f"{D}/evil.tar", "target": R}, "failed", confirm=True, label="(../ member → deny)")
    check("nothing written outside the target", FX.run(["test", "-e", f"{HOME}/lac-test-evil"]).returncode != 0)

    print("\n== G. integrity: hash, compare")
    want = hashlib.sha256(b"alpha\n").hexdigest()
    r = do(T, "integrity.hash", {"paths": [f"{B}/a.txt"], "algorithm": "sha256", "save_to": f"{D}/SUMS"}, "success")
    hs = r["data"].get("hashes", [])
    check("hash from the node's file", hs and hs[0]["hash"] == want, str(hs)[:120])
    do(T, "integrity.compare", {"path": f"{B}/a.txt", "expected": want, "algorithm": "sha256"}, "success")
    do(T, "integrity.compare", {"path": f"{B}/a.txt", "expected": "0" * 64, "algorithm": "sha256"}, "failed", label="(wrong hash)")

    print("\n== H. baseline: create, unchanged, then modified + new file")
    do(T, "integrity.baseline_create", {"directory": B, "baseline": f"{D}/base.sha256"}, "success")
    check("baseline lists the node's 2 files", FX.run(["wc", "-l", f"{D}/base.sha256"]).stdout.split()[0] == "2")
    do(T, "integrity.baseline_check", {"baseline": f"{D}/base.sha256"}, "success")
    sh(f"echo changed >> {B}/a.txt && echo new > {B}/sub/c.txt")
    r = do(T, "integrity.baseline_check", {"baseline": f"{D}/base.sha256"}, "failed", label="(modified + new)")
    lines = {x["path"]: x["state"] for x in r["data"].get("lines", [])}
    newck = next((x for x in r.get("checks", []) if "new" in x["description"].lower() or "새 파일" in x["description"]), {})
    check("a.txt FAILED, b.txt OK, c.txt reported as new", lines.get(f"{B}/a.txt") == "FAILED" and lines.get(f"{B}/sub/b.txt") == "OK"
          and f"{B}/sub/c.txt" in newck.get("output", ""), f"{lines} | {newck.get('output', '')[:80]}")

    print("\n== I. file operations")
    do(T, "file.touch", {"path": f"{B}/t.txt"}, "success")
    do(T, "file.rename", {"path": f"{B}/t.txt", "target": f"{B}/t2.txt"}, "success")
    do(T, "file.delete", {"path": f"{B}/t2.txt"}, "success", confirm=True)
    do(T, "file.delete", {"path": f"{B}/sub"}, "success", confirm_text="sub")
    check("node: t2.txt and sub/ gone, a.txt still there", FX.run(["sh", "-c", f"test ! -e {B}/t2.txt && test ! -e {B}/sub && test -f {B}/a.txt"]).returncode == 0)

    print("\n== J. compression on the node")
    sh(f"mkdir -p {R}/x1 {R}/x2 && echo gamma > {B}/g.txt")
    r = do(T, "archive.create", {"sources": [f"{B}/a.txt", f"{B}/g.txt"], "dest_dir": D, "name": "lac-test-z", "format": "zip"}, "success")
    check("zip created on the node, not on the manager", FX.run(["unzip", "-l", f"{D}/lac-test-z.zip"]).returncode == 0 and not os.path.exists(f"{D}/lac-test-z.zip"))
    do(T, "archive.create", {"sources": [B], "dest_dir": D, "name": "lac-test-t", "format": "tar.xz"}, "success")
    lst = c.get("/api/archive/list", params={"path": f"{D}/lac-test-z.zip"}, headers={"X-LAC-Target": str(T)}).json()
    check("archive list read on the node", sorted(m["name"] for m in lst.get("members", [])) == ["a.txt", "g.txt"], str(lst)[:120])
    do(T, "archive.extract", {"archive": f"{D}/lac-test-z.zip", "dest_dir": f"{R}/x1"}, "success")
    do(T, "archive.extract", {"archive": f"{D}/lac-test-t.tar.xz", "dest_dir": f"{R}/x2"}, "success")
    check("extracted content on the node", FX.run(["cat", f"{R}/x1/g.txt", f"{R}/x2/lac-test-data/g.txt"]).stdout.split() == ["gamma", "gamma"])
    sh(f"cd {D} && python3 -c 'import zipfile,sys;z=zipfile.ZipFile(sys.argv[1],\"w\");z.writestr(\"../lac-test-evil\",\"x\");z.close()' slip.zip")
    do(T, "archive.extract", {"archive": f"{D}/slip.zip", "dest_dir": f"{R}/x1"}, "failed", label="(zip-slip → deny)")
    check("nothing written outside the destination", FX.run(["test", "-e", f"{R}/lac-test-evil"]).returncode != 0)
    sh(f"cd {B} && zip -q -P lac-test-pw {D}/enc.zip a.txt")
    do(T, "archive.extract", {"archive": f"{D}/enc.zip", "dest_dir": f"{R}/x1"}, "invalid", label="(encrypted: no remote password)")
    do(T, "archive.create", {"sources": [f"{B}/a.txt"], "dest_dir": D, "name": "lac-test-7", "format": "7z"}, "invalid", label="(7z: local only)")


try:
    main()
finally:
    sh(f"rm -rf {B} {D} {R} {HOME}/lac-test-evil")
    print("   leftovers:", FX.run(["sh", "-c", f"ls -d {HOME}/lac-test-* 2>/dev/null | wc -l"]).stdout.strip())
    summary()
