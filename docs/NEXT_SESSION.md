# NEXT_SESSION — STEP 07 in progress (v1.0.1 packaging, 2026-12-11)

## 1. State
- Branch `main`, tags `v1.0.0`, **`v1.0.1`** — local only, **nothing pushed** (user decision 2026-12-11: keep the repo public,
  but do not push yet; license Apache-2.0; the user will provide a clean Ubuntu 22.04 VM).
- Release assets built locally: `dist/lac-1.0.1.tar.gz` + `dist/SHA256SUMS` (`scripts/build_release.sh 1.0.1 dist`).
- Root helper `fa40396c` = current. :8000 is still the foreground-started instance (not the user unit).

## 2. Open STEP 07 items (in order)
1. **Clean VM install test** — when the user sends IP/account: copy `dist/*` over SSH (scp), then follow docs/INSTALLATION.md
   §2–6 with `sha256sum -c`; `./install.sh --with-ansible --service`; first admin; `sudo bash scripts/setup-privileged.sh` (user runs
   it there); restart/status/logs; register DB-01 (or the VM itself) as a remote node with fingerprint comparison; one safe
   `lac-test-` action + CLI cross-check; then `./run.sh update --from` a 1.0.2 test build and `rollback`. Record in VERIFICATION
   "Clean install".
2. **Publication decision (user)** — the unpushed history contains `docs/SECURITY_ASSURANCE_REPORT.md` (internal reproduction
   details of 7 fixed issues) and the tailnet host name. Options: move the report out going forward / rewrite history before the
   first push / keep. Then push `main` + tags, create the GitHub Release v1.0.1 with the two assets, set description/topics,
   enable private vulnerability reporting. Never force-push.
3. After publication: verify `./run.sh update` against the real GitHub API (clean VM, from 1.0.1 to a later release or `--force`).

## 4. Still unverified (carried over)
Multi-node items (DNS secondary, NFS/Samba clients, bulk actions across servers — need DB-02/DB-03 IPs from the user);
reboot persistence (fstab, sysctl.d, mdadm.conf, default target, journald storage); local paths deliberately not run on the
manager (time zone, hostname, journald storage, routes, infra servers).
