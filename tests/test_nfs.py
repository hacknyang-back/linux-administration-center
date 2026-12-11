import os

from lac.core import managed as M
from lac.core.actions import nfs as N


def test_managed_block_roundtrip(tmp_path):
    t = M.replace_block("/srv/old *(ro)\n", "nfs /a", "/a h(rw)")
    t2 = M.replace_block(t, "nfs /a", "/a h(ro)")
    assert t2.count("BEGIN LAC nfs /a") == 1 and "/a h(ro)" in t2 and t2.startswith("/srv/old *(ro)\n")
    assert M.blocks(t2) == {"nfs /a": "/a h(ro)\n"}
    assert M.replace_block(t2, "nfs /a", None) == "/srv/old *(ro)\n"


class Ex:
    def __init__(self, rc):
        self.rc = rc

    def run(self, argv):
        return type("R", (), {"returncode": self.rc, "stdout": "", "stderr": "bad line"})()


def test_apply_local_validates_before_replacing(tmp_path):
    f = tmp_path / "x.conf"
    f.write_text("keep\n")
    try:
        M.apply_local(Ex(1), str(f), "b", "new", validate=["check", "%s"])
        assert False
    except RuntimeError as e:
        assert "bad line" in str(e)
    assert f.read_text() == "keep\n" and not os.path.exists(f"{f}.lac-new")
    M.apply_local(Ex(0), str(f), "b", "new", validate=["check", "%s"])
    assert "new" in f.read_text() and (tmp_path / "x.conf.lac-bak").read_text() == "keep\n"


def test_exports_parsing():
    a = {"path": "/srv/s", "clients": ["10.0.0.0/8", "h"], "access": "rw", "sync": True, "squash": "root_squash"}
    assert N.line(a) == "/srv/s 10.0.0.0/8(rw,sync,root_squash,no_subtree_check) h(rw,sync,root_squash,no_subtree_check)"
    v = N.parse_exportfs("/srv/s    \t10.0.0.0/8(sync,rw,root_squash)\n/srv/a-very-long-name\n\t\t*(ro)\n")
    assert [(e["path"], e["client"]) for e in v] == [("/srv/s", "10.0.0.0/8"), ("/srv/a-very-long-name", "*")]
    assert N.parse_exports_file("# c\n/srv/x h(ro) # t\n") == [{"path": "/srv/x", "clients": ["h(ro)"]}]
    for bad in ("a b", "x;y", "$(id)"):
        assert not N.CLIENT_RE.fullmatch(bad)


def test_samba_parsers_and_block():
    from lac.core.actions import samba as S
    tp = S.parse_testparm("# Global parameters\n[global]\n\tserver role = standalone server\n[x]\n\tpath = /srv/x\n\tread only = No\n")
    assert tp == {"global": {"server role": "standalone server"}, "x": {"path": "/srv/x", "read only": "No"}}
    assert S.parse_pdbedit("bob:1001:\nann:1002:Ann\n") == ["bob", "ann"]
    st = S.parse_smbstatus_shares("\nService pid Machine Connected\n-----\nx 12 10.0.0.5 Wed\n")
    assert st == [{"share": "x", "pid": "12", "machine": "10.0.0.5"}]
    b = S.block({"name": "x", "path": "/srv/x", "writable": False, "browseable": True, "guest": False, "valid_users": ["@g"], "comment": ""})
    assert "read only = yes" in b and "valid users = @g" in b
    for bad in ("global", "a b", "x]", ""):
        try:
            S._share(bad, None)
            assert False, bad
        except Exception as e:
            assert "ValidationError" in type(e).__name__
