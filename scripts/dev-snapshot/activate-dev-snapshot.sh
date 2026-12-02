#!/usr/bin/env bash
# Point the DEV app at a freshly restored snapshot database, but only after
# the read-only activation gate passes (mesflow#64).
#
# Usage:
#   scripts/dev-snapshot/activate-dev-snapshot.sh <pg-container> <new-db> <db-user> <mesflow-app-image> <compose-file>
#
# Environment (all required): PGPASSWORD, MESFLOW_INSTANCE_SECRET (the DEV
# install secret), SOURCE_INSTANCE_ID (printed by sanitize-and-verify.sh; it
# proves the new database is not the source's identity).
#
# It edits only the DATABASE_URL / WORKSHOP_DATABASE_URL database name in the
# compose file, after a timestamped backup. It never restarts anything and
# never writes to a database: it prints the restart command for the operator.
# Exit codes: 0 READY; 2 activation gate FAIL; 3 refused; other = error.
set -euo pipefail

if [[ $# -ne 5 ]]; then sed -n '2,6p' "$0" >&2; exit 64; fi
container=$1 new_db=$2 user=$3 image=$4 compose=$5
here=$(cd "$(dirname "$0")" && pwd)

refuse() { echo "REFUSED: $*" >&2; exit 3; }

[[ -n "${PGPASSWORD:-}" ]] || refuse "PGPASSWORD is not set"
[[ -n "${MESFLOW_INSTANCE_SECRET:-}" ]] || refuse "MESFLOW_INSTANCE_SECRET (DEV install secret) is not set"
[[ -n "${SOURCE_INSTANCE_ID:-}" ]] || refuse "SOURCE_INSTANCE_ID is required to prove isolation from the source"
[[ "$new_db" =~ ^mesflow_snapshot_dev_[0-9]{8}(_[a-z0-9]+)?$ ]] \
  || refuse "'$new_db' is not a DEV snapshot database name (mesflow_snapshot_dev_YYYYMMDD[_tag])"
[[ -f "$compose" ]] || refuse "compose file '$compose' not found"

url_re='^\s*(WORKSHOP_)?DATABASE_URL:\s*postgres(ql)?://[^/]+/'
current=$(grep -E "${url_re}" "$compose" | sed -E 's#.*/([^/?" ]+).*#\1#' | sort -u)
[[ $(printf '%s\n' "$current" | grep -c .) -eq 1 ]] \
  || refuse "expected DATABASE_URL and WORKSHOP_DATABASE_URL to name one database, got: $(echo $current)"
[[ "$current" != "$new_db" ]] || refuse "'$new_db' is already the active database; restore into a NEW database"

echo "ACTIVATION_GATE=RUNNING db=$new_db (current=$current)"
set +e
"$here/sanitize-and-verify.sh" --verify-only "$container" "$new_db" "$user" "$image"
rc=$?
set -e
if [[ $rc -ne 0 ]]; then
  echo "ACTIVATION=BLOCKED gate exit $rc; $compose left unchanged" >&2
  exit "$rc"
fi

backup="$compose.bak-$(date -u +%Y%m%dT%H%M%SZ)"
cp -p "$compose" "$backup"
sed -E -i "\#${url_re}# s#/${current}([?\" ]|\$)#/${new_db}\\1#" "$compose"
after=$(grep -E "${url_re}" "$compose" | sed -E 's#.*/([^/?" ]+).*#\1#' | sort -u)
if [[ "$after" != "$new_db" ]]; then
  cp -p "$backup" "$compose"
  echo "ACTIVATION=ERROR rewrite did not take; restored $compose from $backup" >&2
  exit 1
fi
echo "ACTIVATION=READY $compose now names $new_db (backup: $backup)"
echo "Restart DEV when it is safe (not during an ESP soak): docker compose -f $compose -p mesflow-dev up -d app"
