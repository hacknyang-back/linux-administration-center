#!/usr/bin/env python3
"""rsync folder mirror (backup.sync) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_rsync.py SERVER_NAME

~/lac-test-src/{a, d/b, link → a}: dry run lists >f+++++++++ for every file and creates nothing; sync → mirror identical
(diff -r, symlink kept, mode kept); again → no_change; change a, delete d/b, add c: dry run lists only those; sync without
--delete keeps the stale d/b in the mirror; with --delete the confirmation names d/b and after it the mirror equals the source;
destination inside the source → denied; a destination like /etc → invalid.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, do, srv, summary  # noqa: E402

T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def out(r):
    return (r.get("steps") or [{}])[0].get("stdout", "")


def main():
    global T
    T = add_server(NAME, srv["user"])
    home = FX.run(["sh", "-c", "echo $HOME"]).stdout.strip()
    S, D = f"{home}/lac-test-src", f"{home}/lac-test-mirror"
    FX.run(["sh", "-c", f"mkdir -p {S}/d && echo a > {S}/a && echo b > {S}/d/b && chmod 640 {S}/a && ln -s a {S}/link"])
    r = do(T, "backup.sync", {"source": S, "dest": D, "dry_run": True}, "success", label="(dry run)")
    check("dry run lists new files, creates nothing", ">f+++++++++ a" in out(r) and ">f+++++++++ d/b" in out(r)
          and FX.run(["test", "-e", D]).returncode != 0, out(r).split()[:6])
    do(T, "backup.sync", {"source": S, "dest": D, "dry_run": False}, "success")
    check("mirror identical, symlink and mode kept", FX.run(["diff", "-r", "--no-dereference", S, D]).returncode == 0
          and FX.run(["readlink", f"{D}/link"]).stdout.strip() == "a" and FX.run(["stat", "-c", "%a", f"{D}/a"]).stdout.strip() == "640")
    do(T, "backup.sync", {"source": S, "dest": D, "dry_run": False}, "no_change", label="(again)")
    FX.run(["sh", "-c", f"sleep 1; echo a2 > {S}/a && rm {S}/d/b && echo c > {S}/c"])
    r = do(T, "backup.sync", {"source": S, "dest": D, "dry_run": True, "delete": True}, "success", label="(dry run --delete)")
    check("dry run lists only the changes", "*deleting   d/b" in out(r) and ">f+++++++++ c" in out(r) and " a\n" in out(r) + "\n"
          and "link" not in out(r), out(r).strip().splitlines())
    do(T, "backup.sync", {"source": S, "dest": D, "dry_run": False}, ("success", "failed"), label="(no --delete)")
    check("without --delete the stale d/b stays", FX.run(["test", "-e", f"{D}/d/b"]).returncode == 0 and FX.run(["cat", f"{D}/c"]).stdout.strip() == "c")
    r = do(T, "backup.sync", {"source": S, "dest": D, "dry_run": False, "delete": True}, "confirmation_required", label="(--delete needs confirm)")
    check("confirmation names d/b", any("d/b" in (g.get("message") or "") for g in r.get("guards", [])))
    do(T, "backup.sync", {"source": S, "dest": D, "dry_run": False, "delete": True}, "success", confirm=True)
    check("mirror equals the source", FX.run(["diff", "-r", "--no-dereference", S, D]).returncode == 0)
    do(T, "backup.sync", {"source": S, "dest": f"{S}/inner", "dry_run": True}, ("failed", "invalid"), label="(dest inside source)")
    do(T, "backup.sync", {"source": S, "dest": "/etc", "dry_run": True}, "invalid", label="(dest /etc)")


def cleanup():
    FX.run(["sh", "-c", "rm -rf ~/lac-test-src ~/lac-test-mirror"])
    print("   leftovers:", FX.run(["sh", "-c", "ls -d ~/lac-test-* 2>/dev/null | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
