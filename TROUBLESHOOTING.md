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
