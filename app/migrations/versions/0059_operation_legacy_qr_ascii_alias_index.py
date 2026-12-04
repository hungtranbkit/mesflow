"""Index the exact printable-ASCII projection used for damaged legacy QR."""
from alembic import op

revision = "0059_operation_legacy_qr_ascii_alias_index"
down_revision = "0058_kiosk_usb_provisioning"
branch_labels = None
depends_on = None


_INDEX = "ix_operations_legacy_qr_ascii_alias"


def upgrade():
    # Avoid blocking normal operation writes while the index is built. This is
    # an expression index only; it neither rewrites QR values nor business rows.
    with op.get_context().autocommit_block():
        op.execute(f"""CREATE INDEX CONCURRENTLY IF NOT EXISTS {_INDEX}
            ON operations (upper(regexp_replace(qr, '[^ -~]', '', 'g')))
            WHERE left(upper(qr),6)='WF|OP|' AND qr ~ '[^ -~]'""")


def downgrade():
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
