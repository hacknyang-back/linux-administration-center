# CLAUDE.md — Linux Administration Center (LAC)

Guide for AI agents (Claude Code, Codex, …) working on this repository. `AGENTS.md` is a symlink to this file.
**The full original spec is `docs/REQUIREMENTS.md` — re-read it whenever something is unclear.**

## Priority over plugin guidance (ponytail, ui-ux-pro-max, rtk)
1. `docs/REQUIREMENTS.md` and this file take precedence over any plugin instructions.
2. The design rules in REQUIREMENTS §7 (single execution layer, Action registry, common result model,
   config/data separation) and the i18n + theme structure are requested architecture — not
   "unnecessary abstraction". Do not remove or collapse them.
3. Keep *chat replies and code* short. Do NOT shorten Markdown docs (docs/, *.md), the GUI-CLI
   explanations shown on screen, or final reports.
4. If compressed output of system verification commands (getent, id, stat, systemctl, …) makes a
   judgement ambiguous, re-check the raw output (`rtk bypass <cmd>`).

## What this is
A Web GUI (plus a Textual TUI) for administering one Ubuntu 22.04 Desktop machine, similar to Cockpit or
Windows Admin Center, with an educational focus: every action shows the planned command, the command
that actually ran, its output and exit code, and verification commands with their results.

## Run / test
```bash
./install.sh --with-tests          # venv + deps (no root)
./run.sh                           # http://127.0.0.1:8000 (bind 127.0.0.1 only)
./run.sh tui                       # Textual TUI
.venv/bin/python -m pytest -q tests
python3 scripts/check_i18n.py      # every t('key') must exist in ko+en
LAC_PASS=... .venv/bin/python scripts/screenshots.py OUTDIR [page…]   # NARROW=1 for 390px
LAC_PASS=... .venv/bin/python scripts/e2e_ui.py OUTDIR                # chmod + ZIP-AES via the browser
sudo bash scripts/setup-privileged.sh   # USER runs this once: helper + sudo rule + test unit
```
Dev server for agents: `LAC_DATA_DIR=~/.local/share/lac-dev ./run.sh` (keeps the real admin setup untouched).
Git may be a user-local build: `export PATH=$HOME/.local/bin:$PATH`.

## Layout
```
lac/config.py              settings (env LAC_*, ~/.config/lac/config.json); data in ~/.local/share/lac
lac/core/                  STDLIB ONLY (root helper imports a root-owned copy of it)
  executor.py              the ONLY place that runs subprocesses / reads files (argv lists, never shell=True)
  registry.py              Action/Param/Step/Check/Guard + REGISTRY
  actions/*.py             one module per area; registering an action = preview + helper allow-list + audit + guide
  runner.py                validate → guards → precheck → plan → (local | helper) → verify → audit
  queries/*.py             read-only data for pages (accounts, system, files, ops)
  audit.py rollback.py guide.py cronexpr.py archive_api.py policy.py validators.py models.py
lac/helper/lac_helper.py   root helper (installed to /usr/local/libexec/lac/lac-helper by setup script)
lac/web/                   FastAPI app, auth (scrypt, sessions, CSRF, throttling), terminal (PTY↔WS)
lac/tui/app.py             Textual UI reusing the core
lac/static/                vanilla-JS ES modules SPA (no build step); vendor/xterm
tests/                     pytest (core, archive, web, helper protocol)
```

## Non-negotiable rules (from the spec)
- Never run the web app as root. Root actions go only through the root-owned helper at
  `/usr/local/libexec/lac/lac-helper`, via the sudo rule `/etc/sudoers.d/lac-helper` (that helper only).
- Never register user-owned project files in sudoers/polkit. No `NOPASSWD:ALL`.
- The helper accepts only registry actions with `helper=True`, re-validates args, re-evaluates guards (deny is final).
- No `shell=True`. Commands are argv lists. Passwords/passphrases go via stdin/fd, never in argv
  (`runner.assert_no_secret_in_argv` enforces this). Secrets are never logged, audited, documented or committed.
- Routes never call subprocess/open() directly: use `lac.core.queries` / the executor / the runner.
- Every result uses the common `ActionResult` (status: success, failed, no_change, permission_required,
  unsupported, confirmation_required, invalid). Never show a command as executed if it wasn't.
  Internal-API steps are labelled as such; the educational CLI equivalent is shown separately.
- Guards: warn < confirm (checkbox) < retype (type the name) < deny. Use stronger levels only for the
  dangerous cases listed in the spec (system accounts, privileged groups, deleting data, network cut,
  firewall locking out management, formatting, critical files).
- Don't restrict features to demo names; use the `lac-test-` prefix for test objects, and clean them up.

## Don't cut off the dev VM
Never change the default route, DNS, `ens32` or outbound firewall for tests. Use dummy NM profiles
(`lac-test-dummy0`), UFW rules on test ports (e.g. 9999/tcp), and loop images for storage/LUKS.
Network/firewall actions have a `rollback` spec → auto-revert after N seconds unless confirmed.

## Adding an action (checklist)
1. `register(Action(id="area.verb", area=…, title=T(en, ko), params=[Param(…validate=…)], plan=…, verify=…,
   cli=…, guards=…, privileged=bool|callable, helper=True if root may run it, commands=[…]))`
2. Validators in `validators.py`; dangerous-case guards via `policy.py`.
3. Verification must observe the real system (getent, stat, systemctl is-active, nmcli, ufw status…).
4. UI: call `runAction({action, title, fields, fixed, values})` from a page — preview, guards, result rendering and audit link come for free.
5. Add i18n keys with `addStrings({...})` (both languages) and run `scripts/check_i18n.py`.
6. If the helper may run it, the user must re-run `setup-privileged.sh` (the helper checks `core_version`).

## UI conventions
`h('div.class', props, ...children)` hyperscript; `t('key')` i18n; light/dark via CSS variables
(`[data-theme=dark]`); pages export `render(root, ctx)` → `{refresh?, destroy?}`; reads return `_source`
(the commands used) shown as "Data source" chips.

## Pitfalls (see TROUBLESHOOTING.md [AI-PITFALL])
`zip -e` is ZipCrypto (use pyzipper AES, verify method 99); `7z -p` leaks into ps (use py7zr);
gpg needs `--no-symkey-cache` + verify a wrong passphrase fails; primary-group members are not in
/etc/group; netplan renders to NetworkManager on Desktop (use nmcli); `df -T` conflicts with `--output`.

## Docs
README (users), ARCHITECTURE, PROJECT_STATUS (status table), DEV_LOG, TROUBLESHOOTING, VERIFICATION.
Docs must not claim more than is implemented and verified.
