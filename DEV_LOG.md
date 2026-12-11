# Dev log

## 2026-12-04
- Saved the spec to `docs/REQUIREMENTS.md`; checked the environment: Ubuntu 22.04.5, Python 3.10, `sudo -n`
  unavailable, no git/pip/venv/p7zip/cryptsetup. Git unpacked user-locally; venv via `--without-pip` + get-pip.
- Core: executor (argv only), registry, runner (validate → guards → precheck → plan → local/helper →
  verify → audit), audit log, root helper protocol, policy guards. Users/groups/files/archive actions.
- All 18 areas' actions (74 actions, 62 helper-allowed) + `scripts/setup-privileged.sh` (helper, helper-only
  sudo rule, test unit, optional dev rule).
- Web: FastAPI app, auth (scrypt, sessions, CSRF, throttling, Host allow-list, CSP), rollback manager,
  terminal PTY↔WebSocket with password ticket, command guide.
- Frontend SPA (vanilla ES modules, i18n ko/en, light/dark), 20 pages; Playwright screenshot loop.
  Fixed: syntax error in permissions page, empty disks (`df -T` + `--output`), clipped chart axis labels,
  snap loops cluttering the storage tree, narrow-screen header/perm wrapping.
- Textual TUI reusing the runner; headless pilot test.
- Tests (49) and browser e2e (chmod, ZIP-AES). Real unprivileged verification found and fixed two bugs:
  backup checksum check ran in the wrong directory; cron update/toggle/delete had no verification
  (now: `crontab -l` must equal the content written).
- Waiting for the user to run the privileged setup to verify root actions.

## 2026-12-04 (UI design pass)
- Plugins added (ponytail, ui-ux-pro-max, rtk); CLAUDE.md now states that REQUIREMENTS/CLAUDE.md win over plugin
  guidance, that the §7 architecture and i18n/theme structure are not "unnecessary abstraction", and that docs and
  on-screen GUI-CLI explanations are not shortened.
- Design system chosen with ui-ux-pro-max and written to `docs/DESIGN.md`: Swiss-minimal dense operations
  console, slate-navy neutrals, one trust-blue accent, violet for "permission required", local font stacks
  (CSP `self`), 4 px grid, radius/shadow/motion tokens, chart palette, component rules, accessibility checklist.
- `app.css` rewritten on those tokens with every existing class kept (pages unchanged structurally). New:
  focus rings, reduced-motion, desktop nav rail (`lac.nav`), mobile drawer + backdrop + Esc, terminal/code tokens.
  Hard-coded colours in JS (stderr, firewall highlight, xterm theme) now read CSS variables; three remaining
  literal strings ("live", "connected", "Server unreachable") became i18n keys.
- Screenshot review fixes: command guide as masonry (no equal-height gaps), explorer permission/date cells no longer
  wrap, empty dataTable toolbars hidden, read-only media get a neutral usage bar instead of red 100 %, audit
  "duration" column was labelled "time", narrow search fields full width, processes numeric cells nowrap.
- The root helper had been installed by the user, so `verify_privileged.py` ran for the first time. It found a
  real bug (`firewall.rule_delete_spec` KeyError) and several script bugs; see VERIFICATION.md.

## 2026-12-07 · 학생용 설치와 배포 검수

- Ubuntu 가상환경 패키지를 사용하도록 설치 절차를 정리하고 기본 런타임 의존성 버전을 이번에 설치·검증한 버전으로 고정했다.
- 포그라운드에서 실제 접속 주소를 안내하고 주소·포트 검증, 포트 충돌 및 Ctrl+C 종료 처리를 추가했다.
- 최초 계정 생성을 원자적으로 처리하고 복구 시 이전 관리자 및 세션을 폐기한다. 터미널의 일회용 티켓은 WebSocket 첫 메시지로 전달한다.
- 코드 변경을 사용자 권한으로 헬퍼에 재설치할 수 있게 하던 개발 전용 sudo 규칙 생성 옵션을 제거했다. 이 스크립트는 기존 머신의 수동 설치 규칙을 삭제하지 않는다. 과거 개발 옵션 사용자는 VERIFICATION.md의 제거 안내를 참고한다.
- 작업 인수가 바뀌면 새 미리보기가 도착할 때까지 실행 버튼을 잠근다. 검증용 파일은 실행마다 고유한 임시 폴더에서 만든다.
- 실제 대시보드, 명령어 가이드 및 Suite 마스코트를 README에 수록했다. 실제 브라우저·Linux 재검수와 이전 특권 작업의 기록은 VERIFICATION.md에 있다.

