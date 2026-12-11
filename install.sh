#!/bin/bash
# HackNyang LAC installer — run as the normal user who will run LAC (not root).
# User-level steps only. The one root step (privileged helper) is printed at the end and run by you.
set -euo pipefail
cd -- "$(dirname -- "$0")"
trap 'echo "설치 실패 (line $LINENO). 위 메시지를 확인하세요. 기존 데이터(~/.local/share/lac)와 설정은 건드리지 않았습니다." >&2' ERR
usage() { echo 'Usage: ./install.sh [--with-ansible] [--service] [--with-tests] [--unsupported-os]' >&2; exit 2; }
ANSIBLE= SERVICE= TESTS= ANYOS=
for a in "$@"; do case "$a" in
  --with-ansible) ANSIBLE=1;; --service) SERVICE=1;; --with-tests) TESTS=1;; --unsupported-os) ANYOS=1;; *) usage;; esac; done
[[ $EUID != 0 ]] || { echo '일반 사용자로 ./install.sh 를 실행하세요 (root 금지).' >&2; exit 1; }

echo "== [1/6] 운영체제 확인"
. /etc/os-release
ARCH=$(uname -m)
echo "   $PRETTY_NAME, $ARCH"
if [[ "$ID" != ubuntu || "$VERSION_ID" != 22.04 || "$ARCH" != x86_64 ]] && [[ -z $ANYOS ]]; then
  echo "공식 지원 환경은 Ubuntu 22.04 LTS (x86_64) 입니다. 검증되지 않은 환경에서 계속하려면 --unsupported-os 를 붙이세요." >&2
  exit 1
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo 'Python 3.10 이상이 필요합니다.' >&2; exit 1; }

echo "== [2/6] 시스템 패키지 (없는 것만 sudo apt 로 설치)"
need=()
python3 -c 'import ensurepip, venv' 2>/dev/null || need+=(python3-venv)
command -v ssh >/dev/null || need+=(openssh-client)
if ((${#need[@]})); then
  echo "   설치: ${need[*]}"
  sudo apt-get update -qq && sudo apt-get install -y -qq "${need[@]}"
else
  echo "   필요한 패키지가 이미 있습니다."
fi

echo "== [3/6] Python 가상환경 (.venv)"
python3 -m venv .venv
# the pip/setuptools bundled with Ubuntu 22.04 have known CVEs (pip-audit): upgrade the venv's own copies
.venv/bin/python -m pip install --disable-pip-version-check -q --upgrade pip setuptools
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
if [[ -n $TESTS ]]; then
  .venv/bin/python -m pip install -q -r requirements-dev.txt
  .venv/bin/playwright install chromium
fi
if [[ -n $ANSIBLE ]]; then
  # 원격 서버 관리: ansible-core 는 LAC 와 분리된 가상환경 (2.17 = Python 3.10 컨트롤러 지원 마지막 계열)
  python3 -m venv .venv-ansible
  .venv-ansible/bin/python -m pip install --disable-pip-version-check -q --upgrade pip setuptools
  .venv-ansible/bin/python -m pip install --disable-pip-version-check -q 'ansible-core>=2.17,<2.18'
fi

echo "== [4/6] 데이터·설정 디렉터리 (기존 내용 유지, 본인만 접근)"
DATA=${LAC_DATA_DIR:-$HOME/.local/share/lac}
CONF=$(dirname -- "${LAC_CONFIG:-$HOME/.config/lac/config.json}")
mkdir -p -- "$DATA" "$CONF" && chmod 700 -- "$DATA" "$CONF"
echo "   데이터 $DATA  설정 $CONF"

echo "== [5/6] 설치 확인"
.venv/bin/python -c 'import lac.web.app, lac.tui.app' && echo "   LAC $(./run.sh version)"
[[ -z $ANSIBLE ]] || .venv-ansible/bin/ansible --version | head -1 | sed 's/^/   /'

echo "== [6/6] 실행"
if [[ -n $SERVICE ]]; then
  ./run.sh start
else
  echo "   포그라운드 실행: ./run.sh   ·  백그라운드(systemd 사용자 유닛): ./run.sh start"
fi
cat <<MSG

설치 완료.
 - 브라우저에서 http://127.0.0.1:$(.venv/bin/python -c "from lac.config import load_settings; print(load_settings().port)") 를 열고 최초 관리자 계정을 만드세요 (또는 ./run.sh set-admin admin).
 - 시스템 변경(사용자·서비스·디스크 등)에 필요한 root 헬퍼는 root 단계라 직접 실행하세요:
       sudo bash scripts/setup-privileged.sh      # 확인: ./run.sh status
 - 원격 서버 관리는 --with-ansible 로 설치한 뒤 '서버' 화면에서 등록합니다 (docs/INSTALLATION.md).
MSG
