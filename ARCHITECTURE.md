# Architecture

```
 Browser (vanilla JS SPA, xterm.js)          Terminal (Textual TUI)
        │ HTTPS-less localhost, cookie+CSRF          │
        ▼                                            ▼
 lac.web (FastAPI/uvicorn, runs as the app user)      lac.tui (runs as the app user)
        │   reads: lac.core.queries ─────┐           │
        │   changes: lac.core.runner ────┼───────────┘
        ▼                                ▼
 lac.core.registry  (Action: params+validators, plan→Steps, verify→Checks, guards, cli, rollback)
        │
 lac.core.runner:  validate → guards → precheck → plan → assert no secret in argv
        │             ├─ unprivileged → LocalExecutor.run(argv, stdin)        (as the app user)
        │             └─ privileged   → sudo -n /usr/local/libexec/lac/lac-helper  (JSON on stdin)
        │                                   └─ root-owned copy of lac.core in /usr/local/lib/lac
        │                                      re-validates, re-evaluates guards, runs steps + privileged checks
        ▼
 verify (Checks against the real system) → ActionResult → AuditLog (SQLite, secrets scrubbed)
```

## Key decisions
- **One execution layer.** `lac.core.executor.LocalExecutor` is the only code that spawns processes or
  touches files; every call takes an argv list (never `shell=True`), with a fixed PATH/locale. Reads
  are traced (`trace()`) so each page can show its "data source" commands.
- **Action registry drives everything.** One `Action` definition yields: form validation, command
  preview, guards, the helper allow-list (`helper=True`), verification, educational CLI equivalent,
  audit record, rollback spec and the Command Guide cross-links.
- **Steps are either argv or internal API.** Internal-API steps (pyzipper, py7zr, hashlib, crontab
  rewrite helpers) are labelled `[internal API]` and are never presented as shell commands. The CLI a
  human would type is shown separately as the "educational CLI equivalent".
- **Privilege is decided per action/arguments** (`privileged=callable`): e.g. chmod on your own file
  runs directly, on a root-owned file through the helper.
- **Helper** (`lac/helper/lac_helper.py`, `#!/usr/bin/python3 -I`): imports only the root-owned
  library, checks `SUDO_USER` against `/etc/lac/helper.json`, accepts `ping` and `run`, rejects
  actions without `helper=True`, re-validates and re-evaluates guards (deny is final, confirm/retype must
  be presented again), logs to syslog (auth). `ping` returns `core_version` (sha256 of the core sources)
  so the UI can tell when the installed helper is outdated.
- **Rollback** (`lac.core.rollback`): network/firewall actions compute the inverse action *before*
  changing anything; after success a timer (default 60 s, persisted under the state dir, recovered on
  restart) reverts unless the user confirms.
- **Auth**: one LAC admin (scrypt n=2^15), server-side sessions (sha256 of token), HttpOnly+SameSite=Strict
  cookie, CSRF header on all mutating calls, 5 failures/15 min → 5 min lock, Host allow-list (DNS
  rebinding), CSP. The web terminal needs a one-time ticket obtained by re-entering the password.
- **Core is stdlib-only**, so the root helper never imports third-party code. pyzipper/py7zr are
  imported lazily and are used only by unprivileged archive actions (not allowed in the helper).
- **Frontend**: ES modules, no build step; `h()` hyperscript; `t()` i18n with `[en, ko]` pairs per key;
  CSS variables for light/dark; each page is lazily imported.

## Data
`~/.local/share/lac/lac.db` (audit, admin, sessions, throttling; mode 0600), `state/rollbacks/*.json`.
Configuration: `~/.config/lac/config.json` or `LAC_*` environment variables. Nothing is written to the source tree.
