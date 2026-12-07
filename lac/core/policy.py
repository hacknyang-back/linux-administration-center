"""High-impact policy: which targets are 'big impact' and need extra protection.

Normal work (regular users, groups, files, services) needs only a simple confirm in the UI.
Only the items below get warnings / explicit confirmation / name re-typing.
HARD_DENY items are refused even with confirmation (also enforced inside the helper).
"""
from __future__ import annotations

import os
from types import SimpleNamespace

from .registry import Guard, T

PRIVILEGED_GROUPS = {"root", "sudo", "adm", "wheel", "shadow", "disk", "lxd", "docker",
                     "libvirt", "kvm", "systemd-journal", "netdev", "staff"}

# Never touched through LAC (protects the helper itself and the auth database of the system).
HARD_DENY_PATHS = ["/usr/local/libexec/lac", "/usr/local/lib/lac", "/etc/sudoers",
                   "/etc/lac", "/etc/sudoers.d", "/etc/shadow", "/etc/gshadow", "/proc", "/sys"]

# Changing these needs an explicit re-typed confirmation.
CRITICAL_PATHS = ["/", "/etc", "/boot", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64",
                  "/var", "/root", "/dev", "/run", "/snap", "/home", "/opt", "/srv",
                  "/etc/passwd", "/etc/group", "/etc/fstab", "/etc/hosts", "/etc/ssh",
                  "/etc/systemd", "/etc/netplan", "/etc/NetworkManager", "/etc/pam.d",
                  "/etc/security", "/etc/ufw"]
SYSTEM_TREES = ["/etc", "/boot", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/var/lib", "/root", "/snap"]

CRITICAL_SERVICES = {"ssh.service", "sshd.service", "NetworkManager.service", "dbus.service",
                     "systemd-journald.service", "systemd-logind.service", "systemd-resolved.service",
                     "systemd-udevd.service", "gdm.service", "gdm3.service", "polkit.service",
                     "accounts-daemon.service", "cron.service", "rsyslog.service",
                     "systemd-networkd.service", "lac.service", "user@1000.service"}

ESSENTIAL_PACKAGES = {"sudo", "systemd", "openssh-server", "network-manager", "netplan.io",
                      "python3", "python3-minimal", "bash", "coreutils", "dpkg", "apt", "login",
                      "passwd", "ubuntu-desktop", "gnome-shell", "gdm3", "linux-generic", "grub-pc",
                      "grub-efi-amd64", "libc6", "util-linux", "ufw", "iptables", "nftables",
                      "cryptsetup", "gpg", "tar", "gzip"}


def is_under(path: str, root: str) -> bool:
    path = os.path.normpath(path)
    root = os.path.normpath(root)
    return path == root or path.startswith(root.rstrip("/") + "/")


def hard_denied(path: str) -> bool:
    return any(is_under(path, p) for p in HARD_DENY_PATHS)


def path_guards(path: str, verb: dict, recursive: bool = False) -> list[Guard]:
    g: list[Guard] = []
    if hard_denied(path):
        g.append(Guard("deny", T(f"{path} is protected by LAC and cannot be changed here.",
                                 f"{path} 는 LAC가 보호하는 경로라 변경할 수 없습니다.")))
        return g
    norm = os.path.normpath(path)
    if norm in CRITICAL_PATHS or any(is_under(norm, p) for p in CRITICAL_PATHS if p not in ("/", "/home", "/var", "/opt", "/srv")) \
            or any(is_under(norm, t) for t in SYSTEM_TREES):
        g.append(Guard("retype", T(f"{path} is an important system path. {verb['en']} it may break the system.",
                                   f"{path} 는 중요한 시스템 경로입니다. {verb['ko']} 시스템이 손상될 수 있습니다."),
                       retype=os.path.basename(norm) or "/"))
    elif recursive and norm.count("/") <= 2:
        g.append(Guard("confirm", T(f"Recursive change on a top-level directory ({path}).",
                                    f"상위 디렉터리({path})에 재귀적으로 적용합니다.")))
    return g


def user_info(name: str, ctx) -> SimpleNamespace | None:
    """getent passwd NAME through the executor (works for any future target)."""
    r = ctx.executor.run(["getent", "passwd", name])
    if r.returncode != 0 or not r.stdout.strip():
        return None
    f = r.stdout.strip().split("\n")[0].split(":")
    return SimpleNamespace(pw_name=f[0], pw_uid=int(f[2]), pw_gid=int(f[3]), pw_gecos=f[4],
                           pw_dir=f[5], pw_shell=f[6])


def account_guards(username: str, ctx, what: dict) -> list[Guard]:
    g: list[Guard] = []
    info = user_info(username, ctx)
    if username == "root" or (info and info.pw_uid == 0):
        g.append(Guard("retype", T(f"'{username}' is the root account. {what['en']}",
                                   f"'{username}' 는 root 계정입니다. {what['ko']}"), retype=username))
    elif info and info.pw_uid < 1000:
        g.append(Guard("retype", T(f"'{username}' is a system account (UID {info.pw_uid} < 1000). {what['en']}",
                                   f"'{username}' 는 시스템 계정입니다 (UID {info.pw_uid} < 1000). {what['ko']}"),
                       retype=username))
    if username == ctx.app_user:
        g.append(Guard("retype", T(f"'{username}' runs LAC itself. A wrong change can lock you out.",
                                   f"'{username}' 는 LAC를 실행하는 계정입니다. 잘못 변경하면 접속이 끊길 수 있습니다."),
                       retype=username))
    return g


def group_guard(group: str, ctx, action: dict, user: str | None = None) -> list[Guard]:
    if group in PRIVILEGED_GROUPS:
        return [Guard("confirm", T(f"'{group}' is a privileged group. {action['en']}",
                                   f"'{group}' 는 특권 그룹입니다. {action['ko']}"))]
    return []
