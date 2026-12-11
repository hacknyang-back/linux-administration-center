import pytest

from lac.core import validators as V
from lac.core.actions import dns as D


def test_parsers():
    z = D.parse_zones('zone "a.lan" {\n\ttype primary;\n\tfile "/etc/bind/db.a";\n};\nzone "." IN {\n\ttype hint;\n\tfile "/usr/share/dns/root.hints";\n};\n')
    assert z[0] == {"zone": "a.lan", "type": "primary", "file": "/etc/bind/db.a"} and z[1]["type"] == "hint"
    d = D.parse_dump("zone a.lan/IN: loaded serial 3\na.lan.\t300\tIN SOA\tns.a.lan. h.a.lan. 3 1 1 1 1\nwww.a.lan.\t300\tIN A\t10.0.0.1\nOK\n")
    assert [r["type"] for r in d] == ["SOA", "A"] and d[1]["value"] == "10.0.0.1"
    q = D.parse_dig(";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 1\n;; flags: qr aa\n")
    assert q == {"status": "NXDOMAIN", "answer": []}


def test_rdata_validation():
    assert D.rdata("A", "10.0.0.1") == "10.0.0.1" and D.rdata("TXT", "hi there") == '"hi there"' and D.rdata("MX", "10 mail") == "10 mail"
    for t, v in (("A", "999.1.1.1"), ("AAAA", "1.2.3.4"), ("TXT", 'a"b'), ("CNAME", "a b"), ("MX", "mail")):
        with pytest.raises(V.ValidationError):
            D.rdata(t, v)


class Ex:
    def __init__(self, rc):
        self.rc = rc

    def run(self, argv):
        return type("R", (), {"returncode": self.rc, "stdout": "", "stderr": "bad dotted quad"})()


def test_serial_bump_validated(tmp_path):
    f = tmp_path / "db"
    f.write_text("@ IN SOA ns. root. (\n\t\t7 ; Serial\n\t\t1 1 1 1 )\n")
    with pytest.raises(RuntimeError):
        D.bump_local(Ex(1), str(f), 7, "a.lan")
    assert "7 ; Serial" in f.read_text()
    D.bump_local(Ex(0), str(f), 7, "a.lan")
    assert "8 ; Serial" in f.read_text()


def test_timesync_parsers():
    from lac.core.actions import timesync as TS
    s = TS.parse_sources("^,*,ntp.ubuntu.com,2,6,377,35,-0.000123,-0.000150,0.012\n^,?,10.0.0.9,0,6,0,-,0,0,0\n")
    assert s[0]["state_text"] == "selected" and s[0]["reach"] == 255 and s[1]["reach"] == 0
    tr = TS.parse_tracking("B97DBE3A,185.125.190.58,3,1.1,-0.000012,0.000003,0.0001,19.8,0.001,0.02,0.27,0.01,1024.5,Normal")
    assert tr["stratum"] == 3 and tr["leap"] == "Normal"
    assert TS.parse_kv("NTP=yes\n  Server: 1.2.3.4 (x)\n")["Server"] == "1.2.3.4 (x)"


def test_dhcp_parsers():
    from lac.core.actions import dhcp as DH
    c = ("# x\nsubnet 10.199.0.0 netmask 255.255.255.0 {\n  range 10.199.0.100 10.199.0.150;\n  option routers 10.199.0.1;\n}\n"
         "host cl { hardware ethernet AA:bb:cc:dd:ee:ff; fixed-address 10.199.0.50; }\n")
    p = DH.parse_conf(c)
    assert p["subnets"][0]["subnet"] == "10.199.0.0/24" and p["subnets"][0]["range"] == ["10.199.0.100", "10.199.0.150"]
    assert p["hosts"] == [{"name": "cl", "mac": "aa:bb:cc:dd:ee:ff", "ip": "10.199.0.50"}]
    lz = DH.parse_leases("lease 10.0.0.5 {\n binding state free;\n}\nlease 10.0.0.5 {\n binding state active;\n hardware ethernet 02:AA:00:00:00:01;\n}\n")
    assert lz == [{"ip": "10.0.0.5", "starts": None, "ends": None, "state": "active", "mac": "02:aa:00:00:00:01", "hostname": None}]
    assert DH.parse_interfaces('INTERFACESv4=""\n# BEGIN LAC dhcp interfaces\nINTERFACESv4="a b"\n') == ["a", "b"]


