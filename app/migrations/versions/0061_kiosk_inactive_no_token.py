"""Revoked kiosks hold no credential (2026-12-03 trust-boundary audit, B8).

Before: moving a kiosk to PENDING/DISABLED kept token_hash, so a later
status change back to ACTIVE silently revived the old -- possibly leaked --
token. The application now clears it on every move out of ACTIVE; this
migration clears hashes already sitting on non-ACTIVE rows (and approval
windows left open on rows that are no longer PENDING). No CHECK constraint:
existing defence-in-depth tests deliberately model legacy non-ACTIVE rows
that still carry a hash; the application never writes one and re-activation
via status always drops it.

Data note: the UPDATE is intentionally irreversible. downgrade() is a no-op;
a cleared hash belonged to a revoked credential and must never come back.
"""
from alembic import op

revision = "0061_kiosk_inactive_no_token"
down_revision = "0060_audit_login_failure_index"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE kiosk_identities SET token_hash='', updated_at=CURRENT_TIMESTAMP "
               "WHERE status<>'ACTIVE' AND token_hash<>''")
    op.execute("UPDATE kiosk_identities SET enroll_approved_until=NULL, enroll_station_id=NULL "
               "WHERE status<>'PENDING' AND (enroll_approved_until IS NOT NULL OR enroll_station_id IS NOT NULL)")


def downgrade():
    # Data-only migration; revoked credentials are never restored.
    pass
