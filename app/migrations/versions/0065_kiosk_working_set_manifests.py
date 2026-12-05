"""Kiosk offline working-set manifests (server-owned cache policy).

Additive only: ONE new table, no change to any existing table or row, no
backfill. Nothing reads or writes it unless a kiosk asks
``GET /api/kiosk/offline-snapshot?working_set=1``; legacy snapshot callers
behave exactly as before.

Each row records a working set the server ISSUED to one kiosk: per-kiosk
``seq``, content ``revision``, the capacity it was sized for and the ordered
(operation id, row hash) entries. That is what lets the server answer a later
sync with an exact delta instead of guessing what the device holds. Rows are
history: the application never updates or deletes them.

Downgrade is GUARDED: it drops the table only when it is empty and otherwise
REFUSES (the migration transaction rolls back), so issued history is never
silently lost.
"""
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
    if count:
        raise RuntimeError(
            f"refusing to drop kiosk_working_set_manifests: {count} issued manifest rows; "
            "keep 0065 (it is inert for legacy kiosks) or archive the table first")
    op.execute("DROP TABLE kiosk_working_set_manifests")
