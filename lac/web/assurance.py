"""Security & Trust Center data (lives in lac/web, not lac/core: it reads a docs file, and lac/core changes force a root-helper reinstall): the stored, sanitized assurance evidence (docs/security-evidence/assurance.json).

Read-only. Nothing here runs a scanner; results come only from the committed evidence file. `fingerprint()` hashes the
shipped program (lac/) so the page can say whether the running build is the one that was assessed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "security-evidence" / "assurance.json"


def fingerprint(root: Path = ROOT) -> str:
    """SHA-256 over every file of lac/ (path + bytes, sorted), excluding bytecode caches."""
    h = hashlib.sha256()
    base = root / "lac"
    for p in sorted(base.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(str(p.relative_to(root)).encode() + b"\0")
            h.update(p.read_bytes())
    return h.hexdigest()


def assurance() -> dict:
    if not EVIDENCE.exists():
        return {"available": False}
    d = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    cur = fingerprint()
    want = (d.get("integrity") or {}).get("lac_fingerprint")
    d.update(available=True, running_fingerprint=cur, build_matches=bool(want) and cur == want)
    return d
