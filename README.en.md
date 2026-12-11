<div align="center">
  <img src="docs/screenshots/prompt.webp" width="120" alt="Prompt, the green HackNyang LAC mascot">
  <h1>HackNyang LAC</h1>
  <p><strong>Linux Administration Center</strong></p>
  <p>A web console that manages real Linux servers and shows the real command, result and system structure behind every action</p>
  <p>English · <a href="README.md">한국어</a></p>
  <p>
    <img src="https://img.shields.io/badge/version-1.0.1-3EC08A" alt="version 1.0.1">
    <img src="https://img.shields.io/badge/Ubuntu-22.04_LTS-E95420?logo=ubuntu&logoColor=white" alt="Ubuntu 22.04 LTS">
    <img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache License 2.0">
    <img src="https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10">
    <img src="https://img.shields.io/badge/bind-127.0.0.1%3A8000-555" alt="default address 127.0.0.1:8000">
  </p>
</div>

![LAC dashboard in light/Korean and dark/English themes, with measured CPU, memory, disk and network values](docs/screenshots/hero.webp)

LAC manages Linux from the browser, like Cockpit or Windows Admin Center. The difference: **every action is also teaching material**. Before a change it shows the exact command it will run; afterwards it shows the command that really ran, its output and exit code, and the verification commands that re-read the system.

The goal is that **Linux CLI ↔ real system state ↔ LAC GUI ↔ structure diagrams** all show the same thing. If students change something in a terminal with `mdadm`, `useradd` or `systemctl`, a refresh in LAC shows it; whatever LAC changes is recorded with the real command and its verification. LAC is not a simulator or a web textbook — it changes real servers.

- **Central management, agentless** — LAC is installed on one manager. Other Linux servers are managed over SSH (reads and verification) and Ansible modules (changes); a managed server needs only an SSH account with sudo.
- **Visualisation for teaching** — RAID/LVM layout, port ↔ process ↔ service, UFW → nftables, WEB → WAS → DB links, drawn from real data. A link that was not tested is never shown as healthy.
- **Safe by construction** — the web app runs as a normal user and binds to `127.0.0.1`. Root actions go only through a root-owned helper (one sudo rule) that re-validates arguments and guards. Network and firewall changes roll back automatically unless confirmed.

## Features

| Area | What you can do |
|---|---|
| Dashboard | live CPU/memory/disk/network, per-core load, filesystems, key services |
| Servers & topology | register servers, compare host-key fingerprints before trusting, connection test, WEB → WAS → DB map (configured vs. tested links) |
| Users / groups | create, modify, lock, delete; passwords via stdin; sudo rights; SSH keys; password ageing |
| Files & permissions | file explorer, rwx/octal/symbolic modes, SUID/SGID/sticky, chown/chgrp, ACL with mask and effective rights, recursive changes |
| Storage | lsblk tree, partitions, mounts and fstab, loop images, format (retype required), RAID (mdadm) and LVM diagrams, quota, swap |
| Network / firewall | interfaces, routes, DNS, NetworkManager profiles, hostname; UFW rules and UFW → iptables(nft) → nf_tables; **automatic rollback** |
| Processes / services / logs | ps/ss with port ↔ process ↔ unit, signals, renice; systemd units, enable/mask, default target; journalctl filters, logrotate |
| Packages / scheduler / kernel | apt install/remove/hold; crontab builder with next runs, systemd timers; sysctl, time zone |
| Infrastructure services | SSH/SFTP chroot, DNS (BIND9), DHCP, time sync, NFS, Samba, Nginx/Apache virtual hosts, Tomcat, MariaDB |
| Data protection | GPG and LUKS, compression incl. AES-256 ZIP and encrypted 7z, backups with SHA-256 manifest and rsync mirror, integrity baselines |
| Learning & audit | command guide, audit history with every command and result, web terminal (local shell or SSH), Security & Trust Center |

Korean/English and light/dark themes; works down to 390 px wide.

## Architecture

```mermaid
flowchart LR
    UI["Web console · Textual TUI<br/>normal user"] -->|"127.0.0.1 · session · CSRF"| API["FastAPI"]
    API --> RUN["Runner<br/>validate → guards → plan → run → verify → audit"]
    RUN -->|"unprivileged"| EXEC["Executor<br/>argv lists · never shell=True"]
    RUN -->|"registered root actions only"| HELPER["root-owned helper<br/>one sudo rule · re-checks args and guards"]
    EXEC --> OS["Ubuntu 22.04 manager"]
    HELPER --> OS
    RUN --> AUDIT["audit DB · rollback state<br/>~/.local/share/lac"]
    RUN -->|"remote: reads SSH / changes Ansible modules"| NODES["managed Linux servers<br/>no LAC install · SSH key + sudo"]
```

