<div align="center">
  <img src="docs/screenshots/prompt.webp" width="120" alt="HackNyang LAC의 초록색 마스코트 Prompt">
  <h1>HackNyang LAC</h1>
  <p><strong>Linux Administration Center</strong></p>
  <p>Ubuntu 한 대를 관리하면서 각 작업에 쓰인 Linux 명령과 결과를 배우는 웹 콘솔</p>
  <p>
    <img src="https://img.shields.io/badge/Ubuntu-22.04_Desktop-E95420?logo=ubuntu&logoColor=white" alt="Ubuntu 22.04 Desktop">
    <img src="https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white" alt="Python 3.10">
    <img src="https://img.shields.io/badge/FastAPI-Web_%2B_Textual_TUI-009688?logo=fastapi&logoColor=white" alt="FastAPI 웹과 Textual TUI">
    <img src="https://img.shields.io/badge/한국어_%2F_English-Light_%2F_Dark-3EC08A" alt="한국어와 영어, 라이트와 다크 테마">
    <img src="https://img.shields.io/badge/bind-127.0.0.1%3A8000-555" alt="기본 주소 127.0.0.1:8000">
  </p>
  <p><a href="#미리보기--실행--검증">작업 흐름</a> · <a href="#화면-둘러보기">화면 둘러보기</a> · <a href="#안전한-구조">안전한 구조</a> · <a href="#빠른-시작">빠른 시작</a> · <a href="#접속과-인증">접속과 인증</a> · <a href="#업데이트">업데이트</a></p>
</div>

<br>

![라이트 테마 한국어 대시보드와 다크 테마 영어 대시보드를 겹쳐 놓은 LAC 화면. CPU·메모리·디스크·네트워크 실측 지표와 시간대별 그래프를 표시한다.](docs/screenshots/hero.webp)

LAC는 Cockpit이나 Windows Admin Center처럼 브라우저에서 Linux를 관리하는 콘솔입니다. 차이는 **모든 작업이 수업 자료가 된다는 것**입니다. 버튼을 누르기 전에 실행할 명령을 보여 주고, 실행한 뒤에는 실제로 실행된 명령, 출력, 종료 코드, 그리고 결과를 시스템에서 다시 확인한 검증 명령까지 한 화면에 남깁니다.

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
```

- 모든 작업은 하나의 Action 레지스트리에 등록되고, 미리보기·헬퍼 허용 목록·감사·명령어 가이드가 같은 정의를 사용합니다.
- 비밀번호와 패스프레이즈는 argv에 넣지 않고 stdin/fd로 전달하며 로그와 감사 기록에 남기지 않습니다.
- 보호 규칙은 경고 < 확인 < 이름 재입력 < 거부 순서입니다. 시스템 계정, 권한 그룹, 데이터 삭제, 네트워크 단절, 포맷, 중요 파일 같은 위험한 경우에만 강한 단계를 씁니다.

자세한 내용은 [아키텍처](ARCHITECTURE.md)에 있습니다.

## 빠른 시작

Ubuntu 22.04 Desktop의 일반 사용자 계정, Python 3.10, Git, 인터넷 연결, 최신 웹 브라우저가 필요합니다. Git이 없다면 먼저 `sudo apt update && sudo apt install git`을 실행하세요.

```bash
git clone https://github.com/hacknyang-back/linux-administration-center.git
cd linux-administration-center
./install.sh
./run.sh
```

설치 스크립트는 프로젝트 안에 Python 가상환경을 만들고 의존성을 설치합니다. Ubuntu의 가상환경 패키지가 빠져 있으면 그 패키지를 설치할 때만 sudo를 사용합니다. Claude Code, Codex CLI, Node.js는 필요하지 않습니다.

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

| 할 일 | 방법 |
|---|---|
| 시작 / 다시 시작 | 프로젝트에서 `./run.sh`. 종료 후 같은 명령으로 재실행 |
| 종료 | 서버를 실행한 터미널에서 **Ctrl+C** |
| 웹 상태 확인 | 브라우저에서 접속하거나 `curl -fsS http://127.0.0.1:8000/api/session` 실행. 로그인 전에도 인증 여부를 반환 |
| 포트 변경 | `LAC_PORT=8010 ./run.sh` 또는 `./run.sh --port 8010`. 충돌하면 기존 서버는 그대로 두고 비어 있는 포트를 선택 |
| 포트 설정 유지 | `~/.config/lac/config.json`에 JSON 숫자로 `{"port": 8010}` 지정. 환경 변수와 실행 옵션이 우선 |
| Textual TUI | `./run.sh tui` |
| 권한 헬퍼 상태 | `./run.sh status` 또는 웹의 설정 화면 |

서버는 포그라운드에서 실행됩니다. 실행한 터미널을 닫으면 접속이 끊길 수 있습니다. 포트를 변경한 경우 SSH 포트 전달과 상태 확인 명령의 포트도 함께 바꾸세요.

## 시스템 변경 권한

자기 소유 파일 관리, 압축, 백업 및 일반 조회부터 사용할 수 있습니다. 사용자 생성이나 시스템 서비스 제어가 필요한 **관리자 본인의 실습 VM**에서는 프로젝트 디렉터리에서 아래 명령을 한 번 실행하세요.

```bash
sudo bash scripts/setup-privileged.sh
./run.sh status
```

이 단계는 관리 도구 패키지, root 소유 헬퍼와 코어 사본, 해당 사용자 전용 sudo 규칙, 테스트용 systemd 유닛을 설치합니다. 웹과 TUI는 일반 사용자로 실행하세요. 헬퍼는 등록된 작업만 받아 인수와 보호 규칙을 다시 검사합니다. 이 계정은 시스템 변경 권한을 갖게 되므로 신뢰하는 관리자에게만 허용하세요. 실제 파일 삭제, 포맷, 패키지 변경 전에 대상과 미리보기 명령을 확인하세요.

