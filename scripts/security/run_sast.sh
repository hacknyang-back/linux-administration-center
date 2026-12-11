#!/usr/bin/env bash
# Security Assurance areas 01-03 + 09 fuzz: Bandit, Semgrep (registry packs + LAC rules), Gitleaks, pip-audit, validator fuzzer.
# Usage: scripts/security/run_sast.sh OUTDIR TAG      (tools: .venv-sec, ~/.local/share/lac-security/bin/gitleaks)
set -uo pipefail
OUT=$(realpath "$1"); TAG=${2:-run}; mkdir -p "$OUT"; cd "$(dirname "$0")/../.."
GL=${GITLEAKS:-$HOME/.local/share/lac-security/bin/gitleaks}
.venv-sec/bin/bandit --version | head -1 > "$OUT/versions-$TAG.txt"
.venv-sec/bin/semgrep --version >> "$OUT/versions-$TAG.txt"; .venv-sec/bin/pip-audit --version >> "$OUT/versions-$TAG.txt"
"$GL" version >> "$OUT/versions-$TAG.txt"; git rev-parse HEAD >> "$OUT/versions-$TAG.txt"
.venv-sec/bin/bandit -r lac scripts -f json -o "$OUT/bandit-$TAG.json" -q
SG=(.venv-sec/bin/semgrep scan --metrics=off --disable-version-check --json --exclude docs --exclude lac/static/vendor)
"${SG[@]}" --config p/python --config p/security-audit --config p/javascript --config p/owasp-top-ten \
  -o "$OUT/semgrep-$TAG.json" lac scripts install.sh run.sh 2> "$OUT/semgrep-$TAG.stderr"
"${SG[@]}" --config scripts/security/semgrep-lac.yml -o "$OUT/semgrep-lac-$TAG.json" lac scripts 2>> "$OUT/semgrep-$TAG.stderr"
"$GL" git . --no-banner -f json -r "$OUT/gitleaks-git-$TAG.json" > /dev/null 2>&1
"$GL" dir . --no-banner -f json -r "$OUT/gitleaks-dir-$TAG.json" > /dev/null 2>&1
for v in venv venv-ansible; do
  .venv-sec/bin/pip-audit --path "$(ls -d .$v/lib/python3*/site-packages)" -f json -o "$OUT/pip-audit-$v-$TAG.json" --progress-spinner off > /dev/null 2>&1
done
.venv/bin/python scripts/security/fuzz_validators.py --json "$OUT/fuzz-validators-$TAG.json" > "$OUT/fuzz-validators-$TAG.txt" 2>&1
python3 - "$OUT" "$TAG" <<'PY'
import json, sys, collections
o, t = sys.argv[1], sys.argv[2]; j = lambda n: json.load(open(f"{o}/{n}-{t}.json"))
b = j("bandit")["results"]; print("bandit", len(b), dict(collections.Counter(r["issue_severity"] for r in b)))
for n in ("semgrep", "semgrep-lac"):
    d = j(n); print(n, "findings", len(d["results"]), "errors", len(d["errors"]), "files", len(d["paths"]["scanned"]))
for n in ("gitleaks-git", "gitleaks-dir"): print(n, len(j(n)), sorted({f["RuleID"] + ":" + f["File"] for f in j(n)}))
for v in ("venv", "venv-ansible"):
    d = j(f"pip-audit-{v}"); print(f"pip-audit {v}:", len(d["dependencies"]), "pkgs", [(x["name"], x["version"], [v_["id"] for v_ in x["vulns"]]) for x in d["dependencies"] if x.get("vulns")])
PY
