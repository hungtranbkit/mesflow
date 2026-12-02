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
# GNU sed/grep (Linux) only. It edits only the DATABASE_URL / WORKSHOP_DATABASE_URL database name in the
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

# Anchored on the URL authority, so a slash in a query string (sslrootcert=/x)
# can never be mistaken for the database name.
pre="^(\s*(WORKSHOP_)?DATABASE_URL:\s*[\"']?postgres(ql)?://[^/\"' ]+/)"
url_lines() {  # "<DATABASE_URL count> <WORKSHOP_DATABASE_URL count>"
  local main ws
  main=$(grep -E "${pre}" "$1" | grep -cvE '^\s*WORKSHOP_' || true)
  ws=$(grep -E "${pre}" "$1" | grep -cE '^\s*WORKSHOP_' || true)
  echo "$main $ws"
}
db_of() { sed -nE "s#${pre}([^/?\"' ]+).*#\4#p" "$1" | sort -u; }

if grep -qE "^\s*-\s*(WORKSHOP_)?DATABASE_URL=" "$compose"; then
  refuse "list-form '- DATABASE_URL=' environment is not supported; use the mapping form"
fi
[[ $(url_lines "$compose") == "1 1" ]] \
  || refuse "expected exactly one DATABASE_URL and one WORKSHOP_DATABASE_URL (postgresql://) in $compose"
current=$(db_of "$compose" || true)
[[ -n "$current" && $(printf '%s\n' "$current" | grep -c .) -eq 1 ]] \
  || refuse "DATABASE_URL and WORKSHOP_DATABASE_URL must name the same database, got: $(echo $current)"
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

# The backup holds the DB password like the compose file: keep it private.
backup="$compose.bak-$(date -u +%Y%m%dT%H%M%SZ)"
(umask 077; cp "$compose" "$backup")
sed -E -i "s#${pre}${current}([?\"' ]|\$)#\1${new_db}\4#" "$compose"
after=$(db_of "$compose" || true)
if [[ "$after" != "$new_db" || $(url_lines "$compose") != "1 1" ]]; then
  cp "$backup" "$compose"
  echo "ACTIVATION=ERROR rewrite did not take; restored $compose from $backup" >&2
  exit 1
fi
echo "ACTIVATION=READY $compose now names $new_db (backup: $backup)"
echo "Restart DEV when it is safe (not during an ESP soak): docker compose -f $compose -p mesflow-dev up -d app"
