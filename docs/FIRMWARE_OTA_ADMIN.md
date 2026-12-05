# Firmware & OTA approval (MESFlow admin → existing Deploy Agent OTA workflow)

A minimal admin approval step in front of the Deploy Agent's existing ESP OTA workflow.

**Unchanged:**
- **Agent:** no new OTA engine. The Agent stores the package and runs the job exactly as before
  (`/api/esp-ota/upload` → one job for explicit `kiosk_ids`).
- **Database:** no schema change.

**Inert by default:** no Agent URL or token is configured, and `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=0`.

## Page

*Điều hành → Firmware & OTA* (`?page=firmware-ota`, `static/pages/firmware-ota.js`).

- **Kiosk list:** active ESP kiosks with firmware version and readiness, and each kiosk's open/last Agent job.
- **Catalog and jobs:** the Agent firmware catalog, and jobs with each device's state
  (PENDING → DOWNLOADING → FLASHING → REBOOTING → HEALTHCHECK → SUCCESS/FAILED).
- **Approval:** choose kiosk(s) and a `.legacy-ota.zip`, run **Kiểm tra** (a dry run with no side
  effects), then re-type the version and device count and approve.
- **Cancel:** cancel a job. The Agent never interrupts a device that is already flashing.

## Authorization (existing controls)

- **Session:** the existing login session.
- **Permissions:** existing `permission_required()` with the `ota.*` permissions already seeded by
  migrations 0028/0029. `admin` passes as it does everywhere else; `super_admin` is treated the same
  way by the existing rules.

  | Route | Permission |
  |---|---|
  | `GET /api/firmware-ota/overview`, `GET /api/firmware-ota/jobs/<id>` | `ota.view` |
  | `POST /api/firmware-ota/deployments` (dry run and approval) | `ota.deploy` |
  | `POST /api/firmware-ota/jobs/<id>/cancel` | `ota.control` |

- **Same-origin:** mutations go through the existing `execution._require_same_origin_json`.
- **Agent call:** MESFlow → Agent is server-to-server, `Authorization: Bearer $MESFLOW_DEPLOY_AGENT_TOKEN`
  (the same token variable the Agent already accepts). The browser never sees the Agent URL or token.
  Agent responses are filtered to allowlisted fields; redirects are never followed (`DEPLOY_AGENT_REDIRECT_REFUSED`),
  only well-formed Agent error codes are passed on, and the token is redacted if a response ever echoes it.

## Approval gates (server-side)

1. **Package:** the Agent's legacy-ota zip shape. The manifest `sha256`/`size` must match the binary,
   the image must have the ESP magic byte and fit the OTA slot, and the `MESFLOW_FW_IDENTITY`
   version/hardware/build must agree with the manifest.
2. **Targets:** 1..`MESFLOW_FIRMWARE_OTA_MAX_TARGETS` (default 1) kiosks. Each must be ACTIVE,
   OTA-capable, online, of the same hardware model, on a strictly older version, and without an open
   Agent job.
3. **Kill switch:** `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED` (default off). The dry run still works while it is off.
4. **Typed confirmation:** the version and the device count.
5. **Instance identity:** `VERIFIED`.

## Audit (existing `AuditRepository`, `audit_logs`)

- **Where:** `entity_type='firmware_ota'`. `details_json` carries a `correlation_id` (`fwota-…`) that is
  also returned to the browser.
- **Actions:** `FIRMWARE_OTA_APPROVAL_REFUSED`, `FIRMWARE_OTA_APPROVED`, `FIRMWARE_OTA_JOB_CREATED`,
  `FIRMWARE_OTA_AGENT_FAILED`, `FIRMWARE_OTA_JOB_CANCELLED`, `FIRMWARE_OTA_CANCEL_FAILED`.
- **`APPROVED` is mandatory:** it is written before the Agent call, and if it cannot be written the
  Agent is not called.
- **Outcome rows are best-effort:** the Agent has already acted, so a failed write is logged and the
  response carries `audit_incomplete: true`.

## Configuration

These go in the target's environment file; then recreate the app container. `compose.yml` passes them
through with these defaults.