def test_nginx_dump_and_undo():
    from lac.core.actions import web as W
    from lac.core.executor import LocalExecutor
    from lac.core.registry import Step
    from lac.core.runner import run_undo
    d = ("# configuration file /etc/nginx/sites-enabled/a:\nserver {\n listen 81;\n server_name a.lan;\n location / { proxy_pass http://10.0.0.5:8080; }\n}\n"
         "# configuration file /etc/nginx/sites-enabled/b:\nserver { listen 82; root /srv/b; }\n")
    s = W.parse_servers(d)
    assert s[0]["proxy_pass"] == ["http://10.0.0.5:8080"] and s[0]["root"] is None and s[1]["root"] == "/srv/b" and s[1]["listen"] == ["82"]
    r = run_undo([Step(["false"]), Step(["true"])], LocalExecutor(None))
    assert [x.display for x in r] == ["[undo] false", "[undo] true"]      # every undo step runs, even after a failure


def test_topology_db_greeting():
    from lac.core.queries import topology as QT

    class Ex:
        def __init__(self, out):
            self.out = out

        def run(self, argv, timeout=None):
            return type("R", (), {"stdout": self.out, "stderr": "", "returncode": 0, "display": " ".join(argv)})()
    ok = QT.app_probe(Ex("n 11.8.10-MariaDB-ubu2204-log  x"), "DB", "h", 3306)
    deny = QT.app_probe(Ex("j  Host '10.0.0.9' is not allowed to connect to this MariaDB server"), "DB", "h", 3306)
    assert ok == {**ok, "state": "ok", "detail": "greeting: 11.8.10-MariaDB-ubu2204-log"}
    assert deny["state"] == "fail" and deny["detail"] == "Host '10.0.0.9' is not allowed to connect to this MariaDB server"


def test_remote_archive_rules():
    import pytest
    from lac.core import validators as V
    from lac.core.actions import archive as AR
    AR._remote_fmt({"format": "tar.xz", "password": None})
    for bad in ({"format": "7z", "password": None}, {"format": "zip", "password": "x"}, {"format": "zip-aes", "password": "x"}):
        with pytest.raises(V.ValidationError):
            AR._remote_fmt(bad)

    class Ex:
        remote = True

        def run(self, argv, timeout=None):
            assert argv[:2] == ["python3", "-c"] and argv[2] == AR.LIST_PY and argv[3] == "/x/a.zip"   # path only as argv
            return type("R", (), {"returncode": 0, "stdout": '[{"name": "../e", "size": 1, "dir": false, "encrypted": true, "method": ""}]', "stderr": ""})()
    assert AR.members(Ex(), "/x/a.zip")[0]["name"] == "../e"
    with pytest.raises(V.ValidationError):
        AR.members(Ex(), "/x/a.7z")


def test_sftp_jail_block_and_chroot():
    import pytest
    from lac.core import managed, validators as V
    from lac.core.actions import sshd as S
    a = {"group": "sftpusers", "chroot": S._chroot("/srv/sftp/%u/", None)}
    assert a["chroot"] == "/srv/sftp/%u" and S.block(a).splitlines()[:3] == ["Match Group sftpusers", "    ChrootDirectory /srv/sftp/%u", "    ForceCommand internal-sftp"]
    for bad in ("srv/x", "/", "/srv/../etc", "/srv/%x", "/srv/a b"):
        with pytest.raises(V.ValidationError):
            S._chroot(bad, None)
    text = managed.replace_block("Port 22\nSubsystem sftp /usr/lib/openssh/sftp-server\n", "sftp-sftpusers", S.block(a))
    assert text.index("Match Group") > text.index("Subsystem")          # Match block lands after every global setting


def test_mariadb_password_channel(tmp_path):
    import os
    from types import SimpleNamespace
    from lac.core.actions import mariadb as M
    from lac.core import remote as RM
    assert M._user_sql({"user": "app", "host": "10.0.0.%", "password": "a'b\\c"}).endswith("IDENTIFIED BY 'a\\'b\\\\c';\n")
    inv = SimpleNamespace(ansible_bin="ansible", inventory_file="/x/inv", ansible_cfg="/x/cfg")
    ctx = SimpleNamespace(executor=SimpleNamespace(inv=inv, target="DB-01", address="u@h:22"), state_dir=str(tmp_path))
    a = {"user": "app", "host": "localhost", "password": "S3cret-Pw"}
    steps = M._user_remote(a, ctx)
    assert all("S3cret-Pw" not in " ".join(st.argv or []) for st in steps)           # never in argv / Ansible args
    steps[0].api()
    f = tmp_path / a["_secret_name"]
    assert oct(os.stat(f).st_mode & 0o777) == "0o600" and "S3cret-Pw" in f.read_text()
    assert RM.secret_file(ctx, a, "", "mariadb")[2].endswith(a["_secret_name"])     # undo cleans the same file
    steps[-1].api()
    assert not f.exists()


