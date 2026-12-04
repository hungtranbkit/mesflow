# Test matrix and evidence (DEV, 2026-12-03, rev.2)

Rev.2 = staging-first + four-eyes + drain/freeze (ADR-002 rev.2). Figures in the first table are from the rev.2 run; the rev.1 numbers they replace are not repeated.

- **Data:** synthetic only.
- **Machine:** the Dell build/QA host, so latency figures are indicative for the laptop (SB-P0-09).
- **Main:** the branch image (71.0.0.400 + `0064_local_standby`) on throwaway containers (`packaging/dev-main-stack.sh`), with a per-run signing seed. The flag is ON on one API; the second API on the same DB keeps the production defaults: flag unset, token enforcement, no legacy autobind.
- **CI** (`compose.test.yml`): the flag is ON only on `mesflow-test-api-standby`. `mesflow-test-api` and `-strict` keep the real default (404).

## Automated suites (rev.2 run)
| Suite | Where | Result |
| --- | --- | --- |
| Node unit/durability/HTTP: `python3 -m pytest -c /dev/null standby/tests` | host + test image | **52 passed** (+drain/freeze, receipt at mark, rejected handback → FROZEN, L07 flag, EFBIG, v1→v2 journal) |
| Main unit: `tests/test_standby_main_unit.py` (RFC 8032, flag default, additive migration (8 tables), manifest, hard reasons, approver roles, apply classification) | test image | **21 passed + 1 skipped** (no `cryptography` wheel in the image) |
| Main PG: `tests/integration/test_standby_pg.py` | test image vs flag-ON + default + strict API, one PG (DEV bridge stack mirroring `compose.test.yml`) | **14 passed**: staging only, four-eyes, wrong role, wrong manifest, lost decision ACK, concurrent approvals (exactly one wins), F2 lost-ACK → REJECTED_ON_APPLY → discard, QC re-checked at apply + retry after release, RETRY retry/discard, finish-before-start, frozen-mark handback + receipt + fence, hash mismatch + reject, incidents/quarantine/ACTIVATION_MISMATCH, node revoke, console flag-gated + CSP |
| QA #82 harness, **rebound** (scratch copy, QA owns the files): `test_standby_e2e_qa_pg.py` | same | **8/8 passed**, no xfail (F1 four-eyes and F2 reviewable pass) |
| QA #82 `test_standby_qa_bound_dell_local.py` (binding passes `prior_unknown`, maps DRAINING/FROZEN, `drain()`, `mark_handed_back()` via signed receipt) | host + test image | **12/12 passed**, L06 full, L07 without xfail |
| QA #82 contract + harness unchanged | test image | pass; 20 bound scenarios still SKIP `PENDING_INTEGRATION` (Main adapter is QA's) |
| QA #82 e2e **unmodified** vs rev.2 | test image | 4 fail by design (they assert apply-at-import / handback without drain), 1 XPASS(strict) = F2 fixed, plus teardown FK error (fixed: `standby_activations` FK `ON DELETE CASCADE`) |
| Regression, normal paths: `test_kiosk_offline_sync`, `test_offline_event_retry_lifecycle`, `test_offline_trusted_timestamp_phase7`, `test_offline_operation_identity`, `test_kiosk_device_details_pg` (#73) | flag-ON image | **35 passed** |
| E2E drill: `e2e/e2e_dev.py` (real node process vs real Main) | Dell | **44/44** |
| Browser, node page: `e2e/ui_kiosk.spec.js` (Chromium, desktop + 390 px) | Dell, Playwright image | **19/19** |
| Browser, Main console: `e2e/ui_console.spec.js` (+`console_seed.py`) | Dell, Playwright image vs flag-ON API | **10/10** (activator 403 FOUR_EYES on the real manifest, flagged batch needs a note, manager applies, audit) |
| 72 h capacity: `e2e/capacity_72h.py` | Dell | **PASS**: 86,400 events, p50 1.31 ms, p99 8.33 ms, max 57 ms; DB 88 MB, verify 8.6 s, backup 1.7 s |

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
| 13a | Staging only: import never writes business tables | PG `test_import_is_staging_only…` (row counts identical); E2E `import.staging_only_no_business_write` (business counts 3,5 → 3,5; 0 standby sessions) |
| 13b | Four-eyes, roles, audit | PG: activator 403 FOUR_EYES, supervisor 403, manager applies, audit `DECISION_APPLY` by manager, UPDATE on `standby_audit` refused. E2E: `decision.activator_refused`, `handback.activator_cannot_approve`. Console spec. |
| 13c | Batch on a previewed manifest; changes fail closed | PG: wrong manifest 409; QC opened after preview → `MANIFEST_MISMATCH`; hard conflict apply → 409 HARD_CONFLICT |
| 13d | Concurrent approvals / duplicate decision | PG: two approvers on one manifest → [200, 409], one session; same `decision_id` twice concurrently → one row, one `duplicate:true` |
| 13e | RETRY / REJECTED_ON_APPLY are terminal-actionable | PG: RETRY → retry → APPLIED; RETRY → discard (note) → DISCARDED; QC_HOLD → retry after release → APPLIED (attempts=2); nothing deleted |
| 13f | Drain → freeze → handback at the mark | node tests; E2E `drain.*`, `freeze.no_event_after_mark` (hwm 125, 121 carried over), `handback.requested_at_frozen_mark`; PG hash mismatch 409 + reject → re-request |
| 13 | No double counting | E2E: good_qty **7** before and after re-upload and decision replay; **121** sessions = 1 + 120 burst; lost-ACK duplicate START flagged `POSSIBLE_DUPLICATE_START`, refused by Main at apply, discarded |
| 14 | Reconciliation before handback; no automatic failback | E2E: handback refused while 1 event is QUARANTINED; poll stays `PENDING`; mode returns to NORMAL only with a valid signed receipt; a forged receipt is rejected (node test) |
| 15 | Rollback keeps the outbox | E2E: Main `alembic downgrade 0063` → upload HTTP 500 → **125 PENDING** kept → upgrade → all imported |
| 16 | DB failure and Main crash | E2E: DB paused → probe not ready; API stopped → activation |
| 17 | 72 h capacity | 86,400 events (10 stations × 120/h × 72 h), all CONFIRMED_LOCAL. p50 **1.32 ms**, p99 **44.9 ms**; last hour p50 1.14 / p99 8.5 ms. DB **88 MB**, chain verify **7.6 s**, backup **2.0 s**. One **5.6 s** max outlier while a parallel Docker test run hit the same disk. |
| 18 | Systemd service | hardened unit, `ExecStartPre` verify, SIGTERM clean stop (test; was a deadlock, fixed) |

## Not verified (honest gaps)
- Real laptop (Ubuntu 26.04, i3-7100U, SATA SSD): install, battery runtime, Firefox snap kiosk on loopback, real camera and real USB scanner. Needs the owner's go and access (SB-P0-09).
- Windows service: not built, because the verified laptop runs Ubuntu (SB-P1-06).
- ESP32 path (SB-P1-03): not started by design (after web MVP, after ESP G1–G4).
- Main import/apply throughput at 72 h scale: E2E measured 125 events, one batch of 122 applied (SB-P1-08).
- Unmodified QA #82 e2e expects rev.1 semantics; QA must rebind (diff shared on #82) before its CI is green on rev.2.
- Chain verify grows linearly: 7.6 s at 86k events, run at start (twice: `ExecStartPre` + open). Acceptable for MVP; checkpointed verification is a P1 option.
