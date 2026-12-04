# Test matrix and evidence (DEV, 2026-12-04: QA §13 fixes, integration + F5; rev.2 tables below)

Rev.2 = staging-first + four-eyes + drain/freeze (ADR-002 rev.2). Figures in the first table are from the rev.2 run; the rev.1 numbers they replace are not repeated.

- **Data:** synthetic only.
- **Machine:** the Dell build/QA host, so latency figures are indicative for the laptop (SB-P0-09).
- **Main:** the branch image (71.0.0.400 + `0064_local_standby`) on throwaway containers (`packaging/dev-main-stack.sh`), with a per-run signing seed. The flag is ON on one API; the second API on the same DB keeps the production defaults: flag unset, token enforcement, no legacy autobind.
- **CI** (`compose.test.yml`): the flag is ON only on `mesflow-test-api-standby`. `mesflow-test-api` and `-strict` keep the real default (404).

## 2026-12-04 (e): SB-P0-09 laptop bench: physical BLOCKED, simulated on Dell (`BENCH-SB-P0-09-20261204.md`)

| Check | Where | Result |
|---|---|---|
| Real Web Kiosk laptop preflight (read-only: HW/OS/systemd/battery/camera/USB/HID/ports/services) | real laptop, SSH read-only | done: **in production use**, no camera, S-1..S-4 open, so nothing installed |
| `e2e/bench_sysd.py`: package `b277f71d` under systemd vs DEV Main `sbbench` (final image) | Dell, Ubuntu 24.04 container | **37/37** (SIMULATED) |
| `e2e/e2e_dev.py` vs `sbbench` | Dell | **49/49** (SIMULATED) |
| `e2e/ui_kiosk.spec.js` | Dell, Playwright image | **19/19** (SIMULATED HID typing) |
| Latency, 600 events | Dell container | p50 2.3 / p95 3.1 / p99 4.0 ms (not the laptop CPU) |
| Camera, USB scanner, AC/battery pull, reboot, `hdparm -W` | real laptop | **BLOCKED** (owner: spare laptop or maintenance window, E-P0-0, root, person on site) |

## 2026-12-04 (d): DEV final artifact at final main `8fbc63a` (#73/#83/#82 merged)

| Check | Result |
|---|---|
| Runtime inputs `120a8a3..8fbc63a` (app, VERSION, requirements, Dockerfile, entrypoint, standby code/web/packaging) | identical git trees; only tests and docs changed |
| Final image `mesflow-app:71.0.0.401-dev-8fbc63a` `sha256:de539cba…` (revision label `8fbc63a`) | 13/13 rootfs layers equal the running `sha256:35e51701…`; runtime kept, no swap |
| Package `mesflow-standby-0.1.0-dev-8fbc63a64a.tar.gz` `b277f71d…` | reproducible; equals the `ab309f2446` package apart from BUILD_INFO |
| QA `dev_smoke.py --identities` (two synthetic managers) | 15/15, JSON `459014d1…` |
| `dev_acceptance.py` | 13/13 |
| Ledger before/after | unchanged (252/2/4, audit 26, nodes 7) |
| Main CI 47276692174 | attempt 1: 1 flaky WebKit support-widget test; attempt 2: success |

