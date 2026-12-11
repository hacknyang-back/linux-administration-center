# Project status

**Current release: v1.0.1 — packaging (2026-12-11, tag `v1.0.1`, local only, not pushed)** on top of v1.0.0 Stable Baseline.
Install/update/rollback: docs/INSTALLATION.md, docs/UPGRADE.md. Clean-VM install and GitHub-Release download are **not verified yet**.
**Current release: v1.0.0 — Stable Baseline (2026-12-11, tag `v1.0.0`).** Scope, verification and what is *not* verified:
[CHANGELOG.md](CHANGELOG.md). Instructor guide: [docs/INSTRUCTOR_GUIDE.md](docs/INSTRUCTOR_GUIDE.md); classroom issues are
collected in [docs/CLASSROOM_FEEDBACK.md](docs/CLASSROOM_FEEDBACK.md). No new development starts automatically after v1.0.0.

Legend: ✅ implemented and verified on this VM · 🟡 implemented, real verification still pending · ⬜ not done

The root helper is installed (`/usr/local/libexec/lac/lac-helper`, sudo rule `/etc/sudoers.d/lac-helper`); installed
version `fa40396c` = current code (reinstalled 2026-12-11). Since SEC-05 an **outdated helper is refused** (root actions
answer `permission_required` until `sudo bash scripts/setup-privileged.sh` is re-run); the UI shows this in a banner.

**Security Assurance & Trust (2026-12-11)** — all 10 official areas run with real tools on commit `55a515a`
(PASS 10 within the stated scopes); 7 findings (High 1, Medium 3, Low 2, Info 1) fixed and retested; 5 residual risks
(4 accepted, 1 mitigated) and 5 untested/blocked/N/A items listed openly. Screen: **학습과 감사 → 보안·신뢰** (`#/security`).
Reports: `docs/SECURITY_ASSURANCE_REPORT.md` (internal), `docs/SECURITY_AND_TRUST.md` (public).

| # | Area | GUI | Actions (registry) | Verified | Notes |
|---|---|---|---|---|---|
| 1 | Dashboard | ✅ | — (read) | ✅ live data, charts, light/dark, ko/en | read-only media (iso9660) use a neutral bar |
| 2 | Users | ✅ | create, modify, password (stdin), lock/unlock, delete, status | ✅ via helper (getent, id, no password in `ps`) | root/self deletion denied ✅ |
| 3 | Groups | ✅ | create, modify, delete, add/remove member, set primary group | ✅ via helper | primary-group member removal refused with explanation ✅ |
| 4 | Files & Permissions | ✅ | chmod (rwx/special/octal/symbolic), chown, chgrp, mkdir, touch, rename, delete | ✅ own files (browser e2e) · ✅ other owners via helper (chown/chmod) | stat/ls verification |
| 5 | Network | ✅ | modify (IPv4/DNS/MTU), up, down, add dummy/ethernet, delete, read netplan | ✅ dummy profile add/up/down/delete; default route unchanged | rollback for modify/up/down; default-route profile needs retype, deleting it is denied |
| 6 | Firewall | ✅ | ufw enable/disable/rule add/delete/default, nft table/rule (inet lac_filter), read all | ✅ read via helper · ✅ rule add/delete via helper (verify_privileged firewall section, 37/37 → 103/103 → 78/78) · ✅ DB-01 with on-target rollback | delete-by-spec KeyError found by verification and fixed (+ test) |
| 7 | Processes & Ports | ✅ | kill (signals) | ✅ read · 🟡 kill of others' processes | |
| 8 | Services | ✅ | start/stop/restart/reload/enable/disable | ✅ on `lac-test-sleep.service` | |
| 9 | Logs | ✅ | — (read) | ✅ journalctl filters, /var/log files | |
| 10 | Packages | ✅ | install, remove(purge), upgrade, update index, hold/unhold | ✅ read · ✅ install/remove/no_change/failed on DB-01 (Ansible apt) · ✅ local install via helper (mdadm, lvm2) | local package removal on the manager deliberately not run |
| 11 | Scheduler | ✅ | cron add/update/toggle/delete (own + other users) | ✅ own crontab (real add/toggle/delete, restored) | builder with human-readable description + next runs |
| 12 | Storage | ✅ | image create, loop attach/detach, format, mount/umount; **RAID (mdadm) + LVM tab** | ✅ loop image format/mount/umount/detach via helper; RAID/LVM ✅ local 71/71 (helper) + DB-01 49/49 | snap loops hidden by default |
| 13 | Encryption | ✅ | gpg encrypt/decrypt (files, folders), LUKS format/open/close/dump | ✅ GPG · ✅ LUKS on loop (wrong passphrase fails) | `--no-symkey-cache` |
| 14 | Compression | ✅ | create (zip, tar, gz, bz2, xz, 7z, zip-AES, 7z-AES), extract | ✅ all 8 formats, AES method 99, wrong password fails, zip-slip blocked | browser e2e ZIP-AES |
| 15 | Backup | ✅ | create, verify, restore | ✅ | sha256 sidecar + manifest |
| 16 | Integrity | ✅ | hash, compare, baseline create/check | ✅ incl. tamper detection | |
| 17 | Command Guide | ✅ | — | ✅ | ~50 curated commands, linked to actions; masonry layout |
| 18 | Audit | ✅ | — | ✅ entries, detail view, no secrets stored | |
| — | Security & Trust | ✅ | — (read-only, stored evidence) | ✅ 58 browser views (ko/en, light/dark, 1366–1920, 390), API tests | never runs a scanner; shows build-fingerprint match |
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

## 2026-12-09 · Phase 4 (P1) 중앙 관리 기반

확장 요구사항: [docs/REQUIREMENTS_PHASE4_6.md](docs/REQUIREMENTS_PHASE4_6.md) · 설계: ARCHITECTURE.md "Phase 4".
**실제 원격 Ubuntu 노드는 아직 등록되지 않았다** (IP·계정 미제공). 아래 "✅" 는 같은 VM 의 127.0.0.1 에서 띄운
일회용 비root sshd(실제 OpenSSH + 실제 Ansible 2.17.14)를 대상으로 한 검증이며, 다른 머신에 대한 검증은 🟡 로 남는다.

