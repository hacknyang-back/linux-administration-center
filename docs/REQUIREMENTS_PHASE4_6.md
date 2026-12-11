# HackNyang Linux Administration Center — Phase 4~6 확장 요구사항

> 이 문서는 2026-12-09 에 받은 "Phase 4~6 확장 개발 지시서"를 빠짐없이 정리한 것이다.
> 최초 요구사항 `docs/REQUIREMENTS.md` 는 최초 Standalone 개발의 요구사항·설계 결정 기록으로 **수정하지 않고 보존**한다.
> 두 문서의 관계와 충돌 처리는 §11, 실제 구현·검증 상태는 `PROJECT_STATUS.md` / `VERIFICATION.md` 를 본다.

## 우선순위 (§9)
1. 기존 시스템 및 데이터 보호
2. 이 문서 (Phase 4~6 확장 요구사항)
3. 최초 Standalone 요구사항 (`docs/REQUIREMENTS.md`)
4. 프로젝트 아키텍처 및 기존 검증된 구현
5. 기타 플러그인 및 자동 코드 생성 도구의 권고

상위 요구사항에 명시적인 변경이 없는 기존 기능·보안·설계 원칙은 그대로 유지한다.

---

## 0. 배경 및 개발 환경

LAC 는 Ubuntu 22.04 환경에서 **실제 Linux 시스템을 조회·설정·운영하는 관리 프로그램**이다.
저장소: https://github.com/hacknyang-back/linux-administration-center

- 운영체제: VMware Ubuntu 22.04 Desktop · 호스트명 `dev-linux-01` · 개발 계정 `guru` · 경로 `~/linux-administration-center`
- Web GUI `http://127.0.0.1:8000`, 기존 LAC 설치·실행 확인, FastAPI Web GUI, 기존 Standalone 관리 기능과 18개 관리 영역, GUI-CLI 연동 구조 존재
- Claude Code 는 프로젝트 루트에서 실행

**현재 디렉터리의 소스코드와 문서를 기준으로 기존 개발을 이어서 진행한다.** 다음을 반복하지 않는다:
새 프로젝트 디렉터리 생성, 저장소 재Clone, `git init` 재실행, 처음부터 재개발, 기존 `install.sh` 검토 없는 재실행,
기존 설정·데이터·인증정보 초기화, 기존 `REQUIREMENTS.md` 덮어쓰기.
원격 저장소 상태는 원격 브랜치 비교나 Push 직전에 필요한 경우에만 확인한다.

기존 구조(확인된 파일): 프로젝트 문서(README, CLAUDE.md, AGENTS.md→CLAUDE.md 심볼릭 링크, ARCHITECTURE, PROJECT_STATUS,
DEV_LOG, TROUBLESHOOTING, VERIFICATION, docs/REQUIREMENTS.md, docs/DESIGN.md), 핵심 실행 구조(`lac/core/actions`, `queries`,
`registry.py`, `runner.py`, `executor.py`, `models.py`, `policy.py`, `validators.py`, `rollback.py`, `audit.py`),
Web GUI·터미널(`lac/web/app.py`, `auth.py`, `terminal.py`, `lac/static/...`, `lac/tui/app.py`),
권한·검증(`lac/helper/lac_helper.py`, `scripts/setup-privileged.sh`, `verify_privileged.py`, `verify_unprivileged.py`, `tests/`),
설치·실행(`install.sh`, `run.sh`, `requirements*.txt`). 실제 동작은 반드시 소스코드를 읽고 판단한다.

### 기존 범위와 확장 범위
최초 요구사항은 Standalone LAC 이며 다중 서버·VPN·Docker 는 제외했지만, 아키텍처는 원격 관리·VPN·Docker 확장을 고려하도록 했다.
이제 그 위에서 후속 개발을 시작한다:

- **Phase 4:** Ansible 중심의 다중 Linux 서버 중앙 관리
- **Phase 5:** Tailscale 을 통한 외부 스마트폰 원격 접속
- **Phase 6:** LAC 를 Docker 이미지와 Compose 기반으로 배포

최초 요구사항의 '다중 서버·VPN·Docker 제외'는 초기 Standalone 개발에만 적용한다. `CLAUDE.md` 에 이 문서의 경로와 우선순위를 반영하고,
`AGENTS.md` 심볼릭 링크 구조는 유지한다.

## 1. 제품의 정체성 — 변경 금지