def test_tomcat_plans_and_checks():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import tomcat as TC
    ex = SimpleNamespace(exists=lambda p: p in {TC.WEBAPPS, f"{TC.WEBAPPS}/ROOT"})
    ctx = SimpleNamespace(executor=ex)
    assert TC._deploy_plan({"war": "/srv/a.war", "app": "shop"}, ctx)[0].argv[-1] == f"{TC.WEBAPPS}/shop.war"
    with pytest.raises(V.ValidationError):
        TC._undeploy_plan({"app": "ROOT"}, ctx)                 # unpacked folder without a .war is left alone
    with pytest.raises(V.ValidationError):
        TC._app("../etc", ctx)
    ok, gone = TC.http_code("shop", True).expect, TC.http_code("shop", False).expect
    r = lambda code: SimpleNamespace(stdout=code, returncode=0)
    assert ok(r("200")) and ok(r("302")) and not ok(r("404")) and not ok(r("000")) and gone(r("404")) and not gone(r("200"))
    assert TC.url("ROOT") == "http://127.0.0.1:8080/" and TC.url("shop").endswith("/shop/")


def test_apache_vhosts_and_checks():
    from types import SimpleNamespace
    from lac.core.actions import apache as AP
    out = ("*:8083                 localhost (/etc/apache2/sites-enabled/lac-x.conf:2)\n*:80                   is a NameVirtualHost\n"
           "         default server 127.0.1.1 (/etc/apache2/sites-enabled/000-default.conf:1)\n"
           "         port 80 namevhost 127.0.1.1 (/etc/apache2/sites-enabled/000-default.conf:1)\n"
           "         port 80 namevhost shop.example (/etc/apache2/sites-enabled/shop.conf:1)\n                 alias www.shop.example\n")
    v = AP.parse_vhosts(out)
    assert [(x["addr"], x["name"]) for x in v] == [("*:8083", "localhost"), ("*:80", "127.0.1.1"), ("*:80", "shop.example")]
    assert v[2]["aliases"] == ["www.shop.example"]
    a = {"name": "x", "port": 8083, "server_names": ["_"], "mode": "proxy", "root": "", "upstream": "http://10.0.0.5:8080/app"}
    conf = AP.site_conf(a, listen=True)
    assert conf.startswith("Listen 8083\n") and "ProxyPass / http://10.0.0.5:8080/app/" in conf and "ServerName" not in conf
    assert AP.is_lac("# BEGIN LAC site\n" + conf) and not AP.is_lac(conf)
    listen, code = AP.answers(a)
    r = lambda s: SimpleNamespace(stdout=s, returncode=0)
    assert code.expect(r("HTTP/1.1 200 OK\nServer: SimpleHTTP")) and not code.expect(r("HTTP/1.1 503 Service Unavailable"))
    assert listen.privileged and listen.expect(r('LISTEN 0 511 *:8083 *:* users:(("apache2",pid=1,fd=4))'))


def test_sshd_setting_guards():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import sshd as SD
    conf = "Include /etc/ssh/sshd_config.d/*.conf\nPasswordAuthentication yes\n"
    def ctx(remote=True, user="guru", conf=conf, earlier=None):
        files = {SD.CONF: conf, **({f"{SD.DROPIN_DIR}/05-x.conf": earlier} if earlier else {})}
        def read_text(p):
            if p not in files:
                raise OSError(p)
            return files[p]
        ex = SimpleNamespace(remote=remote, user=user, read_text=read_text,
                             list_dir=lambda d: [{"name": "05-x.conf"}] if earlier else [])
        return SimpleNamespace(executor=ex, app_user="guru")
    lv = lambda a, c: [g.level for g in SD._set_guards(a, c)]
    assert lv({"key": "PubkeyAuthentication", "value": "no"}, ctx()) == ["deny"]                   # LAC logs in with a key
    assert lv({"key": "PermitRootLogin", "value": "no"}, ctx(user="root")) == ["deny"]
    assert lv({"key": "PermitRootLogin", "value": "no"}, ctx()) == ["confirm"]
    assert lv({"key": "PasswordAuthentication", "value": "no"}, ctx(conf="PasswordAuthentication yes\n")) == ["deny"]   # no Include
    assert lv({"key": "X11Forwarding", "value": "no"}, ctx(earlier="X11Forwarding yes\n")) == ["warn", "confirm"]
    for bad in ({"key": "MaxAuthTries", "value": "0"}, {"key": "PasswordAuthentication", "value": "maybe"}):
        with pytest.raises(V.ValidationError):
            SD._set_guards(bad, ctx())