## 2026-12-09 · Phase 4 P1 — 원격 서버 Inventory, SSH, Ansible

- 확장 요구사항을 `docs/REQUIREMENTS_PHASE4_6.md` 로 정리하고 CLAUDE.md 에 우선순위(시스템 보호 > Phase 4~6 > 최초 요구사항 > 아키텍처 > 플러그인)를 반영했다. 최초 `docs/REQUIREMENTS.md` 는 그대로 둔다.
- 분석 결과: query/validator/verify 코드는 `ex.run`, `read_text`, `stat`, `uname`, `loadavg`, `list_dir` 만 사용한다. 그래서 별도 AnsibleExecutor 계층 대신 **같은 인터페이스의 `SSHExecutor`** 를 추가하고, 변경만 Ansible 모듈로 실행하도록 Runner 에 원격 분기를 넣었다. 기존 LocalExecutor·헬퍼 경로는 바뀌지 않았다.
- `Action.remote` 필드 추가: 서비스 6종, 패키지 3종, `file.mkdir`, `file.chmod` 에 Ansible 계획을 붙였다. 원격 교육용 CLI 는 각 Action 의 로컬 `plan` 에서 자동으로 만든다(로컬 미리보기는 변화 없음).
- 웹: `X-LAC-Target` 헤더 + 미들웨어 허용 목록(REMOTE_OK). 그 밖의 API 는 원격 대상일 때 409 를 돌려 관리 서버 자신의 데이터가 원격 데이터로 보이는 일을 막는다. `RemoteError` → 502.
- GUI: 서버 화면(카드형 상태, 마지막 정상 데이터, 관리 서버 설정, 호스트 키 비교·신뢰, 연결 테스트, 일괄 서비스 작업), 사이드바 호스트 카드를 대상 전환기로 재사용, 미지원 화면 안내, 대시보드/터미널/작업 대화상자의 원격 표시. UI/UX Pro Max 는 새 디자인 시스템을 만들지 않고 기존 DESIGN.md 를 유지한 채 상태 표시(색+아이콘+텍스트), 비동기 버튼 로딩 규칙 확인에만 사용했다.
- ansible-core 2.17.14 를 `.venv-ansible` 에 설치(2.18+ 는 Python 3.11 이상 필요, 이 VM 은 3.10.12). `./install.sh --with-ansible` 추가.
- 검증 중 발견·수정한 문제: ① ControlPath 가 108바이트 제한을 넘음 → 런타임 디렉터리로 이동, ② `ansible -m ping -a '{}'` 가 "extra params" 오류 → 인수가 없으면 `-a` 생략, ③ 원격 실패 메시지가 일반 stderr 로 덮어써짐 → 원격 메시지 유지, ④ 원격 결과의 CLI 설명이 "내부 API" 로 표시됨 → 원격 전용 문구.

## 2026-12-09 · Phase 4 P2-1 원격 사용자·그룹·파일 권한·프로세스/포트

- 기존 query 코드가 이미 executor 만 사용하므로 라우트(`/api/users|groups|files|files/detail|processes|ports`)를 `ex_for()`/`runner_for()` 로 바꾸고 `REMOTE_OK`/`REMOTE_PAGES` 에 추가했다. 원격에서 파일 접근 판정 계정은 SSH 계정이다.
- Runner: 원격 계획이 없는 **읽기 전용** Action 은 같은 argv 를 SSH 로 실행하고 root 가 필요하면 `sudo -n --` 를 붙인다. 변경 Action 은 기존대로 `Action.remote`(Ansible)만.
- 원격 계획 추가: group.create/delete/add_member/remove_member, file.chown/chgrp(비재귀), process.kill. 멱등 모듈이 없는 gpasswd·kill 은 `remote.command_step` (`ansible.builtin.command` argv, 셸 없음).
- 실제 DB-01 에서 조회만 수행하다 한국어 로캘 때문에 `stat %F` 파싱이 깨지는 버그 발견 → SSHExecutor 가 `LC_ALL=C.UTF-8` 로 실행. 원격 `find` 에 `%Y` 를 추가해 링크된 디렉터리도 표시.
- `ansible.builtin.command` 의 `rc=N >>` 출력 파서를 추가하면서 `=> {json}` 오프셋 회귀를 새 테스트로 잡았다.