| 기능 | 구현 | 검증 | 비고 |
|---|---|---|---|
| Inventory (등록·수정·삭제, 역할 자유 입력, 이름/주소/계정 검증) | ✅ | ✅ pytest + 브라우저 | `servers` 테이블 (lac.db), 수정 시 주소가 바뀌면 신뢰 키·상태 초기화 |
| LAC SSH 키 생성·공개키 표시·`ssh-copy-id` 안내 | ✅ | ✅ | 키는 DATA_DIR/ssh (0600), 이미지/저장소에 포함되지 않음 |
| 호스트 키 스캔·지문 비교 후 신뢰 (TOFU 없음) | ✅ | ✅ 미신뢰 상태 접속 거부, 잘못된 지문 409 | 키 변경 시 `host_key_changed` 로 접속 거부 |
| 연결 테스트 (SSH 공개키 인증, 계정 확인, sudo -n, Ansible ping, 실제 facts) | ✅ | ✅ (loopback) · ✅ 실제 원격 노드 DB-01 (2026-12-09~11) | 여러 서버 병렬 테스트 API + "선택 서버 테스트" |
| 상태 구분 (연결됨/키 거부/연결 불가/호스트 키 미신뢰/변경/오류, 마지막 정상 데이터 표시) | ✅ | ✅ new/host_key_unknown/ok 실측 · 🟡 auth_failed/unreachable 은 분류 코드만 | |
| 관리 대상 선택 (사이드바 서버 카드 → 대상 전환, 상태바·대시보드 표시) | ✅ | ✅ 브라우저 | 선택은 브라우저 localStorage, API 는 `X-LAC-Target` |
| Local/Remote 구분 (미지원 화면 409 + 안내, 로컬 데이터의 원격 표시 차단) | ✅ | ✅ pytest + 브라우저 | |
| 원격 대시보드·서비스·로그·패키지 조회 (기존 query 코드 재사용, SSH) | ✅ | ✅ (loopback) | 데이터 출처 칩에 실제 `ssh -p … user@host '…'` 표시 |
| 원격 변경 = Ansible 모듈 (서비스 6종, 패키지 설치/제거/목록 갱신, mkdir, chmod) | ✅ | ✅ mkdir·chmod 성공+검증, 재실행 `no_change`(멱등) · ✅ 서비스 재시작은 sudo 없음 → `permission_required`, 변경 없음 · 🟡 sudo 가 있는 실제 노드에서 서비스/패키지 성공 경로 | 교육용 CLI 는 별도 표시 |
| 다중 서버 일괄 서비스 작업 (서버별 미리보기 → 실행 → 서버별 결과) | ✅ | 🟡 UI 동작만, 서버 1대(loopback)로 확인 | |
| 원격 Web Terminal (`ssh -tt` PTY, 재인증, 감사 target 기록) | ✅ | ✅ 브라우저: `SSH_CONNECTION` 확인, `vi` 실행 | |
| Audit 에 target 기록 | ✅ | ✅ | |
| 원격 사용자·그룹·파일 권한·프로세스·포트 | ✅ (아래 P2-1) | 아래 표 | |
| 원격 네트워크·방화벽, 스케줄러, 스토리지, 암호화·압축·백업·무결성 | ⬜ | — | 네트워크·방화벽은 대상 서버 내부 롤백 설계 후 |
| Phase 5 (Tailscale) | 🟡 접속 경로 완료 | Serve HTTPS 경유 로그인·API·CSRF·wss 터미널 (PC·S24 크기 브라우저) | `docs/PHASE5_TAILSCALE.md`; 실제 S24: 사용자 확인(로그인·대시보드·프로세스·감사) |
| Phase 6 (Docker) | ⬜ (호환성만 반영) | — | 모든 경로 DATA_DIR 기준 |

Tests: `pytest` 54 passed (기존 51 + 원격 3) · i18n 0 missing · 스크린샷 21 페이지 × (ko light, en dark) + 390 px, JS 오류 0 ·
브라우저 e2e(서버 흐름) JS 오류 0 · unprivileged verification 22/22.

**주의:** `lac/core` 가 바뀌었으므로 설치된 root 헬퍼는 "outdated" 로 표시된다. 로컬 관리 작업을 계속하려면 사용자가
`sudo bash scripts/setup-privileged.sh` 를 다시 실행해야 한다 (원격 기능은 헬퍼를 쓰지 않음).

## 2026-12-09 · Phase 4 (P2-1) 원격 관리 영역 확장 — 사용자·그룹·파일 권한·프로세스/포트

실제 원격 노드 **DB-01 (192.168.111.20, 역할 DB, 계정 guru, 비밀번호 없는 sudo 있음)** 이 등록·연결되어 있다 (사용자 등록).
DB-01 에서는 **조회와 미리보기(실행 안 함)만** 수행했다. 변경 작업의 성공 경로는 같은 VM 의 일회용 비root sshd
(loopback)에서만 검증했으며 **DB-01 에서 검증한 것이 아니다**.

| 영역 | 원격 조회 | 원격 변경 (Ansible) | 검증 |
|---|---|---|---|
| 사용자 | ✅ passwd/group/login.defs/shells, 잠금 상태 `sudo -n -- passwd -S -a` | ⬜ 생성·수정·비밀번호·삭제는 미지원 (`unsupported` 로 거부, 로컬 실행 안 함) — 비밀번호 전달 방식 설계 필요 | ✅ DB-01 조회(51 계정, 잠금 상태) · ✅ loopback 브라우저 |
| 그룹 | ✅ | ✅ 생성 `ansible.builtin.group`(+초기 멤버 `gpasswd -M` via `ansible.builtin.command` argv), 삭제 `group state=absent`, 멤버 추가 `ansible.builtin.user groups append`, 멤버 제거 `command gpasswd -d` · ⬜ 수정(groupmod) | ✅ DB-01 조회(78 그룹)·생성 미리보기 · 🟡 성공 경로는 sudo 가 필요해 loopback 에서 미검증 (미리보기만) |
| 파일 권한 (탐색기) | ✅ 목록·상세(stat/ls -ld/getfacl/file), 심볼릭 링크 디렉터리 표시 | ✅ chmod·mkdir(P1), chown `ansible.builtin.file owner`, chgrp `file group` (비재귀만; 재귀는 거부) · ⬜ touch/rename/delete | ✅ DB-01 `/etc` 목록·상세 · ✅ loopback chgrp 성공+검증(sudo 불필요 경로) |
| 프로세스·포트 | ✅ `ps`, `sudo -n -- ss -tulpn` (root 필요 조회는 `sudo -n`) | ✅ 시그널 `ansible.builtin.command argv=[kill,-s,SIG,PID]` (소유자가 아니면 `--become`) | ✅ DB-01 프로세스 299개(mariadbd 확인), LISTEN 11개(3306 포함) · ✅ loopback kill 성공+`/proc` 검증 |

- **원격 읽기 전용 Action** (`readonly=True`, 예: `user.status_all`, `storage.read_ports`): 원격 계획이 없으면 같은 argv 를 SSH 로 실행하고,
  root 가 필요하면 `sudo -n --` 를 붙인다 (비밀번호 프롬프트 없음; 실패 시 `permission_required`). 변경 Action 은 여전히 `Action.remote`(Ansible)만.
- **실제 버그 수정:** DB-01 은 한국어 로캘이라 `stat %F` 가 "디렉터리"로 출력되어 원격 파일 목록이 실패했다. SSHExecutor 가 로컬 `BASE_ENV` 와
  같이 `LC_ALL=C.UTF-8` 로 실행하도록 수정 (표시 명령에는 로컬과 동일하게 생략).
- **실제 버그 수정:** `ansible.builtin.command` 결과(`host | CHANGED | rc=0 >>`) 파서 추가. 이때 `=> {json}` 파싱 오프셋이 어긋난 회귀를 테스트로 발견·수정.
- 원격 화면: `REMOTE_PAGES` 에 users·groups·permissions·processes 추가, `REMOTE_OK` 에 `/api/users|groups|files|processes|ports`.

