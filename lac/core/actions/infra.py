"""Infrastructure services: what is installed and running, and each program's own configuration check.

The catalog lists, per service, the Ubuntu 22.04 package, systemd unit(s), main config file, the official config/health
check command (see docs/REFERENCE_MAPPING.md) and the ports it normally listens on. Status is read from the target:
dpkg-query (package), systemctl show (unit), ss -ltnuH (listening sockets) — nothing is assumed from the catalog alone.
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Param, Step, T, register

# id: (title, packages, units, config files, check argv or None, ports "53/udp"…)
CATALOG = {
    "ssh": ("OpenSSH server (SSH/SFTP)", ["openssh-server"], ["ssh"], ["/etc/ssh/sshd_config"], ["sshd", "-t"], ["22/tcp"]),
    "time": ("Time sync (timesyncd / chrony)", ["systemd-timesyncd", "chrony"], ["systemd-timesyncd", "chrony"],
             ["/etc/systemd/timesyncd.conf", "/etc/chrony/chrony.conf"], ["timedatectl", "show"], ["123/udp"]),
    "dns": ("DNS server (BIND9)", ["bind9"], ["named"], ["/etc/bind/named.conf"], ["named-checkconf", "-z"], ["53/udp", "53/tcp"]),
    "dhcp": ("DHCP server (isc-dhcp-server)", ["isc-dhcp-server"], ["isc-dhcp-server"], ["/etc/dhcp/dhcpd.conf"],
             ["dhcpd", "-t", "-4", "-cf", "/etc/dhcp/dhcpd.conf"], ["67/udp"]),
    "nfs": ("NFS server", ["nfs-kernel-server"], ["nfs-server"], ["/etc/exports"], ["exportfs", "-v"], ["2049/tcp"]),
    "samba": ("Samba (SMB file sharing)", ["samba"], ["smbd", "nmbd"], ["/etc/samba/smb.conf"], ["testparm", "-s"], ["445/tcp", "139/tcp"]),
    "nginx": ("Nginx web server", ["nginx"], ["nginx"], ["/etc/nginx/nginx.conf"], ["nginx", "-t"], ["80/tcp", "443/tcp"]),
    "apache": ("Apache HTTP Server", ["apache2"], ["apache2"], ["/etc/apache2/apache2.conf"], ["apache2ctl", "configtest"], ["80/tcp", "443/tcp"]),
    "tomcat": ("Apache Tomcat 9 (WAS)", ["tomcat9"], ["tomcat9"], ["/etc/tomcat9/server.xml"], None, ["8080/tcp"]),
    "mariadb": ("MariaDB (DB)", ["mariadb-server"], ["mariadb"], ["/etc/mysql/mariadb.conf.d/50-server.cnf"], ["mariadb-admin", "ping"], ["3306/tcp"]),
}


def parse_dpkg(text: str) -> dict:
    """dpkg-query -W -f '${Package}\\t${db:Status-Abbrev}\\t${Version}\\n' -> {pkg: version} for installed ('ii')."""
    out = {}
    for ln in text.splitlines():
        p = ln.split("\t")
        if len(p) == 3 and p[1].startswith("ii"):
            out[p[0]] = p[2]
    return out


def parse_show(text: str) -> dict:
    """systemctl show -p Id,LoadState,ActiveState,SubState,UnitFileState,MainPID U1 U2 … (blocks split by blank lines)."""
    out = {}
    for block in text.strip().split("\n\n"):
        d = dict(ln.split("=", 1) for ln in block.splitlines() if "=" in ln)
        if d.get("Id"):
            out[d["Id"].removesuffix(".service")] = d
    return out


def parse_ss(text: str) -> list[dict]:
    """ss -ltnupH: Netid State Recv-Q Send-Q Local:Port Peer:Port [users:(("name",pid=N,fd=M),…)] -> [{proto, addr, port, procs}]"""
    out = []
    for ln in text.splitlines():
        p = ln.split()
        if len(p) >= 5 and ":" in p[4]:
            addr, _, port = p[4].rpartition(":")
            if port.isdigit():
                procs = [{"name": n, "pid": int(i)} for n, i in re.findall(r'\("([^"]+)",pid=(\d+)', ln)]
                out.append({"proto": p[0], "addr": addr.strip("[]"), "port": int(port), "procs": procs})
    return out


def unit_pids(ex, show: dict) -> set[int]:
    """All processes of a unit: its cgroup.procs (cgroup v2) plus MainPID."""
    pids = {int(show["MainPID"])} if show.get("MainPID", "0").isdigit() and show.get("MainPID") != "0" else set()
    cg = show.get("ControlGroup")
    if cg:
        try:
            pids |= {int(x) for x in ex.read_text(f"/sys/fs/cgroup{cg}/cgroup.procs").split() if x.isdigit()}
        except OSError:
            pass
    return pids


def status(ex, ss_text: str | None = None) -> dict:
    """Real state of every catalog service on the target. ss_text = `ss -ltnupH` run as root (owner of each socket);
    without it a port is only known to be in use, not by which program."""
    pkgs = sorted({p for v in CATALOG.values() for p in v[1]})
    units = sorted({u for v in CATALOG.values() for u in v[2]})
    inst = parse_dpkg(ex.run(["dpkg-query", "-W", "-f", "${Package}\t${db:Status-Abbrev}\t${Version}\n", *pkgs]).stdout)
    show = parse_show(ex.run(["systemctl", "show", "--no-pager", "-p",
                              "Id,LoadState,ActiveState,SubState,UnitFileState,MainPID,ControlGroup",
                              *[u + ".service" for u in units]]).stdout)
    socks = parse_ss(ss_text if ss_text is not None else ex.run(["ss", "-ltnuH"]).stdout)
    out = []
    for sid, (title, ps, us, confs, chk, ports) in CATALOG.items():
        pids = set()
        for u in us:
            if show.get(u, {}).get("ActiveState") == "active":
                pids |= unit_pids(ex, show[u])
        listening = []
        for want in ports:
            n, proto = want.split("/")
            hits = [x for x in socks if x["port"] == int(n) and x["proto"] == proto]
            mine = [x for x in hits if any(pr["pid"] in pids for pr in x["procs"])]
            others = sorted({pr["name"] for x in hits for pr in x["procs"] if pr["pid"] not in pids})
            state = ("listening" if mine else "other" if others else "unknown" if hits and ss_text is None
                     else "other" if hits else "closed")
            listening.append({"port": want, "state": state, "addrs": sorted({x["addr"] for x in (mine or hits)}),
                              "others": others})
        out.append({"id": sid, "title": title, "packages": {p: inst.get(p) for p in ps},
                    "units": [{"unit": u, **{k: show.get(u, {}).get(k, "") for k in ("LoadState", "ActiveState", "SubState", "UnitFileState", "MainPID")}}
                              for u in us],
                    "configs": confs, "check": " ".join(chk) if chk else None, "ports": listening})
    return {"services": out, "owners_known": ss_text is not None}


register(Action(
    id="infra.sockets", area="services", title=T("Listening sockets with their programs (ss -p)", "프로그램별 LISTEN 소켓 (ss -p)"),
    risk="read", privileged=True, readonly=True, commands=["ss"],
    summary=T("ss -ltnup lists listening TCP/UDP sockets with the owning process (root sees every process).",
              "ss -ltnup 은 LISTEN 중인 TCP/UDP 소켓과 그 프로세스를 보여줍니다 (root 는 모든 프로세스를 봄)."),
    params=[], plan=lambda a, ctx: [Step(["ss", "-ltnupH"])],
))


register(Action(
    id="infra.check", area="services", title=T("Check service configuration", "서비스 설정 검사"), risk="read",
    privileged=True, readonly=True, commands=sorted({v[4][0] for v in CATALOG.values() if v[4]}),
    summary=T("Runs the program's own configuration check: sshd -t, named-checkconf -z, dhcpd -t, exportfs -v, testparm -s, "
              "nginx -t, apache2ctl configtest, mariadb-admin ping, timedatectl show.",
              "프로그램 자체의 설정 검사를 실행합니다: sshd -t, named-checkconf -z, dhcpd -t, exportfs -v, testparm -s, nginx -t, "
              "apache2ctl configtest, mariadb-admin ping, timedatectl show."),
    params=[Param("service", kind="choice", choices=[k for k, v in CATALOG.items() if v[4]], required=True)],
    plan=lambda a, ctx: [Step(CATALOG[a["service"]][4], timeout=60)],
))


# -------------------------------------------------- SSH / SFTP: effective configuration (sshd -T) as root
SSH_KEYS = ("port", "listenaddress", "permitrootlogin", "passwordauthentication", "pubkeyauthentication",
            "kbdinteractiveauthentication", "allowusers", "allowgroups", "denyusers", "denygroups", "subsystem",
            "chrootdirectory", "forcecommand", "maxauthtries", "x11forwarding", "usepam", "allowtcpforwarding", "logingracetime",
            "clientaliveinterval")


def parse_sshd_T(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        k, _, v = ln.partition(" ")
        if k in SSH_KEYS:
            out.setdefault(k, []).append(v.strip())
    return {k: " ".join(v) if k not in ("port", "listenaddress") else v for k, v in out.items()}


def parse_match(text: str) -> list[dict]:
    """Match blocks of sshd_config: [{criteria, settings:{k:v}}] (first match wins in sshd)."""
    blocks, cur = [], None
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        k, _, v = s.partition(" ")
        if k.lower() == "match":
            cur = {"criteria": v.strip(), "settings": {}}
            blocks.append(cur)
        elif cur is not None:
            cur["settings"][k] = v.strip()
    return blocks


def _match_user(v, ctx):
    return V.name(v, "user") if v else ""


register(Action(
    id="ssh.effective", area="services", title=T("Effective sshd settings (sshd -T)", "sshd 실제 적용 설정 (sshd -T)"), risk="read",
    privileged=True, readonly=True, commands=["sshd"],
    summary=T("sshd -T prints the configuration sshd really uses (defaults + sshd_config + sshd_config.d, first value wins); "
              "-C user=NAME evaluates Match blocks for that user.",
              "sshd -T 는 sshd 가 실제로 쓰는 설정(기본값 + sshd_config + sshd_config.d, 먼저 나온 값 우선)을 출력합니다. "
              "-C user=이름 은 그 사용자에 대한 Match 블록을 적용해 보여줍니다."),
    params=[Param("user", default="", validate=_match_user)],
    plan=lambda a, ctx: [Step(["sshd", "-T"] + (["-C", f"user={a['user']},host=localhost,addr=127.0.0.1"] if a["user"] else []))],
))


def chroot_problems(ex, path: str) -> list[str]:
    """sshd_config(5) ChrootDirectory: every component must be root-owned and not group/other-writable."""
    probs, cur = [], ""
    for part in [""] + [p for p in path.split("/") if p]:
        cur = cur.rstrip("/") + "/" + part if part else "/"
        try:
            st = ex.stat(cur)
        except OSError:
            probs.append(f"{cur}: does not exist")
            break
        if st["uid"] != 0:
            probs.append(f"{cur}: owner is {st['owner']}, must be root")
        if int(st["mode_octal"], 8) & 0o022:
            probs.append(f"{cur}: mode {st['mode_octal']} is group/other-writable")
    return probs


SFTP_RE = re.compile(r"internal-sftp|sftp-server")