## 2026-12-09 · Phase 4 P2-2 DB-01 실제 원격 변경 검증

- 원격 계획 추가: user.create(비밀번호 제외)/modify/lock/unlock/delete (`ansible.builtin.user`), group.modify (`groupmod` argv via `ansible.builtin.command` — group 모듈은 이름 변경 불가), user.set_primary_group.
- Runner: 원격 검증 중 `privileged=True` 확인은 대상 서버에서 `sudo -n --` 로 실행 (로컬 헬퍼는 원격에 절대 사용 안 함).
- `scripts/verify_remote.py`: API 경유 실제 변경·재조회 검증·감사 대조·정리. DB-01 41/41.
- 실측으로 발견한 버그: 대상 서버 로캘의 sudo 메시지 → 권한 부족 오분류, MODULE FAILURE 원인 누락, 감사 화면 "helper" 오표시. 모두 수정.
- 지시 반영: 최종 로드맵(Phase 4→5→6→Security Assurance & Trust)과 테스트 VM 원칙을 REQUIREMENTS_PHASE4_6 §12, CLAUDE.md 에 기록.

## 2026-12-09 · Phase 4 P2-3 원격 스케줄러·스토리지·방화벽·네트워크, 대상 서버 내부 롤백, 토폴로지
- 원격 crontab (`command_step` + stdin), 원격 스토리지(`same_argv`: 로컬 계획의 argv 를 `ansible.builtin.command` 로).
- 대상 서버 내부 롤백: Runner `_arm_step` 이 변경 전에 `systemd-run --on-active` 타이머를 서버에 예약, RollbackManager 는
  원격 항목을 기록만 하고(로컬 타이머 없음), 유지/되돌리기는 그 서버에서 `systemctl stop/start`. 실패 결과여도 예약 유지.
- 원격 방화벽(UFW/nft)·네트워크(nmcli) 계획은 이 롤백이 있을 때만. 관리 포트 가드에 원격 서버의 SSH 포트 추가.
- 토폴로지 화면: 역할로 그린 구성 연결과 실제 TCP 연결 결과를 분리 (`lac/core/queries/topology.py`, `pages/topology.js`).
- 실측 버그: 빈 stdin 으로 `crontab -` 무한 대기(DB-01 에서 10분 정지로 발견), 롤백 마감 시각 오기록, 라우트 데코레이터
  위치 오류, 스토리지 데이터 출처 고정 문자열. 모두 수정. DB-01 82/82.

## 2026-12-09 · 제품 완성도 보강 ① RAID + LVM
- 공식 문서(mdadm(8), md(4), lvm(8)/lvcreate/lvextend/pvs, util-linux 등)를 읽고 `docs/REFERENCE_MAPPING.md` 에 기술별 사실·
  LAC 구현·누락·검증 기준을 정리. 읽지 못한 URL은 따로 표시.
- `lvm_raid.py` + 스토리지 RAID·LVM 탭 + `/api/storage/volumes`. 검증 하네스를 `scripts/remote_harness.py` 로 분리해
  `verify_remote.py`(기존)와 `verify_volumes.py`(신규)가 공유.
- 장치 사용 가능 판정을 `device_problem()` 하나로 모아 검증기와 화면 후보 목록이 같은 규칙을 씀.

## 2026-12-09 — topology app checks, remote data areas (WIP), suspend
- Topology: after a successful TCP connect each edge gets an application check run on the same source machine
  (curl status for WEB/WAS, the MariaDB/MySQL greeting for DB without credentials). DB-01 answered
  "Host '192.168.111.124' is not allowed to connect" — now shown amber "port open, application failed", not green.