def test_mdadm_conf_line():
    from types import SimpleNamespace
    from lac.core.actions import lvm_raid as LR
    files = {"/sys/block/md90/md/metadata_version": "1.2\n",
             LR.MDADM_CONF: "ARRAY /dev/md/old metadata=1.2 UUID=aa:bb:cc:dd\n"}
    ex = SimpleNamespace(list_dir=lambda d: [{"name": "md-uuid-11:22:33:44", "link_target": "../../md90"}, {"name": "ata-X", "link_target": "../../sda"}],
                         read_text=lambda p: files[p])
    assert LR.md_uuids(ex) == {"/dev/md90": "11:22:33:44"}
    assert LR.array_line(ex, "/dev/md90") == "ARRAY /dev/md90 metadata=1.2 UUID=11:22:33:44"
    assert LR.conf_uuids(ex) == {"aa:bb:cc:dd"}


def test_helper_accepts_only_managed_api_steps():
    from types import SimpleNamespace
    from lac.core import managed
    from lac.core.registry import Step
    ok = managed.step(SimpleNamespace(executor=None), "/tmp/x", "id", "line")
    assert getattr(ok.api, "lac_managed", False)
    assert not getattr(Step(api=lambda: "x").api, "lac_managed", False)
    src = open("lac/helper/lac_helper.py").read()
    assert 'getattr(s.api, "lac_managed", False)' in src


def test_nginx_tls_site_conf():
    from lac.core.actions import web as W
    a = {"name": "x", "port": 8443, "server_names": ["a.example"], "mode": "static", "root": "/srv/x", "upstream": "", "tls": "self-signed"}
    conf = W.site_conf(a)
    assert "listen 8443 ssl;" in conf and "ssl_certificate /etc/ssl/lac/nginx-x.crt;" in conf and "ssl_certificate_key /etc/ssl/lac/nginx-x.key;" in conf
    assert "ssl" not in W.site_conf({**a, "tls": "off"})
    assert W._cn({"server_names": ["_"]}) == "localhost"


def test_raid_replace_plan_order():
    from lac.core.actions import lvm_raid as LR
    st = LR._replace_plan({"array": "/dev/md9", "device": "/dev/loop1", "with": "/dev/loop3"}, None)
    assert [s.argv[3] for s in st] == ["--add-spare", "--replace"] and st[1].argv[-2:] == ["--with", "/dev/loop3"]


def test_fstab_entries_and_line():
    from types import SimpleNamespace
    from lac.core.actions import storage as ST
    text = ("UUID=aa / ext4 errors=remount-ro 0 1\n# comment\n/swapfile none swap sw 0 0\n"
            "# BEGIN LAC mount-mnt-x\nUUID=bb  /mnt/x  ext4  defaults,nofail  0  2\n# END LAC mount-mnt-x\n")
    e = ST.fstab_entries(SimpleNamespace(read_text=lambda p: text))
    assert [(x["target"], x["lac"]) for x in e] == [("/", False), ("none", False), ("/mnt/x", True)]
    assert ST.fstab_line({"mountpoint": "/mnt/x", "readonly": True}, "bb", "ext4") == "UUID=bb  /mnt/x  ext4  ro,defaults,nofail  0  2"


def test_shadow_aging_and_chage_argv():
    from lac.core.actions import users as U
    assert U.shadow_aging("u:!:20000:1:90:14:30:22095:") == {"min_days": "1", "max_days": "90", "warn_days": "14", "inactive_days": "30", "expire": "2030-06-30"}
    assert U._chage_argv({"username": "u", "max_days": 90, "expire": "-1", "min_days": None}) == ["chage", "-M", "90", "-E", "-1", "--", "u"]


def test_at_time_and_jobs():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import scheduler as SC
    for ok in ("now + 5 minutes", "14:30", "14:30 2027-01-31", "noon", "tomorrow", "now  +  1  hour"):
        SC._at_time(ok, None)
    for bad in ("in a while", "now; rm -rf /", "25:00 tomorrow x"):
        with pytest.raises(V.ValidationError):
            SC._at_time(bad, None)
    out = {("atq",): "3\tThu Dec 10 13:13:00 2026 a guru\n",
           ("at", "-c", "3"): "#!/bin/sh\numask 22\ncd /home/guru || {\n}\ntouch /tmp/x\n\n"}
    ex = SimpleNamespace(run=lambda argv: SimpleNamespace(stdout=out[tuple(argv)]))
    assert SC.at_jobs(ex) == [{"id": "3", "when": "Thu Dec 10 13:13:00 2026", "queue": "a", "user": "guru", "command": "touch /tmp/x"}]


