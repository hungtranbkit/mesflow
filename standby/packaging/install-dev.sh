#!/usr/bin/env bash
# Install/upgrade the Local Standby DEV package on an Ubuntu Web Kiosk laptop.
# Run as root ONLY on a DEV/bench laptop after the owner's go. It never touches
# the kiosk browser, the production kiosk URL, or any MESFlow production data.
#   sudo ./install-dev.sh PACKAGE.tar.gz [--enable]
# Rollback: sudo ./install-dev.sh --rollback [RELEASE_NAME]   (journal kept)
#   Without a name it uses the release recorded at the last install ($RELEASES/.rollback-target),
#   never "the second newest directory". The record is consumed by a successful rollback, so running
#   --rollback twice refuses instead of rolling forward again. It refuses when the journal schema is
#   newer than the target release supports (QA #82 I8).
# Uninstall: sudo ./install-dev.sh --uninstall [--purge-data]   (default keeps journal/backups/config;
#   --purge-data refuses while any journal event is not settled on Main)
set -euo pipefail
PREFIX=/opt/mesflow-standby; RELEASES=$PREFIX-releases; ETC=/etc/mesflow-standby
DATA=/var/lib/mesflow-standby; BACKUP=/var/backups/mesflow-standby
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
. /etc/os-release; [ "${ID:-}" = ubuntu ] || { echo "verified only on Ubuntu (found ${ID:-?})"; exit 1; }
journal_schema() {   # schema_version stored in the journal (0 = no journal yet)
  python3 - "$DATA/standby.sqlite3" <<'PY'
import sqlite3, sys
from pathlib import Path
p = Path(sys.argv[1])
if not p.exists():
    print(0); raise SystemExit
c = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
try:
    row = c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
except sqlite3.Error:
    row = None
print(int(row[0]) if row else 1)
PY
}
release_schema() {   # newest journal schema a release understands
  PYTHONPATH="$1" python3 -c 'from mesflow_standby import journal; print(journal.SCHEMA_VERSION)'
}
unsettled_events() {   # events Main has not settled (anything but APPLIED/DISCARDED/RECORDED)
  python3 - "$DATA/standby.sqlite3" <<'PY'
import sqlite3, sys
from pathlib import Path
p = Path(sys.argv[1])
if not p.exists():
    print(0); raise SystemExit
c = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
print(c.execute("SELECT count(*) FROM events WHERE sync_state NOT IN ('APPLIED','DISCARDED','RECORDED')").fetchone()[0])
PY
}
if [ "${1:-}" = --uninstall ]; then
  # Default keeps the journal, backups and config (an unsynced Emergency journal is the only copy).
  # --purge-data also deletes them and the system user, and refuses while any event is unsettled.
  purge=${2:-}
  [ -z "$purge" ] || [ "$purge" = --purge-data ] || { echo "usage: $0 --uninstall [--purge-data]"; exit 1; }
  if [ "$purge" = --purge-data ]; then
    left=$(unsettled_events)
    [ "$left" = 0 ] || { echo "refusing to purge: $left journal event(s) not settled on Main (APPLIED/DISCARDED/RECORDED)"; exit 1; }
  fi
  if systemctl is-active --quiet mesflow-standby && [ -e "$PREFIX" ]; then
    sudo -u mesflow-standby env MESFLOW_STANDBY_CONFIG=$ETC/config.json PYTHONPATH=$PREFIX python3 -m mesflow_standby backup || true
  fi
  systemctl disable --now mesflow-standby 2>/dev/null || true
  rm -f /etc/systemd/system/mesflow-standby.service; systemctl daemon-reload; systemctl reset-failed mesflow-standby 2>/dev/null || true
  rm -f "$PREFIX"; rm -rf "$RELEASES"
  if [ "$purge" = --purge-data ]; then
    rm -rf "$DATA" "$BACKUP" "$ETC"; userdel mesflow-standby 2>/dev/null || true
    echo "uninstalled and purged (journal, backups, config, user)"
  else
    echo "uninstalled; kept $DATA, $BACKUP, $ETC and user mesflow-standby (purge: $0 --uninstall --purge-data)"
  fi
  exit 0
