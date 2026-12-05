"""Kiosk offline working-set manifests (server-owned cache policy).

Additive only: ONE new table, no change to any existing table or row, no
backfill. Nothing reads or writes it unless a kiosk asks
``GET /api/kiosk/offline-snapshot?working_set=1``; legacy snapshot callers
behave exactly as before.

Each row records a working set the server ISSUED to one DELTA-capable kiosk
(``delta=1``): per-kiosk ``seq``, content ``revision``, capacity and the
ordered (operation id, row hash) entries, so a later sync can be answered
with an exact delta. REPLACE-only kiosks (current firmware) write nothing.
It is bounded cache bookkeeping, not business history: at most
MANIFEST_RETENTION (8) rows per kiosk are kept, older bases get a REPLACE.

Downgrade is GUARDED and never drops a non-empty table:
- empty: dropped (exact inverse of upgrade);
- rows present: REFUSES, the migration transaction rolls back;
- MESFLOW_WORKING_SET_DOWNGRADE=archive (after a verified pg_dump): the table
  is MOVED into a new schema kiosk_ws_archive_<UTC timestamp>, its row count
  re-checked, so an older image (whose entrypoint runs `alembic upgrade head`
  and cannot know 0065) can boot. Nothing is re-imported automatically.
The preferred rollback keeps 0065: it is inert unless a kiosk opts in.
"""
import os
from datetime import datetime, timezone

from alembic import op
from sqlalchemy import text

revision = "0065_kiosk_working_set"
down_revision = "0064_local_standby"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE kiosk_working_set_manifests (
            id BIGSERIAL PRIMARY KEY,
            kiosk_id TEXT NOT NULL,
            seq INTEGER NOT NULL CHECK (seq > 0),
            revision TEXT NOT NULL,
            capacity INTEGER NOT NULL CHECK (capacity > 0),
            eligible_total INTEGER NOT NULL CHECK (eligible_total >= 0),
            entries JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_kiosk_working_set_seq UNIQUE (kiosk_id, seq)
        )
    """)
    op.execute("CREATE INDEX idx_kiosk_working_set_revision ON kiosk_working_set_manifests(kiosk_id, revision)")


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(text("LOCK TABLE kiosk_working_set_manifests IN ACCESS EXCLUSIVE MODE"))
    count = conn.execute(text("SELECT count(*) FROM kiosk_working_set_manifests")).scalar()
    if not count:
        op.execute("DROP TABLE kiosk_working_set_manifests")
        return
    if os.environ.get("MESFLOW_WORKING_SET_DOWNGRADE", "") != "archive":
        raise RuntimeError(
            f"refusing to drop kiosk_working_set_manifests: {count} manifest rows; keep 0065 "
            "(inert for legacy kiosks) or rerun with MESFLOW_WORKING_SET_DOWNGRADE=archive")
    schema = "kiosk_ws_archive_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    conn.execute(text(f'ALTER TABLE kiosk_working_set_manifests SET SCHEMA "{schema}"'))
    moved = conn.execute(text(f'SELECT count(*) FROM "{schema}".kiosk_working_set_manifests')).scalar()
    if moved != count:
        raise RuntimeError(f"archive count mismatch {moved} != {count}; aborting")