Everything left of the managed servers lives only on the **manager**. Root on a managed server comes from that account's sudo and has nothing to do with the manager's root helper. Details: [ARCHITECTURE.md](ARCHITECTURE.md).

## Install

Officially supported: **Ubuntu 22.04 LTS (x86_64)** with a normal sudo-capable account. Full guide: [docs/INSTALLATION.md](docs/INSTALLATION.md) (Korean).

```bash
mkdir -p ~/lac && cd ~/lac
V=1.0.1
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/lac-$V.tar.gz
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/SHA256SUMS
sha256sum -c SHA256SUMS                       # must say lac-1.0.1.tar.gz: OK
tar xzf lac-$V.tar.gz && cd lac-$V
./install.sh --with-ansible --service         # normal user; Ansible for remote servers; background service
sudo bash scripts/setup-privileged.sh         # the only root step: privileged helper for system changes
./run.sh status
```

With Git: `git clone`, `git checkout v1.0.1`, then the same `./install.sh`. There is no `curl | bash` installer.

## First use

1. Open **http://127.0.0.1:8000** on the manager (from another PC: `ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 USER@MANAGER`) and create the LAC admin account — there is no default password. `./run.sh set-admin admin` does the same from the shell.
2. **Servers** → add a server → copy the LAC SSH key to it (`ssh-copy-id`) → compare the host-key fingerprint with the one shown on the server console → trust → **Test connection**.
3. Pick the target in the sidebar server card. Every page then reads and changes that server; actions without a remote plan show "unsupported" and never fall back to the manager.
4. Every change shows preview → run → verification and lands in **Audit history**.

## Run and operate

| Task | Command |
|---|---|
| start / stop / restart in background | `./run.sh start` · `stop` · `restart` (systemd **user** unit `lac`, no root) |
| status | `./run.sh status` — version, service, web, DB integrity, servers and last test, root helper match |
| logs / version | `./run.sh logs [-f]` · `./run.sh version` |
| foreground | `./run.sh` (Ctrl+C) |
| keep running after logout / start at boot | `loginctl enable-linger $USER` |

## Update and rollback

Updates come only from **published stable GitHub Releases**, never from the latest branch commit.

```bash
./run.sh backup      # DB (admin, sessions, audit, servers), SSH keys, config -> ~/.local/share/lac/backups
./run.sh update      # latest release -> SHA-256 check -> install side by side (../lac-X.Y.Z) -> backup -> switch -> health check
./run.sh rollback    # back to the previous install (--restore-db: DB from just before the update)
```

If the new version does not start or loses the admin/server data, LAC switches back to the previous install and the pre-update DB automatically. A needed root-helper reinstall is printed, never run. SHA-256 proves the download matches the release, not who published it. See [docs/UPGRADE.md](docs/UPGRADE.md).

## Security and verification

Security checks across 10 areas (SAST, SCA, secrets, DAST, malware, network, runtime, integrity, input validation, access control) are published in [docs/SECURITY_AND_TRUST.md](docs/SECURITY_AND_TRUST.md) and in the app (**Learning & audit → Security & Trust**), including residual risks and what was **not** tested. This is not a certification. Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## Supported environment and limits

- Verified: manager Ubuntu 22.04 LTS x86_64 with Python 3.10; managed nodes Ubuntu 22.04. Other systems are refused by the installer unless `--unsupported-os` is given and are not claimed as supported.
- Remote: SSH public-key auth, host keys trusted only after fingerprint comparison, passwordless sudo on the managed account, ansible-core 2.17 in its own venv.
- Not yet verified: multi-node scenarios (DNS secondary, NFS/Samba clients, bulk actions), settings after reboot, real projector and screen readers — see [CHANGELOG.md](CHANGELOG.md).

## Documentation

[Installation](docs/INSTALLATION.md) · [Upgrade](docs/UPGRADE.md) · [Deployment](docs/DEPLOYMENT.md) · [Troubleshooting](TROUBLESHOOTING.md) · [Changelog](CHANGELOG.md) · [Instructor guide](docs/INSTRUCTOR_GUIDE.md) · [Classroom feedback](docs/CLASSROOM_FEEDBACK.md) · [Architecture](ARCHITECTURE.md) (most guides are in Korean)

## License

[Apache License 2.0](LICENSE). Bundled third-party components (xterm.js, JetBrains Mono, Pretendard) keep their own licenses — see [NOTICE](NOTICE).