Tests: `pytest` 55 passed · i18n 0 missing · 브라우저 e2e(loopback 대상 4개 화면 + 기존 흐름) JS 오류 0.
**주의:** `lac/core` 가 다시 바뀌어 설치된 root 헬퍼가 outdated 다 → `sudo bash scripts/setup-privileged.sh` 재실행 필요.

## 2026-12-09 · Phase 4 (P2-2) DB-01 실제 원격 변경·검증

DB-01 은 이제 재사용 가능한 LAC 테스트 노드다 (REQUIREMENTS_PHASE4_6 §12). `scripts/verify_remote.py DB-01` 이 HTTP API
(GUI 와 같은 경로)로 실제 변경을 수행하고, 같은 서버에서 재조회로 검증하고, 감사 기록을 대조한 뒤 `lac-test-*` 객체를 정리한다.
**결과: 41/41 OK**, 정리 후 잔여 사용자·그룹·유닛·디렉터리 0, MariaDB 는 active 유지(테스트와 무관한 DB 변경 없음).

| 영역 | DB-01 실제 결과 |
|---|---|
| 그룹 | 생성 ✅ · 중복 생성 → `invalid` · GID 변경 ✅ · 재실행 `no_change` · 이름 변경(groupmod via `ansible.builtin.command`) ✅ · 멤버 추가 ✅ / 재실행 `no_change` · 멤버 제거 ✅ · 삭제 ✅ |
| 사용자 | 생성(보조 그룹 포함) ✅ · 수정(셸·설명) ✅ · 재실행 `no_change` · 잠금(비밀번호 없는 계정 → Ansible `no_change`, `sudo -n passwd -S` = L 확인) · 삭제(-r) ✅ — 모두 `ansible.builtin.user` |
| 파일 권한 | mkdir ✅ · chmod 0750 ✅ / 재실행 `no_change` · chgrp(멤버 아님 → `--become`) ✅ · chown ✅ · 재귀 chown → `invalid`(미지원 명시) |
| 서비스 (`lac-test-sleep.service`) | start ✅ / 재실행 `no_change` · restart ✅ · enable ✅ · disable ✅ · stop ✅ |
| 패키지 (`hello`) | install ✅ / 재실행 `no_change`(Ansible changed=false) · remove ✅ · 없는 패키지 → `failed` (Ansible FAILED: No package matching) |
| 프로세스 | 테스트 sleep 프로세스 TERM ✅ (`/proc` 재확인) |
| 권한 부족 | sudo 없는 계정(`lac-test-ns`)으로 같은 노드 접속: 서비스 재시작·그룹 생성 → `permission_required`, 변경 없음 |
| 연결 상태 | 키 미등록 계정 → `auth_failed` · 닫힌 포트 → `unreachable` (실측) |
| 감사 | 34건 모두 action·status·target(DB-01 / DB-01-lac-test-ns) 일치 |
| GUI (Playwright) | DB-01 대상 그룹 생성: 실제 `ansible … ansible.builtin.group … --become`, Ansible 출력, 검증 `getent group` 통과, 교육용 CLI `sudo groupadd`, 감사 #44 행 표시, JS 오류 0 |

- 원격 비밀번호 설정(`user.password`, `user.create` 의 password)은 **미지원**: ad-hoc Ansible 인수는 관리 서버의 명령줄에 남기 때문. 입력하면 `invalid`/`unsupported` 로 거부.
- 실제 버그 수정: ① 원격 sudo 오류가 한국어(`sudo: 암호가 필요합니다`)라 권한 부족이 `failed` 로 표시됨 → `--become` 단계의 `sudo:` 오류를 로캘과 무관하게 `permission_required` 로 분류, ② Ansible `MODULE FAILURE` 의 원인(module_stdout/stderr)을 메시지에 포함, ③ 원격 검증 중 root 전용 확인(`passwd -S`)이 실패 → `sudo -n --` 로 대상 서버에서 실행, ④ 감사 화면이 원격 `--become` 실행을 "helper" 로 표시 → `sudo (--become)`.

헬퍼 재설치 후 로컬 권한 회귀 `verify_privileged.py` (users·services·firewall·storage·luks) **37/37 OK** (2026-12-09).

## 2026-12-09 · Phase 4 (P2-3) 원격 스케줄러·스토리지·방화벽·네트워크 + 대상 서버 내부 롤백 + 토폴로지

| 영역 | 원격 구현 | DB-01 실측 (`verify_remote.py DB-01`, **82/82 OK**) |
|---|---|---|
| 스케줄러 (crontab) | 조회 SSH (`crontab -l`, 다른 사용자는 `sudo -n`), 변경 `ansible.builtin.command crontab -u USER -` (stdin), 빈 crontab 은 `crontab -r` | SSH 계정·`lac-test-u1` 의 add/toggle/update/delete ✅, guru crontab 원래 내용 그대로 복원 ✅, 없는 사용자 → `invalid` |
| 스토리지 | 이미지 생성·loop attach/detach·format(mkfs)·mount/umount·LUKS close = 로컬 계획 argv 를 `command` 모듈로 (`same_argv`). LUKS open/format 은 원격 미지원(암호가 stdin) | 이미지→loop→ext4→mount→umount→detach ✅, 마운트된 장치 포맷·OS 디스크(/dev/sda) 포맷 → deny(`failed`) ✅ |
| 방화벽 (UFW, nft) | rule add/delete, enable/disable, default, nft rule/table — **대상 서버 내부 자동 롤백과 함께만** | 9999 규칙 유지(타이머 중지 후 마감 지나도 규칙 유지) ✅ · 9998 지금 되돌리기 ✅ · 9997 무응답 → 서버 타이머가 스스로 삭제 ✅ · nft 규칙 ✅ · **UFW enable(기본 거부, SSH 규칙 없음) → 관리 SSH 끊김(ControlMaster `Broken pipe`, 검증 실패) → 롤백 예약 유지 → 서버가 스스로 UFW 비활성화, SSH 복구** ✅ |
| 네트워크 (nmcli) | add/modify/up/down/delete — 대상 서버 내부 롤백과 함께만 (복원이 여러 단계면 `sh -c "a && b"`) | 테스트 dummy 프로필 `lac-test-dummy0` 만: add ✅ · up(유지) ✅ · 주소 변경 후 무응답 → 서버가 10.255.99.1/24 로 스스로 복원 ✅ · delete ✅ · ens32/기본 경로 변경 없음 확인 |
| 토폴로지 (신규 화면) | 서버 역할로 Client→WEB→WAS→DB 구성 연결(점선) + "연결 테스트" = 출발 서버에서 실제 TCP 연결 (`bash /dev/tcp`, 서버면 SSH) | 브라우저: 관리 서버→DB-01:80 연결 거부(웹 서버 없음, 빨강), DB-01→DB-01:3306 성공(초록) |

- **대상 서버 내부 롤백**: 변경 전에 서버에 `systemd-run --unit=lac-rollback-ID --on-active=Ns -- <복원 명령>` 를 예약한다.
  유지 = 서버에서 `systemctl stop ….timer`, 지금 되돌리기 = `systemctl start ….service`, 무응답 = 서버의 systemd 가 복원.
  변경 때문에 SSH 가 끊겨 결과가 `failed` 여도 예약은 유지된다. 미리보기에 예약 단계가 첫 단계로 표시된다.
