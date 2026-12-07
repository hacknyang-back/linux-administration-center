#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
[[ -x .venv/bin/python ]] || { echo '먼저 ./install.sh 를 실행하세요.' >&2; exit 1; }
case "${1:-serve}" in
  status) exec .venv/bin/python -m lac helper-status ;;
  serve|tui) exec .venv/bin/python -m lac "${@:-serve}" ;;
  --port|--host) exec .venv/bin/python -m lac serve "$@" ;;
  *) echo 'Usage: ./run.sh [serve [--port PORT] | tui | status]' >&2; exit 2 ;;
esac
