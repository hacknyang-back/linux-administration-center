# Verification log

Environment: Ubuntu 22.04.5 (kernel 6.8.0-149), Python 3.10.12, 2026-12-04.
Only `lac-test-*` objects were created; all were removed afterwards (crontab restored to "no crontab").

## Automated
| What | Command | Result |
|---|---|---|
| Unit/integration tests | `.venv/bin/python -m pytest -q tests` | 50 passed |
| i18n completeness | `python3 scripts/check_i18n.py` | 558 keys, 0 missing |
| All pages render, no JS errors | `NARROW=1 scripts/screenshots.py` (20 pages × ko/light, en/dark; 390 px) — re-run after the design-system change | 0 errors |
| Navigation | Playwright: 390 px menu opens the drawer with backdrop, Esc closes it; 1440 px menu collapses to the 64 px rail and persists (`localStorage lac.nav = rail`) | pass |
| Browser e2e: chmod via explorer | `scripts/e2e_ui.py` (now creates and removes its own `/tmp/lac-test-ui` fixture) | success, `stat` shows 0640; repeat run → `no_change` |
| Browser e2e: ZIP-AES via compression page | `scripts/e2e_ui.py` | success; `compress_type == 99` (WinZip AES) for every member |
| Real unprivileged actions | `scripts/verify_unprivileged.py` | 22/22 success + verified (files, archives, gpg, backup, integrity, cron) |
| TUI | Textual pilot (headless) | preview shows `# useradd …`; run → `permission_required`, audit #1 |

## Security checks
- Secrets: `assert_no_secret_in_argv` blocks any step whose argv contains a secret (test); passwords go to `chpasswd`/gpg/cryptsetup via stdin; py7zr/pyzipper in-process. Audit rows contain no secret (web test).
- gpg: `--no-symkey-cache`; verification decrypts with a *wrong* passphrase and requires failure (passes).
- Web: 401 without session; 403 without CSRF; Host allow-list → 421 for foreign Host; CSP/X-Frame-Options; login throttling → 429; terminal ticket requires password (403 on wrong).
- Helper protocol (unprivileged dev mode): unknown action rejected, non-helper action (`archive.create`) rejected, invalid args rejected, `user.delete root` denied even with confirm.
- Bind: 127.0.0.1:8000 only.

## Privileged verification (root helper installed, 2026-12-04)
`sudo bash scripts/setup-privileged.sh` was run by the user (without `--dev`). Then
`.venv/bin/python scripts/verify_privileged.py`:

| Section | Result | Observed |
|---|---|---|
| users & groups | ✅ | getent/id after each change; password **not** visible in `ps axww`; primary-group removal refused; deleting `root` / the app user denied; chown/chmod of a file owned by `lac-test-u1` via helper |
| services | ✅ | `lac-test-sleep.service` start/restart/enable/disable/stop, `systemctl is-active` = inactive at the end |
| network | ✅ | dummy profile `lac-test-dummy0` add/up/down/delete; `ip route show default` unchanged |
| auto-rollback | ✅ | `network.up` with a 6 s rollback, not confirmed → reverted (device inactive again) |
| storage | ✅ | 64 MB loop image: attach, mkfs.ext4, mount, umount, detach |
| LUKS | ✅ | luksFormat on the loop device; wrong passphrase fails; open → `/dev/mapper/lac-test-crypt` exists; close |
| firewall | 🟡 | `firewall.read` via helper ✅. `firewall.rule_delete_spec` crashed with `KeyError: 'comment'` → fixed in `lac/core/actions/firewall.py` + regression test. The fix changes `core_version`, so the helper must be re-installed before the firewall section can be re-run |

Totals: 28/28 (users, services, network, auto-rollback) and 9/9 (storage, LUKS) after fixing script bugs.

Issues the first real run exposed (all fixed):
- `verify_privileged.py` called `network.up/down` and `storage.umount` without the confirmation their guards
  require (→ `confirmation_required`, nothing executed); `rb.history` is a list, not a method.
- The cleanup loop stopped at the first exception, leaving test objects behind; each cleanup now runs in its own
  `try`. The user-private group `lac-test-u1` is orphaned after `user.set_primary_group` and is now deleted too.
- Leftovers from the interrupted run (user, groups, dummy profile, mount, loop device) were removed through the
  helper with the original core restored (so the installed helper still matched); `getent`, `nmcli`, `findmnt`
  and `losetup` show no `lac-test` objects. Possibly remaining: the UFW rule `allow in 9999/tcp` in
  `/etc/ufw/user.rules` (unreadable without root; UFW inactive). Removed by re-running
  `scripts/verify_privileged.py --only firewall` after re-installing the helper.

## Temporary dev sudo rule
`/etc/sudoers.d/90-claude-dev` exists only if the setup script was run with `--dev`. Status at this time:
not present (setup was run without `--dev`; `/etc/sudoers.d` contains only `README` and `lac-helper`). The app itself only needs `/etc/sudoers.d/lac-helper`.
Removal command (if it was created): `sudo rm -f /etc/sudoers.d/90-claude-dev /usr/local/sbin/lac-dev-reinstall-helper`

## 공개 후보 재검수 (2026-12-07)

Ubuntu 22.04.5, Python 3.10에서 운영 DB와 분리한 데이터 디렉터리로 확인했다. GitHub의 대상 저장소를 실제 clone했을 때 브랜치와 파일이 없었다. 아래 설치 검증에는 공개용 파일만 담은 **별도 로컬 Git 저장소에서 clone한 사본**을 사용했다.

| 검수 항목 | 이번에 관찰한 결과 |
|---|---|
| 설치와 기동 | 빈 가상환경에 일반 설치 스크립트로 의존성 설치. pip check 통과. 기본 127.0.0.1:8000에서 최초 설정 화면을 열고 브라우저로 관리자 생성 |
| 충돌과 재시작 | 실행 중 같은 포트로 두 번째 기동 시 오류와 대체 포트 지정법 출력. Ctrl+C 종료 후 설치 스크립트 재실행. config.json에 지정한 별도 포트로 재기동. 계정으로 다시 로그인하고 기존 감사 기록 4건 확인 |
| 인증·터미널 | 브라우저에서 비밀번호를 다시 입력해 PTY 시작 배너 수신. 로그아웃 후 사용자 조회 API의 HTTP 401 확인 |
| 실제 변경 | 브라우저에서 chmod 후 실제 파일 모드 0640 확인. ZIP AES 생성 후 모든 항목에서 압축 방식 필드 99 확인. 임시 원본의 tar 백업·체크섬 검증·복원 후 원본과 바이트 일치. 원본을 바꾸자 기준선 검사 실패 |
| 화면 | 20개 페이지를 한국어 라이트 1440px, 영어 다크 1440px, 한국어 라이트 390px에서 촬영. JS 및 콘솔 오류 0건. README에는 호스트 정보가 보이지 않는 대시보드와 가이드 일부를 수록 |
| 권한 헬퍼 | 기존 설치의 ping 성공, 코어 버전 불일치 확인. 운영 헬퍼 설치와 시스템 계정·방화벽·패키지 변경은 이번 실행에서 제외. 상단의 특권 작업 결과는 이전 개발 VM 기록 |
| 회귀 검사 | pytest 51개 통과. i18n 593개 사용 키 중 누락 0개. 기존 개발 이력의 내부 주소를 확인하고 공개용 트리에서 제거. 테스트용 암호 문자열은 운영 인증 정보와 독립적 |

새 clone 검증은 같은 Ubuntu 호스트에서 진행했다. OS 기본 패키지가 빠진 VM에서의 apt 설치, 공개 원격 커밋에서 시작하는 설치, 다른 Ubuntu 버전은 별도 검증 대상이다.

## Phase 4 P1 — remote servers (2026-12-09)

Environment: dev-linux-01, Ubuntu 22.04.5, kernel 6.8.0-149, Python 3.10.12, OpenSSH client/server 8.9 (Ubuntu),
ansible-core 2.17.14 in `.venv-ansible`. The running LAC on 127.0.0.1:8000, its data dir, the system sshd, `~/.ssh`,
network and the root helper were not changed.

**Target used:** a throwaway, non-root `sshd` on 127.0.0.1 (random port in pytest; 2222 for the browser run) with its
own host key and authorized_keys under a temp/scratch directory. It is real OpenSSH + real Ansible + the real Ubuntu
userland, but **the same machine** — it is not a second server. No real remote node has been registered yet.
That target has no passwordless sudo for `guru`, so privileged remote success paths are not verified.

| What | How | Result |
|---|---|---|
| Regression | `pytest -q tests` | 54 passed (51 existing + 3 new) |
| Validation | `test_validate_server_rejects_injection_and_reserved` | `-oProxyCommand=…` host, `-l` user, reserved name, bad port rejected |
| Fingerprint | `test_fingerprint_matches_ssh_keygen` | equals `ssh-keygen -lf` |
| End-to-end over real SSH | `test_remote_flow_over_real_ssh` | register → status `new`; key created; test before trust → `host_key_unknown` (refused); wrong fingerprint → 409; trust → test `ok`, facts hostname = real hostname, Ansible ping ok |
| Target routing | same test | `/api/users` with remote target → 409; unknown id → 404; `/api/dashboard`, `/api/services` data sources are `ssh -p … user@127.0.0.1 '…'` |
| Remote change + verification | same test | `file.mkdir` via `ansible.builtin.file` → success, verified by `stat` over SSH, directory exists; `file.chmod 0750` → success, mode really 0750; `chmod u+x` again → `no_change` (Ansible changed=false), verified |
| Remote privilege missing | same test | `service.restart cron.service` → `permission_required`, step shows `--become`, message: no passwordless sudo, nothing changed |
| Not remote-capable action | same test | `user.create` preview on remote → refused (never runs locally) |
| Audit | same test | latest row `target = lac-test-loop`, action `file.chmod` |
| Browser e2e (Playwright, dev instance :8010, scratch data dir) | key → add server → host key modal (checkbox required) → trust → test (banner "성공", sudo not available) → select target → remote dashboard (hostname, SSH data sources) → services preview shows `ansible … ansible.builtin.systemd_service … --become` + educational `sudo systemctl restart …` → Users page shows "not available for remote servers" → remote terminal: `echo $SSH_CONNECTION` shows `127.0.0.1 … 2222`, `vi` opened (34 `~` lines) and quit | all steps pass, 0 JS errors |
| Screens | `NARROW=1 scripts/screenshots.py` on the dev instance (now 21 pages incl. Servers) | 63 screenshots, 0 JS errors; servers page checked in ko/light, en/dark, 390 px |
| Local regression | `scripts/verify_unprivileged.py` | 22/22 success + verified |

Not verified (and why): a second physical/virtual machine (no address/account provided); `auth_failed` and
`unreachable` classification on a real network (covered by code paths, not observed); privileged Ansible success paths
(service/package changes) — need a node whose account has passwordless sudo; multi-server bulk run with >1 server;
Tailscale/Docker (not in this phase). The installed root helper is now outdated (core changed) until the user re-runs
`sudo bash scripts/setup-privileged.sh`; `verify_privileged.py` was not re-run.

## Phase 4 P2-1 — remote users/groups/files/processes (2026-12-09)

Two different targets, kept apart:

**1. Real remote node DB-01 (192.168.111.20, Ubuntu, account `guru`, passwordless sudo) — read-only.**
Only queries and action *previews* (validation + guards + plan, nothing executed). No MariaDB/Galera, package, user,
network, firewall or disk change was made on DB-01. Run with the core directly (same code as the API routes):

