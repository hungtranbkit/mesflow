#!/usr/bin/env bash
# Sanitize a disposable DEV snapshot staging DB, then refuse to continue
# unless the read-only preflight passes (mesflow#64).
#
# Usage:
#   scripts/dev-snapshot/sanitize-and-verify.sh <staging-pg-container> <db> <db-user> <mesflow-app-image>
#   scripts/dev-snapshot/sanitize-and-verify.sh --verify-only <pg-container> <db> <db-user> <mesflow-app-image>
#
# Step order in a DEV refresh (docs/dev-snapshot-refresh.md):
#   pg_dump (read-only, source) -> restore into disposable staging -> THIS SCRIPT
#   -> pg_dump/encrypt staging -> restore to a NEW DEV database
#   -> instance_identity new-install + reset-password admin (DEV secret)
#   -> `--verify-only` (activation gate) BEFORE switching DATABASE_URL.
#
# Environment: PGPASSWORD (DB password). For --verify-only also
# MESFLOW_INSTANCE_SECRET (the DEV install secret, never the source's) and
# optionally SOURCE_INSTANCE_ID (the source's instance id, must differ).
#
# The app image runs with `--entrypoint python`, so its own entrypoint
# (migrations + seeds) never runs against the snapshot.
# Exit codes: 0 PASS; 2 preflight FAIL; 3 refused target; other = psql/docker error.
set -euo pipefail

verify_only=0
if [[ "${1:-}" == "--verify-only" ]]; then verify_only=1; shift; fi
if [[ $# -ne 4 ]]; then
  sed -n '2,8p' "$0" >&2; exit 64
fi
container=$1 db=$2 user=$3 image=$4
here=$(cd "$(dirname "$0")" && pwd)

psql_q() {
  docker exec "$container" psql -U "$user" -d "$db" -X -At -v ON_ERROR_STOP=1 -c "$1"
}

preflight() {
  docker run --rm --network "container:$container" --entrypoint python \
    -e MESFLOW_ENV=dev -e "DATABASE_URL=postgresql://$user@127.0.0.1:5432/$db" \
    -e "WORKSHOP_DATABASE_URL=postgresql://$user@127.0.0.1:5432/$db" \
    -e PGPASSWORD -e MESFLOW_INSTANCE_SECRET \
    "$image" -m mesflow.cli verify-dev-snapshot "$@"
}

if [[ $verify_only -eq 1 ]]; then
  args=(--activation)
  if [[ -n "${SOURCE_INSTANCE_ID:-}" ]]; then args+=("--source-instance-id=$SOURCE_INSTANCE_ID"); fi
  preflight "${args[@]}"
  exit 0
fi

# Never sanitize anything that looks like a live database. The sanitizer
# rewrites every employee and deletes logs: it is for staging copies only.
case "$container" in
  *snapshot-stage*|*snapshot_stage*|*dev-snapshot*) ;;
  *) echo "REFUSED: sanitize target container '$container' is not a snapshot staging container" >&2; exit 3 ;;
esac

source_id=$(psql_q "SELECT value FROM system_meta WHERE key='mesflow_instance_id'" || true)
docker exec -i "$container" psql -U "$user" -d "$db" -X -q -v ON_ERROR_STOP=1 --single-transaction \
  < "$here/sanitize-dev-snapshot.sql"
echo "SANITIZE_TX=COMMITTED"
# Record the source id so the activation gate can prove isolation later.
echo "SOURCE_INSTANCE_ID=${source_id}"
preflight ${source_id:+"--source-instance-id=$source_id"}
