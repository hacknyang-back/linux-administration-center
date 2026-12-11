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


def resolved(path: str, ex=None, follow: bool = True) -> list[str]:
    """The path the command really touches, resolved on the target machine (as root inside the helper).
    follow=True: chmod/chown/setfacl/creating files follow a symlink; follow=False: rm/mv act on the link itself,
    so only the parent directories are resolved. Returns [] when it equals the given path or cannot be resolved."""
    if ex is None or not hasattr(ex, "realpath"):
        return []
    norm = os.path.normpath(path)
    try:
        if follow:
            r = ex.realpath(norm)
        else:
            parent, name = os.path.split(norm)
            r = os.path.join(ex.realpath(parent), name) if name else ex.realpath(norm)
    except Exception:  # noqa: BLE001 — unresolvable: the literal path is still checked
        return []
    return [r] if r and os.path.normpath(r) != norm else []


def hard_denied(path: str, ex=None, follow: bool = True) -> bool:
    return any(is_under(p, d) for p in [path, *resolved(path, ex, follow)] for d in HARD_DENY_PATHS)


def _system(path: str) -> bool:
    n = os.path.normpath(path)
    return (hard_denied(n) or n in CRITICAL_PATHS or any(is_under(n, t) for t in SYSTEM_TREES)
            or any(is_under(n, c) for c in CRITICAL_PATHS if c not in ("/", "/home", "/var", "/opt", "/srv")))


# path-valued parameters that are not kind="path" (a value must still start with '/'); "export" is a path on the NFS server
PATH_PARAMS = {"mountpoint", "chroot", "home", "root", "war", "image", "target", "dest", "dest_dir", "save_to", "baseline", "source"}
NO_FOLLOW = {"file.delete", "file.rename"}      # rm / mv act on the link itself


def symlink_guards(action, args: dict, ctx) -> list[Guard]:
    """Every action: a path argument that is a symlink into a protected system tree is refused (the guards of
    each action compare literal paths; this closes the 'link in /tmp → /etc/shadow' bypass for all of them)."""
    for p in action.params:
        if not (p.kind == "path" or p.name in PATH_PARAMS):
            continue
        v = args.get(p.name)
        for x in (v if isinstance(v, list) else [v]):
            if not isinstance(x, str) or not x.startswith("/"):
                continue
            real = resolved(x, getattr(ctx, "executor", None), action.id not in NO_FOLLOW)
            if real and _system(real[0]) and not _system(x):
                return [Guard("deny", T(f"{x} is a symbolic link to {real[0]}, a protected system path. Use the real path instead.",
                                        f"{x} 는 보호된 시스템 경로 {real[0]} 를 가리키는 심볼릭 링크입니다. 실제 경로를 사용하세요."))]
    return []


def path_guards(path: str, verb: dict, recursive: bool = False, ex=None, follow: bool = True) -> list[Guard]:
    g: list[Guard] = []
    real = resolved(path, ex, follow)
    shown = f"{path} (→ {real[0]})" if real else path
    if hard_denied(path, ex, follow):
        g.append(Guard("deny", T(f"{shown} is protected by LAC and cannot be changed here.",
                                 f"{shown} 는 LAC가 보호하는 경로라 변경할 수 없습니다.")))
        return g
    norm = next((os.path.normpath(p) for p in [*real, path]
                 if os.path.normpath(p) in CRITICAL_PATHS or any(is_under(os.path.normpath(p), c) for c in CRITICAL_PATHS if c not in ("/", "/home", "/var", "/opt", "/srv"))
                 or any(is_under(os.path.normpath(p), t) for t in SYSTEM_TREES)), None)
    if norm:
        g.append(Guard("retype", T(f"{shown} is an important system path. {verb['en']} it may break the system.",
                                   f"{shown} 는 중요한 시스템 경로입니다. {verb['ko']} 시스템이 손상될 수 있습니다."),
                       retype=os.path.basename(norm) or "/"))
    elif recursive and os.path.normpath(path).count("/") <= 2:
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
