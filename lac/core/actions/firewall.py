"""Firewall actions.

Relationship on Ubuntu 22.04:
  ufw  --(writes rules with)-->  iptables / ip6tables  (= iptables-nft, nf_tables backend)
                                       └──> kernel nf_tables  <-- also what `nft list ruleset` shows
So UFW rules appear as 'ufw-*' chains in `iptables -S` AND inside 'table ip filter' in `nft list ruleset`.
LAC manages UFW, offers a dedicated nft table (inet lac_filter) for nft practice, and shows iptables read-only.
"""
from __future__ import annotations

import re

from .. import validators as V
from ..registry import Action, Check, Guard, Param, Step, T, register
from ..remote import root_argv, same_argv

MGMT_PORTS = {"22", "8000"}


register(Action(
    id="firewall.read", area="firewall", title=T("Read firewall state", "방화벽 상태 읽기"), risk="read",
    privileged=True, readonly=True, commands=["ufw", "nft", "iptables", "ip6tables"],
    summary=T("ufw status, nft list ruleset and iptables -S all need root.", "ufw status, nft list ruleset, iptables -S 는 모두 root 가 필요합니다."),
    params=[],
    plan=lambda a, ctx: [Step(["ufw", "status", "verbose"], continue_on_fail=True),
                         Step(["ufw", "status", "numbered"], continue_on_fail=True),
                         Step(["nft", "list", "ruleset"], continue_on_fail=True),
                         Step(["iptables", "-S"], continue_on_fail=True),
                         Step(["ip6tables", "-S"], continue_on_fail=True),
                         Step(["iptables-legacy", "-S"], continue_on_fail=True, ok_codes=(0, 1, 3, 127))],
))


def _ufw_on_check(on: bool):
    return Check(T(f"ufw status: {'active' if on else 'inactive'}", f"ufw 상태: {'active' if on else 'inactive'}"),
                 ["ufw", "status"], lambda r: (("Status: active" in r.stdout) == on), privileged=True)


register(Action(
    id="firewall.enable", area="firewall", title=T("Enable UFW", "UFW 활성화"), risk="high", privileged=True,
    commands=["ufw", "systemctl"],
    summary=T("ufw --force enable loads the rules and enables UFW at boot.", "ufw --force enable 은 규칙을 적용하고 부팅 시 활성화합니다."),
    params=[], plan=lambda a, ctx: [Step(["ufw", "--force", "enable"])],
    remote=same_argv(lambda a, ctx: [Step(["ufw", "--force", "enable"])]),
    verify=lambda a, ctx: [_ufw_on_check(True)],
    guards=lambda a, ctx: [Guard("confirm", T("Default incoming policy applies immediately. Existing SSH sessions keep working only if allowed. "
                                              "Auto-rollback disables UFW again unless you confirm.",
                                              "기본 수신 정책이 즉시 적용됩니다. SSH 가 허용되지 않으면 접속이 막힐 수 있습니다. "
                                              "확인하지 않으면 UFW 가 자동으로 다시 비활성화됩니다."))],
    rollback=lambda a, ctx: ("firewall.disable", {}),
))
register(Action(
    id="firewall.disable", area="firewall", title=T("Disable UFW", "UFW 비활성화"), risk="medium", privileged=True,
    commands=["ufw"], summary=T("ufw disable unloads all UFW rules.", "ufw disable 은 모든 UFW 규칙을 해제합니다."),
    params=[], plan=lambda a, ctx: [Step(["ufw", "disable"])],
    remote=same_argv(lambda a, ctx: [Step(["ufw", "disable"])]),
    verify=lambda a, ctx: [_ufw_on_check(False)],
    guards=lambda a, ctx: [Guard("confirm", T("All UFW protection is removed.", "UFW 보호가 모두 해제됩니다."))],
))


def _addr(v, ctx):
    return V.ip_or_net(v)


def _rule_argv(a, delete=False) -> list[str]:
    argv = ["ufw"] + (["delete"] if delete else []) + [a["rule"], a["direction"]]
    if a["interface"]:
        argv += ["on", a["interface"]]
    if a["proto"] != "any":
        argv += ["proto", a["proto"]]
    argv += ["from", a["source"] or "any", "to", a["destination"] or "any"]
    if a["port"]:
        argv += ["port", a["port"]]
    if not delete and a.get("comment"):  # rule_delete_spec has no comment param
        argv += ["comment", a["comment"]]
    return argv


