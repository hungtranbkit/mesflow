"""Index failed-login audit rows for the per-username login throttle."""
from alembic import op

revision = "0060_audit_login_failure_index"
down_revision = "0059_operation_legacy_qr_ascii_alias_index"
branch_labels = None
depends_on = None


_INDEX = "ix_audit_logs_login_failed_actor"


def upgrade():
    # Partial index: only LOGIN_FAILED rows, so it stays tiny and never
    # touches other audit writes. Built concurrently; no rows are rewritten.
    with op.get_context().autocommit_block():
        op.execute(f"""CREATE INDEX CONCURRENTLY IF NOT EXISTS {_INDEX}
            ON audit_logs (lower(actor_username), created_at DESC)
            WHERE action='LOGIN_FAILED'""")


def downgrade():
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
