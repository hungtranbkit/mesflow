# Firmware & OTA management (MESFlow admin web ↔ Deploy Agent)

Configuration, staged enablement and rollback: `docs/FIRMWARE_OTA_ROLLBACK_AND_CONFIG.md`.

Status: **development branch only**. Nothing is enabled by merging or deploying this code: with no
Agent URL/token the screen is read-only "not configured", and job creation stays behind
`MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=0`.

## What it does

Admin web → *Điều hành* → **Firmware & OTA** (`?page=firmware-ota`, canonical `kiosk-admin` → tab `firmware`):

- **Device inventory:** ACTIVE ESP kiosks of this instance, from `kiosk_identities` + `kiosk_status`.
  Browser kiosks (`WEB-*`) are excluded. Each row shows hardware model/profile, firmware version/build,
  OTA capability, readiness (`core/ota_readiness.evaluate_readiness`) and the device's open/last OTA job.
- **Firmware metadata:** the Deploy Agent's catalog (version, hardware, file, size, SHA256, upload
  time). The Agent's filesystem path is stripped before it leaves the MESFlow server.
- **Per-device job status:** jobs and each device's state, read live from the Agent:
  `PENDING → DOWNLOADING → FLASHING → REBOOTING → HEALTHCHECK → SUCCESS | FAILED`.
  The job itself is `RUNNING | SUCCESS | FAILED | CANCELLED`.
- **Create an OTA job:** upload a package for 1..N selected kiosks (N defaults to 1). A dry run
  ("Kiểm tra") validates everything without contacting the Agent.
- **Cancel a job:** the Agent fails devices still in `PENDING`/`DOWNLOADING` and never interrupts a
  device that is already flashing.

The Deploy Agent stays the source of truth for jobs; MESFlow stores no OTA job tables. MESFlow
records who did what in `audit_logs`.

## Supported authorization flow

```
Browser ──(MESFlow session cookie)──▶ MESFlow /api/firmware-ota/*
   1. session_policy: login + idle/absolute expiry (auth._require_valid_session)
   2. EXPLICIT RBAC grant check: RBACRepository.has_explicit_grant(role, perm)
   3. mutations: same-origin (Sec-Fetch-Site / Origin) via execution._require_same_origin_json
MESFlow ──(Authorization: Bearer $MESFLOW_DEPLOY_AGENT_TOKEN, server-to-server)──▶ Deploy Agent /api/esp-ota/*
   Agent: _ota_admin_required() / _ota_admin_token_valid()
```

- **No Agent credentials in the browser.** The browser never receives the Agent's URL, token or a
  login. `core/deploy_agent_ota.py` reads the token from the MESFlow server environment on each call.
  The token is never returned in a response, audit row or error. An Agent 401/403 surfaces only as
  `DEPLOY_AGENT_AUTH_FAILED`.
- **Shared token.** `MESFLOW_DEPLOY_AGENT_TOKEN` must hold the same value on MESFlow and on the Agent;
  the Agent also accepts `MESFLOW_OTA_PUBLISH_TOKEN`. Rotate it on both sides together.
- **Explicit RBAC.** Every route checks an exact row in `rbac_role_permissions`, with **no role
  bypass**. This differs from `permission_required()`, which lets `admin` and `super_admin` through
  without a grant:

| Route | Grants required |
|---|---|
| `GET /api/firmware-ota/overview`, `GET /api/firmware-ota/jobs/<id>` | `ota.view` |
| `POST /api/firmware-ota/deployments` (also the dry run) | `ota.firmware.manage` **and** `ota.deploy` |
| `POST /api/firmware-ota/jobs/<id>/cancel` | `ota.control` |

- **Canonical seed** (`db/repositories/rbac.py`):
  - `admin` and `manager` hold all four permissions;
  - `supervisor` holds `ota.view` only;
  - `super_admin` holds none, so it is refused until a grant is added in *Người dùng → Phân quyền*.
- **Client side.** The sidebar mirrors this with `EXPLICIT_GRANT_PAGES` in `app.js`, which checks only
  the role's real permission list. Hiding a button is UX; the server enforces everything.

## Safety gates for creating a job (server-side, in order)

1. **Permissions and same origin:** the user holds both grants, and the request is same-origin multipart.
2. **Package validation** (`core/firmware_package.validate_package`). The package must be the Agent's
   *legacy* format, `esp-kiosk-<ver>-<profile>.legacy-ota.zip` from the ESP repo's
   `scripts/build-ota-release.sh`: exactly one app `.bin` plus one `*.manifest.json`, at most 8 MiB.
   The validator also checks that:
   - the manifest `sha256` and `size` match the binary;
   - the image starts with the ESP magic byte `0xE9` and fits the 3,342,336-byte OTA slot;
   - the embedded `MESFLOW_FW_IDENTITY` version, hardware and build agree with the manifest.

   The v2 `*.ota.zip` (3 files) is refused, as the Agent would refuse it.