| Check | Command shown (data source) | Result |
|---|---|---|
| hostname | `ssh -p 22 guru@192.168.111.20 hostname` | `db-01` (not the manager) |
| users | `… 'getent passwd'`, `'head -c … /etc/login.defs'` | 51 accounts |
| lock status (root read) | `ssh -p 22 guru@192.168.111.20 'sudo -n -- passwd -S -a'` | success (`root locked`, …) |
| groups | `… 'getent group'` | 78 groups |
| file listing / detail | `… 'stat -L -c … -- /etc'`, `find … -printf`, `stat`/`ls -ld`/`getfacl` | 230 entries in /etc; `/lib → usr/lib` shown as link-to-dir. **First run failed** (Korean locale: `stat %F` = "디렉터리") → fixed with `LC_ALL=C.UTF-8`, re-run OK |
| processes | `… 'ps -eo … --sort=-pcpu'` | 299 processes, `mariadbd` present |
| ports (root read) | `… 'sudo -n -- ss -H -tulpn'` | 11 listening sockets incl. 3306, with process names |
| preview `group.create lac-test-preview` | `ansible DB-01 … -m ansible.builtin.group … --become` | ok; CLI equivalent `sudo groupadd -- lac-test-preview`; **not run** |
| preview `file.chown /tmp root` | `ansible DB-01 … -m ansible.builtin.file … --become` | ok; **not run** |
| preview `user.create` | — | refused: not available for remote servers (never runs locally) |

**2. Isolated test target — loopback sshd on dev-linux-01 (same machine, non-root sshd, account without NOPASSWD sudo).**
Success paths of *changes* are verified only here, not on DB-01.

| What | Result |
|---|---|
| `pytest -q tests` | 55 passed (adds `test_ansible_outcome_command_form`; `test_remote_flow_over_real_ssh` extended) |
| Remote reads over SSH | `/api/users` (`passwd -S` via `sudo -n` → not permitted here, list still shown), `/api/groups`, `/api/files`, `/api/files/detail`, `/api/processes`, `/api/ports`: every data source starts with `ssh ` |
| `storage.read_ports` preview | planned `ssh … 'sudo -n -- ss -H -tulpn'`, privileged=true |
| `group.create` / `group.remove_member` previews | `ansible.builtin.group … --become` / `ansible.builtin.command`; CLI `sudo groupadd -- …` |
| `file.chgrp` to a group the account belongs to | `ansible.builtin.file` without `--become` → success, verified by `stat` over SSH |
| `process.kill` of an orphaned `sleep` owned by the account | `ansible.builtin.command argv=[kill,-s,TERM,PID]` → success, verified (`/proc/PID` gone) |
| Non-remote page | `/api/network` with remote target → 409; browser shows "not available for remote servers" |
| Browser e2e (Playwright, dev :8010) | Users / Groups / Files & Permissions / Processes on the remote target render rows with `ssh …` data sources; Network page shows the unsupported notice; terminal + `vi` still OK; 0 JS errors |

Not verified: privileged change success paths (group create/delete/members, chown, service/package) on any node — the
loopback account has no passwordless sudo and DB-01 is read-only by instruction. After the core change the installed
root helper is outdated again until `sudo bash scripts/setup-privileged.sh` is re-run; local privileged actions are
refused (not silently run) meanwhile.

## Phase 4 P2-2 — real changes on DB-01 (2026-12-09)

Target: **DB-01** (192.168.111.20, Ubuntu 22.04.5, ko_KR locale, account `guru` with passwordless sudo) — a reusable LAC
test VM (REQUIREMENTS_PHASE4_6 §12). Manager: dev-linux-01 (not changed). Command:
`.venv/bin/python scripts/verify_remote.py DB-01` — goes through the HTTP API with a scratch data dir (own admin and
audit DB; the LAC key is symlinked, host keys are trusted only if the scan matches the fingerprints the admin already
trusted). Fixture steps without a LAC action (test unit file, no-sudo account's authorized_keys, a sleep process,
final rm of the test dir) run over the same SSH connection and are printed as `FIXTURE`.

Final run, verbatim summary (`OK` = status as expected and, for success/no_change, verification not failed):

```
connection test: ok become=yes ansible=ok
OK   group.create                                    success              verified=True audit=4
OK   group.create           (exists → validation)    invalid              verified=None audit=None
OK   group.modify           gid 45101                success              verified=True audit=5
OK   group.modify           (again)                  no_change            verified=None audit=6
OK   group.create                                    success              verified=True audit=7
OK   user.create                                     success              verified=True audit=8
OK   user.modify            shell+comment            success              verified=True audit=9
OK   user.modify            (again)                  no_change            verified=None audit=10
OK   user.lock              passwd -S via sudo -n    no_change            verified=True audit=11
OK   group.add_member                                success              verified=True audit=12
OK   group.add_member       (again → precheck)       no_change            verified=None audit=13
OK   group.remove_member                             success              verified=True audit=14
OK   group.modify           rename → g3              success              verified=True audit=15
OK   file.mkdir                                      success              verified=True audit=16
OK   file.chmod                                      success              verified=True audit=17
OK   file.chmod             (again → Ansible changed=false) no_change            verified=None audit=18
OK   file.chgrp             (not a member → --become) success              verified=True audit=19
OK   file.chown                                      success              verified=True audit=20
OK   file.chown             (recursive → refused)    invalid              verified=None audit=None
OK   service.start                                   success              verified=True audit=21
OK   service.start          (again)                  no_change            verified=None audit=22
OK   service.restart                                 success              verified=True audit=23
OK   service.enable                                  success              verified=True audit=24
OK   service.disable                                 success              verified=True audit=25
OK   service.stop                                    success              verified=True audit=26
OK   package.install        hello                    success              verified=True audit=27
OK   package.install        (again)                  no_change            verified=True audit=28
OK   package.remove         hello                    success              verified=True audit=29
OK   package.install        (Ansible FAILED)         failed               verified=None audit=30
OK   process.kill                                    success              verified=True audit=31
connection test (no key yet): auth_failed
connection test (key added): ok become=no
OK   service.restart        (no sudo)                permission_required  verified=None audit=36
OK   group.create           (no sudo)                permission_required  verified=None audit=37
connection test on closed port: unreachable
OK   user.delete                                     success              verified=True audit=40
OK   user.delete                                     success              verified=True audit=41
OK   group.delete                                    success              verified=True audit=42
OK   group.delete                                    success              verified=True audit=43
   leftovers (users, groups, units, dir): ['0', '0', '0', 'nodir']
audit: 34 audited runs, rows match action/status/target: True; targets ['DB-01', 'DB-01-lac-test-ns']
41/41 checks OK  (scratch data dir /tmp/lac-test-remote-ozw4fp6j)
```

History of this run (not hidden): first run 34/41 — script expectations (`user.lock` on a password-less account is
already `L` → `no_change`; missing `confirm` for guarded calls), cleanup blocked by the no-sudo account's SSH
ControlMaster session (`userdel: … currently used by process`), and a **real bug**: the target's sudo error is localized
(`sudo: 암호가 필요합니다`), so missing privilege showed as `failed` instead of `permission_required`. Fixed in the runner
(locale-independent `sudo:` on a `--become` step) and `ansible_outcome` (includes module_stdout/stderr); re-run 41/41.

Browser (Playwright, dev instance :8010 on the scratch data dir, target DB-01): Groups → Create group `lac-test-gui` →
preview → run → result shows the real `ansible DB-01 … -m ansible.builtin.group … --become`, Ansible `CHANGED` output,
check `getent group lac-test-gui` passed, educational `sudo groupadd -- lac-test-gui` marked not executed, audit #44;
Audit page row shows target DB-01 (privilege label fixed from "helper" to `sudo (--become)` for remote rows). The group
was deleted afterwards (`group.delete` → success, verified). 0 JS errors.

After the run: `getent passwd|group` has no `lac-test-*` on DB-01, no lac-test unit, no `/tmp/lac-test-remote`, `hello`
not installed, `mariadb` still active with 3306 listening.

Regression on the manager: `pytest -q tests` 55 passed · i18n 0 missing · `verify_unprivileged.py` 22/22 · TUI import OK.
Local privileged regression after the user re-ran `sudo bash scripts/setup-privileged.sh` (helper `f4229632…`, current):
`verify_privileged.py --only users,services,firewall,storage,luks` → **37/37 OK** (the `failed` lines are the intended
negative cases: deny guards, primary-group removal, wrong LUKS passphrase); no lac-test leftovers, default route on ens32
unchanged. `network` and `auto-rollback` sections were not run (they create dummy NM profiles on the manager).

## Phase 4 P2-3 — remote scheduler, storage, firewall, network with on-target rollback; topology (2026-12-09)

Target: **DB-01** (reusable LAC test VM). Manager dev-linux-01 not changed. Same command as P2-2:
`.venv/bin/python scripts/verify_remote.py DB-01` (scratch data dir, `rollback_seconds = 60`). Result:
**82/82 checks OK**, audit 59 rows match action/status/target, leftovers (users, groups, units, dir, loops, cron lines) all 0.

What the new sections did on DB-01 (excerpt of the run log):
```
== scheduler      cron.add / add (other user → --become) / toggle / update / delete / delete (other user)  success, verified
                  crontab of guru restored exactly: True · cron.add (no such user) → invalid
== storage        image_create, loop_attach, format ext4, mount, umount, loop_detach  success, verified
                  format while mounted → failed (deny) · format /dev/sda (OS disk) → failed (deny)
== firewall       rule_add 9999 → keep: armed on target (unit lac-rollback-…, 60s, timer listed), keep = systemctl stop …timer,
                     after the deadline the rule is still there and the timer is gone
                  rule_add 9998 → revert now (systemctl start …service): rule removed on target
                  rule_add 9997 → no answer: the node's own timer removed the rule
                  nft_rule_add → keep; nft_table_delete
== management cut firewall.enable (default deny, no SSH rule) → failed / verified=False, rollback still armed;
                  verification over SSH right after the change: 'mux_client_request_session: read from master failed:
                  Broken pipe' (the manager's SSH was cut) and it only got an answer after the node's timer ran:
                  'Status: inactive'; after the deadline a new SSH connection works (rc=0), UFW inactive
== network        (dummy profile lac-test-dummy0 only) add, up → keep, modify 10.255.99.1→.2/24 → no answer:
                  the node restored 10.255.99.1/24 by itself; delete; down of the deleted profile → invalid;
                  default route on the node unchanged (via 192.168.111.2 dev ens32)
```
A separate manual probe (Ansible ad-hoc, same arm-then-change order, 40 s timer) showed the cut directly: after
`ufw --force enable` a new SSH connection to DB-01 timed out (exit 124); after 40 s the node's timer had run
`ufw disable` and SSH worked again ("상태: 비활성").

Not verified: rollback on a *real* interface (ens32) — deliberately not attempted, only the dummy profile; remote LUKS
open/format (no remote plan); multi-server runs (DB-02/DB-03 not registered).

Topology (browser, Playwright on a scratch instance :8010 with DB-01 registered twice, as DB and as WEB):
Client→DB-01:80 `Connection refused` (no web server on DB-01) shown red; DB-01→DB-01:3306 reachable, shown green;
untested links dashed. ko/light, en/dark, 390 px; DB-01-targeted firewall/network/scheduler/storage pages show
`ssh -p 22 guru@192.168.111.20 …` data sources; 0 JS errors.

Regression on the manager: pytest 59 passed · i18n 0 missing · `verify_unprivileged.py` 22/22 · TUI import OK.
`lac/core` changed → the root helper is outdated again; `verify_privileged.py` must be re-run after
`sudo bash scripts/setup-privileged.sh`.

## Phase 5 — Tailscale Serve (2026-12-09)

Setup and design: `docs/PHASE5_TAILSCALE.md`. State on dev-linux-01: `tailscale serve status` →
`https://dev-linux-01.TAILNET.ts.net (tailnet only) |-- / proxy http://127.0.0.1:8000`; Funnel not enabled; LAC still
bound to `127.0.0.1:8000`.

Reported error: `{"detail":"host not allowed"}` at the Tailscale URL. Cause: `~/.config/lac/config.json` did not exist,
so only 127.0.0.1/localhost were allowed. Fix: that file with `allowed_hosts: ["dev-linux-01.TAILNET.ts.net"]` (0600).

