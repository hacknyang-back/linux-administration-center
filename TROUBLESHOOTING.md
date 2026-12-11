# Troubleshooting

## Usage
- **"권한 필요 / Permission required" everywhere** — the root helper is not installed or the sudo rule is missing:
  `sudo bash scripts/setup-privileged.sh`, then `./run.sh status`.
- **"Helper outdated"** — the core code changed after installing the helper; re-run the setup script.
- **Forgot the LAC password** — `.venv/bin/python -m lac set-admin`.
- **Locked out after failed logins** — wait 5 minutes (5 failures / 15 min).
- **"host not allowed" (421)** — open LAC as `http://127.0.0.1:8000` or `http://localhost:8000`
  (other Host headers are rejected against DNS rebinding). From another PC use an SSH tunnel.
- **A network/firewall change reverted itself** — that's the auto-rollback: click *Keep changes* within the countdown.

- **Remote server: "Host key not trusted"** — open Servers → *Host key*, compare the fingerprint with
  `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run on the server's own console, then trust it.
- **Remote server: "Host key CHANGED"** — LAC refuses to connect. If the server was really reinstalled, re-scan and
  trust the new key; otherwise treat it as a possible man-in-the-middle.
- **Remote server: "Key rejected"** — install LAC's public key for the configured account from the local Web Terminal:
  `ssh-copy-id -i ~/.local/share/lac/ssh/id_ed25519.pub -p PORT USER@HOST` (the server asks that password once).
- **Remote change → "permission required … no passwordless sudo"** — Ansible `--become` needs `sudo` without a password
  for that account on the target (prefer a dedicated account). Nothing was changed. Read-only pages still work.
- **"not available for remote servers yet"** — that page reads local-only data; switch the target back to this server
  (sidebar server card) or use a remote-capable page (Dashboard, Services, Logs, Packages, Terminal).
- **"Ansible not installed"** — `./install.sh --with-ansible` (creates `.venv-ansible`; set `LAC_ANSIBLE` for another path).

## Install / service / update (v1.0.1)
| Symptom | Cause → fix |
|---|---|
| `공식 지원 환경은 Ubuntu 22.04 LTS (x86_64)` and install stops | other OS/arch is unverified. Use Ubuntu 22.04 x86_64, or `--unsupported-os` at your own risk (not supported) |
| `설치 실패 (line N)` during pip | no PyPI/HTTPS access or proxy. Fix network, re-run the same `./install.sh` (data/config untouched) |
| `./run.sh start` → `NOT answering` | `./run.sh logs -n 50`. Usual: port in use by a foreground `./run.sh` (stop it) or another program (`{"port": N}` in `~/.config/lac/config.json`) |
| `systemctl --user` fails: `Failed to connect to bus` | no user session (e.g. `su` / plain sudo shell). Log in as the LAC user over SSH or the desktop; for boot start run `loginctl enable-linger $USER` |
| service stops after logout | linger off → `loginctl enable-linger $USER` |
| `SHA-256 mismatch … not installed` | download corrupted or tampered: delete `~/.cache/lac/releases/X.Y.Z` and retry; never install a mismatching file |
| `… already exists — remove it first` on update | a previous attempt left `../lac-X.Y.Z`: inspect, delete it, retry |
| update says `rolled back` | new version did not answer or data counts changed; previous version and pre-update DB are back. Check `../lac-X.Y.Z` with `./run.sh logs` |
| after update: `권한 필요`, helper `current: False` | helper core changed: `sudo bash <new folder>/scripts/setup-privileged.sh` (root actions are refused until then) |
| restore an older DB | `./run.sh restore ~/.local/share/lac/backups/<dir>` (current state is saved as `before-restore` first) |
| remote server: `host key changed` / connection blocked | server reinstalled or MITM. Compare the fingerprint on the server console, then re-trust on the Servers page; never disable checking |
| remote server: `Permission denied (publickey)` | LAC key not in that account: run the `ssh-copy-id` line shown on the Servers page |

## [AI-PITFALL] entries (mistakes an AI agent is likely to make here)
- [AI-PITFALL] `zip -e` / `zip -P` create **ZipCrypto**, not AES. Use pyzipper (`WZ_AES`, 256-bit) and verify
  each member has `compress_type == 99` and the AE-x extra field 0x9901.
- [AI-PITFALL] `7z a -pPASSWORD` puts the password in argv → visible in `ps`. Use py7zr in-process.
- [AI-PITFALL] py7zr with header encryption raises `PasswordRequired` already on *open* without a password —
  treat that as "encrypted", not as an error. A wrong password with header encryption surfaces as an
  obscure `TypeError`/"Unknown field" — translate it to "wrong password or corrupted archive".
- [AI-PITFALL] gpg-agent caches symmetric passphrases: without `--no-symkey-cache` a "wrong passphrase"
  test can pass by accident. Always verify that decrypting with a wrong passphrase fails.
- [AI-PITFALL] Primary-group members are not listed in `/etc/group`; compute them from the passwd GID.
  `gpasswd -d user group` fails for a user's primary group — explain instead of failing silently.
- [AI-PITFALL] Ubuntu Desktop: netplan only renders to NetworkManager. Edit with `nmcli`, not by writing netplan YAML.
- [AI-PITFALL] Ubuntu 22.04 package for the `7z` CLI is `p7zip-full`.
- [AI-PITFALL] `df -T` and `df --output=…` are mutually exclusive (df exits with an error → empty disk list).
- [AI-PITFALL] `crontab -l -u SELF` fails for non-root users; use plain `crontab -l` for your own crontab.
- [AI-PITFALL] `sha256sum -c FILE.sha256` resolves the names inside relative to the *current directory*;
  run the check with `cwd` set to the archive's folder.
- [AI-PITFALL] Verification checks of privileged actions must run inside the helper when they read
  root-only data (`passwd -S`, `ufw status`), otherwise they "fail" for permission reasons.
- [AI-PITFALL] `pkill -f "lac serve"` from a shell whose own command line contains that text kills the shell itself.
- [AI-PITFALL] Never test firewall/network changes on `ens32`, the default route or outbound rules of the
  dev VM; use `lac-test-dummy0` and port 9999 — and never *enable* UFW on a remote VM without an SSH allow rule.
- [AI-PITFALL] `sudo -n` without a configured rule fails: don't try to bypass it. Collect root steps in
  `scripts/setup-privileged.sh` for the user to run once.

## Development
- No system git/pip at first: git was unpacked user-locally (`~/.local/bin/git`), venv created with
  `--without-pip` + get-pip.py (`install.sh` handles this).
- Port 8000 busy: `ss -ltnp 'sport = :8000'`; stop the old server.
- [AI-PITFALL] `ssh -o ControlPath=…` fails with "ControlPath too long" when the path is ≥ 108 bytes (unix socket
  limit) — deep data dirs (pytest tmp, Docker volumes) hit it. Keep sockets in `$XDG_RUNTIME_DIR/lac-ssh` or `/tmp/lac-ssh-UID`.
- [AI-PITFALL] Ansible ad-hoc `-a '{}'` (empty JSON args) fails with "has extra params" — omit `-a` when there are no args.
- [AI-PITFALL] `ansible <pattern>` with an unknown host exits **0** ("No hosts matched") — never treat rc 0 alone as
  success; LAC requires a parsed `host | SUCCESS/CHANGED =>` line.
- [AI-PITFALL] `ssh` exit 255 means the *connection* failed; don't let it read as "empty output" (e.g. "unit not found").
  `SSHExecutor` raises `RemoteError` for it.
- [AI-PITFALL] Remote servers may use a non-English locale (DB-01: ko_KR) — `stat %F`, `ls`, `ss` output gets translated and
  parsers break. SSHExecutor runs every command with `LC_ALL=C.UTF-8 LANG=C.UTF-8` like the local BASE_ENV; keep it.
- [AI-PITFALL] `ansible.builtin.command` prints `host | CHANGED | rc=0 >>` + raw output (no JSON), unlike `=> {json}` modules.
- [AI-PITFALL] The target's **sudo** messages are localized too (`sudo: 암호가 필요합니다`), and Ansible wraps them in
  `MODULE FAILURE` with the text in `module_stdout`. Don't match English "password"; a `sudo:` error on a `--become` step = no privilege.
- [AI-PITFALL] SSH/Ansible ControlMaster sessions (ControlPersist 60s) keep a process of the remote account alive, so
  `userdel` of an account LAC just logged in as fails ("currently used by process"). Kill that account's processes first.
- [AI-PITFALL] `pkill -f PATTERN` also matches the shell whose command line contains PATTERN; stop dev servers by PID.
- [AI-PITFALL] `ansible.builtin.command` with `stdin: ""` sends **no** stdin and leaves it open: `crontab -u USER -` then
  waits forever (found on DB-01: the last cron line deleted → empty crontab). An empty crontab is written as `crontab -r`;
  `command_step` asserts a non-empty stdin.
- [AI-PITFALL] Remote firewall/network changes can cut the manager's SSH (DB-01: `ufw --force enable` with default deny
  and no SSH rule → new SSH connections time out, so the verification after the change fails too). A manager-side
  timer could never send the revert; the restore must be armed on the target (`systemd-run --on-active`) before the
  change, and kept armed when the run reports a failure.
- [AI-PITFALL] `"10.255.99.2" in ip_output` also matches the broadcast `10.255.99.255` — compare full `ADDR/PREFIX`.
- [AI-PITFALL] One `pkill -u USER; sleep 1` was not always enough on DB-01 (userdel still saw a process of that user):
  loop `pkill -KILL -u USER` until it finds nothing before `userdel`.
