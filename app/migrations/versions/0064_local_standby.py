"""Local Standby (ADR-002): nodes, station grants (fencing), activator PINs,
the idempotent import ledger and approved handbacks.

Additive only: five NEW tables, no change to any existing table or row, no
backfill. Nothing reads them unless MESFLOW_STANDBY_ENABLED=1, so an image
with this migration behaves exactly like one without it while the flag is
OFF (the default). Downgrade drops only these tables.

Never stored: node tokens (only their SHA-256), PINs (only PBKDF2), raw QR
payloads (the standby sends hashes).
"""
from alembic import op

revision = "0064_local_standby"
down_revision = "0063_kiosk_device_details"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS standby_nodes(
      node_id TEXT PRIMARY KEY CHECK (node_id ~ '^[a-z0-9][a-z0-9-]{2,62}$'),
      name TEXT NOT NULL DEFAULT '' CHECK (char_length(name) <= 120),
      token_sha256 TEXT NOT NULL UNIQUE CHECK (token_sha256 ~ '^[0-9a-f]{64}$'),
      created_by TEXT NOT NULL DEFAULT '',
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      revoked_at TIMESTAMPTZ NULL);

    CREATE TABLE IF NOT EXISTS standby_station_grants(
      id BIGSERIAL PRIMARY KEY,
      node_id TEXT NOT NULL REFERENCES standby_nodes(node_id),
      station_id BIGINT NOT NULL REFERENCES stations(id),
      epoch INTEGER NOT NULL CHECK (epoch >= 1),
      valid_until TIMESTAMPTZ NOT NULL,
      created_by TEXT NOT NULL DEFAULT '',
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      revoked_at TIMESTAMPTZ NULL,
      revoked_by TEXT NOT NULL DEFAULT '',
      revoke_reason TEXT NOT NULL DEFAULT '' CHECK (char_length(revoke_reason) <= 300),
      UNIQUE (station_id, epoch));
    -- single writer: at most one live grant per station, across all nodes
    CREATE UNIQUE INDEX IF NOT EXISTS uq_standby_one_live_grant_per_station
      ON standby_station_grants(station_id) WHERE revoked_at IS NULL;

    CREATE TABLE IF NOT EXISTS standby_activators(
      user_id BIGINT PRIMARY KEY REFERENCES users(id),
      pin_kdf JSONB NOT NULL,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      revoked_at TIMESTAMPTZ NULL);

    CREATE TABLE IF NOT EXISTS standby_import_events(
      event_id UUID PRIMARY KEY,
      node_id TEXT NOT NULL REFERENCES standby_nodes(node_id),
      seq BIGINT NOT NULL CHECK (seq >= 1),
      payload_hash TEXT NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
      row_hash TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
      station_code TEXT NOT NULL,
      epoch INTEGER NOT NULL,
      event_type TEXT NOT NULL,
      local_status TEXT NOT NULL,
      state TEXT NOT NULL CHECK (state IN ('APPLIED','QUARANTINED','RETRY','LOCAL_REJECTED','DISCARDED')),
      reason_code TEXT NOT NULL DEFAULT '',
      server_session_id BIGINT NULL,
      payload JSONB NOT NULL,
      result JSONB NOT NULL DEFAULT '{}'::jsonb,
      attempts INTEGER NOT NULL DEFAULT 1,
      received_at TIMESTAMPTZ NOT NULL,
      imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      resolved_by TEXT NOT NULL DEFAULT '',
      resolved_at TIMESTAMPTZ NULL,
      resolution_note TEXT NOT NULL DEFAULT '' CHECK (char_length(resolution_note) <= 500),
      UNIQUE (node_id, seq));
    CREATE INDEX IF NOT EXISTS ix_standby_import_state ON standby_import_events(node_id, state);

    CREATE TABLE IF NOT EXISTS standby_handbacks(
      id UUID PRIMARY KEY,
      node_id TEXT NOT NULL REFERENCES standby_nodes(node_id),
      station_code TEXT NOT NULL,
      activation_id BIGINT NOT NULL,
      epoch INTEGER NOT NULL,
      max_seq BIGINT NOT NULL,
      event_count BIGINT NOT NULL,
      last_row_hash TEXT NOT NULL,
      requested_by TEXT NOT NULL DEFAULT '',
      requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      state TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING','APPROVED','REJECTED')),
      decided_by TEXT NOT NULL DEFAULT '',
      decided_at TIMESTAMPTZ NULL,
      note TEXT NOT NULL DEFAULT '' CHECK (char_length(note) <= 500),
      receipt JSONB NULL);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_standby_one_pending_handback
      ON standby_handbacks(node_id, station_code) WHERE state = 'PENDING';
    """)


def downgrade() -> None:
    for table in ('standby_handbacks', 'standby_import_events', 'standby_activators',
                  'standby_station_grants', 'standby_nodes'):
        op.execute(f'DROP TABLE IF EXISTS {table}')
