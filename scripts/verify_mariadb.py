#!/usr/bin/env python3
"""MariaDB databases / accounts / grants on a registered test node through the LAC HTTP API, checked with real logins.

usage: .venv/bin/python scripts/verify_mariadb.py SERVER_NAME

The password travels as a 0600 file (never in argv / Ansible args / audit): checked by searching every step display, the
audit log, and for leftover secret files on the node and the manager. Logins use --defaults-extra-file=/dev/stdin so the
test's own passwords stay off the command line too. Includes a password with ' and \\ (SQL escaping), grants enforced by
the server, and the WAS→DB case: an account for the manager's IP turns the topology's "host not allowed" into a greeting.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from remote_harness import FX, NAME, RESULTS, add_server, c, do, fixture, srv, summary, tmp  # noqa: E402
from lac.core.queries import topology as QT  # noqa: E402
from lac.core.executor import LocalExecutor  # noqa: E402

DB, U, P1, P2 = "lac_test_app", "lac_test_app", "Lac-Db-Pass-1", "Lac'Db\\Pass-2"
T = None


def check(label, ok, extra=""):
    print(f"{'OK  ' if ok else 'FAIL'} {label}  {extra}")
    RESULTS.append(bool(ok))


def root_sql(q):
    return FX.run(["sudo", "-n", "mariadb", "-N", "-B", "-e", q])


def login(pw, q, host="localhost"):
    return FX.run(["mariadb", "--defaults-extra-file=/dev/stdin", "-u", U, "-h", host, "-N", "-B", "-e", q], stdin=f"[client]\npassword={pw}\n")


def panel():
    return c.get("/api/infra/mariadb", headers={"X-LAC-Target": str(T)}).json()


def main():
    global T
    T = add_server(NAME, srv["user"])
    mgr_ip = LocalExecutor(None).run(["ip", "-4", "-o", "route", "get", srv["host"]]).stdout.split(" src ")[1].split()[0]

    print("\n== A. made with the CLI → shown")
    root_sql("CREATE DATABASE lac_test_cli; CREATE USER 'lac_test_cli'@'localhost'; GRANT SELECT ON lac_test_cli.* TO 'lac_test_cli'@'localhost'")
    p = panel()
    check("CLI database, account and grant listed", "lac_test_cli" in p.get("databases", []) and {"user": "lac_test_cli", "host": "localhost"} in p.get("users", [])
          and any(g["db"] == "lac_test_cli" and g["level"] == "read" for g in p.get("grants", [])), str(p.get("grants")))

    print("\n== B. guards")
    do(T, "db.mariadb_db_drop", {"database": "mysql"}, "failed", confirm_text="mysql", label="(system db → deny)")
    do(T, "db.mariadb_user_set", {"user": "root", "host": "localhost", "password": P1}, "failed", confirm=True, label="(root → deny)")
    do(T, "db.mariadb_db_create", {"database": "bad-name;"}, "invalid", label="(bad name)")
    do(T, "db.mariadb_grant", {"user": "nobody_lac", "host": "localhost", "database": DB, "privileges": "read"}, "invalid", label="(no such account)")

    print("\n== C. database + account (password via 0600 file)")
    do(T, "db.mariadb_db_create", {"database": DB}, "success")
    do(T, "db.mariadb_db_create", {"database": DB}, "failed", label="(exists)")
    r = do(T, "db.mariadb_user_set", {"user": U, "host": "localhost", "password": P1}, "success")
    shown = json.dumps(r)
    check("password not in any step / result", P1 not in shown, " | ".join(s["display"][:70] for s in r.get("steps", [])))
    check("login with the new password works", login(P1, "SELECT CURRENT_USER()").stdout.strip() == f"{U}@localhost")
    r = login(P1, f"SELECT 1 FROM {DB}.t")
    check("no grant yet: access to the database denied", r.returncode != 0 and "denied" in r.stderr, r.stderr.strip()[:90])

    print("\n== D. grant read/write → enforced by the server")
    root_sql(f"CREATE TABLE {DB}.t (x INT)")
    do(T, "db.mariadb_grant", {"user": U, "host": "localhost", "database": DB, "privileges": "readwrite"}, "success")
    check("INSERT + SELECT work", login(P1, f"INSERT INTO {DB}.t VALUES (7); SELECT x FROM {DB}.t").stdout.strip() == "7")
    r = login(P1, f"DROP TABLE {DB}.t")
    check("DROP refused (not granted)", r.returncode != 0 and "denied" in r.stderr, r.stderr.strip()[:90])
    check("panel: grant row readwrite", any(g["db"] == DB and g["user"] == U and g["level"] == "readwrite" for g in panel().get("grants", [])))

    print("\n== E. password change with ' and \\")
    do(T, "db.mariadb_user_set", {"user": U, "host": "localhost", "password": P2}, "success", confirm=True)
    check("old password refused, new one works", login(P1, "SELECT 1").returncode != 0 and login(P2, "SELECT CURRENT_USER()").stdout.strip() == f"{U}@localhost")

    print("\n== F. WAS → DB: account for the manager's IP")
    before = QT.app_probe(LocalExecutor(None), "DB", srv["host"], 3306)
    do(T, "db.mariadb_user_set", {"user": U, "host": mgr_ip, "password": P1}, "success")
    after = QT.app_probe(LocalExecutor(None), "DB", srv["host"], 3306)
    check(f"topology DB check from the manager: '{before['detail'][:45]}' → greeting", before["state"] == "fail" and after["state"] == "ok", after["detail"])
    do(T, "db.mariadb_user_drop", {"user": U, "host": mgr_ip}, "success", confirm=True)
    check("dropped again → 'not allowed' again", QT.app_probe(LocalExecutor(None), "DB", srv["host"], 3306)["state"] == "fail")

    print("\n== G. revoke, drop")
    do(T, "db.mariadb_revoke", {"user": U, "host": "localhost", "database": DB}, "success", confirm=True)
    r = login(P2, f"SELECT x FROM {DB}.t")
    check("after revoke: denied", r.returncode != 0 and "denied" in r.stderr)
    do(T, "db.mariadb_user_drop", {"user": U, "host": "localhost"}, "success", confirm=True)
    do(T, "db.mariadb_user_drop", {"user": U, "host": "localhost"}, "no_change", confirm=True, label="(again)")
    do(T, "db.mariadb_db_drop", {"database": DB}, "success", confirm_text=DB)

    print("\n== H. no secret left anywhere")
    audit = json.dumps(c.get("/api/audit", params={"limit": 500}).json())
    check("passwords not in the audit log", P1 not in audit and "Lac'Db" not in audit and "Pass-2" not in audit)
    left = FX.run(["sudo", "-n", "sh", "-c", "ls /root | grep -c lac-secret"]).stdout.strip()
    local = [f for f in os.listdir(os.path.join(tmp, "state")) if "secret" in f] if os.path.isdir(os.path.join(tmp, "state")) else []
    check("no secret file on the node or the manager", left == "0" and not local, f"node={left} manager={local}")


def cleanup():
    root_sql(f"DROP DATABASE IF EXISTS {DB}; DROP DATABASE IF EXISTS lac_test_cli; DROP USER IF EXISTS '{U}'@'localhost'; "
             f"DROP USER IF EXISTS 'lac_test_cli'@'localhost'")
    FX.run(["sudo", "-n", "sh", "-c", "rm -f /root/lac-secret-*; mariadb -N -e \"SELECT user, host FROM mysql.user WHERE user LIKE 'lac\\_test%'\""])
    r = root_sql("SELECT COUNT(*) FROM mysql.user WHERE user LIKE 'lac\\_test%'; SHOW DATABASES LIKE 'lac\\_test%'")
    print("   leftovers (accounts, dbs):", r.stdout.split(), "mariadb:", FX.run(["systemctl", "is-active", "mariadb"]).stdout.strip())


try:
    main()
finally:
    cleanup()
    summary()