- 실제 버그 수정: ① 마지막 cron 줄 삭제 시 Ansible 이 빈 stdin 을 보내지 않아 `crontab -` 가 무한 대기 → `crontab -r`,
  ② 롤백 마감 시각을 실행 종료 시점으로 기록해 서버 타이머보다 늦게 표시 → 예약 시점 기준, ③ 롤백 유지/되돌리기
  라우트 데코레이터 위치 오류(422), ④ 스토리지 화면의 데이터 출처가 고정 문자열이라 원격에서도 로컬 명령처럼 보임 → 실제 `_source`,
  ⑤ 원격 대상 미지원 안내의 화면 목록이 고정 문자열 → 메뉴에서 계산.
- 브라우저(Playwright, 별도 인스턴스 :8010): 토폴로지 ko/light·en/dark·390px, DB-01 대상 방화벽·네트워크·스케줄러·스토리지
  데이터 출처 = `ssh -p 22 guru@192.168.111.20 …`, JS 오류 0.
- 로컬 회귀: pytest 59 통과, i18n 누락 0, `verify_unprivileged.py` 22/22, TUI import 정상.
  `lac/core` 변경으로 root 헬퍼는 다시 outdated → 재설치 후 `verify_privileged.py` 재실행 필요.

### 다음 단계 (P2)
1. ~~변경 성공 경로 실측~~ (P2-2 에서 DB-01 로 완료). DB-02/DB-03 등록 후 다중 서버 일괄 작업 실측.
2. 원격 사용자·그룹 (비밀번호는 argv 에 넣을 수 없으므로 `ansible.builtin.user` 의 password 해시를 stdin/파일 없이 전달하는 방식 설계 필요).
3. 원격 파일 touch/rename/delete, 재귀 chmod/chown (ansible.builtin.file recurse).
4. ~~대상 서버 내부 롤백 후 원격 방화벽/네트워크~~ (P2-3 완료).
5. ~~역할 기반 토폴로지~~ (P2-3 완료, TCP 연결 수준). HTTP 응답·애플리케이션 수준 검증은 P4 서비스 관리에서.

## 2026-12-09 · Phase 5 Tailscale Serve 접속 오류 수정
- 증상: `https://dev-linux-01.TAILNET.ts.net` → `{"detail":"host not allowed"}`. 원인: `~/.config/lac/config.json` 없음.
  수정: 그 파일에 `allowed_hosts` 로 Tailscale 호스트명 하나만 추가(코드의 Host 검사·CSRF·Origin 검사는 그대로, 와일드카드 없음).
- HTTPS(`X-Forwarded-Proto: https`)로 로그인하면 세션 쿠키에 `Secure` 추가. 127.0.0.1 바인딩·Funnel 미사용 유지.
- 검증: localhost·127.0.0.1·Tailscale 주소 200, 다른 Host 421, HTTPS 경유 로그인·API·CSRF 403·wss 터미널(PC·S24 크기) 정상,
  pytest 61. **사용자 실측(실제 Galaxy S24): HTTPS 로그인, 대시보드, 프로세스, 감사 화면 정상.** 상세는 VERIFICATION.md.

## 2026-12-09 · 제품 완성도 보강 ① 스토리지: Software RAID(mdadm) + LVM
Phase 6(Docker)은 보류. 기준: CLI로 만든 구성이 GUI에 보이는가 / GUI로 실제 변경되는가 / 관계가 시각적으로 이해되는가 /
장애·복구가 화면에 반영되는가 / 로컬과 원격에서 같은가.
- 신규 `lac/core/actions/lvm_raid.py`: `raid.create|fail|remove|add|stop|zero_superblock|detail`, `lvm.read`,
  `lvm.pv_create|vg_create|lv_create|lv_extend(--resizefs)|lv_remove|vg_remove|pv_remove`. 모두 원격 계획(Ansible command
  모듈 + become)과 실제 재조회 검증(`/proc/mdstat`, `pvs/vgs/lvs`, `mdadm --examine`) 포함.
- 안전장치: OS 디스크(시스템 마운트가 있는 디스크)의 장치·마운트된 장치·이미 RAID/LVM 구성원인 장치는 거부, 생성·중지·
  superblock 삭제·LV 삭제는 이름 재입력, 마운트된 LV/RAID 삭제·중지는 deny. `lvreduce`(축소)는 데이터 손실 위험으로 미제공.
- 화면: 스토리지 › **RAID · LVM** 탭 — md 배열 카드(상태 배지, `[n/m] [UU_]`, 구성원별 정상/faulty, 재동기화 진행 막대,
  실패 처리·제거·장치 추가·중지), LVM 체인 PV → VG(사용률) → LV → 파일시스템/마운트, 후보 장치(서버가 검증 규칙과 같은
  기준으로 계산), 남은 RAID superblock 정리, mdadm/lvm2 미설치 시 설치 버튼(`package.install`).
- **DB-01 실측 49/49** (`scripts/verify_volumes.py`, LAC 로 RAID 생성 포함): CLI로 만든 RAID1·LV 자동 발견, 장애(faulty) → degraded 표시 → 제거 →
  추가 → 재동기화 43.9% 표시 → 정상, RAID 위 PV/VG/LV/ext4/마운트, 온라인 `lvextend +24M --resizefs`(df 35→60 MB, 파일 보존),
  OS 디스크·중복 구성원·마운트된 LV 거부, 정리 후 잔여 0, 감사 28건 일치.
- 실측 중 고친 버그: 마운트된 LV 판정이 `/dev/VG/LV` 로 찾아 lsblk(`/dev/mapper/VG-LV`)와 어긋남 → 가드가 lvremove 오류에
  의존하던 것 수정(이제 실행 전에 deny), 화면의 LV 파일시스템·마운트 표시도 같은 이유로 비어 있던 것 수정, 로컬 후보에 OS
  디스크의 BIOS boot 파티션(`/dev/sda1`)이 보이던 것 수정.
- 로컬 첫 실행에서 `raid.create` 버그 발견(인수 앞의 `--` 때문에 mdadm 이 장치를 못 봄) → 수정, DB-01 재검증 49/49.
- 로컬(헬퍼) 실측 70/71: RAID 생성·장애·재동기화·LVM·온라인 확장 모두 실제 동작. 실패 1건은 헬퍼가 검증 항목을 변경 *후*에
  만들어 lv_extend 의 '이전 크기'가 이미 새 크기였던 버그 → 헬퍼 수정(변경 전에 생성), 헬퍼 파일도 버전 해시에 포함.
- 헬퍼 재설치 후 로컬 재실행 **71/71** (lv_extend 검증 통과). RAID/LVM 은 로컬(헬퍼)·원격(DB-01 49/49) 모두 실측 완료.
  (로컬에 mdadm·lvm2 를 LAC `package.install` 로 설치함.)
  mdadm.conf 등록·`--grow`·`--replace`·스냅숏·씬 풀은 미구현.
- 공식 문서 대조: `docs/REFERENCE_MAPPING.md` (실제로 읽은 URL만, 기능 검증 매트릭스 포함).

