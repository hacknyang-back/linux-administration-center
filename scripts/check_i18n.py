#!/usr/bin/env python3
"""Report i18n keys used in the frontend but not defined (both languages are defined together as [en, ko])."""
import re, sys, pathlib
root = pathlib.Path(__file__).resolve().parent.parent / "lac/static/js"
src = {p: p.read_text() for p in root.rglob("*.js")}
defined = set()
for text in src.values():
    for m in re.finditer(r"""(?:^|[\s{,])(?:'([^']+)'|([A-Za-z_][\w]*))\s*:\s*\[\s*['`"]""", text, re.M):
        defined.add(m.group(1) or m.group(2))
used = {}
for p, text in src.items():
    for m in re.finditer(r"""\bt\(\s*'([^']+)'\s*[,)]""", text):
        used.setdefault(m.group(1), p.name)
missing = sorted(k for k in used if k not in defined)
for k in missing:
    print(f"MISSING {k}  ({used[k]})")
print(f"{len(used)} keys used, {len(missing)} missing")
sys.exit(1 if missing else 0)