def test_hosts_entries_and_hostname():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import network as N
    text = "127.0.0.1 localhost\n127.0.1.1\tdb-01  # me\n# BEGIN LAC host-was-01\n10.0.0.2\twas-01 was-01.lab\n# END LAC host-was-01\n"
    ex = SimpleNamespace(read_text=lambda p: text)
    assert N.hosts_entries(ex) == [{"ip": "127.0.0.1", "names": ["localhost"], "lac": False},
                                   {"ip": "127.0.1.1", "names": ["db-01"], "lac": False},
                                   {"ip": "10.0.0.2", "names": ["was-01", "was-01.lab"], "lac": True}]
    for bad in ("bad_name", "-x", "a" * 64, "x;y"):
        with pytest.raises(V.ValidationError):
            N._hostname(bad, None)
    assert N._hostname_plan({"hostname": "web-01.lab"}, None)[1].argv[3].endswith("127.0.1.1\\tweb-01.lab web-01/")
    assert N._fam("10.0.0.1") == "ahostsv4" and N._fam("fd00::1") == "ahostsv6"


def test_logs_parsers():
    from types import SimpleNamespace
    from lac.core.actions import logs as LG
    assert LG.usage_bytes("Archived and active journals take up 32.0M in the file system.") == 32 * 1024 ** 2
    assert LG.usage_bytes("nothing") is None
    files = {"/etc/logrotate.d/rsyslog": "/var/log/syslog\n/var/log/mail.log\n{\n rotate 4\n}\n",
             "/etc/logrotate.d/lac-x": "/var/log/a.log /var/log/b/*.log {  # two\n rotate 2\n}\n"}
    run = {("ls", "-1", "/etc/logrotate.d"): "rsyslog\nlac-x\n",
           ("systemd-analyze", "cat-config", "systemd/journald.conf"): "[Journal]\n#Storage=auto\n# /etc/systemd/journald.conf.d/10-lac.conf\nStorage=volatile\n"}
    ex = SimpleNamespace(read_text=lambda p: files[p], run=lambda argv: SimpleNamespace(stdout=run[tuple(argv)]))
    assert LG.logrotate_configs(ex) == [{"name": "lac-x", "paths": ["/var/log/a.log", "/var/log/b/*.log"], "lac": True},
                                        {"name": "rsyslog", "paths": ["/var/log/syslog", "/var/log/mail.log"], "lac": False}]
    assert LG.effective_storage(ex) == "volatile"


def test_network_routes_validation():
    import pytest
    from lac.core import validators as V
    from lac.core.actions import network as N
    assert N._routes(["10.50.1.7/16 10.99.9.254", "10.60.1.0/24  10.99.9.253 200", "172.16.0.0/12"], None) == \
        ["10.50.0.0/16 10.99.9.254", "10.60.1.0/24 10.99.9.253 200", "172.16.0.0/12"]
    for bad in (["0.0.0.0/0 10.0.0.1"], ["10.0.0.0/8 nope"], ["x/8"], ["10.0.0.0/8 10.0.0.1 1 extra"], ["10.0.0.0/8 10.0.0.1 99999"]):
        with pytest.raises(V.ValidationError):
            N._routes(bad, None)
    assert N.split_routes("10.50.0.0/16 10.99.9.254, 10.60.1.0/24 10.99.9.253 200") == ["10.50.0.0/16 10.99.9.254", "10.60.1.0/24 10.99.9.253 200"]
    assert N.split_routes("") == []


def test_packages_held_and_owner():
    from types import SimpleNamespace
    from lac.core.queries import ops as QO
    out = {"dpkg-query": "a\t1\t10\tii \tamd64\toptional\tutils\tA\nb\t2\t20\thi \tamd64\toptional\tutils\tB\nc\t3\t0\trc \tamd64\toptional\tutils\tC\n",
           "dpkg": "hello: /usr/bin/hello\ndiversion by x from: /usr/bin/y\n"}
    ex = SimpleNamespace(run=lambda argv: SimpleNamespace(stdout=out[argv[0]], stderr=""))
    rows = QO.installed_packages(ex)
    assert [(r["name"], r["held"]) for r in rows] == [("a", False), ("b", True)]      # rc (removed) is not listed, held one is
    assert QO.package_owner(ex, "/usr/bin/hello")["owners"] == ["hello"]
    out["dpkg"] = "base-files, coreutils: /usr/bin\n"
    assert QO.package_owner(ex, "/usr/bin")["owners"] == ["base-files", "coreutils"]