LAC 는 Linux 교재를 따라 하는 학습 시뮬레이터·에뮬레이터가 아니다. **Windows Admin Center, Cockpit 처럼 실제 Linux 시스템을 조회·설정·운영하는 범용 관리 프로그램이다.**
18개 관리 영역은 초기 기능이며 상한선이 아니다. Linux 서버 운영에 필요한 기능을 지속적으로 확장한다.
교육용 GUI-CLI 연결이라는 차별점은 유지하되, 교재의 순서나 명령어를 그대로 실행하는 별도 교육용 앱을 만드는 것이 목적은 아니다.
외부 Linux 교재·엑셀·HTML 교재를 찾거나 요구하지 않는다. 학생은 수업에서 교재와 PTS 터미널로 실제 명령을 배우고,
LAC 는 같은 서버의 실제 상태와 설정을 직관적으로 보여주고, 관리 작업을 수행하며, 운영 구조를 시각적으로 설명하고 결과를 검증한다.

**핵심 원칙**
1. 실제 Ubuntu 또는 지원 가능한 Linux 시스템에 접근한다.
2. 실제 OS 설정과 상태를 표시한다.
3. 사용자가 승인한 관리 작업은 실제 시스템에 적용한다.
4. 실제 실행된 명령어 또는 내부 API 를 명확하게 표시한다.
5. 실제 시스템 상태를 다시 확인하여 성공 여부를 검증한다.
6. 서버와 서비스의 구조 및 관계를 시각적으로 보여준다.
7. GUI 뿐 아니라 Linux CLI 의 의미와 동작 원리를 이해하는 데 도움이 되어야 한다.
8. 기존 로컬 서버 관리 기능과 새로운 원격 관리 기능이 공존해야 한다.
9. 가상 데이터와 모의 성공 결과를 실제 기능으로 표시하지 않는다.
10. 새로운 기능 때문에 기존 기능이 퇴보하거나 삭제되어서는 안 된다.

**유지할 차별점:** 실행 예정 작업 확인, 실제 실행 명령어 또는 API 표시, 실행 출력과 종료 코드, 성공·실패 표시, 실제 검증 명령과 결과,
명령어 복사, CLI History 와 Audit, Web Terminal, Terminal TUI, 한글/영어 전환, Light/Dark 테마, 실제 시스템 기반 대시보드,
위험 작업 확인 및 권한 통제. 새 관리 기능에도 동일하게 적용한다.

## 2. 기존 소스와 실행 환경 정밀 분석

`pwd`, `git status`, `git branch --show-current`, `git remote -v` 로 상태를 확인하고, 미커밋 변경은 임의로 삭제·초기화·덮어쓰지 않는다.

- **2-1 문서 분석:** README, CLAUDE.md, docs/REQUIREMENTS.md, ARCHITECTURE, PROJECT_STATUS, VERIFICATION, DEV_LOG, TROUBLESHOOTING, docs/DESIGN.md.
  문서상 기능과 실제 코드의 일치 여부, 문서상 구현 완료와 실제 VM 검증 완료를 구분한다.
- **2-2 핵심 아키텍처 분석:** Action Registry, Runner, LocalExecutor, 공통 결과 모델, Action 정의, Query 계층, Privileged Helper, 인증·권한,
  Audit, 자동 롤백, Web GUI, TUI, Web Terminal/PTY/WebSocket, 설정·데이터 저장 구조. 파일 직접 읽기·Python API 호출·외부 명령 실행을 구분하고,
  관리 대상을 바꿨을 때 **조회·변경·검증이 동일한 대상 서버에서** 이루어지도록 설계한다.
- **2-3 18개 영역 확인:** Dashboard, Users, Groups, Permissions, Network, Firewall, Processes & Ports, Services, Logs, Packages, Scheduler,
  Storage, Encryption, Compression, Backup, Integrity, Command Guide, Audit 를 다음 기준으로 구분한다:
  VM 조회 검증 완료 / VM 변경 검증 완료 / 테스트 통과·실기기 미검증 / 일부 구현 / 미구현 / 원격 실행으로 확장 가능 / 별도 원격 처리 설계 필요.
- **2-4 실행 중인 서버 보호:** `dev-linux-01` 의 IP, SSH 접속 설정, 기본 게이트웨이, 주요 인터페이스, 계정 `guru`, 실행 중인 LAC,
  시스템 Python, 기존 권한 헬퍼 설정, 데이터베이스·Audit 데이터를 검증 목적만으로 변경하지 않는다. 필요한 변경은 영향 범위 확인 후 진행한다.
- **2-5 기존 테스트 확보:** 기준 상태를 기록한다 (일반·관리자 권한 기능, 실제 관리 명령, Web API, 인증, GUI-CLI 연동, 로컬 조회, 테마, 언어).
  설계 분석을 위해 재설치하거나 설정을 초기화하지 않는다.

