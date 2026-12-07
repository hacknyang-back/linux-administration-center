<div align="center">
  <img src="docs/screenshots/prompt.webp" width="104" alt="HackNyang LAC의 초록색 마스코트 Prompt">
  <h1>HackNyang LAC</h1>
  <p><strong>Linux Administration Center</strong></p>
  <p>Ubuntu 한 대를 관리하면서 각 작업에 쓰인 Linux 명령과 결과를 배우는 웹 콘솔</p>
  <p>Ubuntu 22.04 Desktop · 한국어 / English · 기본 포트 <code>8000</code></p>
  <p><a href="#빠른-시작">빠른 시작</a> · <a href="#접속과-인증">접속과 인증</a> · <a href="#주요-기능">주요 기능</a> · <a href="#업데이트">업데이트</a></p>
</div>

![한국어 대시보드의 CPU·메모리·디스크·네트워크 실측 지표와 시간대별 그래프](docs/screenshots/dashboard.webp)

파일 탐색기에서 권한을 고르면 LAC가 실행할 `chmod` 명령을 먼저 보여 줍니다. 실행 후에는 명령 출력과 종료 코드, `stat` 검증 결과를 확인하고 감사 이력에서 다시 열 수 있습니다. 압축처럼 Python 라이브러리를 사용하는 작업은 실제 호출과 학습용 CLI 예시를 구분해 표시합니다.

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

## 주요 기능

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


![다크 모드 명령어 가이드에서 명령의 옵션과 예시를 찾아보는 화면](docs/screenshots/guide.webp)

## 오류 해결과 제한 사항

- **설치가 중단될 때** — 패키지 저장소와 PyPI에 접속 가능한지 확인한 뒤 같은 디렉터리에서 `./install.sh`를 다시 실행하세요. sudo 권한이 없고 가상환경 모듈이 빠졌다면 시스템 관리자에게 `python3-venv` 설치를 요청하세요.
- **서버가 열리지 않을 때** — 터미널의 첫 오류와 실제 접속 주소를 확인하세요. `ss -ltn`으로 포트를 확인할 수 있습니다. VM 밖에서는 SSH 터널을 사용하세요. 외부 인터페이스 바인딩은 실행 단계에서 차단합니다.
- **권한 필요 메시지** — 헬퍼 설치와 코어 버전을 확인하세요. 업데이트 후 버전이 다르면 위의 헬퍼 설치 단계를 다시 실행하세요. UFW, NetworkManager, systemd 등은 해당 OS 도구와 서비스가 사용 가능해야 합니다.
- **민감정보** — 비밀번호는 scrypt 해시로 저장하고 세션 쿠키는 HttpOnly·SameSite=Strict를 사용합니다. 감사 DB와 백업에는 계정명, 파일 경로 및 명령 출력이 포함될 수 있으므로 공유 전에 내용을 검토하세요.
- **검증 범위** — 지원·검증 대상은 Ubuntu 22.04 Desktop입니다. 패키지 설치·제거와 일부 방화벽 변경은 실제 재검증이 남아 있습니다. 기능별 검증 범위와 관찰값은 [현황](PROJECT_STATUS.md)과 [검증 기록](VERIFICATION.md)에 있습니다.

## 개발과 브랜드

테스트는 `./install.sh --with-tests`, `.venv/bin/python -m pytest -q tests`, `python3 scripts/check_i18n.py` 순서로 실행합니다. [아키텍처](ARCHITECTURE.md), [문제 해결](TROUBLESHOOTING.md), [개발 기록](DEV_LOG.md)에서 구현과 운영 세부 사항을 볼 수 있습니다.

초록색 고양이 Prompt(프롬프트)는 HackNyang Suite의 LAC 마스코트입니다. 로고는 [Suite의 브랜드 원본](https://github.com/hacknyang-back/docker-administration-center/blob/HEAD/assets/hacknyang-logo.jpg)에서 가져왔습니다. 스크린샷은 별도 데이터 디렉터리에서 실행한 LAC의 실제 화면 일부입니다.