def _rule_guards(a, ctx):
    g = []
    if a["port"] and ":" in a["port"] and a["proto"] == "any":
        g.append(Guard("deny", T("A port range needs proto tcp or udp.", "포트 범위에는 tcp 또는 udp 프로토콜이 필요합니다.")))
    blocking = a["rule"] in ("deny", "reject")
    mgmt = MGMT_PORTS | ({str(ctx.executor.server["port"])} if getattr(ctx.executor, "remote", False) else set())
    if blocking and a["direction"] == "out":
        g.append(Guard("retype", T("Blocking OUTBOUND traffic can cut this machine's connections (updates, DNS, remote sessions).",
                                   "발신(OUT) 차단은 이 컴퓨터의 연결(업데이트, DNS, 원격 세션)을 끊을 수 있습니다."), retype=a["rule"]))
    if blocking and a["direction"] == "in" and (not a["port"] or a["port"] in mgmt):
        g.append(Guard("retype", T("This may block management access (SSH 22 / LAC 8000).",
                                   "관리 접속(SSH 22 / LAC 8000)이 차단될 수 있습니다."), retype=a["rule"]))
    return g


def _rule_rollback(a, ctx):
    return ("firewall.rule_delete_spec", {k: a[k] for k in ("rule", "direction", "interface", "proto", "source", "destination", "port")})


RULE_PARAMS = [
    Param("rule", kind="choice", choices=["allow", "deny", "reject", "limit"], default="allow"),
    Param("direction", kind="choice", choices=["in", "out"], default="in"),
    Param("interface", validate=lambda v, c: V.iface(v)),
    Param("proto", kind="choice", choices=["any", "tcp", "udp"], default="tcp"),
    Param("source", default="any", validate=_addr),
    Param("destination", default="any", validate=_addr),
    Param("port", validate=lambda v, c: V.port_spec(v)),
]


def _rule_check(a, present=True):
    port = a["port"] or ""
    def expect(r):
        found = any(port in line and a["rule"].upper() in line.upper() for line in r.stdout.splitlines()) if port else \
            any(a["rule"].upper() in line.upper() and (a["source"] in line or a["source"] == "any") for line in r.stdout.splitlines())
        return found == present
    return Check(T("Rule listed in 'ufw status' / 'ufw show added'" if present else "Rule no longer listed",
                   "ufw 규칙 목록에 표시" if present else "ufw 규칙 목록에서 제거됨"),
                 ["ufw", "show", "added"], expect, privileged=True)


def _comment(v, ctx):
    v = V.safe_text(v, "comment", 60)
    if v.lstrip().startswith("-"):     # /usr/sbin/ufw scans EVERY argument for --rootdir= / --datadir=
        raise V.ValidationError("comment", "must not start with '-'")
    return v


register(Action(
    id="firewall.rule_add", area="firewall", title=T("Add UFW rule", "UFW 규칙 추가"), risk="high", privileged=True,
    commands=["ufw", "iptables", "nft"],
    summary=T("ufw allow|deny|reject|limit in|out [on IFACE] [proto P] from SRC to DST [port N] [comment C]",
              "ufw allow|deny|reject|limit in|out [on 인터페이스] [proto 프로토콜] from 출발지 to 목적지 [port 포트] [comment 설명]"),
    params=RULE_PARAMS + [Param("comment", validate=_comment)],
    plan=lambda a, ctx: [Step(_rule_argv(a))], remote=same_argv(lambda a, ctx: [Step(_rule_argv(a))]),
    verify=lambda a, ctx: [_rule_check(a, True)],
    guards=_rule_guards, rollback=_rule_rollback,
))

register(Action(
    id="firewall.rule_delete_spec", area="firewall", title=T("Delete UFW rule (by spec)", "UFW 규칙 삭제 (규칙 지정)"), risk="medium",
    privileged=True, commands=["ufw"],
    summary=T("ufw delete <same rule> removes a rule by repeating its definition.", "ufw delete <동일 규칙> 으로 규칙을 삭제합니다."),
    params=RULE_PARAMS,
    plan=lambda a, ctx: [Step(_rule_argv(a, delete=True))], remote=same_argv(lambda a, ctx: [Step(_rule_argv(a, delete=True))]),
    verify=lambda a, ctx: [_rule_check(a, False)],
))


def _numbered_rule(ctx, n: int) -> str | None:
    r = ctx.executor.run(root_argv(ctx, ["ufw", "status", "numbered"]))
    for line in r.stdout.splitlines():
        m = re.match(r"^\[\s*(\d+)\]\s+(.*)$", line)
        if m and int(m.group(1)) == n:
            return re.sub(r"\s+", " ", m.group(2)).strip()
    return None


