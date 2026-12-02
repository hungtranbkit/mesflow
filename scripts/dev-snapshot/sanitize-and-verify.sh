#!/usr/bin/env bash
# Sanitize a disposable DEV snapshot staging DB, then refuse to continue
# unless the read-only employee badge QR guard passes (mesflow#64).
#
# Usage:
#   scripts/dev-snapshot/sanitize-and-verify.sh <staging-pg-container> <db> <db-user> <mesflow-app-image>
#   scripts/dev-snapshot/sanitize-and-verify.sh --verify-only <pg-container> <db> <db-user> <mesflow-app-image>
#
# Step order in a DEV refresh:  pg_dump (read-only, source)  ->  restore into
# disposable staging  ->  THIS SCRIPT  ->  pg_dump/encrypt the staging DB  ->
# restore to the DEV database  ->  `--verify-only` against the DEV database
# BEFORE switching DATABASE_URL (activation)  ->  reset-password admin.
#
# The guard runs the app image with `--entrypoint python`, so the image's own
# entrypoint (migrations + seeds) never runs against the snapshot.
# Exit codes: 0 PASS; 2 guard FAIL; 3 refused target; other = psql/docker error.
set -euo pipefail

verify_only=0
if [[ "${1:-}" == "--verify-only" ]]; then verify_only=1; shift; fi
if [[ $# -ne 4 ]]; then
  sed -n '2,8p' "$0" >&2; exit 64
fi
container=$1 db=$2 user=$3 image=$4
here=$(cd "$(dirname "$0")" && pwd)

# Never sanitize anything that looks like a live database. The sanitizer
# rewrites every employee and deletes logs: it is for staging copies only.
if [[ $verify_only -eq 0 ]]; then
  case "$container" in
    *snapshot-stage*|*snapshot_stage*|*dev-snapshot*) ;;
    *) echo "REFUSED: sanitize target container '$container' is not a snapshot staging container" >&2; exit 3 ;;
  esac
  docker exec -i "$container" psql -U "$user" -d "$db" -X -q -v ON_ERROR_STOP=1 --single-transaction \
    < "$here/sanitize-dev-snapshot.sql"
  echo "SANITIZE_TX=COMMITTED"
fi

docker run --rm --network "container:$container" --entrypoint python \
  -e MESFLOW_ENV=dev -e "DATABASE_URL=postgresql://$user@127.0.0.1:5432/$db" \
  -e "WORKSHOP_DATABASE_URL=postgresql://$user@127.0.0.1:5432/$db" \
  -e PGPASSWORD -e PGPASSFILE \
  "$image" -m mesflow.cli verify-snapshot-employee-qr --require-all-synthetic
