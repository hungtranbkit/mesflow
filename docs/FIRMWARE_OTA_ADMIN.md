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
  Agent responses are filtered to allowlisted fields.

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
| `MESFLOW_DEPLOY_AGENT_OTA_URL` | empty (falls back to `MESFLOW_DEPLOY_AGENT_URL`) | Agent URL reachable from the app container |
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

## Tests

`tests/test_firmware_ota_unit.py` (no database; mocked Agent transport and DB) covers:
- the package validator and the Agent client;
- permissions per role, the overview, the dry run and the kill switch;
- approval with its audit sequence, unsafe targets, the typed confirmation, the target cap, a bad
  package, an unverified instance, and cross-site refusal;
- audit ordering, cancel, and the page wiring.