## 2026-12-09 · 제품 완성도 보강 ② 디스크 쿼터
- 신규 `lac/core/actions/quota.py`: `quota.read`(quotaon -p, repquota -O csv), `quota.enable`(remount usrquota,grpquota →
  quotacheck -cugm → quotaon -ug), `quota.disable`, `quota.set`(setquota -u|-g, K/M/G 단위). 시스템 마운트(/, /boot, /usr,
  /var)는 거부, xfs 는 remount 불가라 거부, remount 는 fstab 에 기록되지 않음을 확인 단계에서 안내.
- 화면: 스토리지 › **쿼터** 탭 — 파일시스템별 적용 상태(user/group on/off), 사용자·그룹 표(사용/soft/hard 막대, 파일 수,
  상태 배지 한도 이내/soft 초과/hard 도달, 남은 유예 시간 = 대상 서버 시계 기준), 한도 설정·수정, 쿼터 켜기/끄기.
- **DB-01 실측 22/22** (`scripts/verify_quota.py`): CLI 한도 발견, soft 초과 → 유예, hard 에서 쓰기 차단, 한도 올린 뒤 복구.
- **미검증**: 로컬 쿼터 실행(헬퍼 재설치 후), 화면 스크린샷(다음 UI 일괄 점검에서).

## 2026-12-09 · 제품 완성도 보강 ③ POSIX ACL
- 신규 `lac/core/actions/acl.py`: `acl.set`(setfacl -m [-d]), `acl.remove`(-x), `acl.clear`(-b), getfacl 파서(실효 권한·
  default 포함). 권한 판단은 chmod 와 같음(자기 파일은 직접, 그 외 헬퍼/--become). 원격은 같은 setfacl 인수를 Ansible
  command 모듈로(ansible.posix.acl 은 ansible-core 에 없음).
- 화면: 파일과 권한 › 상세 패널에 **ACL 카드** — 접근 ACL·기본 ACL 표, mask 로 제한된 항목은 "실효" 배지, 항목 추가/삭제/전체 삭제.
- **DB-01 실측 23/23** (`scripts/verify_acl.py`): CLI setfacl 발견, 실제 사용자로 읽기/쓰기 가능 여부 확인, mask 제한, 상속, 삭제.
- **미검증**: 로컬 ACL 실행(헬퍼 재설치 후).

## 2026-12-09 · 제품 완성도 보강 ④ 인프라 서비스 + SSH/SFTP
- 신규 화면 **인프라 서비스** (시스템 › 인프라 서비스, 원격 지원): SSH, 시간 동기화, BIND9, DHCP, NFS, Samba, Nginx, Apache,
  Tomcat9, MariaDB 각각 패키지(dpkg-query) → 유닛(systemctl show, PID) → LISTEN 포트를 한 줄로 표시. 포트는 root 로 읽은
  `ss -p` 소켓 소유자가 그 유닛의 프로세스(cgroup)일 때만 초록, 다른 프로그램이면 그 이름을 표시(예: 53/udp = systemd-resolve).
- 버튼: 설치, 설정 검사(`sshd -t`, `nginx -t`, `named-checkconf -z`, `dhcpd -t`, `exportfs -v`, `testparm -s`,
  `apache2ctl configtest`, `mariadb-admin ping`), 시작/중지/재시작, 로그.
- **SSH/SFTP 상세**: `sshd -T`(사용자 기준 `-C user=`) 실제 적용 설정, sshd_config(.d) 의 Match 블록, ChrootDirectory 경로 검사
  (모든 단계 root 소유·그룹/기타 쓰기 불가), SFTP 서브시스템 여부.
- **DB-01 실측 24/24** (`scripts/verify_infra.py`): 실제 MariaDB/sshd, nginx 설정 오류 → 실패 → 복구, SFTP chroot 실제 전송·
  권한 오류로 실제 로그인 실패·복구.
- **미구현**: GUI 에서 sshd/SFTP 설정 변경, 서비스별 세부 관리(NFS export, Samba share, DNS 레코드, DHCP 범위) — 다음 단계.

## 2026-12-09 · 제품 완성도 보강 ⑤ NFS
- 설정 파일 공통 방식 `lac/core/managed.py`: LAC 는 `# BEGIN LAC <id>` ~ `# END LAC <id>` 블록만 수정(관리자가 직접 쓴 줄은 보존).
  로컬은 후보 파일 검증 → 교체 + `.lac-bak`, 원격은 같은 표식의 `ansible.builtin.blockinfile` (backup, validate).
- NFS: 공유 추가·변경·삭제 (`/etc/exports.d/lac.exports` + `exportfs -ra`, `exportfs -v` 로 검증), 시스템 디렉터리 거부,
  no_root_squash 확인 요구, 클라이언트 마운트 (`mount -t nfs`, findmnt 검증).
- 인프라 서비스 › NFS 패널: 서버 디렉터리 → 허용 클라이언트(실제 적용 옵션) → 지금 연결된 클라이언트(2049) 흐름, 직접 작성한 공유와
  LAC 공유 구분, "설정됨 / 공유 중" 구분, 이 서버의 NFS 마운트와 umount.
- **DB-01 실측 22/22** (`scripts/verify_nfs.py`): CLI 공유 발견, LAC 공유, root_squash 실제 적용(nobody 소유), ro 전환 후 쓰기 실패, 삭제.
- **미검증**: 다른 서버를 클라이언트로 쓰는 경우(DB-01 한 대뿐이라 자기 자신이 클라이언트), 로컬 실행(헬퍼 재설치 필요).

## 2026-12-09 · 제품 완성도 보강 ⑥ Samba
- Samba 공유 추가·변경·삭제 (smb.conf 의 LAC 블록, testparm 검사 후 교체, smbcontrol reload), Samba 사용자 추가(로컬, 비밀번호 stdin)·삭제,
  인프라 서비스 › Samba 패널: 클라이언트 경로 → 허용 사용자 → 서버 디렉터리 → 지금 연결(smbstatus) 흐름, pdbedit 사용자 목록.
- **DB-01 실측 18/18** (`scripts/verify_samba.py`): 직접 쓴 공유 발견, 실제 smbclient 업로드(디스크에 그 사용자 소유), 세션 표시,
  허용되지 않은 사용자 거부, 읽기 전용 전환 후 업로드 거부, 사용자 삭제 후 로그인 거부.
- **원격 Samba 비밀번호 설정은 미지원**(Ansible 인수로 비밀번호가 전달되므로 거부) — 원격 사용자 비밀번호와 같은 이유.
- **미검증**: Windows 클라이언트, 로컬 실행(헬퍼 재설치 필요).

## 2026-12-09 · 제품 완성도 보강 ⑦ DNS (BIND9)
- 영역 추가·삭제 (영역 파일 SOA/NS 헤더 + named.conf.local 선언, 각각 named-checkzone / named-checkconf 검사 후 반영, rndc reconfig),
  레코드 A/AAAA/CNAME/MX/TXT/PTR/NS 추가·삭제 (영역 파일 LAC 블록, SOA serial +1, rndc reload, dig 로 서버에 직접 질의해 검증).
