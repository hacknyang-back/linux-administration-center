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
  **Remote targets (Phase 4):** the timer cannot live on the manager — a firewall/network change may cut the very SSH
  connection the manager would use to revert. The runner therefore arms the restore ON THE TARGET first:
  `systemd-run --unit=lac-rollback-<id> --on-active=<N>s -- <restore argv>` (Ansible `command` module, `--become`),
  then runs the change. Keep = `systemctl stop <unit>.timer`, revert now = `systemctl start <unit>.service` (both on
  the target); no answer = the target's systemd runs the restore by itself. The manager only records the item
  (`state/rollbacks/<id>.json` with `remote`, `unit`); it is kept even when the run "fails" (a change that cuts SSH
  looks like a failed verification) and dropped 30 s after the deadline. The restore plan must be argv-only without
  stdin (several steps are joined into one `sh -c "a && b"` of `shlex`-quoted argv); otherwise the action is
  `unsupported` remotely. The preview shows the arm step first.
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

## Phase 4 — central management of remote servers (2026-12-09)

```
 Browser ── X-LAC-Target: local | <server id> ──► lac.web (middleware)
                                                   │  remote target + path not in REMOTE_OK → 409 target_unsupported
                                                   │  unknown id → 404
            ┌──────────────────────────────────────┴───────────────────────────┐
            ▼ local                                                             ▼ remote
   LocalExecutor (unchanged)                                   SSHExecutor(server)  ── same interface as LocalExecutor
   Runner(local) → helper for root                               run(argv) = ssh -F /dev/null -i KEY -o BatchMode=yes
                                                                   -o StrictHostKeyChecking=yes -o UserKnownHostsFile=LAC
                                                                   -o ControlMaster/ControlPersist … -- host 'quoted argv'
                                                                 read_text/stat/list_dir/exists/access/uname/loadavg
                                                                   = remote commands (head, stat -c, find -printf, test…)
                                                               Runner(remote, manager=LocalExecutor)
                                                                 validate/guards/precheck/verify → SSHExecutor (the target)
                                                                 steps = Action.remote(args, ctx) → Ansible ad-hoc:
                                                                   ansible NAME -i inventory.ini -m MODULE -a JSON [--become]
                                                                   (runs on the manager via LocalExecutor, ANSIBLE_CONFIG)
                                                                 outcome: CHANGED → success · SUCCESS(changed=false) → no_change
                                                                          FAILED "Missing sudo password" → permission_required
                                                                 cli_equivalent = the local plan's argv (educational, not run)
                                                                 ActionResult.target = server name → audit.target
```

### Execution Router
There is no separate router class: the router is `ex_for(request)` / `runner_for(request)` in `lac/web/app.py`,
driven by the target header. A remote `Runner` gets the `SSHExecutor` as `executor` (everything that *reads* the
target) and the `LocalExecutor` as `manager` (runs the `ansible` process). Pages and the TUI keep calling the same
Runner API. Remote steps never use the manager's root helper (`SSHExecutor.helper_available()` is False).

### Inventory (`lac/core/inventory.py`)
* Table `servers` in `lac.db`: name, host, port, user, role (free text, upper-case; becomes the Ansible group), note,
  `host_keys` (trusted known_hosts lines), status (`new`, `ok`, `auth_failed`, `unreachable`, `host_key_unknown`,
  `host_key_changed`, `ssh_error`), `status_detail`, `checked_at`, `last_ok_at`, `become` (passwordless sudo yes/no),
  `ansible` (ok/failed/missing), cached `facts` + `facts_at`.
* Generated under DATA_DIR (0600 files, 0700 dirs): `ssh/id_ed25519` (LAC key, created on request with `ssh-keygen`),
  `ssh/known_hosts` (only trusted keys), `ansible/inventory.ini`, `ansible/ansible.cfg` (key, known_hosts, strict host
  key checking, `home`/`local_tmp` inside DATA_DIR). ControlMaster sockets live in `$XDG_RUNTIME_DIR/lac-ssh`
  (or `/tmp/lac-ssh-UID`, owner + 0700 checked) because unix socket paths must stay < 108 bytes.
* Editing host/port forgets the trusted host key and resets the status: a new address is a new machine until tested.

### Trust and authentication
* Host key: `ssh-keyscan` → fingerprints shown → admin compares with `ssh-keygen -lf` **on the server console** →
  trust request carries the approved fingerprints → LAC re-scans and stores only keys that still match (409 otherwise).
  A changed key makes every ssh call fail (`host_key_changed`); there is no automatic re-trust.
* Authentication: LAC's own ed25519 key only (`IdentitiesOnly`, `BatchMode`, `-F /dev/null` ignores ~/.ssh/config).
  No passwords are stored or sent; the key is installed with `ssh-copy-id` from the local Web Terminal.
* Privilege on the target: the configured account's **passwordless sudo**, used by Ansible `--become`. The connection
  test records whether it exists (`sudo -n true`); without it remote changes stop with `permission_required`.
* SSH failures (exit 255 + ssh client message) raise `RemoteError(kind)` instead of looking like empty command output;
  the web layer turns it into 502 `remote:<kind>`, the Runner into a failed result with the ssh step shown.

### Connection test (`remote.test_server`)
Real steps, all shown and audited (`area=servers`, `target=<name>`): `ssh … id -un` (must equal the configured
account), `ssh … sudo -n true`, `ansible NAME -m ansible.builtin.ping`, then facts through the same query code as the
local dashboard (`QS.static_info`, `meminfo`, `disks`, `services_status`, a 1-second `/proc/stat` CPU sample, `ip -br addr`).
Facts are cached with their timestamp; the Servers page labels them "last good data" when the latest test failed.

### Which areas follow the target (Phase 4 P1)
| Area | Remote read | Remote change |
|---|---|---|
| Dashboard | ✅ (per-target sampler, sampled on each poll; no background thread) | service quick actions |
| Services | ✅ list, detail, unit logs | start/stop/restart/reload/enable/disable via `ansible.builtin.systemd_service` (`--become`) |
| Logs | ✅ journal, /var/log files | — |
| Packages | ✅ installed, search, upgradable, info | install/remove/update index via `ansible.builtin.apt` (`--become`) |
| Files (actions only) | — (explorer page is local only) | `file.mkdir`, `file.chmod` (non-recursive) via `ansible.builtin.file`, `--become` only when needed |
| Web Terminal | `ssh -tt` PTY to the target, same ticket/password re-auth, audited with target | — |
| Everything else | 409 → the UI shows "not available for remote servers yet" with a switch-to-local button | `unsupported` |

### Phase 5 / 6 compatibility (prepared, not implemented)
* `Settings.allowed_hosts` (config file) extends the Host allow-list (e.g. a Tailscale Serve name); the terminal
  WebSocket accepts `https://<allowed host>` origins. Binding stays 127.0.0.1 — Tailscale Serve proxies to it.
  Still to do for Phase 5: `Secure` cookie when served over HTTPS, proxy header handling, mobile pass of the new pages.
* Everything remote-related derives from `data_dir` (inventory, key, known_hosts, ansible cfg/home/tmp) and
  `ansible_bin` (`LAC_ANSIBLE`); nothing is written to the source tree. A container mounts DATA_DIR as a volume and
  receives the SSH key at runtime — the image never contains it.
* Docker Manager mode: the container's `LocalExecutor` would manage the container, not the host. In that mode the host
  must be registered as a remote server (SSH), and local-only pages must be disabled — to be designed in Phase 6.
