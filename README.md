<div align="center">
  <img src="docs/screenshots/prompt.webp" width="120" alt="HackNyang LAC의 초록색 마스코트 Prompt">
  <h1>HackNyang LAC</h1>
  <p><strong>Linux Administration Center</strong></p>
  <p>실제 Linux 서버를 관리하면서, 각 작업의 실제 명령·결과·시스템 구조를 그대로 보여 주는 웹 콘솔</p>
  <p><a href="README.en.md">English</a> · 한국어</p>
  <p>
    <img src="https://img.shields.io/badge/version-1.0.1-3EC08A" alt="버전 1.0.1">
    <img src="https://img.shields.io/badge/Ubuntu-22.04_LTS-E95420?logo=ubuntu&logoColor=white" alt="Ubuntu 22.04 LTS">
    <img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache License 2.0">
    <img src="https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10">
    <img src="https://img.shields.io/badge/FastAPI-Web_%2B_Textual_TUI-009688?logo=fastapi&logoColor=white" alt="FastAPI 웹과 Textual TUI">
    <img src="https://img.shields.io/badge/한국어_%2F_English-Light_%2F_Dark-3EC08A" alt="한국어와 영어, 라이트와 다크 테마">
    <img src="https://img.shields.io/badge/bind-127.0.0.1%3A8000-555" alt="기본 주소 127.0.0.1:8000">
  </p>
  <p><a href="#미리보기--실행--검증">작업 흐름</a> · <a href="#화면-둘러보기">화면 둘러보기</a> · <a href="#안전한-구조">안전한 구조</a> · <a href="#설치">설치</a> · <a href="#접속과-인증">접속과 인증</a> · <a href="#업데이트와-롤백">업데이트</a> · <a href="#지원-환경과-제한">지원 환경</a></p>
</div>

<br>

![라이트 테마 한국어 대시보드와 다크 테마 영어 대시보드를 겹쳐 놓은 LAC 화면. CPU·메모리·디스크·네트워크 실측 지표와 시간대별 그래프를 표시한다.](docs/screenshots/hero.webp)

LAC는 Cockpit이나 Windows Admin Center처럼 브라우저에서 Linux를 관리하는 콘솔입니다. 차이는 **모든 작업이 수업 자료가 된다는 것**입니다. 버튼을 누르기 전에 실행할 명령을 보여 주고, 실행한 뒤에는 실제로 실행된 명령, 출력, 종료 코드, 그리고 결과를 시스템에서 다시 확인한 검증 명령까지 한 화면에 남깁니다.

**Linux CLI ↔ 실제 시스템 상태 ↔ LAC 화면 ↔ 구조 시각화**가 같은 값을 보여 주는 것이 목표입니다. 학생이 터미널에서 `mdadm`, `useradd`, `systemctl` 로 바꾼 결과는 LAC 를 새로고침하면 그대로 보이고, LAC 에서 실행한 작업은 실제 명령과 검증 결과로 남습니다. LAC 는 시뮬레이터나 웹 교재가 아니라 실제 서버를 바꾸는 관리 도구입니다.

