#!/usr/bin/env bash
# MESFlow Local Standby - on-site launcher for the EMERGENCY page (DEV branch proposal; owner decides
# whether to install it). It opens the node's loopback page http://127.0.0.1:<port>/ in Firefox with
# its OWN dedicated profile, so it works with NO network and NO Main.
#
# It never touches the production kiosk: not its Firefox profile, not its supervisor, not its input
# lock. On the Kimex laptop the production supervisor (/opt/mesflow-kiosk/supervisor.sh) keeps a
# fullscreen kiosk window (or its file:// "waiting" page) on screen while Main is down, so the
# operator first double-clicks the EXISTING "MESFlow Maintenance" icon (stops that loop, gives the
# keyboard back), then this launcher. After the handback: close this window, double-click
# "MESFlow Resume Kiosk".
#
#   standby-launcher.sh                 open the page (fullscreen kiosk window)
#   standby-launcher.sh --window        open it in a normal window
#   standby-launcher.sh --check         only check the node; exit 0 if it answers on loopback
#   standby-launcher.sh --screenshot F  headless self-test: render the page into PNG file F and exit
set -u

PORT="${MESFLOW_STANDBY_PORT:-8765}"
URL="http://127.0.0.1:${PORT}/"
KIOSK_STATE="${HOME}/.local/state/mesflow-kiosk"
if [[ -d "${HOME}/snap/firefox/common" ]]; then
  PROFILE="${HOME}/snap/firefox/common/mesflow-standby-profile"
else
  PROFILE="${HOME}/.mozilla/firefox/mesflow-standby-profile"
fi
MODE="${1:---kiosk}"

say() {
  if command -v zenity >/dev/null 2>&1 && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" && "$MODE" != --check && "$MODE" != --screenshot ]]; then
    zenity --warning --title='MESFlow Standby' --width=460 --text="$1" >/dev/null 2>&1 || true
  fi
  printf '%s\n' "$1" >&2
}

node_ok() {
  python3 - "$PORT" <<'PY'
import json, sys, urllib.request
try:
    with urllib.request.urlopen(f'http://127.0.0.1:{sys.argv[1]}/standby/v1/health', timeout=5) as r:
        body = json.loads(r.read() or b'{}')
except Exception as exc:  # 503 = journal read-only: the page still opens and says why
    body = {'error': type(exc).__name__}
    if getattr(exc, 'code', None) == 503:
        raise SystemExit(0)
print(json.dumps({k: body.get(k) for k in ('ok', 'error')}))
raise SystemExit(0 if 'ok' in body else 1)
PY
}

if ! node_ok >/dev/null; then
  say "Máy standby chưa chạy trên máy này (127.0.0.1:${PORT}). Gọi IT; trong lúc chờ, ghi phiếu giấy."
  exit 2
fi
[[ "$MODE" == --check ]] && exit 0

FIREFOX="$(command -v firefox || echo /snap/bin/firefox)"
mkdir -p "$PROFILE"
# The profile only ever opens loopback: no proxy needed, but no telemetry/update/session restore either.
cat >"$PROFILE/user.js" <<'JS'
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("browser.startup.page", 0);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("datareporting.healthreport.uploadEnabled", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.enabled", false);
user_pref("app.update.auto", false);
user_pref("network.captive-portal-service.enabled", false);
user_pref("network.connectivity-service.enabled", false);
JS

if [[ "$MODE" == --screenshot ]]; then
  OUTF="${2:?--screenshot needs an output file}"
  exec "$FIREFOX" --headless --no-remote --profile "$PROFILE" --window-size 1366,900 --screenshot "$OUTF" "$URL"
fi

if [[ ! -e "$KIOSK_STATE/maintenance" ]] && pgrep -u "$(id -u)" -f 'firefox.*mesflow-kiosk-profile' >/dev/null 2>&1; then
  say "Kiosk chính vẫn đang chạy toàn màn hình. Bấm đúp biểu tượng \"MESFlow Maintenance\" trên màn hình trước, rồi mở lại biểu tượng này."
  exit 3
fi

if [[ "$MODE" == --window ]]; then
  exec "$FIREFOX" --no-remote --profile "$PROFILE" --new-window "$URL"
fi
exec "$FIREFOX" --no-remote --profile "$PROFILE" --kiosk "$URL"
