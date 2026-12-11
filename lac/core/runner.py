"""Action runner: validate → guards → plan → execute (local or helper) → verify → audit.

The same step executor (execute_steps / run_checks) is used inside the root helper,
so what the GUI previews is exactly what runs.
"""
from __future__ import annotations

import hashlib
import dataclasses
import time
from pathlib import Path

from . import registry as R
from . import validators as V
from .models import ActionResult, CheckResult, ExecResult, join_argv
from .registry import Context, tr
from .remote import RemoteError, ansible_outcome, command_step, is_ansible_step


def core_version(helper_src: bytes | None = None) -> str:
    """Hash of lac/core sources + the helper entry point. The installed helper reports its own; mismatch = reinstall."""
    h = hashlib.sha256()
    if helper_src is None:   # app side: the project's helper source (the installed helper passes its own file)
        helper_src = (Path(__file__).resolve().parents[1] / "helper" / "lac_helper.py").read_bytes()
    h.update(helper_src)
    root = Path(__file__).resolve().parent
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


class SecretLeak(RuntimeError):
    pass


class Unsupported(Exception):
    pass


UNSUPPORTED_REMOTE = R.T("This action is not available for remote servers yet (local only).",
                         "이 작업은 아직 원격 서버에서 지원되지 않습니다 (로컬 전용).")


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


