"""Per-device evidence for kiosk token enforcement (observe -> enforce).

One row per (device_uuid, route, reason, outcome): reason ok|missing|mismatch,
outcome telemetry|refused|allowed_observe|allowed_bridge, a hit counter and
first/last seen. Outcome is part of the key, so a refusal is never hidden by a
later allow. Gated-route rows count every request; heartbeat telemetry rows
are sampled (at most one write per key per minute). Rows exist only for already-known identities, so the
table is bounded by fleet size x routes x 3.

Also adds kiosk_identities.credential_revoked_at: set when an admin status
change revokes a credential (B8), cleared by every credential issue path.
Token-gated routes refuse a revoked identity in every mode, so neither the
tokenless bridge nor observe mode reopens it by device_uuid. Backfill: rows
already DISABLED, or PENDING with a station (previously bound), count as
revoked -- the same "previously bound" rule USB provisioning uses.
"""
from alembic import op

revision = "0062_kiosk_token_observations"
down_revision = "0061_kiosk_inactive_no_token"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE IF NOT EXISTS kiosk_token_observations(
        device_uuid TEXT NOT NULL,
        route TEXT NOT NULL,
        reason TEXT NOT NULL CHECK (reason IN ('ok','missing','mismatch')),
        outcome TEXT NOT NULL CHECK (outcome IN ('telemetry','refused','allowed_observe','allowed_bridge')),
        hits BIGINT NOT NULL DEFAULT 0,
        first_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (device_uuid, route, reason, outcome))""")
    op.execute("ALTER TABLE kiosk_identities ADD COLUMN IF NOT EXISTS credential_revoked_at TIMESTAMPTZ NULL")
    op.execute("UPDATE kiosk_identities SET credential_revoked_at=CURRENT_TIMESTAMP "
               "WHERE credential_revoked_at IS NULL AND (status='DISABLED' OR (status='PENDING' AND station_id IS NOT NULL))")


def downgrade():
    op.execute("ALTER TABLE kiosk_identities DROP COLUMN IF EXISTS credential_revoked_at")
    op.execute("DROP TABLE IF EXISTS kiosk_token_observations")
