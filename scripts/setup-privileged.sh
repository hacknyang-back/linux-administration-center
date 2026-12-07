#!/bin/bash
# LAC — one-time privileged setup. Run as:  sudo bash scripts/setup-privileged.sh
#
# What it does (nothing else):
#   1. apt-get install: git p7zip-full cryptsetup python3-venv file   (tools LAC drives)
#   2. installs the privileged helper as ROOT-OWNED files outside the project:
#        /usr/local/libexec/lac/lac-helper       helper entry point
#        /usr/local/lib/lac/lac/core/...         root-owned copy of the action registry
#        /etc/lac/helper.json                    {"app_user": "<account running LAC>"}
#   3. /etc/sudoers.d/lac-helper:  <app_user> ALL=(root) NOPASSWD: /usr/local/libexec/lac/lac-helper ""
#      (only the helper, no arguments; NOT NOPASSWD:ALL)
#   4. a harmless test unit  lac-test-sleep.service  (runs /bin/sleep as nobody, disabled) for service tests
set -euo pipefail

if [[ $EUID -ne 0 ]]; then echo "run with sudo" >&2; exit 1; fi
PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_USER="${LAC_APP_USER:-${SUDO_USER:-}}"
if [[ -z "$APP_USER" || "$APP_USER" == "root" ]]; then echo "set LAC_APP_USER (the non-root account that runs LAC)" >&2; exit 1; fi
[[ $# == 0 ]] || { echo "Usage: sudo bash scripts/setup-privileged.sh" >&2; exit 2; }
id -- "$APP_USER" >/dev/null

echo "== [1/5] packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git p7zip-full cryptsetup python3-venv file >/dev/null
echo "   installed: git p7zip-full cryptsetup python3-venv file"

echo "== [2/5] helper (root-owned copy)"
install_helper() {
  local src="$1"
  rm -rf /usr/local/lib/lac.new
  install -d -o root -g root -m 0755 /usr/local/lib/lac.new/lac
  install -o root -g root -m 0644 "$src/lac/__init__.py" /usr/local/lib/lac.new/lac/__init__.py
  (cd "$src" && find lac/core -name '*.py' -not -path '*__pycache__*' -print0) | while IFS= read -r -d '' f; do
    install -D -o root -g root -m 0644 "$src/$f" "/usr/local/lib/lac.new/$f"
  done
  /usr/bin/python3 -I -m compileall -q /usr/local/lib/lac.new >/dev/null
  rm -rf /usr/local/lib/lac && mv /usr/local/lib/lac.new /usr/local/lib/lac
  install -d -o root -g root -m 0755 /usr/local/libexec/lac
  install -o root -g root -m 0755 "$src/lac/helper/lac_helper.py" /usr/local/libexec/lac/lac-helper
}
install_helper "$PROJECT"
install -d -o root -g root -m 0755 /etc/lac
printf '{"app_user": "%s"}\n' "$APP_USER" > /etc/lac/helper.json
chown root:root /etc/lac/helper.json; chmod 0644 /etc/lac/helper.json
echo "   /usr/local/libexec/lac/lac-helper  (app user: $APP_USER)"

echo "== [3/5] sudoers rule (helper only)"
TMP=$(mktemp)
echo "$APP_USER ALL=(root) NOPASSWD: /usr/local/libexec/lac/lac-helper \"\"" > "$TMP"
visudo -cf "$TMP" >/dev/null
install -o root -g root -m 0440 "$TMP" /etc/sudoers.d/lac-helper; rm -f "$TMP"
echo "   /etc/sudoers.d/lac-helper"

echo "== [4/5] test unit lac-test-sleep.service"
cat > /etc/systemd/system/lac-test-sleep.service <<'UNIT'
[Unit]
Description=LAC test service (harmless: sleeps as nobody)

[Service]
User=nobody
ExecStart=/bin/sleep infinity

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload

echo
echo "Check:  echo '{\"op\":\"ping\"}' | sudo -n /usr/local/libexec/lac/lac-helper"
echo '{"op":"ping"}' | sudo -u "$APP_USER" sudo -n /usr/local/libexec/lac/lac-helper; echo
echo "Done."