Real LAC on :8000 after restart (admin, lac.db, SSH key, Ansible inventory, server DB-01 kept; DB backed up first to
`lac.db.bak-20261209-155747`):
```
http://127.0.0.1:8000/api/session                   → 200 {"authenticated":false,"setup_required":false,…}
http://localhost:8000/api/session                   → 200
https://dev-linux-01.TAILNET.ts.net/api/session  → 200
Host: evil.example                                  → 421 host not allowed
Host: x.TAILNET.ts.net (same tailnet, not listed)→ 421 host not allowed
```
Full flow over the real Tailscale HTTPS path (Playwright on the manager, which is in the tailnet). The admin password
of the real LAC is not known to the agent, so for ~2 minutes a scratch LAC (own data dir, own admin) was served on
:8000 behind the same Serve, then the real LAC was started again:
```
                          desktop 1440×900        Galaxy S24 viewport 384×832 (mobile, touch)
login (HTTPS)             ok                      ok
session cookie            HttpOnly, Strict, Secure HttpOnly, Strict, Secure
GET /api/dashboard        200                     200
POST without CSRF header  403                     403
POST with a wrong CSRF    403                     403
web terminal (wss://…)    `echo lac-ts-$((6*7))` → lac-ts-42 (both)
JS errors                 0 (the 4 console lines are the deliberate 403 requests)
```
Before the Secure-cookie change the same run showed `secure=False`. A WebSocket upgrade without a session is refused
(403) for both the allowed and a foreign Origin; the authenticated foreign-Origin case is covered by the code path
(`origin not in (http://host, https://host)`), not by a separate live test.
Automated: pytest 61 passed (new `test_tailscale_host_allowed_only_when_configured_and_secure_cookie`; tests now set
`LAC_CONFIG` to a temp file so the user's real config is never read).

**Physical Galaxy S24 — verified by the user (reported 2026-12-09, not observed by the agent):** HTTPS login at
`https://dev-linux-01.TAILNET.ts.net` with the real admin account, then the Dashboard, Processes and Audit pages
loaded on the phone. Not reported (so not claimed): web terminal and change actions on the physical device.

## Storage: RAID (mdadm) + LVM on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_volumes.py DB-01` — **49/49 checks OK** (re-run after the mdadm fix below; first run 40/40), audit rows match action/status/target (DB-01).
Only `/tmp/lac-test-vol-*.img` loop devices; everything removed afterwards (md90 0, loops 0, mount point gone).

| Criterion | What ran on DB-01 | Result |
|---|---|---|
| 1. CLI → GUI | `mdadm --create /dev/md90 … --run loopA loopB` over plain SSH (FIXTURE) | md90 raid1 `[2/2] [UU]` with both members in `/api/storage/volumes` |
| | `lvcreate -n lac-test-cli -L 12M lac-test-vg` over SSH | listed next to the GUI-made LV |
| 2. GUI changes | `package.install mdadm lvm2`, `raid.fail/remove/add`, `lvm.pv_create` on md90, `vg_create`, `lv_create`, `storage.format`, `storage.mount`, `lvm.lv_extend +24M --resizefs`, all removals | success + verified (`/proc/mdstat`, `sudo -n pvs/vgs/lvs`, `findmnt`, `mdadm --examine`) |
| 3. Relations | API returns md90 members → PV md90 → VG → LV → ext4 at `/mnt/lac-test-vol` | chain present; browser check below |
| 4. Failure / recovery | `raid.fail` | degraded `[2/1] [U_]`, member flagged faulty |
| | `raid.remove` + `raid.add` | `recovery = 43.9%` seen, then `[2/2] [UU]` with the new member |
| | online grow | df 35 094 528 → 60 260 352 bytes, test file intact |
| Guards | `raid.create` with `/dev/sda` | invalid: on the system disk |
| | `raid.add` of an existing member | invalid: in use (/dev/md90) |
| | `lvm.lv_remove` of a mounted LV | refused by the LAC guard before `lvremove` ran (fixed: the guard looked up `/dev/VG/LV`) |

Browser (scratch LAC :8010, Playwright, DB-01 target, CLI-built md91 → VG → LV mounted): RAID · LVM tab shows md91, the
VG, the LV with ext4 → `/mnt/lac-test-ui`, data source `ssh -p 22 …`; after `mdadm --fail` on the CLI it shows
"Degraded" and the faulty member (ko light 1440, en dark 1440, ko 390 px); 0 JS errors. Local view: mdadm/lvm2 not
installed → install buttons; no OS-disk partition offered as a candidate.

| 2b. GUI create | `raid.create /dev/md92` (two loops) through LAC | `[2/2] [UU]`, then `raid.stop` + `zero_superblock` |

**Bug found by the first local run** (`verify_privileged.py --only …,raid-lvm`, helper 3fc9739f): `raid.create` failed with
"mdadm: You haven't given enough devices" — the plan put `--` before the device list and mdadm then ignores the devices. On
DB-01 the array had only been created on the CLI, so this path had not been exercised. Fixed (no `--`; device paths are
already `/dev/`-validated), unit test added, DB-01 re-run 49/49 incl. `raid.create` through LAC.
The rest of that local run: package.install mdadm+lvm2, images, loop attach, OS-disk refusal OK; everything cleaned up
(no md90, no lac-test loops, no lac-test accounts). Local RAID/LVM success path: **pending** — the fix changed
`lac/core`, so the helper must be reinstalled once more.

### Local RAID/LVM through the root helper (2026-12-09, helper 1cff8503)
`verify_privileged.py --only users,services,firewall,storage,luks,raid-lvm` — **70/71**. RAID1 create (fix confirmed),
fail → `[2/1] [U_]` → remove → add → `recovery = 4.3%` → `[2/2] [UU]`, PV/VG/LV on md90, ext4 mount, online grow
(df 35 094 528 → 60 260 352), mounted-LV guard, `lvm.read` via helper, full cleanup (no md90, no loops, no accounts).
The one FAIL: `lvm.lv_extend` reported "verification failed" although the LV grew (lvs 67 108 864). Cause: the helper
built the verify checks *after* running the steps, so the "size before" it compares with was already the new size (the
runner and the remote path build them before). Fixed in `lac_helper.py` (checks built before the change). Also fixed:
the helper version hash did not include the helper file itself, so this kind of change still showed "current"; it now
does.

**Re-run after the reinstall (helper 009ca604, current): 71/71 checks OK** — `lvm.lv_extend` success, verified=True;
rebuild seen at 4.7 %; no leftovers.

## Storage: disk quota on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_quota.py DB-01` — **22/22 checks OK** (64 MiB loop ext4 at /mnt/lac-test-quota, user
lac-test-qu; all removed afterwards).

| Criterion | What ran | Result |
|---|---|---|
| 1. CLI → GUI | `setquota -g lac-test-qu 0 20480 0 0 MNT` over SSH | group hard 20480 KiB shown by `/api/storage/quota` |
| 2. GUI | `quota.enable` (remount usrquota,grpquota + quotacheck -cugm + quotaon -ug), `quota.set` user 2M/4M, 10/20 files, `quota.disable` | success + verified (`findmnt` options, `sudo -n quotaon -p`, `sudo -n repquota -O csv`) |
| 4. Failure | user writes 3 MiB | status "soft", grace end time shown |
| | user writes 3 MiB more | dd: "Disk quota exceeded", usage stops at 4096 KiB (hard) |
| | raise to 20M/30M through LAC | write succeeds, status back to ok |
| Guards | `quota.enable /` | denied (system mount) |
| | `quota.set` on a mount without quota options | invalid |
| | soft 5M > hard 4M | denied |

Bugs found in the first two runs and fixed: `quotaon -p` exits with the number of quota types that are on, so the read
was treated as failed while quota was on (now `ok_codes=(0,1,2,3)`); remote step argv is the ssh command line, so the
report is matched to mounts by plan order; file-count limits had the wrong parameter type.
Not verified yet: local quota (needs the helper reinstall); xfs quota (remount is not supported by xfs — refused).

## Permissions: POSIX ACL on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_acl.py DB-01` — **23/23 checks OK** (root-owned /tmp/lac-test-acl, accounts lac-test-a1/a2;
removed afterwards). Real access is checked by running `cat`/`echo >>` as the test user (`sudo -u`).

| Criterion | What ran | Result |
|---|---|---|
| 1. CLI → GUI | `setfacl -m u:lac-test-a2:r-- FILE` over SSH | entry in `/api/files/detail` → `acl_entries` |
| 2. GUI | `acl.set` user/group/mask/default, `acl.remove`, `acl.clear` (via `--become`, root-owned paths) | success + verified with `getfacl -p -c` |
| 3./4. Real effect | before: a1 cannot read; after `acl.set u:a1:rw`: can read | ✅ |
| | `acl.set m::r` | a1's entry shows `rw-` with effective `r--`; append as a1 really fails |
| | default `g:a2:r-x` on the dir, file created afterwards | new file has `group:lac-test-a2` (effective limited by its mask) |
| | `acl.remove u:a1` | a1 cannot read again |
| | same entry again | `no_change` (precheck reads getfacl) |
| Guards | default ACL on a file / unknown user / perms `rwz` | denied / invalid / invalid |

Fixed while testing: `/api/files/detail` answered 500 for a path the SSH account cannot stat; now 403 `permission_denied`.

## Infrastructure services + SSH/SFTP on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_infra.py DB-01` — **24/24 checks OK**.

| Part | What ran | Result |
|---|---|---|
| A. Status | `GET /api/infra` (dpkg-query, systemctl show, `sudo -n ss -ltnupH`, cgroup.procs) | MariaDB active, 3306 owned by its process; sshd owns 22; BIND not installed and 53/udp shown as **systemd-resolve's** (no false "DNS running") |
| | `infra.check` mariadb (`mariadb-admin ping`), ssh (`sshd -t`) | success |
| B. Nginx | `package.install nginx` | active, 80 owned by nginx, `nginx -t` OK |
| | broken drop-in (FIXTURE) → `infra.check` | failed: `unknown directive … lac-test-broken.conf:1` |
| | `service.restart` | failed; unit shown `failed`, port 80 no longer nginx's |
| | remove the file → check → restart | recovered (active, 80 owned by nginx); nginx removed again |
| C. SFTP (CLI-configured) | group/user/chroot + `sshd_config.d` drop-in (`sshd -t` before reload) | `/api/infra/ssh`: Match block listed; `sshd -T -C user=…`: ChrootDirectory + ForceCommand internal-sftp; chroot OK |
| | real `sftp` upload with a throwaway key | file lands in /srv/lac-test-sftp/upload |
| | chroot made 0775 | reported (group/other-writable) **and** the login really fails |
| | back to 0755 | sftp works again |

Not yet: managing sshd/SFTP settings from the GUI (only read/check/restart today), local run (helper reinstall).

## NFS server + client on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_nfs.py DB-01` — **22/22 checks OK**.

| Part | What ran | Result |
|---|---|---|
| Install | `package.install nfs-kernel-server` | exportfs present (package removed again at cleanup) |
| CLI export discovered | FIXTURE `/etc/exports.d/lac-test-cli.exports` + `exportfs -ra` | `/api/infra/nfs` lists it from its file, not marked LAC, and exported per `exportfs -v` |
| LAC export | `nfs.export_add` (ansible.builtin.blockinfile → `/etc/exports.d/lac.exports`, then `exportfs -ra`) | exported rw; same request again leaves exactly one LAC block; `/etc` denied |
| Client mount | `nfs.mount 127.0.0.1:/srv/lac-test-nfs /mnt/lac-test-nfs` (the node mounts its own export) | findmnt nfs4; root's file lands owned by **nobody** (root_squash really applied); client shown on 2049 |
| Change to ro | `nfs.export_add access=ro` | `exportfs -v` shows ro; a write through the client fails "Read-only file system" |
| Remove | `storage.umount`, `nfs.export_remove` | gone from exportfs -v and the file; the CLI export untouched |

Browser (scratch :8010, DB-01, ko/en, light/dark): NFS panel shows the export → allowed clients (options) → connected client chain and the
client mount with umount. 0 JS errors. Not yet: local run of the managed-file step (internal API inside the root helper) — needs a helper reinstall;
a second machine as NFS client (only DB-01 is connected; the node is its own client).