| Variable | Default | Meaning |
|---|---|---|
| `MESFLOW_DEPLOY_AGENT_OTA_URL` | empty (falls back to `MESFLOW_DEPLOY_AGENT_URL`) | Agent URL reachable from the app container. `https://…`, or `http://` only to a Docker service name, loopback, private or tailnet (100.64/10) address; no credentials/query. Anything else counts as not configured |
| `MESFLOW_DEPLOY_AGENT_TOKEN` | empty | secret; same value as on the Agent; never print it |
| `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED` | `0` | kill switch for approvals |
| `MESFLOW_FIRMWARE_OTA_MAX_TARGETS` | `1` | devices per job (1–50) |

## Rollback

| Goal | How |
|---|---|
| Stop new approvals | `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=0`, recreate app |
| Disconnect from the Agent | clear URL/token, recreate app; rotate the token on the Agent if it may have leaked |
| Withdraw access | remove `ota.deploy` / `ota.control` from roles; applies on the next request |
| Revert code | `scripts/deploy-rollback.sh <target>` to the previous digest. No migration, so the older image runs on the same schema; audit rows stay |
| Stop a running job | Cancel on the page; devices already flashing finish, or roll back on the device (ESP A/B), outside MESFlow |

The page never downgrades firmware (`VERSION_NOT_NEWER`).

## Deployment checklist (each stage needs separate owner approval)

**Before merge**
- [ ] Draft PR reviewed; CI `PostgreSQL Docker Tests` green on the head SHA.
- [ ] Release commit bumps the version with `scripts/bump-version.sh` (this PR does not bump it).

**Stage 0 — deploy inert** (no migration)
- [ ] Deploy with `scripts/deploy.sh <target> <version>` (docs/DEPLOY_ARCHITECTURE_A.md); `/api/system/ready` reports the new version.
- [ ] The page opens for an `ota.view` role and shows "Chưa cấu hình kết nối Deploy Agent"; no `firmware_ota` rows in `audit_logs`.
- [ ] `scripts/deploy-rollback.sh <target> --dry-run` names the previous digest.

**Stage 1 — read-only Agent connection** (switch stays `0`)
- [ ] Generate a token, set it on the Agent and in the MESFlow env, and check it without printing it:
  `docker exec <app> sh -c 'test -n "$MESFLOW_DEPLOY_AGENT_TOKEN" && echo TOKEN_SET'`.
- [ ] Set `MESFLOW_DEPLOY_AGENT_OTA_URL` to a URL reachable from the app container, then recreate the app.
- [ ] The page lists the firmware catalog and jobs with no Agent error (`DEPLOY_AGENT_AUTH_FAILED` = tokens differ, `DEPLOY_AGENT_UNREACHABLE` = URL/network).

**Stage 2 — dry run with the real package** (switch still `0`; the dry run needs the Stage 1 connection)
- [ ] Use the legacy package (`esp-kiosk-<ver>-<profile>.legacy-ota.zip`). The app SHA256 shown must equal the release record (5.6.19: `4405dc48…9bce`).
- [ ] The target shows `current → new` and READY; there is no Agent upload and no audit row.

**Stage 3 — one-device OTA window** (separate approval)
- [ ] The kiosk is idle: no open work session, empty offline queue. Record its current version and build.
- [ ] Set `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=1` with `MESFLOW_FIRMWARE_OTA_MAX_TARGETS=1`, recreate the app, then approve: re-type the version and `1`.
- [ ] Watch PENDING → … → SUCCESS. The next heartbeat must report the new `firmware_version`.
- [ ] Set the switch back to `0`. Keep the `correlation_id`, the Agent job id, the app SHA256 and the before/after versions.

## Tests

`tests/test_firmware_ota_unit.py` (no database; mocked Agent transport and DB) covers:
- the package validator and the Agent client;
- permissions per role, the overview, the dry run and the kill switch;
- approval with its audit sequence, unsafe targets, the typed confirmation, the target cap, a bad
  package, an unverified instance, and cross-site refusal;
- audit ordering, cancel, and the page wiring.