- Preview said "Ansible" for remote reads that actually run over SSH → `via` field (ssh / ansible) in the preview.
- Remote backup/integrity: local API steps (hashlib/tarfile on the manager) replaced on remote targets by fixed
  `python3 -c` programs run on the node with values as argv; restore check is now `tar --compare` through ctx.executor
  (local too); new-file check lists the node's files with `find`. Restore guard lists members with `tar -tf` on the
  machine that holds the archive.
- Runner bug found by the remote run: `result()` data was dropped when the commands succeeded but verification failed,
  so the baseline check never showed which file FAILED (local as well). Now returned when verified is False.
- Remote compression (WIP): zip/tar formats without password; archive read on the node by LIST_PY. Open bug: encrypted
  zip on a remote target → `_extract_guards` still calls the local `A.is_encrypted` → FileNotFoundError. Not fixed
  tonight on purpose (user asked to stop); next step in docs/NEXT_SESSION.md.
- Cleanup: removed 43 `/tmp/lac-test-*` scratch dirs of the verify harness; manager and DB-01 have no LAC test leftovers.

## 2026-12-10 — resume
- Resume checks OK (route, :8000, DB-01). Restarted :8000 on the new code after a DB backup.
- Fixed the remote encrypted-zip crash: `_extract_guards` now applies the remote format/encryption rules (from the
  node's listing) before any local `archive_api` call. Unit test for `_remote_fmt` / `members()`; DB-01 37/37.
- Tailscale Serve showed "No serve config" after resume (the Serve setup does not survive here); left as is — optional.

## 2026-12-10 — UI/UX integrated quality polish (no new features)
Base tag `ui-polish-base` (09cd93b). Method: `scripts/ui_audit.py` (new, reusable) drives every page and tab of a throwaway
LAC instance (temporary data dir, DB-01 registered with its already-trusted host keys) at 1366/1920/1440-dark/390 for the
local and DB-01 targets, plus `--interact` (drawers and action forms opened, never submitted). It records JS errors, failed
API calls, elements cut off by their card/panel, wide horizontal scroll at desktop widths and text under 12px.
Baseline: 192 views, 53 flagged (most were 390px scroll areas; real ones below). Final: 237 views, 0 flagged.

Fixed (each re-checked in the browser):
- Which server: a target chip (name + local/remote, opens the switcher) in the top bar of every page; server cards say
  "Managing now" instead of a greyed-out "Manage".
- File explorer (Permissions, Encryption, Compression) needed 300+ px sideways scroll at 1366 next to its 400px panel:
  container query → places become icons and the modified column hides when the explorer is narrow; owner/group/mode stay.
- Storage → Mounts: virtual filesystems (sysfs, proc, cgroup…; `df` use% "-") were drawn as a FULL usage bar — now labelled
  "virtual", hidden behind a toggle; mount options wrap. Device tree: "system disk" badge, read-only media (ISO) bar neutral
  instead of red, long labels ellipsised, rows wrap on phones.
- Disabled buttons now say why (RAID needs ≥2 unused devices, PV/VG prerequisites); empty "unused devices" says what that means.
- Services: masked units offered "Start" (systemd refuses) → "Unmask"; the drawer shows the unit's listening ports
  (cgroup PIDs from `systemctl status` joined with `ss -tulpn`) — DB-01 mariadb 192.168.111.20:3306, ssh :22, equal to
  `sudo ss -ltnp` on DB-01.
- Tables built before their data arrived showed "No items" while loading → spinner until data (dataTable `pending`).
- Action forms flagged untouched required fields red on open → the preview says which field to fill.
- Network: "Outbound path" diagram per default route (device → address → gateway/metric → DNS) from `ip -j addr/route`,
  resolv.conf and `resolvectl dns`; states that reachability is not tested.
- Logs: one-line ISO timestamps (fmt.time, explorer too), wider file list with a placeholder viewer, logrotate full width.
- Readability: no text under 12px except sort arrows/kbd; code 12.5→13px; data-source chips show 4, rest on demand.
- Data bug: server cards/dashboard listed alias units twice (sshd→ssh, mysql→mariadb); deduped by `Id` (unit test).
Before/after: docs/screenshots/ui-polish/ (WebP).
- End of day: plugins actually used — Playwright (the project's Python package) for every browser check; ponytail lite throughout.
  UI UX Pro Max search was not run this round (existing docs/DESIGN.md tokens followed); Frontend Design, Superpowers and
  Code Review plugins are not installed. Remaining UI limits: wide tables scroll sideways at 390px; users→groups, ACL, sudo,
  DNS/DHCP/NFS visuals unchanged; sort arrows 10px, kbd 11px; no real projector/phone/screen-reader check. Helper left
  outdated (reinstall tomorrow). Next: Security Assurance & Trust master instructions (no scans started).

## 2026-12-11 — Security Assurance & Trust (directive v1.0)
- Saved the directive verbatim (`docs/SECURITY_ASSURANCE.md`); attack surface of 12 components analysed (internal report §4).
- Tools: .venv-sec (Bandit, Semgrep, pip-audit), Gitleaks (release checksum verified), ClamAV/TShark (apt) and ZAP (snap) installed by the user.
- Findings fixed: SEC-01 symlink bypass of protected paths (High) — guards now resolve the real path on the target for every
  action; SEC-02/03 option injection via NFS names and ufw comments; SEC-04 control characters; SEC-05 outdated root helper
  now refused (it had kept running old checks — the earlier claim that root actions were refused while outdated was wrong);
  SEC-06 CSP form-action (ZAP); SEC-07 dead `innerHTML` option.
- Retest: unit tests fail before / pass after, installed helper code evaluated unprivileged (deny), DB-01 remote guard,
  78/78 local privileged regression, rescans (ZAP passive, Bandit/Semgrep/Gitleaks/pip-audit/fuzzer on 55a515a).
- Security & Trust Center: read-only page + `GET /api/security` from `docs/security-evidence/assurance.json`; the reader lives
  in `lac/web/` so it does not change `core_version` (no helper reinstall for a page that reads a docs file).
- Pitfalls: a reused DOM node moves (badge shown once); `h()` drops a numeric 0 child — pass `String(n)`; the ens32 capture also
  sees other VMs' traffic on the shared VMware segment (192.168.111.30 ↔ DB-01:3306 is not LAC) — filter by the manager address.

## 2026-12-11 — STEP 06: v1.0.0 Stable Baseline
- Fixed the DAST tooling leak (`TemporaryDirectory`, env restored) and re-ran passive ZAP; regenerated SHA256SUMS at 293b145.
- Release docs: CHANGELOG (SemVer, first version), INSTRUCTOR_GUIDE, CLASSROOM_FEEDBACK; README remote section and feature table
  brought up to date; stale 🟡 rows in PROJECT_STATUS (firewall rule add/delete, packages, real remote node) corrected with evidence.
- Chose not to add `__version__` to `lac/`: it would change the lac/ fingerprint (Trust Center would show "code changed") for a
  label only; the version lives in CHANGELOG and the `v1.0.0` tag (`git describe`).

## 2026-12-11 — STEP 07 (part 1): v1.0.1 packaging, local only
- Pre-publication check: origin is public and 95 commits behind local; Gitleaks (history) clean apart from the known xterm.js
  false positive; the unpushed history contains the internal security report and the tailnet host name. The user chose: keep
  the repository public, **do not push yet**, license **Apache-2.0**, and will provide a clean Ubuntu 22.04 VM.
- Install/ops/update design: release tarball + `VERSION`, side-by-side install folders, systemd **user** unit (no root, no new
  sudo rule), DB backup via SQLite backup API before every switch, automatic rollback on failed health/data check. All ops logic
  in `scripts/lacctl.py` (outside `lac/`, so the Trust Center fingerprint only changed for the one UI fix).
- Found while capturing README screenshots: the Trust Center showed the hashed release commit as "Assessed commit" since v1.0.0 —
  fixed and covered by a test.
- `#security` (without `/`) in the URL shows a module-load error page — the router expects `#/page`; links in the app are
  correct, so left as is (noted here only).
