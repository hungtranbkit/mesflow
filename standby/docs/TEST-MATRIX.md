# Test matrix and evidence (DEV, 2026-12-03)

- **Data:** synthetic only.
- **Machine:** the Dell build/QA host, so latency figures are indicative for the laptop (SB-P0-09).
- **Main:** the branch image (71.0.0.400 + `0064_local_standby`) on throwaway containers (`packaging/dev-main-stack.sh`), with a per-run signing seed. The flag is ON on one API; the second API on the same DB keeps the production defaults: flag unset, token enforcement, no legacy autobind.
- **CI** (`compose.test.yml`): the flag is ON only on `mesflow-test-api-standby`. `mesflow-test-api` and `-strict` keep the real default (404).

## Automated suites
| Suite | Where | Result |
| --- | --- | --- |
| Node unit/durability/HTTP: `python3 -m pytest -c /dev/null standby/tests` | host + test image (via `tests/test_standby_main_unit.py`) | **47 passed** |
| Main unit: `tests/test_standby_main_unit.py` (RFC 8032 ×3, `cryptography` cross-check, flag default, additive migration, node not in prod image, node imports no `mesflow`) | test image; crypto cross-check on host | **10 passed + 1 skipped** in the image (no `cryptography` wheel); **4/4** of the RFC and crypto subset on host |
| Main PG: `tests/integration/test_standby_pg.py` | test image vs flag-ON API + default (OFF) API + strict API, one PG | **7 passed** (incl. node revoke → 401 + grants revoked) |
| Independent QA #82 against this image: `test_standby_contract_pg.py` (default OFF / no 2xx / no writes, START replay = 1 session, snapshot token-gated on strict) + `test_standby_qa_harness.py` | same topology | **44 passed**, 20 bound scenarios SKIP `PENDING_INTEGRATION` (adapter is #82's to write) |
| Regression, normal paths: `test_kiosk_offline_sync`, `test_offline_event_retry_lifecycle`, `test_offline_trusted_timestamp_phase7`, `test_offline_operation_identity` + standby PG | flag ON | **24 passed** |
| E2E drill: `e2e/e2e_dev.py` (real node process vs real Main) | Dell | **33/33** |
| Browser: `e2e/ui_kiosk.spec.js` (Chromium, desktop + 390 px) | Dell, Playwright image | **12/12** |
| 72 h capacity: `e2e/capacity_72h.py` | Dell | **PASS** |
| Installer: `packaging/install-dev.sh` in `ubuntu:24.04` with `systemctl` stubbed | container | install, perms, serve, upgrade + backup, rollback **OK** |
| Package reproducibility: `build-package.sh` ×2 | Dell | byte-identical tarballs |

## Fault and requirement matrix
| # | Requirement / fault | Evidence |
| --- | --- | --- |
| 1 | Normal mode: read-only cache, **no standby writes** | E2E `normal.snapshot_read_only_cache`: Main row counts identical across 3 polls. `normal.no_standby_writes`: 409 `STANDBY_NOT_ACTIVE`. PG test row counts identical. |
| 2 | Normal online path unchanged | E2E start/finish 201/200 with the flag ON and the flag OFF. Regression 24/24. Strict API `/api/standby/v1/*` returns 404. |
| 3 | Signed and versioned snapshot; forged, rolled-back, foreign or expired snapshots rejected | node tests: tamper, bad signature, unknown or revoked key, site/node mismatch, version rollback, future `issued_at`, expired. PG test verifies Main's signature with the node's pure verifier. |
| 4 | Stale limits, offline auth, no QC bypass | rules tests (soft limit → PROVISIONAL, hard limit → START refused); E2E/UI `QC_HOLD` refused; PIN wrong / lockout after 5 / role / revoked activator |
| 5 | Manual activation only after Main failure is verified | E2E `refused_while_main_healthy` (409 `MAIN_REACHABLE`) and `main_down_supervisor`; partition override admin-only and PROVISIONAL-only |
| 6 | Single writer and fencing per station | `ALREADY_ACTIVE`; partial unique index on live grants; PG `FENCED` after revoke; post-handback backdated straggler `FENCED` |
| 7 | Partition and lost ACK; a timeout is not proof of "not committed" | E2E: the lossy proxy drops the import reply after Main committed, and the resend is idempotent. UI: the reply is dropped after the server committed, the same UUID is resent and stored once. PG: replay gives `duplicate`, sessions unchanged. |
| 8 | Unverifiable → provisional or quarantine, never confirmed | E2E: Main-side open session → PROVISIONAL → quarantined → apply refused → discarded with a note. PG: `OWNERSHIP_UNVERIFIED` and `PROVISIONAL:*` quarantined. |
| 9 | Durable UUID and atomic commit before ACK; original timestamp; audit | journal tests; `received_at` becomes Main `event_time` (`time_quality=synced`, skew-checked by Main); hash-chained audit rows |
| 10 | Power loss | kill -9 mid-burst: **120/120** ACKed events stored, chain verified (E2E); also a subprocess kill test |
| 11 | Disk full fails closed | E2E 507 `JOURNAL_READ_ONLY`, health 503, recovers after restart once space is back; `SQLITE_FULL` test |
| 12 | Backup and restore | online backup with integrity check (0600); restore refuses a tampered backup and keeps the replaced DB |
| 13 | No double counting | E2E: good_qty **7** before and after re-upload; **121** sessions = 1 + 120 burst; PG replay unchanged |
| 14 | Reconciliation before handback; no automatic failback | E2E: handback refused while 1 event is QUARANTINED; poll stays `PENDING`; mode returns to NORMAL only with a valid signed receipt; a forged receipt is rejected (node test) |
| 15 | Rollback keeps the outbox | E2E: Main `alembic downgrade 0063` → upload HTTP 500 → **125 PENDING** kept → upgrade → all imported |
| 16 | DB failure and Main crash | E2E: DB paused → probe not ready; API stopped → activation |
| 17 | 72 h capacity | 86,400 events (10 stations × 120/h × 72 h), all CONFIRMED_LOCAL. p50 **1.32 ms**, p99 **44.9 ms**; last hour p50 1.14 / p99 8.5 ms. DB **88 MB**, chain verify **7.6 s**, backup **2.0 s**. One **5.6 s** max outlier while a parallel Docker test run hit the same disk. |
| 18 | Systemd service | hardened unit, `ExecStartPre` verify, SIGTERM clean stop (test; was a deadlock, fixed) |

## Not verified (honest gaps)
- Real laptop (Ubuntu 26.04, i3-7100U, SATA SSD): install, battery runtime, Firefox snap kiosk on loopback, real camera and real USB scanner. Needs the owner's go and access (SB-P0-09).
- Windows service: not built, because the verified laptop runs Ubuntu (SB-P1-06).
- ESP32 path (SB-P1-03): not started by design (after web MVP, after ESP G1–G4).
- Main import throughput at 72 h scale: E2E measured 125 events (SB-P1-08).
- Chain verify grows linearly: 7.6 s at 86k events, run at start (twice: `ExecStartPre` + open). Acceptable for MVP; checkpointed verification is a P1 option.
