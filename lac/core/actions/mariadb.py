"""MariaDB administration as root over the unix socket: databases, accounts ('user'@'host') and database-level grants.

Names are validated to plain identifiers, so they can be written into the SQL text safely. Passwords never appear on a
command line or in Ansible arguments: locally the SQL goes to `mariadb` on stdin (through the root helper); on a remote
target it travels as a 0600 file (remote.secret_file) that `mariadb` reads and that is removed afterwards.
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import command_step, same_argv, secret_file

SYSTEM_DBS = {"mysql", "information_schema", "performance_schema", "sys"}
SYSTEM_USERS = {"root", "mariadb.sys", "mysql", "debian-sys-maint"}
PRIVS = {"all": "ALL PRIVILEGES", "read": "SELECT", "readwrite": "SELECT, INSERT, UPDATE, DELETE"}
DB_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
HOST_RE = re.compile(r"^(?:[A-Za-z0-9.%_:-]{1,255})(?:/[0-9.]{7,15})?$")


def _db(v, ctx):
    v = str(v).strip()
    if not DB_RE.match(v):
        raise V.ValidationError("database", "letters, digits and _ (max 64)")
    return v


def _user(v, ctx):
    v = str(v).strip()
    if not USER_RE.match(v):
        raise V.ValidationError("user", "letters, digits, '.', '_' and '-' (max 80)")
    return v


def _host(v, ctx):
    v = str(v).strip() or "localhost"
    if not HOST_RE.match(v):
        raise V.ValidationError("host", "localhost, an IP, a pattern like 192.168.111.% or %, or IP/netmask")
    return v


def _password(v, ctx):
    if not v or len(v) > 128 or "\x00" in v or "\n" in v:
        raise V.ValidationError("password", "1–128 characters, one line")
    return v


def acct(a) -> str:
    return f"'{a['user']}'@'{a['host']}'"


def sql(q: str) -> Step:
    return Step(["mariadb", "-N", "-B", "-e", q])


def query_check(desc, q, ok) -> Check:
    return Check(desc, ["mariadb", "-N", "-B", "-e", q], lambda r: r.returncode == 0 and ok(r.stdout), privileged=True)


def user_exists(ctx, a) -> bool:
    r = ctx.executor.run((["sudo", "-n", "--"] if getattr(ctx.executor, "remote", False) else []) +
                         ["mariadb", "-N", "-B", "-e", f"SELECT COUNT(*) FROM mysql.user WHERE User='{a['user']}' AND Host='{a['host']}'"])
    return r.returncode == 0 and r.stdout.strip() == "1"


# ------------------------------------------------------------------ databases
register(Action(
    id="db.mariadb_db_create", area="services", title=T("Create database", "데이터베이스 생성"), risk="low",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("CREATE DATABASE name (utf8mb4).", "CREATE DATABASE 이름 (utf8mb4)."),
    params=[Param("database", required=True, validate=_db)],
    plan=lambda a, ctx: [sql(f"CREATE DATABASE `{a['database']}` CHARACTER SET utf8mb4")],
    remote=same_argv(lambda a, ctx: [sql(f"CREATE DATABASE `{a['database']}` CHARACTER SET utf8mb4")]),
    verify=lambda a, ctx: [query_check(T("SHOW DATABASES lists it", "SHOW DATABASES 에 표시"), f"SHOW DATABASES LIKE '{a['database']}'",
                                       lambda out: out.strip() == a["database"])],
    cli=lambda a: [f"sudo mariadb -e \"CREATE DATABASE {a['database']} CHARACTER SET utf8mb4\""],
))

register(Action(
    id="db.mariadb_db_drop", area="services", title=T("Drop database", "데이터베이스 삭제"), risk="critical",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("DROP DATABASE name — every table and row in it is deleted.", "DROP DATABASE 이름 — 안의 모든 테이블과 데이터가 삭제됩니다."),
    params=[Param("database", required=True, validate=_db)],
    guards=lambda a, ctx: [Guard("deny", T("System database; LAC does not drop it.", "시스템 데이터베이스는 삭제하지 않습니다."))]
    if a["database"] in SYSTEM_DBS else
    [Guard("retype", T(f"Every table and row in {a['database']} is deleted permanently.", f"{a['database']} 의 모든 테이블과 데이터가 영구 삭제됩니다."), retype=a["database"])],
    plan=lambda a, ctx: [sql(f"DROP DATABASE `{a['database']}`")],
    remote=same_argv(lambda a, ctx: [sql(f"DROP DATABASE `{a['database']}`")]),
    verify=lambda a, ctx: [query_check(T("No longer listed", "목록에서 사라짐"), f"SHOW DATABASES LIKE '{a['database']}'", lambda out: out.strip() == "")],
))


# ------------------------------------------------------------------ accounts
def _user_sql(a) -> str:
    pw = a["password"].replace("\\", "\\\\").replace("'", "\\'")
    return f"CREATE USER IF NOT EXISTS {acct(a)};\nALTER USER {acct(a)} IDENTIFIED BY '{pw}';\n"


def _user_remote(a, ctx):
    send, cleanup, path = secret_file(ctx, a, _user_sql(a), "mariadb")
    # fixed program, the file path only as $0: mariadb reads the SQL (with the password) from the file
    return send + [command_step(ctx, ["sh", "-c", 'mariadb < "$0"', path], become=True)] + cleanup


def _user_guards(a, ctx):
    if a["user"] in SYSTEM_USERS:
        return [Guard("deny", T(f"'{a['user']}' is a system account; LAC does not change it.", f"'{a['user']}' 는 시스템 계정이라 변경하지 않습니다."))]
    g = []
    if a["host"] == "%":
        g.append(Guard("warn", T("Host '%' allows this account from any address.", "호스트 '%' 는 모든 주소에서 이 계정을 허용합니다.")))
    if user_exists(ctx, a):
        g.append(Guard("confirm", T(f"{acct(a)} exists: its password is replaced.", f"{acct(a)} 가 이미 있어 비밀번호를 바꿉니다.")))
    return g


register(Action(
    id="db.mariadb_user_set", area="services", title=T("Create account / set password", "계정 생성 / 비밀번호 설정"), risk="medium",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("CREATE USER IF NOT EXISTS 'user'@'host'; ALTER USER … IDENTIFIED BY '…'. The host part says from where the "
              "account may connect (localhost = unix socket/local, 192.168.111.% = that subnet).",
              "CREATE USER IF NOT EXISTS '사용자'@'호스트'; ALTER USER … IDENTIFIED BY '…'. 호스트 부분은 어디서 접속할 수 있는지를 "
              "정합니다 (localhost = 로컬, 192.168.111.% = 그 서브넷)."),
    params=[Param("user", required=True, validate=_user), Param("host", default="localhost", validate=_host),
            Param("password", kind="secret", required=True, validate=_password)],
    guards=_user_guards,
    plan=lambda a, ctx: [Step(["mariadb"], stdin=_user_sql(a), stdin_display="CREATE USER IF NOT EXISTS … ; ALTER USER … IDENTIFIED BY '********'")],
    remote=_user_remote,
    undo=lambda a, ctx: secret_file(ctx, a, "", "mariadb")[1] if getattr(ctx.executor, "remote", False) else [],
    verify=lambda a, ctx: [query_check(T("Account exists in mysql.user", "mysql.user 에 계정 존재"),
                                       f"SELECT CONCAT(User,'@',Host) FROM mysql.user WHERE User='{a['user']}' AND Host='{a['host']}'",
                                       lambda out: out.strip() == f"{a['user']}@{a['host']}")],
    cli=lambda a: [f"sudo mariadb   # then: CREATE USER {acct(a)} IDENTIFIED BY '…';  (typed inside the client, not on the shell line)"],
))

register(Action(
    id="db.mariadb_user_drop", area="services", title=T("Drop account", "계정 삭제"), risk="high",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("DROP USER 'user'@'host' — also removes its grants.", "DROP USER '사용자'@'호스트' — 권한도 함께 제거됩니다."),
    params=[Param("user", required=True, validate=_user), Param("host", default="localhost", validate=_host)],
    guards=lambda a, ctx: [Guard("deny", T(f"'{a['user']}' is a system account.", f"'{a['user']}' 는 시스템 계정입니다."))] if a["user"] in SYSTEM_USERS
    else [Guard("confirm", T(f"Applications using {acct(a)} can no longer connect.", f"{acct(a)} 를 쓰는 애플리케이션은 더 이상 접속할 수 없습니다."))],
    precheck=lambda a, ctx: None if user_exists(ctx, a) else T(f"{acct(a)} does not exist.", f"{acct(a)} 가 없습니다."),
    plan=lambda a, ctx: [sql(f"DROP USER {acct(a)}")],
    remote=same_argv(lambda a, ctx: [sql(f"DROP USER {acct(a)}")]),
    verify=lambda a, ctx: [query_check(T("Gone from mysql.user", "mysql.user 에서 사라짐"),
                                       f"SELECT COUNT(*) FROM mysql.user WHERE User='{a['user']}' AND Host='{a['host']}'", lambda out: out.strip() == "0")],
))


# ------------------------------------------------------------------ grants (database level only: `db`.*)
def _need_user(a, ctx):
    if not user_exists(ctx, a):
        raise V.ValidationError("user", f"{acct(a)} does not exist; create the account first")

def _grant_check(a, present):
    want = PRIVS[a["privileges"]] if present else None
    def ok(out):
        line = next((ln for ln in out.splitlines() if f"ON `{a['database']}`.*" in ln), "")
        return (want in line) if present else not line
    return query_check(T(f"SHOW GRANTS FOR {acct(a)}", f"SHOW GRANTS FOR {acct(a)}"), f"SHOW GRANTS FOR {acct(a)}", ok)


register(Action(
    id="db.mariadb_grant", area="services", title=T("Grant on a database", "데이터베이스 권한 부여"), risk="medium",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("GRANT privileges ON db.* TO 'user'@'host' — only database-level grants, never global (*.*) ones.",
              "GRANT 권한 ON db.* TO '사용자'@'호스트' — 데이터베이스 단위 권한만, 전체(*.*) 권한은 주지 않습니다."),
    params=[Param("user", required=True, validate=_user), Param("host", default="localhost", validate=_host),
            Param("database", required=True, validate=_db), Param("privileges", kind="choice", choices=list(PRIVS), default="readwrite")],
    guards=lambda a, ctx: [Guard("deny", T("System database or account.", "시스템 데이터베이스/계정입니다."))]
    if a["database"] in SYSTEM_DBS or a["user"] in SYSTEM_USERS else [],
    precheck=lambda a, ctx: _need_user(a, ctx),
    plan=lambda a, ctx: [sql(f"GRANT {PRIVS[a['privileges']]} ON `{a['database']}`.* TO {acct(a)}")],
    remote=same_argv(lambda a, ctx: [sql(f"GRANT {PRIVS[a['privileges']]} ON `{a['database']}`.* TO {acct(a)}")]),
    verify=lambda a, ctx: [_grant_check(a, True)],
))

register(Action(
    id="db.mariadb_revoke", area="services", title=T("Revoke on a database", "데이터베이스 권한 회수"), risk="medium",
    privileged=True, helper=True, commands=["mariadb"],
    summary=T("REVOKE ALL PRIVILEGES ON db.* FROM 'user'@'host'.", "REVOKE ALL PRIVILEGES ON db.* FROM '사용자'@'호스트'."),
    params=[Param("user", required=True, validate=_user), Param("host", default="localhost", validate=_host),
            Param("database", required=True, validate=_db)],
    guards=lambda a, ctx: [Guard("confirm", T(f"{acct(a)} loses access to {a['database']}.", f"{acct(a)} 가 {a['database']} 에 접근할 수 없게 됩니다."))],
    plan=lambda a, ctx: [sql(f"REVOKE ALL PRIVILEGES ON `{a['database']}`.* FROM {acct(a)}")],
    remote=same_argv(lambda a, ctx: [sql(f"REVOKE ALL PRIVILEGES ON `{a['database']}`.* FROM {acct(a)}")]),
    verify=lambda a, ctx: [_grant_check({**a, "privileges": "all"}, False)],
))
