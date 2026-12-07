"""Small builders shared by action modules."""
from __future__ import annotations

import re

from ..registry import Check, T


def check_rc(desc: dict, argv: list[str], ok: bool = True, privileged: bool = False) -> Check:
    return Check(desc, argv, (lambda r: r.returncode == 0) if ok else (lambda r: r.returncode != 0),
                 privileged=privileged)


def check_contains(desc: dict, argv: list[str], needle: str, present: bool = True,
                   privileged: bool = False, word: bool = False) -> Check:
    def expect(r):
        if word:
            found = re.search(rf"(^|[\s,:]){re.escape(needle)}($|[\s,:])", r.stdout) is not None
        else:
            found = needle in r.stdout
        return r.returncode == 0 and found == present if present else found == present
    return Check(desc, argv, expect, privileged=privileged)


def check_regex(desc: dict, argv: list[str], pattern: str, privileged: bool = False) -> Check:
    return Check(desc, argv, lambda r: r.returncode == 0 and re.search(pattern, r.stdout, re.M) is not None,
                 privileged=privileged)


def exists_check(path: str) -> Check:
    return check_rc(T(f"{path} exists", f"{path} 존재 확인"), ["stat", "-c", "%A %U:%G %s %n", path])


def absent_check(path: str) -> Check:
    return check_rc(T(f"{path} no longer exists", f"{path} 삭제 확인"), ["stat", path], ok=False)


def csv_names(values: list[str], validator, field: str) -> list[str]:
    out = []
    for v in values or []:
        v = validator(v, field)
        if v not in out:
            out.append(v)
    return out
