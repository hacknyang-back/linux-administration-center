"""Internal-API archive operations (pyzipper / py7zr / tarfile / zipfile).

Used where running a CLI would leak a password into the process list
(7z -pSECRET, zip -P SECRET) or where the CLI cannot do AES (zip -e = ZipCrypto).
Third-party imports are lazy so the stdlib-only root helper can import lac.core.
"""
from __future__ import annotations

import hashlib
import os
import tarfile
import tempfile
import zipfile

FORMATS = {
    "zip": ".zip", "zip-aes": ".zip", "tar": ".tar", "tar.gz": ".tar.gz", "tar.bz2": ".tar.bz2",
    "tar.xz": ".tar.xz", "7z": ".7z", "7z-aes": ".7z",
}


def detect(path: str) -> str | None:
    p = path.lower()
    for ext, fmt in ((".tar.gz", "tar.gz"), (".tgz", "tar.gz"), (".tar.bz2", "tar.bz2"), (".tbz2", "tar.bz2"),
                     (".tar.xz", "tar.xz"), (".txz", "tar.xz"), (".tar", "tar"), (".zip", "zip"), (".7z", "7z")):
        if p.endswith(ext):
            return fmt
    return None


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk_files(base: str, names: list[str]) -> dict[str, str]:
    """relative path -> absolute path for all regular files under the selected names."""
    out = {}
    for n in names:
        p = os.path.join(base, n)
        if os.path.isfile(p) and not os.path.islink(p):
            out[n] = p
        elif os.path.isdir(p) and not os.path.islink(p):
            for root, dirs, files in os.walk(p):
                for f in files:
                    fp = os.path.join(root, f)
                    if os.path.isfile(fp) and not os.path.islink(fp):
                        out[os.path.relpath(fp, base)] = fp
    return out


