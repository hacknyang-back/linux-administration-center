#!/usr/bin/env python3
"""Real change + verification on a registered remote test node, through the LAC HTTP API (as the GUI calls it).

usage: .venv/bin/python scripts/verify_remote.py SERVER_NAME

- Uses the LAC SSH key and the host keys the admin already trusted for SERVER_NAME in the real inventory; the run
  itself happens in a throwaway data dir (own admin, own audit DB), so the real LAC data is not touched.
- Changes only lac-test-* objects on the node (users, groups, /tmp/lac-test-remote, lac-test-sleep.service, the
  'hello' package) and removes them at the end, also on failure. Nothing else on the node is changed.
- Fixture steps that LAC has no action for (installing the harmless test unit, the no-sudo account's authorized_keys,
  a sleep process to signal, cleanup of the test dir) run over the same SSH connection and are printed as FIXTURE.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import (AUDITED, FX, NAME, REAL, RESULTS, S, add_server, c, do, fixture, srv, summary,  # noqa: F401,E402
                            tmp)


def main():
    t = add_server(NAME, srv["user"])
    r = c.post(f"/api/servers/{t}/test").json()
    print(f"connection test: {r['data']['status']} become={r['data']['become']} ansible={r['data']['ansible']}")
    assert r["data"]["status"] == "ok" and r["data"]["become"] == "yes"
    D = "/tmp/lac-test-remote"

    print("\n== users & groups")
    do(t, "group.create", {"group": "lac-test-g1"}, "success")
    do(t, "group.create", {"group": "lac-test-g1"}, "invalid", label="(exists → validation)")
    do(t, "group.modify", {"group": "lac-test-g1", "gid": 45101}, "success", label="gid 45101")
    do(t, "group.modify", {"group": "lac-test-g1", "gid": 45101}, "no_change", label="(again)")
    do(t, "group.create", {"group": "lac-test-g2"}, "success")
    do(t, "user.create", {"username": "lac-test-u1", "groups": ["lac-test-g1"], "comment": "LAC remote test"}, "success")
    do(t, "user.modify", {"username": "lac-test-u1", "shell": "/bin/sh", "comment": "LAC remote test 2"}, "success", label="shell+comment")
    do(t, "user.modify", {"username": "lac-test-u1", "shell": "/bin/sh"}, "no_change", label="(again)")
    # an account created without a password is already locked ('!'): Ansible reports no change, passwd -S (sudo -n) shows L
    do(t, "user.lock", {"username": "lac-test-u1"}, "no_change", label="passwd -S via sudo -n")
    do(t, "group.add_member", {"group": "lac-test-g2", "username": "lac-test-u1"}, "success")
    do(t, "group.add_member", {"group": "lac-test-g2", "username": "lac-test-u1"}, "no_change", label="(again → precheck)")
    do(t, "group.remove_member", {"group": "lac-test-g2", "username": "lac-test-u1"}, "success")
    do(t, "group.modify", {"group": "lac-test-g2", "new_name": "lac-test-g3"}, "success", label="rename → g3")

    print("\n== files & permissions")
    do(t, "file.mkdir", {"path": D}, "success")
    do(t, "file.chmod", {"path": D, "mode": "0750"}, "success")
    do(t, "file.chmod", {"path": D, "mode": "0750"}, "no_change", label="(again → Ansible changed=false)")
    do(t, "file.chgrp", {"path": D, "group": "lac-test-g3"}, "success", label="(not a member → --become)")
    do(t, "file.chown", {"path": D, "owner": "lac-test-u1"}, "success")
    do(t, "file.chown", {"path": D, "owner": "lac-test-u1", "recursive": True}, "invalid", confirm=True, label="(recursive → refused)")

    print("\n== services (harmless unit lac-test-sleep.service)")
    fixture(["sh", "-c", "printf '[Unit]\\nDescription=LAC test service (harmless: sleeps as nobody)\\n[Service]\\nUser=nobody\\n"
                         "ExecStart=/bin/sleep infinity\\n[Install]\\nWantedBy=multi-user.target\\n' "
                         "> /etc/systemd/system/lac-test-sleep.service && systemctl daemon-reload"])
    u = {"unit": "lac-test-sleep.service"}
    do(t, "service.start", u, "success")
    do(t, "service.start", u, "no_change", label="(again)")
    do(t, "service.restart", u, "success")
    do(t, "service.enable", u, "success")
    do(t, "service.disable", u, "success")
    do(t, "service.stop", u, "success")

    print("\n== packages")
    do(t, "package.install", {"packages": ["hello"]}, "success", label="hello")
    do(t, "package.install", {"packages": ["hello"]}, "no_change", label="(again)")
    do(t, "package.remove", {"packages": ["hello"]}, "success", confirm=True, label="hello")
    do(t, "package.install", {"packages": ["lac-test-no-such-package"]}, "failed", label="(Ansible FAILED)")

    print("\n== scheduler (crontab of the SSH account and of lac-test-u1)")
    me = srv["user"]
    before = FX.run(["crontab", "-l"]).stdout
    do(t, "cron.add", {"user": me, "schedule": "17 3 * * *", "command": "/bin/true lac-test-cron", "comment": "lac-test"}, "success")
    do(t, "cron.add", {"user": "lac-test-u1", "schedule": "*/30 * * * *", "command": "/bin/true lac-test-cron-u1"}, "success",
       label="(other user → --become)")
    cron = c.get("/api/cron", params={"user": me}, headers={"X-LAC-Target": str(t)}).json()
    lines = cron["raw"].splitlines()
    i = next(n for n, ln in enumerate(lines, 1) if "lac-test-cron" in ln)
    import hashlib
    hsh = lambda ln: hashlib.sha256(ln.encode()).hexdigest()[:12]  # noqa: E731
    do(t, "cron.toggle", {"user": me, "line": i, "line_hash": hsh(lines[i - 1])}, "success", label="(disable)")
    lines = c.get("/api/cron", params={"user": me}, headers={"X-LAC-Target": str(t)}).json()["raw"].splitlines()
    do(t, "cron.update", {"user": me, "line": i, "line_hash": hsh(lines[i - 1]), "schedule": "18 3 * * *",
                          "command": "/bin/true lac-test-cron"}, "success")
    lines = c.get("/api/cron", params={"user": me}, headers={"X-LAC-Target": str(t)}).json()["raw"].splitlines()
    do(t, "cron.delete", {"user": me, "line": i, "line_hash": hsh(lines[i - 1])}, "success", confirm=True)
    lines = c.get("/api/cron", params={"user": me}, headers={"X-LAC-Target": str(t)}).json()["raw"].splitlines()
    if lines and lines[-1] == "# lac-test":
        do(t, "cron.delete", {"user": me, "line": len(lines), "line_hash": hsh(lines[-1])}, "success", confirm=True, label="(comment)")
    u1 = c.get("/api/cron", params={"user": "lac-test-u1"}, headers={"X-LAC-Target": str(t)}).json()
    print(f"   crontab of lac-test-u1 read via {u1.get('status')}: {u1['raw'].strip()}")
    ul = u1["raw"].splitlines()
    if ul:
        do(t, "cron.delete", {"user": "lac-test-u1", "line": len(ul), "line_hash": hsh(ul[-1])}, "success", confirm=True,
           label="(other user)")
    after = FX.run(["crontab", "-l"]).stdout
    print(f"   crontab of {me} restored exactly: {after == before}")
    RESULTS.append(after == before)
    do(t, "cron.add", {"user": "nosuchuser-lac", "schedule": "* * * * *", "command": "/bin/true"}, "invalid", label="(no such user)")

    print("\n== storage (64 MiB loop image only; real disks are never targeted)")
    img = "/tmp/lac-test-remote-disk.img"
    do(t, "storage.image_create", {"path": img, "size_mb": 64}, "success")
    r = do(t, "storage.loop_attach", {"image": img}, "success")
    loop = FX.run(["losetup", "-j", img]).stdout.split(":")[0].strip()
    print(f"   loop device on {NAME}: {loop}")
    do(t, "storage.format", {"device": loop, "fstype": "ext4", "label": "lactest"}, "success", confirm_text=loop)
    do(t, "storage.mount", {"device": loop, "mountpoint": "/mnt/lac-test-remote"}, "success")
    do(t, "storage.format", {"device": loop, "fstype": "ext4"}, "failed", confirm_text=loop, label="(mounted → deny)")
    do(t, "storage.umount", {"mountpoint": "/mnt/lac-test-remote"}, "success", confirm=True)
    do(t, "storage.loop_detach", {"device": loop}, "success")
    root_disk = FX.run(["sh", "-c", "lsblk -no PKNAME $(findmnt -no SOURCE /) | head -1"]).stdout.strip()
    if root_disk:
        do(t, "storage.format", {"device": f"/dev/{root_disk}", "fstype": "ext4"}, "failed", confirm_text=f"/dev/{root_disk}",
           label="(OS disk → deny)")

    print("\n== firewall with ON-TARGET auto-rollback (systemd-run timer on the node; UFW test ports 9996-9999 only)")
    ufw = lambda: FX.run(["sudo", "-n", "--", "ufw", "show", "added"]).stdout  # noqa: E731
    timers = lambda: FX.run(["systemctl", "list-timers", "--all", "--no-pager"]).stdout  # noqa: E731
    rule = {"rule": "allow", "direction": "in", "proto": "tcp", "port": "9999"}
    r = do(t, "firewall.rule_add", rule, "success", label="9999 → keep")
    rb = r["data"]["rollback"]
    print(f"   armed on target: unit {rb['unit']} in {rb['seconds']}s; timer listed: {rb['unit'] in timers()}")
    k = c.post(f"/api/rollbacks/{rb['id']}/confirm").json()
    print(f"   keep → {k['command'][:120]} ok={k['ok']}")
    time.sleep(rb["seconds"] + 5)
    kept = "9999" in ufw() and rb["unit"] not in timers()
    print(f"   after the deadline: rule still there and timer gone = {kept}")
    RESULTS.extend([k["ok"], kept])
    r = do(t, "firewall.rule_add", dict(rule, port="9998"), "success", label="9998 → revert now")
    v = c.post(f"/api/rollbacks/{r['data']['rollback']['id']}/revert").json()
    time.sleep(3)
    gone = "9998" not in ufw()
    print(f"   revert now → {v['command'][:120]} ok={v['ok']}; rule removed on target = {gone}")
    RESULTS.extend([v["ok"], gone])
    r = do(t, "firewall.rule_add", dict(rule, port="9997"), "success", label="9997 → let it expire")
    time.sleep(r["data"]["rollback"]["seconds"] + 6)
    expired = "9997" not in ufw()
    print(f"   no answer: the node's timer removed the rule by itself = {expired}")
    RESULTS.append(expired)
    r = do(t, "firewall.nft_rule_add", {"proto": "tcp", "port": "9996", "verdict": "accept"}, "success", label="nft → keep")
    RESULTS.append(c.post(f"/api/rollbacks/{r['data']['rollback']['id']}/confirm").json()["ok"])
    do(t, "firewall.nft_table_delete", {}, "success")

    print("\n== management cut + self-recovery: enable UFW (default deny incoming, no SSH rule), do NOT confirm")
    fresh = lambda: FX.local.run(FX.ssh_argv()[:1] + ["-o", "ControlPath=none", "-o", "ConnectTimeout=5"] + FX.ssh_argv()[1:]  # noqa: E731
                                 + ["true"], timeout=20).returncode
    # the verification itself may not get through any more (that is the point): success or failed, but armed either way
    r = do(t, "firewall.enable", {}, ("success", "failed"), confirm=True, label="(cuts new SSH)")
    armed = bool(r.get("data", {}).get("rollback"))
    print(f"   rollback armed on the node although the manager lost it: {armed}")
    RESULTS.append(armed)
    if not armed:
        return
    ck = (r.get("checks") or [{}])[0]
    print(f"   verification over SSH right after the change: rc={ck.get('returncode')} {ck.get('output', '').strip()[-160:]!r}")
    left = r["data"]["rollback"]["deadline"] - time.time()
    during = fresh() if left > 8 else None
    print(f"   new SSH connection during the window ({left:.0f}s before the node's deadline): rc={during} "
          f"({'not measured: window already over' if during is None else 'blocked' if during else 'still open'})")
    time.sleep(r["data"]["rollback"]["seconds"] + 8)
    after = fresh()
    status = FX.run(["sudo", "-n", "--", "ufw", "status"]).stdout.strip()
    print(f"   after the deadline: new SSH rc={after}, {status} (restored by the node's own timer)")
    RESULTS.extend([during is None or during != 0, after == 0, "inactive" in status])

    print("\n== network with ON-TARGET auto-rollback (dummy profile lac-test-dummy0 only; ens32/default route untouched)")
    addr = lambda: FX.run(["ip", "-4", "-o", "addr", "show", "dev", "lac-test-d0"]).stdout  # noqa: E731
    do(t, "network.add", {"name": "lac-test-dummy0", "type": "dummy", "ifname": "lac-test-d0", "method": "manual",
                          "addresses": ["10.255.99.1/24"]}, "success")
    r = do(t, "network.up", {"connection": "lac-test-dummy0"}, "success", confirm=True, label="→ keep")
    RESULTS.append(c.post(f"/api/rollbacks/{r['data']['rollback']['id']}/confirm").json()["ok"])
    r = do(t, "network.modify", {"connection": "lac-test-dummy0", "addresses": ["10.255.99.2/24"]}, "success",
           confirm=True, label="→ let it expire")
    print(f"   restore planned on target: {r['planned'][0]['display'][-200:]}")
    time.sleep(r["data"]["rollback"]["seconds"] + 10)
    back = "10.255.99.1/24" in addr() and "10.255.99.2/24" not in addr()
    print(f"   after the deadline the node restored 10.255.99.1/24 by itself = {back}  ({addr().split('inet ')[-1][:30].strip()})")
    RESULTS.append(back)
    do(t, "network.delete", {"connection": "lac-test-dummy0"}, "success", confirm=True)
    r = do(t, "network.down", {"connection": "lac-test-dummy0"}, "invalid", label="(gone → validation)")
    dflt = FX.run(["ip", "route", "show", "default"]).stdout.strip()
    print(f"   default route on the node unchanged: {dflt}")
    RESULTS.append("ens32" in dflt)

    print("\n== processes")
    pid = FX.run(["sh", "-c", "nohup sleep 600 >/dev/null 2>&1 & echo $!"]).stdout.strip()
    print(f"   FIXTURE sleep 600 started on {NAME}, pid {pid}")
    do(t, "process.kill", {"pid": int(pid), "signal": "TERM"}, "success", confirm=True)

    print("\n== permission shortage (second inventory entry: same node, account without sudo)")
    fixture(["sh", "-c", "useradd -m -s /bin/bash lac-test-ns && install -d -m700 -o lac-test-ns -g lac-test-ns /home/lac-test-ns/.ssh"])
    ns = add_server(f"{NAME}-lac-test-ns", "lac-test-ns")
    r = c.post(f"/api/servers/{ns}/test").json()
    print(f"connection test (no key yet): {r['data']['status']}")
    RESULTS.append(r["data"]["status"] == "auth_failed")
    pub = open(f"{REAL.data_dir}/ssh/id_ed25519.pub").read().strip()
    fixture(["sh", "-c", 'printf "%s\\n" "$1" > /home/lac-test-ns/.ssh/authorized_keys && chown lac-test-ns: /home/lac-test-ns/.ssh/authorized_keys '
                         '&& chmod 600 /home/lac-test-ns/.ssh/authorized_keys', "sh", pub])
    r = c.post(f"/api/servers/{ns}/test").json()
    print(f"connection test (key added): {r['data']['status']} become={r['data']['become']}")
    RESULTS.append(r["data"]["status"] == "ok" and r["data"]["become"] == "no")
    do(ns, "service.restart", u, "permission_required", label="(no sudo)")
    do(ns, "group.create", {"group": "lac-test-g9"}, "permission_required", label="(no sudo)")

    print("\n== unreachable (closed port on the same node)")
    bad = c.post("/api/servers", json={"name": f"{NAME}-lac-test-closed", "host": srv["host"], "port": 2, "user": srv["user"],
                                       "role": "test"}).json()
    r = c.post(f"/api/servers/{bad['id']}/hostkey/scan")
    print(f"host key scan on closed port: HTTP {r.status_code} keys={len(r.json().get('keys', []))}")
    RESULTS.append(not r.json().get("keys"))
    r = c.post(f"/api/servers/{bad['id']}/test").json()
    print(f"connection test on closed port: {r['data']['status']}")
    RESULTS.append(r["data"]["status"] == "unreachable")


def cleanup():
    print("\n== cleanup (through LAC where an action exists)")
    t = next((s["id"] for s in c.get("/api/servers").json()["items"] if s["name"] == NAME), None)
    if t is None:
        return
    q = lambda p: c.get(p, headers={"X-LAC-Target": str(t)}).json()  # noqa: E731
    users = {x["name"] for x in q("/api/users")["users"]}
    fixture(["sh", "-c", "crontab -u lac-test-u1 -r 2>/dev/null; ufw --force disable >/dev/null; "
                         "for p in 9999 9998 9997; do ufw delete allow in proto tcp from any to any port $p >/dev/null 2>&1; done; "
                         "nft delete table inet lac_filter 2>/dev/null; "
                         "nmcli connection delete lac-test-dummy0 >/dev/null 2>&1; "
                         "for u in $(systemctl list-units --all --plain --no-legend 'lac-rollback-*' | cut -d' ' -f1); do systemctl stop $u; done; true"])
    if "lac-test-ns" in users:   # its SSH/Ansible ControlMaster sessions (ControlPersist) would block userdel
        fixture(["sh", "-c", "for i in 1 2 3 4 5 6; do pkill -KILL -u lac-test-ns || break; sleep 1; done; true"])
    for name in ("lac-test-u1", "lac-test-ns"):
        if name in users:
            do(t, "user.delete", {"username": name, "remove_home": True}, "success", confirm_text=name)
    groups = {x["name"] for x in q("/api/groups")["groups"]}
    groups = {x["name"] for x in q("/api/groups")["groups"]}    # userdel removed the users' own groups
    for g in ("lac-test-g1", "lac-test-g2", "lac-test-g3", "lac-test-ns", "lac-test-g9"):
        if g in groups:
            do(t, "group.delete", {"group": g}, "success", confirm=True)
    fixture(["sh", "-c", "systemctl stop lac-test-sleep.service; systemctl disable lac-test-sleep.service; "
                         "rm -f /etc/systemd/system/lac-test-sleep.service; systemctl daemon-reload; rm -rf /tmp/lac-test-remote; "
                         "dpkg -s hello >/dev/null 2>&1 && apt-get -y -qq purge hello; umount /mnt/lac-test-remote 2>/dev/null; "
                         "for l in $(losetup -j /tmp/lac-test-remote-disk.img | cut -d: -f1); do losetup -d $l; done; "
                         "rm -f /tmp/lac-test-remote-disk.img; rmdir /mnt/lac-test-remote 2>/dev/null; "
                         "crontab -u lac-test-u1 -r 2>/dev/null; true"])
    left = FX.run(["sh", "-c", "getent passwd | grep -c '^lac-test-'; getent group | grep -c '^lac-test-'; "
                               "ls /etc/systemd/system | grep -c lac-test; test -e /tmp/lac-test-remote && echo dir || echo nodir; "
                               "losetup -a | grep -c lac-test; crontab -l 2>/dev/null | grep -c lac-test"])
    print("   leftovers (users, groups, units, dir, loops, cron lines):", left.stdout.split())


try:
    main()
finally:
    cleanup()
    summary()
