from types import SimpleNamespace as NS

from lac.core.actions import quota as Q

CSV = """User,BlockStatus,FileStatus,BlockUsed,BlockSoftLimit,BlockHardLimit,BlockGrace,FileUsed,FileSoftLimit,FileHardLimit,FileGrace
root,ok,ok,20,0,0,0,2,0,0,0
guru,soft,ok,1504,1000,2000,1797407524,2,10,20,0
"""


def test_report_state_and_read_order():
    rows = Q.parse_report(CSV)
    assert rows[1] == {"name": "guru", "block_status": "soft", "file_status": "ok", "block_used": 1504, "block_soft": 1000,
                       "block_hard": 2000, "block_grace": 1797407524, "file_used": 2, "file_soft": 10, "file_hard": 20, "file_grace": 0}
    assert Q.parse_report("garbage") == []
    st = "group quota on /q (/dev/l) is on\nuser quota on /q (/dev/l) is off\n"
    assert Q.parse_state(st) == {"group": True, "user": False}
    mounts = [{"target": "/", "quota_opts": []}, {"target": "/q", "quota_opts": ["usrquota"]}]
    steps = [NS(stdout=st), NS(stdout=CSV), NS(stdout=CSV.replace("User,", "Group,"))]      # remote argv is ssh …: order only
    got = Q.parse_read(steps, mounts)
    assert list(got) == ["/q"] and got["/q"]["state"]["group"] and got["/q"]["groups"][0]["name"] == "root"


def test_limits():
    assert Q.kib("100M") == 102400 and Q.kib("5") == 5 and Q.kib("1G") == 1048576
    assert Q._limit("x")("1m", None) == "1M"
    for bad in ("-1", "1.5M", "10X", "1M; rm"):
        try:
            Q._limit("x")(bad, None)
            raise AssertionError(bad)
        except Exception as e:
            assert "KiB" in str(e)
