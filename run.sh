#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
[[ -x .venv/bin/python ]] || { echo '먼저 ./install.sh 를 실행하세요.' >&2; exit 1; }
case "${1:-serve}" in
  serve|tui) exec .venv/bin/python -m lac "${@:-serve}" ;;
  --port|--host) exec .venv/bin/python -m lac serve "$@" ;;
  set-admin) shift; exec .venv/bin/python -m lac set-admin "${1:-admin}" ;;
  start|stop|restart|status|logs|version|service|backup|restore|update|rollback)
    exec .venv/bin/python scripts/lacctl.py "$@" ;;
  *) cat >&2 <<'USAGE'
Usage: ./run.sh [command]
  serve [--port N]     run in the foreground (default; Ctrl+C stops)
  start | stop | restart   run in the background as the systemd user unit "lac"
  status               version, service, web, database, servers, root helper
  logs [-f] [-n N]     service log (journalctl --user -u lac)
  version              installed version
  set-admin [NAME]     create / reset the LAC admin account
  backup | restore DIR     copy / restore the database, SSH keys and config
  update [X.Y.Z] [--from DIR]  install a published release side by side and switch to it
  rollback [--restore-db]      switch back to the previous install
  tui                  terminal UI
USAGE
     exit 2 ;;
esac
