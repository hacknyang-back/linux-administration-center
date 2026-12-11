#!/usr/bin/env python3
"""GPG file encryption on a registered test node through the LAC HTTP API.

usage: .venv/bin/python scripts/verify_gpg.py SERVER_NAME

Fixture: ~/lac-test-gpg/{a.txt, sub/…} of the SSH user. Encrypt a.txt and the folder sub (passphrase with a space and
quotes) → checks decrypt ON the node and compare (sha256sum / diff -r), a wrong passphrase is rejected; outputs are OpenPGP
symmetric packets owned by the user; the passphrase is in no step, check or audit entry and no lac-secret file is left on
the node or the manager. Decrypt both into another folder → identical; wrong passphrase → failed and no output.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary  # noqa: E402

PW = "lac test 'gpg\" pass"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def sh(*argv):
    return FX.run(list(argv)).stdout.strip()


def main():
    global T
    T = add_server(NAME, srv["user"])
    home = sh("sh", "-c", "echo $HOME")
    D, OUT = f"{home}/lac-test-gpg", f"{home}/lac-test-gpg-out"
    FX.run(["sh", "-c", f"mkdir -p {D}/sub/deep {OUT} && echo hello > {D}/a.txt && head -c 300000 /dev/urandom > {D}/sub/r.bin && echo x > {D}/sub/deep/x.txt"])
    seen = []
    r = do(T, "gpg.encrypt", {"sources": [f"{D}/a.txt", f"{D}/sub"], "dest_dir": D, "passphrase": PW}, "success")
    seen.append(json.dumps(r))
    check("checks ran on the node: roundtrip + wrong passphrase", sum(1 for x in r.get("checks", []) if x["passed"]) >= 5,
          " | ".join(x["display"][:40] for x in r.get("checks", [])))
    check("outputs owned by the user, symmetric packets", sh("stat", "-c", "%U", f"{D}/a.txt.gpg") == srv["user"]
          and "symkey enc packet" in FX.run(["gpg", "--batch", "--list-packets", "--pinentry-mode", "cancel", f"{D}/sub.tar.gpg"]).stdout
          + FX.run(["gpg", "--batch", "--list-packets", "--pinentry-mode", "cancel", f"{D}/sub.tar.gpg"]).stderr)
    check("no temporary tar left", not sh("sh", "-c", f"ls -A {D} | grep lac-tmp; true"))
    r = do(T, "gpg.decrypt", {"source": f"{D}/a.txt.gpg", "dest_dir": OUT, "passphrase": PW}, "success")
    seen.append(json.dumps(r))
    check("decrypted file identical", FX.run(["cmp", f"{D}/a.txt", f"{OUT}/a.txt"]).returncode == 0)
    r = do(T, "gpg.decrypt", {"source": f"{D}/sub.tar.gpg", "dest_dir": OUT, "passphrase": PW, "extract_tar": True}, "success")
    seen.append(json.dumps(r))
    check("decrypted folder identical (diff -r), owned by the user", FX.run(["diff", "-r", f"{D}/sub", f"{OUT}/sub"]).returncode == 0
          and sh("stat", "-c", "%U", f"{OUT}/sub/r.bin") == srv["user"] and not sh("sh", "-c", f"ls {OUT}/*.tar 2>/dev/null; true"))
    FX.run(["rm", "-rf", OUT]); FX.run(["mkdir", OUT])
    r = do(T, "gpg.decrypt", {"source": f"{D}/a.txt.gpg", "dest_dir": OUT, "passphrase": PW + "x"}, "failed", label="(wrong passphrase)")
    seen.append(json.dumps(r))
    check("no output after a wrong passphrase", not os.path.basename(sh("sh", "-c", f"ls -A {OUT}")))
    audit = json.dumps(c.get("/api/audit", params={"limit": 50}).json())
    check("passphrase in no result or audit entry", all(PW not in s and "gpg\\\" pass" not in s for s in seen + [audit]))
    check("no lac-secret file left (node /root, manager state dir)",
          FX.run(["sudo", "-n", "sh", "-c", "ls /root | grep -c lac-secret; true"]).stdout.strip() == "0"
          and not any("lac-secret" in f for _, _, fs in os.walk(os.environ["LAC_DATA_DIR"]) for f in fs))


def cleanup():
    FX.run(["sh", "-c", "rm -rf ~/lac-test-gpg ~/lac-test-gpg-out"])
    print("   leftovers:", FX.run(["sh", "-c", "ls -d ~/lac-test-gpg* 2>/dev/null | wc -l; sudo -n sh -c 'ls /root | grep -c lac-secret'; true"]).stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
