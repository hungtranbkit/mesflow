# Release manifest: kiosk trust + login hardening (2026-12-03)

This is a public repository, so no environment names, device identifiers or credentials appear here.

## Contents and merge order (merge in this exact order; each must be green first)

| # | PR / branch | What | Migration |
|---|---|---|---|
| 1 | #69 `agent/claude/kiosk-trust-audit` | Legacy ESP data/mutation routes require the kiosk's OWN `X-Kiosk-Token` | none |
| 2 | #70 `agent/claude/login-hardening` | Same-origin `/login?next`; lockout-resistant failed-login throttle (device-cookie buckets) | `0060` (concurrent partial index) |
| 3 | B8 `agent/claude/kiosk-revoke-durable` (stacked on #70) | Leaving ACTIVE clears the kiosk token; re-activation never revives one; CSRF guard on kiosk credential admin routes | `0061` (data only) |
| 4 | #72 `agent/claude/kiosk-reenroll-ui-20261203` | "Thu hồi & đăng ký lại" / "Khóa" on hardware kiosk cards | none |
| 5 | `integration/kiosk-trust-20261203` | Live Playwright test of the whole flow + this manifest + read-only preflight | none |

#69 and #70 both add a section at the top of `PROJECT_CONTEXT.md` and a block in `core/config.py`; resolve by keeping both (the integration branch shows the resolution).

## Build and promote

One release build of the merged `main` commit (`scripts/build-release.sh`, new version number), promoted by digest through LOCAL -> PRODUCTION TEST -> PRODUCTION. Production requires explicit human approval. No rebuilds.

## Production preflight (read-only, before approval)

`scripts/preflight/kiosk_trust_20261203.sql`, run with a read-only role. Go / no-go:

- **Section 1:** the schema is at `0059`. Anything else means stop and reconcile first.
- **Sections 4 and 5:** tokenless ACTIVE hardware kiosks must be 0. If not, either re-enroll those kiosks first, or deploy with `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1` and remove it once they have tokens. Current ESP firmware always sends its token once bound.
- **Section 3:** rows that `0061` will clear. Expected small. A revoked kiosk holding a token is exactly what B8 removes.
- **Section 6:** users at 10 or more failures in the last 15 min would see 429 from unknown clients right after deploy. Expected 0.
- **Section 7:** no invalid indexes. If `0060` is interrupted, the concurrent index can be left INVALID; drop and re-run it.

## Deploy steps (human-approved)

1. Take a DB backup or checkpoint, per the standard deploy path.
2. Deploy the image. The entrypoint runs `alembic upgrade head`: `0060` builds the index CONCURRENTLY (no write lock on `audit_logs`), and `0061` runs two small UPDATEs on `kiosk_identities`.
3. Verify:
   - `/health` and `/version`;
   - the `alembic_version` row is `0061_kiosk_inactive_no_token`;
   - the preflight shows section 3 = 0 and the index present.
4. Smoke test:
   - **Kiosk:** one bound kiosk heartbeats; its catalog refresh (`/api/kiosk/offline-snapshot`) returns 200; one offline replay, if any is queued, succeeds.
   - **Login:** admin login succeeds and sets the `mf_login_device` cookie.
   - **Kiosk-management page:** it renders the new buttons on hardware cards only.

## Rollback

Per `docs/operations/ROLLBACK.md`, downgrade the schema with the CURRENT image before swapping images:

```
alembic downgrade 0059_operation_legacy_qr_ascii_alias_index   # 0061 no-op, 0060 drops the index
```

Then deploy the previous image digest.

- Rollback does NOT restore cleared kiosk tokens. That is intentional, because those credentials were revoked.
- After rollback the old code again allows tokenless legacy routes and status-flip revival. Treat any kiosk revoked in between as needing re-enrollment.

## Not covered by this release

- Firmware fixes for token scoping to the OTA agent and cache binding (separate firmware PRs).
- No CSP header yet.
- The telemetry heartbeat stays identity-only.