- **중앙 관리, 에이전트 없음** — LAC 는 관리 서버(Manager) 한 대에만 설치합니다. 다른 Linux 서버는 SSH(조회·검증)와 Ansible 모듈(변경)로 관리하며, 대상 서버에는 SSH 계정과 sudo 외에 설치할 것이 없습니다.
- **강의용 시각화** — RAID·LVM 구성, 포트↔프로세스↔서비스, UFW→nftables, WEB→WAS→DB 연결을 실제 조회 결과로 그립니다. 확인하지 않은 연결은 정상으로 표시하지 않습니다.

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>명령을 먼저 보여 줍니다</h3>
      사용자 생성, <code>chmod</code>, 서비스 재시작, UFW 규칙처럼 시스템을 바꾸는 작업은 실행 전에 미리보기 창에서 argv 그대로의 명령과 검증 명령을 확인합니다. 실행하지 않은 명령을 실행된 것처럼 표시하지 않습니다.
    </td>
    <td width="50%" valign="top">
      <h3>실제 시스템으로 검증합니다</h3>
      작업이 끝나면 <code>getent</code>, <code>stat</code>, <code>systemctl is-active</code>, <code>nmcli</code>, <code>ufw status</code> 등으로 결과를 다시 관찰합니다. 결과는 공통 형식(성공·실패·변경 없음·권한 필요 등)으로 표시되고 감사 이력에 남습니다.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>root 없이 안전하게</h3>
      웹과 TUI는 일반 사용자로 실행되고 <code>127.0.0.1</code>에만 바인딩합니다. root가 필요한 작업만 등록된 root 소유 헬퍼로 전달되며, 헬퍼는 인수와 보호 규칙을 다시 검사합니다. 위험한 작업은 확인 체크, 이름 재입력, 거부 단계로 막습니다.
    </td>
    <td width="50%" valign="top">
      <h3>잘못 바꿔도 돌아옵니다</h3>
      네트워크와 방화벽 변경은 정해진 시간 안에 확인하지 않으면 <b>자동으로 롤백</b>됩니다. 저장소 실습은 루프 이미지로, 네트워크 실습은 dummy 프로필로 할 수 있어 관리 중인 VM의 접속을 끊지 않습니다.
    </td>
  </tr>
</table>

## 미리보기 → 실행 → 검증

![chmod 미리보기, 실행 결과와 종료 코드, AES-256 ZIP 압축의 실행 결과와 검증을 순서대로 보여 주는 세 화면](docs/screenshots/workflow.webp)

파일 탐색기에서 권한을 고르면 LAC가 실행할 `chmod` 명령을 먼저 보여 줍니다. 실행 후에는 명령 출력과 종료 코드, `stat` 검증 결과를 확인하고 감사 이력에서 다시 열 수 있습니다. 압축처럼 Python 라이브러리를 사용하는 작업은 실제 호출과 학습용 CLI 예시를 구분해 표시합니다. 위 세 번째 화면의 ZIP은 `pyzipper`로 만들고, 모든 항목이 ZipCrypto가 아닌 WinZip AES-256(방식 99)인지 다시 확인한 결과입니다.

## 화면 둘러보기

### 시스템 한눈에

대시보드는 CPU·메모리·디스크·네트워크를 실측해 그래프로 그리고, 주요 서비스와 상태 점검 결과를 함께 보여 줍니다. **Ctrl K** 명령 팔레트로 페이지, 사용자, 그룹, 서비스, 명령어 가이드 항목을 바로 찾고 테마와 언어도 전환할 수 있습니다.

| 대시보드 | 명령 팔레트 |
| --- | --- |
| [![코어 정보, CPU·메모리 그래프, 상태 점검과 빠른 작업이 있는 한국어 대시보드](docs/screenshots/dashboard.webp)](docs/screenshots/dashboard.webp) | [![권한을 검색해 사용자·그룹·파일 권한 페이지와 chmod·getfacl·stat·umask 가이드를 찾은 명령 팔레트](docs/screenshots/palette.webp)](docs/screenshots/palette.webp) |

### 계정과 파일 권한

사용자와 그룹은 `getent passwd`/`getent group`에서 읽습니다. 기본 그룹(passwd GID)으로만 속한 멤버는 `/etc/group`에 나타나지 않으므로 따로 구분해 보여 줍니다. 파일 탐색기는 rwx 체크박스와 8진수·문자 모드, SUID/SGID/Sticky, 소유자 변경을 지원합니다.

| 그룹과 기본 그룹 멤버 | 파일 탐색기와 권한 |
| --- | --- |
| [![그룹 목록과 기본 그룹 멤버 설명, 데이터 출처 명령이 표시된 그룹 화면](docs/screenshots/groups.webp)](docs/screenshots/groups.webp) | [![홈 디렉터리 파일 목록과 권한 기초 설명 패널이 있는 다크 테마 파일과 권한 화면](docs/screenshots/permissions.webp)](docs/screenshots/permissions.webp) |

