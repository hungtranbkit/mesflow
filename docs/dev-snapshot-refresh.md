# DEV snapshot refresh: sanitize and verify employee badge QR

Issue: mesflow#64. The DEV snapshot of 2026-12-01 (`mesflow_snapshot_dev_20261201`)
was sanitized by an inline psql heredoc that set `employees.qr='DEV-WORKER-'||id`.
It had no `WF|EMP|` prefix. The labels page printed it as is, the ESP offline
catalogue cached it as is, and kiosks rejected every badge with `UNKNOWN_QR`.
The heredoc was never committed. It is now codified in
`scripts/dev-snapshot/sanitize-dev-snapshot.sql`, with the badge fixed.

## Files

| File | Role |
|---|---|
| `scripts/dev-snapshot/sanitize-dev-snapshot.sql` | The sanitizer. Writes `qr='WF|EMP|'||employee_no` after the `DEV-NNNNN` rewrite and keeps a single active `admin` with an unusable hash. No psql variables and no copied credentials. Ends with an assertion that aborts the transaction on any non-canonical badge. |
| `scripts/dev-snapshot/sanitize-and-verify.sh` | Runs the sanitizer in one transaction, then the guard. It refuses any container that is not named as a snapshot staging container. `--verify-only` runs only the read-only guard. |
| `python -m mesflow.cli verify-snapshot-employee-qr [--require-all-synthetic] [--json]` | A read-only guard. It compares the stored `qr`, the printed label payload, the kiosk offline catalogue and `resolve_employee_id`. Exit 0 = PASS, 2 = FAIL. |

## Refresh order

1. Take a read-only `pg_dump` of the source and restore it into a disposable staging
   container whose name contains `snapshot-stage`. Use a tmpfs data dir and `--network none` where possible.
2. Run `scripts/dev-snapshot/sanitize-and-verify.sh <stage-container> <db> <user> <app-image-with-guard>`
   with `PGPASSWORD` set in the environment. Continue only on `SNAPSHOT_EMPLOYEE_QR=PASS`, exit 0.
3. `pg_dump` and encrypt the staging DB, then destroy the staging container.
4. Restore the archive into a new DEV database.
5. **Before activation** (pointing `DATABASE_URL` at it): run
   `sanitize-and-verify.sh --verify-only <dev-pg-container> <new-db> <user> <image>`. It must PASS.
6. Run `python -m mesflow.cli reset-password admin` for the DEV admin.

The guard runs the image with `--entrypoint python`, so migrations and seeds from the
image entrypoint never run against the snapshot. It needs an image built from a
commit that contains this guard. Images up to `.398` (`b7e1923`) do not have it.

## Rules the guard enforces

- **Synthetic rows** (`employee_no ~ ^DEV-\d{5}$` or `qr ~* ^DEV-WORKER-\d+$`) fail unless all four
  views are exactly `WF|EMP|<employee_no>`.
- **Genuine rows** are never rewritten. A non-canonical legacy badge is only a warning, because a
  printed card may still work. With `--require-all-synthetic` (snapshot mode) any genuine row
  fails, because a sanitized snapshot must not contain real employees.
- A badge that resolves to more than one active employee fails in snapshot mode and is a warning otherwise.
- An empty employee table is not a PASS.

Firmware prefix rules are unchanged, and production is not touched. Do not force an offline catalogue
refresh on a kiosk to "test" this; see the separate catalog-fetch WDT issue hungtranbkit/mesflow-esp32-kiosk#46.
