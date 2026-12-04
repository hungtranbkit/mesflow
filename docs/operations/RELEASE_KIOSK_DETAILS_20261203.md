# Release manifest: kiosk device details, PR #73 (`71.0.0.400`)

This is a public repository, so no environment names, device identifiers or credentials appear here.

## Contents

| PR | What | Migration |
|---|---|---|
| #73 `agent/claude/kiosk-details-20261203` | Device details on kiosk cards and in the kiosk-management panel, read from **authenticated** heartbeats. Accepts the ESP firmware contract (mesflow-esp32-kiosk #64) flat v1 fields: `device_details_version`, `wifi_ssid`, `mac_address`, `device_uuid`, `server_origin`, `boot_count`, `reset_reason`, `abnormal_boot_streak`. | `0063_kiosk_device_details` (down_revision `0062_kiosk_token_observations`) |

Builds on `71.0.0.399` (#69/#70/#74/#76/#72/#75, schema `0062`). Nothing from that release changes: the `MESFLOW_KIOSK_TOKEN_ENFORCEMENT` observe/enforce gate (#76) and durable revoke (#74) are untouched.

**Behaviour change:**
- A heartbeat updates the kiosk's identity, details or online state **only** when it carries this kiosk's own `X-Kiosk-Token`.
- Without that token, the kiosk still gets `200` with `details_verified:false`; only `last_unverified_heartbeat_at` moves.
- This applies in `observe` mode and under the tokenless bridge too. Such a kiosk can still scan (per #76's rules), but it shows offline:
  - **"Chưa xác thực"** if it never sent a verified heartbeat;
  - **"Dữ liệu cũ"**, then **"Mất kết nối"**, if it was verified before.

## Build and promote

- Build once from the merged `main` commit at version `71.0.0.400` with `scripts/build-release.sh`.
- `71.0.0.399` already exists (digest `sha256:2b8cc2af…e26d`, schema `0062`). Never rebuild it from this source.
- Promote the `.400` image by digest, LOCAL → PRODUCTION TEST → PRODUCTION, with no rebuilds. Production needs explicit human approval.

## Migration `0063`

- Additive only: 11 nullable columns on `kiosk_identities`. The 9 device-reported value columns each have a bounded CHECK constraint; the 2 timestamps (`details_verified_at`, `last_unverified_heartbeat_at`) are plain `TIMESTAMPTZ`. No backfill and no data rewrite; existing rows get NULL.
- Each column is a separate `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, with no default; the value columns carry an inline CHECK. There is no table rewrite. PostgreSQL checks the CHECK against the existing rows, which are all NULL, under a brief ACCESS EXCLUSIVE lock. `kiosk_identities` has one row per kiosk, so this is quick.
- No secrets are stored. All values are self-reported by the device and never used for authorization.

## Verify after deploy

- `/health` and `/version` report `71.0.0.400`.
- The `alembic_version` row is `0063_kiosk_device_details`.
- A bound kiosk heartbeat with its own token returns `details_verified:true`, and its card shows "Mới" plus RSSI.
  - ESP #64 v1 firmware also shows SSID, MAC, boot count and reset reason.
  - Older firmware shows "Không rõ" for those.
- A heartbeat without a token returns `200` with `details_verified:false`, and the kiosk is not shown online.
- `kiosk_token_observations` keeps recording heartbeats (#76 unchanged).
- The kiosk-management page has no horizontal overflow on a phone.

## Rollback

Per `docs/operations/ROLLBACK.md`, downgrade the schema with the CURRENT (`.400`) image before swapping images:

```
alembic downgrade 0062_kiosk_token_observations   # drops only the 11 nullable 0063 columns
```

Then deploy `71.0.0.399` by its digest, at schema `0062`. Rolling back further follows `RELEASE_KIOSK_TRUST_20261203.md`.

- Only device-reported detail values are lost. Tokens, revocations and observations are unaffected.

## Not covered

- Firmware rollout of ESP #64 v1 (firmware lane).
- No production deploy or device flash is part of this PR.
