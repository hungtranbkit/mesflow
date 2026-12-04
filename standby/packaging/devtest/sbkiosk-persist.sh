#!/usr/bin/env bash
# DEV ONLY (Dell). Make a synthetic DEV Main stack started by dev-main-stack.sh (prefix P, default
# sbkiosk) survive a Docker or Dell restart. Never production, never production data or secrets.
#  - Dedicated network $P-net on a fixed private subnet (works while Docker's address pool is
#    exhausted). The API reaches Postgres by NAME there; dev-main-stack.sh wires it by a default-bridge
#    IP, which Docker may hand out differently after a restart (API then cannot find its DB).
#  - Restart policy unless-stopped on all three containers: back after a crash, a Docker restart or a
#    reboot; a deliberate `docker stop` (outage drill) stays stopped.
#  - Published ports stay 127.0.0.1-only (refuses anything else).
# Keeps the Postgres container and its volume (every DEV Main row: users, node token, grants, staging).
# The API containers are stateless and are re-created from their own env, saved to $STATE/<name>.env
# (0600, never printed). Idempotent: once applied, a re-run changes nothing.
#   sbkiosk-persist.sh [apply] [P] [SUBNET]   (default: apply sbkiosk 10.254.218.0/28)
#   sbkiosk-persist.sh status [P]
# Rollback (back to throwaway): docker update --restart no $P-pg $P-api $P-strict
set -euo pipefail
cmd=${1:-apply}; P=${2:-sbkiosk}; SUBNET=${3:-10.254.218.0/28}; NET=$P-net
STATE=${STANDBY_DEV_STATE:-$HOME/.cache/mesflow-standby-dev}/$P

status() {
  for c in "$P-pg" "$P-api" "$P-strict"; do
    docker inspect -f '{{.Name}} state={{.State.Status}} restart={{.HostConfig.RestartPolicy.Name}} nets={{range $k,$v := .NetworkSettings.Networks}}{{$k}},{{end}} ports={{range $p,$b := .HostConfig.PortBindings}}{{range $b}}{{.HostIp}}:{{.HostPort}}->{{$p}} {{end}}{{end}}' "$c" 2>/dev/null \
      || echo "/$c MISSING"
  done
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$P-api" 2>/dev/null | sed -n 's#^DATABASE_URL=.*@\([^:/]*\).*#api_db_host=\1#p'
}
[ "$cmd" = status ] && { status; exit 0; }
[ "$cmd" = apply ] || { echo "usage: $0 [apply|status] [prefix] [subnet]"; exit 1; }

docker inspect "$P-pg" >/dev/null 2>&1 || { echo "no $P-pg container: start the stack with dev-main-stack.sh first"; exit 1; }
mkdir -p "$STATE"; chmod 700 "$STATE"

docker network inspect "$NET" >/dev/null 2>&1 \
  || docker network create --driver bridge --subnet "$SUBNET" --label mesflow.dev=standby-devtest "$NET" >/dev/null
on_net() { docker inspect -f "{{if index .NetworkSettings.Networks \"$NET\"}}yes{{end}}" "$1"; }
[ "$(on_net "$P-pg")" = yes ] || docker network connect "$NET" "$P-pg"
docker update --restart unless-stopped "$P-pg" >/dev/null

for c in "$P-api" "$P-strict"; do
  docker inspect "$c" >/dev/null 2>&1 || { echo "skip $c (absent)"; continue; }
  host=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | sed -n 's#^DATABASE_URL=.*@\([^:/]*\).*#\1#p')
  if [ "$(on_net "$c")" = yes ] && [ "$host" = "$P-pg" ]; then
    docker update --restart unless-stopped "$c" >/dev/null; echo "ok $c (already persistent)"; continue
  fi
  img=$(docker inspect -f '{{.Config.Image}}' "$c")
  # env = container env minus the image's own env; DB URLs re-pointed from the bridge IP to the name
  python3 - "$c" "$img" "$P-pg" "$STATE/$c.env" <<'PY'
import json, os, re, subprocess, sys
c, img, pg, out = sys.argv[1:]
env = json.loads(subprocess.check_output(['docker', 'inspect', '-f', '{{json .Config.Env}}', c]))
base = set(json.loads(subprocess.check_output(['docker', 'image', 'inspect', '-f', '{{json .Config.Env}}', img])) or [])
lines = []
for kv in env:
    if kv in base:
        continue
    k, _, v = kv.partition('=')
    if '\n' in v:
        sys.exit(f'{k} has a newline; refusing')
    if k in ('DATABASE_URL', 'WORKSHOP_DATABASE_URL'):
        v = re.sub(r'@[^:/@]+(:\d+)?/', lambda m: f'@{pg}{m.group(1) or ""}/', v, count=1)
    lines.append(f'{k}={v}')
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, 'w') as f:
    f.write('\n'.join(lines) + '\n')
PY
  ports=()
  while read -r hip hport cport; do
    [ -n "$hport" ] || continue
    [ "$hip" = 127.0.0.1 ] || { echo "refusing: $c publishes on $hip (loopback only)"; exit 1; }
    ports+=(-p "127.0.0.1:$hport:$cport")
  done < <(docker inspect -f '{{range $p,$b := .HostConfig.PortBindings}}{{range $b}}{{.HostIp}} {{.HostPort}} {{$p}}{{println}}{{end}}{{end}}' "$c")
  docker rm -f "$c" >/dev/null
  docker run -d --name "$c" --network "$NET" --restart unless-stopped "${ports[@]}" --env-file "$STATE/$c.env" "$img" >/dev/null
  echo "re-created $c on $NET (restart unless-stopped)"
done
# Postgres no longer needs the default bridge (nothing addresses it by that IP any more).
if [ "$(docker inspect -f '{{if index .NetworkSettings.Networks "bridge"}}yes{{end}}' "$P-pg")" = yes ]; then
  docker network disconnect bridge "$P-pg"
fi
port=$(docker inspect -f '{{range $p,$b := .HostConfig.PortBindings}}{{range $b}}{{.HostPort}}{{end}}{{end}}' "$P-api")
for i in $(seq 1 45); do
  curl -fsS -m 3 "http://127.0.0.1:$port/api/system/ready" >/dev/null 2>&1 && break; sleep 2
done
curl -sS -m 5 "http://127.0.0.1:$port/api/system/ready" | python3 -c 'import json,sys;d=json.load(sys.stdin);print("READY="+str(d.get("status")))'
status
