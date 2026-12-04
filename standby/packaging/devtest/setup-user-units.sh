#!/usr/bin/env bash
# DEV ONLY. Install (idempotently) the user-level units that keep the Local Standby DEV bench up.
# No root, no sudo, no linger/group/sshd change: it only writes under the invoking user's home.
#   setup-user-units.sh laptop   kiosk laptop: mesflow-standby-devtest(.service) + -health.timer
#   setup-user-units.sh dell     Dell: sbkiosk-route.service + sbkiosk-route-check.timer
#   setup-user-units.sh <role> --uninstall   stop+disable+remove what this script installed
#                                            (journal, config, release, DEV Main data untouched)
# Boot coverage needs linger for the account (`loginctl show-user $USER -p Linger` = yes); this
# script only REPORTS it and never changes it.
set -euo pipefail
role=${1:?laptop|dell}; act=${2:-install}
here=$(cd "$(dirname "$0")" && pwd)
U=$HOME/.config/systemd/user
case "$role" in
  laptop) units=(mesflow-standby-devtest.service mesflow-standby-devtest-health.service mesflow-standby-devtest-health.timer)
          enable=(mesflow-standby-devtest.service mesflow-standby-devtest-health.timer)
          bindir=$HOME/mesflow-standby-devtest/bin ;;
  dell)   units=(sbkiosk-route.service sbkiosk-route-check.service sbkiosk-route-check.timer)
          enable=(sbkiosk-route.service sbkiosk-route-check.timer)
          bindir=$HOME/.local/lib/mesflow-standby-devtest ;;
  *) echo "role must be laptop|dell"; exit 1 ;;
esac
if [ "$act" = --uninstall ]; then
  systemctl --user disable --now "${enable[@]}" 2>/dev/null || true
  for u in "${units[@]}"; do rm -f "$U/$u"; done
  rm -f "$bindir/devtest_check.py"; systemctl --user daemon-reload
  echo "uninstalled units ($role); data/config/release untouched"; exit 0
fi
[ "$act" = install ] || { echo "usage: $0 laptop|dell [--uninstall]"; exit 1; }
if [ "$role" = laptop ]; then
  [ -f "$HOME/mesflow-standby-devtest/etc/config.json" ] || { echo "no user-level install at ~/mesflow-standby-devtest"; exit 1; }
  python3 - "$HOME/mesflow-standby-devtest/etc/config.json" <<'PY'
import json, sys
c = json.load(open(sys.argv[1]))
assert c.get('bind_host', '127.0.0.1') == '127.0.0.1', 'bind_host must stay loopback'
assert str(c.get('main_base_url', '')).startswith('http://127.0.0.1:'), 'DEV route must be a laptop loopback URL'
PY
fi
mkdir -p "$U" "$bindir"; chmod 700 "$bindir"
install -m 0700 "$here/devtest_check.py" "$bindir/devtest_check.py"
changed=0
for u in "${units[@]}"; do
  if ! cmp -s "$here/$u" "$U/$u"; then install -m 0644 "$here/$u" "$U/$u"; changed=1; fi
done
systemctl --user daemon-reload
systemctl --user enable "${enable[@]}" >/dev/null 2>&1
for u in "${enable[@]}"; do
  if [ "$changed" = 1 ] && systemctl --user is-active --quiet "$u" && [ "${u%.timer}" = "$u" ]; then
    systemctl --user try-restart "$u"          # pick up the new unit file (journal/config untouched)
  else
    systemctl --user start "$u"
  fi
done
echo "linger=$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null || echo unknown) (yes = units start at boot without login)"
for u in "${enable[@]}"; do echo "$u enabled=$(systemctl --user is-enabled "$u") active=$(systemctl --user is-active "$u")"; done
