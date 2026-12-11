"""APT sources (sources.list(5)): one-line `deb [opts] URI suite [component…]` in /etc/apt/sources.list and sources.list.d/*.list,
and deb822 stanzas (Types/URIs/Suites/Components/Enabled/Signed-By) in sources.list.d/*.sources. Read-only, no root needed."""
from __future__ import annotations

import re

DIR = "/etc/apt/sources.list.d"
MAIN = "/etc/apt/sources.list"


def parse_list(path: str, text: str) -> list[dict]:
    out = []
    for n, ln in enumerate(text.splitlines(), 1):
        s = ln.strip()
        off = bool(re.match(r"#\s*deb(-src)?\s", s))
        if off:
            s = s.lstrip("#").strip()
        if not re.match(r"deb(-src)?\s", s):
            continue
        s = s.split("#", 1)[0]
        opts = {}
        m = re.match(r"(deb(?:-src)?)\s+\[([^\]]*)\]\s+(.*)$", s)
        if m:
            typ, rest = m.group(1), m.group(3)
            for o in m.group(2).split():
                k, _, v = o.partition("=")
                opts[k] = v
        else:
            typ, rest = s.split(None, 1) if len(s.split(None, 1)) == 2 else (s, "")
        cd = re.match(r"(cdrom:\[[^\]]*\]/?)\s+(.*)$", rest)       # the cdrom URI has spaces inside [...]
        f = [cd.group(1), *cd.group(2).split()] if cd else rest.split()
        if len(f) < 2:
            continue
        out.append({"file": path, "line": n, "format": "one-line", "types": [typ], "uris": [f[0]], "suites": [f[1]], "components": f[2:],
                    "enabled": not off, "signed_by": opts.get("signed-by"), "arch": opts.get("arch")})
    return out


def parse_sources(path: str, text: str) -> list[dict]:
    out = []
    for n, stanza in enumerate(re.split(r"\n\s*\n", text)):
        kv, key = {}, None
        for ln in stanza.splitlines():
            if ln.startswith("#"):
                continue
            if ln[:1] in (" ", "\t") and key:          # continuation line (e.g. an inline Signed-By key)
                kv[key] += "\n" + ln.strip()
                continue
            if ":" in ln:
                key, v = ln.split(":", 1)
                key = key.strip().lower()
                kv[key] = v.strip()
        if "uris" not in kv:
            continue
        sb = kv.get("signed-by")
        out.append({"file": path, "line": n + 1, "format": "deb822", "types": kv.get("types", "").split(), "uris": kv["uris"].split(),
                    "suites": kv.get("suites", "").split(), "components": kv.get("components", "").split(),
                    "enabled": kv.get("enabled", "yes").lower() not in ("no", "false", "0"),
                    "signed_by": ("(inline key)" if sb and "\n" in sb else sb), "arch": kv.get("architectures")})
    return out


def targets(ex) -> set[tuple[str, str, str]] | None:
    """(base URI, suite, component) of every Packages index apt knows (after apt update); None if apt-get is missing."""
    r = ex.run(["apt-get", "indextargets", "--format", "$(IDENTIFIER) $(BASE_URI) $(RELEASE) $(COMPONENT)"])
    if r.returncode != 0:
        return None
    out = set()
    for ln in r.stdout.splitlines():
        f = ln.split()
        if len(f) == 4 and f[0] == "Packages":
            out.add((re.sub(r"/dists/.*$", "", f[1]).rstrip("/"), f[2], f[3]))
    return out


def sources(ex) -> dict:
    files = [MAIN]
    try:
        names = sorted(e["name"] if isinstance(e, dict) else e for e in ex.list_dir(DIR))
        files += [f"{DIR}/{n}" for n in names if n.endswith((".list", ".sources"))]
    except OSError:
        pass
    rows = []
    for f in files:
        try:
            text = ex.read_text(f)
        except OSError:
            continue
        rows += parse_sources(f, text) if f.endswith(".sources") else parse_list(f, text)
    known = targets(ex)
    for r in rows:              # components named in the source that apt has no index for (not in the archive's Release file, or no apt update yet)
        r["missing"] = None if known is None or not r["enabled"] or "deb" not in r["types"] else sorted(
            {c for u in r["uris"] for s in r["suites"] for c in r["components"] if (u.rstrip("/"), s, c) not in known})
    return {"rows": rows, "files": files}
