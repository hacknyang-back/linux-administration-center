#!/usr/bin/env python3
"""Security Assurance area 08: SHA-256 of the release file set, tied to a Git commit.

Release set = every Git-tracked file at HEAD except docs/ and top-level *.md (documentation and the evidence itself
change after the assessment; the program must not). Writes docs/security-evidence/SHA256SUMS and prints the lac/
fingerprint that the Security & Trust Center compares with the running build.
  .venv/bin/python scripts/security/release_hashes.py            # write SHA256SUMS for HEAD (working tree must be clean for that set)
  .venv/bin/python scripts/security/release_hashes.py --verify   # recompute and compare (exit 1 on any difference)
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from lac.web.assurance import fingerprint  # noqa: E402

SUMS = ROOT / "docs" / "security-evidence" / "SHA256SUMS"


def release_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    return sorted(f for f in out.split("\0") if f and not f.startswith("docs/") and not ("/" not in f and f.endswith(".md"))
                  and not (ROOT / f).is_symlink())


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    files = release_files()
    if "--verify" in sys.argv:
        want = dict(reversed(ln.split("  ", 1)) for ln in SUMS.read_text().splitlines() if ln)
        bad = [f for f, h in want.items() if not (ROOT / f).exists() or sha(ROOT / f) != h]
        extra = sorted(set(files) - set(want))
        print(f"{len(want)} files listed; mismatched/missing: {len(bad)}; new unlisted: {len(extra)}")
        for f in (bad + extra)[:20]:
            print("  ", f)
        print("lac/ fingerprint now:", fingerprint())
        sys.exit(1 if bad or extra else 0)
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *files], cwd=ROOT, capture_output=True, text=True).stdout
    if dirty.strip():
        sys.exit("release files have uncommitted changes:\n" + dirty)
    SUMS.parent.mkdir(parents=True, exist_ok=True)
    SUMS.write_text("".join(f"{sha(ROOT / f)}  {f}\n" for f in files))
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"commit {head}\nfiles {len(files)}\nSHA256SUMS sha256 {sha(SUMS)}\nlac_fingerprint {fingerprint()}")


if __name__ == "__main__":
    main()