def _num_guards(a, ctx):
    if ctx.in_helper or getattr(ctx.executor, "remote", False):    # re-check right before running (root reads)
        cur = _numbered_rule(ctx, a["number"])
        if cur is None or cur != re.sub(r"\s+", " ", a["expect"]).strip():
            return [Guard("deny", T(f"Rule #{a['number']} changed since it was displayed (now: {cur}). Reload and retry.",
                                    f"규칙 #{a['number']} 이 표시 후 변경되었습니다 (현재: {cur}). 새로고침 후 다시 시도하세요."))]
    return [Guard("confirm", T(f"Delete rule #{a['number']}: {a['expect']}", f"규칙 #{a['number']} 삭제: {a['expect']}"))]


register(Action(
    id="firewall.rule_delete", area="firewall", title=T("Delete UFW rule", "UFW 규칙 삭제"), risk="medium", privileged=True,
    commands=["ufw"],
    summary=T("ufw --force delete N deletes rule number N from 'ufw status numbered'. The helper re-checks that N is still the same rule.",
              "ufw --force delete N 은 'ufw status numbered' 의 N 번 규칙을 삭제합니다. 헬퍼가 N 번이 같은 규칙인지 다시 확인합니다."),
    params=[Param("number", kind="int", required=True, validate=lambda v, c: V.int_range(v, 1, 10000, "number")),
            Param("expect", required=True, validate=lambda v, c: V.safe_text(v, "expect", 300))],
    plan=lambda a, ctx: [Step(["ufw", "--force", "delete", str(a["number"])])],
    remote=same_argv(lambda a, ctx: [Step(["ufw", "--force", "delete", str(a["number"])])]),
    verify=lambda a, ctx: [Check(T("Rule text no longer at that position", "해당 위치에서 규칙 제거됨"), ["ufw", "status", "numbered"],
                                 lambda r: re.sub(r"\s+", " ", a["expect"]).strip() not in re.sub(r"[ \t]+", " ", r.stdout), privileged=True)],
    guards=_num_guards,
))


def _default_guards(a, ctx):
    if a["direction"] == "outgoing" and a["policy"] != "allow":
        return [Guard("retype", T("Denying outgoing traffic by default blocks updates, DNS and remote sessions.",
                                  "발신 기본 차단은 업데이트, DNS, 원격 세션을 막습니다."), retype=a["policy"])]
    if a["direction"] == "incoming" and a["policy"] == "allow":
        return [Guard("confirm", T("Allowing all incoming traffic disables protection.", "모든 수신 허용은 보호를 해제합니다."))]
    return [Guard("confirm", T(f"Default {a['direction']} policy → {a['policy']}", f"기본 {a['direction']} 정책 → {a['policy']}"))]


def _current_default(ctx, direction: str) -> str:
    key = {"incoming": "DEFAULT_INPUT_POLICY", "outgoing": "DEFAULT_OUTPUT_POLICY", "routed": "DEFAULT_FORWARD_POLICY"}[direction]
    try:
        text = ctx.executor.read_text("/etc/default/ufw")
    except OSError:
        return ""
    m = re.search(rf'^{key}="?(\w+)"?', text, re.M)
    return {"ACCEPT": "allow", "DROP": "deny", "REJECT": "reject"}.get(m.group(1), "") if m else ""


register(Action(
    id="firewall.default", area="firewall", title=T("Set default policy", "기본 정책 설정"), risk="high", privileged=True,
    commands=["ufw"], summary=T("ufw default allow|deny|reject incoming|outgoing|routed", "ufw default allow|deny|reject incoming|outgoing|routed"),
    params=[Param("direction", kind="choice", choices=["incoming", "outgoing", "routed"], required=True),
            Param("policy", kind="choice", choices=["allow", "deny", "reject"], required=True)],
    plan=lambda a, ctx: [Step(["ufw", "default", a["policy"], a["direction"]])],
    remote=same_argv(lambda a, ctx: [Step(["ufw", "default", a["policy"], a["direction"]])]),
    verify=lambda a, ctx: [Check(T("Policy in ufw status verbose", "ufw status verbose 의 정책"), ["ufw", "status", "verbose"],
                                 lambda r: f"{a['policy']} ({a['direction']})" in r.stdout or "Status: inactive" in r.stdout, privileged=True)],
    guards=_default_guards,
    precheck=lambda a, ctx: T("Already set.", "이미 설정되어 있습니다.") if _current_default(ctx, a["direction"]) == a["policy"] else None,
    rollback=lambda a, ctx: ("firewall.default", {"direction": a["direction"], "policy": _current_default(ctx, a["direction"])})
    if _current_default(ctx, a["direction"]) else None,
))


# ------------------------------------------------------------------ nftables practice table
NFT_TABLE = ["inet", "lac_filter"]


