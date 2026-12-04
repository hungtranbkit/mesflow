#!/usr/bin/env sh
# Local Standby node suite (QA #82 I9): journal, durability, rules, sync, HTTP guards.
# Runs with its own rootdir (its conftest.py would clash with tests/conftest.py).
# Required gate: fails on any failure, on zero tests, and on ANY skip/xfail (no silent skips).
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$ROOT/test-results"
OUT="$ROOT/test-results/standby-node.log"
set +e
TMPD="$ROOT/test-results/standby-node-tmp"
rm -rf "$TMPD"
python3 -m pytest -q -rsxX -c /dev/null --rootdir "$ROOT/standby" -p no:cacheprovider --basetemp "$TMPD" \
  --junitxml="$ROOT/test-results/standby-node.xml" "$ROOT/standby/tests" > "$OUT" 2>&1
rc=$?
set -e
cat "$OUT"
[ "$rc" -eq 0 ] || { echo "[standby-node] FAILED (rc=$rc)"; exit "$rc"; }
summary=$(grep -E '^[0-9]+ (passed|failed|skipped|error).* in [0-9.]+s' "$OUT" | tail -n 1)
echo "$summary" | grep -Eq '[1-9][0-9]* passed' || { echo "[standby-node] no tests ran"; exit 1; }
if echo "$summary" | grep -Eq 'skipped|xfailed|xpassed|deselected'; then
  echo "[standby-node] skips/xfails are not allowed in this gate: $summary"; exit 1
fi
rm -rf "$TMPD"
echo "[standby-node] OK: $summary"