def test_process_cgroup_unit():
    from lac.core.queries import ops as QO
    assert QO.unit_of_cgroup("0::/system.slice/ssh.service\n") == "ssh.service"
    assert QO.unit_of_cgroup("0::/user.slice/user-1000.slice/user@1000.service/app.slice/vte-spawn-x.scope\n") == "vte-spawn-x.scope"
    assert QO.unit_of_cgroup("0::/\n") is None


def test_timer_units_and_show_parse():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import timers as TM
    svc, tmr = TM._units({"name": "bk", "user": "guru", "command": "/usr/bin/date +%F", "on_calendar": "daily"})
    assert "ExecStart=/usr/bin/date +%%F\n" in svc and "User=guru\n" in svc and "Type=oneshot" in svc
    assert "OnCalendar=daily\nPersistent=true" in tmr and "WantedBy=timers.target" in tmr
    for bad in ("Bad", "-x", "a" * 41, "a_b"):
        with pytest.raises(V.ValidationError):
            TM._tname(bad, None)
    out = "Id=a.timer\nTriggers=a.service\n\nId=b.timer\nTriggers=b.service\n"
    ex = SimpleNamespace(run=lambda argv: SimpleNamespace(stdout=out))
    assert [r["Id"] for r in TM._show(ex, ["a.timer", "b.timer"], ["Id", "Triggers"])] == ["a.timer", "b.timer"]


def test_lvm_snapshot_validators():
    from types import SimpleNamespace
    import pytest
    from lac.core import validators as V
    from lac.core.actions import lvm_raid as LR
    st = {"lvs": [{"vg_name": "vg", "lv_name": "data", "lv_attr": "owi-aos---", "origin": ""},
                  {"vg_name": "vg", "lv_name": "snap", "lv_attr": "swi-a-s---", "origin": "data"}]}
    orig = LR._lvm
    LR._lvm = lambda ctx: st
    try:
        assert LR._snap_origin("vg/data", None) == "vg/data" and LR._snap_lv("vg/snap", None) == "vg/snap"
        with pytest.raises(V.ValidationError):
            LR._snap_origin("vg/snap", None)
        with pytest.raises(V.ValidationError):
            LR._snap_lv("vg/data", None)
    finally:
        LR._lvm = orig


def test_tree_check_flags_leftover():
    from types import SimpleNamespace
    from lac.core.actions import files as F
    c = F._tree_check({"path": "/x"}, ["!", "-user", "u"], "owner")
    assert c.argv[:4] == ["find", "/x", "!", "-type"] and c.argv[-2:] == ["-print", "-quit"]
    assert c.expect(SimpleNamespace(returncode=0, stdout="")) and not c.expect(SimpleNamespace(returncode=0, stdout="/x/b\n"))
    assert not c.expect(SimpleNamespace(returncode=1, stdout=""))


def test_incremental_backup_levels(tmp_path):
    import json
    from types import SimpleNamespace
    from lac.core.actions import backup as B
    from lac.core.executor import LocalExecutor
    ctx = SimpleNamespace(executor=LocalExecutor("/nonexistent"))
    a = {"dest_dir": str(tmp_path), "label": "x", "new_chain": False, "incremental": True}
    assert B._inc(dict(a), ctx) == {"snar": f"{tmp_path}/x.snar", "level": 0, "reset": False}
    (tmp_path / "x.snar").write_text("s")
    assert B._inc(dict(a), ctx)["reset"] is True                      # snar without a manifest → start over
    (tmp_path / "x-20261210-010101.tar.gz.lac.json").write_text(json.dumps({"incremental": True, "level": 2}))
    (tmp_path / "x-20261209-010101.tar.gz.lac.json").write_text(json.dumps({"incremental": True, "level": 5}))
    assert B._inc(dict(a), ctx)["level"] == 3                         # the latest manifest by name decides
    assert B._inc(dict(a, new_chain=True), ctx) == {"snar": f"{tmp_path}/x.snar", "level": 0, "reset": True}


def test_rsync_argv_and_dest_rules():
    import pytest
    from types import SimpleNamespace
    from lac.core import validators as V
    from lac.core.actions import backup as B
    a = {"source": "/srv/x", "dest": "/backup/x", "delete": True}
    assert B._rsync(a, True) == ["rsync", "-a", "--itemize-changes", "--delete", "--dry-run", "--", "/srv/x/", "/backup/x/"]
    ex = SimpleNamespace(is_dir=lambda p: True, access=lambda p, m: True)
    for bad in ("/", "/etc", "/home"):
        with pytest.raises(V.ValidationError):
            B._sync_dest(bad, SimpleNamespace(executor=ex, app_user="u"))