### 네트워크와 방화벽

인터페이스, 경로, DNS를 읽고 NetworkManager 프로필을 `nmcli`로 편집합니다. 방화벽 화면은 UFW 규칙이 iptables(nft 백엔드)를 거쳐 커널의 nf_tables에 어떻게 반영되는지 이 머신의 실제 값으로 보여 줍니다. 두 영역의 변경은 자동 롤백으로 보호됩니다.

| 네트워크 | 방화벽: UFW → iptables → nf_tables |
| --- | --- |
| [![lo와 ens32 인터페이스의 주소, MAC, MTU, 관리 상태를 보여 주는 네트워크 화면](docs/screenshots/network.webp)](docs/screenshots/network.webp) | [![UFW, iptables, nf_tables의 관계도와 UFW 상태 패널이 있는 다크 테마 방화벽 화면](docs/screenshots/firewall.webp)](docs/screenshots/firewall.webp) |

### 프로세스, 서비스, 로그, 패키지

| 프로세스와 포트 | systemd 서비스 |
| --- | --- |
| [![PID, 사용자, CPU, 메모리, 명령줄을 정렬해 보는 프로세스 목록](docs/screenshots/processes.webp)](docs/screenshots/processes.webp) | [![active·enabled 상태와 시작·중지·재시작 버튼이 있는 서비스 목록](docs/screenshots/services.webp)](docs/screenshots/services.webp) |
| **journalctl 로그** | **패키지** |
| [![유닛, 심각도, 기간, 정규식 필터와 실행할 journalctl 명령이 보이는 로그 화면](docs/screenshots/logs.webp)](docs/screenshots/logs.webp) | [![설치된 패키지의 버전, 섹션, 우선순위, 크기를 보여 주는 패키지 화면](docs/screenshots/packages.webp)](docs/screenshots/packages.webp) |

### 저장소와 데이터 보호

| 스토리지 (lsblk 트리) | 암호화 (GPG · LUKS) |
| --- | --- |
| [![디스크와 파티션, 파일시스템, 마운트 지점과 사용량을 트리로 보여 주는 스토리지 화면](docs/screenshots/storage.webp)](docs/screenshots/storage.webp) | [![파일을 골라 GPG로 암호화하거나 LUKS 볼륨을 다루는 암호화 화면](docs/screenshots/encryption.webp)](docs/screenshots/encryption.webp) |
| **압축 (AES-256 ZIP · 암호화 7z)** | **무결성 (해시 · 기준선)** |
| [![파일 탐색기에서 항목을 골라 압축 형식을 선택하는 압축 화면](docs/screenshots/compression.webp)](docs/screenshots/compression.webp) | [![해시 계산, 기대 값 비교, 폴더 기준선과 각 작업의 명령 예시가 있는 무결성 화면](docs/screenshots/integrity.webp)](docs/screenshots/integrity.webp) |

### 배우고, 기록하고, 직접 입력하기

명령어 가이드는 LAC가 사용하는 명령의 옵션과 예시를 정리하고 그 명령을 쓰는 LAC 작업을 연결합니다. 감사 이력은 모든 작업의 실행자, 명령, 종료 코드, 검증 결과를 남깁니다. 웹 터미널은 비밀번호를 다시 확인한 뒤 LAC 계정으로 실행되는 실제 셸(PTY)을 엽니다. root 셸이 아닙니다.

| 명령어 가이드 | 감사 이력 |
| --- | --- |
| [![rsync, 7z, chmod 등 명령의 옵션과 예시 카드가 있는 다크 테마 명령어 가이드](docs/screenshots/guide.webp)](docs/screenshots/guide.webp) | [![압축과 chmod 작업의 시간, 대상, 상태, 검증, 실행자, 소요 시간이 표시된 감사 이력](docs/screenshots/audit.webp)](docs/screenshots/audit.webp) |

