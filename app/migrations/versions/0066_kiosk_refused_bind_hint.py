"""Kiosk "needs reapproval" hint: last refused bind of a known ACTIVE identity.

Additive only: two columns on kiosk_identities, no backfill, no change to any
existing column or row.

When an ACTIVE identity's /api/kiosk/connect is refused because the device did
not present its current token, the server records WHEN (at most once a minute
per identity) and how often within the 24 h hint window. The signal is
UNAUTHENTICATED (anyone who knows a public device_uuid can send it), so it is
only a hint for an admin: it never changes status, token or approval and it
expires after 24 h. It is shown only when the refusal is newer than the last
verified heartbeat AND no verified heartbeat arrived in the last 2 minutes:
a kiosk that still proves its token is never flagged by a forged refusal (the
cost is up to ~2 min of delay for a genuine one). An admin's explicit status
change clears it.

Downgrade drops both columns. They hold disposable hints, not business data,
so dropping is the exact inverse; nothing else is touched.
"""
from alembic import op

revision = "0066_kiosk_refused_bind_hint"
down_revision = "0065_kiosk_working_set"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE kiosk_identities ADD COLUMN last_refused_bind_at TIMESTAMPTZ NULL")
    op.execute("ALTER TABLE kiosk_identities ADD COLUMN refused_bind_count INTEGER NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("ALTER TABLE kiosk_identities DROP COLUMN IF EXISTS refused_bind_count")
    op.execute("ALTER TABLE kiosk_identities DROP COLUMN IF EXISTS last_refused_bind_at")
