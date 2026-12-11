#!/bin/bash
# Build the GitHub Release assets from a tag: lac-X.Y.Z.tar.gz + SHA256SUMS.  Usage: scripts/build_release.sh X.Y.Z OUTDIR [REF]
set -euo pipefail
V=${1:?version X.Y.Z}; OUT=${2:?output dir}; REF=${3:-v$V}
[[ $V =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad version $V" >&2; exit 2; }
[[ "$(git show "$REF:VERSION")" == "$V" ]] || { echo "VERSION in $REF is not $V" >&2; exit 1; }
mkdir -p "$OUT"
git archive --format=tar.gz --prefix="lac-$V/" -o "$OUT/lac-$V.tar.gz" "$REF"
(cd "$OUT" && sha256sum "lac-$V.tar.gz" > SHA256SUMS && cat SHA256SUMS)
