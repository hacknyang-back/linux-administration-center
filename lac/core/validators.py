"""Argument validators. Used by the app AND re-run inside the root helper."""
from __future__ import annotations

import ipaddress
import os
import re


class ValidationError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


NAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}\$?$")
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.\-]{0,127}(:[a-z0-9]+)?$")
UNIT_RE = re.compile(r"^[A-Za-z0-9@_.:\\-]{1,200}\.(service|socket|timer|target|mount|path)$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,15}$")
CONN_RE = re.compile(r"^[^\x00-\x1f/]{1,100}$")
GECOS_RE = re.compile(r"^[^:,\x00-\x1f\x7f]{0,100}$")     # no control characters (CR, ESC …) either
MAPPER_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
SAFE_TEXT_RE = re.compile(r"^[^\x00\n\r]*$")


def name(v: str, field: str = "name") -> str:
    v = str(v).strip()
    if not NAME_RE.match(v):
        raise ValidationError(field, "use lowercase letters, digits, '_' or '-', start with a letter or '_', max 32 chars")
    return v


def gecos(v: str, field: str = "comment") -> str:
    v = str(v)
    if not GECOS_RE.match(v):
        raise ValidationError(field, "must not contain ':', ',' or newlines (max 100)")
    return v


def int_range(v, lo: int, hi: int, field: str) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValidationError(field, "must be an integer")
    if not lo <= n <= hi:
        raise ValidationError(field, f"must be between {lo} and {hi}")
    return n


def abs_path(v: str, field: str = "path", must_exist: bool = False) -> str:
    v = str(v)
    if not v.startswith("/") or "\x00" in v or "\n" in v:
        raise ValidationError(field, "must be an absolute path")
    norm = os.path.normpath(v)
    if norm.startswith("//"):
        norm = "/" + norm.lstrip("/")
    if must_exist and not os.path.lexists(norm):
        raise ValidationError(field, "does not exist")
    return norm


def shell(v: str, allowed: list[str], field: str = "shell") -> str:
    v = str(v)
    if v not in allowed:
        raise ValidationError(field, "not listed in /etc/shells (or nologin/false)")
    return v


def mode(v: str, field: str = "mode") -> str:
    """Octal (0755, 4755) or symbolic (u+x,g-w,o=r) chmod mode."""
    v = str(v).strip()
    if re.fullmatch(r"[0-7]{3,4}", v):
        return v
    if re.fullmatch(r"([ugoa]*[-+=][rwxXstugo]*)(,[ugoa]*[-+=][rwxXstugo]*)*", v):
        return v
    raise ValidationError(field, "use octal (e.g. 0755) or symbolic (e.g. u+x,g-w)")


def package(v: str, field: str = "package") -> str:
    v = str(v).strip()
    if not PKG_RE.match(v):
        raise ValidationError(field, "invalid Debian package name")
    return v


def unit(v: str, field: str = "unit") -> str:
    v = str(v).strip()
    if "." not in v:
        v += ".service"
    if not UNIT_RE.match(v) or v.startswith("-"):
        raise ValidationError(field, "invalid systemd unit name")
    return v


def iface(v: str, field: str = "interface") -> str:
    v = str(v).strip()
    if not IFACE_RE.match(v) or v.startswith("-"):
        raise ValidationError(field, "invalid interface name")
    return v


def conn_name(v: str, field: str = "connection") -> str:
    v = str(v)
    if not CONN_RE.match(v) or v.startswith("-"):
        raise ValidationError(field, "invalid connection name")
    return v


def cidr(v: str, field: str = "address") -> str:
    v = str(v).strip()
    if "/" not in v:
        raise ValidationError(field, "use CIDR notation, e.g. 192.168.1.10/24")
    try:
        return str(ipaddress.ip_interface(v))
    except ValueError:
        raise ValidationError(field, "use CIDR notation, e.g. 192.168.1.10/24")


def ip(v: str, field: str = "ip") -> str:
    try:
        return str(ipaddress.ip_address(str(v).strip()))
    except ValueError:
        raise ValidationError(field, "invalid IP address")


def ip_or_net(v: str, field: str = "address") -> str:
    v = str(v).strip()
    if v.lower() in ("any", ""):
        return "any"
    try:
        return str(ipaddress.ip_network(v, strict=False))
    except ValueError:
        raise ValidationError(field, "invalid IP or network")


def port_spec(v: str, field: str = "port") -> str:
    v = str(v).strip()
    if v == "":
        return ""
    m = re.fullmatch(r"(\d{1,5})(?::(\d{1,5}))?", v)
    if not m or not all(0 < int(x) < 65536 for x in m.groups() if x):
        raise ValidationError(field, "port 1-65535 or range 1000:2000")
    return v


def choice(v, options, field: str):
    if v not in options:
        raise ValidationError(field, f"must be one of: {', '.join(map(str, options))}")
    return v


def safe_text(v: str, field: str, max_len: int = 1000) -> str:
    v = str(v)
    if len(v) > max_len or not SAFE_TEXT_RE.match(v):
        raise ValidationError(field, f"single line, max {max_len} characters")
    return v


def mapper(v: str, field: str = "name") -> str:
    v = str(v).strip()
    if not MAPPER_RE.match(v) or v.startswith("-"):
        raise ValidationError(field, "letters, digits, '.', '_' or '-' only")
    return v


def block_device(v: str, field: str = "device") -> str:
    v = abs_path(v, field)
    if not v.startswith("/dev/") or not re.fullmatch(r"/dev/[A-Za-z0-9/_.\-]+", v):
        raise ValidationError(field, "must be a /dev/ block device path")
    return v


def mountpoint(v: str, field: str = "mountpoint") -> str:
    v = abs_path(v, field)
    if v == "/" or v.split("/")[1] in ("proc", "sys", "dev", "boot", "etc", "usr", "bin", "sbin", "lib", "lib64", "run"):
        raise ValidationError(field, "refusing system mount point")
    return v
