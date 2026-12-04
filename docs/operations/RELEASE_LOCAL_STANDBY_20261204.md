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

**Preferred: keep `.401` and schema `0064`, set the flag OFF** (unset `MESFLOW_STANDBY_ENABLED`). 0064 is additive, and with the flag OFF every standby route is 404.

The `.400` image cannot start on a `0064` database. Its entrypoint runs `alembic upgrade head` and cannot locate revision `0064` (covered by the test `test_older_image_cannot_boot_on_0064_so_rollback_is_flag_off`). So "roll back the image, keep the schema" is not an option.

**Only if `.400` is truly required**, follow `standby/docs/RUNBOOK.md` RB-8. In short:
1. Flag OFF; every station handed back; no `STAGED`/`RETRY`/`REJECTED_ON_APPLY` events.
2. `pg_dump -Fc -t 'standby_*'`, then verify it with `pg_restore -l`.
3. With the CURRENT (`.401`) image:
   ```
   alembic downgrade 0063_kiosk_device_details
   ```
   - **Empty tables:** dropped (exact inverse of the upgrade).
   - **Any row:** the downgrade **refuses** and changes nothing; the transaction rolls back. All 8 tables are locked before counting.
   - **Archive:** after a verified dump, `MESFLOW_STANDBY_DOWNGRADE=archive` moves the tables into `standby_archive_<UTC>` instead of dropping them. Row counts are re-verified. Any other value is refused.
4. Deploy `71.0.0.400` by its digest, at schema `0063`.

Laptop journals are never deleted, but events the node already saw as `STAGED` are **not** re-sent automatically. Nothing is re-imported silently; that is why the downgrade refuses while data exists. Restore from the archive schema or the dump (RB-8 step 6).

## Not covered

- Real-laptop acceptance (SB-P0-09), turning the flag ON anywhere (SB-P0-10), ESP integration (SB-P1-03).
- No production deploy or device flash is part of this PR.
