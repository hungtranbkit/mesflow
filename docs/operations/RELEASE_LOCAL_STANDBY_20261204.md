# Release manifest: Local Standby, PR #83 (`71.0.0.401`)

This is a public repository, so no environment names, device identifiers or credentials appear here.

## Contents

| PR | What | Migration |
|---|---|---|
| #83 `agent/claude/local-standby-mvp-20261203` | Main side of ADR-002 rev.2 Local Standby: signed snapshot publisher, staging-only import, four-eyes batch decisions (preview/manifest), drain/freeze handback with signed receipt, minimal admin console. **All of it is behind `MESFLOW_STANDBY_ENABLED=1`; the default is OFF and every `/api/standby/v1/*` route returns 404.** The laptop node (`standby/`) is not part of the app image. | `0064_local_standby` (down_revision `0063_kiosk_device_details`) |

Builds on `71.0.0.400` (#73, schema `0063`). With the flag OFF nothing else changes: the normal kiosk/ESP/web paths are untouched, which the regression suites check.

## Build and promote

- Build once from the merged `main` commit at version `71.0.0.401` with `scripts/build-release.sh`.
- `71.0.0.400` (schema `0063`) must not be rebuilt from this source.
- Promote by digest, LOCAL → PRODUCTION TEST → PRODUCTION, with no rebuilds, **flag OFF**. Production needs explicit human approval.
- Turning the flag ON anywhere is a separate decision (ADR-002 SB-P0-10); it also needs `MESFLOW_STANDBY_SIGNING_KEY`, `MESFLOW_STANDBY_KEY_ID` and `MESFLOW_STANDBY_SITE_ID` set for that environment only.

## Migration `0064`

- Additive only: 8 new tables (`standby_nodes`, `standby_station_grants`, `standby_activators`, `standby_activations`, `standby_import_events`, `standby_decisions`, `standby_handbacks`, `standby_audit`) and the trigger function `standby_audit_append_only`.
- No `ALTER` of an existing table, no backfill, no lock on a business table.
- With the flag OFF the tables stay empty.

## Verify after deploy

- `GET /api/system/version` reports `71.0.0.401`; `GET /api/system/ready` reports `migration_head` `0064_local_standby`.
- The `alembic_version` row is `0064_local_standby`.
- With the flag OFF: `GET /api/standby/v1/snapshot` and `/api/standby/v1/admin/console` return 404.
- Normal START/FINISH through the kiosk works as before.

## Rollback

Per `docs/operations/ROLLBACK.md`, downgrade the schema with the CURRENT (`.401`) image before swapping images:

```
alembic downgrade 0063_kiosk_device_details   # drops only the 8 standby tables + trigger function
```

Then deploy `71.0.0.400` by its digest, at schema `0063`.

- With the flag OFF the dropped tables are empty: nothing is lost.
- **If the flag was ever ON**, the tables hold the emergency ledger, decisions and audit. Back them up first (`pg_dump -t 'standby_*'`) and do not downgrade while any import event is non-terminal (`STAGED`/`RETRY`/`REJECTED_ON_APPLY`) or a handback is pending; the laptop journals are never deleted and can be re-imported idempotently.

## Not covered

- Real-laptop acceptance (SB-P0-09), turning the flag ON anywhere (SB-P0-10), ESP integration (SB-P1-03).
- No production deploy or device flash is part of this PR.