## 2026-12-04 (c): DEV baseline after the #83 merge (`ab309f2`)
| Check | Result |
| --- | --- |
| Provenance | `ab309f2` tree = `e43842b` tree (`5a62e02f…`); 0 non-doc files changed since `120a8a3`; DEV image `sha256:35e51701…0b0980` (label `120a8a3`) kept, not rebuilt |
| QA `dev_smoke.py` (#82 `1f4e631`, unmodified) `--identities`, 2 synthetic managers | **15/15**; JSON sha256 `459014d1…b37d` (#82 comment 7401833178) |
| Exposure | listeners `127.0.0.1:18400/18401` only, Postgres unpublished, LAN IP unreachable, no tunnel/nginx route |
| Package from the merge SHA (`28ea87f2…40aef1`, reproducible) in a systemd container | **22/22** (install, upgrade, kill -9 restart, one-shot recorded rollback, explicit target, schema refusal) |
| Ledger | head 0064; APPLIED 252, DISCARDED 2, LOCAL_REJECTED 4; audit 26; no leftover archive schema; audit trigger present. Earlier rows lost to the old unguarded drill downgrade are kept in a backup and **not restored** (owner decision) |

## 2026-12-04 (b): QA §13 final findings fixed (I7, I8, I9, I5, F5 nit), code at `120a8a3`
Dell, synthetic data only. Logs and screenshots: `/home/dell/workspace/task-artifacts/standby-20261204b/` (Dell host, not in git, no secrets).

| Suite | Result |
| --- | --- |
| Full `run-all.sh` on test image `120a8a3` vs a CI-mirror stack (compose hostnames, no internal token) | node gate **72 passed, 0 skipped**; unit **550**; static **1230**; behaviour PG **45**; integration PG **767** (incl. 6 new guard tests); "All suites passed" |
| I7 `tests/integration/test_standby_migration_guard_pg.py` | **6/6**: empty downgrade exact; non-empty REFUSES with version, rows, tables and audit trigger unchanged; a writer's lock makes the downgrade fail on `lock_timeout` (no drop under it); `archive` moves + verifies + re-upgrade + `restore-standby-archive.sql` restores the same rows (second restore refuses); pg_dump/pg_restore keeps rows and the guard still refuses; a pre-0064 migration tree cannot upgrade a 0064 DB. Against the **old** migration (`6947be4`): **3 failed** (refusal, archive, backup), as expected |
| QA #82 harness `qa/standby-fix-5a092f2` @ `9712694` (unmodified) | **33 passed, 20 skipped** (BOUND ELSEWHERE): laptop L01–L12, e2e 5, regress r1–r10, migration order, contract |
| Hosted CI job `standby-node` (new, parallel) on `120a8a3` | success |
| DEV acceptance `e2e/dev_acceptance.py` vs `sbdev401` | **13/13**: both APIs ready `71.0.0.401`/`0064_local_standby`; image revision label = `120a8a382cc00e5d77292823188a44dfa19a8ccd` (image `sha256:35e51701…0b0980`); published on `127.0.0.1` only; strict env (no auto-login/legacy flags); `test-auto-login` 403 on both; flag OFF: 23/23 standby routes 404; flag ON: node routes 401 without token, admin routes 401 without session |
| E2E drill vs strict `sbdev401` | **49/49**: Main outage → local capture → staging → batch applied by manager 1 → drain/freeze → handback approved by **manager 2**; `four_eyes.distinct_real_accounts` (activator ≠ applier ≠ handback approver, all password logins). Rollback: plain downgrade **refused** (rows kept) → verified dump (8 tables) → `archive` downgrade → outbox kept PENDING 125 → re-upgrade → archive **restored with identical rows** |
| Browser: console 10/10 (strict DEV), kiosk 19/19 | pass |
| Package in Ubuntu 24.04 systemd container (`mesflow-standby-0.1.0-dev-120a8a382c.tar.gz`, sha256 `7ebe2a17…3bb2c`, reproducible) | **22/22**, incl. I8: rollback target recorded at install; rollback → `49b7232`; second rollback **refused** (no roll-forward); explicit `--rollback <name>`; target with older journal schema **refused**; path-like names refused |

**DEV requalification (`sbdev401`, strict auth):**
- `pg_dump` taken first: `dev-backup/sbdev401-before-120a8a3.dump`, sha256 `d780b663…6d7f`, 78 table-data entries.
- App containers swapped to `120a8a3`, DB kept. Ledger identical before and after the swap.
- After the drill, every earlier row is still there: 129 earlier events + the new run, nodes 3 → 4, audit 13 → 24.
- **Finding:** the earlier drill runs (`531b04f`, `6947be4`) used the old unguarded downgrade, which dropped the standby rows of previous DEV runs. That is exactly I7. Those rows survive in `standby-20261204/dev-backup/sbdev401-before-6947be4.dump`.

## Integration 2026-12-04: `main` after #73 merge + F5, release `71.0.0.401`
`origin/main` (`e25f3cb`, #73 merged) merged into this branch with no conflicts. Main app code at the merge = the QA-reviewed `49b7232` (no content change). New since then: F5 (node fail closed + Main review flag), version `71.0.0.401`, release manifest, docs. All runs on Dell, synthetic data, image and node at **`6947be4`** unless noted. Logs: `/home/dell/workspace/task-artifacts/standby-20261204/` (Dell host, not in git).

| Suite | Where | Result |
| --- | --- | --- |
| Node suite (`standby/tests`) incl. 6 new `test_f5_*` | host | **58 passed** |
| Targeted: Main unit (incl. 10 `test_f5_second_path_flag_fails_closed` cases) + `test_standby_pg.py` (incl. new F5 flag test) + #73 (`test_kiosk_device_details_*`) + release sync + offline regression (`test_kiosk_offline_sync`, `test_offline_event_retry_lifecycle`, `test_offline_trusted_timestamp_phase7`, `test_offline_operation_identity`) | test image vs flag-ON/default/strict APIs, one PG | **199 passed, 1 skipped** (no `cryptography` in the image) |
| Full `run-all.sh` stages | test image at `42e5049` (= `6947be4` minus the Main F5 flag) | unit **541 passed**; static **1221 passed**; behaviour PG **45 passed**; integration PG **759 passed, 1 failed** = `test_preflight_reads_operations_and_reports_unsanitized_db`, a local-harness artefact (the runner passed `MESFLOW_INTERNAL_API_TOKEN`, which `compose.test.yml` does not, so the instance verifies); rerun without it on `6947be4`: **6/6 passed** |
| QA #82 harness `2f3bb4a` + F5 rebind patch (2 files, posted on #82) | scratch copy, test image `6947be4` | laptop **12/12** (L05 now refused by F5 via the checklist mapping); `e2e_qa` + `regress_qa` (r1–r8) + migration order + contract: **19 passed, 20 skipped** (BOUND ELSEWHERE, by design) |
| QA #82 harness **unmodified** vs `6947be4` | same | 24 failed, 3 passed: every activation refused `SECOND_PATH_UNVERIFIED` (F5 fail closed); fixed by the rebind patch |
| E2E drill `e2e/e2e_dev.py`, real node process vs DEV Main `sbdev401` | Dell | **45/45** (new `activation.f5_second_path_required`); also 45/45 at `531b04f` |
| Browser, node page `ui_kiosk.spec.js` (+ screenshot `01b-activate-second-path.png`) | Playwright image | **19/19** |
| Browser, Main console `ui_console.spec.js` vs DEV `sbdev401` (flag ON) | Playwright image | **10/10** |
| Package install `mesflow-standby-0.1.0-dev-6947be43ef.tar.gz` (sha256 `396c43dd…4774`, reproducible: 2 builds identical) in an Ubuntu 24.04 **systemd** container | Dell | **17/17**: install `49b7232` → enable → loopback-only bind (127.0.0.1:8765, not on the LAN IP) → perms 0700/0640 → signed snapshot from DEV Main → upgrade to `6947be4` (backup taken, journal kept) → F5 refusal on the installed node → kill -9 → systemd restart → `--rollback` to `49b7232`, journal kept and verifies. `systemd-analyze security`: 6.3 MEDIUM |

### Isolated DEV deploy (Dell, loopback only; not dev.mesflow.net)
- **Why not the shared DEV:** `mesflow-dev-app` (71.0.0.398, DB at `0054`, no standby tables, `MESFLOW_ENV=production`) is used by other lanes; upgrading it would run 0055–0064 on a shared DB. Not touched. There was no old `0064` anywhere to protect.
- **Stack `sbdev401`** (`packaging/dev-main-stack.sh up sbdev401 <image>` with `PORT_ON=18401 PORT_OFF=18400`): own Postgres `sbdev401-pg`, synthetic data, per-run signing seed and admin password in `~/.cache/mesflow-standby-dev/sbdev401` (0700).
  - Flag **ON**: `http://127.0.0.1:18401` (`/api/standby/v1/snapshot` 401 without a node token; console at `/api/standby/v1/admin/console`).
  - Flag **OFF**, production defaults: `http://127.0.0.1:18400` (`/api/standby/v1/*` 404).
  - Both report `71.0.0.401`, `migration_head 0064_local_standby`.
- **Upgrade `531b04f` → `6947be4`:** `pg_dump -Fc` backup first (`dev-backup/sbdev401-before-6947be4.dump`, 0600, 78 table-data entries), app containers swapped, DB kept. Ledger before = after: APPLIED 126, DISCARDED 1, LOCAL_REJECTED 2; 13 audit rows.
- **Rollback / removal:** swap the app containers back to the previous image (same DB, same head), or `pg_restore` the dump into a fresh `sbdev401-pg`; remove everything with `dev-main-stack.sh down sbdev401`.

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
| 19 | DEV self-start / recovery (real laptop + Dell, user units) | node kill -9 2.6 s, node hang → health-timer restart 177 s, route kill -9 5.1 s, route hang → route-check restart 203 s, Main stopped → NORMAL + 409 + HOLD + no auto-start, PG/API crash → restart policy; journal unchanged (BENCH §6; `tests/test_devtest_check.py`). Reboot not physically tested |

## Not verified (honest gaps)
- Real laptop (Ubuntu 26.04, i3-7100U, SATA SSD): install, battery runtime, Firefox snap kiosk on loopback, real camera and real USB scanner. Needs the owner's go and access (SB-P0-09).
- Windows service: not built, because the verified laptop runs Ubuntu (SB-P1-06).
- ESP32 path (SB-P1-03): not started by design (after web MVP, after ESP G1–G4).
- Main import/apply throughput at 72 h scale: E2E measured 125 events, one batch of 122 applied (SB-P1-08).
- Unmodified QA #82 e2e expects rev.1 semantics; QA must rebind (diff shared on #82) before its CI is green on rev.2.
- Chain verify grows linearly: 7.6 s at 86k events, run at start (twice: `ExecStartPre` + open). Acceptable for MVP; checkpointed verification is a P1 option.
- DEV bench reboot / power loss / Docker daemon restart: not physically tested; boot relies on existing linger + `unless-stopped` (BENCH §6).