[![id, uname, ls, systemctl is-active 명령을 실행한 다크 테마 웹 터미널](docs/screenshots/terminal.webp)](docs/screenshots/terminal.webp)

### 한국어 / English · Light / Dark

모든 화면은 한국어와 영어, 라이트와 다크 테마를 전환할 수 있으며 좁은 화면에서도 동작합니다. 명령과 출력은 언어와 관계없이 실제 값 그대로 표시됩니다.

![같은 사용자 화면을 대각선으로 나누어 왼쪽은 한국어 라이트 테마, 오른쪽은 영어 다크 테마로 보여 주는 화면](docs/screenshots/themes.webp)

## 안전한 구조

```mermaid
flowchart LR
    UI["웹 콘솔 · Textual TUI<br/>일반 사용자로 실행"] -->|"127.0.0.1 · 세션 · CSRF"| API["FastAPI"]
    API --> RUN["Runner<br/>검증 → 보호 규칙 → 계획 → 실행 → 재검증 → 감사"]
    RUN -->|"일반 권한 작업"| EXEC["Executor<br/>argv 목록 · shell=True 없음"]
    RUN -->|"root가 필요한 등록 작업만"| HELPER["root 소유 헬퍼<br/>sudo 규칙 1개 · 인수·보호 규칙 재검사"]
    EXEC --> OS["Ubuntu 22.04<br/>getent · stat · systemctl · nmcli · ufw · lsblk …"]
    HELPER --> OS
    RUN --> AUDIT["감사 DB · 롤백 상태<br/>~/.local/share/lac"]
    RUN -->|"원격: 조회·검증 SSH / 변경 Ansible 모듈"| NODES["관리 대상 Linux 서버<br/>LAC 설치 없음 · SSH 키 + sudo"]
```

위 그림의 왼쪽(웹·API·Runner·헬퍼·감사 DB)은 **관리 서버**에만 있습니다. 관리 대상 서버의 root 권한은 그 서버 계정의 sudo 로 얻으며, 관리 서버의 root 헬퍼와는 별개입니다.

- 모든 작업은 하나의 Action 레지스트리에 등록되고, 미리보기·헬퍼 허용 목록·감사·명령어 가이드가 같은 정의를 사용합니다.
- 비밀번호와 패스프레이즈는 argv에 넣지 않고 stdin/fd로 전달하며 로그와 감사 기록에 남기지 않습니다.
- 보호 규칙은 경고 < 확인 < 이름 재입력 < 거부 순서입니다. 시스템 계정, 권한 그룹, 데이터 삭제, 네트워크 단절, 포맷, 중요 파일 같은 위험한 경우에만 강한 단계를 씁니다.

자세한 내용은 [아키텍처](ARCHITECTURE.md)에 있습니다.

## 설치

공식 지원 환경은 **Ubuntu 22.04 LTS (x86_64)** 입니다. 일반 사용자 계정(sudo 가능), 인터넷 연결, 최신 웹 브라우저가 필요합니다. 자세한 절차와 문제 해결은 [설치 문서](docs/INSTALLATION.md)에 있습니다.

```bash
# 1) 검증된 릴리스 받기 (GitHub Releases 의 lac-X.Y.Z.tar.gz 와 SHA256SUMS)
mkdir -p ~/lac && cd ~/lac
V=1.0.1
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/lac-$V.tar.gz
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/SHA256SUMS
sha256sum -c SHA256SUMS                       # lac-1.0.1.tar.gz: OK 여야 계속
tar xzf lac-$V.tar.gz && cd lac-$V

# 2) 설치 (일반 사용자) — 원격 서버 관리까지 쓰려면 --with-ansible, 백그라운드 실행까지 하려면 --service
./install.sh --with-ansible --service

# 3) root 헬퍼 (시스템 변경 기능용, 이 단계만 root)
sudo bash scripts/setup-privileged.sh
./run.sh status
```

Git 으로 받으려면 `git clone` 후 `git checkout v1.0.1` 로 릴리스 태그를 고르고 같은 `./install.sh` 를 실행합니다. 원격 스크립트를 내려받아 바로 실행하는 `curl | bash` 방식은 제공하지 않습니다.