## 3. Phase 4 — Ansible 기반 다중 Linux 서버 중앙 관리

**목표:** LAC Manager 한 곳에서 여러 Linux 서버를 등록·선택하여 실제 상태를 조회하고 설정을 변경하는 중앙 관리 플랫폼.
관리 대상의 이름·IP·역할·대수는 고정하지 않으며 GUI 에서 자유롭게 등록한다. `dev-linux-01` 은 중앙 관리 서버이고, 원격 대상은 별도 등록한다.
**원격 노드의 IP 와 계정은 제공되지 않았으므로 임의로 추측하지 않는다.** 기존 서버 선택 UI 가 있으면 재사용하되 실제 원격 지원 여부는 코드로 판단한다.

### 3-1. 중앙 관리 아키텍처
LAC Web GUI / TUI → Action Registry / 공통 관리 로직 → Execution Router → LocalExecutor / AnsibleExecutor / SSH Terminal → 실제 Linux 서버.
기존 구조를 분석해 필요한 부분만 확장한다. LocalExecutor 를 제거하지 않고, 모든 로컬 작업을 불필요하게 Ansible 로 전환하지 않는다.

- **LocalExecutor:** 기존 Standalone 기능 유지, 관리 서버 자신의 관리, 기존 권한 헬퍼·검증 구조 재사용.
- **AnsibleExecutor:** 등록된 원격 서버 관리, 원격 사용자·그룹·패키지·서비스·파일 관리, 다중 서버 일괄 작업, 상태 변경·검증, 서버별 결과 반환.
- **SSH Terminal:** 원격 대화형 터미널, vi/vim/nano, 실제 SSH PTY, 선택 서버의 셸, 세션과 권한 분리.

실시간 CPU·메모리·로그 스트리밍을 Ansible 반복 Playbook 만으로 처리하지 않고 기능에 맞는 수집 방식을 선택한다.

### 3-2. 서버 등록 및 Inventory
서버명, IP/호스트명, SSH 포트, SSH 계정, 역할, 연결 테스트, SSH 호스트 키 검증, 실제 OS 정보, CPU·메모리·디스크, 서비스 상태,
연결 가능 여부, 등록 목록, 수정·제거, 관리 대상 선택, 서버별 인증·권한 상태, 지원 기능 표시.
역할은 고정하지 않는다 (예: WEB, WAS, DB, INFRA, DEV, GENERAL; 사용자 정의 가능).
발견되었다는 이유만으로 자동 등록·인증 승인하지 않는다. 서버 등록과 실제 SSH 인증 성공을 구분하고, 연결 상태는 실제 테스트로 표시한다.

### 3-3. Ansible 실행 엔진
Ansible 은 LAC GUI 를 대체하지 않는 **실행 엔진**이다. 적절한 `ansible-core` 버전과 LAC Python 환경의 호환성을 확인하고 필요하면 독립 가상환경을 쓴다.
`ansible-runner` 는 이벤트·결과 수집에 필요하면 검토한다.
먼저 구현: Inventory 연동, SSH 인증·연결 검증, 모듈 실행, 승인된 Playbook 실행, 사용자·그룹, 패키지, systemd 서비스, 파일·디렉터리,
소유권·권한, 서버별 설정 변경, 일괄 작업, 실행 중 상태 수집, 성공·실패·연결 불가 구분, 멱등성 검증, 변경 없음 처리, 실제 상태 재조회.
웹 사용자가 임의 Playbook·셸 명령을 무제한 root 로 실행하는 구조는 만들지 않는다. Action Registry 의 승인된 작업과 검증된 인수를 사용한다.
권한 상승은 대상 서버의 승인된 계정과 최소 권한 정책에 맞춘다. 중앙 서버의 Privileged Helper 권한이 원격에 자동 적용된다고 가정하지 않는다.

### 3-4. 원격 GUI 와 CLI 연결
원격에서도 유지: 선택한 서버, 수행 작업, 실제 실행 방식(Ansible/SSH), 실제 모듈과 인수, 대응 Linux CLI, 실행 결과, 최종 상태, 실행 시간,
오류 여부, 검증 결과, 감사 기록. Ansible 모듈을 실행했는데 `systemctl restart nginx` 를 직접 실행했다고 거짓으로 표시하지 않는다.
교육용 CLI 와 실제 실행 방식을 구분하고, 선택 서버에서 작업했으면 검증도 같은 서버에서 한다. 관리 서버의 로컬 정보가 원격 정보처럼 보이지 않게 한다.

