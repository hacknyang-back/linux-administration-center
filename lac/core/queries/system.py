"""Dashboard metrics from /proc and standard tools, through the executor."""
from __future__ import annotations

import collections
import json
import threading
import time

KEY_SERVICES = ["ssh.service", "NetworkManager.service", "ufw.service", "cron.service", "systemd-resolved.service",
                "rsyslog.service", "systemd-journald.service", "lac.service"]


def _cpu_times(ex):
    line = ex.read_text("/proc/stat").splitlines()[0].split()[1:]
    vals = list(map(int, line))
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def _per_cpu(ex):
    res = []
    for line in ex.read_text("/proc/stat").splitlines()[1:]:
        if not line.startswith("cpu"):
            break
        v = list(map(int, line.split()[1:]))
        res.append((v[3] + v[4], sum(v)))
    return res


def meminfo(ex) -> dict:
    m = {}
    for line in ex.read_text("/proc/meminfo").splitlines():
        k, v = line.split(":", 1)
        m[k] = int(v.split()[0]) * 1024
    return {"total": m["MemTotal"], "available": m["MemAvailable"], "used": m["MemTotal"] - m["MemAvailable"],
            "buffers": m.get("Buffers", 0), "cached": m.get("Cached", 0),
            "swap_total": m.get("SwapTotal", 0), "swap_used": m.get("SwapTotal", 0) - m.get("SwapFree", 0)}


def net_counters(ex) -> dict:
    res = {}
    for line in ex.read_text("/proc/net/dev").splitlines()[2:]:
        name, data = line.split(":", 1)
        f = data.split()
        res[name.strip()] = (int(f[0]), int(f[8]))
    return res


def os_release(ex) -> dict:
    out = {}
    for line in ex.read_text("/etc/os-release").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v.strip('"')
    return out


def static_info(ex) -> dict:
    u = ex.uname()
    osr = os_release(ex)
    cpu_model, cores = "", 0
    for line in ex.read_text("/proc/cpuinfo").splitlines():
        if line.startswith("model name") and not cpu_model:
            cpu_model = line.split(":", 1)[1].strip()
        if line.startswith("processor"):
            cores += 1
    r = ex.run(["systemd-detect-virt"])
    return {"hostname": u["nodename"], "kernel": u["release"], "arch": u["machine"],
            "os": osr.get("PRETTY_NAME", ""), "cpu_model": cpu_model, "cores": cores,
            "virtualization": r.stdout.strip() or "none"}


def uptime(ex) -> float:
    return float(ex.read_text("/proc/uptime").split()[0])


def disks(ex) -> list[dict]:
    r = ex.run(["df", "-B1", "-x", "tmpfs", "-x", "devtmpfs", "-x", "squashfs", "-x", "overlay", "-x", "efivarfs",
                "--output=source,fstype,size,used,avail,pcent,target"])
    out = []
    for line in r.stdout.splitlines()[1:]:
        p = line.split()
        if len(p) >= 7:
            out.append({"source": p[0], "fstype": p[1], "size": int(p[2]), "used": int(p[3]), "avail": int(p[4]),
                        "percent": int(p[5].rstrip("%") or 0), "target": " ".join(p[6:])})
    return out


def services_status(ex, units=None) -> list[dict]:
    units = units or KEY_SERVICES
    r = ex.run(["systemctl", "show", "-p", "Id,ActiveState,SubState,UnitFileState,LoadState,Description", "--"] + units)
    out, cur = [], {}
    for line in r.stdout.splitlines() + [""]:
        if not line.strip():
            if cur:
                if cur.get("LoadState") != "not-found" and all(o["unit"] != cur.get("Id") for o in out):   # sshd→ssh, mysql→mariadb: aliases show the same Id
                    out.append({"unit": cur.get("Id"), "active": cur.get("ActiveState"), "sub": cur.get("SubState"),
                                "enabled": cur.get("UnitFileState"), "description": cur.get("Description")})
                cur = {}
            continue
        k, _, v = line.partition("=")
        cur[k] = v
    return out


class Sampler:
    """Background sampler: CPU %, per-core %, memory, network rates. Keeps 5 minutes of history."""

    def __init__(self, ex, interval: float = 2.0, keep: int = 150):
        self.ex = ex
        self.interval = interval
        self.history = collections.deque(maxlen=keep)
        self._prev = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def sample(self) -> dict | None:
        now = time.time()
        cpu = _cpu_times(self.ex)
        cores = _per_cpu(self.ex)
        net = net_counters(self.ex)
        mem = meminfo(self.ex)
        point = None
        if self._prev:
            pt, pcpu, pcores, pnet = self._prev
            dt = max(now - pt, 0.001)
            d_idle, d_total = cpu[0] - pcpu[0], cpu[1] - pcpu[1]
            core_pct = [round(100 * (1 - (c[0] - p[0]) / max(c[1] - p[1], 1)), 1) for c, p in zip(cores, pcores)]
            rx = sum(v[0] - pnet.get(k, v)[0] for k, v in net.items() if k != "lo")
            tx = sum(v[1] - pnet.get(k, v)[1] for k, v in net.items() if k != "lo")
            point = {"t": now, "cpu": round(100 * (1 - d_idle / max(d_total, 1)), 1), "cores": core_pct,
                     "mem": round(100 * mem["used"] / mem["total"], 1),
                     "swap": round(100 * mem["swap_used"] / mem["swap_total"], 1) if mem["swap_total"] else 0,
                     "rx": max(rx, 0) / dt, "tx": max(tx, 0) / dt}
            with self._lock:
                self.history.append(point)
        self._prev = (now, cpu, cores, net)
        return point

    def start(self):
        if self._thread:
            return
        def loop():
            while not self._stop.is_set():
                try:
                    self.sample()
                except Exception:  # noqa: BLE001
                    pass
                self._stop.wait(self.interval)
        self._thread = threading.Thread(target=loop, name="lac-sampler", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.history)


def dashboard(ex, sampler: Sampler) -> dict:
    hist = sampler.snapshot()
    la = ex.loadavg()
    return {"info": static_info(ex), "uptime": uptime(ex), "memory": meminfo(ex), "disks": disks(ex),
            "load": la, "services": services_status(ex), "history": hist, "latest": hist[-1] if hist else None,
            "net_ifaces": {k: {"rx": v[0], "tx": v[1]} for k, v in net_counters(ex).items()}}


def dumps(o):
    return json.dumps(o)