## Samba shares and users on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_samba.py DB-01` — **18/18 checks OK** (third run; the first two exposed two bugs in the
test script's own cleanup/background session, not in LAC — DB-01 was cleaned by hand and re-checked).

| Part | What ran | Result |
|---|---|---|
| Install | `package.install samba smbclient` | removed again at cleanup, smb.conf restored |
| Hand-written share | FIXTURE appends `[lac-test-cli]` to smb.conf | `/api/infra/samba` (testparm -s) lists it, not marked LAC |
| LAC share | `samba.share_add` (blockinfile, `validate: testparm -s --suppress-prompt %s`, `smbcontrol smbd reload-config`) | shown with valid users; `/etc` denied |
| Remote Samba password | `samba.user_add` | **unsupported** (password would travel in Ansible arguments); set by FIXTURE |
| Real SMB access | `smbclient //127.0.0.1/lac-test-share -A authfile` | allowed user uploads, file owned by that user on disk; open session shown via smbstatus -S; user not in valid users → `NT_STATUS_ACCESS_DENIED` |
| Read-only / user removal | `samba.share_add writable=false`, `samba.user_remove` | upload denied; removed user's login denied |
| Remove share | `samba.share_remove` | gone from testparm; hand-written share untouched |

Not yet: Windows client, local run (helper reinstall), Samba password from the GUI on remote servers.

## DNS (BIND9) zones and records on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_dns.py DB-01` — **28/28 checks OK** (second run; the first found a real bug, below).

| Part | What ran | Result |
|---|---|---|
| Hand-written zone | FIXTURE zone file + declaration + `rndc reconfig` | discovered via `named-checkconf -p` / `named-checkzone -D` with its records; `dig @127.0.0.1` on the node answers |
| LAC zone | `dns.zone_add lac-test.lan` (zone file header block validated by named-checkzone, named.conf.local block validated by named-checkconf, `rndc reconfig`) | authoritative answer (aa); adding again → invalid |
| Records | A, CNAME (resolves through to the A), MX, TXT; bad A value → invalid | each verified with dig; SOA serial +1 per change (1 → 5) |
| Hand zone record | `dns.record_add` into the hand-written zone | serial 7 → 8, answered |
| Broken hand edit | FIXTURE appends `broken IN A 999.1.1.1` | page shows named-checkzone failure; next record_add **failed and the file is unchanged**; server keeps answering; fixing the line → record_add succeeds |
| Remove | `dns.record_remove`, `dns.zone_remove` (retype) | NXDOMAIN; zone file deleted; hand zone still served |

**Bug found and fixed:** the SOA-serial bump ran before the validated record block and had no validation itself, so a refused
record still bumped the serial in a broken file. The bump is now validated with named-checkzone too (Ansible `replace`
`validate`, and locally a checked candidate file), so nothing is written when the zone file is broken.

Browser (scratch :8010, DB-01, ko/en, light/dark, 390px): DNS panel (zone → records table, dig box with NOERROR + answers) and
Samba panel. 0 JS errors. Not yet: secondary zones / zone transfers, DNSSEC, local run (helper reinstall).

## Time synchronisation (timesyncd ↔ chrony) on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_time.py DB-01` — **23/23 checks OK** (second run; the first found a real platform limit, below).

| Part | What ran | Result |
|---|---|---|
| Initial | `/api/infra/time` (timedatectl show, timesync-status) | systemd-timesyncd, synced to ntp.ubuntu.com |
| chrony | `package.install chrony` | apt replaces timesyncd; chrony shown with sources (`chronyc -N -c sources`) and tracking |
| Sources | hand-written sources.d file; `time.source_add` / `time.source_remove` (`chronyc reload sources`) | hand source listed (not LAC's); LAC source added/removed; bad host → invalid |
| Serving time | python3 NTP client (mode 3 packet) on the node → 127.0.0.1:123 | before allow: timeout; after `time.allow_add 127.0.0.1/32`: chronyd answers; after removal: timeout again |
| set-ntp | `time.set_ntp` under chrony → **invalid** (CanNTP=no); under timesyncd off/on | timesyncd stopped/started, verified with timedatectl show |
| Restore | `package.install systemd-timesyncd`, purge chrony | timesyncd active, NTP=yes, chrony gone |

**Finding:** on Ubuntu 22.04 `timedatectl set-ntp` fails with chrony ("NTP not supported", CanNTP=no) — LAC now checks CanNTP and
points to the chrony service instead of failing at run time. Note: right after a restart chronyd answered with stratum 0
(not yet synchronised) — the answer is real, the stratum shows the server's own state.

## DHCP (isc-dhcp-server) with a real client on DB-01 (2026-12-09)
`.venv/bin/python scripts/verify_dhcp.py DB-01` — **18/18 checks OK**. Isolation: server side `lac-test-dh0` (10.199.0.1/24) is one
end of a veth pair; the other end lives in network namespace `lac-test-dhcl`, where `dhclient -sf /bin/true` (lease only, no
address/DNS changes) runs — nothing reaches the VMware LAN or its DHCP server, the node's own network is untouched.

| Part | What ran | Result |
|---|---|---|
| Guards | `dhcp.subnet_set` on the default-route interface (ens32) | **confirmation_required** (retype; not confirmed); range outside the interface network → invalid |
| Serve | `dhcp.subnet_set lac-test-dh0 10.199.0.100-150` | dhcpd.conf block + INTERFACESv4 block, service active |
| Real lease | dhclient in the namespace | got 10.199.0.100; `/api/infra/dhcp` shows the active lease with the client's MAC |
| Reservation | `dhcp.host_set` for that MAC → 10.199.0.50 | next client request gets 10.199.0.50 |
| Broken hand edit | FIXTURE appends a bad line | `dhcpd -t` failure shown; next change refused, dhcpd.conf unchanged; running server still leases |
| Remove | `dhcp.host_remove`, `dhcp.subnet_remove` | service stopped, no LAC blocks / INTERFACESv4 block |

**Bug found and fixed (remote path):** Ubuntu's AppArmor profile lets dhcpd read only `/etc/dhcp/**`, so Ansible blockinfile's
`validate` on its temp file failed even for a valid config. Remote dhcpd.conf changes now use a staged copy
(`managed.remote_staged`: copy → edit `dhcpd.conf.lac-new` → `dhcpd -t` on it → move into place, backup `.lac-bak`), the same
pattern the local path already used. Test-side lessons: dhclient's AppArmor profile only writes `/var/lib/dhcp/dhclient*.leases`;
`pkill -f PATTERN` inside `sh -c` matches the shell itself (use `ip netns pids … | xargs kill`).

## WEB → WAS → DB on DB-01: nginx → Tomcat 9 → MariaDB (2026-12-09)
`.venv/bin/python scripts/verify_web.py DB-01` — **23/23 checks OK** (all three tiers on the one connected node).

| Part | What ran | Result |
|---|---|---|
| DB | `/api/infra/mariadb` (`db.mariadb_read`, root over the unix socket) | MariaDB 11.8.10, 6 databases, accounts, bind 192.168.111.20:3306, wsrep OFF (Galera not running on DB-01 now) |
| WAS | `package.install nginx tomcat9`; HTTP request made on the node | Tomcat 200 on :8080, ROOT webapp listed |
| Hand site | FIXTURE static site :8082 in sites-available + link | found in `nginx -T` with its root, not LAC's |
| WEB → WAS | `web.site_set lac-test :8081 proxy_pass http://127.0.0.1:8080` | 200 through nginx (Server: nginx) |
| Tier failure | `service.stop tomcat9` / `service.start` | **502** through nginx → 200 again |
| Undo | broken file in sites-enabled, then `web.site_set` | nginx -t fails → 3 `[undo]` steps restore the previous site file (byte-identical) + reload; nginx still serves :8081 |
| Static / remove | static site with its own root; `web.site_remove` ×2 | serves its index; :8081 no longer answers; packages removed again |

New generic mechanism: `Action.undo` (registry) — steps built before the change that put things back when a step fails;
run by the runner (local unprivileged and remote/Ansible) and by the helper (local privileged), labelled `[undo]`.
Not yet: Apache vhost management, Tomcat deployment, MariaDB changes (users/databases), a real second-machine 3-tier.

## Remote data areas on DB-01 (2026-12-09, partly)
`.venv/bin/python scripts/verify_data.py DB-01`
- Sections A–I (backup create/list/verify/corrupt/restore/unsafe member, integrity hash/compare/wrong hash/baseline
  unchanged/modified+new, file touch/rename/delete): **26/26 OK** (full run before section J was added).
- Section J (compression): zip + tar.xz create on the node, listing, extract, zip-slip refused — OK in the last run
  (35/35 up to that point), then the run **aborted** at "encrypted zip" with FileNotFoundError (bug, see
  docs/NEXT_SESSION.md). "7z: local only" was not reached. **Section J is not passed.**
- 2026-12-10, after the fix (the extract guard no longer reads the archive on the manager for a remote target):
  **37/37 checks OK** for the whole script, incl. "encrypted: no remote password" → invalid and "7z: local only" → invalid.
  Local `verify_unprivileged.py` 22/22, pytest 86.
- Browser (scratch instance, DB-01 selected): Backup (list read from the node's ~/LAC-Backups), Compression (explorer
  on the node, zip listed), Integrity — ko/light, en/dark, 390px, 0 JS errors; data sources are `ssh … guru@192.168.111.20`.
  The restore form validated the default target on DB-01 ("folder does not exist"); no restore was run from the GUI.
- Local regression after these changes: pytest 85 passed, verify_unprivileged 22/22 (archive/backup/integrity included).

## Browser: topology app checks, time sync, MariaDB, Nginx, DHCP panels on DB-01 (2026-12-10)
Scratch instance, DB-01 selected, nginx + isc-dhcp-server installed temporarily and removed afterwards:
ko/light 1440, en/dark 1440, ko/light 390 — every panel opened with its real data, 0 JS errors.
Topology shows the DB edge amber "port open, application failed" with MariaDB's "Host '192.168.111.124' is not allowed".
DHCP panel shows `isc-dhcp-server failed` + `dhcpd -t OK` + `INTERFACESv4=""` — the real state of a fresh package without
a subnet. Fixed: long data-source chips (MariaDB SQL) overflowed the card → they wrap now.

## Local root-helper regression incl. ACL / quota / infrastructure reads (2026-12-10)
Helper reinstalled (version 4d7ce314…, current). `.venv/bin/python scripts/verify_privileged.py --only
users,services,firewall,storage,luks,raid-lvm,acl,quota,infra` on dev-linux-01 — **103/103 checks OK**.
- New `acl` section: root-owned /srv/lac-test-acl, setfacl user/mask/default entries through the helper, getfacl shown
  by LAC (rw- with effective r-- under the mask), no_change on repeat, default ACL on a file refused, remove, clear.
- New `quota` section: quota tools installed via `package.install` (stays installed; its units are inactive), ext4 on a
  loop image, quota.enable refused on `/`, enabled on the image, limits set, soft > hard refused, repquota through
  the helper shows hard 4096 KiB, disabled.
- New `infra` section: `ss -ltnupH` (root) and `sshd -t` through the helper.
- Cleanup: no lac-test accounts, /srv/lac-test-acl, quota mount, md90, loops or NM profiles left; default route unchanged.

Not run on the manager (deliberately): writes as the test users (ACL access, quota EDQUOT) — they need `sudo -u`,
which the LAC account has no passwordless right to; these were verified on DB-01. NFS, Samba, DNS (BIND), DHCP,
chrony and Nginx local paths — testing them would install and start servers on dev-linux-01 (DHCP could collide with
the VMware network, chrony would replace timesyncd). Their local root path is the same `managed.apply_local` + helper
code; it stays **unverified locally** until a non-manager machine runs LAC itself (e.g. Phase 6 container target).
Network and auto-rollback sections not run (they create test interfaces on the manager).

## SSH/SFTP: SFTP-only chroot for a group on DB-01 (2026-12-10)
`.venv/bin/python scripts/verify_sftp.py DB-01` — **21/21 checks OK**, with real logins from the node to itself:
- before: the test user's key gives a shell (`ssh … id -un` → lac-test-s1).
- guards: admin group `sudo` → deny; `guru` (the group of the account LAC connects with) → deny (ForceCommand would lock
  LAC out); `/srv/../etc` → invalid.
- `ssh.sftp_jail_set` (LAC block at the end of sshd_config, `sshd -t -f` on the candidate, `systemctl reload ssh`) →
  success, verified by `sshd -T -C user=lac-test-s1` (chrootdirectory + forcecommand internal-sftp); repeat → no_change.
- logins: `ssh id` refused with "This service allows sftp connections only."; sftp: `pwd` = `/`, upload into upload/ lands
  in /srv/lac-test-sftp/lac-test-s1/upload on the node; `ls /etc` fails.
- failure: parent made group-writable (chmod 775) → sftp login fails; the panel (user lac-test-s1) names
  "/srv/lac-test-sftp: mode 0775 is group/other-writable" (found+fixed: %u/%h are now expanded for the check); fixed → works.
- `ssh.sftp_jail_remove` → shell login works again; repeat → no_change. Cleanup: no user/group/dir/LAC lines, `sshd -t` OK.
Browser: SSH/SFTP panel with the LAC Match block (badge, remove button, chroot check) ko/en, light/dark, 390px, 0 JS errors
(found+fixed: settings table values were cut off at 390px).
Not verified: local (manager) path — it would change dev-linux-01's sshd_config; the helper path is the same as other managed blocks.

## MariaDB databases / accounts / grants on DB-01 (2026-12-10)
`.venv/bin/python scripts/verify_mariadb.py DB-01` — **29/29 checks OK**, with real logins (`mariadb --defaults-extra-file=/dev/stdin`):
- CLI-made database, account and grant appear in the panel (mysql.db → grants with level read/readwrite/all).
- guards: drop `mysql` → deny, change `root` → deny, bad name → invalid, grant to a missing account → invalid.
- create db (again → failed: ERROR 1007), account 'lac_test_app'@'localhost': login works; without a grant the database is
  denied; grant readwrite → INSERT/SELECT work, DROP refused; password with ' and \ → old refused, new works.
- WAS→DB: account for the manager's IP → the topology DB check from the manager changes from "Host '192.168.111.124' is not
  allowed" to the server greeting; account dropped → "not allowed" again. (Found+fixed: the greeting read used `head -c`,
  which waited for more bytes and lost the greeting when killed by timeout; now `dd bs=512 count=1`.)