## 접속과 인증

1. LAC를 실행한 Ubuntu의 브라우저에서 **http://127.0.0.1:8000** 을 엽니다. 포트를 바꿨으면 터미널에 표시된 주소를 사용합니다.
2. 최초 설정 화면에서 LAC 전용 아이디(영문·숫자·점·밑줄·하이픈 3~32자)와 비밀번호(8~256자)를 정하면 로그인됩니다. 배포본에 기본 비밀번호는 없습니다. 같은 머신의 사용자가 로컬 포트에 접속할 수 있으므로 설치자가 처음 실행한 직후 계정을 만드세요. 공유 호스트에서는 실행 전에 아래 복구 명령으로 관리자 계정을 먼저 만들 수도 있습니다.
3. 왼쪽 메뉴 아래 로그아웃 버튼으로 세션을 종료합니다. 다음 접속에는 같은 아이디와 비밀번호를 사용합니다. 세션은 기본 12시간, 비활동 2시간 후 만료됩니다.
4. 로그인 정보를 잊으면 서버를 종료하고 같은 Linux 계정과 데이터 경로에서 `.venv/bin/python -m lac set-admin admin`을 실행하세요. 새 비밀번호를 두 번 입력하면 기존 관리자 계정과 세션이 교체됩니다.

다른 PC에서는 SSH 접속이 가능한 VM에 포트를 전달하세요. 아래의 `USER`와 `VM_HOST`를 실제 SSH 사용자와 호스트로 바꾸고, 이 터미널을 열어 둔 채 PC 브라우저에서 같은 로컬 주소를 엽니다.

```bash
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 USER@VM_HOST
```

## 실행과 종료

| 할 일 | 명령 |
|---|---|
| 백그라운드 시작 / 종료 / 재시작 | `./run.sh start` · `./run.sh stop` · `./run.sh restart` (systemd **사용자** 유닛 `lac`, root 불필요) |
| 상태 | `./run.sh status` — 버전, 서비스, 웹 응답, DB 무결성, 등록 서버와 마지막 연결 테스트, root 헬퍼 일치 여부 |
| 로그 | `./run.sh logs` (`-f` 로 계속 보기) |
| 버전 | `./run.sh version` (릴리스의 `VERSION` 파일, Git 작업 트리면 `git describe` 함께) |
| 포그라운드 실행 | `./run.sh` (Ctrl+C 로 종료) |
| 포트 변경 | `~/.config/lac/config.json` 에 `{"port": 8010}`, 일회성은 `LAC_PORT=8010 ./run.sh` |
| 관리자 계정 생성·재설정 | `./run.sh set-admin admin` |
| Textual TUI | `./run.sh tui` |

로그아웃한 뒤에도 계속 실행되고 서버 부팅 때 자동으로 시작되게 하려면 `loginctl enable-linger $USER` 를 한 번 실행하세요. 자세한 운영 구성은 [배포 문서](docs/DEPLOYMENT.md)에 있습니다.

## 시스템 변경 권한

자기 소유 파일 관리, 압축, 백업 및 일반 조회부터 사용할 수 있습니다. 사용자 생성이나 시스템 서비스 제어가 필요한 **관리자 본인의 실습 VM**에서는 프로젝트 디렉터리에서 아래 명령을 한 번 실행하세요.

```bash
sudo bash scripts/setup-privileged.sh
./run.sh status
```

이 단계는 관리 도구 패키지, root 소유 헬퍼와 코어 사본, 해당 사용자 전용 sudo 규칙, 테스트용 systemd 유닛을 설치합니다. 웹과 TUI는 일반 사용자로 실행하세요. 헬퍼는 등록된 작업만 받아 인수와 보호 규칙을 다시 검사합니다. 이 계정은 시스템 변경 권한을 갖게 되므로 신뢰하는 관리자에게만 허용하세요. 실제 파일 삭제, 포맷, 패키지 변경 전에 대상과 미리보기 명령을 확인하세요.

