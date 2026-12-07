"""Action runner: validate → guards → plan → execute (local or helper) → verify → audit.

The same step executor (execute_steps / run_checks) is used inside the root helper,
so what the GUI previews is exactly what runs.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from . import registry as R
from . import validators as V
from .models import ActionResult, CheckResult, ExecResult
from .registry import Context, tr


def core_version() -> str:
    """Hash of lac/core sources. The installed helper reports its own; mismatch = reinstall needed."""
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


class SecretLeak(RuntimeError):
    pass


def assert_no_secret_in_argv(steps, secrets):
    for st in steps:
        for a in st.argv or []:
            for s in secrets:
                if s and s in a:
                    raise SecretLeak("a secret value would appear on a command line; refusing")


def execute_steps(steps, executor, privileged: bool = False) -> tuple[list[ExecResult], bool]:
    results, ok = [], True
    for st in steps:
        if st.argv:
            r = executor.run(st.argv, stdin=st.stdin, timeout=st.timeout, env=st.env, cwd=st.cwd,
                             stdin_display=st.stdin_display)
            r.privileged = privileged
            step_ok = r.returncode in st.ok_codes
        else:
            t0 = time.monotonic()
            try:
                out = st.api() or ""
                rc, err = 0, ""
            except Exception as e:  # noqa: BLE001
                out, rc, err = "", 1, f"{type(e).__name__}: {e}"
            r = ExecResult(kind="api", display=f"[internal API] {st.api_label}", api=st.api_label,
                           returncode=rc, stdout=out, stderr=err,
                           duration_ms=int((time.monotonic() - t0) * 1000))
            step_ok = rc == 0
        if step_ok and r.returncode != 0:
            r.stderr = (r.stderr + f"\n(exit code {r.returncode} accepted)").strip()
        results.append(r)
        if not step_ok:
            ok = False
            if not st.continue_on_fail:
                break
    return results, ok


def run_checks(checks, executor, lang: str, privileged_only: bool | None = None) -> list[CheckResult]:
    out = []
    for c in checks:
        if privileged_only is not None and c.privileged != privileged_only:
            continue
        if c.argv:
            for attempt in range(c.retries + 1):
                r = executor.run(c.argv, timeout=60, cwd=c.cwd)
                passed = c.expect(r) if c.expect else r.returncode == 0
                if passed or attempt == c.retries:
                    break
                time.sleep(0.5)
            text = (r.stdout + (("\n" + r.stderr) if r.stderr.strip() else "")).strip()
            out.append(CheckResult(tr(c.description, lang), c.display, bool(passed), text, r.returncode))
        else:
            try:
                passed, text = c.api()
            except Exception as e:  # noqa: BLE001
                passed, text = False, f"{type(e).__name__}: {e}"
            out.append(CheckResult(tr(c.description, lang), c.display, bool(passed), text, 0 if passed else 1))
    return out


def evaluate_guards(guards, confirm: bool, confirm_text: str | None) -> tuple[str | None, list]:
    """Return (blocking_status, guards). blocking_status: 'deny' | 'confirm' | None"""
    for g in guards:
        if g.level == "deny":
            return "deny", guards
    need_confirm = any(g.level in ("confirm", "retype") for g in guards)
    if need_confirm and not confirm:
        return "confirm", guards
    for g in guards:
        if g.level == "retype" and (confirm_text or "").strip() != g.retype:
            return "confirm", guards
    return None, guards


class Runner:
    def __init__(self, executor, audit=None, app_user: str = "", state_dir: str = "", rollbacks=None):
        self.executor = executor
        self.audit = audit
        self.app_user = app_user
        self.state_dir = state_dir
        self.rollbacks = rollbacks
        R.load_all()

    def ctx(self, lang: str = "en") -> Context:
        return Context(executor=self.executor, app_user=self.app_user, lang=lang, state_dir=self.state_dir)

    # ------------------------------------------------------------------ helper status
    def helper_status(self) -> dict:
        if not self.executor.helper_available():
            return {"installed": False, "usable": False, "current": False}
        resp = self.executor.helper({"op": "ping"}, timeout=20)
        if not resp.get("ok"):
            return {"installed": True, "usable": False, "current": False, "detail": resp.get("detail", "")}
        return {"installed": True, "usable": True, "version": resp.get("version"),
                "current": resp.get("version") == core_version(), "app_version": core_version()}

    # ------------------------------------------------------------------ preview
    def preview(self, action_id: str, raw: dict, lang: str = "en") -> dict:
        action = R.get(action_id)
        ctx = self.ctx(lang)
        try:
            args = action.validate(raw, ctx)
            guards = action.guards(args, ctx) if action.guards else []
            pre = action.precheck(args, ctx) if action.precheck else None
            steps = action.plan(args, ctx)
            assert_no_secret_in_argv(steps, action.secrets(args))
            checks = action.verify(args, ctx) if action.verify else []
        except V.ValidationError as e:
            return {"ok": False, "field": e.field, "error": e.message}
        return {
            "ok": True, "action": action.id, "title": tr(action.title, lang), "risk": action.risk,
            "privileged": action.needs_privilege(args, ctx),
            "planned": [s.preview(lang) for s in steps],
            "checks": [{"description": tr(c.description, lang), "display": c.display, "privileged": c.privileged} for c in checks],
            "guards": [g.to_dict(lang) for g in guards],
            "cli_equivalent": action.cli(args) if action.cli else [],
            "no_change": tr(pre, lang) if isinstance(pre, (str, dict)) and not (isinstance(pre, dict) and "status" in pre) else None,
            "args": action.masked(args),
        }

    # ------------------------------------------------------------------ run
    def run(self, action_id: str, raw: dict, lang: str = "en", confirm: bool = False,
            confirm_text: str | None = None, actor: str = "", source: str = "web",
            rollback_seconds: int | None = None) -> ActionResult:
        t0 = time.monotonic()
        action = R.get(action_id)
        ctx = self.ctx(lang)
        res = ActionResult(action=action.id, status="failed", target=self.executor.target, title=tr(action.title, lang))
        secrets: list[str] = []
        try:
            args = action.validate(raw, ctx)
            secrets = action.secrets(args)
            res.args = action.masked(args)
            guards = action.guards(args, ctx) if action.guards else []
            blocking, guards = evaluate_guards(guards, confirm, confirm_text)
            res.guards = [g.to_dict(lang) for g in guards]
            if blocking == "deny":
                res.status = "failed"
                res.message = "; ".join(g["message"] for g in res.guards if g["level"] == "deny")
                return self._finish(res, action, t0, actor, source, secrets, audit=True)
            if blocking == "confirm":
                res.status = "confirmation_required"
                res.message = tr(R.T("Explicit confirmation required.", "명시적 확인이 필요합니다."), lang)
                return self._finish(res, action, t0, actor, source, secrets, audit=False)
            if action.precheck:
                pre = action.precheck(args, ctx)
                if pre:
                    if isinstance(pre, dict) and "status" in pre:
                        res.status, res.message = pre["status"], tr(pre["message"], lang)
                    else:
                        res.status, res.message = "no_change", tr(pre, lang)
                    return self._finish(res, action, t0, actor, source, secrets, audit=True)
            steps = action.plan(args, ctx)
            assert_no_secret_in_argv(steps, secrets)
            res.planned = [s.preview(lang) for s in steps]
            res.cli_equivalent = action.cli(args) if action.cli else []
            checks = action.verify(args, ctx) if action.verify else []
            if not steps:
                res.status, res.message = "no_change", tr(R.T("Nothing to change.", "변경할 내용이 없습니다."), lang)
                return self._finish(res, action, t0, actor, source, secrets, audit=True)
            rollback_spec = action.rollback(args, ctx) if action.rollback else None
            res.privileged = action.needs_privilege(args, ctx)
            if res.privileged:
                ok = self._run_via_helper(res, action, raw, lang, confirm, confirm_text)
                if ok is None:
                    return self._finish(res, action, t0, actor, source, secrets, audit=True)
            else:
                results, ok = execute_steps(steps, self.executor)
                res.steps = results
            # privileged run: helper already ran the privileged checks, the rest run here.
            # local run: every check runs here.
            res.checks += run_checks(checks, self.executor, lang,
                                     privileged_only=False if res.privileged else None) if ok else []
            if not ok:
                res.status = "failed"
                last = res.steps[-1] if res.steps else None
                res.message = (last.stderr or last.stdout).strip()[-500:] if last else res.message
            elif res.verified is False:
                res.status = "failed"
                res.message = tr(R.T("Command succeeded but verification failed.", "명령은 성공했지만 검증에 실패했습니다."), lang)
            else:
                res.status = "success"
                if rollback_spec and self.rollbacks is not None and rollback_seconds:
                    res.data["rollback"] = self.rollbacks.arm(rollback_spec, rollback_seconds, res.title, actor)
            if action.result and res.status == "success":
                res.data.update(action.result(args, ctx, res.steps) or {})
        except V.ValidationError as e:
            res.status = "invalid"
            res.message = f"{e.field}: {e.message}"
            res.data["field"] = e.field
            return self._finish(res, action, t0, actor, source, secrets, audit=False)
        except SecretLeak as e:
            res.status, res.message = "failed", str(e)
        return self._finish(res, action, t0, actor, source, secrets, audit=True)

    def _run_via_helper(self, res, action, raw, lang, confirm, confirm_text):
        if not self.executor.helper_available():
            res.status = "permission_required"
            res.message = tr(R.T("Administrator privileges are required, but the LAC privileged helper is not installed. "
                                 "Run: sudo scripts/setup-privileged.sh",
                                 "관리자 권한이 필요하지만 LAC 권한 헬퍼가 설치되지 않았습니다. "
                                 "실행: sudo scripts/setup-privileged.sh"), lang)
            return None
        resp = self.executor.helper({"op": "run", "action": action.id, "args": raw, "confirm": confirm,
                                     "confirm_text": confirm_text, "lang": lang})
        if not resp.get("ok") and resp.get("error") in ("helper_unavailable", "helper_error"):
            res.status = "permission_required"
            res.message = tr(R.T("The privileged helper could not be used (sudo rule missing?): ",
                                 "권한 헬퍼를 사용할 수 없습니다 (sudo 규칙 누락?): "), lang) + resp.get("detail", "")[-300:]
            return None
        if resp.get("error"):
            res.status = resp.get("status", "failed")
            res.message = resp.get("error")
            return None
        res.steps = [ExecResult(**{k: v for k, v in s.items() if k in ExecResult.__dataclass_fields__}) for s in resp.get("steps", [])]
        for s in res.steps:
            s.privileged = True
        res.checks = [CheckResult(**{k: v for k, v in c.items() if k in CheckResult.__dataclass_fields__}) for c in resp.get("checks", [])]
        return bool(resp.get("steps_ok"))

    def _finish(self, res, action, t0, actor, source, secrets, audit: bool) -> ActionResult:
        res.duration_ms = int((time.monotonic() - t0) * 1000)
        if audit and self.audit is not None and not action.readonly:
            res.audit_id = self.audit.record(res, action.area, actor, source, secrets)
        return res

    # ------------------------------------------------------------------ privileged reads
    def read(self, action_id: str, raw: dict | None = None, lang: str = "en") -> ActionResult:
        """Run a read-only action (locally or via helper) without auditing."""
        return self.run(action_id, raw or {}, lang=lang, source="read")