### 3-5. 원격 Web Terminal
기존 Web Terminal·xterm.js 를 재사용해 선택 서버의 실제 SSH PTY 에 연결한다: 입출력, vi/vim/nano, 크기 조절, 종료, 재접속, 실패 표시,
연결 서버 식별, 권한 확인, 기존 로그인·터미널 재인증 정책 유지, WebSocket 안정성. 관리자 인증 우회 통로가 되면 안 되며 로컬 터미널도 유지한다.

### 3-6. 서버별 상태 및 다중 서버 대시보드
서버별: 호스트명, OS·버전, CPU, 메모리, 디스크, 네트워크, 가동 시간, 주요 서비스, SSH 연결 상태, 마지막 정상 조회 시각, 관리 작업 결과.
특정 서버 선택 시 기존 대시보드·관리 화면을 최대한 재사용하고, 여러 서버 선택 시 중앙에서 요약한다.
응답 없는 서버는 마지막 정상 데이터와 현재 조회 실패를 구분하고, 실시간 데이터와 오래된 캐시를 혼동하지 않는다.

### 3-7. 원격 관리 안전성
IP·기본 게이트웨이·SSH 포트·방화벽 변경, 인터페이스 종료, 사용자·관리자 권한 변경, 디스크 포맷, 파일 삭제, RAID 변경에 주의한다.
연결이 끊기면 복구 명령을 보낼 수 없으므로 원격 네트워크·방화벽 작업은 **대상 서버 내부에서 독립적으로 실행되는 롤백**을 우선 검토한다.
기존 안전장치를 우회하는 새 실행 경로를 만들지 않는다.

## 4. LAC 범용 Linux 관리 기능 강화 (P4)
관리 영역은 18개로 영구 제한되지 않는다. 실제 OS 설정·동작 기준으로 점진 확장하고, 기존 메뉴와 중복되는 기능을 무분별하게 추가하지 않으며
기존 코드를 재사용한다. 새 영역은 기존 UI 구조와 일관되게 만든다.

- **4-1 스토리지/RAID/LVM/Quota:** 물리 디스크, 파티션 조회·관리, 파일시스템, 마운트, `/etc/fstab`, UUID, 사용량, 디스크·파티션·마운트 시각화.
  mdadm RAID 0/1/5/6/10 조회, 구성원, 상태, 장애, Degraded, 재동기화·Rebuild 진행률, 디스크 추가·제거·교체, 상태·로그 검증.
  LVM PV/VG/LV, 용량·사용, PV→VG→LV 관계 시각화, 확장·축소 가능 여부, 파일시스템 관계. 사용자·그룹 Quota, 사용량·Soft·Hard Limit, 적용 파일시스템.
  포맷·RAID 생성/삭제·LVM 축소 등 데이터 손실 작업은 명시적 확인과 보호 절차. OS 디스크를 실습 디스크로 착각하지 않도록 실제 장치를 검증.
  VMware 가상 하드웨어 추가·제거와 게스트 내부 디스크 관리를 구분한다.
- **4-2 SSH/SFTP:** OpenSSH 설치, 서비스 상태, 포트, 설정 파일, 인증 방식, 사용자별 접근, SFTP 활성화, SFTP 전용 사용자, ChrootDirectory,
  파일 접근 권한, 허용·거부 접속, 로그, 실제 연결 검증. 설치됐다는 이유로 파일 전송까지 정상이라고 표시하지 않는다 (인증·권한·실제 전송·파일 확인 구분).
- **4-3 DNS/DHCP/NTP:** BIND9 설치·실행, Forward/Reverse Zone, 레코드 조회·관리, 설정 검사, 질의 검증, 실제 응답, 로그, 관계 시각화.
  DHCP 설치·실행, 관리 인터페이스, 주소 풀, 임대 현황, 고정 할당, 실제 클라이언트 주소, 로그 — VMware 네트워크의 DHCP 와 충돌하지 않도록 검증.
  Chrony 설치·실행, NTP 서버 설정, 동기화 대상·상태, Offset, 실제 클라이언트 동기화 검증.
- **4-4 NFS/Samba:** NFS 서버 상태, Export, 공유 디렉터리, 대상 네트워크, 클라이언트 연결, 마운트, 실제 파일 접근, 관계 시각화.
  Samba 서비스, SMB 공유 목록, 공유 폴더, 사용자 인증·권한, 공유 설정, 실제 SMB 접근, Linux/Windows 클라이언트 연동, 오류·로그.
  공유 설정 존재와 실제 클라이언트 접근 성공을 구분한다.