## 업데이트와 롤백

업데이트는 GitHub 의 **게시된 안정 릴리스**만 대상으로 하며, 기본 브랜치의 최신 커밋을 받지 않습니다.

```bash
./run.sh backup              # DB(관리자·세션·감사·서버 목록)·SSH 키·설정 백업 (~/.local/share/lac/backups)
./run.sh update              # 최신 릴리스 확인 → SHA-256 확인 → 옆 폴더(../lac-X.Y.Z)에 설치 → 백업 → 전환 → 상태 확인
./run.sh rollback            # 직전 설치로 되돌리기 (--restore-db: 업데이트 직전 DB 로)
```

새 버전이 시작되지 않거나 관리자·서버 정보가 사라지면 자동으로 이전 버전과 업데이트 직전 DB 로 돌아갑니다. root 헬퍼 갱신이 필요하면 명령을 안내만 하고 실행하지 않습니다. SHA-256 은 내려받은 파일이 릴리스와 같은지 확인할 뿐 배포자 서명은 아닙니다. 지원 범위와 수동 복구는 [업그레이드 문서](docs/UPGRADE.md)에 있습니다.

## 기능 전체 목록

| 영역 | 내용 |
|---|---|
| 대시보드 | CPU/메모리/디스크/네트워크 실시간 차트, 코어별 사용률, 파일시스템, 주요 서비스, 상태 요약 |
| 사용자 / 그룹 | 생성·수정·잠금·삭제, 비밀번호(stdin), 그룹 가입/탈퇴, 기본 그룹(passwd GID) 멤버 구분 표시, 일괄 작업 |
| 파일과 권한 | 실제 파일 탐색기, rwx 체크박스 + 8진수/문자 모드, SUID/SGID/Sticky, chown/chgrp, 이름 변경·삭제 |
| 네트워크 | 인터페이스·경로·DNS, NetworkManager 프로필 편집(nmcli), dummy 테스트 프로필, netplan 보기, **자동 롤백** |
| 방화벽 | UFW 규칙·기본 정책·활성화, UFW → iptables(nft 백엔드) → nf_tables 관계도, LAC 전용 nft 테이블, **자동 롤백** |
| 프로세스·포트 | ps/ss, 포트↔프로세스 연결, 시그널 보내기 |
| 서비스 | systemd 목록·필터, 시작/중지/재시작/자동 시작, 상태·유닛 파일·최근 로그 |
| 로그 | journalctl 필터(유닛, 심각도, 기간, 정규식, 커널, 부팅), 실시간, /var/log 파일 |
| 패키지 | 설치 목록·검색·업데이트, 설치/제거/업그레이드(apt-get) |
| 작업 스케줄러 | 사용자 crontab 편집(시각적 빌더 + 사람이 읽는 설명 + 다음 실행 시각), 시스템 cron, systemd 타이머 |
| 스토리지 | lsblk 트리, 파티션, 마운트·fstab, 이미지 파일·루프 장치, 포맷(이름 재입력 필요), RAID(mdadm)·LVM 구조도, 쿼터, 스왑 |
| 암호화 | GPG 파일/폴더 대칭 암호화·복호화(검증 포함), LUKS 열기/닫기/생성/헤더 |
| 압축 | zip, tar, gz, bz2, xz, 7z, **AES-256 ZIP**, **암호화 7z(파일 이름까지)**, 압축 수준, 내용 보기, 해제 |
| 백업 | tar 백업 + SHA-256 + 매니페스트, 검증, 복원 |
| 무결성 | 해시 계산, 기대 값 비교, 폴더 기준선 생성·확인 |
| 명령어 가이드 | LAC 가 쓰는 모든 명령어의 옵션·예시와, 그 명령을 쓰는 LAC 작업 |
| 감사 이력 | 모든 작업의 실행자·명령·종료 코드·검증 결과, 필터, JSON 내보내기 |
| 웹 터미널 | xterm.js + PTY. 비밀번호 재확인 후 LAC 계정으로 실행 (root 셸 아님), 원격 서버는 SSH |
| 토폴로지 | 서버·서비스 관계와 실제 통신 확인 결과(WEB → WAS → DB), 설정상 관계와 검증된 연결 구분 |
| 인프라 서비스 | SSH/SFTP, DNS(BIND9), DHCP, 시간 동기화, NFS, Samba, Nginx/Apache, Tomcat, MariaDB |
| 커널과 시간 | sysctl(실행 값과 부팅 시 적용 파일 비교, 영구 설정), 시간대(timedatectl) |
| 보안·신뢰 | 마지막 보안 평가의 10개 영역 결과·발견 사항·잔여 위험·미검사 항목, 실행 빌드 무결성 비교(읽기 전용) |

