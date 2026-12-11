from lac.core.actions import infra as IN


def test_parsers():
    assert IN.parse_dpkg("nginx\tii \t1.18\nbind9\tun \t\n") == {"nginx": "1.18"}
    sh = IN.parse_show("Id=ssh.service\nActiveState=active\nMainPID=10\n\nId=nginx.service\nActiveState=failed\nMainPID=0\n")
    assert sh["ssh"]["ActiveState"] == "active" and sh["nginx"]["MainPID"] == "0"
    ss = IN.parse_ss('udp UNCONN 0 0 127.0.0.53%lo:53 0.0.0.0:* users:(("systemd-resolve",pid=601,fd=13))\n'
                     'tcp LISTEN 0 4096 [::]:22 [::]:* users:(("sshd",pid=10,fd=4))\n')
    assert ss[0]["procs"] == [{"name": "systemd-resolve", "pid": 601}] and ss[1]["addr"] == "::" and ss[1]["port"] == 22
    m = IN.parse_match("Port 22\nMatch Group sftp\n  ChrootDirectory /srv/x\n  ForceCommand internal-sftp\n")
    assert m == [{"criteria": "Group sftp", "settings": {"ChrootDirectory": "/srv/x", "ForceCommand": "internal-sftp"}}]
    e = IN.parse_sshd_T("port 22\nport 2222\npermitrootlogin prohibit-password\nsubsystem sftp internal-sftp\nciphers x\n")
    assert e["port"] == ["22", "2222"] and e["subsystem"] == "sftp internal-sftp" and "ciphers" not in e


class Ex:
    def __init__(self, tree):
        self.tree = tree

    def stat(self, p):
        if p not in self.tree:
            raise OSError(p)
        uid, mode = self.tree[p]
        return {"uid": uid, "owner": "root" if uid == 0 else "bob", "mode_octal": mode}


def test_chroot_rules():
    ok = Ex({"/": (0, "0755"), "/srv": (0, "0755"), "/srv/c": (0, "0755")})
    assert IN.chroot_problems(ok, "/srv/c") == []
    bad = Ex({"/": (0, "0755"), "/srv": (0, "0755"), "/srv/c": (1000, "0775")})
    probs = IN.chroot_problems(bad, "/srv/c")
    assert len(probs) == 2 and "must be root" in probs[0] and "writable" in probs[1]
