#!/usr/bin/env bash
# Security Assurance area 07 (root side): trace the INSTALLED root helper while it creates and deletes a test user
# whose password is a random marker; then report whether the marker appears in any execve argv/environment.
# Run as root:  sudo bash scripts/security/strace_helper.sh OUTDIR
# Touches only the account lac-test-sec (created, then deleted). Output files are handed back to $SUDO_USER.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
OUT=$(realpath "$1"); mkdir -p "$OUT"
H=/usr/local/libexec/lac/lac-helper
MARK="LACROOT$(head -c5 /dev/urandom | od -An -tx1 | tr -d ' \n')"
run() {   # $1 = label, $2 = JSON request
  printf '%s' "$2" | SUDO_USER="${SUDO_USER:-guru}" strace -f -qq -v -s 512 -e trace=execve,openat,unlink,unlinkat \
      -o "$OUT/helper-$1.strace" "$H" > "$OUT/helper-$1.json" 2>&1 || true
}
run create "{\"op\":\"run\",\"action\":\"user.create\",\"args\":{\"username\":\"lac-test-sec\",\"password\":\"$MARK-Pw1\",\"create_home\":false},\"confirm\":true}"
getent passwd lac-test-sec > "$OUT/getent-after-create.txt" || true
run delete '{"op":"run","action":"user.delete","args":{"username":"lac-test-sec","remove_home":false},"confirm":true,"confirm_text":"lac-test-sec"}'
getent passwd lac-test-sec > "$OUT/getent-after-delete.txt" || echo "gone" > "$OUT/getent-after-delete.txt"
{
  echo "execve by the helper (create):"; grep -o 'execve("[^"]*", \[[^]]*\]' "$OUT/helper-create.strace" | sed "s/$MARK[^\"]*/<SECRET>/g"
  echo; echo "marker in any execve line (argv or environment): $(grep -c "execve(.*$MARK" "$OUT/helper-create.strace" || true)"
  echo "marker in any opened file name: $(grep -c "openat(.*$MARK" "$OUT/helper-create.strace" || true)"
  echo "helper result (create): $(sed "s/$MARK[^\"]*/<SECRET>/g" "$OUT/helper-create.json" | head -c 300)"
  echo "getent after create: $(cut -d: -f1,3,7 "$OUT/getent-after-create.txt")"; echo "after delete: $(cat "$OUT/getent-after-delete.txt")"
} > "$OUT/helper-strace-summary.txt"
sed -i "s/$MARK[^\" ]*/<SECRET>/g" "$OUT"/helper-*.json
chown -R "${SUDO_USER:-guru}": "$OUT"
cat "$OUT/helper-strace-summary.txt"
