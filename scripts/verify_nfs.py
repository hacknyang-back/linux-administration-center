#!/usr/bin/env python3
"""NFS server + client on a registered test node through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_nfs.py SERVER_NAME

  A. nfs-kernel-server installed through LAC (removed again at the end if it was not there).
  B. An export written on the CLI (FIXTURE: /etc/exports.d/lac-test-cli.exports + exportfs -ra) is discovered by
     GET /api/infra/nfs as configured + really exported, and not marked as LAC's.
  C. LAC export (managed block in /etc/exports.d/lac.exports via ansible.builtin.blockinfile) → exportfs -v lists it;
     a system directory is denied.
  D. The node mounts its own export as an NFS client (nfs.mount 127.0.0.1:/srv/lac-test-nfs); root writes a file through
     the mount and it lands on the server owned by nobody (root_squash really applied); /api/infra/nfs shows the mount
     and the connected client.
  E. Export changed to ro → exportfs -v shows ro and a write through the (remounted) client fails.
  F. umount, export removed → gone from exportfs -v; the CLI export is untouched.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

T = None
EXP, CLI, MNT = "/srv/lac-test-nfs", "/srv/lac-test-nfs-cli", "/mnt/lac-test-nfs"
CLI_FILE = "/etc/exports.d/lac-test-cli.exports"
was_installed = True


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def nfs():
    return c.get("/api/infra/nfs", headers={"X-LAC-Target": str(T)}).json()


def export(access):
    return {"path": EXP, "clients": ["127.0.0.1"], "access": access, "sync": True, "squash": "root_squash"}


def main():
    global T, was_installed
    T = add_server(NAME, srv["user"])
    was_installed = FX.run(["sh", "-c", "dpkg-query -W -f '${Status}' nfs-kernel-server 2>/dev/null | grep -q 'ok installed'"]).returncode == 0

    print("\n== A. install")
    do(T, "package.install", {"packages": ["nfs-kernel-server"]}, ("success", "no_change"))
    check("exportfs present after install", FX.run(["sh", "-c", "command -v exportfs"]).returncode == 0)

    print("\n== B. CLI-made export discovered")
    fixture(["sh", "-c", f"install -d -m 0755 {CLI} && mkdir -p /etc/exports.d && echo '{CLI} 127.0.0.1(ro,sync,no_subtree_check)' > {CLI_FILE} && exportfs -ra"])
    d = nfs()
    conf = [e for e in d["configured"] if e["path"] == CLI]
    check("CLI export listed from its file, not LAC's", conf and conf[0]["file"] == CLI_FILE and not conf[0]["lac"], str(conf))
    check("…and really exported (exportfs -v)", any(e["path"] == CLI for e in d["active"]))

    print("\n== C. LAC export")
    fixture(["install", "-d", "-o", "nobody", "-g", "nogroup", "-m", "0755", EXP])
    do(T, "nfs.export_add", {"path": "/etc", "clients": ["*"], "access": "ro", "sync": True, "squash": "root_squash"}, "failed", label="(system dir: deny)")
    do(T, "nfs.export_add", export("rw"), "success", label="(rw 127.0.0.1)")
    do(T, "nfs.export_add", export("rw"), ("success", "no_change"), label="(same again)")
    blocks = FX.run(["sudo", "-n", "grep", "-c", "BEGIN LAC nfs", "/etc/exports.d/lac.exports"]).stdout.strip()
    check("exactly one LAC block in lac.exports", blocks == "1", blocks)
    d = nfs()
    mine = [e for e in d["configured"] if e["path"] == EXP]
    act = [e for e in d["active"] if e["path"] == EXP]
    check("listed as LAC's and exported rw", mine and mine[0]["lac"] and act and "rw" in act[0]["options"], str(act))

    print("\n== D. client mount, root_squash")
    do(T, "nfs.mount", {"server": "127.0.0.1", "export": EXP, "mountpoint": MNT, "version": "4", "readonly": False}, "success")
    fixture(["sh", "-c", f"echo hello > {MNT}/lac-test-root.txt"])
    owner = FX.run(["stat", "-c", "%U", f"{EXP}/lac-test-root.txt"]).stdout.strip()
    check("file written by root via NFS is owned by nobody on the server (root_squash)", owner == "nobody", owner)
    d = nfs()
    check("mount shown on the client side", any(m["target"] == MNT and m["fstype"].startswith("nfs") for m in d["mounts"]), str(d["mounts"]))
    check("client connection on 2049 shown", "127.0.0.1" in d["peers"], str(d["peers"]))

    print("\n== E. export → ro")
    do(T, "nfs.export_add", export("ro"), "success", label="(ro)")
    act = [e for e in nfs()["active"] if e["path"] == EXP]
    check("exportfs -v shows ro", act and "ro" in act[0]["options"], str(act))
    fixture(["sh", "-c", f"umount {MNT} && mount -t nfs -o vers=4,rw 127.0.0.1:{EXP} {MNT}"])
    w = FX.run(["sudo", "-n", "sh", "-c", f"echo x > {MNT}/lac-test-2.txt"])
    check("write through the client now fails", w.returncode != 0, w.stderr.strip()[-80:])

    print("\n== F. umount + remove")
    do(T, "storage.umount", {"mountpoint": MNT}, "success", confirm=True)
    do(T, "nfs.export_remove", {"path": EXP}, "success", confirm=True)
    d = nfs()
    check("export gone from exportfs -v and from the file", not any(e["path"] == EXP for e in d["active"] + d["configured"]))
    check("CLI export untouched", any(e["path"] == CLI for e in d["active"]))


def cleanup():
    fixture(["sh", "-c", f"umount {MNT} 2>/dev/null; rmdir {MNT} 2>/dev/null; rm -f {CLI_FILE} /etc/exports.d/lac.exports*; "
                         f"exportfs -ra 2>/dev/null; rm -rf {EXP} {CLI}; true"])
    if not was_installed and T:
        do(T, "package.remove", {"packages": ["nfs-kernel-server"], "purge": True}, ("success", "no_change"), confirm=True, label="(cleanup)")
    left = FX.run(["sh", "-c", f"ls -d {EXP} {CLI} {MNT} /etc/exports.d/lac.exports 2>/dev/null | wc -l; findmnt -t nfs,nfs4 -n | wc -l"])
    print("   leftovers (paths, nfs mounts):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