- 인프라 서비스 › DNS 패널: 영역별 레코드 표(직접 작성한 영역 포함, BIND 가 실제로 읽는 형태), named-checkzone 결과, dig 질의 상자.
- **DB-01 실측 28/28** (`scripts/verify_dns.py`). 실측에서 버그 1건 발견·수정: 깨진 영역 파일에서 레코드 추가가 거부될 때도 serial 이
  먼저 바뀌던 문제 → serial 변경도 named-checkzone 검사 후에만 반영.
- **미구현**: secondary 영역·zone transfer, DNSSEC, DHCP/NTP 세부 관리.

## 2026-12-09 · 제품 완성도 보강 ⑧ 시간 동기화 (timesyncd / chrony)
- 인프라 서비스 › 시간 동기화 패널: 상위 소스(chrony 상태 기호·reach 8회·offset / timesyncd 서버) → 이 서버(stratum, offset) → 시간을 받는 클라이언트(allow, 123/udp).
- chrony 소스 추가·삭제(`sources.d/lac.sources` + `chronyc reload sources`), 네트워크에 시간 제공(`conf.d/lac.conf` allow + 재시작),
  `timedatectl set-ntp`(CanNTP=yes 일 때만).
- **DB-01 실측 23/23** (`scripts/verify_time.py`): timesyncd → chrony 전환, 실제 NTP 요청이 allow 전 무응답 / 후 응답 / 삭제 후 무응답, 원상 복구.
- 발견: Ubuntu 22.04 의 chrony 는 timedatectl set-ntp 가 지원하지 않음(CanNTP=no) → 실행 전 거부하고 chrony 서비스 사용 안내.

## 2026-12-09 · 제품 완성도 보강 ⑨ DHCP (isc-dhcp-server)
- 인프라 서비스 › DHCP 패널: 서브넷별 주소 풀(사용률 막대) → 클라이언트 옵션 → 활성 임대(MAC, 호스트명, 만료), INTERFACESv4, dhcpd -t 결과, 고정 할당.
- 인터페이스에 DHCP 제공(그 인터페이스의 IPv4 네트워크로 서브넷 자동 결정, 범위 검사, 기본 경로 인터페이스는 이름 재입력 요구 — VMware/공유기
  DHCP 와 충돌 방지), 제공 중지, 고정 할당 추가·삭제. 모든 dhcpd.conf 변경은 dhcpd -t 검사 후 반영.
- **DB-01 실측 18/18** (`scripts/verify_dhcp.py`): veth + 네트워크 네임스페이스로 격리된 실제 DHCP 클라이언트가 임대를 받고, 고정 할당 주소로
  바뀌는 것까지 확인. 원격 검증 버그(AppArmor 때문에 Ansible 임시 파일 검사 실패) 발견·수정.

## 2026-12-09 · 제품 완성도 보강 ⑩ WEB → WAS → DB (Nginx · Tomcat · MariaDB)
- Nginx 패널: `nginx -T` 의 server 블록(직접 작성한 사이트 포함, 파일 표시) → 클라이언트 포트 → server_name → proxy_pass(WAS) / root 흐름,
  사이트 추가(정적 / 리버스 프록시)·삭제, 선택한 서버에서 실제 HTTP 요청(curl: 코드, 시간, 연결 주소, Server 헤더).
- MariaDB 패널: 버전, bind 주소·포트, 연결 수, DB, 계정, Galera(wsrep) 상태. Tomcat 패널: 배포된 웹앱 + HTTP 요청.
- 새 공통 기능 `Action.undo`: 단계가 실패하면 변경 전에 만들어 둔 되돌리기 단계를 같은 경로(헬퍼/Ansible)로 실행 — nginx 처럼 파일 하나만으로 검사할 수 없는 설정에 사용.
- **DB-01 실측 23/23** (`scripts/verify_web.py`): nginx → Tomcat 프록시 200, Tomcat 중지 시 502 → 복구 200, nginx -t 실패 시 이전 사이트 파일로 정확히 복원.

## 2026-12-09 (end of day) · 제품 완성도 보강 ⑪ 원격 데이터 영역 (진행 중)
- **완료·DB-01 검증**: 원격 백업(생성·목록·검증·복원·`../` 항목 거부), 무결성(해시·비교·기준선 생성/검사, 변경·새 파일 탐지),
  파일 touch·rename·delete — `scripts/verify_data.py DB-01` A–I 26/26. 결과(archive, .sha256, manifest)는 노드에서 만들어지고
  관리 서버에는 생기지 않음을 확인. 검증 실패 시에도 결과 데이터(파일별 OK/FAILED)를 반환하도록 runner 수정.
- **토폴로지 애플리케이션 확인**(커밋 0ea79b6): WEB/WAS HTTP 코드, DB 인사 패킷(“Host … not allowed” 포함). 미리보기에서 원격 읽기를 SSH 로 표시.
- **미완성**: 원격 압축 — zip/tar.xz 생성·목록·해제·zip-slip 거부까지 DB-01 통과(섹션 J 일부), **암호화 zip 원격 해제가
  FileNotFoundError 로 중단**(guard 가 관리 서버의 로컬 파일을 읽음). 7z 거부 확인은 실행되지 않음. 화면 확인 안 함. → docs/NEXT_SESSION.md
- 회귀: pytest 85 통과, i18n 누락 0, 로컬 일반 권한 22/22, TUI import 정상.
- 미검증: 헬퍼 outdated 상태라 최근 기능들의 로컬 root 경로 전부. :8000 은 아직 이전 코드(pid 109982).

## 2026-12-10 · ⑪ 원격 데이터 영역 완료
- 원격 압축 마무리: 암호화 zip 원격 해제는 관리 서버 파일을 읽지 않고 `invalid`(비밀번호를 원격으로 보내지 않음), 7z 는 원격 미지원 `invalid`.
- **DB-01 실측 37/37** (`scripts/verify_data.py`): 백업·무결성·파일 작업·압축(zip/tar.xz 생성, 목록, 해제, zip-slip 거부, 암호화/7z 거부).
- 화면: 백업·압축·무결성 페이지가 DB-01 대상에서 노드의 데이터를 표시(ko/en, light/dark, 390px, JS 오류 0).
- :8000 을 새 코드로 재시작(DB 백업 후). Tailscale Serve 는 재개 후 "No serve config" 상태 — 선택 기능이라 변경하지 않음.
- 남은 일: 헬퍼 재설치 후 최근 기능들의 로컬 root 경로 검증 (docs/NEXT_SESSION.md 5.1).

## 2026-12-10 · 로컬 root 헬퍼 회귀 103/103
- 헬퍼 재설치 후 `verify_privileged.py`(users, services, firewall, storage, luks, raid-lvm + 새 acl, quota, infra) 103/103.
- 관리 서버에서 의도적으로 실행하지 않은 것: NFS·Samba·DNS·DHCP·chrony·Nginx 의 로컬 경로(관리 서버에 서버 프로그램 설치·실행 필요),
  테스트 사용자 권한으로의 실제 쓰기(ACL 접근, 쿼터 초과 — DB-01 에서는 검증됨), network·auto-rollback. → 로컬 미검증으로 유지.
