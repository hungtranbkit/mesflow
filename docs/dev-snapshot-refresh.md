# DEV snapshot refresh: sanitize, verify and activate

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
| `python -m mesflow.cli verify-dev-snapshot [--activation] [--source-instance-id=<uuid>] [--json]` | A read-only preflight the wrapper runs. It covers the employee badge guard (snapshot mode), operation QR lookup (OPID, plus legacy and Unicode such as PO6391; a mis-map fails), exactly one active `admin`, and instance isolation. `--activation` also requires identity `VERIFIED` and a real admin password. It never writes, and never calls `instance_identity.current()`, which binds on first read. Exit 2 = FAIL. |
| `scripts/dev-snapshot/activate-dev-snapshot.sh` | The only supported way to point DEV at a new snapshot: activation gate first, then the compose `DATABASE_URL` switch; no restart. |
| `python -m mesflow.cli verify-snapshot-employee-qr [--require-all-synthetic] [--json]` | A read-only guard. It compares the stored `qr`, the printed label payload, the kiosk offline catalogue and `resolve_employee_id`. Exit 0 = PASS, 2 = FAIL. |

## Refresh order

1. Take a read-only `pg_dump` of the source and restore it into a disposable staging
   container whose name contains `snapshot-stage`. Use a tmpfs data dir and `--network none` where possible.
2. Run `scripts/dev-snapshot/sanitize-and-verify.sh <stage-container> <db> <user> <app-image-with-guard>`
   with `PGPASSWORD` set. Continue only on `DEV_SNAPSHOT_PREFLIGHT=PASS`, exit 0, and note the
   printed `SOURCE_INSTANCE_ID`.
3. `pg_dump` and encrypt the staging DB, then destroy the staging container.
4. Restore the archive into a **new** DEV database. Do not overwrite the working one.
5. With the DEV install's own `MESFLOW_INSTANCE_SECRET` (unique, never the source's):
   `python -m mesflow.core.instance_identity new-install`. Then run
   `python -m mesflow.cli reset-password admin`; the password is read from stdin and never echoed.
   The sanitizer leaves the clone deliberately unverified, so kiosk approval and OTA fail closed until this step.
6. **Activation gate and switch:** `PGPASSWORD=… MESFLOW_INSTANCE_SECRET=… SOURCE_INSTANCE_ID=… scripts/dev-snapshot/activate-dev-snapshot.sh <dev-pg-container> <new-db> <user> <image> <compose.dev.yml>`.
   It runs `sanitize-and-verify.sh --verify-only` and only on PASS rewrites the database name in
   `DATABASE_URL`/`WORKSHOP_DATABASE_URL`, after a timestamped backup of the compose file. It refuses a
   missing `SOURCE_INSTANCE_ID`, the already active database, or a name that is not
   `mesflow_snapshot_dev_YYYYMMDD[_tag]`. It never restarts anything. It prints the restart command; run it when
   no ESP soak is in progress. Do not edit `DATABASE_URL` by hand.
   The script needs GNU sed/grep (Linux). It needs exactly one `DATABASE_URL` and one `WORKSHOP_DATABASE_URL` in mapping form, naming the same database;
   quoted values and `?params` are fine. The backup `<compose>.bak-<UTC>` holds the DB password and is created mode 0600:
   keep it out of any repository and delete it once DEV is healthy.

The preflight runs the image with `--entrypoint python`, so migrations and seeds from the
image entrypoint never run against the snapshot. It needs an image built from a
commit that contains it. Images up to `.398` (`b7e1923`) do not have it.

Verified 2026-12-02 on a disposable copy of `mesflow_snapshot_dev_20261201`:
- **Staging gate:** PASS. All 1,246 operations (287 non-ASCII) resolved, and operation code and QR
  were byte-identical before and after re-sanitizing.
- **Activation before step 5:** FAIL (`DEV_ADMIN_PASSWORD_NOT_SET`, `INSTANCE_NOT_VERIFIED`).
- **Activation after step 5:** PASS.
- **Source id equal to current:** FAIL (`INSTANCE_ID_NOT_ISOLATED`).

## Rules the guard enforces

- **Synthetic rows** (`employee_no ~ ^DEV-\d{5,}$`, never truncated; or `qr ~* ^DEV-WORKER-\d+$`) fail unless all four
  views are exactly `WF|EMP|<employee_no>`.
- **Genuine rows** are never rewritten. A non-canonical legacy badge is only a warning, because a
  printed card may still work. With `--require-all-synthetic` (snapshot mode) any genuine row
  fails, because a sanitized snapshot must not contain real employees.
- A badge that resolves to more than one active employee fails in snapshot mode and is a warning otherwise.
- **Inactive rows** are checked on the stored `qr` and the label, which can still be printed. Snapshot mode
  fails on an inactive real employee too.
- An empty employee table is not a PASS.

Firmware prefix rules are unchanged, and production is not touched. Do not force an offline catalogue
refresh on a kiosk to "test" this; see the separate catalog-fetch WDT issue hungtranbkit/mesflow-esp32-kiosk#46.
