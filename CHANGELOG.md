# Changelog

버전 규칙: [SemVer](https://semver.org/lang/ko/). 태그는 `vMAJOR.MINOR.PATCH`. v1.0.0 이전에는 버전 번호 없이
작업 기준점 태그(`ui-polish-base`, `sec-base`)만 있었다. 이후 수업 피드백 수정은 `1.0.x`(버그·긴급 수정) 또는
`1.x.0`(누적 개선) 으로 올린다.

## [1.0.1] — 2026-12-11 — 배포·설치 패키징

기능 추가가 아닌 **배포 제품화** 패치. DB 변경 없음(1.0.0 ↔ 1.0.1 롤백에 DB 복원 불필요). root 헬퍼 코어 변경 없음(재설치 불필요, `fa40396c`).

### 추가
- **라이선스** Apache-2.0 (`LICENSE`, `NOTICE` — 번들된 xterm.js·글꼴 라이선스 안내).
- **버전 정보** `VERSION` 파일 → `.git` 없는 릴리스 설치에서도 `./run.sh version`.
- **설치 스크립트** OS·아키텍처·Python 확인(Ubuntu 22.04 x86_64 외에는 `--unsupported-os` 필요), 없는 패키지만 설치, 데이터·설정 디렉터리 700, `--service` 로 백그라운드 시작, 실패 시 데이터 보존 안내.
- **운영 명령** `./run.sh start | stop | restart | status | logs | version | set-admin | backup | restore | update | rollback | service`.
  백그라운드 실행은 systemd **사용자** 유닛(root·sudo 규칙 추가 없음). `status` 는 버전·서비스·웹 응답·DB 무결성·서버별 마지막 연결 테스트·헬퍼 일치를 표시.
- **릴리스 기반 업데이트** 게시된 GitHub Release 만 대상, SHA-256 확인, 옆 폴더 설치, 사전 백업, 전환 후 상태 확인, 실패 시 자동 롤백(이전 폴더 + 업데이트 직전 DB), 수동 롤백, 오프라인 `--from`.
- **릴리스 빌드** `scripts/build_release.sh X.Y.Z OUTDIR` → `lac-X.Y.Z.tar.gz` + `SHA256SUMS`.
- **문서** README 재구성(한국어) + `README.en.md`, `docs/INSTALLATION.md`, `docs/UPGRADE.md`, `docs/DEPLOYMENT.md`, `SECURITY.md`, 이슈 템플릿, TROUBLESHOOTING 설치·업데이트 항목, 보안·신뢰 화면 스크린샷.

### 수정
- **보안·신뢰 화면의 "평가 커밋" 표시 오류**(1.0.0 에서 발생): 해시 기준 커밋(293b145)을 평가 커밋으로 보여 주던 것을 실제 평가 커밋(55a515a)으로 고치고, 무결성 칸은 "해시 기준 커밋"으로 구분. `lac/static/js/pages/security.js` 만 변경 — 영향받는 검사 재실행 내역은 [SECURITY_AND_TRUST.md](docs/SECURITY_AND_TRUST.md) §7.

### 검증
| 항목 | 결과 |
|---|---|
| pytest | 전체 통과(업데이트 검증·압축 해제 안전성 테스트 3개, 평가 커밋 표시 검사 추가) — 수치는 VERIFICATION.md |
| 설치·운영·업데이트·롤백 | 개발 VM 의 격리 환경(별도 데이터·포트 8031·유닛 `lac-test-upd`)에서 install → start → 1.0.1→1.0.2 업데이트(관리자·서버 보존) → 롤백 → 시작 실패 릴리스 자동 롤백 → backup/restore → restart/stop → 유닛 제거 |
| 보안 재검사(변경 범위) | Bandit·Semgrep·Gitleaks(이력 포함)·pip-audit 전체 재실행, 보안 화면 UI 점검 |
| **미검증** | **깨끗한 Ubuntu 22.04 VM 설치**, **GitHub Release 에서 내려받는 설치·업데이트**(릴리스 미게시) — 새 VM 과 게시 결정 후 |

## [1.0.0] — 2026-12-11 — Stable Baseline

강사가 실제 Linux 수업에서 사용할 **기준 버전**. 지금까지 구현·검증한 기능을 그대로 확정한 것이며, 정식 운영 환경의
모든 위험을 제거했다는 뜻도, 아래 "미검증" 항목까지 완료했다는 뜻도 아니다.

### 포함 범위
- **Standalone 관리(18개 영역 + 확장)**: 대시보드, 사용자·그룹(sudo 권한·SSH 키·chage), 파일과 권한(ACL·재귀 변경),
  네트워크(nmcli·경로·호스트 이름, 자동 롤백), 방화벽(UFW·nft, 자동 롤백), 프로세스와 포트(renice·시그널),
  서비스(mask·기본 부팅 대상·at), 로그(logger·저널 보관·logrotate), 패키지(hold·dpkg 검증), 작업 스케줄러(cron·systemd 타이머),
  커널과 시간(sysctl·시간대), 스토리지(파티션·fstab·스왑·쿼터·RAID·LVM·스냅숏), 암호화(GPG·LUKS), 압축(AES ZIP/7z 포함 8형식),
  백업(증분·rsync 미러), 무결성, 명령어 가이드, 감사 이력, 웹 터미널, Textual TUI.
- **인프라 서비스**: SSH/SFTP chroot, DNS(BIND9), DHCP, 시간 동기화, NFS, Samba, Nginx(HTTPS 포함)·Apache 가상 호스트,
  Tomcat .war 배포, MariaDB(DB·계정·권한), WEB → WAS → DB 토폴로지(설정상 관계와 실제 통신 확인 구분).
- **Phase 4 중앙 관리**: 서버 인벤토리, 호스트 키 지문 비교 신뢰, SSH 조회·검증 + Ansible 모듈 변경, 원격 웹 터미널,
  대상 서버 안에서 동작하는 네트워크·방화벽 롤백. 모든 관리 화면이 선택한 서버를 대상으로 동작.
- **Phase 5 원격 접속(선택)**: Tailscale Serve HTTPS, Host·Origin·CSRF 검사 유지, Funnel 미사용.
- **UI·UX 통합 개선**: 강의용 가독성·시각화, ko/en, 라이트/다크, 1366~1920 및 390px.
- **Security Assurance & Trust**: 10개 영역 검사, 발견 7건 수정, 보안·신뢰 화면과 보고서.

### 이번 마무리에서 바뀐 것
- 보안 검사 도구 `scripts/security/run_dast.py` 가 라우트 목록용 임시 데이터 폴더(`/tmp/lac-test-dast-routes-*`)를 남기던 문제
  수정(`293b145`). 수동 ZAP 재실행 결과는 이전과 동일(수용 위험·정보 항목만), 잔여 폴더 0.
- 문서: 강사용 가이드, 수업 피드백 양식, README 원격 관리·기능 목록 갱신, PROJECT_STATUS 의 오래된 🟡 표기 정정.
- 제품 코드(`lac/`)는 보안 평가 커밋 `55a515a` 와 **바이트 단위로 동일**(지문 `1e65e147…`). root 헬퍼 변경 없음(`fa40396c`).

### 검증 결과 (재사용한 기존 증거와 이번 실행 구분)
| 항목 | 결과 | 시점·대상 |
|---|---|---|
| 자동 테스트 | pytest **154 passed**, i18n 1115 키 누락 0 | 이번 실행 (`293b145` 이후 코드) |
| 브라우저 회귀 | 전체 화면·탭·서랍·폼 **150 뷰 문제 0건** (local 1366 ko light, DB-01 1440 en dark, DB-01 390 en) | 이번 실행 |
| 보안 화면 | 58 뷰 문제 0건 (ko/en, light/dark, 1366/1440/1920/390) | 2026-12-11, `55a515a` |
| 보안 10개 영역 | 정의된 범위에서 모두 PASS, 발견 7건 수정·재검사 | 2026-12-11, `55a515a` — [보고서](docs/SECURITY_AND_TRUST.md) |
| root 권한 회귀 | 78/78 (보안 수정 영향 영역) | 2026-12-11, 헬퍼 `fa40396c` |
| root 권한 전체 실측 | 176/176 | 2026-12-11, `be3062a`, 헬퍼 `9b3702e0` (이후 미재실행) |
| DB-01 실제 원격 검증 | 영역별 기록 | 2026-12-09~11 — [VERIFICATION.md](VERIFICATION.md) |
| 릴리스 무결성 | `docs/security-evidence/SHA256SUMS` 재생성·검증 | 이번 실행 (태그 커밋) |

### 미검증 항목과 다음 검증 조건
| 항목 | 상태 | 검증 조건 |
|---|---|---|
| 재부팅 후 설정 유지(fstab·sysctl.d·mdadm.conf·기본 부팅 대상·저널 보관) | 미검증 | 테스트 VM(DB-01 등) 재부팅에 대한 사용자 승인 |
| 다중 노드: DNS 보조 서버, NFS/Samba 클라이언트, 여러 서버 일괄 작업 | 미검증(BLOCKED) | DB-02·DB-03 IP·계정 제공 후 서버 등록 |
| 실제 프로젝터 가독성 | 미검증 | 강의실 리허설 — 결과는 [CLASSROOM_FEEDBACK](docs/CLASSROOM_FEEDBACK.md) |
| 실기기 스마트폰 | 일부(사용자 보고: Galaxy S24 HTTPS 로그인·대시보드·프로세스·감사, 2026-12-09) | 수업 중 사용 시 피드백 기록 |
| 스크린 리더 | 미검증 | 실제 보조기기 사용자 확인 |
| 보안: 상태 변경 엔드포인트 능동 DAST, Tailscale HTTPS 캡처, DB-01 내부 실행 추적 | NOT TESTED | 별도 격리 환경·일정 |
| 보안: 다중 노드 | BLOCKED | 위 다중 노드와 동일 |
| 보안: 다중 역할 인가 | N/A | 관리자 단일 역할 |
| 관리 서버 자신에서 의도적으로 실행하지 않은 변경(시간대·호스트 이름·저널 보관·경로·인프라 서버, 패키지 제거) | 로컬 미실행 | DB-01 에서 검증됨. 관리 서버 보호를 위해 유지 |

### 남은 위험 (보안 평가)
R-01 ansible-core 권고(수용), R-02 CSP style-src 인라인(수용), R-03 감사 DB 변조 탐지 없음(수용),
R-04 경로 검사·사용 사이 경쟁 조건(완화), R-05 루프백 평문 HTTP(수용) — 상세는 [SECURITY_AND_TRUST.md](docs/SECURITY_AND_TRUST.md).

### 알려진 UI 제한
넓은 표는 390px 에서 가로 스크롤, 정렬 화살표 10px·kbd 11px, 일부 관계 시각화(사용자→그룹, ACL, sudo, DNS, DHCP, NFS)는
이전 라운드와 동일한 표현.
