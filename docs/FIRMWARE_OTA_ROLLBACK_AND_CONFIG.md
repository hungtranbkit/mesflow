# Firmware & OTA — configuration, staged enablement and rollback

Companion to `docs/FIRMWARE_OTA_ADMIN.md` (design, authorization flow, gates, audit).
Nothing in this document has been executed against a real target. Every step that
touches a real target or a real kiosk needs explicit owner approval at the time.

## 1. What a deploy of this code changes

| Area | Change | Effect when merged/deployed as-is |
|---|---|---|
| Code | new blueprint `/api/firmware-ota/*`, page `firmware-ota`, `RBACRepository.has_explicit_grant` | page visible to roles with `ota.view`; read-only "chưa cấu hình" banner |
| Database | **none** (no migration, no new table; audit rows go to existing `audit_logs`) | — |
| RBAC seed | **unchanged** (`ota.*` grants already existed since migrations 0028/0029) | admin/manager/supervisor already hold the grants the page uses |
| `compose.yml` | passes 4 variables with inert defaults | URL/token empty → no Agent calls; switch `0` → no job creation |
| Deploy Agent | **unchanged** | — |

**Inert by default:** with the defaults, no request leaves MESFlow toward the Agent, and job creation is
refused (`OTA_DEPLOY_DISABLED` / `DEPLOY_AGENT_NOT_CONFIGURED`).

## 2. Configuration reference

Set these in the target's environment file, the one read by its `compose.yml` (e.g. `/opt/mesflow/.env`).
Then recreate the app container: a restart re-reads the environment, a rebuild is not needed.

