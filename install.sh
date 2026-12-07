#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID != 0 ]] || { echo '일반 사용자로 ./install.sh 를 실행하세요.' >&2; exit 1; }
case "${1:-}" in ''|--with-tests) ;; *) echo 'Usage: ./install.sh [--with-tests]' >&2; exit 2;; esac
if ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
  echo 'Ubuntu의 Python 가상환경 패키지를 설치합니다.'
  sudo apt-get update && sudo apt-get install -y python3-venv
fi
python3 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
if [[ ${1:-} == --with-tests ]]; then
  .venv/bin/python -m pip install -r requirements-dev.txt
  .venv/bin/playwright install chromium
fi
echo '설치 완료. ./run.sh 실행 후 터미널에 표시된 주소에서 관리자 계정을 만드세요.'
echo '시스템 변경에 필요한 선택적 권한 설정: sudo bash scripts/setup-privileged.sh'
