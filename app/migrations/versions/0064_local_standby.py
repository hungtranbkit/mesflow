"""Local Standby (ADR-002): nodes, station grants (fencing), activator PINs,
the idempotent import STAGING ledger, emergency activations (incidents),
four-eyes decisions, approved handbacks and an append-only audit trail.

Additive only: eight NEW tables, no change to any existing table or row, no
backfill. Nothing reads them unless MESFLOW_STANDBY_ENABLED=1, so an image
with this migration behaves exactly like one without it while the flag is
OFF (the default).

Downgrade is GUARDED (QA #82 I7): it never silently drops data.
- All eight tables are locked (ACCESS EXCLUSIVE, under the migration
  lock_timeout) before they are counted, so nothing can be written between
  the check and the drop.
- Empty tables (flag never used): dropped, an exact inverse of upgrade.
- Any row (node, grant, activator, activation, staged/decided event,
  decision, handback, audit): the downgrade REFUSES and the whole migration
  transaction rolls back, leaving 0064 and every row untouched.
- Explicit operator workflow (RUNBOOK RB-8): after a verified pg_dump, run the
  downgrade with MESFLOW_STANDBY_DOWNGRADE=archive. The tables (and the audit
  trigger function) are MOVED, not dropped, into a new schema
  standby_archive_<UTC timestamp>; row counts are re-checked after the move
  and any difference aborts. Nothing is ever re-imported automatically.
The preferred rollback keeps 0064 and sets MESFLOW_STANDBY_ENABLED unset (OFF).

Never stored: node tokens (only their SHA-256), PINs (only PBKDF2), raw QR
payloads (the standby sends hashes).
"""
import os
from datetime import datetime, timezone