- revoke → denied; drop account (again → no_change); drop database (retype).
- secrets: the password is in no step display, result, audit entry; no `lac-secret-*` file left on the node or the manager.
Browser: MariaDB panel with grant rows, remove/revoke buttons and the account form (ko/en, light/dark, 390px), 0 JS errors
(found+fixed: the host help text ran under the preview pane → full-width field).
Remote password channel (`remote.secret_file`): 0600 file on the manager → `ansible.builtin.copy src=` → 0600 root file on the
target → `sh -c 'mariadb < "$0"' FILE` → both removed (plan end + Action.undo). Unit-tested; argv never carries the password.
Not verified: local (manager) path — no MariaDB server on dev-linux-01.
Known cosmetic: MariaDB ≥ 11 prints the failing query between `--------------` lines before `ERROR …`; the option that
suppresses it does not exist in 10.6 clients, so it is kept.

## Remote user passwords on DB-01 (2026-12-10)
`.venv/bin/python scripts/verify_userpw.py DB-01` — **9/9 checks OK**. user.create with a password and user.password now
have remote plans: `chpasswd` on the node reads `user:password` from a 0600 root file sent by `remote.secret_file`
(ansible.builtin.copy src=), removed afterwards (plan end + Action.undo). Checked on the node with `crypt` against
/etc/shadow (password via stdin): the new hash matches, after the change the old password no longer does (password with
`' : \` and a space). The password is in no step display, result or audit entry; no `lac-secret-*` file left on either side.
Regression: `verify_remote.py DB-01` 82/82; pytest 88 (test_remote now expects a remote password plan without the password
in it, instead of a refusal).

## Tomcat .war deployment on DB-01 (2026-12-10)
`.venv/bin/python scripts/verify_tomcat.py DB-01` — **19/19 checks OK**:
- tomcat9 installed through LAC (removed again at the end: it was not installed before).
- a .war copied into webapps by hand (CLI) is unpacked by Tomcat, served, and listed in the panel (.war + unpacked).
- `tomcat.deploy` of a .war that is on the server: `install -o tomcat … NAME.war`; verified with root by
  `find webapps/NAME/WEB-INF -newer NAME.war` (unpacked after the copy, retried while autoDeploy runs) and an HTTP request
  (`curl … :8080/NAME/` not 404); the page body is the deployed one.
- redeploy with a new version: confirm guard, then the new content is served. `tomcat.undeploy` removes NAME.war: Tomcat
  deletes the folder, the panel drops it, the URL answers 404.
- refusals: missing file, not a .war, bad context name, ROOT (an unpacked folder without a .war is left alone; still 200).
Found+fixed: the unpacked folder is not readable by the login account (verification failed after a successful deploy) →
root check; "folder exists" proved nothing on a redeploy → `-newer` the .war; the script took the /var/lib/tomcat9 left by a
removed package for "installed" → dpkg-query.
Browser: Tomcat panel (service state, apps with .war/unpacked badges, deploy form, undeploy) ko/en, light/dark, 390px,
0 JS errors; port badges in the service cards no longer break inside "8080/tcp" (label wraps to a second line instead).
Not verified: local (manager) path — no Tomcat on dev-linux-01; deploying a .war uploaded from the browser (not offered:
the file must already be on the server, e.g. via SFTP).

## Apache virtual hosts on DB-01 (2026-12-10)
`.venv/bin/python scripts/verify_apache.py DB-01` — **29/29 checks OK**:
- apache2 installed through LAC (removed again at the end).
- a site written by hand (own `Listen 8091`, DocumentRoot) appears from `apache2ctl -S` in the panel as a manual entry;
  LAC refuses to remove it (no LAC block in the file).
- LAC static site :8092 (own Listen line added) served; LAC reverse proxy :8093 → an upstream on the node: the plan enables
  mod_proxy + mod_proxy_http (a2enmod), `apache2ctl -M` lists proxy_http_module, the upstream page comes through.
- name-based host on :80 (ports.conf already opens 80 → no Listen line): `Host: lac-test.example` and its alias get the
  site, another Host gets the default site; the panel shows the namevhost with its alias.
- a second LAC site on :8093 is refused (its Listen line belongs to the proxy site: removing that would silently stop the
  second one).
- a broken file dropped into sites-enabled by hand: the next apache.site_set fails at `apache2ctl configtest`, the new
  site file and link are put back (gone), Apache keeps serving the old configuration. Removal of the LAC sites: ports
  closed, panel lists no LAC site.
Found+fixed: the proxy site was served but its verification failed — a proxied answer carries the upstream's Server
header. Proxy sites are now verified by "apache2 owns the port" (root `ss -ltnp`) + "the answer is not 502/503".
LAC sites are recognised by the LAC block in the file, not by the lac- file name.
Browser: Apache panel (vhosts from apache2ctl -S with file:line, client → apache2 → DocumentRoot/ProxyPass chain, LAC
badge + remove, add form) ko/en, light/dark, 390px, 0 JS errors. Found+fixed: the Apache/Nginx forms defaulted to the
name `lac-test`, giving `lac-lac-test` files → default `test`.
Environment note: during this run DB-01 could not resolve host names (systemd-resolved had no DNS server for ens32
although the NetworkManager profile lists 192.168.111.2) — package installs failed with "Failed to fetch". Fixed on the
test VM by restarting systemd-resolved (NetworkManager pushed its DNS again). LAC's network actions were ruled out by
repeating add/up/modify/node rollback/delete on the dummy profile with a DNS check after each step (DNS stayed working).
The journal shows a clock jump on DB-01 at 09:53 (VM resume); the actual cause was not determined.
Not verified: local (manager) path — no Apache on dev-linux-01; HTTPS (443) sites.

## LUKS, Samba passwords and sshd settings on remote servers — DB-01 (2026-12-10)
- `verify_luks.py DB-01` — **19/19**: cryptsetup installed through LAC (removed again; essential package → retype), loop
  image; luks.format (retype) → crypto_LUKS on the storage page, `luksDump` read from the target; wrong passphrase → failed,
  no mapping; open → ext4 + a file → close (raw device has no plaintext) → reopen: file intact; the same passphrase opens it
  with `cryptsetup --key-file=-` (the local LAC way: same key, no newline); passphrase in no step/audit, no secret file left.
  Encryption page now works for a remote target (LUKS tab; GPG says it is local-only: its verification decrypts and
  compares files on the manager).
- `verify_samba.py DB-01` — **21/21**: both Samba passwords now set through LAC (`smbpasswd -a -s` reading a 0600 file);
  the real smbclient logins prove they arrived; not in steps/audit, no file left.
- `verify_sshd.py DB-01` — **24/24**: PubkeyAuthentication no refused (LAC uses a key), bad value / unknown key refused;
  PasswordAuthentication no → a client is offered `publickey` only; same again → no_change; PermitRootLogin
  prohibit-password (sshd -T prints without-password), MaxAuthTries 3; a drop-in read earlier (05-…) wins → warned and the
  verification fails honestly; a broken line in 10-lac.conf → sshd -t fails, file put back, sshd still running; reset →
  password offered again. LAC's own SSH connection kept working.
  Found+fixed: blockinfile backups piled up in sshd_config.d (8 files `10-lac.conf.*~`, ignored by sshd) → no backup for
  the drop-in (undo keeps its own snapshot); the panel compared "4\n" with "4"; removal actions showed the ansible command
  as "CLI equivalent" (plans that pick their own remote steps) → runner never shows ansible steps there + explicit CLI for
  site/setting/jail removals; at 390px the SSH settings table broke words letter by letter → buttons wrap under the value.
- Regression after the runner change: verify_web 23/23 (script updated for the new Tomcat API shape), verify_sftp 21/21.
Browser: SSH panel with LAC badge / change / reset, encryption page (LUKS tab, GPG local-only note) ko/en, light/dark,
1440/390px, 0 JS errors.
Not verified: local (manager) path of sshd settings (would change dev-linux-01's sshd) and of the new remote plans' local
counterparts beyond the existing local LUKS/Samba checks.

## RAID arrays in /etc/mdadm/mdadm.conf — DB-01 (2026-12-10)
`verify_mdadmconf.py DB-01` — **13/13**: RAID1 from two loop images via raid.create; panel shows the array UUID (from
/dev/disk/by-id/md-uuid-*) and "not in mdadm.conf"; raid.persist writes `ARRAY /dev/md91 metadata=1.2 UUID=…` with the same
UUID `mdadm --detail --scan` prints, runs `update-initramfs -u` (checked: initrd newer than mdadm.conf); again → no_change;
stop + `mdadm --assemble --scan` brings it back as /dev/md91; raid.unpersist removes the line. mdadm.conf restored, no
leftovers.
Honest limit: on DB-01 the array also came back as md91 *without* the ARRAY line (its superblock name `db-01:91` matches
the homehost), so this run does not show the md127 renaming the line prevents (that happens for arrays from another host
or without a matching name). A real reboot was not done. Local (manager) path: not run (needs helper reinstall).
Browser: RAID card badge + "Record in mdadm.conf" ko/en, light/dark, 1440/390px, 0 JS errors.

## Local privileged regression after the helper reinstall (2026-12-10) — 104/108
`verify_privileged.py --only users,services,firewall,storage,luks,raid-lvm,acl,quota,infra` with helper 046fa841: everything
passed except the 4 new mdadm.conf checks: raid.persist → `unsupported` "helper only runs argv steps".
Root cause (real bug, older than this feature): every local action that edits a LAC-managed block in a root-owned file
(managed.step — NFS exports, Samba shares, DNS zones/records incl. the SOA serial bump, chrony, DHCP, Nginx/Apache sites,
sshd drop-in, mdadm.conf; 14 plans) is an internal API step, and the helper refused all non-argv steps. These local paths had
never been run (only their DB-01 Ansible paths were verified). Fix: steps built by managed.step / managed.root_api are marked
and the helper runs those (code from its root-owned core copy); any other API step is still refused. Needs a helper
reinstall, then re-run. Cleanup of the failed run: no md90, loops, lac-test accounts; mdadm.conf unchanged; default route intact.

## Local privileged regression after the helper fix (2026-12-10) — 108/108
Helper ed2ddab4. Same scope as above; raid.persist now runs through the helper: ARRAY md90 with its UUID written, initramfs
rebuilt, again → no_change, raid.unpersist → mdadm.conf back to its original content (initrd rebuilt again from it). This is
the first local run of a managed-block file edit through the helper; the other managed-block local paths (NFS, Samba, DNS,
chrony, DHCP, Nginx/Apache, sshd) use the same mechanism but were not run on the manager (would install/alter its servers).
No leftovers; default route unchanged.

## Nginx HTTPS sites (self-signed) — DB-01 (2026-12-10)
`verify_nginx_tls.py DB-01` — **16/16**: nginx installed through LAC (removed again); web.site_set tls=self-signed on 8443 →
openssl req -x509 runs before the site file; key 0600 root; from the manager as a real client: `openssl s_client` shows
CN + subjectAltName, curl without -k refuses (rc 60, untrusted), curl -k gets the page, plain HTTP to the TLS port gets
nginx's 400; second web.site_set keeps the certificate (same fingerprint, no openssl step); panel listen shows "8443 ssl";
web.site_remove deletes site, link, certificate and key; port closed. Regression verify_web 23/23, pytest 94.
Not verified: local (manager) path (no nginx on the manager); the new form field in the browser (nginx not installed on
DB-01 between runs, the panel only shows the form when it is). Limit: if a first web.site_set fails at nginx -t, the new
certificate stays (reused by the next attempt; removed with the site). No HTTP→HTTPS redirect, no ACME/Let's Encrypt.

## RAID 1 hot replace and grow — DB-01 (2026-12-10)
`verify_raid_replace.py DB-01` — **18/18**: md94 RAID1 from loop images with 8 MiB of random data (sha256). Refused: replace a
non-member, grow to fewer devices, grow without a spare, grow a RAID 0. raid.replace (`--add-spare` then `--replace OLD --with
NEW`) → NEW active, OLD faulty, `[2/2] [UU]`, kernel log shows recovery but no "Disk failure"/degraded, checksum unchanged;
raid.remove OLD. raid.add on a healthy array → spare; raid.grow 3 → `[3/3] [UUU]`, checksum unchanged. No leftovers.
Browser: Replace / Add mirror buttons ko/en, 1440/390px, 0 JS errors (member rows now wrap at 390px).
Not verified: local (manager) path; RAID 5/6/10 reshape (not offered).

## /etc/fstab (mount at boot) — DB-01 (2026-12-10)
`verify_fstab.py DB-01` — **17/17**: ext4 loop image mounted through LAC; refused: device without a filesystem, /boot, a mount
point with a hand-written fstab line; storage.fstab_add writes `UUID=… DIR ext4 defaults,nofail 0 2` (candidate checked with
`findmnt --verify`), panel lists it with the LAC badge, again → no_change; systemd generated
`mnt-lac\x2dtest\x2dfstab.mount` from /etc/fstab; after umount, a plain `mount DIR` mounts the same device (the line works);
a hand-made syntax error makes the next change fail at findmnt --verify with fstab unchanged; fstab_remove → line gone, mount
stays. fstab restored, `findmnt --verify` clean, no leftovers. Ansible keeps a timestamped backup (`/etc/fstab.N.DATE~`) per
change; the test runs' backups were removed. Browser: mounts tab with the /etc/fstab card ko/en, 1440/390px, 0 JS errors.
Not verified: a real reboot; the local (manager) path (would edit dev-linux-01's fstab; needs helper reinstall anyway).

## renice and chage — DB-01 (2026-12-10)
`verify_renice_chage.py DB-01` — **22/22**. renice: a sleep owned by the SSH account; raising nice to 10 ran without sudo,
lowering to -5 ran with --become (renice(1): only root lowers); `ps -o ni` and the process list API (new NI column) show -5;
same value → no_change; 25 → invalid. chage: lac-test user; nothing set → invalid; -M 90 -m 1 -W 14 -I 30 -E 2030-06-30 →
/etc/shadow fields `1:90:14:30:22095` and `chage -l` agree; -E -1 -M -1 remove expiry and maximum; a past expiry date needs
confirmation and then really blocks the account (`su` → "Your account has expired"); a system account (daemon) is guarded.
Note: chage has no "no change" state of its own; repeating the same values reports success.
Browser: NI column + Priority / Password aging dialogs ko/en, 1440/390px, 0 JS errors (command column narrowed so the
action buttons fit at 1440px). Local: process list parse (356 processes) and verify_unprivileged 22/22; local renice/chage
not run (needs helper reinstall).

## Local privileged regression with the new actions (2026-12-10) — 128/128
Helper f9d24cdf. Scope users,services,firewall,storage,luks,raid-lvm,acl,quota,infra on dev-linux-01. New local runs, all
through the root helper and verified: user.chage (set + clear on lac-test-u1); process.renice (raise own sleep → no helper,
lower to -3 → helper, ps shows -3); raid.replace (d4 active, old member faulty, never degraded) and raid.grow ([3/3] [UUU]);
storage.fstab_add/remove on the loop image (line written with nofail, /etc/fstab byte-identical afterwards). No leftovers,
default route unchanged. LAC's local backups `/etc/fstab.lac-bak` and `/etc/mdadm/mdadm.conf.lac-bak` remain (written by
design before each local change; they hold the previous content, i.e. the test line; not read by mount/mdadm).

## Service mask/unmask, default boot target, at jobs — DB-01 (2026-12-10)
`verify_svc_at.py DB-01` — **23/23**. mask: a unit whose file is in /etc/systemd/system is refused with the reason (the mask
is a /dev/null link at that same path); moved to /usr/lib/systemd/system → masked, the services list shows "masked",
service.start is refused by systemd ("Unit … is masked."), mask again → no_change, unmask → start works; ssh.service needs
retyping. set-default: graphical → multi-user (get-default + API agree), again → no_change, back (no reboot). at: refused
while not installed, installed through LAC, bad time spec refused, a `now + 1 minute` job really ran (its file appeared) and
left atq, a second job removed with atrm.
Found on DB-01: packages removed by earlier test cleanups (apt remove, not purge) stayed in state `rc` and Debian's
deb-systemd-helper had masked their units (apache2, nginx, tomcat9, smbd, named, nfs-server, isc-dhcp-server, atd …). They
were purged (DB-01 back to its pre-test state; the VM's own masks such as sleep.target remain) and every test cleanup now
uses package.remove purge=true. Browser: default-target card, mask in the drawer, at tab ko/en, 1440/390px, 0 JS errors.
Not verified: a reboot into the other target; the local (manager) path of all three (helper reinstall).

## Host name and /etc/hosts — DB-01 (2026-12-10)
`verify_hosts.py DB-01` — **18/18**. network.hostname: invalid name refused; rename → `hostname`, /etc/hostname and the
127.0.1.1 line agree, sudo prints no "unable to resolve host", the panel shows the new name; same name → no_change; renamed
back. network.hosts_set: name and alias resolve to the address, `ping was-01` uses it, the panel lists it with the LAC badge;
same entry → no_change; a name that already has a hand-written line first → warning naming that line, and verification
fails honestly (the hand-written line wins). hosts_remove → the name no longer resolves; a non-LAC name is refused.
Found on DB-01: `getent hosts NAME` asks for IPv6 first and an mDNS link-local answer (fe80::…) came back before the
/etc/hosts IPv4 line, so checks now use `getent ahostsv4`/`ahostsv6`. Browser: hosts tab ko/en, 1440/390px, 0 JS errors.
Not verified: renaming dev-linux-01 (retype-guarded on purpose; Tailscale/allowed_hosts use its name); the local helper path.

## Local privileged regression — 135/135 (2026-12-10, helper 0e124565)
`verify_privileged.py --only users,services,firewall,storage,luks,raid-lvm,acl,quota,infra` — 135/135. New: service.mask of
lac-test-sleep.service (file in /etc/systemd/system) refused with the reason and nothing run; network.hosts_set through the
helper (getent ahostsv4 resolves it, again → no_change), hosts_remove, /etc/hosts byte-identical afterwards. No leftovers,
default route unchanged. Not run locally: mask success path, set-default, hostname (manager), at (not installed on the manager).

## Logs: logger, journal storage, vacuum, logrotate — DB-01 (2026-12-10)
`verify_logs.py DB-01` — **27/27**. logger: the message appears in `journalctl -t`; bad tag and emerg (wall broadcast) refused.
Storage: volatile → drop-in /etc/systemd/journald.conf.d/10-lac.conf, journald writes /run/log/journal/<machine-id>/system.journal,
a message written then is still readable after switching to persistent (--flush), default removes the block (again → no_change).
Vacuum: no limit refused; --vacuum-time=3650d runs, usage not larger. logrotate: a config without `su` is refused by
logrotate -f ("parent directory has insecure permissions") because a single file is read without logrotate.conf's
`su root adm` — shown as failed; with `su root adm` → -d names the file and changes nothing, -f creates .1 and the status file
records it today; dry run of the whole /etc/logrotate.conf covers lac-test and rsyslog. Browser ko/en 1440/390, 0 JS errors.
Not verified: a reboot with volatile/persistent (boot list); journald changes on the manager (not run on purpose).

## Static routes (nmcli ipv4.routes) — DB-01 (2026-12-10)
`verify_routes.py DB-01` — **14/14** on a dummy profile (lac-test-rt / lacdummy9). Bad next hop and 0.0.0.0/0 refused; two
routes (one with metric 200) → `ip route` shows both on the dummy device, the connection API lists them, the destination
10.50.1.7/16 is saved as 10.50.0.0/16; the same values again → no_change (network.modify now compares with the saved
profile, for every field); dropping one and letting the on-target rollback expire → the node restored both by itself; default
route unchanged. Full remote regression `verify_remote.py DB-01` 82/82 after the precheck change.
Found while checking the dialog: the connection detail used `nmcli -f all`, which omits the runtime IP4.* fields, so
"current values (kernel)" was always empty — now filled; form columns could not shrink below their content (minmax(0,1fr));
MTU "auto" showed an empty field. Browser ko/en 1440/390, 0 JS errors.

## Local privileged regression — 138/138 (2026-12-10, helper 04c7e2e7)
Same scope as before plus logs: log.logger (no helper, journalctl -t shows it), log.vacuum --vacuum-time=3650d through the
helper (usage not larger), logrotate -d /etc/logrotate.conf through the helper. /etc/hosts byte-identical, no leftovers,
default route unchanged. Not run locally on purpose: journald storage mode, static routes, logrotate -f (manager's own logs).

## Packages: hold/unhold, dpkg --verify, dpkg -S, dependencies — DB-01 (2026-12-10)
`verify_pkg.py DB-01` — **17/17**. hello installed through LAC; dpkg -S /usr/bin/hello → hello, an unowned path → none;
detail shows apt-cache depends (libc6) and a clean dpkg --verify; after appending to /usr/share/doc/hello/copyright and
deleting its man page on the node, dpkg --verify reports `??5??????` and `missing` for exactly those files; apt-mark hold →
dpkg --get-selections "hold", the installed list still shows it with a hold badge (it was filtered out before: status `hi`
is not `ii`), again → no_change; unhold → "install"; a not-installed package refused; hello purged. Browser ko/en 1440/390,
0 JS errors (drawer with hold button, verify, depends/rdepends; owner box).
Not verified: hold on the manager (no test package installed there); apt upgrade actually keeping a held package back.

## Process detail: parent chain, children, unit, /proc — DB-01 (2026-12-10)
`verify_procs.py DB-01` — **10/10**. A tree made on the node from the CLI (setsid sh -c 'sleep 900 & sleep 901'): the API lists
exactly `pgrep -P` as sh's children, and sh as each sleep's parent (= `ps -o ppid=`); /proc status (Name, State) and limits
read; mariadbd → mariadb.service (from /proc/PID/cgroup) with systemd(1) as parent; the three test processes ended through
process.kill (verified), an ended PID → exists=false. Locally the chain of the test runner was systemd → systemd →
gnome-terminal → bash → … in its vte-spawn scope. Browser ko/en 1440/390, 0 JS errors.

## systemd timers — DB-01 (2026-12-10)
`verify_timers.py DB-01` — **15/15**. The timers tab is now a table from `systemctl show` on every timer unit (OnCalendar /
OnXxxSec, next run, last run with the service Result — shown only when it has run, because a never-run service also reports
Result=success), plus a `systemd-analyze calendar` checker. timer.add lac-test (OnCalendar=*:*:0/20, User=guru,
ExecStart=/usr/bin/touch …): invalid calendar ("every tuesday") and a relative command refused; enabled + active, next run
computed, `systemd-analyze verify` clean; it really fired (file owned by guru, LastTrigger set, Result=success, journal has the
runs); creating it again refused; timer.run → the job ran now; timer.remove → both unit files gone, LoadState=not-found.
Browser ko/en 1440/390, 0 JS errors. Not verified: Persistent=true catch-up after a reboot; the local helper path.

## Local privileged regression — 146/146 (2026-12-10, helper 6e383858)
New on the manager: timer.add lac-test (OnCalendar=*:*:0/20, User=guru) through the helper → it fired (file owned by guru),
timer.run, timer.remove (unit files gone); package.hold / unhold of zenity (apt-mark showhold empty again). Everything else as
before. /etc/hosts identical, no leftovers (lac-test-sleep.service is the setup script's own test unit), default route unchanged.

## Package upgrade (remote) and held packages — DB-01 (2026-12-10)
`verify_upgrade.py DB-01` — **13/13** (Ansible apt). nano downgraded on the node to 6.2-1ubuntu0.2 (fixture) → listed as
upgradable; held → upgrading it by name: LAC warns first, apt refuses ("Held packages were changed and -y was used without
--allow-change-held-packages"), shown as failed, version unchanged; upgrade all while only the held one is upgradable →
no_change with the reason (it ran apt and reported a failed check before); unhold → upgrade nano → 6.2-1ubuntu0.3, no longer
upgradable; again → no_change; upgrade all after another downgrade → candidate installed. "Upgrade all" now checks that the
not-held upgradable packages became fewer (it always passed before).

## LVM snapshots — DB-01 (2026-12-10)
`verify_snapshot.py DB-01` — **11/11**. Fixture: loop → PV → lac-test-vg → LV data (ext4) with file "v1". lvm.snapshot
(lvcreate -s -L 40M) → API shows origin=data, lv_attr s…; changing the origin (v2 + 8 MB new file) raised Data% 0.03 → 20.25;
the snapshot mounted read-only still had v1 and no new file; snapshot of a snapshot refused; merge refused while either is
mounted (both mount points named); after umount lvconvert --merge → snapshot gone, origin back to v1, new file gone. Storage
page: the snapshot sits indented under its origin with Data%, "Roll back (merge)" button (browser ko/en 1440/390, 0 JS errors).
Not verified: a snapshot that fills up (invalid state), merge of an open origin (deferred to next activation), the local helper path.

## Local privileged regression — 150/150 (2026-12-10, helper b2443db9)
New on the manager: lvm.snapshot of the test LV on md90 through the helper (listed with origin), lvm.snapshot_merge after
umount (snapshot gone). Everything else as before. /etc/hosts identical, no held packages, no leftovers, default route unchanged.

## GPG file encryption on a remote server — DB-01 (2026-12-10)
`verify_gpg.py DB-01` — **13/13**. Passphrase with a space and quotes. gpg.encrypt of a file and a folder in the SSH user's
home: the passphrase goes by secret_file (manager 0600 file → ansible copy → /root 0600 → --passphrase-file), gpg runs as root
on the node, outputs chowned like the destination folder (owned by guru); the checks decrypt ON the node (mktemp -d, gpg -d with
the passphrase on the SSH channel's stdin, sha256sum / diff -r) and a wrong passphrase is rejected; no temporary tar left.
gpg.decrypt of the file and the folder (.tar.gpg, unpacked) → cmp / diff -r identical, owned by guru; wrong passphrase → failed
("Bad session key"), no output. The passphrase appears in no result or audit entry; no lac-secret file remains on the node or
the manager, also after the failure. The local verify now uses the same executor-based checks (sha256sum / diff -r instead of
Python hashing). Browser: the GPG tab browses the selected server (ko/en 1440/390, 0 JS errors).

## Local privileged regression — 150/150 (2026-12-10, helper aef6c79f)
After the GPG remote change (crypto.py in the core): all 150 checks pass again; /etc/hosts identical, no leftovers, default route unchanged.

## Recursive chown / chgrp / chmod — DB-01 (2026-12-10)
`verify_tree.py DB-01` — **13/13**. Remote -R runs the same chown/chgrp/chmod -R through ansible.builtin.command (argv, no
shell; ansible file recurse= only applies to directories); non-recursive still uses ansible.builtin.file. New check for -R,
local and remote: `find PATH ! -type l <differs> -print -quit` must print nothing (before, only the top folder was checked).
Root-owned tree under /srv with a symlink to /etc/hostname: chown -R guru:guru (confirmation required first) → all 6 entries
guru:guru, /etc/hostname still root; chgrp -R adm → all adm; chmod -R 750 → all 750. Locally (own folder in /tmp, no helper)
chmod -R and chgrp -R pass the find check; chown -R through the helper: verify_privileged 153/153.

## Local privileged regression — 153/153 (2026-12-10, helper 55fc922d)
New: file.chown -R through the helper on a tree in a scratch folder (lac-test-u1:lac-test-g1, then back), with the new find check; every entry changed. Everything else as before; no leftovers, /etc/hosts identical, default route unchanged.

## Incremental backups — DB-01 (2026-12-10)
`verify_incbackup.py DB-01` — **19/19**. backup.create incremental=True keeps LABEL.snar next to the backups (tar
--listed-incremental); the manifest records incremental + level. L0 held a and d/b; after adding c, changing d/b and deleting a,
L1 held only c and d/b; with no change L2 held no file. The backups API shows the levels. Restoring L0, L1, L2 in order into an
empty folder (extraction with --listed-incremental=/dev/null; restore warns about the chain order) gave exactly the current tree
— a is gone again (diff -r). new_chain → level 0 with every file; a plain backup has no level. Locally (own folder, no helper):
L0, L1, restore of both → diff -r identical. Browser: L0 · full / L1 · changes only badges (ko/en 1440/390, 0 JS errors).

## rsync folder mirror — DB-01 (2026-12-10)
`verify_rsync.py DB-01` — **16/16**. backup.sync runs rsync -a --itemize-changes [--delete] [--dry-run] -- SRC/ DEST/
(Ansible command, no shell). Dry run listed >f+++++++++ for each file and created nothing; the real run gave an identical mirror
(diff -r, symlink and mode 640 kept); again → no_change (rsync --dry-run lists nothing). After changing a, deleting d/b and
adding c, the dry run listed exactly >f.st a, >f+++ c, *deleting d/b; without --delete the stale d/b stays (that run counts as in
sync, as rsync defines it); with --delete the confirmation names d/b, afterwards the mirror equals the source. Destination inside
the source → denied; /etc as destination → invalid. Locally (no helper): dry run, sync, no_change, --delete → diff -r identical.
UI fix found here: on narrow screens the form and action layout used 1fr columns, which grow to their widest content — path
fields and checkboxes ran past the right edge at 390px; now minmax(0, 1fr) like the wide layout.

## Partitioning (parted) — DB-01 (2026-12-10)
`verify_partition.py DB-01` — **18/18**. storage.loop_attach now uses --partscan. On a 300 MB loop image: part.mklabel gpt
(retype) → lsblk PTTYPE gpt; part.add 1MiB–100MiB and 100MiB–100% (parted -a optimal mkpart, then udevadm settle) → loopNp1,
loopNp2; the storage API shows number 1/2 and start 1 MiB / 100 MiB (from /sys/class/block/NAME/{partition,start}); parted -m
print agrees; p1 formatted ext4, mounted, file written; deleting the mounted p1 refused; mklabel on a disk with partitions
refused; /dev/sda (system disk) refused for mklabel and add; bad positions invalid; part.remove p2 → gone, p1 and its file
untouched. **Safety fix found here:** storage.format of a partition on the system disk (e.g. /dev/sda1, the BIOS boot partition)
needed only retyping — it is now denied (guard), and the device tree shows no format/partition buttons on the system disk; the
partition-table badge shows only on disks. Local helper path added to verify_privileged (pending helper reinstall).

## Swap — DB-01 (2026-12-10)
`verify_swap.py DB-01` — **20/20**. swap.file_create /var/tmp/lac-test-swap 64 MiB with /etc/fstab → dd, chmod 600, mkswap,
swapon (argv, as root), LAC fstab block `FILE none swap sw 0 0`; swapon --show lists it, stat 600 root, the storage API shows
"on + at boot"; same path again invalid; removal while on refused; swap.off → API "off, still at boot"; swap.on → back;
swapoff + file_remove → file and fstab line gone. Swap partition: a loop device formatted fstype=swap (mkswap) → swap.on lists it
as type partition → swap.off. swapoff of the system /swapfile needs retyping (preview only, not run). Size and /tmp refusals.
**Bug found here:** `swapon --show ... -o COLS` fails ("mutually exclusive arguments") because -o is --options for swapon; the
columns go in --show=COLS. Browser: storage → Swap tab on DB-01 (ko/light 1440, en/dark 390): RAM/swap bars from
/proc/meminfo, swappiness, /swapfile "on + at boot", a hand-made swap file "on, not in fstab"; 0 JS errors.
Not verified: reboot with a LAC fstab swap line; local helper path (added to verify_privileged, pending helper reinstall).

## sudo rights per user — DB-01 (2026-12-10)
`verify_sudo.py DB-01` — **21/21**. Fixture user lac-test-sudo. sudo.read (`sudo -l -U`, sudo -n over SSH) → "not allowed";
sudo.grant commands=/usr/bin/id NOPASSWD → /etc/sudoers.d/lac-user-lac-test-sudo (blockinfile, validate `visudo -cf %s`, mode
0440), `visudo -c` passes, `sudo -l -U` lists `(root) NOPASSWD: /usr/bin/id`; **as the user** `sudo -n /usr/bin/id -u` prints 0
and `sudo -n /usr/bin/whoami` is refused; the same rule again → no_change; scope=all needs the user name retyped, then
`(ALL : ALL) ALL` and `sudo -n` asks for a password; NOPASSWD with ALL, relative/missing commands, root, unknown user and an
empty command list → invalid; sudo.revoke → file gone, visudo -c passes; revoke without a LAC file → invalid.
Browser: users → user drawer "sudo rights" on DB-01 shows the real `sudo -l -U` output and the LAC file (ko 1440, en 390;
0 JS errors); long Defaults lines now wrap. Local helper path added to verify_privileged (pending helper reinstall).

## SSH keys per user — DB-01 (2026-12-10)
`verify_sshkeys.py DB-01` — **15/15**. Fresh ed25519 key pair on the manager; fixture user lac-test-key with one hand-written
key line. Before: `ssh -i KEY lac-test-key@DB-01` → Permission denied. sshkey.add → ~/.ssh 700 and authorized_keys 600 owned by
the user (install -d, blockinfile mode 0600, chown); the API lists both keys with fingerprints equal to `ssh-keygen -lf` and the
right LAC/by-hand flag; **a real login with the key then works** (`id -un` = lac-test-key); same key again → no_change; removing
the hand-written key is denied; garbage, a key with options, an unknown user → invalid; sshkey.remove → the login is refused
again and the hand-written key is kept. Cleanup note: the test login leaves a `systemd --user` session, so userdel failed until
the script ends the session first (fixed). Browser: user drawer "SSH keys" (ko 1440, en 390; 0 JS errors).
Local helper path added to verify_privileged (pending helper reinstall).

## Login history (last / lastb) — DB-01 (2026-12-10)
`verify_logins.py DB-01` — **6/6**. Logs → "Logins" tab. lastb (btmp, root) read through `sudo -n`; a failed SSH login as
lac-test-nouser from the manager appears with the manager's address and the per-address count grows; an interactive login
(ssh -tt) is the newest history row; parsed row counts equal the CLI line counts (`sudo lastb` 11/11, `last` 200/200, same -n).
Parser uses -i -w --time-format iso (locale-independent) and handles an empty TTY column, crash/down, reboot lines (unit test).
Browser (ko 1440, en 390): failed logins by address and by user, history table; 0 JS errors. Locally lastb needs the helper
(added to verify via the existing read path; pending reinstall).

## Kernel parameters (sysctl) and time zone — DB-01 (2026-12-10)
New page "Kernel & time" (System). `verify_sysconf.py DB-01` — **21/21**. sysctl.set net.ipv4.ip_forward=1 at boot needs the key
retyped (net.* on a remote server), then /proc/sys shows 1 and /etc/sysctl.d/99-zz-lac.conf has the line; with a hand-written
/etc/sysctl.d/90-lac-test.conf setting 0, the API lists both sources in boot order with LAC last; again → no_change;
`sysctl --system` (what boot runs) keeps 1, i.e. the LAC file really wins; unpersist → line gone, live value unchanged; runtime
set back. vm.swappiness 30 runtime and back, found by the search (sysctl -a -N). Unknown key, a value with ';', unpersist of a
key LAC did not write → invalid. timezone.set UTC → timedatectl and `date` agree, again → no_change, back to Asia/Seoul;
unknown zone invalid. DB-01 ended with its original values. Browser (ko 1440, en 390) both tabs; 0 JS errors.
Not run on the manager: time zone change. Local helper path: sysctl runtime +1/-1 and lastb added to verify_privileged.

## APT sources read view — DB-01 (2026-12-10)
Packages → "Sources" tab. `verify_aptsrc.py DB-01` — **5/5**. The enabled `deb` sources LAC parses (one-line *.list and
deb822 *.sources, sources.list(5)) minus the components it marks "no index" equal `apt-get indextargets` exactly (15 Packages
targets); the 2 marked ones are real: sources.list names restricted/multiverse for jammy-backports, which the archive's Release
file does not publish, so apt drops them silently (`apt-cache policy` hides them too) — same on the manager. A new test .list
(arch, signed-by, a commented line) and a deb822 file with two suites and `Enabled: no` show the right fields; a never-fetched
source is marked "no index". Parser fix found in the browser: the installer's commented `cdrom:[Ubuntu … ]/` URI contains
spaces. Browser ko 1440 / en 390; 0 JS errors. No apt update was run.

## Local privileged regression — 175/176 (2026-12-10, helper f14b22b9)
New on dev-linux-01 through the helper, all passed: parted table/partition/format/remove on a loop image, format of a
system-disk partition denied before running, 64 MiB swap file create/off/remove (/etc/fstab byte-identical), sudo rule for
lac-test-u1 add/remove, lastb read, sysctl fs.inotify.max_user_watches +1 and back. **1 failure:** sshkey.remove — the web
side reads the other user's authorized_keys as the app user, cannot, and treated it as empty (deny). Fixed: outside the helper
an unreadable file is "unknown" (confirm); the helper re-evaluates as root and its deny stays final (unit test). Remote
unchanged (DB-01 15/15 again). Needs a helper reinstall and one more local run.

## Local privileged regression — 176/176 (2026-12-10, helper f7a4877a)
After the authorized_keys guard fix: sshkey.add and sshkey.remove for lac-test-u1 through the helper pass; partitions, swap
file, sudo rule, lastb and sysctl pass again with everything else. /etc/hosts and /etc/fstab byte-identical, no test resources
left, default route unchanged.

## UI/UX polish — browser verification (2026-12-10)
- `scripts/ui_audit.py OUT --interact` (throwaway instance on :8011, DB-01 + local, 1366×768, 1920×1080, 1440 dark/en,
  390×844): **237 views, 0 flagged** (no JS errors, no failed API calls, nothing cut off, no wide sideways scroll on desktop).
  Baseline before the changes: 192 views, 53 flagged. Screenshots: docs/screenshots/ui-polish/before-*.webp / after-*.webp.
- `scripts/e2e_ui.py` against the throwaway instance: chmod through the explorer → real mode 0640; ZIP via the compression
  page → member compress_type 99 (AES); 0 page errors.
- Services drawer ports vs CLI on DB-01: GUI mariadb `192.168.111.20:3306`, ssh `0.0.0.0:22`, `[::]:22` = `sudo ss -ltnp`.
- Regression: pytest 116 passed; check_i18n 0 missing; verify_unprivileged 22/22.
- Not re-run (no core/action change in this round, evidence kept as recorded above): local privileged 176/176 and the DB-01
  scenario scripts. Only `lac/core/queries/system.py` (alias dedupe, read-only) changed in core; covered by a unit test.
- Not verified: projector output on a real projector; screen readers; touch on a real phone after these changes
  (the Galaxy S24 check in PHASE5 predates them).
- State at end of day: root helper outdated (installed f7a4877a ≠ app 8e23a9d7); local privileged regression not re-run after
  the read-only `services_status` change. Security assurance checks: none run yet.

## Local privileged regression — 173/176 (2026-12-11, helper 8e23a9d7)
After the UI polish. 3 failures, one cause: after raid.zero_superblock (mdadm --examine: superblock gone) the next raid.add
was refused "in use (linux_raid_member)" — lsblk reads the udev database, which had not seen the change event yet; raid.grow and
the [3/3] check failed as a consequence. Timing-dependent (the same steps passed 176/176 on 2026-12-10). Fix: zero_superblock
runs `udevadm trigger --action=change --settle DEV` and verifies `lsblk -dno FSTYPE` no longer says linux_raid_member.
DB-01 RAID/LVM scenario with the fix: 49/49. Everything else passed; /etc/hosts, /etc/fstab identical, no leftovers, route
unchanged. Needs a helper reinstall (allow-list gained udevadm) and one more local run.

## Local privileged regression — 176/176 (2026-12-11, helper 9b3702e0)
With the zero_superblock udev fix: zero → raid.add of the same device → raid.grow [3/3] [UUU] pass; all other areas pass
again. /etc/hosts and /etc/fstab byte-identical, no test resources left, default route unchanged.

## Security Assurance & Trust — 10 areas (2026-12-11, commit 55a515a, helper fa40396c)
Directive: `docs/SECURITY_ASSURANCE.md`. Details, before/after numbers and evidence hashes: `docs/SECURITY_ASSURANCE_REPORT.md`.

| Area | Tool | Result |
|---|---|---|
| 01 SAST | Bandit 1.9.4, Semgrep 1.189.0 (+8 LAC rules) | PASS — every hit reviewed; latent `innerHTML` option removed |
| 02 SCA | pip-audit 2.10.1 | PASS — .venv 0; ansible-core advisory accepted (R-01, ansible-galaxy only) |
| 03 Secrets | Gitleaks 8.30.1 (history + tree) | PASS — 1 false positive in vendored xterm.js |
| 04 DAST | ZAP 2.17.0, throwaway :8013, GET routes active | PASS — CSP form-action fixed; `style-src 'unsafe-inline'` accepted (R-02) |
| 05 Malware | ClamAV 1.5.5 / daily 28207 | PASS — 0 in 238 release + 332 tree + 9,615 venv files; EICAR self-test detected |
| 06 Network | TShark 3.6.2 + strace connect | PASS — manager↔DB-01 only SSH/22; no outbound connection from LAC |
| 07 Runtime | strace 5.16 (app + root helper) | PASS — secrets never in argv/env/files/stored data; temp files removed |
| 08 Integrity | sha256sum 8.32 | PASS — 194 files in `docs/security-evidence/SHA256SUMS`, `--verify` and `sha256sum -c` OK |
| 09 Input | pytest + validator fuzzer (279 params × 28 values) | PASS — SEC-01..04 fixed |
| 10 AuthN/Z | pytest (84 routes), helper probes, real sshd host-key change | PASS — SEC-05 fixed; changed host key blocks remote reads |

Regression after the fixes: pytest **154 passed**; `verify_privileged.py --only users,acl,firewall,quota,infra` **78/78**
(helper fa40396c; no `lac-test-*` left, /etc/hosts identical, default route unchanged); DB-01 connection test + remote
symlink guard (deny); Security page `ui_audit.py --pages=security --interact` 58 views, 0 issues.
Not re-run: the full 176/176 (be3062a) for areas the fixes did not touch (RAID/LVM, LUKS, network, storage).
Not tested / blocked: active DAST of state-changing routes, Tailscale HTTPS capture, runtime trace on DB-01, multi-node
(DB-02/03), live sudo SEC-01 probe by the agent (blocked by its own safety layer — replaced by evaluating the installed
root-owned helper code unprivileged + the 78/78 regression).

## v1.0.0 Stable Baseline (2026-12-11)
Re-run for the release (code changed only in `scripts/security/run_dast.py` since the security assessment at 55a515a):
- `run_dast.py` route seeding: no `/tmp/lac-test-dast-routes-*` left, `LAC_DATA_DIR` not leaked; full passive ZAP run — same
  alerts as before (CSP style-src accepted R-02, private IP / timestamp informational), instance port closed afterwards.
- pytest **154 passed**; `check_i18n.py` 1115 keys, 0 missing.
- `ui_audit.py --variants=local-1366,db-390,db-1440-dark --interact` — all pages, tabs, drawers and forms: **150 views, 0 issues**
  (smallest text: sort arrows 10px, kbd 11px — known).
- `release_hashes.py` at 293b145: 194 files, `--verify` 0 mismatches; `lac/` fingerprint unchanged (1e65e147…), Trust Center
  "running build matches"; root helper fa40396c current (no core change → no reinstall needed).
Reused, not re-run: security areas 01–10 (55a515a), 78/78 and 176/176 privileged runs, DB-01 per-area verifications.

## v1.0.1 packaging (2026-12-11)
- pytest **157 passed** (new: `tests/test_lacctl.py` — SHA-256 tamper refused, archive paths outside `lac-X.Y.Z/` refused and
  never overwrites an install, local release folder; Trust Center assessed-commit check). i18n 1116 keys, 0 missing.
- `ui_audit.py --interact --variants=local-1366,db-390,db-1440-dark,db-1920`: **184 views, 0 issues** (all pages/tabs/drawers/forms).
- **Isolated install/operate/update/rollback run on dev-linux-01** (own data dir, port 8031, user unit `lac-test-upd`, test releases
  built with `scripts/build_release.sh` from the working tree; the real :8000 instance was not touched):
  install.sh → `start` (unit written, answering) → seed admin + server → `update --from` 1.0.1→1.0.2: SHA-256 OK, backup, switch,
  "admin/servers preserved (1/1)" → `rollback` → 1.0.1 → update to a release whose server exits: "NOT answering … rolling back",
  DB restored, 1.0.1 answering → `backup` / delete server / `restore` → server back, backup dirs 700 → `restart`, `stop`,
  `service remove`. Sandbox removed afterwards (no unit, no port 8031).
- Security re-checks for the changed scope: see docs/SECURITY_ASSURANCE_REPORT.md §"v1.0.1".
- **Not yet verified:** install on a **clean Ubuntu 22.04 VM**; download/update from a **published GitHub Release** (nothing pushed).

## Clean install (pending)
To be filled in after the clean Ubuntu 22.04 VM is available: OS image and package baseline, each INSTALLATION.md step, first
admin, service restart, helper install and match, remote node registration and a safe `lac-test-` action, data preservation,
update and rollback.
