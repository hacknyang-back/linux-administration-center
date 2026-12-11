#!/usr/bin/env python3
"""Security Assurance area 09: feed hostile values to every action parameter's validator (no execution).

Prints, per hostile class, which (action, param) validators ACCEPT the value. Accepted values are then reviewed
by hand against the plan (argv position, `--`, option value) — acceptance alone is not a vulnerability.
Read-only: validators may run read-only lookups (getent, stat) through the executor; nothing is changed.
Usage: .venv/bin/python scripts/security/fuzz_validators.py [--json OUT]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lac.core import registry as R, validators as V   # noqa: E402
from lac.core.executor import LocalExecutor          # noqa: E402
from lac.core.runner import Runner                   # noqa: E402

PAYLOADS = {
    "option": ["-oProxyCommand=id", "--help", "-rf"],
    "shell": ["a;id", "$(id)", "`id`", "a|id", "a&&id", "a>/tmp/x"],
    "traversal": ["../../etc/passwd", "/tmp/../etc/shadow", "/etc/./shadow", "//etc/shadow"],
    "control": ["a\nb", "a\x00b", "a\rb", "a\tb", "a\x1b[31mb"],
    "long": ["x" * 5000],
    "unicode": ["\u202eabc", "é", "名前", "﻿root"],
    "html": ["<img src=x onerror=alert(1)>", "\"><svg onload=alert(1)>"],
    "glob": ["*", "~root", "?"],
}


def main():
    R.load_all()
    ctx = Runner(LocalExecutor()).ctx()
    rows = []
    for a in sorted(R.REGISTRY.values(), key=lambda a: a.id):
        for p in a.params:
            if p.kind in ("bool", "int", "choice", "secret") or not p.validate:
                continue
            for cls, vals in PAYLOADS.items():
                for v in vals:
                    val = [v] if p.kind == "list" else v
                    try:
                        out = p.validate(val, ctx)
                        rows.append({"action": a.id, "param": p.name, "kind": p.kind, "class": cls, "value": v[:40],
                                     "accepted": True, "normalized": str(out)[:60]})
                    except V.ValidationError:
                        pass
                    except Exception as e:  # noqa: BLE001 — a crash on hostile input is itself a finding
                        rows.append({"action": a.id, "param": p.name, "kind": p.kind, "class": cls, "value": v[:40],
                                     "accepted": None, "error": f"{type(e).__name__}: {e}"[:120]})
    params = {(a.id, p.name) for a in R.REGISTRY.values() for p in a.params if p.kind not in ("bool", "int", "choice", "secret") and p.validate}
    unvalidated = sorted((a.id, p.name, p.kind) for a in R.REGISTRY.values() for p in a.params
                         if p.kind not in ("bool", "int", "choice") and not p.validate)
    print(f"actions={len(R.REGISTRY)} validated text/path/list params={len(params)} payloads={sum(map(len, PAYLOADS.values()))}")
    print(f"params WITHOUT a validator: {len(unvalidated)}")
    for u in unvalidated:
        print("   ", *u)
    for cls in PAYLOADS:
        acc = [r for r in rows if r["class"] == cls and r["accepted"]]
        print(f"[{cls}] accepted by {len({(r['action'], r['param']) for r in acc})} param(s)")
        for r in acc:
            print(f"    {r['action']:28} {r['param']:14} {r['kind']:5} {r['value']!r:34} -> {r['normalized']!r}")
    crashes = [r for r in rows if r["accepted"] is None]
    print(f"[crash] {len(crashes)}")
    for r in crashes:
        print(f"    {r['action']:28} {r['param']:14} {r['value']!r:34} {r['error']}")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
