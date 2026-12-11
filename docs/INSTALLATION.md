# 설치 (Installation)

대상: LAC 를 **관리 서버(Manager)** 한 대에 새로 설치하는 사람. 관리 대상 서버에는 LAC 를 설치하지 않습니다(아래 5절).

## 1. 요구 사항

| 항목 | 조건 |
|---|---|
| 운영체제 | **Ubuntu 22.04 LTS, x86_64** (공식 지원·검증). Desktop/Server 모두 가능. 그 외는 설치 스크립트가 중단하며 `--unsupported-os` 로만 진행(미검증) |
| 계정 | sudo 가 가능한 **일반 사용자**. LAC 는 이 계정으로 실행되며 root 로 실행하면 거부합니다 |
| Python | 3.10 (Ubuntu 22.04 기본). 가상환경 모듈 `python3-venv` 가 없으면 설치 스크립트가 sudo apt 로 설치 |
| 네트워크 | 설치 중 Ubuntu 저장소와 PyPI 접속(HTTPS). 원격 관리 시 관리 대상 서버의 SSH 포트 |
| 디스크 | 400 MB 이하 (가상환경 2개, 업데이트 시 이전 버전 폴더가 하나 더 남음) |
| 브라우저 | 최신 Chrome/Edge/Firefox. 기본 주소 `http://127.0.0.1:8000` (외부 인터페이스에 열지 않음) |

## 2. 릴리스 받기와 무결성 확인

```bash
mkdir -p ~/lac && cd ~/lac
V=1.0.1
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/lac-$V.tar.gz
wget https://github.com/hacknyang-back/linux-administration-center/releases/download/v$V/SHA256SUMS
sha256sum -c SHA256SUMS          # "lac-1.0.1.tar.gz: OK" 가 아니면 설치하지 마세요
tar xzf lac-$V.tar.gz && cd lac-$V
```

- `SHA256SUMS` 는 같은 릴리스 페이지에서 받으므로 **전송 중 손상·변조 여부**만 확인합니다. 배포자 신원을 증명하는 서명은 아직 제공하지 않습니다.
- Git 사용 시: `git clone https://github.com/hacknyang-back/linux-administration-center.git && cd linux-administration-center && git checkout v1.0.1`.
- 원격 스크립트를 내려받아 바로 실행하는 `curl | bash` 설치는 제공하지 않습니다.

## 3. 설치 스크립트 (일반 사용자)

```bash
./install.sh --with-ansible --service
```

| 옵션 | 의미 |
|---|---|
| (없음) | 로컬 관리만: `.venv` 가상환경과 Python 의존성 |
| `--with-ansible` | 원격 서버 관리용 ansible-core 2.17 을 별도 가상환경 `.venv-ansible` 에 설치 |
| `--service` | systemd **사용자** 유닛 `lac` 를 만들고 백그라운드로 시작 (root 불필요) |
| `--with-tests` | 개발용 테스트 도구와 Playwright Chromium |
| `--unsupported-os` | Ubuntu 22.04 x86_64 가 아닌 환경에서 강제로 진행 (미검증) |

스크립트가 하는 일: ① OS·아키텍처·Python 확인 ② 없는 패키지(`python3-venv`, `openssh-client`)만 sudo apt 설치 ③ 가상환경과 의존성 ④ 데이터 `~/.local/share/lac`·설정 `~/.config/lac` 생성(권한 700, **기존 내용 유지**) ⑤ 모듈 로드 확인과 버전 출력 ⑥ (`--service` 시) 시작.
실패하면 실패한 줄을 알려 주고 멈추며, 데이터·설정 디렉터리의 기존 내용은 건드리지 않습니다. 원인을 해결한 뒤 같은 명령을 다시 실행하면 됩니다.

## 4. 최초 관리자와 root 헬퍼