- 관리 서버에 남는 변경: quota 패키지 설치(서비스 inactive). mdadm·lvm2 는 이전부터 설치됨.

## 2026-12-10 · 제품 완성도 보강 ⑫ SSH/SFTP — 그룹 SFTP 전용 chroot
- 인프라 → SSH/SFTP 상세: "SFTP 전용 그룹" 추가(Match Group + ChrootDirectory + ForceCommand internal-sftp, sshd_config 끝의 LAC 블록,
  `sshd -t -f` 검증 후 reload), LAC 블록 표시·삭제, 사용자별 실제 chroot 경로(%u/%h 전개) 소유권 검사.
- 보호: 관리자 그룹, LAC 가 접속하는 계정이 속한 그룹은 거부(셸을 잃어 LAC 가 잠김).
- **DB-01 실측 21/21** — 실제 ssh/sftp 로그인으로 셸 거부, chroot 안 업로드, /etc 접근 불가, 잘못된 권한 시 로그인 실패와 원인 표시, 제거 후 셸 복구.
- 관리 서버(로컬) 경로는 dev-linux-01 의 sshd 설정을 바꾸게 되므로 실행하지 않음(미검증).

## 2026-12-10 · 제품 완성도 보강 ⑬ MariaDB 데이터베이스·계정·권한
- MariaDB 패널: 데이터베이스 생성·삭제, 계정('사용자'@'호스트') 생성·비밀번호·삭제, 데이터베이스 단위 권한 부여·회수, mysql.db 권한 목록.
- 원격 비밀번호 전달 방식 `remote.secret_file` 추가: 명령줄·Ansible 인자에 비밀번호가 없고, 0600 파일로 보낸 뒤 양쪽에서 삭제.
- **DB-01 실측 29/29** (실제 로그인으로 권한 적용 확인, 따옴표·역슬래시 비밀번호, 감사·파일에 비밀번호 없음).
- WAS→DB: 관리 서버 IP 계정을 만들면 토폴로지 DB 확인이 "host not allowed" → 정상 인사 패킷으로 바뀜(인사 패킷 읽기 버그 수정).
- 로컬(관리 서버) 경로는 MariaDB 서버가 없어 미검증. 헬퍼는 core 변경으로 다시 outdated.

## 2026-12-10 · 제품 완성도 보강 ⑭ 원격 사용자 비밀번호
- 원격 서버에서도 사용자 생성 시 비밀번호, 비밀번호 변경이 가능 (기존: 거부). MariaDB와 같은 0600 파일 채널로 chpasswd 에 전달.
- **DB-01 실측 9/9** (/etc/shadow 해시 직접 대조, 감사·화면·남은 파일에 비밀번호 없음), 회귀 verify_remote 82/82.

## 2026-12-10 · 제품 완성도 보강 ⑮ Tomcat 애플리케이션 배포
- Tomcat 웹앱 패널: 서비스 상태, 앱 목록(.war 여부·압축 해제 여부), 서버에 있는 .war 배포·재배포·배포 해제.
- 검증은 "압축 해제 폴더가 .war 복사 이후에 생겼는지"(root) + 실제 HTTP 응답. **DB-01 실측 19/19**.
- 서비스 카드의 포트 배지가 "8080/t cp" 처럼 깨지던 표시 문제 수정.
- 로컬 경로 미검증 (관리 서버에 Tomcat 없음).

## 2026-12-10 · 제품 완성도 보강 ⑯ Apache 가상 호스트
- Apache 사이트 패널: apache2ctl -S 로 읽은 가상 호스트(파일:줄, 별칭), 클라이언트 → apache2 → DocumentRoot/ProxyPass 흐름,
  LAC 사이트 추가(정적/리버스 프록시, 필요 시 Listen 줄·mod_proxy_http)·삭제, configtest 실패 시 되돌림.
- **DB-01 실측 29/29** (이름 기반 가상 호스트, Listen 충돌 거부, 깨진 설정 복구 포함).
- 실측 중 DB-01 DNS 장애 발견(원인 미확인, LAC 네트워크 작업은 재현 시험으로 제외) → systemd-resolved 재시작으로 복구.
- 로컬 경로·HTTPS 사이트 미검증.

## 2026-12-10 · 제품 완성도 보강 ⑰ 원격 LUKS · Samba 비밀번호 · sshd 설정
- 원격 서버 LUKS 생성·열기(0600 키 파일), 암호화 화면 원격 지원(GPG 는 관리 서버 전용으로 안내). **DB-01 19/19**.
- 원격 Samba 비밀번호 설정. **DB-01 21/21** (실제 smbclient 로그인).
- sshd 전역 설정 변경·되돌리기 (sshd_config.d/10-lac.conf, sshd -t, 잠금 방지 가드). **DB-01 24/24**.
- 원격 작업의 "CLI 대응"에 ansible 명령이 표시되던 문제 수정. 회귀 verify_web 23/23, verify_sftp 21/21.
- RAID 배열을 /etc/mdadm/mdadm.conf 에 기록·제거 (ARRAY 줄 + update-initramfs). **DB-01 13/13**. 실제 재부팅은 미검증.
- 로컬 권한 회귀 104/108: 실패 4건은 모두 mdadm.conf 기록. 원인은 헬퍼가 설정 파일 블록 편집(API 단계)을 전부 거부하던 기존 버그로,
  NFS·Samba·DNS·chrony·DHCP·웹 사이트·sshd 의 로컬 변경 경로도 같은 이유로 실행된 적이 없었음. 수정 완료, 헬퍼 재설치 후 재검증 필요.