화면은 한국어/영어, 라이트/다크 테마를 지원하며 좁은 화면에서도 동작합니다.

### 원격 서버 관리

`서버` 화면에서 다른 Linux 서버를 등록하고, LAC 전용 SSH 키를 서버에 등록(`ssh-copy-id`)한 뒤 호스트 키 지문을 서버
콘솔에서 비교해 신뢰하면, 연결 테스트(SSH 공개키 인증 · 비밀번호 없는 sudo 여부 · Ansible ping · 실제 OS/CPU/메모리/디스크)를
거쳐 사이드바의 서버 카드에서 관리 대상을 바꿀 수 있습니다. 대시보드부터 스토리지·인프라 서비스·웹 터미널까지 모든 관리 화면이
선택한 서버를 대상으로 동작하며, 조회와 검증은 그 서버에서 SSH 로, 변경은 Ansible 모듈로 실행됩니다. 원격 실행 방식이 없는
개별 작업은 실행하지 않고 "지원하지 않음"으로 표시합니다(로컬로 대신 실행하지 않음). Ansible 은 `./install.sh --with-ansible`
로 별도 가상환경에 설치합니다. 실제 원격 검증은 노드 1대(DB-01)에서 수행했고, 여러 서버가 필요한 시나리오(DNS 보조 서버,
NFS/Samba 클라이언트, 일괄 작업)는 아직 검증 전입니다 — [현황](PROJECT_STATUS.md), [검증 기록](VERIFICATION.md).

### 문서

- [설치](docs/INSTALLATION.md) · [업그레이드와 롤백](docs/UPGRADE.md) · [배포와 운영](docs/DEPLOYMENT.md) · [문제 해결](TROUBLESHOOTING.md)
- [변경 이력](CHANGELOG.md) — 버전별 검증 범위·미검증 항목·제한 사항
- [강사용 사용 가이드](docs/INSTRUCTOR_GUIDE.md) — 수업 전 준비, 화면 활용, 위험 작업 주의, 오류 진단
- [수업 피드백 기록](docs/CLASSROOM_FEEDBACK.md) — 수업 중 발견한 문제를 남기는 양식
- [Security & Trust](docs/SECURITY_AND_TRUST.md) — 보안 검사 결과(화면: 학습과 감사 → 보안·신뢰). 공식 인증이 아닙니다.
- [보안 문제 신고](SECURITY.md)

![보안·신뢰 화면: 평가 정보, 10개 검증 영역(PASS 10과 함께 수용 위험·미검사·차단 항목 개수), 위험도별 발견 사항](docs/screenshots/security.png)

## 지원 환경과 제한

- **공식 지원(검증됨)**: 관리 서버 Ubuntu 22.04 LTS x86_64, Python 3.10, 관리 대상 Ubuntu 22.04. 다른 배포판·버전은 설치를 막고(`--unsupported-os` 로만 진행) 지원한다고 표시하지 않습니다.
- **권한**: 웹과 TUI 는 일반 사용자로 실행합니다. 시스템 변경은 root 소유 헬퍼(sudo 규칙 1개), 원격 서버는 그 서버 계정의 비밀번호 없는 sudo 가 필요합니다.
- **원격 관리**: SSH 공개키 인증 + 호스트 키 지문 확인 후 신뢰(자동 신뢰 없음), 변경은 Ansible(ansible-core 2.17, 별도 가상환경).
- **미검증**: 여러 노드가 필요한 시나리오(DNS 보조 서버, NFS/Samba 클라이언트, 일괄 작업), 재부팅 후 설정 유지, 실제 프로젝터·스크린 리더. 목록과 검증 조건은 [변경 이력](CHANGELOG.md)에 있습니다.

