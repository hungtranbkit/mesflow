"""Scope kiosk_client_events idempotency to the authenticated kiosk identity.

PROBLEM. client_event_id is chosen by the device and is only unique per device:
firmware builds it as ``<DEVICE_ID>-<local counter>``. Two physical boards that
carry the same DEVICE_ID label (production 2026-12-05: Máy 1 and Máy 2 both
``ESP32-KIOSK-001``) send the same ids for different work. The table enforced
UNIQUE(client_event_id) across ALL kiosks, so the second board's genuine START
was refused as IDEMPOTENCY_PAYLOAD_CONFLICT (shown on the LCD as
"BI TU CHOI - PO CHUA/DA XONG") and its offline queue lost that event.

FIX. Replace the global UNIQUE(client_event_id) with UNIQUE(kiosk_id,
client_event_id). kiosk_id is the authenticated identity's immutable
device_uuid (never the display label). The existing UNIQUE(kiosk_id,
local_sequence) already scoped ordering the same way.

Data: no row is changed, renumbered or deleted. Every existing row already
satisfies the narrower constraint (the global one implied it), so upgrade is a
pure constraint swap.

Downgrade restores the global constraint only if no client_event_id is shared
by two kiosks; otherwise it refuses, because recreating it would require
deleting a real device's event.
"""
from alembic import op

revision = "0067_kiosk_client_event_scope"
down_revision = "0066_kiosk_refused_bind_hint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE kiosk_client_events
                  ADD CONSTRAINT uq_kiosk_client_event_identity UNIQUE (kiosk_id, client_event_id)""")
    op.execute("ALTER TABLE kiosk_client_events DROP CONSTRAINT IF EXISTS kiosk_client_events_client_event_id_key")


def downgrade() -> None:
    op.execute("""DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM kiosk_client_events GROUP BY client_event_id HAVING COUNT(*) > 1) THEN
        RAISE EXCEPTION 'cannot downgrade 0067: a client_event_id is shared by two kiosks; restoring the global UNIQUE would require deleting a real event';
      END IF;
    END $$""")
    op.execute("""ALTER TABLE kiosk_client_events
                  ADD CONSTRAINT kiosk_client_events_client_event_id_key UNIQUE (client_event_id)""")
    op.execute("ALTER TABLE kiosk_client_events DROP CONSTRAINT IF EXISTS uq_kiosk_client_event_identity")
