#!/usr/bin/env python3
"""Incremental backups (tar --listed-incremental) on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_incbackup.py SERVER_NAME

~/lac-test-inc/{a, d/b}: level 0 holds a and d/b; then c added, d/b changed, a deleted → level 1 holds only c and d/b;
no change → level 2 holds no file. The backups API shows incremental + level. Restoring L0, L1, L2 in order into an empty
folder (tar -g /dev/null) gives exactly the current tree: a is gone again (diff -r). new_chain → level 0 again with every
file. A plain backup has no level. Restoring an increment warns about the chain order.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, srv, summary  # noqa: E402

T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def files_in(arc):
    return sorted(x for x in FX.run(["tar", "-tf", arc]).stdout.split() if not x.endswith("/"))


def main():
    global T
    T = add_server(NAME, srv["user"])
    home = FX.run(["sh", "-c", "echo $HOME"]).stdout.strip()
    S, B, R = f"{home}/lac-test-inc", f"{home}/lac-test-bk", f"{home}/lac-test-r"
    rel = S.lstrip("/")
    FX.run(["sh", "-c", f"mkdir -p {S}/d {B} {R} && echo a > {S}/a && echo b > {S}/d/b"])
    args = {"sources": [S], "dest_dir": B, "label": "lac-test-inc", "compression": "gz", "incremental": True}
    arcs = []
    for n in range(3):
        r = do(T, "backup.create", args, "success", label=f"(level {n})")
        arcs.append(r["data"]["archive"])
        if n == 0:
            FX.run(["sh", "-c", f"sleep 1; echo c > {S}/c && echo b2 > {S}/d/b && rm {S}/a"])
        time.sleep(1.2)
    check("L0 holds a and d/b", files_in(arcs[0]) == [f"{rel}/a", f"{rel}/d/b"], files_in(arcs[0]))
    check("L1 holds only the changes (c, d/b)", files_in(arcs[1]) == [f"{rel}/c", f"{rel}/d/b"], files_in(arcs[1]))
    check("L2 holds no file", files_in(arcs[2]) == [], files_in(arcs[2]))
    bk = {b["archive_path"]: b for b in c.get("/api/backups", params={"dir": B}, headers={"X-LAC-Target": str(T)}).json()["backups"]}
    check("API: incremental levels 0,1,2", [bk[x].get("level") for x in arcs] == [0, 1, 2] and all(bk[x].get("incremental") for x in arcs))
    for n, arc in enumerate(arcs):
        r = do(T, "backup.restore", {"archive": arc, "target": R}, "success", confirm=True, label=f"(L{n})")
        if n == 0:
            check("restore warns about chain order", any("level 0" in (g.get("message") or "") or "레벨 0" in (g.get("message") or "") for g in r.get("guards", [])))
            check("extraction uses -g /dev/null", any("--listed-incremental=/dev/null" in s["display"] for s in r["steps"]))
    check("chain restored = current tree (a gone again)", FX.run(["diff", "-r", S, f"{R}/{rel}"]).returncode == 0,
          FX.run(["sh", "-c", f"cd {R}/{rel} && find . -type f | sort"]).stdout.split())
    time.sleep(1.2)
    r = do(T, "backup.create", args | {"new_chain": True}, "success", label="(new chain)")
    check("new chain: level 0 with every file", files_in(r["data"]["archive"]) == [f"{rel}/c", f"{rel}/d/b"]
         )
    lv = {b["archive_path"]: b for b in c.get("/api/backups", params={"dir": B}, headers={"X-LAC-Target": str(T)}).json()["backups"]}
    check("new chain manifest: level 0", lv[r["data"]["archive"]].get("level") == 0)
    time.sleep(1.2)
    r = do(T, "backup.create", {"sources": [S], "dest_dir": B, "label": "lac-test-plain", "compression": "gz"}, "success", label="(plain)")
    lv = {b["archive_path"]: b for b in c.get("/api/backups", params={"dir": B}, headers={"X-LAC-Target": str(T)}).json()["backups"]}
    check("plain backup: no level", "level" not in lv[r["data"]["archive"]])


def cleanup():
    FX.run(["sh", "-c", "rm -rf ~/lac-test-inc ~/lac-test-bk ~/lac-test-r"])
    print("   leftovers:", FX.run(["sh", "-c", "ls -d ~/lac-test-* 2>/dev/null | wc -l"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