1. **관리자 계정** — 브라우저에서 `http://127.0.0.1:8000` 을 열면 최초 설정 화면이 나옵니다(기본 비밀번호 없음). 같은 머신의 다른 사용자가 먼저 만들 수 없도록 설치 직후 만드세요. 셸에서는 `./run.sh set-admin admin`.
2. **root 헬퍼(선택, 시스템 변경 기능)** — 사용자·서비스·디스크·네트워크 변경에 필요합니다. 이 단계만 root 로 실행합니다.
   ```bash
   sudo bash scripts/setup-privileged.sh
   ./run.sh status        # 마지막 줄: 'installed': True, 'current': True
   ```
   관리 도구 패키지(git, p7zip-full, cryptsetup, file), root 소유 헬퍼와 코어 사본(`/usr/local/libexec/lac`, `/usr/local/lib/lac`), 이 계정 전용 sudo 규칙(`/etc/sudoers.d/lac-helper`, 헬퍼 하나만 허용), 테스트용 유닛을 설치합니다. 이 계정은 시스템 변경 권한을 갖게 되므로 신뢰하는 관리자 계정에만 설치하세요.
3. **다른 PC 에서 접속** — 관리 서버에 SSH 포트 전달: `ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 USER@MANAGER`. 스마트폰은 선택형 Tailscale Serve: [PHASE5_TAILSCALE.md](PHASE5_TAILSCALE.md).

## 5. 관리 대상 서버 연결 (LAC 설치 불필요)

관리 대상 서버(Ubuntu 22.04)에 필요한 것: SSH 서버, LAC 가 접속할 계정, 그 계정의 **비밀번호 없는 sudo**(변경 작업용, 조회만 할 때는 불필요).

1. LAC **서버** 화면 → **서버 추가** (이름, 주소, 포트, 계정, 역할).
2. 화면의 LAC SSH 공개키를 대상 계정에 등록: 화면에 표시된 `ssh-copy-id -i … -p PORT USER@HOST` 를 관리 서버에서 실행(대상 계정 비밀번호를 한 번 묻습니다).
3. **호스트 키** 를 스캔하고, 대상 서버 콘솔에서 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` 로 본 지문과 같을 때만 신뢰합니다. 지문을 비교하지 않는 자동 신뢰는 없습니다.
4. **연결 테스트** — SSH 인증, sudo 여부, Ansible ping, 실제 OS/CPU/메모리/디스크를 확인합니다.
5. 사이드바 서버 카드에서 대상을 바꾸면 모든 화면이 그 서버를 조회·관리합니다.

대상 서버의 sudo 정책은 그 서버의 것이며 관리 서버의 root 헬퍼와 무관합니다. 서버를 재설치해 호스트 키가 바뀌면 연결이 차단되므로 서버 화면에서 지문을 다시 비교해 신뢰하세요.

## 6. 설치 확인

```bash
./run.sh status
```
`version`, `service … active`, `web … answering (admin set: True)`, `database … integrity=ok`, 등록 서버별 마지막 테스트, root 헬퍼 일치 여부가 나오면 정상입니다.

## 7. 제거

```bash
./run.sh service remove                 # 사용자 유닛 제거
rm -rf ~/lac/lac-1.0.1                  # 프로그램 폴더 (데이터는 남음)
# 데이터까지 지우려면(되돌릴 수 없음): ~/.local/share/lac  ~/.config/lac
# root 헬퍼 제거(root): /etc/sudoers.d/lac-helper  /usr/local/libexec/lac  /usr/local/lib/lac  /etc/lac
```

## 검증 상태 (v1.0.1)

- 이 문서의 3~6절 명령은 개발 VM(Ubuntu 22.04)의 격리 데이터 디렉터리·별도 포트에서 실행해 확인했습니다.
- **깨끗한 Ubuntu 22.04 VM 에서의 전체 설치**와 **GitHub Release 에서 내려받는 2절**은 릴리스 게시와 새 VM 이 준비된 뒤 검증합니다. 결과는 [VERIFICATION.md](../VERIFICATION.md) 의 "Clean install" 절에 기록합니다.
