#!/usr/bin/env bash
# Install/upgrade the Local Standby DEV package on an Ubuntu Web Kiosk laptop.
# Run as root ONLY on a DEV/bench laptop after the owner's go. It never touches
# the kiosk browser, the production kiosk URL, or any MESFlow production data.
#   sudo ./install-dev.sh PACKAGE.tar.gz [--enable]
# Rollback: sudo ./install-dev.sh --rollback   (previous release, journal kept)
set -euo pipefail
PREFIX=/opt/mesflow-standby; RELEASES=$PREFIX-releases; ETC=/etc/mesflow-standby
DATA=/var/lib/mesflow-standby; BACKUP=/var/backups/mesflow-standby
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
. /etc/os-release; [ "${ID:-}" = ubuntu ] || { echo "verified only on Ubuntu (found ${ID:-?})"; exit 1; }
if [ "${1:-}" = --rollback ]; then
  prev=$(ls -1dt "$RELEASES"/*/ | sed -n 2p); [ -n "$prev" ] || { echo "no previous release"; exit 1; }
  systemctl stop mesflow-standby || true
  sudo -u mesflow-standby env MESFLOW_STANDBY_CONFIG=$ETC/config.json PYTHONPATH="$prev" python3 -m mesflow_standby backup || true
  ln -sfn "$prev" "$PREFIX"; systemctl start mesflow-standby; echo "rolled back to $prev (journal untouched)"; exit 0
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
ln -sfn "$RELEASES/$name" "$PREFIX"
[ -f "$ETC/config.json" ] || install -m 0640 -o root -g mesflow-standby "$PREFIX/packaging/config.example.json" "$ETC/config.json"
install -m 0644 "$PREFIX/packaging/mesflow-standby.service" /etc/systemd/system/mesflow-standby.service
systemctl daemon-reload
if [ "${2:-}" = --enable ]; then systemctl enable --now mesflow-standby; fi
echo "installed $name -> $PREFIX; edit $ETC/config.json (node_id, site_id, trusted_keys, main_base_url, node_token_file)"
echo "status: systemctl status mesflow-standby; curl -s http://127.0.0.1:8765/standby/v1/health"