- **4-5 웹/애플리케이션 서버:** Nginx, Apache HTTP Server, Apache Tomcat, MariaDB — 설치 여부, 실행 상태, systemd, 설정 파일, LISTEN 포트,
  실제 요청·응답, 로그, 연결 상태, 문법 검사, 재시작, 오류 분석, 동작 검증. 특정 시나리오·고정 IP 에 의존하지 않는 범용 기능으로 만들고
  Packages, Services, Network, Firewall, Files, Logs 를 최대한 재사용한다.
- **4-6 다중 서버 3-Tier:** WEB(Nginx)/WAS(Tomcat)/DB(MariaDB) 3대를 중앙 관리. 실제 역할과 연결 정보로 Client → WEB → WAS → DB 표시.
  각 서버 OS·상태, 서비스 실행, 포트, 방화벽, 설정, 서버 간 연결, 실제 HTTP 요청, 애플리케이션 로그, DB 연결, 통합 동작 확인.
  검증되지 않은 구간을 정상으로 표시하지 않고, 연결선은 등록된 구성 관계와 실제 통신 결과를 구분한다.
  **우선 목표는 이미 구성된 3-Tier 를 정확하게 조회·관리·검증하는 것**이며, 자동 구축 마법사는 처음부터 만들지 않는다.
- **4-7 실제 시스템 시각화:** RAID, LVM, NFS, SFTP, DNS, DHCP, 3-Tier, Services(서비스·프로세스·포트·로그), Network(인터페이스·IP·라우팅·연결).
  실제 수집 데이터 기반, 미지원 기능을 가상의 정상 상태로 꾸미지 않음, 기존 디자인 시스템·i18n·Light/Dark 유지.

## 5. Phase 5 — Tailscale 외부 스마트폰 접속
스마트폰/태블릿 → Tailscale 개인 네트워크 → LAC Manager → Ansible/SSH → 실제 서버. Tailscale 은 사용자와 Manager 사이의 안전한 접근 경로이며
Ansible/SSH 와 역할을 구분한다.

- **5-1 접속 방식:** Tailscale 클라이언트, 개인 Tailnet, Tailscale Serve, HTTPS, MagicDNS/Tailnet 주소, 기존 LAC 로그인 유지.
  공개 인터넷 직접 노출을 기본으로 하지 않고 **Funnel 을 기본으로 사용하지 않는다.**
- **5-2 앱 연동 검증:** Web GUI 접근, 로그인·로그아웃, 세션 유지, CSRF, Host 헤더 검사, Reverse Proxy, HTTPS, WebSocket, 모바일 화면,
  서버 목록·대상 선택, 실제 조회, 승인된 작업, 원격 Web Terminal 모바일 사용성. 외부 접근 때문에 관리자 인증을 제거하지 않는다.
- **5-3 모바일 사용성:** 서버 상태, CPU/메모리/디스크, 주요 서비스, 연결 상태, 로그, 작업 결과, 알림·오류, Audit 조회.
  위험한 변경은 별도 승인·권한 검증 유지. 모든 데스크톱 기능을 무리하게 재현하지 않는다.
- **5-4 Phase 4 와의 관계:** 지금 전부 개발하지 않지만 인증·실행 계층을 다시 쓰지 않도록 바인딩 주소 설정 분리, Reverse Proxy, HTTPS,
  세션·쿠키, WebSocket, 허용 Host, 외부 접근 권한 정책을 고려하고 충돌하는 하드코딩을 피한다.

## 6. Phase 6 — Docker 이미지 및 Compose 배포
LAC Manager 자체를 컨테이너화한다 (**Docker Administration Center 개발이 아님**).

- **6-1 차이:** 컨테이너 안의 명령은 컨테이너 자신을 대상으로 한다. `/etc/passwd`, 프로세스, systemd, 네트워크가 호스트와 같다고 가정할 수 없으므로
  관리 대상을 명확히 구분한다.
- **6-2 권장 구조:** Docker Container(LAC Manager) → Ansible/SSH → 실제 대상 서버. 원격 관리를 먼저 안정화하는 이유다.
  컨테이너 내부 로컬 실행과 기존 로컬 관리가 같은 의미라고 가정하지 않는다. 호스트를 관리해야 하면 별도의 안전한 원격 경로를 설계하고,
  `--privileged` 나 전체 호스트 파일시스템 마운트로 해결하지 않는다.