fi
if [ "${1:-}" = --rollback ]; then
  current=$(basename "$(readlink -f "$PREFIX")")
  target=${2:-}
  [ -n "$target" ] || target=$(cat "$RELEASES/.rollback-target" 2>/dev/null || true)
  [ -n "$target" ] || { echo "no recorded rollback target; pass an explicit release: $0 --rollback <name> (available: $(ls -1 "$RELEASES" | tr '\n' ' '))"; exit 1; }
  case "$target" in */*|.*) echo "invalid release name: $target"; exit 1;; esac
  [ -d "$RELEASES/$target" ] || { echo "release $target is not installed under $RELEASES"; exit 1; }
  [ "$target" != "$current" ] || { echo "$target is already the active release"; exit 1; }
  (cd "$RELEASES/$target" && sha256sum -c --quiet SHA256SUMS) || { echo "release $target fails its SHA256SUMS"; exit 1; }
  have=$(journal_schema); can=$(release_schema "$RELEASES/$target")
  if [ "$have" -gt "$can" ]; then
    echo "refusing: journal schema $have is newer than $target supports ($can); a downgrade could misread it"; exit 1
  fi
  systemctl stop mesflow-standby || true
  sudo -u mesflow-standby env MESFLOW_STANDBY_CONFIG=$ETC/config.json PYTHONPATH="$RELEASES/$current" python3 -m mesflow_standby backup || true
  ln -sfn "$RELEASES/$target" "$PREFIX"
  rm -f "$RELEASES/.rollback-target"; echo "$current" > "$RELEASES/.rolled-back-from"
  systemctl start mesflow-standby
  echo "rolled back $current -> $target (journal schema $have, untouched)"; exit 0
fi
PKG=${1:?package.tar.gz}; sha256sum -c "$PKG.sha256" --status 2>/dev/null || (cd "$(dirname "$PKG")" && sha256sum -c "$(basename "$PKG").sha256")
id mesflow-standby >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin mesflow-standby
install -d -m 0700 -o mesflow-standby -g mesflow-standby "$DATA" "$BACKUP"
install -d -m 0750 -o root -g mesflow-standby "$ETC" "$RELEASES"
# name from the deterministic package file name (a `tar | head` pipe would
# SIGPIPE under pipefail); then prove the archive really contains it.
name=$(basename "$PKG" .tar.gz)
tar -xzf "$PKG" -C "$RELEASES"; [ -d "$RELEASES/$name" ] || { echo "archive does not contain $name/"; exit 1; }
(cd "$RELEASES/$name" && sha256sum -c --quiet SHA256SUMS)
if systemctl is-active --quiet mesflow-standby; then
  sudo -u mesflow-standby env MESFLOW_STANDBY_CONFIG=$ETC/config.json PYTHONPATH=$PREFIX python3 -m mesflow_standby backup || true
  systemctl stop mesflow-standby
fi
prev=$(basename "$(readlink -f "$PREFIX" 2>/dev/null || true)")
if [ -n "$prev" ] && [ "$prev" != "$name" ] && [ -d "$RELEASES/$prev" ]; then
  echo "$prev" > "$RELEASES/.rollback-target"      # explicit, not "second newest by mtime"
fi
ln -sfn "$RELEASES/$name" "$PREFIX"
[ -f "$ETC/config.json" ] || install -m 0640 -o root -g mesflow-standby "$PREFIX/packaging/config.example.json" "$ETC/config.json"
install -m 0644 "$PREFIX/packaging/mesflow-standby.service" /etc/systemd/system/mesflow-standby.service
systemctl daemon-reload
if [ "${2:-}" = --enable ]; then systemctl enable --now mesflow-standby; fi
echo "installed $name -> $PREFIX; edit $ETC/config.json (node_id, site_id, trusted_keys, main_base_url, node_token_file)"
echo "status: systemctl status mesflow-standby; curl -s http://127.0.0.1:8765/standby/v1/health"
