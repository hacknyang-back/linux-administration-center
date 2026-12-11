"""Service topology (Client → WEB → WAS → DB) from the registered servers' roles.

Two different things are kept apart on purpose:
  * configured edges — derived from the roles in the inventory; they say nothing about the network.
  * tested edges     — a real TCP connect FROM the source machine TO the target's service port, run on the source
                       (the manager for "Client", otherwise over SSH on that server). Only these can be "ok".
  * application check — after the TCP connect: WEB/WAS an HTTP request (curl, status code), DB the server greeting
                       MariaDB/MySQL sends on connect (version, or "Host … is not allowed to connect") — no credentials.
"""
from __future__ import annotations

import re
import time

TIERS = ["WEB", "WAS", "DB"]
DEFAULT_PORTS = {"WEB": 80, "WAS": 8080, "DB": 3306}
# fixed script, host/port as positional args ($0 $1): bash's /dev/tcp needs no nc/curl on the server
TCP_PROBE = 'exec 3<>"/dev/tcp/$0/$1"'
# dd returns after the first read: the server sends its greeting and then waits for the client (head -c would wait too,
# be killed by timeout and lose its buffered output); a refused host gets the error packet and the connection closed
DB_GREETING = 'exec 3<>"/dev/tcp/$0/$1" && timeout 3 dd bs=512 count=1 status=none <&3 | tr -c "[:print:]" " "'


def configured(servers: list[dict]) -> dict:
    tiers = [t for t in TIERS if any(s["role"] == t for s in servers)]
    nodes = [{"id": s["id"], "name": s["name"], "host": s["host"], "role": s["role"], "status": s["status"],
              "last_ok_at": s.get("last_ok_at")} for s in servers if s["role"] in tiers]
    edges, prev = [], [{"id": "client", "name": "Client (LAC manager)", "role": "CLIENT"}]
    for tier in tiers:
        cur = [n for n in nodes if n["role"] == tier]
        edges += [{"from": a["id"], "to": b["id"], "tier": tier} for a in prev for b in cur]
        prev = cur
    return {"tiers": tiers, "nodes": nodes, "edges": edges, "ports": DEFAULT_PORTS}


def probe(ex, host: str, port: int) -> dict:
    t0 = time.time()
    r = ex.run(["timeout", "5", "bash", "-c", TCP_PROBE, host, str(port)], timeout=15)
    err = (r.stderr or "").strip().splitlines()
    return {"state": "ok" if r.returncode == 0 else "fail", "command": r.display, "rc": r.returncode,
            "detail": "" if r.returncode == 0 else (err[-1] if err else ("timeout" if r.returncode == 124 else f"rc={r.returncode}"))[:200],
            "ms": int((time.time() - t0) * 1000), "at": time.time()}


def app_probe(ex, tier: str, host: str, port: int) -> dict:
    """Application-level answer behind an open port, run on the same source machine."""
    if tier == "DB":
        r = ex.run(["timeout", "6", "bash", "-c", DB_GREETING, host, str(port)], timeout=15)
        text = " ".join(r.stdout.split())
        m = re.search(r"(\d+\.\d+\.\d+[-\w.]*)", text)
        if "is not allowed to connect" in text or "blocked" in text:
            state, detail = "fail", (re.search(r"Host '[^']*' is (?:not allowed to connect|blocked)[^.]*", text) or [text])[0][:160]
        elif m:
            state, detail = "ok", f"greeting: {m.group(1)}"
        else:
            state, detail = "fail", f"no MySQL/MariaDB greeting ({text[:80] or 'empty'})"
        return {"state": state, "detail": detail, "command": r.display}
    if not ex.which("curl"):
        return {"state": "skip", "detail": "curl not installed on the source", "command": ""}
    r = ex.run(["curl", "-sS", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", f"http://{host}:{port}/"], timeout=15)
    code = r.stdout.strip()[-3:]
    ok = r.returncode == 0 and code.isdigit() and code != "000" and int(code) < 500
    return {"state": "ok" if ok else "fail", "detail": f"HTTP {code}" if code.isdigit() and code != "000" else (r.stderr.strip()[-120:] or f"rc={r.returncode}"),
            "command": r.display}


def check(servers: list[dict], ports: dict, executor_for) -> dict:
    """executor_for(source) -> executor or raises; source is "client" or a server dict."""
    topo = configured(servers)
    ports = {t: int(ports.get(t) or DEFAULT_PORTS[t]) for t in TIERS}
    by_id = {s["id"]: s for s in servers}
    exs: dict = {}
    for e in topo["edges"]:
        dst = by_id[e["to"]]
        port = ports[e["tier"]]
        e["port"] = port
        src = "client" if e["from"] == "client" else by_id[e["from"]]
        key = "client" if src == "client" else src["id"]
        try:
            if key not in exs:
                exs[key] = executor_for(src)
            e.update(probe(exs[key], dst["host"], port))
            if e["state"] == "ok":
                try:
                    e["app"] = app_probe(exs[key], e["tier"], dst["host"], port)
                except Exception as x:   # the TCP result stands; only the application check is unknown
                    e["app"] = {"state": "skip", "detail": f"application check not run: {x}"[:160], "command": ""}
        except Exception as x:     # source itself not reachable/usable: the edge is untested, not failed
            e.update({"state": "untested", "detail": f"source not usable: {x}"[:200], "at": time.time()})
    topo["ports"] = ports
    return topo
