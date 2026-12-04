#!/usr/bin/env bash
# Build the DEV package: a reproducible tarball (fixed mtime/owner/order) plus
# a SHA256SUMS manifest. Contents: mesflow_standby/, web/, packaging/, docs/.
# Usage: build-package.sh [OUT_DIR]   (SOURCE_DATE_EPOCH defaults to HEAD time)
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$HERE/dist}
VERSION=$(python3 -c "import sys;sys.path.insert(0,'$HERE');import mesflow_standby;print(mesflow_standby.__version__)")
REV=$(git -C "$HERE" rev-parse --short=10 HEAD 2>/dev/null || echo nogit)
EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$HERE" log -1 --format=%ct 2>/dev/null || echo 0)}
NAME=mesflow-standby-$VERSION-$REV
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/$NAME" "$OUT"
cp -r "$HERE/mesflow_standby" "$HERE/web" "$HERE/packaging" "$STAGE/$NAME/"
mkdir -p "$STAGE/$NAME/docs"; cp "$HERE/docs/"*.md "$STAGE/$NAME/docs/"
find "$STAGE" -name __pycache__ -prune -exec rm -rf {} +
printf '%s\n' "$VERSION" "$REV" > "$STAGE/$NAME/BUILD_INFO"
(cd "$STAGE/$NAME" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
tar --sort=name --mtime="@$EPOCH" --owner=0 --group=0 --numeric-owner --mode='u+rwX,go+rX,go-w' \
    -C "$STAGE" -cf - "$NAME" | gzip -n -9 > "$OUT/$NAME.tar.gz"
(cd "$OUT" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
echo "PACKAGE=$OUT/$NAME.tar.gz"; cat "$OUT/$NAME.tar.gz.sha256"