- 헬퍼 수정 후 로컬 권한 회귀 **108/108** (mdadm.conf 기록·제거 포함). 다른 설정 블록 편집의 로컬 경로는 같은 메커니즘이지만 관리 서버에서 미실행.
- Nginx HTTPS 사이트 (자체 서명 인증서, openssl). **DB-01 16/16** (실제 클라이언트에서 인증서 CN/SAN, 신뢰 거부, -k 응답 확인).
- RAID 무중단 교체(--replace)와 RAID 1 미러 추가(--grow). **DB-01 18/18** (데이터 체크섬 유지, degraded 없음).
- /etc/fstab 부팅 시 마운트 (UUID + nofail, findmnt --verify 사전 검사). **DB-01 17/17**. 실제 재부팅은 미검증.
- 프로세스 우선순위 변경 (renice, NI 열) · 비밀번호 만료 정책 (chage). **DB-01 22/22** (만료된 계정의 실제 로그인 거부 확인).
- 로컬 권한 회귀 **128/128**: chage, renice, RAID replace/grow, fstab 로컬 경로 모두 헬퍼로 통과. /etc/fstab 원래 내용과 동일.
- 서비스 mask/unmask, 기본 부팅 타깃 (systemctl set-default), at 한 번 실행 작업. **DB-01 23/23** (at 작업이 실제로 실행됨 확인).
- 테스트 정리가 apt remove 만 해서 DB-01 에 rc 패키지와 mask 가 남던 문제 발견 → purge 로 정리, 모든 테스트 정리를 purge 로 변경.
- 네트워크: 호스트 이름 변경 (hostnamectl + 127.0.1.1 줄), /etc/hosts 항목 추가·삭제 탭. **DB-01 18/18**. getent hosts 가 IPv6(mDNS) 를 먼저 돌려주는 문제를 실측으로 찾아 ahostsv4 로 확인.
- 로컬 권한 회귀 **135/135** (헬퍼 0e124565): mask 거부, /etc/hosts 항목 추가·삭제 (파일 원상복구 확인) 포함.
- 로그: logger 테스트 메시지, 저널 저장 방식 (persistent/volatile, journald drop-in), vacuum, logrotate -d/-f. **DB-01 27/27**. 파일 하나만 logrotate -f 하면 logrotate.conf 의 su root adm 이 빠져 거부되는 실제 동작을 화면에 설명.
- 네트워크: 프로필 고정 경로 (ipv4.routes) + 대상 서버 자동 롤백. **DB-01 14/14**, 전체 원격 회귀 82/82. network.modify 가 같은 값이면 no_change. 연결 상세의 현재 적용값(IP4)이 비어 있던 문제, 폼 열이 미리보기 아래로 잘리던 문제 수정.
- 로컬 권한 회귀 **138/138** (헬퍼 04c7e2e7): logger, vacuum, logrotate -d 포함.
- 패키지: apt-mark hold/unhold, dpkg --verify (변경·삭제된 파일 표시), dpkg -S (파일 소유 패키지), 의존성/역의존성. **DB-01 17/17**. hold 된 패키지가 설치 목록에서 사라지던 버그 수정.
- 프로세스 상세 서랍: 부모 계보·자식 (pstree/ps --ppid), cgroup 기준 systemd 유닛, /proc status·cmdline·limits. **DB-01 10/10**.
- 스케줄러 systemd 타이머: 표 (다음/마지막 실행, 결과), systemd-analyze calendar 검사, LAC 타이머 만들기·지금 실행·삭제. **DB-01 15/15** (20초 타이머가 실제로 실행됨 확인).
- 로컬 권한 회귀 **146/146** (헬퍼 6e383858): systemd 타이머 생성·실행·삭제, 패키지 hold/unhold 포함.
- 패키지 업그레이드 원격 지원 (Ansible apt), 고정 패키지 경고·제외, 전체 업그레이드 검증 강화. **DB-01 13/13** (실제 다운그레이드 → 업그레이드).
- LVM 스냅숏 만들기·병합(되돌리기), 스냅숏 Data% 표시. **DB-01 11/11** (실제로 파일이 스냅숏 시점으로 돌아감 확인).
- 로컬 권한 회귀 **150/150** (헬퍼 b2443db9): LVM 스냅숏 생성·병합 포함.
- GPG 파일 암호화·복호화 원격 지원 (패스프레이즈는 0600 파일, 명령줄·Ansible 인수에 없음), 검증은 대상 서버에서 복호화·비교. **DB-01 13/13**.
- 로컬 권한 회귀 **150/150** (헬퍼 aef6c79f, GPG 원격 변경 후).
- 원격 chown/chgrp/chmod -R 지원, -R 은 로컬·원격 모두 find 로 하위 전체 검사. **DB-01 13/13** (심볼릭 링크 대상 미변경 확인).
- 로컬 권한 회귀 **153/153** (헬퍼 55fc922d): chown -R 헬퍼 경로 포함.
- 증분 백업 (tar --listed-incremental, 레벨 표시, 체인 순서 복원 시 삭제 파일까지 재현). **DB-01 19/19**, 로컬 체인 복원 확인.
- rsync 폴더 미러링 (시험 실행, --delete 확인 시 삭제 대상 표시, 이미 동기화 시 no_change). **DB-01 16/16**, 로컬 확인. 좁은 화면 폼 넘침 수정.
- 파티션 (parted: 테이블 만들기·추가·삭제), 루프 --partscan. **DB-01 18/18**. 시스템 디스크 파티션 포맷을 거부(deny)하도록 안전 수정.
- 스왑: 스왑 파일 만들기 (dd·chmod 600·mkswap·swapon, 선택 fstab), swapon/swapoff, 삭제, 스왑 파티션 포맷(mkswap), 스토리지 "스왑" 탭. **DB-01 20/20**.
- sudo 권한: 사용자 상세의 "sudo 권한" (sudo -l -U), /etc/sudoers.d/lac-user-이름 규칙 추가·삭제 (visudo 검사, 0440, NOPASSWD 는 명령 목록일 때만). **DB-01 21/21**.
- SSH 키: 사용자 상세의 "SSH 키" (authorized_keys 목록, SHA256 지문), 키 추가·삭제 (LAC 블록, 700/600 소유자 보정). **DB-01 15/15**, 실제 키 로그인 성공·삭제 후 거부 확인.
- 로그인 기록: 로그 화면 "로그인 기록" 탭 (last: wtmp, lastb: btmp 주소·사용자별 실패 집계). **DB-01 6/6**.
- 커널과 시간 (새 화면): sysctl 현재 값 + 부팅 시 설정 파일 순서, 설정 (지금 / 부팅 시 99-zz-lac.conf), 부팅 설정 삭제, 검색; 시간대 보기·변경 (timedatectl). **DB-01 21/21**.
- APT 저장소 보기: 패키지 화면 "저장소" 탭 (한 줄 형식 + deb822, Signed-By, 주석 처리 여부, apt 색인이 없는 구성요소 표시). **DB-01 5/5**.
- 로컬 권한 회귀 **176/176** (헬퍼 f7a4877a): 파티션·스왑·sudo·SSH 키·lastb·sysctl 포함.

## UI/UX 통합 품질 개선 (2026-12-10)
- 자동 브라우저 점검 도구 `scripts/ui_audit.py` (모든 화면·탭·서랍·폼, 5개 화면 조건): 수정 전 192개 화면 중 53개 지적 → 수정 후 237개 화면 0개.
- 모든 화면 상단에 관리 대상 서버 표시, 파일 탐색기 1366px 대응, 마운트 가상 파일시스템 표시 오류 수정, 비활성 버튼 이유 표시,
  마스크된 서비스의 잘못된 "시작" 버튼 수정, 서비스 ↔ 리스닝 포트 연결 표시, 네트워크 외부 경로 다이어그램, 로딩 중 "항목 없음" 오표시 수정,
  별칭 서비스 중복 표시 수정. 전·후 스크린샷: docs/screenshots/ui-polish/.
- 미검증: 실제 프로젝터 화면, 스크린 리더, 변경 후 실제 스마트폰.
- 하루 마감 (2026-12-10): 자동 UI 점검 237개 화면 문제 0건, pytest 116 통과, 기존 실측(로컬 176/176, DB-01 시나리오)은 이번에 반복하지 않음.
  **root 헬퍼 outdated** (설치 f7a4877a, 앱 8e23a9d7) — 재설치 전까지 로컬 root 작업 거부. 다음 단계: Security Assurance & Trust 지시서 적용 (보안 검사 아직 시작 안 함).
- 로컬 권한 회귀 **176/176** (2026-12-11, 헬퍼 9b3702e0): RAID superblock 삭제 후 udev 반영 수정 포함. 헬퍼 current.
