# MESFlow Local Standby (DEV MVP)

**Normal Main-first + manual Local Standby/Emergency** on the Web Kiosk laptop. This follows the admin decision of 2026-12-03; see [docs/ADR-002-local-standby.md](docs/ADR-002-local-standby.md).

- **Normal mode:** kiosks write to Main exactly as before. This node only caches a signed snapshot (read-only GET) and accepts **no** floor events.
- **Emergency:**
  - A supervisor, manager or admin activates it by hand, offline PIN included, after the node itself probes Main as failed.
  - Events are journalled durably on the laptop: SQLite WAL, ACK only after COMMIT.
  - Anything unverifiable is **PROVISIONAL**. QC and safety failures are **refused**.
- **Recovery:**
  1. Drain the station, then freeze it (high-water mark).
  2. Idempotent import into Main **staging only**. Staged data is not official.
  3. A **second person** (admin/manager, never the activator) previews a manifest and applies or discards it. Main re-checks its own rules at apply time.
  4. Reconcile.
  5. A second person approves the handback, which returns a signed receipt. Never automatic.

| Path | What |
| --- | --- |
| `mesflow_standby/` | node service (stdlib only; optional `cryptography`); imports nothing from the MESFlow app |
| `web/` | loopback kiosk page (USB HID, camera via jsQR, manual) + `dashboard.html` |
| `packaging/` | systemd unit, `install-dev.sh` (Ubuntu), `build-package.sh` (reproducible), DEV Main stack |
| `tests/` | node tests: `python3 -m pytest -c /dev/null standby/tests` |
| `e2e/` | DEV drills: `e2e_dev.py` (vs real Main), `ui_kiosk.spec.js` + `ui_console.spec.js`/`console_seed.py` (Playwright), `capacity_72h.py` |
| `docs/` | ADR-002, CONTRACTS, RUNBOOK, TEST-MATRIX (evidence), BACKLOG |

**Main side:** `app/mesflow/web/standby.py` (+ minimal console `app/mesflow/web/standby_console/`, served at `/api/standby/v1/admin/console`), `app/mesflow/db/repositories/standby.py`, `app/mesflow/domain/standby_signing.py` and migration `0064_local_standby`. All of it is behind `MESFLOW_STANDBY_ENABLED=1`, which defaults to OFF (404).

**DEV only.** Do not install on a production laptop or point it at production until the backlog items SB-P0-09/10 are accepted.