- **6-3 필수 구성:** Dockerfile, Compose, 런타임, Ansible 실행 환경, SSH Client, Python 라이브러리, 환경변수, 데이터 디렉터리, Audit DB 영속화,
  Inventory 영속화, 인증정보의 안전한 제공, Healthcheck, 로그 관리, 이미지 버전, 컨테이너 재생성, 설정 백업·복원, 업데이트·롤백.
  이미지와 운영 데이터를 분리하고 **SSH 개인키·인증 토큰을 이미지에 포함하지 않는다.**
- **6-4 기존 기능 보존 확인:** Web GUI, 로그인, 관리 기능, 서버 등록·선택, 원격 Ansible, SSH Web Terminal, 서버별 조회, Audit·검증, 테마, 언어,
  WebSocket, Tailscale 접근. 컨테이너에서 LocalExecutor 가 호스트를 직접 관리하지 못하는 문제를 명확히 구분하고,
  Native Standalone 모드와 Docker Manager 모드의 차이를 설계 문서에 기록하며 지원되지 않는 기능을 정상처럼 표시하지 않는다.
- **6-5 Phase 4 와의 관계:** 관리 대상 분리, 실행 환경 분리, 설정 분리, 데이터 영속성, 인증정보 처리, Ansible·Python 호환성, 외부 SSH 접근,
  WebSocket, 최소 권한 실행을 지금부터 고려한다. 단, Phase 4 도중 Docker 이미지 개발을 동시에 시작하지 않는다.

## 7. 개발 순서와 우선순위
전체를 한 번에 구현하지 않는다. P0~P6 는 개발 우선순위이며 Phase 4·5·6 와 혼동하지 않는다.

| 우선순위 | 내용 |
|---|---|
| P0 | 기존 LAC 보존 및 확장 기준 확보: 코드 분석, 18개 영역 확인, Git 상태, 실행 중 LAC 상태, 테스트 기준, 실행 계층 분석, 확장 문서, 회귀 방지 |
| P1 | **Phase 4 중앙 관리 기반 (현재 최우선):** Inventory, 서버 등록, SSH 연결 테스트, 서버별 인증 확인, 서버 선택 UI, 원격 OS·CPU/메모리/디스크 조회, AnsibleExecutor, 서버별 공통 결과 모델 확장 |
| P2 | 실제 다중 서버 검증: 서로 다른 서버 등록·연결, 정보 비교, 사용자·그룹·패키지·서비스 관리, 서버별 결과, 다중 작업, 성공/실패/연결 불가 구분, 재조회. 실제 노드가 없으면 테스트와 실기기 검증 구분 |
| P3 | Web Terminal 및 기존 관리 기능 원격화: SSH PTY, xterm.js, vi/vim/nano, 서버별 세션, GUI-CLI, 권한, Audit, 기존 영역 원격 확장 (전부 동시에 하지 않고 핵심 영역부터) |
| P4 | 범용 Linux 운영 기능: RAID, LVM, Quota, SFTP, BIND9, DHCP, Chrony, NFS, Samba, Nginx/Apache, Tomcat, MariaDB, 3-Tier, 구조 시각화 (교재 시뮬레이션 단계 아님) |
| P5 | Tailscale: Tailnet, Serve, HTTPS, 기존 인증, 모바일 UI, 상태 확인, 승인된 작업, WebSocket·터미널 검증 |
| P6 | Docker: Dockerfile, Compose, Ansible/SSH 환경, Inventory·Audit 영속화, 인증정보 분리, 기존 기능 유지, Tailscale 유지, 재생성·복구, 배포 검증 |

현재 즉시 구현 대상은 **Phase 4 의 P1** 이다. Phase 5/6 은 설계 호환성만 확보한다.

## 8. 이번 세션의 작업 (STEP 1~6)
1. 기존 프로젝트 확인 (브랜치, 변경 사항, 요구사항, 아키텍처, 구현 상태, 실행 중 서버, 테스트).
2. 확장 요구사항 기록 (이 문서), `CLAUDE.md` 반영, `AGENTS.md` 링크 유지, 충돌 부분 설명.
3. 실행 구조 분석 (LocalExecutor, Runner, Registry, 결과 모델, Query, Audit, Helper, Web API, 서버 선택 UI, Web Terminal) → 최소 변경 원격 설계.
4. Phase 4 첫 기능: Inventory 데이터 구조, 목록 API, 등록·수정·삭제, SSH 연결 테스트, 서버별 실제 OS 조회, 대상 선택 UI, Local/Remote 구분,
   원격 실행 결과 모델, Ansible 실행 환경과 최소 실행 기능. 기존 로컬 기능은 계속 정상 동작해야 하며,
   **UI 만 만들고 실제 연결이 안 되는데 완료라고 보고하지 않는다.**