| Variable | Default | Values / notes |
|---|---|---|
| `MESFLOW_DEPLOY_AGENT_OTA_URL` | empty → falls back to `MESFLOW_DEPLOY_AGENT_URL` | Agent base URL **reachable from the MESFlow container** (Docker-network or loopback-bridge URL, e.g. `http://deploy-agent:8090`); not the browser URL |
| `MESFLOW_DEPLOY_AGENT_TOKEN` | empty | **Secret.** Must equal the Agent's `MESFLOW_DEPLOY_AGENT_TOKEN` (or `MESFLOW_OTA_PUBLISH_TOKEN`). Generate: `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'` |
| `MESFLOW_DEPLOY_AGENT_OTA_TIMEOUT_SECONDS` | `10` | 1–60 (not passed by compose.yml; add only if needed) |
| `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED` | `0` | `1` enables job creation. Keep `0` except during an approved OTA window |
| `MESFLOW_FIRMWARE_OTA_MAX_TARGETS` | `1` | 1–50 devices per job |

### Secret handling

- **Never print the token:** not in shell history, chat, tickets or logs. To check that it is set without
  printing it:
  `docker exec <app> sh -c 'test -n "$MESFLOW_DEPLOY_AGENT_TOKEN" && echo TOKEN_SET || echo TOKEN_MISSING'`.
- **Rotation:**
  1. Write the new value on the Agent and on MESFlow.
  2. Restart the Agent (use its safe-restart procedure if one exists on that host), then recreate the
     MESFlow app container.
  3. Until both sides match, the page shows `DEPLOY_AGENT_AUTH_FAILED` and creates nothing.
- **Shared token:** the Agent's token also authorizes its other OTA admin routes. Treat it like an admin
  password.

### RBAC (no restart needed; changes apply on the next request)

*Người dùng → Phân quyền* or `PUT /api/roles/<role>/permissions`.

| Permission | Allows |
|---|---|
| `ota.view` | page, inventory, firmware catalog, job status |
| `ota.firmware.manage` **+** `ota.deploy` | dry run and job creation |
| `ota.control` | cancel a job |

There is no admin/super_admin bypass: removing a grant from `admin` really removes it.

## 3. Staged enablement (each stage needs owner approval)

### Stage 0 — merged/deployed, inert

- **Check:**
  - `/api/system/ready` reports the new version;
  - the page opens for an `ota.view` role with the banner "Chưa cấu hình kết nối Deploy Agent";
  - `audit_logs` has no `firmware_ota` rows.

### Stage 1 — read-only connection

- **Do:** set `MESFLOW_DEPLOY_AGENT_OTA_URL` and `MESFLOW_DEPLOY_AGENT_TOKEN`, keep the switch at `0`,
  and recreate the app.
- **Check:**
  - the page lists the Agent's firmware catalog and jobs;
  - `agent_error` is null;
  - the Agent's access log shows `X-Deploy-Client: mesflow-firmware-ota` GETs only.
- **If `DEPLOY_AGENT_UNREACHABLE`:** fix the URL or network, from inside the app container.
- **If `DEPLOY_AGENT_AUTH_FAILED`:** the tokens differ.

### Stage 2 — dry run with the real package (still switch `0`)

- **Do:**
  1. Select one kiosk, for example B81F.
  2. Choose `esp-kiosk-<ver>-es3c28p-n16r8-m910-gm65uart1.legacy-ota.zip`.
  3. Run "Kiểm tra".
- **Check:**
  - the app SHA256 equals the release's recorded SHA (for 5.6.19: `4405dc48…9bce`);
  - the target shows `5.6.18 → 5.6.19`;
  - the readiness reason is READY;
  - no Agent upload happened, and no audit row was written.

### Stage 3 — one-device OTA window

- **Before:**
  - Confirm the kiosk is idle, with no open work session and an empty offline queue.
  - Confirm the device's A/B rollback path. The firmware boots the new slot and rolls back if the
    post-update health check fails; that is device behaviour, outside MESFlow.
  - Record its current version and build.
- **Do:**
  1. Set `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=1`, keep `MESFLOW_FIRMWARE_OTA_MAX_TARGETS=1`, recreate the app.
  2. Create the job (re-type the version and `1`).
  3. Watch PENDING → DOWNLOADING → FLASHING → REBOOTING → HEALTHCHECK → SUCCESS.
  4. Confirm the kiosk's next heartbeat reports the new `firmware_version`.
- **Afterwards:** set the switch back to `0` and recreate the app. Fleet use (cap above 1) is a separate decision.
- **Evidence to keep:** `correlation_id`, Agent `job_id`, app SHA256, and before/after heartbeat versions.
  Query: `SELECT action,correlation_id,created_at FROM audit_logs WHERE entity_type='firmware_ota' ORDER BY id DESC LIMIT 20;`

## 4. Rollback

Pick the smallest level that resolves the problem. Levels 1–3 need no image change.

| Level | When | How | Time to effect |
|---|---|---|---|
| **0. Stop an in-flight job** | a job must not continue | "Huỷ job" on the page, or `POST /api/firmware-ota/jobs/<id>/cancel`. Devices still PENDING/DOWNLOADING become FAILED `JOB_CANCELLED`; a device already FLASHING is **not** interrupted (by Agent design) and finishes or rolls back on its own | immediate |
| **1. Stop new jobs** | anything unexpected | `MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED=0`, recreate app | one container recreate |
| **2. Disconnect from the Agent** | Agent misbehaving / token suspected leaked | clear `MESFLOW_DEPLOY_AGENT_TOKEN` (and URL), recreate app; **rotate the token on the Agent** if a leak is suspected | one container recreate |
| **3. Hide the feature** | access must be withdrawn now | remove `ota.*` grants from the roles (no restart) | next request |
| **4. Revert the code** | defect in the page/API itself | `scripts/deploy-rollback.sh <target>` to the previous digest (dry run first: `--dry-run`). **Schema-safe:** this change has no migration, so the previous image runs on the same schema. The 4 extra compose variables are ignored by the older image. Audit rows already written stay (historical, harmless) | one app recreate |
| **5. Revert the merge** | permanently withdraw | `git revert -m 1 <merge-commit>` on main, then a normal release | release cycle |

### Not covered by MESFlow rollback: the device firmware

- **No downgrades:** this page never downgrades. `VERSION_NOT_NEWER` refuses same or older versions by
  design, and the firmware's own version gate refuses them too.
- **How a kiosk returns to the old firmware:**
  - automatically, through the ESP A/B rollback if the new image fails its boot health check;
  - otherwise, only through the separately approved USB/serial procedure for that device.

  Neither is triggered from MESFlow.

## 5. Verification commands (read-only)

```sh
# version/health of the running app
curl -fsS <mesflow>/api/system/ready
# token present inside the app container, without printing it
docker exec <app> sh -c 'test -n "$MESFLOW_DEPLOY_AGENT_TOKEN" && echo TOKEN_SET || echo TOKEN_MISSING'
# switch state
docker exec <app> sh -c 'echo "deploy_enabled=${MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED:-0} max_targets=${MESFLOW_FIRMWARE_OTA_MAX_TARGETS:-1}"'
# OTA audit trail
psql "$DATABASE_URL" -c "SELECT id,action,actor_username,correlation_id,created_at FROM audit_logs WHERE entity_type='firmware_ota' ORDER BY id DESC LIMIT 20"
```

## 6. Test environment (CI and local)

`compose.test.yml` runs `mock-deploy-agent` (`tests/fixtures/mock_deploy_agent.py`, stdlib, no device
connection).

- **`mesflow-test-api`** points at the mock, with the switch on and the cap at 2.
- **`mesflow-test-api-strict`** keeps production defaults, which proves the inert state.
- **Tests:**
  - `tests/integration/test_firmware_ota_pg.py` (PostgreSQL + mock Agent);
  - `tests/e2e/firmware-ota.spec.js` (browser + real backend + mock Agent);
  - `tests/test_firmware_ota_unit.py` (no database).
- **Run:** `scripts/test/docker-test.sh` runs all of them, as CI does.
- **On a host whose Docker address pool is exhausted:** use an explicit-subnet override:
  `docker compose -p <name> -f compose.test.yml -f <override with networks.default.ipam.config[0].subnet>`.