## 오류 해결과 제한 사항

- **설치가 중단될 때** — 패키지 저장소와 PyPI에 접속 가능한지 확인한 뒤 같은 디렉터리에서 `./install.sh`를 다시 실행하세요. sudo 권한이 없고 가상환경 모듈이 빠졌다면 시스템 관리자에게 `python3-venv` 설치를 요청하세요.
- **서버가 열리지 않을 때** — 터미널의 첫 오류와 실제 접속 주소를 확인하세요. `ss -ltn`으로 포트를 확인할 수 있습니다. VM 밖에서는 SSH 터널을 사용하세요. 외부 인터페이스 바인딩은 실행 단계에서 차단합니다.
- **권한 필요 메시지** — 헬퍼 설치와 코어 버전을 확인하세요. 업데이트 후 버전이 다르면 위의 헬퍼 설치 단계를 다시 실행하세요. UFW, NetworkManager, systemd 등은 해당 OS 도구와 서비스가 사용 가능해야 합니다.
- **민감정보** — 비밀번호는 scrypt 해시로 저장하고 세션 쿠키는 HttpOnly·SameSite=Strict를 사용합니다. 감사 DB와 백업에는 계정명, 파일 경로 및 명령 출력이 포함될 수 있으므로 공유 전에 내용을 검토하세요.
- **검증 범위** — 지원·검증 대상은 Ubuntu 22.04입니다. 다중 노드 시나리오, 재부팅 후 설정 유지, 실제 프로젝터·스마트폰·스크린 리더는 아직 검증 전입니다([변경 이력](CHANGELOG.md)). 기능별 검증 범위와 관찰값은 [현황](PROJECT_STATUS.md)과 [검증 기록](VERIFICATION.md)에 있습니다.

## 라이선스

[Apache License 2.0](LICENSE). 포함된 서드파티 구성 요소(xterm.js, JetBrains Mono, Pretendard)는 각자의 라이선스를 따릅니다 — [NOTICE](NOTICE).

## 개발과 브랜드

테스트는 `./install.sh --with-tests`, `.venv/bin/python -m pytest -q tests`, `python3 scripts/check_i18n.py` 순서로 실행합니다. [아키텍처](ARCHITECTURE.md), [문제 해결](TROUBLESHOOTING.md), [개발 기록](DEV_LOG.md)에서 구현과 운영 세부 사항을 볼 수 있습니다.

<img src="docs/screenshots/prompt.webp" width="56" align="left" alt="Prompt 마스코트">

초록색 고양이 Prompt(프롬프트)는 HackNyang Suite의 LAC 마스코트입니다. 얼굴의 `>_`는 LAC가 모든 작업에서 보여 주는 명령 프롬프트를 뜻합니다. 로고는 [Suite의 브랜드 원본](https://github.com/hacknyang-back/docker-administration-center/blob/HEAD/assets/hacknyang-logo.jpg)에서 가져왔습니다.

<br clear="left">

스크린샷은 별도 데이터 디렉터리에서 실행한 LAC의 실제 화면입니다(Ubuntu 22.04.5 VM, `lac-test-` 접두사의 임시 파일 사용). 촬영한 VM의 권한 헬퍼가 이전 버전이어서 표시되던 "헬퍼 갱신 필요" 안내 띠는 캡처에서 숨겼고, 대시보드의 상태 점검에는 그 상태가 그대로 남아 있습니다. 첫 화면과 작업 흐름, 테마 비교 이미지는 실제 캡처를 잘라 배치한 것입니다.