def run_undo(undo_steps, executor, privileged: bool = False) -> list[ExecResult]:
    """After a failed plan: run the action's undo steps (all of them, even if one fails) and label them."""
    results, _ = execute_steps([dataclasses.replace(st, continue_on_fail=True) for st in undo_steps], executor, privileged)
    for r in results:
        r.display = "[undo] " + r.display
    return results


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
    def __init__(self, executor, audit=None, app_user: str = "", state_dir: str = "", rollbacks=None, manager=None):
        self.executor = executor
        # remote target: reads/validation/verification go to executor (SSH); Ansible steps run on the manager
        self.remote = getattr(executor, "remote", False)
        self.manager = manager or executor
        self.audit = audit
        self.app_user = app_user
        self.state_dir = state_dir
        self.rollbacks = rollbacks
        R.load_all()

    def ctx(self, lang: str = "en") -> Context:
        return Context(executor=self.executor, app_user=self.executor.user if self.remote else self.app_user,
                       lang=lang, state_dir=self.state_dir)

    def _plan(self, action, args, ctx):
        if not self.remote:
            return action.plan(args, ctx)
        if action.remote:
            return action.remote(args, ctx)
        if action.readonly:     # read-only: the same argv over SSH, with `sudo -n` when root is needed
            steps = action.plan(args, ctx)
            if action.needs_privilege(args, ctx):
                for st in steps:
                    st.argv = ["sudo", "-n", "--", *st.argv] if st.argv else st.argv
            return steps
        raise Unsupported()

    def _checks(self, action, args, ctx) -> list:
        checks = action.verify(args, ctx) if action.verify else []
        if self.remote:     # root-only verification (passwd -S …) runs on the target with sudo -n, never via the local helper
            for c in checks:
                if c.privileged and c.argv and c.argv[0] != "sudo":
                    c.argv = ["sudo", "-n", "--", *c.argv]
        return checks

    def _cli(self, action, args, ctx, steps) -> list[str]:
        """Educational equivalent. Remote: the command LAC would run locally, i.e. what Ansible's module does."""
        if action.cli or not self.remote:
            return action.cli(args) if action.cli else []
        sudo = "sudo " if self._privileged(action, args, ctx, steps) else ""
        # plans that pick their own remote steps would yield ansible command lines here: never shown as the CLI equivalent
        return [sudo + s.display for s in action.plan(args, ctx) if s.argv and not is_ansible_step(s)]

    def _privileged(self, action, args, ctx, steps) -> bool:
        if self.remote:
            return any("--become" in (s.argv or []) or (s.argv or [])[:1] == ["sudo"] for s in steps)
        return action.needs_privilege(args, ctx)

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
    def preview(self, action_id: str, raw: dict, lang: str = "en", rollback_seconds: int | None = None) -> dict:
        action = R.get(action_id)
        ctx = self.ctx(lang)
        try:
            args = action.validate(raw, ctx)
            guards = action.all_guards(args, ctx)
            pre = action.precheck(args, ctx) if action.precheck else None
            steps = self._plan(action, args, ctx)
            spec = action.rollback(args, ctx) if self.remote and action.rollback else None
            if spec:     # show the on-target rollback timer that run() arms first
                steps = [self._arm_step(spec, rollback_seconds or 120, tr(action.title, lang), ctx, lang)["step"]] + steps
            assert_no_secret_in_argv(steps, action.secrets(args))
            checks = self._checks(action, args, ctx)
        except V.ValidationError as e:
            return {"ok": False, "field": e.field, "error": e.message}
        except Unsupported:
            return {"ok": False, "field": None, "error": tr(UNSUPPORTED_REMOTE, lang)}
        except RemoteError as e:
            return {"ok": False, "field": None, "error": f"{self.executor.target}: {e}"}
        return {
            "ok": True, "action": action.id, "title": tr(action.title, lang), "risk": action.risk,
            "privileged": self._privileged(action, args, ctx, steps), "target": self.executor.target,
            "via": ("ssh" if action.readonly else "ansible") if self.remote else "local",   # remote reads run over SSH, changes via Ansible
            "planned": [s.preview(lang) for s in steps],
            "checks": [{"description": tr(c.description, lang), "display": c.display, "privileged": c.privileged} for c in checks],
            "guards": [g.to_dict(lang) for g in guards],
            "cli_equivalent": self._cli(action, args, ctx, steps),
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
        remote_rb = rollback_spec = None
        try:
            args = action.validate(raw, ctx)
            secrets = action.secrets(args)
            res.args = action.masked(args)
            guards = action.all_guards(args, ctx)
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
            steps = self._plan(action, args, ctx)
            assert_no_secret_in_argv(steps, secrets)
            res.planned = [s.preview(lang) for s in steps]
            res.cli_equivalent = self._cli(action, args, ctx, steps)
            checks = self._checks(action, args, ctx)
            # the helper builds and runs its own undo for privileged local runs
            undo_steps = action.undo(args, ctx) if action.undo and (self.remote or not action.needs_privilege(args, ctx)) else []
            if not steps:
                res.status, res.message = "no_change", tr(R.T("Nothing to change.", "변경할 내용이 없습니다."), lang)
                return self._finish(res, action, t0, actor, source, secrets, audit=True)
            rollback_spec = action.rollback(args, ctx) if action.rollback else None
            res.privileged = self._privileged(action, args, ctx, steps)
            changed = True
            if self.remote and rollback_spec:
                remote_rb = self._arm_step(rollback_spec, rollback_seconds or 120, res.title, ctx, lang)
                steps = [remote_rb["step"]] + steps
                res.planned = [s.preview(lang) for s in steps]
            if self.remote and action.readonly:
                results, ok = execute_steps(steps, self.executor)
                res.steps = results
                if not ok and "sudo" in results[-1].stderr and "password" in results[-1].stderr:
                    res.status = "permission_required"
            elif self.remote:
                ok, changed = self._run_remote(res, steps, lang)
                if not ok and undo_steps:
                    res.steps += run_undo(undo_steps, self.manager)
            elif res.privileged:
                ok = self._run_via_helper(res, action, raw, lang, confirm, confirm_text, allow_outdated=source == "auto-rollback")
                if ok is None:
                    return self._finish(res, action, t0, actor, source, secrets, audit=True)
            else:
                results, ok = execute_steps(steps, self.executor)
                res.steps = results
                if not ok and undo_steps:
                    res.steps += run_undo(undo_steps, self.executor)
            # privileged run: helper already ran the privileged checks, the rest run here.
            # local run: every check runs here.
            res.checks += run_checks(checks, self.executor, lang,
                                     privileged_only=False if res.privileged and not self.remote else None) if ok else []
            if not ok:
                if res.status != "permission_required":
                    res.status = "failed"
                last = next((r for r in reversed(res.steps) if not r.display.startswith("[undo]")), None)
                if not (self.remote and res.message):
                    res.message = (last.stderr or last.stdout).strip()[-500:] if last else res.message
            elif res.verified is False:
                res.status = "failed"
                res.message = tr(R.T("Command succeeded but verification failed.", "명령은 성공했지만 검증에 실패했습니다."), lang)
            elif not changed:
                res.status = "no_change"
                res.message = tr(R.T("Ansible reported no change (already in the requested state); verified on the server.",
                                     "Ansible 결과 변경 없음 (이미 요청한 상태) — 서버에서 검증했습니다."), lang)
            else:
                res.status = "success"
                if rollback_spec and self.rollbacks is not None and rollback_seconds and not self.remote:
                    res.data["rollback"] = self.rollbacks.arm(rollback_spec, rollback_seconds, res.title, actor)
            if remote_rb and self.rollbacks is not None:
                # also on failure: a change that cut SSH looks like a failure, and the armed timer is then the only way back
                res.data["rollback"] = self.rollbacks.arm_remote(remote_rb["id"], self.executor.server, remote_rb["unit"],
                                                                 remote_rb["seconds"], res.title, actor, rollback_spec[0],
                                                                 armed_at=remote_rb["armed_at"])
            if action.result and (res.status == "success" or res.verified is False):   # commands ran, verification failed: show what they found
                res.data.update(action.result(args, ctx, res.steps) or {})
        except V.ValidationError as e:
            res.status = "invalid"
            res.message = f"{e.field}: {e.message}"
            res.data["field"] = e.field
            return self._finish(res, action, t0, actor, source, secrets, audit=False)
        except SecretLeak as e:
            res.status, res.message = "failed", str(e)
        except Unsupported:
            res.status, res.message = "unsupported", tr(UNSUPPORTED_REMOTE, lang)
            return self._finish(res, action, t0, actor, source, secrets, audit=False)
        except RemoteError as e:
            res.status, res.message = "failed", f"{self.executor.target}: {e}"
            if e.result not in res.steps:
                res.steps.append(e.result)
            if remote_rb and self.rollbacks is not None and "rollback" not in res.data:
                res.data["rollback"] = self.rollbacks.arm_remote(remote_rb["id"], self.executor.server, remote_rb["unit"],
                                                                 remote_rb["seconds"], res.title, actor, rollback_spec[0],
                                                                 armed_at=remote_rb["armed_at"])
        if self.remote:
            res.data["remote"] = {"server": self.executor.target, "address": self.executor.address, "via": "ssh" if action.readonly else "ansible+ssh"}
        return self._finish(res, action, t0, actor, source, secrets, audit=True)

    def _arm_step(self, spec, seconds: int, title: str, ctx, lang) -> dict:
        """On-target auto-rollback: `systemd-run --on-active=N` runs the restore command ON THE SERVER unless LAC
        stops the timer. Armed before the change, so a change that cuts SSH still reverts itself."""
        import secrets
        restore = R.get(spec[0])
        rsteps = restore.plan(restore.validate(spec[1], ctx), ctx)
        if not rsteps or any(not st.argv or st.stdin is not None for st in rsteps):
            raise Unsupported()
        cmd = rsteps[0].argv if len(rsteps) == 1 else ["sh", "-c", " && ".join(join_argv(st.argv) for st in rsteps)]
        rid = secrets.token_hex(6)
        unit = f"lac-rollback-{rid}"
        argv = ["systemd-run", f"--unit={unit}", f"--on-active={int(seconds)}s", "--timer-property=AccuracySec=1s",
                f"--description=LAC auto-rollback: {title}", "--", *cmd]
        step = command_step(ctx, argv, become=True)
        step.note = R.T(f"Arms the auto-rollback ON {self.executor.target} first: in {seconds}s its systemd runs "
                        f"`{' && '.join(st.display for st in rsteps)}` unless you keep the change",
                        f"먼저 {self.executor.target} 에 자동 롤백을 예약합니다: {seconds}초 뒤 서버의 systemd 가 "
                        f"`{' && '.join(st.display for st in rsteps)}` 를 실행합니다 (변경 유지를 누르지 않으면)")
        return {"id": rid, "unit": unit, "seconds": int(seconds), "step": step, "armed_at": time.time()}

    def remote_timer(self, unit: str, op: str, lang: str = "en") -> ExecResult:
        """keep (confirm) = stop the target's timer; revert = start the restore service now."""
        argv = ["systemctl", "stop", f"{unit}.timer"] if op == "confirm" else ["systemctl", "start", f"{unit}.service"]
        results, _ = execute_steps([command_step(self.ctx(lang), argv, become=True)], self.manager)
        return results[0]

    def _run_remote(self, res, steps, lang) -> tuple[bool, bool]:
        """Run Ansible steps on the manager. Returns (ok, changed)."""
        if not self.executor.inv.ansible_bin:
            res.message = tr(R.T("ansible-core is not installed on the manager: ./install.sh --with-ansible",
                                 "관리 서버에 ansible-core 가 없습니다: ./install.sh --with-ansible"), lang)
            return False, False
        results, ok = execute_steps(steps, self.manager)
        res.steps = results
        outs = [ansible_outcome(r.stdout) for r in results if is_ansible_step(r)]
        if ok and any(o["state"] is None for o in outs):
            ok = False     # e.g. 'No hosts matched' exits 0 without running anything
        if not ok:
            msgs = " ".join(o["msg"] for o in outs if o["msg"])
            # become failed: "Missing sudo password", or the target's own (possibly translated) "sudo: …" error
            if "Missing sudo password" in msgs or ("sudo:" in msgs and any("--become" in (st.argv or []) for st in steps)):
                res.status = "permission_required"
                res.message = tr(R.T(f"{self.executor.target}: the account '{self.executor.user}' has no passwordless sudo, "
                                     "so Ansible cannot become root. Nothing was changed.",
                                     f"{self.executor.target}: 계정 '{self.executor.user}' 에 비밀번호 없는 sudo 가 없어 "
                                     "Ansible 이 root 권한을 얻을 수 없습니다. 변경된 것은 없습니다."), lang)
            elif any(o["state"] == "unreachable" for o in outs):
                res.message = f"{self.executor.target}: unreachable — {msgs}"
            elif msgs:
                res.message = msgs
        return ok, any(o["changed"] for o in outs)

    def _run_via_helper(self, res, action, raw, lang, confirm, confirm_text, allow_outdated=False):
        if not self.executor.helper_available():
            res.status = "permission_required"
            res.message = tr(R.T("Administrator privileges are required, but the LAC privileged helper is not installed. "
                                 "Run: sudo scripts/setup-privileged.sh",
                                 "관리자 권한이 필요하지만 LAC 권한 헬퍼가 설치되지 않았습니다. "
                                 "실행: sudo scripts/setup-privileged.sh"), lang)
            return None
        # An outdated helper runs OLD validation/guard code as root: refuse (an armed auto-rollback still reverts).
        hs = self.helper_status()
        if hs.get("usable") and not hs.get("current") and not allow_outdated:
            res.status = "permission_required"
            res.message = tr(R.T(f"The installed LAC privileged helper ({hs.get('version')}) does not match this LAC version "
                                 f"({hs.get('app_version')}); it would run outdated checks as root. Run: sudo scripts/setup-privileged.sh",
                                 f"설치된 LAC 권한 헬퍼({hs.get('version')})가 현재 LAC 버전({hs.get('app_version')})과 다릅니다. "
                                 "이전 검사 코드를 root 로 실행하게 되므로 거부합니다. 실행: sudo scripts/setup-privileged.sh"), lang)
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
