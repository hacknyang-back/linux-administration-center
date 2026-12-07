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