5. 테스트·검증: 회귀, 새 API, Inventory 저장, 서버 선택, SSH 인증 오류, 호스트 키 검증, 대상 구분, 원격 결과, 실제 명령 표시, Audit, UI.
   가능하면 Playwright. 모의 SSH 테스트와 실제 Ubuntu 원격 노드 테스트를 구분하고, 없는 환경을 만들거나 인증정보를 추측하지 않는다.
6. 문서(ARCHITECTURE, PROJECT_STATUS, DEV_LOG, VERIFICATION, TROUBLESHOOTING)와 Git: 사용자 변경을 덮어쓰지 않고 완료된 단위만 커밋, Push 는 사용자 확인 후.

계획서 작성만으로 끝내지 않는다. 그러나 Phase 5·6, 그리고 RAID·3-Tier·BIND9 등 모든 확장을 이번에 한꺼번에 구현하지 않는다.

## 9. 보존할 설계 규칙과 플러그인
실행 계층 분리, Action Registry, 공통 결과 모델, GUI-CLI 연결, 최소 권한, Privileged Helper, 실제 시스템 검증, Audit, 위험 작업 확인,
설정·데이터 분리, WebSocket, Web GUI/TUI 공통 로직, i18n, Light/Dark, 기존 Standalone 기능 — 불필요한 추상화로 보고 삭제·축소하지 않는다.

플러그인(Ponytail, RTK, UI/UX Pro Max)은 활용하되 LAC 요구사항보다 우선하지 않는다: 불필요한 코드는 줄이되 필수 아키텍처는 제거하지 않고,
GUI 기능·실제 검증을 생략하지 않으며, Markdown 문서와 최종 보고의 중요한 검증 결과를 줄이지 않는다. RTK 압축 출력이 불충분하면 원본을 확인한다.
(2026-12-09 추가 지시: Ponytail 은 lite 모드로, UI/UX Pro Max 는 서버 Inventory·중앙 대시보드·상태 시각화 GUI 개발에 활용하고,
docs/DESIGN.md·테마·i18n·GUI-CLI 구조는 유지하며, 최종 보고에서 플러그인 실제 사용 여부를 구분한다.)

개발 VM 의 네트워크와 실행 중인 LAC 를 유지하고, 위험한 변경은 승인과 복구 수단 확보 후 실행하며, 개발 VM 자체에 테스트용 파괴 작업을 하지 않는다.

## 10. 최종 보고 (한국어)
1. 기존 프로젝트 상태 (브랜치·Git, 아키텍처, 구현 상태, 실행·테스트 기준)
2. Phase 4 확장 설계 (Inventory, Execution Router, AnsibleExecutor, LocalExecutor 관계, 원격 권한·인증, 실행·검증·Audit 연계)
3. 수정 파일 (신규, 수정, 이유, 재사용 내역)
4. 구현 기능 (구현하지 않은 기능은 완료로 표시하지 않음)
5. 검증 결과 (자동 테스트 / 개발 VM / 실제 원격 노드 / 모의 환경 / 미검증과 이유)
6. Phase 5/6 호환성 (필요 설계, 반영한 부분, 향후 변경)
7. 다음 개발 우선순위
8. 실행·복구 정보 (실행 방법, 설정, 추가 패키지, 서비스 상태, 복구 방법)

**최종 원칙:** 프로젝트를 새로 만들지 않는다. 목표는 교재 시뮬레이터가 아니라 **Windows Admin Center 수준으로 발전 가능한 실제 Linux 서버 중앙 관리 제품**이다.
화려한 모의 화면보다 실제로 작동하는 기능, 정확한 상태 표시, 시각적 이해, 검증 가능한 결과를 우선하고,
기존 LAC 를 보호하면서 구현 → 테스트 → 검증 → 오류 수정 → GUI 개선을 반복한다.

---

## 11. 최초 요구사항(docs/REQUIREMENTS.md)과의 관계 및 충돌 처리

