#!/usr/bin/env bash
# Security Assurance area 05: ClamAV over the LAC release content (git archive of HEAD) and the working tree.
# Usage: scripts/security/run_clamav.sh OUTDIR      (needs: sudo apt install clamav; signatures via freshclam)
set -euo pipefail
OUT=$(realpath "$1"); mkdir -p "$OUT"; cd "$(dirname "$0")/../.."
W=$(mktemp -d /tmp/lac-test-clamav-XXXX); trap 'rm -rf "$W"' EXIT
git archive --format=tar HEAD | tar -x -C "$W"                         # exactly what a release would ship
{ clamscan --version; sigtool --info /var/lib/clamav/daily.cvd 2>/dev/null || sigtool --info /var/lib/clamav/daily.cld; } > "$OUT/clamav-version.txt" 2>&1 || true
clamscan -r -i --no-summary=no "$W" > "$OUT/clamav-release.txt" 2>&1 || true
clamscan -r -i --exclude-dir='^\./\.git$' --exclude-dir='/\.venv' --exclude-dir='/node_modules' . > "$OUT/clamav-worktree.txt" 2>&1 || true
clamscan -r -i .venv .venv-ansible > "$OUT/clamav-venvs.txt" 2>&1 || true
# engine self-test with the harmless EICAR string, in a throwaway dir only (never in the repo)
printf '%s' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' > "$W/eicar.com"
clamscan --no-summary "$W/eicar.com" > "$OUT/clamav-eicar-selftest.txt" 2>&1 || true
tail -n 12 "$OUT"/clamav-*.txt
