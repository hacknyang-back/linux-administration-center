"""LAC-managed blocks in configuration files.

LAC only ever edits the text between `# BEGIN LAC <id>` and `# END LAC <id>`; everything else in the file (what the admin
wrote by hand) is kept. Locally the new file is written next to the original, checked with the program's own validator
(`%s` = the candidate file) and only then moved into place, keeping `<file>.lac-bak`. Remotely the same is done by
ansible.builtin.blockinfile (same markers, `validate`, `backup`), so both paths produce identical files.
"""
from __future__ import annotations

import os
import re
import shutil

from .registry import Step, T
from .remote import ansible_step, command_step


def markers(mid: str, c: str = "#") -> tuple[str, str]:
    return f"{c} BEGIN LAC {mid}", f"{c} END LAC {mid}"


def replace_block(text: str, mid: str, block: str | None, c: str = "#") -> str:
    """Return text with block `mid` replaced (appended if missing, removed if block is None)."""
    b, e = markers(mid, c)
    pat = re.compile(rf"^{re.escape(b)}\n.*?^{re.escape(e)}\n?", re.S | re.M)
    new = "" if block is None else f"{b}\n{block.rstrip()}\n{e}\n"
    if pat.search(text):
        return pat.sub(lambda _: new, text, count=1)
    if block is None:
        return text
    return text + ("" if not text or text.endswith("\n") else "\n") + new


def blocks(text: str, c: str = "#") -> dict[str, str]:
    """All LAC blocks in a file: {id: content}."""
    c = re.escape(c)
    return {m.group(1): m.group(2) for m in re.finditer(rf"^{c} BEGIN LAC (.+)\n(.*?)^{c} END LAC \1$", text, re.S | re.M)}


def apply_local(ex, path: str, mid: str, block: str | None, validate: list[str] | None = None, mode: int = 0o644, c: str = "#") -> str:
    """Write the block into `path` (validated candidate -> rename). Raises RuntimeError with the validator output."""
    old = open(path).read() if os.path.exists(path) else ""
    new = replace_block(old, mid, block, c)
    if new == old:
        return f"{path}: block '{mid}' already as requested (unchanged)"
    tmp = f"{path}.lac-new"
    with open(tmp, "w") as f:
        f.write(new)
    st = os.stat(path) if os.path.exists(path) else None
    os.chmod(tmp, st.st_mode & 0o7777 if st else mode)
    if st:
        os.chown(tmp, st.st_uid, st.st_gid)
    if validate:
        r = ex.run([a.replace("%s", tmp) for a in validate])
        if r.returncode != 0:
            os.unlink(tmp)
            raise RuntimeError(f"validation failed ({' '.join(validate)}), file not changed:\n{(r.stdout + r.stderr).strip()}")
    if st:
        shutil.copy2(path, f"{path}.lac-bak")
    os.replace(tmp, path)
    return f"{path}: block '{mid}' {'removed' if block is None else 'written'}" + (" (backup .lac-bak)" if st else " (new file)")


def root_api(fn):
    """Mark an internal API step the root helper may run: a file edit implemented in the root-owned core copy. No other API step."""
    fn.lac_managed = True
    return fn


def step(ctx, path: str, mid: str, block: str | None, validate: list[str] | None = None, c: str = "#") -> Step:
    """Local: internal API step (runs as root in the helper). Remote: use remote_step()."""
    return Step(api=root_api(lambda: apply_local(ctx.executor, path, mid, block, validate, c=c)),
                api_label=f"{'remove' if block is None else 'write'} LAC block '{mid}' in {path}"
                          + (f", validated with {' '.join(validate)}" if validate else ""))


def remote_step(ctx, path: str, mid: str, block: str | None, validate: list[str] | None = None, c: str = "#", backup: bool = True,
                mode: str | None = None) -> Step:
    args = {"path": path, "marker": c + " {mark} LAC " + mid, "backup": backup}
    if mode:
        args["mode"] = mode
    if block is None:
        args["state"] = "absent"
    else:
        args.update(block=block.rstrip(), create=True)
    if validate:
        args["validate"] = " ".join(validate)
    return ansible_step(ctx, "ansible.builtin.blockinfile", args, become=True)


def remote_staged(ctx, path: str, mid: str, block: str | None, validate: list[str], c: str = "#") -> list[Step]:
    """Remote write for validators confined by AppArmor to their config directory (dhcpd: /etc/dhcp/**), which cannot read
    blockinfile's temp file: copy to <path>.lac-new next to the original, edit that, validate it there, then move it into
    place (backup <path>.lac-bak). A failed validation stops the plan before the original is touched."""
    staged = f"{path}.lac-new"
    args = {"path": staged, "marker": c + " {mark} LAC " + mid}
    args.update({"state": "absent"} if block is None else {"block": block.rstrip(), "create": True})
    return [command_step(ctx, ["cp", "-p", "--", path, f"{path}.lac-bak"], become=True),
            command_step(ctx, ["cp", "-p", "--", path, staged], become=True),
            ansible_step(ctx, "ansible.builtin.blockinfile", args, become=True),
            command_step(ctx, [a.replace("%s", staged) for a in validate], become=True),
            command_step(ctx, ["mv", "-f", "--", staged, path], become=True)]


def cli_note(path: str, mid: str) -> dict:
    b, e = markers(mid)
    return T(f"Edit {path}: the lines between '{b}' and '{e}'", f"{path} 편집: '{b}' 와 '{e}' 사이의 줄")
