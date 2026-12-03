"""Kiosk device details reported by authenticated heartbeats.

Additive and nullable: existing rows keep NULL ("Không rõ" in the UI) until
their kiosk sends an authenticated heartbeat, and old application code that
does not know these columns keeps working. Every column is bounded by a CHECK
so a bug in the app cannot store an oversized or malformed value. No secret
(Wi-Fi password, kiosk token) has a column here.

Reused, not duplicated: firmware_version/build, uptime_seconds, boot_reason
(kiosk_identities) and wifi_rssi/last_heartbeat_at (kiosk_status).
"""
from alembic import op

revision = "0060_kiosk_device_details"
down_revision = "0059_operation_legacy_qr_ascii_alias_index"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("details_schema_version", "SMALLINT NULL CHECK (details_schema_version BETWEEN 1 AND 32767)"),
    ("wifi_ssid", "TEXT NULL CHECK (octet_length(wifi_ssid) BETWEEN 1 AND 32)"),
    ("reported_mac", "TEXT NULL CHECK (reported_mac ~ '^[0-9A-F]{2}(:[0-9A-F]{2}){5}$')"),
    ("reported_local_ip", "TEXT NULL CHECK (char_length(reported_local_ip) <= 45)"),
    ("reported_server_origin", "TEXT NULL CHECK (char_length(reported_server_origin) <= 200)"),
    ("observed_server_origin", "TEXT NULL CHECK (char_length(observed_server_origin) <= 200)"),
    ("reset_count", "INTEGER NULL CHECK (reset_count >= 0)"),
    # Last heartbeat that proved the kiosk token. Freshness of every value above.
    ("details_verified_at", "TIMESTAMPTZ NULL"),
    # Last heartbeat for this device_uuid WITHOUT a valid token. Written at most
    # once a minute and never changes identity, network or online status.
    ("last_unverified_heartbeat_at", "TIMESTAMPTZ NULL"),
)


def upgrade():
    for name, ddl in _COLUMNS:
        op.execute(f"ALTER TABLE kiosk_identities ADD COLUMN IF NOT EXISTS {name} {ddl}")


def downgrade():
    for name, _ddl in reversed(_COLUMNS):
        op.execute(f"ALTER TABLE kiosk_identities DROP COLUMN IF EXISTS {name}")