from alembic import op
from sqlalchemy import text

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

    -- Emergency incident = one activation on one node, pinned at first import
    -- (who activated it is the four-eyes reference and cannot change later).
    CREATE TABLE IF NOT EXISTS standby_activations(
      node_id TEXT NOT NULL REFERENCES standby_nodes(node_id) ON DELETE CASCADE,
      activation_id BIGINT NOT NULL CHECK (activation_id >= 1),
      station_code TEXT NOT NULL,
      activated_by TEXT NOT NULL,
      activator_role TEXT NOT NULL,
      activated_at TIMESTAMPTZ NOT NULL,
      mode TEXT NOT NULL,
      ownership TEXT NOT NULL,
      epoch INTEGER NOT NULL,
      first_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (node_id, activation_id));

    -- Staging: import never touches business tables; only decide() applies.
    CREATE TABLE IF NOT EXISTS standby_import_events(
      event_id UUID PRIMARY KEY,
      node_id TEXT NOT NULL REFERENCES standby_nodes(node_id),
      seq BIGINT NOT NULL CHECK (seq >= 1),
      payload_hash TEXT NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
      row_hash TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
      station_code TEXT NOT NULL,
      epoch INTEGER NOT NULL,
      activation_id BIGINT NOT NULL DEFAULT 0,
      event_type TEXT NOT NULL,
      local_status TEXT NOT NULL,
      state TEXT NOT NULL CHECK (state IN ('STAGED','APPLIED','RETRY','REJECTED_ON_APPLY','LOCAL_REJECTED','DISCARDED')),
      reason_code TEXT NOT NULL DEFAULT '',
      review_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
      server_session_id BIGINT NULL,
      payload JSONB NOT NULL,
      result JSONB NOT NULL DEFAULT '{}'::jsonb,
      attempts INTEGER NOT NULL DEFAULT 0,
      received_at TIMESTAMPTZ NOT NULL,
      imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      decision_id UUID NULL,
      decided_by TEXT NOT NULL DEFAULT '',
      decided_at TIMESTAMPTZ NULL,
      decision_note TEXT NOT NULL DEFAULT '' CHECK (char_length(decision_note) <= 500),
      UNIQUE (node_id, seq));
    CREATE INDEX IF NOT EXISTS ix_standby_import_state ON standby_import_events(node_id, state);
    CREATE INDEX IF NOT EXISTS ix_standby_import_station ON standby_import_events(node_id, station_code, state);

    -- One row per four-eyes decision (apply / retry / discard), idempotent by id.
    CREATE TABLE IF NOT EXISTS standby_decisions(
      id UUID PRIMARY KEY,
      kind TEXT NOT NULL CHECK (kind IN ('APPLY','DISCARD')),
      node_id TEXT NOT NULL,
      station_code TEXT NOT NULL,
      actor TEXT NOT NULL,
      actor_role TEXT NOT NULL,
      manifest_sha256 TEXT NOT NULL,
      request_sha256 TEXT NOT NULL,
      event_ids JSONB NOT NULL,
      note TEXT NOT NULL DEFAULT '' CHECK (char_length(note) <= 500),
      result JSONB NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP);

    -- Append-only server-side audit (UPDATE/DELETE refused by trigger).
    CREATE TABLE IF NOT EXISTS standby_audit(
      id BIGSERIAL PRIMARY KEY,
      at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      actor TEXT NOT NULL,
      action TEXT NOT NULL,
      node_id TEXT NOT NULL DEFAULT '',
      station_code TEXT NOT NULL DEFAULT '',
      target TEXT NOT NULL DEFAULT '',
      detail JSONB NOT NULL DEFAULT '{}'::jsonb);
    CREATE OR REPLACE FUNCTION standby_audit_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'standby_audit is append-only'; END $$;
    DROP TRIGGER IF EXISTS trg_standby_audit_append_only ON standby_audit;
    CREATE TRIGGER trg_standby_audit_append_only BEFORE UPDATE OR DELETE ON standby_audit
      FOR EACH ROW EXECUTE FUNCTION standby_audit_append_only();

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
      activated_by TEXT NOT NULL DEFAULT '',
      requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
      state TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING','APPROVED','REJECTED')),
      decided_by TEXT NOT NULL DEFAULT '',
      decided_at TIMESTAMPTZ NULL,
      note TEXT NOT NULL DEFAULT '' CHECK (char_length(note) <= 500),
      receipt JSONB NULL);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_standby_one_pending_handback
      ON standby_handbacks(node_id, station_code) WHERE state = 'PENDING';
    """)


TABLES = ('standby_audit', 'standby_decisions', 'standby_handbacks', 'standby_import_events',
          'standby_activations', 'standby_activators', 'standby_station_grants', 'standby_nodes')


class StandbyDowngradeRefused(RuntimeError):
    """0064 holds emergency data; dropping it would lose the ledger/audit."""


def downgrade() -> None:
    mode = os.environ.get('MESFLOW_STANDBY_DOWNGRADE', '').strip().lower()
    if mode not in ('', 'archive'):
        raise StandbyDowngradeRefused(f'MESFLOW_STANDBY_DOWNGRADE={mode!r}: only "archive" is accepted')
    bind = op.get_bind()
    present = [t for t in TABLES
               if bind.execute(text('SELECT to_regclass(:t)'), {'t': 'public.' + t}).scalar() is not None]
    if present:
        # Lock first, then count: no writer can slip in between the check and the drop/move.
        bind.execute(text('LOCK TABLE ' + ', '.join(present) + ' IN ACCESS EXCLUSIVE MODE'))
    counts = {t: bind.execute(text(f'SELECT count(*) FROM {t}')).scalar() for t in present}
    nonempty = {t: n for t, n in counts.items() if n}
    if not nonempty:
        for table in TABLES:
            op.execute(f'DROP TABLE IF EXISTS {table}')
        op.execute('DROP FUNCTION IF EXISTS standby_audit_append_only()')
        return
    if mode != 'archive':
        raise StandbyDowngradeRefused(
            'refusing to drop Local Standby data (rows: ' + ', '.join(f'{t}={n}' for t, n in sorted(nonempty.items()))
            + '). Preferred rollback: keep 0064 and turn MESFLOW_STANDBY_ENABLED OFF. If the schema really must go, '
            'take and verify a pg_dump of standby_*, then rerun with MESFLOW_STANDBY_DOWNGRADE=archive '
            '(RUNBOOK RB-8). Nothing was changed.')
    schema = 'standby_archive_' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    op.execute(f'CREATE SCHEMA {schema}')
    for table in present:
        op.execute(f'ALTER TABLE {table} SET SCHEMA {schema}')
    op.execute(f'ALTER FUNCTION standby_audit_append_only() SET SCHEMA {schema}')
    moved = {t: bind.execute(text(f'SELECT count(*) FROM {schema}.{t}')).scalar() for t in present}
    if moved != counts:
        raise StandbyDowngradeRefused(f'archive verification failed: before={counts} after={moved}')
    op.execute(f"COMMENT ON SCHEMA {schema} IS 'MESFlow 0064 Local Standby data archived by downgrade; "
               f"rows={sum(counts.values())}; restore per RUNBOOK RB-8'")