def _nft_plan(a, ctx):
    steps = []
    r = ctx.executor.run(root_argv(ctx, ["nft", "list", "table", "inet", "lac_filter"]))
    if r.returncode != 0:
        steps.append(Step(["nft", "add", "table"] + NFT_TABLE, note=T("Create LAC practice table", "LAC 연습용 테이블 생성")))
        steps.append(Step(["nft", "add", "chain"] + NFT_TABLE + ["input", "{", "type", "filter", "hook", "input", "priority", "10", ";",
                                                                 "policy", "accept", ";", "}"],
                          note=T("Base chain on the input hook, policy accept (never blocks by default)",
                                 "input 훅의 기본 체인, 정책 accept (기본적으로 차단하지 않음)")))
    rule = ["nft", "add", "rule"] + NFT_TABLE + ["input"]
    if a["source"] != "any":
        rule += ["ip6" if ":" in a["source"] else "ip", "saddr", a["source"]]
    rule += [a["proto"], "dport", a["port"], "counter", a["verdict"]]
    steps.append(Step(rule))
    return steps


register(Action(
    id="firewall.nft_rule_add", area="firewall", title=T("Add nft rule (LAC table)", "nft 규칙 추가 (LAC 테이블)"), risk="high", privileged=True,
    commands=["nft"],
    summary=T("Adds a rule to the dedicated 'inet lac_filter' table (input hook only, never touches UFW tables). Not persistent across reboot.",
              "전용 'inet lac_filter' 테이블(input 훅만)에 규칙을 추가합니다. UFW 테이블은 건드리지 않으며 재부팅 시 사라집니다."),
    params=[Param("proto", kind="choice", choices=["tcp", "udp"], default="tcp"),
            Param("port", required=True, validate=lambda v, c: V.port_spec(v).replace(":", "-")),
            Param("source", default="any", validate=_addr),
            Param("verdict", kind="choice", choices=["accept", "drop"], default="accept")],
    plan=_nft_plan, remote=same_argv(_nft_plan),
    verify=lambda a, ctx: [Check(T("Rule in nft list table", "nft 테이블에 규칙 존재"), ["nft", "-a", "list", "table", "inet", "lac_filter"],
                                 lambda r: f"dport {a['port']}" in r.stdout and a["verdict"] in r.stdout, privileged=True)],
    guards=lambda a, ctx: [Guard("retype", T("Dropping management ports may block access.", "관리 포트를 drop 하면 접속이 막힐 수 있습니다."), retype="drop")]
    if a["verdict"] == "drop" and a["port"] in MGMT_PORTS else [],
    rollback=lambda a, ctx: ("firewall.nft_table_delete", {})
    if ctx.executor.run(root_argv(ctx, ["nft", "list", "table", "inet", "lac_filter"])).returncode != 0 else None,
))

register(Action(
    id="firewall.nft_rule_delete", area="firewall", title=T("Delete nft rule (LAC table)", "nft 규칙 삭제 (LAC 테이블)"), risk="medium",
    privileged=True, commands=["nft"], summary=T("nft delete rule inet lac_filter input handle N", "nft delete rule inet lac_filter input handle N"),
    params=[Param("handle", kind="int", required=True, validate=lambda v, c: V.int_range(v, 1, 10**9, "handle"))],
    plan=lambda a, ctx: [Step(["nft", "delete", "rule"] + NFT_TABLE + ["input", "handle", str(a["handle"])])],
    remote=same_argv(lambda a, ctx: [Step(["nft", "delete", "rule"] + NFT_TABLE + ["input", "handle", str(a["handle"])])]),
    verify=lambda a, ctx: [Check(T("Handle gone", "핸들 제거 확인"), ["nft", "-a", "list", "table", "inet", "lac_filter"],
                                 lambda r: f"# handle {a['handle']}\n" not in r.stdout + "\n", privileged=True)],
))

register(Action(
    id="firewall.nft_table_delete", area="firewall", title=T("Delete LAC nft table", "LAC nft 테이블 삭제"), risk="medium",
    privileged=True, commands=["nft"], summary=T("nft delete table inet lac_filter", "nft delete table inet lac_filter"),
    params=[], plan=lambda a, ctx: [Step(["nft", "delete", "table"] + NFT_TABLE)],
    remote=same_argv(lambda a, ctx: [Step(["nft", "delete", "table"] + NFT_TABLE)]),
    verify=lambda a, ctx: [Check(T("Table gone", "테이블 삭제 확인"), ["nft", "list", "table"] + NFT_TABLE, lambda r: r.returncode != 0, privileged=True)],
))
