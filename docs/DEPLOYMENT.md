# 배포와 운영 구성 (Deployment)

## 구성 요소

```
관리 서버 (Manager, Ubuntu 22.04)                          관리 대상 서버 (Ubuntu 22.04, 여러 대)
┌──────────────────────────────────────────────┐          ┌────────────────────────────────┐
│ 브라우저 ─▶ 127.0.0.1:8000 (FastAPI, 일반 사용자) │── SSH ──▶│ sshd + LAC 접속 계정             │
│   └ Runner ─▶ Executor (일반 권한)              │ (조회·검증)│   └ 비밀번호 없는 sudo (변경)    │
│        └▶ sudo ─▶ root 헬퍼 (등록 작업만)        │─Ansible─▶│ LAC 설치 없음 (에이전트 없음)     │
│ 데이터 ~/.local/share/lac  설정 ~/.config/lac   │ (변경)    └────────────────────────────────┘
└──────────────────────────────────────────────┘
```

| 구분 | 위치 | 소유·권한 | 비고 |
|---|---|---|---|
| 프로그램 | `~/lac/lac-X.Y.Z/` (Git 이면 클론 폴더) | LAC 사용자 | 버전마다 새 폴더, 이전 폴더는 롤백용 |
| 가상환경 | `.venv`, `.venv-ansible` (프로그램 폴더 안) | LAC 사용자 | 업데이트 때 새로 만들어짐 |
| 데이터 | `~/.local/share/lac/` (`LAC_DATA_DIR`) | 700 | `lac.db`(관리자 해시·세션·감사·서버), `ssh/`(LAC 키·known_hosts), `ansible/`(생성 인벤토리), `state/`, `backups/`, `deploy.json` |
| 설정 | `~/.config/lac/config.json` (`LAC_CONFIG`) | 700 | `port`, `allowed_hosts`(Tailscale 이름) 등 |
| 서비스 | `~/.config/systemd/user/lac.service` | LAC 사용자 | `./run.sh start` 가 생성. 로그는 사용자 저널 |
| root 헬퍼 | `/usr/local/libexec/lac/lac-helper`, `/usr/local/lib/lac/`, `/etc/sudoers.d/lac-helper`, `/etc/lac/helper.json` | root | `setup-privileged.sh` 로만 설치·갱신 |

웹 서버는 **항상 127.0.0.1** 에만 바인딩합니다(다른 주소는 실행 단계에서 거부). 다른 장치에서의 접속은 SSH 포트 전달이나 선택형 Tailscale Serve(HTTPS, tailnet 내부)로 합니다. 인터넷 공개(Tailscale Funnel, 포트 개방, 공개 리버스 프록시)는 지원 구성이 아닙니다.

## 서비스 운영

| 명령 | 동작 |
|---|---|
| `./run.sh start` | 사용자 유닛을 이 폴더로 만들거나 갱신하고 시작, 40초 안에 웹 응답 확인 |
| `./run.sh stop` / `restart` | 중지 / 재시작 |
| `./run.sh status` | 버전, 유닛 상태와 연결된 폴더, 웹 응답과 관리자 설정 여부, DB 무결성과 개수, 서버별 마지막 연결 테스트, root 헬퍼 일치 |
| `./run.sh logs [-f]` | `journalctl --user -u lac` |
| `./run.sh service remove` | 유닛 비활성화·삭제 (데이터 유지) |
| `loginctl enable-linger $USER` | 로그아웃 후에도 유지, 부팅 시 자동 시작 (사용자 서비스 관리자 상시 실행) |

유닛은 비정상 종료 시 5초 후 재시작(`Restart=on-failure`)하고, 중지는 SIGINT 로 정상 종료합니다. `LAC_DATA_DIR`, `LAC_CONFIG`, `LAC_PORT` 를 설정한 상태로 `./run.sh start`(또는 `service install`)를 실행하면 그 값이 유닛에 기록됩니다. 한 계정에서 LAC 를 둘 이상 실행하려면 `LAC_UNIT=다른이름` 으로 유닛 이름을 나눕니다.

포그라운드 실행(`./run.sh`)과 서비스 실행을 동시에 하면 포트 충돌로 두 번째가 시작되지 않습니다. 하나만 사용하세요.

## 권한 경계

- LAC 프로세스: 일반 사용자. root 로 실행하면 거부.
- 관리 서버의 root 작업: 등록된 작업만 root 소유 헬퍼가 인수·보호 규칙을 다시 검사한 뒤 실행. 헬퍼 코어 버전이 앱과 다르면 거부(업데이트 후 재설치 필요).
- 관리 대상 서버: 그 서버 계정의 sudo(`--become`). 관리 서버의 헬퍼 권한이 원격에 적용되지 않습니다.
- 사용자 유닛과 업데이트·롤백은 root 가 필요 없고 sudo 규칙을 추가하지 않습니다.

## 백업 권장

- 수업·운영 전후: `./run.sh backup` (실행 중에도 일관된 SQLite 사본). 백업에는 LAC SSH 개인키와 감사 기록(계정명·경로·명령 출력)이 포함되므로 본인만 읽을 수 있는 곳에 보관하세요.
- 업데이트는 자동으로 백업을 만듭니다(`backups/<시각>-v<이전버전>-pre-<새버전>`).
- 오래된 백업과 이전 버전 폴더는 자동으로 지우지 않습니다. 필요 없어지면 직접 삭제하세요.

## 컨테이너 배포

Docker 이미지·Compose 배포(Phase 6)는 아직 제공하지 않습니다. 컨테이너 안의 LAC 는 호스트가 아니라 컨테이너 자신을 "로컬"로 보게 되므로, 그 구성에서는 원격(SSH/Ansible) 관리만 의미가 있습니다 — [REQUIREMENTS_PHASE4_6.md](REQUIREMENTS_PHASE4_6.md) §6.
