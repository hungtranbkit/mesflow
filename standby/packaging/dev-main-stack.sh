#!/usr/bin/env bash
# DEV ONLY: throwaway Main stack for Local Standby tests on the default docker
# bridge (works where compose networks cannot be created). Never production
# data, never production secrets: the signing seed is generated per run.
#   dev-main-stack.sh up <prefix> <app-image>   -> prints env lines (IPs, key)
#   dev-main-stack.sh down <prefix>
# Optional: PORT_ON / PORT_OFF publish the flag-ON / flag-OFF APIs on
# 127.0.0.1 only (never 0.0.0.0) so a browser on this host can open them.
set -euo pipefail
cmd=${1:?up|down}; P=${2:?prefix}; IMG=${3:-mesflow-app:standby-dev}
STATE=${STANDBY_DEV_STATE:-$HOME/.cache/mesflow-standby-dev}/$P
if [ "$cmd" = down ]; then
  docker rm -f "$P-api" "$P-strict" "$P-pg" >/dev/null 2>&1 || true
  echo "down $P"; exit 0
fi
mkdir -p "$STATE"; chmod 700 "$STATE"
[ -s "$STATE/signing.hex" ] || (umask 077; python3 -c 'import secrets;print(secrets.token_hex(32))' > "$STATE/signing.hex")
[ -s "$STATE/admin.pw" ] || (umask 077; python3 -c 'import secrets;print("Dev-"+secrets.token_urlsafe(12))' > "$STATE/admin.pw")
KEY=$(cat "$STATE/signing.hex"); PW=$(cat "$STATE/admin.pw")
docker rm -f "$P-api" "$P-strict" "$P-pg" >/dev/null 2>&1 || true
docker run -d --name "$P-pg" --network bridge -e POSTGRES_USER=mesflow_test -e POSTGRES_PASSWORD=mesflow_test_password \
  -e POSTGRES_DB=mesflow_test postgres:17-alpine >/dev/null
for i in $(seq 1 30); do docker exec "$P-pg" pg_isready -U mesflow_test >/dev/null 2>&1 && break; sleep 1; done
sleep 2
PGIP=$(docker inspect -f '{{.NetworkSettings.Networks.bridge.IPAddress}}' "$P-pg")
DB=postgresql://mesflow_test:mesflow_test_password@$PGIP:5432/mesflow_test
common=(--network bridge -e MESFLOW_ENV=test -e DATABASE_URL=$DB -e WORKSHOP_DATABASE_URL=$DB
  -e MESFLOW_SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_hex(24))')" -e WORKSHOP_COOKIE_SECURE=0
  -e MESFLOW_ADMIN_USERNAME=admin -e MESFLOW_ADMIN_PASSWORD="$PW" -e MESFLOW_TIMEZONE=Asia/Ho_Chi_Minh
  -e MESFLOW_INTERNAL_API_TOKEN=dev-internal-token)
pub_on=(); pub_off=()
[ -n "${PORT_ON:-}" ] && pub_on=(-p "127.0.0.1:$PORT_ON:8080")
[ -n "${PORT_OFF:-}" ] && pub_off=(-p "127.0.0.1:$PORT_OFF:8080")
# Default = strict auth (QA #82 I5): no test auto-login, no legacy tokenless/autobind kiosk routes,
# token enforcement at its default, so four-eyes is exercised with real password logins only.
# LEGACY_DEV=1 restores the old permissive DEV flags (never for acceptance evidence).
legacy=()
[ "${LEGACY_DEV:-0}" = 1 ] && legacy=(-e MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=1 -e MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1
  -e MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe -e MESFLOW_ENABLE_FORCE_DELETE_PO=1 -e MESFLOW_TEST_AUTO_LOGIN=1 -e MESFLOW_TEST_AUTO_LOGIN_USERNAME=admin)
docker run -d --name "$P-api" "${pub_on[@]}" "${common[@]}" -e MESFLOW_DEPLOYMENT_ID="$P" -e MESFLOW_STANDBY_ENABLED=1 \
  -e MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=0 "${legacy[@]}" \
  -e MESFLOW_STANDBY_SIGNING_KEY="$KEY" -e MESFLOW_STANDBY_KEY_ID=dev-k1 -e MESFLOW_STANDBY_SITE_ID=SITE-DEV "$IMG" >/dev/null
API=$(docker inspect -f '{{.NetworkSettings.Networks.bridge.IPAddress}}' "$P-api")
for i in $(seq 1 60); do curl -fsS -m 3 "http://$API:8080/api/system/ready" >/dev/null 2>&1 && break; sleep 2; done
# second API, same DB, production defaults like compose.test.yml strict: standby flag
# absent (OFF), legacy autobind OFF, tokenless kiosk routes OFF, token enforcement default (enforce)
docker run -d --name "$P-strict" "${pub_off[@]}" "${common[@]}" -e MESFLOW_DEPLOYMENT_ID="$P-strict" -e MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=0 "$IMG" >/dev/null
STRICT=$(docker inspect -f '{{.NetworkSettings.Networks.bridge.IPAddress}}' "$P-strict")
for i in $(seq 1 60); do curl -fsS -m 3 "http://$STRICT:8080/api/system/ready" >/dev/null 2>&1 && break; sleep 2; done
echo "PGIP=$PGIP"; echo "API=http://$API:8080"; echo "STRICT=http://$STRICT:8080"
echo "STATE=$STATE"
curl -sS -m 5 "http://$API:8080/api/system/ready" | python3 -c 'import json,sys;d=json.load(sys.stdin);print("READY="+d.get("status","?")+" "+str(d.get("version"))+" "+str(d.get("migration_head")))'
