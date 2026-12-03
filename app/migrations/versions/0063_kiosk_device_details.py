"""Kiosk device details reported by authenticated heartbeats (ESP #64 v1).

Additive and nullable: existing rows keep NULL ("Không rõ" in the UI) until
their kiosk sends an authenticated heartbeat, and old application code that
does not know these columns keeps working. Every device-reported value column
is bounded by a CHECK so a bug in the app cannot store an oversized or
malformed value (the two timestamps are plain TIMESTAMPTZ). No secret
(Wi-Fi password, kiosk token) has a column here.

Reused, not duplicated: firmware_version/build, uptime_seconds, boot_reason
(kiosk_identities) and wifi_rssi/last_heartbeat_at (kiosk_status).
"""
from alembic import op

revision = "0063_kiosk_device_details"
# Parent from the real graph, not notes: 0059 -> 0060_audit_login_failure_index
# (#70) -> 0061_kiosk_inactive_no_token (#74) -> 0062_kiosk_token_observations
# (#76, the backend lane's token telemetry). Agreed merge order:
# #74 -> #76 -> #72 -> #75 -> #73. One head; see test_kiosk_device_details_unit.
down_revision = "0062_kiosk_token_observations"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("details_schema_version", "SMALLINT NULL CHECK (details_schema_version BETWEEN 1 AND 32767)"),
    ("wifi_ssid", "TEXT NULL CHECK (octet_length(wifi_ssid) BETWEEN 1 AND 32)"),
    ("reported_mac", "TEXT NULL CHECK (reported_mac ~ '^[0-9A-F]{2}(:[0-9A-F]{2}){5}$')"),
    ("reported_local_ip", "TEXT NULL CHECK (char_length(reported_local_ip) <= 45)"),
    ("reported_server_origin", "TEXT NULL CHECK (char_length(reported_server_origin) <= 200)"),
    ("observed_server_origin", "TEXT NULL CHECK (char_length(observed_server_origin) <= 200)"),
    ("boot_count", "BIGINT NULL CHECK (boot_count BETWEEN 0 AND 4294967295)"),
    ("reset_reason", "TEXT NULL CHECK (reset_reason IN ('POWERON','EXT-PIN','SW','PANIC','INT-WDT','TASK-WDT',"
                     "'OTHER-WDT','DEEPSLEEP','BROWNOUT','SDIO','UNKNOWN'))"),
    ("abnormal_boot_streak", "SMALLINT NULL CHECK (abnormal_boot_streak BETWEEN 0 AND 255)"),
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
