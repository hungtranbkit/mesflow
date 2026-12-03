# Release manifest: kiosk trust + login hardening (2026-12-03)

This is a public repository, so no environment names, device identifiers or credentials appear here.

## Contents and merge order (merge in this exact order; each must be green and reviewed at its exact head)

| # | PR / branch | What | Migration |
|---|---|---|---|
| 1 | #69 `agent/claude/kiosk-trust-audit` (**merged**) | Legacy ESP data/mutation routes require the kiosk's OWN `X-Kiosk-Token` | none |
| 2 | #70 `agent/claude/login-hardening` | Same-origin `/login?next`; lockout-resistant failed-login throttle (device-cookie buckets) | `0060` (concurrent partial index) |
| 3 | #74 `agent/claude/kiosk-revoke-durable` | Leaving ACTIVE clears the kiosk token; re-activation never revives one; CSRF guard on kiosk credential admin routes | `0061` (data only) |
| 4 | #76 `agent/claude/kiosk-token-observe` | `MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe\|enforce` + `kiosk_token_observations`; revoked identities refused in every mode | `0062` (table + column) |
| 5 | #72 `agent/claude/kiosk-reenroll-ui-20261203` | "Thu hồi & đăng ký lại" / "Khóa" on hardware kiosk cards | none |
| 6 | #75 `integration/kiosk-trust-20261203` | Live Playwright test of the whole flow + this manifest + read-only preflights | none |
| 7 | #73 (device details, separate lane) | after this release; its migration must be `0063` (down_revision `0062`) | `0063` |

Stacked PRs (#74 on #70, #76 on #74) are updated by merging their base after it lands; never force-pushed.

## Build and promote

One release build of the merged `main` commit at version `71.0.0.399` (`scripts/build-release.sh`). `71.0.0.398` is the version currently live, so it must never be rebuilt from this source. The `.399` image is built once and promoted by digest through LOCAL -> PRODUCTION TEST -> PRODUCTION, with no rebuilds. Production requires explicit human approval.

## Production preflight (read-only, before approval)

`scripts/preflight/kiosk_trust_20261203.sql`, run with a read-only role. Go / no-go:

- **Section 1:** the schema is at `0059`. Anything else means stop and reconcile first.
- **Sections 4 and 5:** tokenless ACTIVE hardware kiosks must be 0. If not, either re-enroll those kiosks first, or deploy with `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1` and remove it once they have tokens. Current ESP firmware always sends its token once bound.
- **Section 3:** rows that `0061` will clear. Expected small. A revoked kiosk holding a token is exactly what B8 removes.
- **Section 6:** users at 10 or more failures in the last 15 min would see 429 from unknown clients right after deploy. Expected 0.
- **Section 7:** no invalid indexes. If `0060` is interrupted, the concurrent index can be left INVALID; drop and re-run it.

## Hard rules for this release (NO-GO if violated)

- **Deploy with `MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe`.**
  - **Why:** ESP firmware treats a 403 on START/FINISH as final and DROPS the transaction. Enforcing the own-token gate before every kiosk is proven to present its own token would silently lose production work.
  - **When to switch to `enforce`:** only after a soak (at least one full shift per station), and only once `scripts/preflight/kiosk_token_enforce_gate.sql` shows:
    - section B: no rows for ACTIVE kiosks;
    - section C: no silent ACTIVE kiosks;
    - section D: no revoked-but-ACTIVE identities.
  - The switch is a config change plus restart, and needs its own human approval.
- **Do NOT set `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1`** unless preflight section 4 proves tokenless legacy hardware exists. Even then, revoked identities stay refused (#76).
- **Do NOT set `MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=1` together with the bridge.**
- **Rotation of a leaked kiosk token:** status → PENDING (UI "Thu hồi & đăng ký lại" after this release, or the console call before), then approve the code on the device's screen; the device claims. This is safe before or after the deploy; after is stronger.

## Deploy steps (human-approved)

1. Take a DB backup or checkpoint, per the standard deploy path.
2. Deploy the image. The entrypoint runs `alembic upgrade head`: `0060` builds the index CONCURRENTLY (no write lock on `audit_logs`), and `0061` runs two small UPDATEs on `kiosk_identities`.
3. Verify:
   - `/health` and `/version`;
   - the `alembic_version` row is `0062_kiosk_token_observations`, and the app runs with `MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe`;
   - the preflight shows section 3 = 0 and the index present.
4. Smoke test:
   - **Kiosk:** one bound kiosk heartbeats; its catalog refresh (`/api/kiosk/offline-snapshot`) returns 200; one offline replay, if any is queued, succeeds.
   - **Login:** admin login succeeds and sets the `mf_login_device` cookie.
   - **Kiosk-management page:** it renders the new buttons on hardware cards only.
   - **Origin/Host check:** do ONE same-origin admin write through the public URL, e.g. rename a kiosk to its current name. A 403 `CROSS_SITE_REQUEST_REFUSED` means the edge rewrites Host. In that case set `MESFLOW_TRUSTED_ADMIN_ORIGINS` to the public host, or roll back.
   - **Telemetry:** after the first kiosk heartbeat, `kiosk_token_observations` has a `/api/station/heartbeat` row for it.

- **The deploy does not rotate the leaked kiosk credential.** An identity that is ACTIVE when deployed stays ACTIVE with its token. Rotate it with the new UI after the deploy: "Thu hồi & đăng ký lại", then approve the code shown on the device. The device then claims a new token. Confirm the old token gets 403 and the new one gets 200 on the offline-snapshot route. Owner action only; the device details are in the private report.

## Rollback

Per `docs/operations/ROLLBACK.md`, downgrade the schema with the CURRENT image before swapping images:

```
alembic downgrade 0059_operation_legacy_qr_ascii_alias_index   # 0062 drops table+column, 0061 no-op, 0060 drops the index
```

Then deploy the previous image: the currently live `71.0.0.398`, source `fa8f547`, kept by digest on the target. Use no other version.

- Rollback does NOT restore cleared kiosk tokens. That is intentional, because those credentials were revoked.
- After rollback the old code again allows tokenless legacy routes and status-flip revival. Treat any kiosk revoked in between as needing re-enrollment.

## Not covered by this release

- Firmware fixes for token scoping to the OTA agent and cache binding (separate firmware PRs).
- No CSP header yet.
- The telemetry heartbeat stays identity-only.