3. **Target count:** 1 ≤ targets ≤ `MESFLOW_FIRMWARE_OTA_MAX_TARGETS` (default **1**).
4. **Per-target checks.** Each target must be:
   - an ACTIVE ESP kiosk of this instance, with `ota_capable` and online;
   - of the same `hardware_model` as the package;
   - running a known, **strictly older** version (prevents a job the firmware's version gate would refuse);
   - without an open Agent job.
5. **Kill switch:** `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED` must be on (default **off**).
   A dry run still works while the switch is off.
6. **Typed confirmation:** the admin re-types the package version and the exact target count.
7. **Instance identity:** `instance_identity.current()` must be `VERIFIED`.

The Agent then re-checks online state, hardware, running jobs and duplicate version/hardware, and at
download time it checks device readiness again (idle, empty offline queue, healthy).

## Audit trail

`audit_logs.entity_type = 'firmware_ota'` with `source = 'ADMIN_WEB'`. One `correlation_id`
(`fwota-…`) ties together the rows of one attempt; it is also returned to the browser.

| action | when |
|---|---|
| `FIRMWARE_OTA_DEPLOY_REFUSED` | any gate refused a real (non-dry-run) attempt (`metadata.reason`, refused targets, package metadata) |
| `FIRMWARE_OTA_DEPLOY_REQUESTED` | all gates passed, just before calling the Agent (targets, package SHA256s, instance id) |
| `FIRMWARE_OTA_JOB_CREATED` | the Agent created the job (`after.job`, `after.firmware`) |
| `FIRMWARE_OTA_DEPLOY_FAILED` | the Agent refused or was unreachable (`metadata.reason`) |
| `FIRMWARE_OTA_JOB_CANCELLED` / `FIRMWARE_OTA_CANCEL_FAILED` | cancel (operator note, status before) |

The Agent call has external side effects, so it cannot share a transaction with the audit row:
- **Before the call:** the REQUESTED row is committed first and is **mandatory**. If it cannot be
  written, the request fails and the Agent is never contacted.
- **After the call:** the outcome row (JOB_CREATED / DEPLOY_FAILED / JOB_CANCELLED / CANCEL_FAILED) is
  **best-effort**. The Agent has already acted, so a failed write is logged, the response carries
  `audit_incomplete: true`, and the job is still reported (no 500 that would invite a blind retry).

## Configuration (MESFlow app container)

| Variable | Default | Meaning |
|---|---|---|
| `MESFLOW_DEPLOY_AGENT_OTA_URL` | empty (falls back to `MESFLOW_DEPLOY_AGENT_URL`) | Agent base URL, server-to-server (Docker network URL is fine) |
| `MESFLOW_DEPLOY_AGENT_TOKEN` | empty | shared OTA admin token (secret; never logged) |
| `MESFLOW_DEPLOY_AGENT_OTA_TIMEOUT_SECONDS` | 10 | per-call timeout (1–60) |
| `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED` | `0` | kill switch for job creation |
| `MESFLOW_FIRMWARE_OTA_MAX_TARGETS` | 1 | targets per job (1–50) |

`compose.yml` passes all of these through with these defaults.

## Known gaps / follow-ups

- **No cryptographic signature.** The ESP release pipeline has no signing key. MESFlow verifies
  integrity (SHA256, size) and provenance-by-content (identity marker), not authorship. A signed
  manifest (e.g. an Ed25519 key held by the release builder) is the next step.
- **Upload always creates a job.** The Agent has no "create a job from an existing catalog firmware"
  API: `/api/esp-ota/upload` stores the package and creates the job in one call. Re-using a catalog
  entry therefore means re-uploading the same package. The Agent de-duplicates identical
  version/hardware/sha256 and refuses a different binary with the same version (`VERSION_CONFLICT`).
- **No device-specific QA channel in the Agent.** Isolation today comes from the job's explicit
  `kiosk_ids`: the Agent only answers `check_update` for kiosks in a RUNNING job, and downloads require
  assignment. The target cap of 1 keeps the first real use to one device.
- **The Agent's own UI still exists.** Its web login can still upload and cancel. Restricting OTA to
  MESFlow alone needs an Agent-side change.
- **Job status is polled, not pushed.** The page refreshes every 15 s while a job is RUNNING.

## Tests
- `tests/integration/test_firmware_ota_pg.py`: PostgreSQL plus the mock Deploy Agent from
  `compose.test.yml`. It covers:
  - the real RBAC seed, including revoking a grant;
  - inventory read from `kiosk_identities`/`kiosk_status`, and the dry run writing nothing;
  - job creation with `audit_logs` rows and per-device progress, and the 2-target cap;
  - unsafe targets, cancel, an Agent refusal or outage, cross-site refusal;
  - the production-default (strict) API staying inert, and a 1.5 MB package.
- `tests/e2e/firmware-ota.spec.js`: browser + real backend + mock Agent:
  - kiosks created via bind/heartbeat;
  - dry run, refused confirmation, job creation, progress, cancel, audit;
  - a view-only supervisor.

- `tests/test_firmware_ota_unit.py` (50 tests, mocked Agent and mocked DB):
  - package validation and the client transport;
  - RBAC for every role, including `super_admin` refused and a revoked `admin` grant;
  - every safety gate, the audit sequence, cross-site refusal, cancel, and that the token never
    appears in a response or audit row.
- UI contracts updated: `tests/test_ui_inventory_contract.py` (`explicit_grant` permission kind,
  26 sidebar pages) and `tests/test_text_guide_content.py` (`firmware-ota` → guide `kiosk-management`).