| 최초 요구사항 | 이 문서에서의 처리 |
|---|---|
| 다중 서버·VPN·Docker 는 개발 범위 제외 | 초기 Standalone 개발에만 적용. 이제 Phase 4(다중 서버) → 5(Tailscale) → 6(Docker) 순으로 범위에 포함 |
| 바인딩 127.0.0.1 만, 외부 공개는 나중에 별도 진행 | 유지. 외부 접근은 Phase 5 에서 Tailscale Serve(Tailnet 내부 HTTPS)로만 검토하며 Funnel·공개 바인딩은 기본이 아님. `allowed_hosts` 설정(설정 파일 전용)과 WebSocket Origin 의 https 허용만 미리 반영 |
| Executor 가 시스템을 읽고 쓰는 유일한 계층, root 는 헬퍼로만 | 유지. 원격 대상용 `SSHExecutor` 를 같은 인터페이스로 추가. 관리 서버의 root 헬퍼는 원격 서버에 절대 쓰이지 않으며, 원격 권한 상승은 대상 서버 계정의 sudo(Ansible `--become`)로만 |
| 모든 변경은 Action Registry 를 통함 | 유지. 원격 변경은 Action 의 `remote` 계획(Ansible 모듈)으로만 가능하며, 임의 Playbook·셸 실행 기능은 만들지 않음 |
| 실제로 실행하지 않은 명령을 실행했다고 표시하지 않음 | 유지·강화. 원격 단계는 실제 `ansible … -m MODULE -a JSON` 명령으로 표시하고, `systemctl …` 등은 "교육용 CLI 대응 (실행되지 않음)" 으로 분리 |
| 네트워크·방화벽 변경은 자동 롤백 | 로컬은 유지. 원격 네트워크·방화벽은 대상 서버 내부 롤백이 설계되기 전까지 **원격 미지원**(unsupported)으로 둔다 |

## 12. 확정된 최종 범위·우선순위와 테스트 환경 (2026-12-09 추가 지시)

### 12-1. 최종 로드맵
**Phase 4 → Phase 5 → Phase 6 → Security Assurance & Trust** 를 모두 완료하는 것이 최종 목표다.
- Phase 4 가 끝나면 별도 지시 없이 이 문서와 기존 설계 문서를 기준으로 Phase 5, Phase 6 을 순차 진행한다.
- 중간 단계마다 새 계획을 제안하거나 다른 제품으로 방향을 바꾸지 않고 확정된 LAC 로드맵을 끝까지 진행한다.
- 각 단계마다 구현 → 검증 → 문서화 → Git Commit. GitHub Push 는 별도 지시 전까지 하지 않는다.
- 기존 LAC 기능, 설계 원칙, GUI·TUI, Action Registry, 감사 기록, 검증 체계를 유지하면서 완성도를 높인다.

### 12-2. 보안
- 모든 단계에서 핵심 권한·인증·명령 실행 보안을 점검한다.
- Phase 6 이후 공통 **Security Assurance & Trust 마스터 요구사항**을 본격 적용한다.
  마스터 문서: **`docs/SECURITY_ASSURANCE.md`** (v1.0, 2026-12-11 수령, 전문 보존). 10개 공식 검증 영역, 상태 체계
  (PASS / FAIL / NOT TESTED / BLOCKED / N/A / RETEST REQUIRED / DEFERRED / MITIGATED / ACCEPTED RISK), 보고서
  (`docs/SECURITY_ASSURANCE_REPORT.md` 내부, `docs/SECURITY_AND_TRUST.md` 공개)와 Security & Trust Center 화면을 정의한다.
- 최종 보안 작업에 반드시 포함: 실제 보안 검사, 취약점 수정, 재검사, 기능 회귀 검증, 내부·공개 보고서 작성,
  웹서비스의 **Security & Trust 화면** 구현. **수행하지 않은 검사를 PASS 로 표시하지 않는다.**

### 12-3. 테스트 환경 사용 원칙
- db1, db2, db3 (LAC 인벤토리 이름 DB-01/DB-02/DB-03) 는 재사용 가능한 **LAC 테스트 VM** 이다. 기존 Galera 구성,
  데이터베이스, 관련 서비스의 보존은 요구되지 않는다. 실제 원격 변경, 사용자·그룹, 서비스·패키지, 스토리지·네트워크
  변경, 실패·복구 테스트에 사용할 수 있으며 기존 구성의 삭제·재구성도 허용된다.
- 이전의 "DB-01 조회 전용" 제한은 해제되었다 (DBOC 1차 개발 종료, 별도 LAC-NODE-01 VM 은 만들지 않음).
- 작업 전 대상 VM 을 확인한다. 다른 개발 프로젝트의 노드나 **LAC Manager(dev-linux-01)** 를 변경 대상으로 혼동하지 않는다.
- **Docker Administration Center** 와 **Mobile Forensics Center** 는 다른 노드의 별도 Claude CLI 에서 병렬 개발 중이므로
  해당 프로젝트·노드는 건드리지 않는다.
- 테스트용 객체는 `lac-test-` 접두사를 쓰고 끝나면 정리한다 (`scripts/verify_remote.py`).