# ----------------------------------------------------------------- create
def create_zip_aes(out: str, base: str, names: list[str], password: str, level: int) -> str:
    import pyzipper
    files = walk_files(base, names)
    comp = pyzipper.ZIP_DEFLATED if level > 0 else pyzipper.ZIP_STORED
    with pyzipper.AESZipFile(out, "w", compression=comp, compresslevel=level or None,
                             encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(password.encode())
        zf.setencryption(pyzipper.WZ_AES, nbits=256)
        for rel, ab in sorted(files.items()):
            zf.write(ab, rel)
    return f"wrote {len(files)} file(s) with WinZip AES-256 to {out}"


def create_7z(out: str, base: str, names: list[str], password: str | None, level: int) -> str:
    import py7zr
    filters = [{"id": py7zr.FILTER_LZMA2, "preset": max(0, min(9, level))}]
    if password:
        filters.append({"id": py7zr.FILTER_CRYPTO_AES256_SHA256})
    with py7zr.SevenZipFile(out, "w", password=password or None, filters=filters,
                            header_encryption=bool(password)) as z:
        for n in names:
            z.writeall(os.path.join(base, n), n) if os.path.isdir(os.path.join(base, n)) else z.write(os.path.join(base, n), n)
    return f"wrote {out} ({'AES-256 + encrypted headers' if password else 'LZMA2'})"


# ----------------------------------------------------------------- inspect
def list_members(path: str, password: str | None = None) -> list[dict]:
    fmt = detect(path)
    res = []
    if fmt == "zip":
        import pyzipper
        with pyzipper.AESZipFile(path) as zf:
            for i in zf.infolist():
                res.append({"name": i.filename, "size": i.file_size, "compressed": i.compress_size,
                            "dir": i.is_dir(), "encrypted": bool(i.flag_bits & 0x1),
                            "method": zip_method(i)})
    elif fmt and fmt.startswith("tar"):
        with tarfile.open(path) as tf:
            for m in tf.getmembers():
                res.append({"name": m.name, "size": m.size, "dir": m.isdir(), "encrypted": False,
                            "method": "symlink" if m.issym() else ""})
    elif fmt == "7z":
        import py7zr
        with py7zr.SevenZipFile(path, password=password or None) as z:
            for i in z.list():
                res.append({"name": i.filename, "size": i.uncompressed, "dir": i.is_directory,
                            "encrypted": z.password_protected if hasattr(z, "password_protected") else False})
    return res


def zip_method(info) -> str:
    if info.compress_type == 99:
        return "AES"
    if info.flag_bits & 0x1:
        return "ZipCrypto"
    return {0: "Stored", 8: "Deflate", 12: "BZip2", 14: "LZMA"}.get(info.compress_type, str(info.compress_type))


def is_encrypted(path: str) -> bool:
    fmt = detect(path)
    if fmt == "zip":
        with zipfile.ZipFile(path) as zf:
            return any(i.flag_bits & 0x1 for i in zf.infolist())
    if fmt == "7z":
        import py7zr
        try:
            with py7zr.SevenZipFile(path) as z:
                return z.needs_password()
        except py7zr.exceptions.PasswordRequired:
            return True      # header encryption: even the file list needs the password
    return False


def zip_aes_report(path: str) -> tuple[bool, str]:
    """True only if EVERY file entry uses WinZip AES (compression method 99, AE-x extra field 0x9901)."""
    lines, ok = [], True
    with zipfile.ZipFile(path) as zf:
        for i in zf.infolist():
            if i.is_dir():
                continue
            aes = i.compress_type == 99 and b"\x01\x99" in i.extra
            ok &= aes
            strength = ""
            idx = i.extra.find(b"\x01\x99")
            if aes and idx >= 0 and len(i.extra) >= idx + 9:
                strength = {1: "AES-128", 2: "AES-192", 3: "AES-256"}.get(i.extra[idx + 8], "?")
            lines.append(f"{i.filename}: method={zip_method(i)} {strength}")
    return ok, "\n".join(lines)


def safe_member_names(path: str, password: str | None = None) -> tuple[bool, str]:
    bad = []
    try:
        for m in list_members(path, password):
            n = m["name"]
            if n.startswith("/") or ".." in n.replace("\\", "/").split("/"):
                bad.append(n)
    except Exception as e:  # noqa: BLE001
        if detect(path) == "7z" and password:
            return False, "wrong password or corrupted archive"
        return False, f"cannot read archive: {e}"
    if bad:
        return False, "unsafe member paths: " + ", ".join(bad[:10])
    return True, "all member paths are relative"


# ----------------------------------------------------------------- extract
def extract_api(path: str, dest: str, password: str | None) -> str:
    fmt = detect(path)
    if fmt == "zip":
        import pyzipper
        with pyzipper.AESZipFile(path) as zf:
            if password:
                zf.setpassword(password.encode())
            zf.extractall(dest)
            n = len(zf.namelist())
    elif fmt == "7z":
        import py7zr
        try:
            with py7zr.SevenZipFile(path, password=password or None) as z:
                n = len(z.getnames())
                z.extractall(dest)
        except py7zr.exceptions.PasswordRequired:
            raise ValueError("password required")
        except (TypeError, KeyError, ValueError, OSError, EOFError) as e:
            # py7zr reports a wrong password with header encryption as a garbled header (e.g. TypeError)
            raise ValueError(f"wrong password or corrupted archive ({type(e).__name__})")
    else:
        raise ValueError("unsupported format for API extraction")
    return f"extracted {n} entr{'y' if n == 1 else 'ies'} to {dest}"


def roundtrip_check(archive: str, base: str, names: list[str], password: str | None) -> tuple[bool, str]:
    """Extract to a private temp dir and compare SHA-256 of every file with the originals."""
    originals = walk_files(base, names)
    with tempfile.TemporaryDirectory(prefix="lac-verify-") as tmp:
        fmt = detect(archive)
        try:
            if fmt in ("zip", "7z"):
                extract_api(archive, tmp, password)
            else:
                with tarfile.open(archive) as tf:
                    tf.extractall(tmp, filter="data") if hasattr(tarfile, "data_filter") else tf.extractall(tmp)
        except Exception as e:  # noqa: BLE001
            return False, f"test extraction failed: {e}"
        lines, ok = [], True
        for rel, ab in sorted(originals.items()):
            ext = os.path.join(tmp, rel)
            if not os.path.isfile(ext):
                ok = False
                lines.append(f"MISSING  {rel}")
                continue
            a, b = sha256_file(ab), sha256_file(ext)
            ok &= a == b
            lines.append(f"{'OK      ' if a == b else 'DIFFERS '} {a[:16]}…  {rel}")
        return ok, f"{len(originals)} file(s) compared by SHA-256\n" + "\n".join(lines[:200])