def test_format_and_partition_refuse_system_disk():
    import pytest
    from types import SimpleNamespace
    from lac.core import validators as V
    from lac.core.actions import partition as P, storage as S
    devs = [{"name": "sda", "path": "/dev/sda", "type": "disk", "pttype": "gpt", "children": [
                {"name": "sda1", "path": "/dev/sda1", "type": "part", "pkname": "sda"},
                {"name": "sda2", "path": "/dev/sda2", "type": "part", "mountpoint": "/", "fstype": "ext4", "pkname": "sda"}]},
            {"name": "loop9", "path": "/dev/loop9", "type": "loop"}]
    orig = S.lsblk, P.lsblk
    S.lsblk = P.lsblk = lambda ex: devs
    try:
        ctx = SimpleNamespace(executor=None)
        assert [g.level for g in S._format_guards({"device": "/dev/sda1"}, ctx)] == ["deny"]
        assert [g.level for g in S._format_guards({"device": "/dev/loop9"}, ctx)] == ["retype"]
        for fn, v in ((P._disk(True), "/dev/sda"), (P._disk(False), "/dev/sda"), (P._partition, "/dev/sda1")):
            with pytest.raises(V.ValidationError):
                fn(v, ctx)
        assert P._disk(True)("/dev/loop9", ctx) == "/dev/loop9"
    finally:
        S.lsblk, P.lsblk = orig


def test_swap_active_parse():
    from types import SimpleNamespace
    from lac.core.actions import swap as S
    out = "/swapfile file 4087345152 536576 -2\n/var/tmp/my\\x20swap file 67104768 0 -3\n/dev/loop9 partition 67104768 0 -4\n"
    ex = SimpleNamespace(run=lambda argv: SimpleNamespace(stdout=out, returncode=0))
    a = S.active(ex)
    assert [x["name"] for x in a] == ["/swapfile", "/var/tmp/my swap", "/dev/loop9"] and a[0]["size"] == 4087345152 and a[2]["prio"] == -4
    assert "-o" not in S.SHOW          # swapon -o is --options, not columns


def test_sshkey_parse_and_validate():
    import base64
    import pytest
    from lac.core import validators as V
    from lac.core.actions import sshkeys as K
    blob = base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"k" * 32).decode()
    line = f"ssh-ed25519 {blob} me@host"
    assert K._key("  " + line + "\n", None) == line
    text = f'from="10.0.0.1" ssh-ed25519 {blob} hand\n# BEGIN LAC key-x\n{line}\n# END LAC key-x\n'
    ks = K.parse(text)
    assert [(k["comment"], k["lac"], bool(k["options"])) for k in ks] == [("hand", False, True), ("me@host", True, False)]
    for bad in ("ssh-ed25519 !!!", f"ssh-rsa {blob}", f'command="x" {line}', "hello"):
        with pytest.raises(V.ValidationError):
            K._key(bad, None)


def test_last_parse_empty_tty_and_states():
    from lac.core.actions import logins as L
    text = ("guru     pts/1        10.0.0.5  2026-12-10T16:26:40+09:00   still logged in\n"
            "lac-x                  0.0.0.0   2026-12-10T12:52:33+09:00 - 2026-12-10T12:52:40+09:00  (00:00)\n"
            "guru     tty2         0.0.0.0   2026-12-09T11:19:43+09:00 - crash                     (01:07)\n"
            "reboot   system boot  0.0.0.0   2026-12-09T12:27:00+09:00   still running\n\nwtmp begins 2026-09-16T12:30:42+09:00\n")
    d = L.parse(text)
    assert d["since"] == "2026-09-16T12:30:42+09:00"
    assert [(r["user"], r["tty"], r["host"], r["state"], r["kind"]) for r in d["rows"]] == [
        ("guru", "pts/1", "10.0.0.5", "active", "login"), ("lac-x", "", "0.0.0.0", "", "login"),
        ("guru", "tty2", "0.0.0.0", "crash", "login"), ("reboot", "system boot", "0.0.0.0", "still running", "boot")]
    assert d["rows"][1]["end"] == "2026-12-10T12:52:40+09:00" and d["rows"][2]["duration"] == "01:07"


