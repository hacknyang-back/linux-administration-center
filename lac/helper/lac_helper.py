#!/usr/bin/python3 -I
"""LAC privileged helper.

Installed by scripts/setup-privileged.sh as:
    /usr/local/libexec/lac/lac-helper     (this file, root:root 0755)
    /usr/local/lib/lac/lac/core/...       (root-owned COPY of the action registry)
    /etc/lac/helper.json                  ({"app_user": "..."}; root-owned)
and allowed by /etc/sudoers.d/lac-helper:
    <app_user> ALL=(root) NOPASSWD: /usr/local/libexec/lac/lac-helper

Protocol: one JSON object on stdin, one JSON object on stdout.
  {"op": "ping"}
  {"op": "run", "action": "user.create", "args": {...}, "confirm": bool, "confirm_text": str}

Rules enforced here (independently of the web app):
  * only actions registered with helper=True
  * arguments are validated again with the same validators
  * high-impact guards are evaluated again (deny is final; confirm/retype must be supplied)
  * steps must be argv lists (no shell, no internal-API steps)
  * no secret value may appear in argv
"""
import json
import os
import sys
import syslog

LIB = "/usr/local/lib/lac"
CONF = "/etc/lac/helper.json"

if os.environ.get("LAC_HELPER_DEV_LIB") and os.getuid() != 0:
    LIB = os.environ["LAC_HELPER_DEV_LIB"]          # test mode only (non-root)
sys.path.insert(0, LIB)
os.umask(0o022)


def reply(obj, code=0):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.flush()
    sys.exit(code)


def main():
    from lac.core import registry as R
    from lac.core import validators as V
    from lac.core.executor import LocalExecutor
    from lac.core.runner import (SecretLeak, assert_no_secret_in_argv, core_version, evaluate_guards,
                                 execute_steps, run_checks, run_undo)

    try:
        with open(CONF) as f:
            conf = json.load(f)
    except OSError:
        conf = {}
    caller = os.environ.get("SUDO_USER", "")
    if os.getuid() == 0 and (not caller or caller != conf.get("app_user")):
        reply({"ok": False, "error": f"caller {caller!r} is not the configured LAC account"}, 2)

    raw = sys.stdin.read(1_000_000)
    try:
        req = json.loads(raw)
    except json.JSONDecodeError:
        reply({"ok": False, "error": "invalid JSON request"}, 2)

    R.load_all()
    if req.get("op") == "ping":
        reply({"ok": True, "version": core_version(open(__file__, "rb").read()), "uid": os.getuid(),
               "actions": sorted(a.id for a in R.REGISTRY.values() if a.helper)})
    if req.get("op") != "run":
        reply({"ok": False, "error": "unknown op"}, 2)

    lang = req.get("lang") if req.get("lang") in ("en", "ko") else "en"
    action = R.REGISTRY.get(str(req.get("action")))
    if action is None or not action.helper:
        reply({"ok": False, "status": "unsupported", "error": f"action {req.get('action')!r} is not allowed in the helper"}, 3)

    ex = LocalExecutor()
    ctx = R.Context(executor=ex, app_user=conf.get("app_user") or caller, lang=lang, in_helper=True)
    try:
        args = action.validate(req.get("args") or {}, ctx)
        guards = action.all_guards(args, ctx)
        blocking, guards = evaluate_guards(guards, bool(req.get("confirm")), req.get("confirm_text"))
        if blocking:
            msg = "; ".join(R.tr(g.message, lang) for g in guards if g.level in ("deny", "confirm", "retype"))
            reply({"ok": False, "status": "failed" if blocking == "deny" else "confirmation_required", "error": msg}, 4)
        steps = action.plan(args, ctx)
        if any(not s.argv and not getattr(s.api, "lac_managed", False) for s in steps):
            reply({"ok": False, "status": "unsupported", "error": "helper only runs argv steps"}, 3)
        assert_no_secret_in_argv(steps, action.secrets(args))
    except V.ValidationError as e:
        reply({"ok": False, "status": "invalid", "error": f"{e.field}: {e.message}"}, 4)
    except SecretLeak as e:
        reply({"ok": False, "status": "failed", "error": str(e)}, 4)

    syslog.openlog("lac-helper", syslog.LOG_PID, syslog.LOG_AUTH)
    syslog.syslog(syslog.LOG_NOTICE, f"caller={caller} action={action.id} args={json.dumps(action.masked(args), ensure_ascii=False)[:500]}")
    planned_checks = action.verify(args, ctx) if action.verify else []   # built before the change, as the runner does
    undo_steps = action.undo(args, ctx) if action.undo else []
    results, ok = execute_steps(steps, ex, privileged=True)
    if not ok and undo_steps:
        results += run_undo(undo_steps, ex, privileged=True)
    checks = run_checks(planned_checks, ex, lang, privileged_only=True) if ok else []
    reply({"ok": True, "steps_ok": ok, "steps": [r.to_dict() for r in results],
           "checks": [c.to_dict() for c in checks]})


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        reply({"ok": False, "status": "failed", "error": f"helper error: {type(e).__name__}: {e}"}, 1)