## 업데이트

서버를 Ctrl+C로 종료하세요. 중요한 기록이 있으면 `~/.local/share/lac` 전체와 사용 중인 `~/.config/lac`를 본인만 읽을 수 있는 위치에 백업한 뒤 프로젝트 디렉터리에서 실행하세요. `LAC_DATA_DIR` 또는 `LAC_CONFIG`를 지정했다면 실제 사용 경로를 백업하고 재실행할 때도 같은 값을 사용하세요.

```bash
git pull --ff-only
./install.sh
# 권한 헬퍼를 사용하는 경우에만 실행
sudo bash scripts/setup-privileged.sh
./run.sh
```

관리자 해시, 서버 측 세션, 감사 기록과 롤백 상태는 소스와 분리됩니다. 설치를 다시 실행해도 기존 DB와 설정을 초기화하지 않습니다. Git이 로컬 변경 때문에 업데이트를 거부하면 `git status`로 확인하고 수정한 파일을 먼저 보존하세요.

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
| 스토리지 | lsblk 트리, 마운트, 이미지 파일·루프 장치, 포맷(이름 재입력 필요) |
| 암호화 | GPG 파일/폴더 대칭 암호화·복호화(검증 포함), LUKS 열기/닫기/생성/헤더 |
| 압축 | zip, tar, gz, bz2, xz, 7z, **AES-256 ZIP**, **암호화 7z(파일 이름까지)**, 압축 수준, 내용 보기, 해제 |
| 백업 | tar 백업 + SHA-256 + 매니페스트, 검증, 복원 |
| 무결성 | 해시 계산, 기대 값 비교, 폴더 기준선 생성·확인 |
| 명령어 가이드 | LAC 가 쓰는 모든 명령어의 옵션·예시와, 그 명령을 쓰는 LAC 작업 |
| 감사 이력 | 모든 작업의 실행자·명령·종료 코드·검증 결과, 필터, JSON 내보내기 |
| 웹 터미널 | xterm.js + PTY. 비밀번호 재확인 후 LAC 계정으로 실행 (root 셸 아님) |

화면은 한국어/영어, 라이트/다크 테마를 지원하며 좁은 화면에서도 동작합니다.

## 오류 해결과 제한 사항

- **설치가 중단될 때** — 패키지 저장소와 PyPI에 접속 가능한지 확인한 뒤 같은 디렉터리에서 `./install.sh`를 다시 실행하세요. sudo 권한이 없고 가상환경 모듈이 빠졌다면 시스템 관리자에게 `python3-venv` 설치를 요청하세요.
- **서버가 열리지 않을 때** — 터미널의 첫 오류와 실제 접속 주소를 확인하세요. `ss -ltn`으로 포트를 확인할 수 있습니다. VM 밖에서는 SSH 터널을 사용하세요. 외부 인터페이스 바인딩은 실행 단계에서 차단합니다.
- **권한 필요 메시지** — 헬퍼 설치와 코어 버전을 확인하세요. 업데이트 후 버전이 다르면 위의 헬퍼 설치 단계를 다시 실행하세요. UFW, NetworkManager, systemd 등은 해당 OS 도구와 서비스가 사용 가능해야 합니다.
- **민감정보** — 비밀번호는 scrypt 해시로 저장하고 세션 쿠키는 HttpOnly·SameSite=Strict를 사용합니다. 감사 DB와 백업에는 계정명, 파일 경로 및 명령 출력이 포함될 수 있으므로 공유 전에 내용을 검토하세요.
- **검증 범위** — 지원·검증 대상은 Ubuntu 22.04 Desktop입니다. 패키지 설치·제거와 일부 방화벽 변경은 실제 재검증이 남아 있습니다. 기능별 검증 범위와 관찰값은 [현황](PROJECT_STATUS.md)과 [검증 기록](VERIFICATION.md)에 있습니다.

## 개발과 브랜드

테스트는 `./install.sh --with-tests`, `.venv/bin/python -m pytest -q tests`, `python3 scripts/check_i18n.py` 순서로 실행합니다. [아키텍처](ARCHITECTURE.md), [문제 해결](TROUBLESHOOTING.md), [개발 기록](DEV_LOG.md)에서 구현과 운영 세부 사항을 볼 수 있습니다.

<img src="docs/screenshots/prompt.webp" width="56" align="left" alt="Prompt 마스코트">

초록색 고양이 Prompt(프롬프트)는 HackNyang Suite의 LAC 마스코트입니다. 얼굴의 `>_`는 LAC가 모든 작업에서 보여 주는 명령 프롬프트를 뜻합니다. 로고는 [Suite의 브랜드 원본](https://github.com/hacknyang-back/docker-administration-center/blob/HEAD/assets/hacknyang-logo.jpg)에서 가져왔습니다.

<br clear="left">

스크린샷은 별도 데이터 디렉터리에서 실행한 LAC의 실제 화면입니다(Ubuntu 22.04.5 VM, `lac-test-` 접두사의 임시 파일 사용). 촬영한 VM의 권한 헬퍼가 이전 버전이어서 표시되던 "헬퍼 갱신 필요" 안내 띠는 캡처에서 숨겼고, 대시보드의 상태 점검에는 그 상태가 그대로 남아 있습니다. 첫 화면과 작업 흐름, 테마 비교 이미지는 실제 캡처를 잘라 배치한 것입니다.