def test_sysctl_boot_order_and_lac_flag():
    from types import SimpleNamespace
    from lac.core.actions import sysconf as S
    files = {"/usr/lib/sysctl.d": ["50-a.conf", "99-protect.conf"], "/run/sysctl.d": [], "/etc/sysctl.d": ["10-x.conf", "50-a.conf", "99-sysctl.conf", "99-zz-lac.conf"]}
    text = {"/etc/sysctl.d/10-x.conf": "net.ipv4.ip_forward=0\n", "/etc/sysctl.d/50-a.conf": "# c\n-vm/swappiness = 10\n",
            "/usr/lib/sysctl.d/99-protect.conf": "fs.protected_regular = 2\n", "/etc/sysctl.d/99-sysctl.conf": "",
            S.LAC_FILE: "# BEGIN LAC sysctl-net.ipv4.ip_forward\nnet.ipv4.ip_forward = 1\n# END LAC sysctl-net.ipv4.ip_forward\n"}

    def read(p):
        if p not in text:
            raise OSError(p)
        return text[p]
    ex = SimpleNamespace(list_dir=lambda d: files[d], read_text=read)
    assert S.conf_files(ex) == ["/etc/sysctl.d/10-x.conf", "/etc/sysctl.d/50-a.conf", "/usr/lib/sysctl.d/99-protect.conf",
                                "/etc/sysctl.d/99-sysctl.conf", S.LAC_FILE]     # /etc masks /usr/lib 50-a.conf; LAC sorts last
    got = [(c["key"], c["value"], c["lac"]) for c in S.settings(ex)]
    assert got == [("net.ipv4.ip_forward", "0", False), ("vm.swappiness", "10", False), ("fs.protected_regular", "2", False),
                   ("net.ipv4.ip_forward", "1", True)]


def test_apt_sources_parse():
    from lac.core.queries import aptsrc as A
    rows = A.parse_list("/etc/apt/sources.list", "# deb cdrom:[Ubuntu 22.04.5 LTS _Jammy_ - Release amd64 (2024)]/ jammy main restricted\n"
                        "deb [arch=amd64 signed-by=/k.gpg] http://x/ubuntu jammy main universe # note\n## comment\n")
    assert [(r["uris"][0], r["suites"], r["components"], r["enabled"]) for r in rows] == [
        ("cdrom:[Ubuntu 22.04.5 LTS _Jammy_ - Release amd64 (2024)]/", ["jammy"], ["main", "restricted"], False),
        ("http://x/ubuntu", ["jammy"], ["main", "universe"], True)]
    assert rows[1]["signed_by"] == "/k.gpg" and rows[1]["arch"] == "amd64"
    d = A.parse_sources("/x.sources", "Types: deb\nURIs: http://a\nSuites: s1 s2\nComponents: main\nSigned-By:\n -----BEGIN PGP\n .\n\nTypes: deb\nURIs: http://b\nSuites: s\nEnabled: no\n")
    assert [(r["uris"], r["suites"], r["enabled"], r["signed_by"]) for r in d] == [(["http://a"], ["s1", "s2"], True, "(inline key)"), (["http://b"], ["s"], False, None)]


def test_sshkey_guard_unreadable_vs_helper():
    from types import SimpleNamespace as N
    from lac.core.actions import sshkeys as K
    orig = K.files
    K.files = lambda ctx, u: (N(pw_dir="/home/x", pw_uid=1, pw_gid=1), "/home/x/.ssh", "/home/x/.ssh/authorized_keys")
    try:
        ex = N(run=lambda argv, **k: N(returncode=1, stdout="", stderr="Permission denied"))
        a = {"user": "x", "fingerprint": "SHA256:" + "A" * 43}
        assert [g.level for g in K._remove_guards(a, N(executor=ex, in_helper=False))] == ["confirm"]   # app user: unknown, helper decides
        assert [g.level for g in K._remove_guards(a, N(executor=ex, in_helper=True))] == ["deny"]       # root: really not there
    finally:
        K.files = orig


def test_services_status_dedupes_aliases():
    from types import SimpleNamespace as N
    from lac.core.queries import system as QS
    blk = "Id={0}\nActiveState=active\nSubState=running\nUnitFileState=enabled\nLoadState=loaded\nDescription=x\n\n"
    ex = N(run=lambda argv, **k: N(returncode=0, stdout=blk.format("ssh.service") * 2 + blk.format("mariadb.service") * 2, stderr=""))
    assert [s["unit"] for s in QS.services_status(ex, ["ssh.service", "sshd.service", "mariadb.service", "mysql.service"])] == ["ssh.service", "mariadb.service"]
