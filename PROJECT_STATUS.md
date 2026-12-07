# Project status

Legend: ✅ implemented and verified on this VM · 🟡 implemented, real verification still pending · ⬜ not done

The root helper is installed (`/usr/local/libexec/lac/lac-helper`, sudo rule `/etc/sudoers.d/lac-helper`) and
`scripts/verify_privileged.py` was run against it on 2026-12-04 (see VERIFICATION.md). The last core change
(ufw delete-by-spec fix) makes the installed helper **outdated** until `sudo bash scripts/setup-privileged.sh` is
re-run; the UI shows this in a banner.

| # | Area | GUI | Actions (registry) | Verified | Notes |
|---|---|---|---|---|---|
| 1 | Dashboard | ✅ | — (read) | ✅ live data, charts, light/dark, ko/en | read-only media (iso9660) use a neutral bar |
| 2 | Users | ✅ | create, modify, password (stdin), lock/unlock, delete, status | ✅ via helper (getent, id, no password in `ps`) | root/self deletion denied ✅ |
| 3 | Groups | ✅ | create, modify, delete, add/remove member, set primary group | ✅ via helper | primary-group member removal refused with explanation ✅ |
| 4 | Files & Permissions | ✅ | chmod (rwx/special/octal/symbolic), chown, chgrp, mkdir, touch, rename, delete | ✅ own files (browser e2e) · ✅ other owners via helper (chown/chmod) | stat/ls verification |
| 5 | Network | ✅ | modify (IPv4/DNS/MTU), up, down, add dummy/ethernet, delete, read netplan | ✅ dummy profile add/up/down/delete; default route unchanged | rollback for modify/up/down; default-route profile needs retype, deleting it is denied |
| 6 | Firewall | ✅ | ufw enable/disable/rule add/delete/default, nft table/rule (inet lac_filter), read all | ✅ read via helper · 🟡 rule add/delete re-run pending (helper outdated after fix) | delete-by-spec KeyError found by verification and fixed (+ test) |
| 7 | Processes & Ports | ✅ | kill (signals) | ✅ read · 🟡 kill of others' processes | |
| 8 | Services | ✅ | start/stop/restart/reload/enable/disable | ✅ on `lac-test-sleep.service` | |
| 9 | Logs | ✅ | — (read) | ✅ journalctl filters, /var/log files | |
| 10 | Packages | ✅ | install, remove(purge), upgrade, update index | ✅ read · 🟡 changes (not run: would change the system) | |
| 11 | Scheduler | ✅ | cron add/update/toggle/delete (own + other users) | ✅ own crontab (real add/toggle/delete, restored) | builder with human-readable description + next runs |
| 12 | Storage | ✅ | image create, loop attach/detach, format, mount/umount | ✅ loop image format/mount/umount/detach via helper | snap loops hidden by default |
| 13 | Encryption | ✅ | gpg encrypt/decrypt (files, folders), LUKS format/open/close/dump | ✅ GPG · ✅ LUKS on loop (wrong passphrase fails) | `--no-symkey-cache` |
| 14 | Compression | ✅ | create (zip, tar, gz, bz2, xz, 7z, zip-AES, 7z-AES), extract | ✅ all 8 formats, AES method 99, wrong password fails, zip-slip blocked | browser e2e ZIP-AES |
| 15 | Backup | ✅ | create, verify, restore | ✅ | sha256 sidecar + manifest |
| 16 | Integrity | ✅ | hash, compare, baseline create/check | ✅ incl. tamper detection | |
| 17 | Command Guide | ✅ | — | ✅ | ~50 curated commands, linked to actions; masonry layout |
| 18 | Audit | ✅ | — | ✅ entries, detail view, no secrets stored | |
| — | Web Terminal | ✅ | — | ✅ ticket requires password (test); PTY as app user | xterm colours come from `--term-*` tokens; interactive use not screenshot-tested |
| — | TUI (Textual) | ✅ | reuses Runner | ✅ headless pilot: preview → run → audit | |
| — | Auto-rollback | ✅ | network/firewall | ✅ network.up on dummy reverted after 6 s | firewall rollback not separately run |
| — | Privileged helper | ✅ | — | ✅ installed and used | needs re-install after every `lac/core` change |
| — | UI design system | ✅ | — | ✅ 20 pages × ko/light, en/dark, 390 px; login; nav rail; mobile drawer | see `docs/DESIGN.md` |

Tests: `pytest` 50 passed · i18n 0 missing keys · screenshots 20 pages × (ko light, en dark) + 390 px, 0 JS errors ·
browser e2e ✅ · unprivileged verification 22/22 · privileged verification 28/28 (users, services, network,
auto-rollback) + 9/9 (storage, LUKS).

## Next steps
1. User re-runs `sudo bash scripts/setup-privileged.sh` (helper outdated after the firewall fix), then
   `.venv/bin/python scripts/verify_privileged.py --only firewall`. This also removes the `allow in 9999/tcp`
   test rule that may remain in `/etc/ufw/user.rules` from the interrupted run (UFW is inactive, so it has no effect).
2. Optional: screenshot the interactive web terminal session and modal/drawer states in both themes.

## 2026-12-07 배포 검수

Ubuntu 22.04 Desktop용 포그라운드 실행 방식을 유지하고 일반 사용자 실행, loopback 바인딩, 포트 범위와 충돌 처리를 보강했다. 브라우저 최초 설정과 관리자 복구, 세션 폐기, 터미널 재인증, 재설치 후 기존 설정·계정·기록 보존을 점검했다. 새 로컬 clone과 이전 VM 기록의 검증 범위는 [검증 기록](VERIFICATION.md)에 구분했다. 공식 저장소에서의 최종 설치 검증은 공개 커밋 게시 후에 수행해야 한다.
