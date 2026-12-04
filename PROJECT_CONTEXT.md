# MESFlow project snapshot — 2026-12-04

## Current handoff — Local Standby (ADR-002 rev.2 + F5), #73/#83/#82 MERGED; final main `8fbc63a`; release 71.0.0.401; DEV final artifact recorded; NOT deployed to production
- **DEV final artifact, 2026-12-04 (task dt_96ded435d52047cd), main `8fbc63a64ad9bada14f91aa18eb6f4ba6439055a` (#82 merge):**
  - **Runtime identical, retained (no swap, no downtime):** `120a8a3..8fbc63a` changes only `tests/` and `*.md`; git tree hashes of every runtime-image input (`app`, `VERSION.txt`, `requirements.txt`, `Dockerfile`, `scripts/docker-entrypoint.sh`, `scripts/cleanup-logs.sh`) and of `standby/{mesflow_standby,web,packaging}` are equal.
  - **Final image built from a `git archive` of `8fbc63a`:** `mesflow-app:71.0.0.401-dev-8fbc63a`, id `sha256:de539cbaa66a60f4992c6a2fff441694a4795a55acb05a663237561351047c40`, revision label `8fbc63a…`, version label `71.0.0.401`. All 13 rootfs layer diffIDs equal the running image `sha256:35e51701…` (`-dev-120a8a3`); only the label differs. Local image only, no registry push.
  - **Final laptop package:** `mesflow-standby-0.1.0-dev-8fbc63a64a.tar.gz`, sha256 `b277f71dc8e285b93d765b153d55f5ccf52120f4e921ba2f3574656296f30c61` (built twice, identical). Content equals the `ab309f2446` package except BUILD_INFO/SHA256SUMS, so the 22/22 systemd qualification carries over.
  - **Live `sbdev401`:** still running `sha256:35e51701…`, restart count 0. QA `dev_smoke.py` from main (blob `4e01da81…`, same as `1f4e631`) with `--identities`: 15/15, JSON sha256 `459014d1…b37d`. `dev_acceptance.py`: 13/13. Listeners are only `127.0.0.1:18400/18401`; LAN IP returns 000; no tunnel/nginx reference. Ledger identical before/after (`d4a5312c…`): APPLIED 252, DISCARDED 2, LOCAL_REJECTED 4, audit 26, nodes 7. The extra node since the previous record is `pkgvm-72c3bf`, created by the 11:56 package check.
  - **Main CI:** run 47276692174 on `8fbc63a`: attempt 1 failed only on the flaky WebKit `app-support-widget.spec.js:61` back-to-top test (same tree and spec green on `ab309f2` run 47269869574 and on `a18ad8a`); attempt 2 (failed job re-run) **success**: standby-node 72, unit 603/1272, behaviour 45, integration 798, Playwright 624. Follow-up: de-flake that WebKit test (out of scope).
  - **Evidence:** `/home/dell/workspace/task-artifacts/standby-20261204d/` (`DEPLOYMENT_RECORD.md`, `SHA256SUMS`).
- **DEV baseline, 2026-12-04 (task dt_36bb031519e5429c):**
  - **Provenance:** merge `ab309f244681fe11b37cd65197b09d955e519c9b` has the same tree as the tested head `e43842b` (`5a62e02f…`); code is unchanged since `120a8a3` (docs only).
  - **DEV image:** `mesflow-app:71.0.0.401-dev-120a8a3`, id `sha256:35e517018f93dba5ea8a5acb9485ab74acf7a6d0ed87f3fc67e1a3f31a2b0980`, revision label `120a8a3…`. Not rebuilt.
  - **Laptop package from the merge SHA:** `mesflow-standby-0.1.0-dev-ab309f2446.tar.gz`, sha256 `28ea87f2fc0b2345dbed61ca210acaf6b781d0bf654bd15a7e88b44cbc40aef1` (reproducible). Install/upgrade/rollback in an Ubuntu 24.04 systemd container: 22/22.
  - **DEV stack `sbdev401`** (Dell only): flag ON `127.0.0.1:18401`, flag OFF `127.0.0.1:18400`, strict auth (no test auto-login, no legacy kiosk flags). Not published on the LAN; no tunnel route. Shared dev.mesflow.net untouched.
  - **QA smoke:** QA's `tests/standby_qa/dev_smoke.py` (#82 `1f4e631`) with `--identities` and two synthetic managers: 15/15. Sanitized JSON sha256 `459014d1…b37d`, posted on #82 comment 7401833178. Credentials are in `~/.cache/mesflow-standby-dev/sbdev401/` (0600), never in outputs.
  - **Known DEV ledger loss:** the drill runs on `531b04f`/`6947be4` used the old unguarded 0064 downgrade and wiped earlier DEV standby rows (I7, since fixed). They are kept in `task-artifacts/standby-20261204/dev-backup/sbdev401-before-6947be4.dump` (0600, sha256 `05f518d6…`, 129 import events). **Not restored**; restoring needs an owner decision (RB-8 or a scratch DB). Second backup: `standby-20261204b/dev-backup/sbdev401-before-120a8a3.dump` (`d780b663…`).
  - **Remaining, production only (all need people):**
    - owner accepts the self-attested second path (F5 level 1) or orders SB-P1-10;
    - laptop bench on the real Web Kiosk laptop (SB-P0-09, QA §12: systemd, camera/USB scanner, real ENOSPC, power loss, battery);
    - SB-P0-10: deploy `.401` by digest with the flag OFF, after an owner go (build once from `main`; `.401` has so far been built only as DEV images);
    - F6: someone with production rights verifies the compat tokenless flags;
    - turning the flag ON anywhere in production is a separate decision.
- **2026-12-04 (b), QA §13 final (#83 comment 7399522808) fixed (task dt_18c599edc50f4b1c):**
  - **I7:** `0064.downgrade` locks the 8 tables and REFUSES if any row exists; empty → drop. `MESFLOW_STANDBY_DOWNGRADE=archive` moves to `standby_archive_<UTC>` (verified); `standby/packaging/restore-standby-archive.sql` restores. Preferred rollback = keep 0064 + flag OFF; the `.400` image cannot boot on a 0064 DB. Tests: `tests/integration/test_standby_migration_guard_pg.py`.
  - **I9:** `scripts/test/standby-node-tests.sh` (no skips allowed) runs in `run-all.sh` and as parallel CI job `standby-node`; full job timeout 60 min.
  - **I8:** `install-dev.sh` records `.rollback-target`, one-shot, explicit `--rollback <name>`, journal schema check.
  - **I5:** `dev-main-stack.sh` strict auth by default (`LEGACY_DEV=1` for the old flags); `standby/e2e/dev_acceptance.py`; drill uses two distinct managers.
  - **F5 nit:** node booleans strict, unknown value = config error.
  - DEV `sbdev401` requalified at `120a8a3` (strict); backup `task-artifacts/standby-20261204b/dev-backup/`.
- **2026-12-04 integration (task dt_f666f1f440ad4e0b):**
  - #73 merged to `main` as `e25f3cb` (2026-12-04 01:31Z). `origin/main` merged into the #83 branch with no conflicts; #73's head was already in the branch, so Main app code is identical to the QA-reviewed `49b7232`. One migration head: `0063 → 0064`.
  - **Version:** `71.0.0.401` (VERSION.txt, release.json, compose.yml); manifest `docs/operations/RELEASE_LOCAL_STANDBY_20261204.md` (rollback: downgrade to `0063` with the .401 image, then .400 by digest; back up `standby_*` first if the flag was ever ON).
  - **F5 fail closed by default:** node `activate` requires `second_path` (`PHONE_4G`/`OTHER_DEVICE`/`ADMIN_CONFIRMED`) + `second_path_note`, else 409 `SECOND_PATH_UNVERIFIED` (nothing written). Only node config `require_second_path=false` (owner decision) disables it. Main flags any activation without a valid record as `SECOND_PATH_UNVERIFIED` (advisory review reason, apply needs a note). Contracts v1.2.
  - **QA #82 rebind needed for F5:** `standby_qa_support._activate` and binding `enable_emergency` must pass the second path (patch posted on #82).
  - **Isolated DEV deploy on Dell (not dev.mesflow.net):** prefix `sbdev401`, image `mesflow-app:71.0.0.401-dev-<sha>`, flag ON at `http://127.0.0.1:18401`, flag OFF at `http://127.0.0.1:18400`, own Postgres `sbdev401-pg`, synthetic data, per-run signing seed in `~/.cache/mesflow-standby-dev/sbdev401` (0700). Remove: `standby/packaging/dev-main-stack.sh down sbdev401`. The shared DEV `mesflow-dev-app` (.398, DB at 0054, no standby tables) was not touched.
  - Evidence: `standby/docs/TEST-MATRIX.md` § Integration 2026-12-04; logs in `/home/dell/workspace/task-artifacts/standby-20261204` (Dell).
- **Decisions:**
  - **Admin, PR #79 comment 7376175389:** Normal Main-first + manual Local Standby/Emergency on the Web Kiosk laptop. Normal kiosk writes stay on Main; the standby caches a signed snapshot (read-only) and never relays.
  - **Rev.2, after independent QA #82 (comment 7379538287):** EVERY emergency event, including `CONFIRMED_LOCAL`, is imported into Main **staging** only and is never auto-applied. A second authorised person applies or discards a previewed manifest.
- **Branch:** `agent/claude/local-standby-mvp-20261203`, base `main` (contains #73 `e25f3cb`).
- **Node** (`standby/`, imports nothing from `mesflow`, not in the prod image):
  - **Journal:** SQLite WAL FULL, ACK after COMMIT, hash chain, fail closed. EFBIG/`SQLITE_IOERR_WRITE` now count as `DISK_FULL_READONLY`. Schema v2 adds drain/freeze columns, migrated in place on open.
  - **Station lifecycle:**
    - ACTIVE → DRAINING (PIN; START refused `DRAINING_NO_NEW_START`) → FROZEN.
    - The high-water mark (seq + row hash) is set in the same transaction as the FINISH that closes the last open session, or by a forced freeze that records `carried_over`.
    - Then → HANDBACK_REQUESTED (only from FROZEN) → CLOSED (only with a Main-signed receipt matching the mark). A rejected handback goes back to FROZEN.
  - **`UNKNOWN_PRIOR_OUTCOME`:** an advisory flag on a START within `unknown_prior_window_s` (900 s) of activation, or when the operator sets `prior_unknown`.
  - **Honest labels:** the UI never says "success"; the node learns APPLIED/DISCARDED from Main's `GET /ledger`.
- **Main:**
  - **Code:** `db/repositories/standby.py`, `web/standby.py`, console `web/standby_console/` (served at `/api/standby/v1/admin/console`, outside `/static`, so 404 while the flag is OFF).
  - **Migration `0064_local_standby`:** additive, 8 tables (nodes, grants, activators, activations, import_events = staging, decisions, handbacks, audit). The audit is append-only by trigger, and `standby_activations` FK uses `ON DELETE CASCADE`.
  - **Import** writes only staging, with `review_reasons`.
  - **`decide`:**
    - Only admin/manager, and never the activator; violations raise `FourEyesError` (403).
    - The manifest SHA-256 is re-checked under a per-station advisory lock.
    - Apply goes through `WorkSessionRepository` with `request_id=EMG-<uuid>`, after re-checking QC.
    - States: `APPLIED`, `REJECTED_ON_APPLY` (business) or `RETRY` (infrastructure). Both of the latter are actionable (retry/discard with a note).
    - Idempotent per `decision_id`.
  - **Handback** needs FROZEN, a contiguous ledger up to the mark with a matching hash, all station events decided, and an approver who is neither the activator nor the requester. Reject is also available.
- **Preserve:**
  - no apply at import;
  - no self-approval;
  - hard reasons (`FENCED`, `ACTIVATOR_*`, `STATION_UNKNOWN`, `ACTIVATION_*`) can only be discarded;
  - nothing is ever deleted (staging, decisions, audit, journal);
  - no automatic failback;
  - flag default OFF; normal online path unchanged.
- **Config:**
  - **Main:** `MESFLOW_STANDBY_ENABLED`, `MESFLOW_STANDBY_SIGNING_KEY` (secret), `_KEY_ID`, `_SITE_ID`, `_SOFT/HARD_LIMIT_HOURS`, `_REVOKED_KEY_IDS`.
  - **Node:** `unknown_prior_window_s`, `require_second_path` (default true).
  - **Compose:** the flag is ON only on `mesflow-test-api-standby`.
- **Verified rev.2** (DEV, synthetic; `standby/docs/TEST-MATRIX.md`):
  - node 52; Main unit 21 + 1 skip; Main PG 14;
  - QA #82 rebound in a scratch copy: e2e 8/8 (F1/F2 pass, no xfail) and laptop 12/12 (L06/L07 pass);
  - regression 35; E2E drill 44/44; Playwright node 19/19 and console 10/10;
  - 72 h capacity PASS (p99 8.3 ms).
- **QA coordination:** QA's unmodified e2e fails by design on rev.2 (it asserts apply-at-import). The rebind diff is posted on #82, and QA removes its xfails only after its own run passes.
- **Next / blockers:**
  - SB-P0-09: real-laptop acceptance (owner go + access).
  - SB-P0-10: production deploy needs an independent review of the exact integration SHA, the PR merge and an owner go (flag stays OFF).
  - F5 level 2 (verifiable second path: signed phone confirmation) is SB-P1-10, owner decision.
  - F6: someone with production rights verifies the compat tokenless flags are OFF.
  - P1: full admin UI, LAN/TLS, ESP after G1–G4, encryption, paper tickets, `prior_request_id` in `kiosk.js`.

## Current handoff — Kiosk trust release 71.0.0.399 (2026-12-03): merged + built, NOT deployed
- **Merged to `main` in manifest order**, each at its exact reviewed head with green CI:
  - #69 `c8bb55f`, legacy ESP routes need the kiosk's own token;
  - #70 `91aa394`, login hardening, migration `0060`;
  - #74 `d23ac8e`, durable revoke (B8) + CSRF on kiosk credential admin routes, migration `0061`;
  - #76 `a839695`, observe→enforce + `credential_revoked_at`, migration `0062`;
  - #72 `ac2426d`, re-enrollment UI;
  - #75 `f8e8884`, live Playwright spec, manifest, read-only preflights, version bump.
- **Release:** built once from `f8e8884` with `scripts/build-release.sh`.
  - Version `71.0.0.399`, image digest `sha256:2b8cc2af06ab3763fb4dc8b9eac5b02d181f1ef8b65b7fcbce985d79f871e26d`, schema `0062_kiosk_token_observations`.
  - Artifacts are in `artifacts/releases/71.0.0.399/`; the zip and bundle checksums verified OK.
  - `.398` is the live version and the rollback target. Never rebuild it from this source.
- **Verification actually run:**
  - integration tree full pytest: 2284 passed, 59 skipped;
  - live Playwright `kiosk-revoke-reenroll-live.spec.js` 3/3;
  - CI green on every merged head (one WebKit flake in `app-support-widget` back-to-top on the #75 push run passed on rerun; unrelated to this release);
  - isolated qualification of the exact `.399` image on a throwaway network: 22/22. It upgraded in place from the live `.398` image at `0059` and covered:
    - 0061 cleared the hashes of revoked rows, and 0062 backfilled them;
    - the ACTIVE kiosk's own token still works;
    - observe mode allows and records;
    - heartbeat telemetry;
    - a cross-site revoke gets 403; a same-origin one gets 200;
    - a revoked→ACTIVE identity gets 403 in observe mode;
    - both preflight SQL files run read-only with no credential material in the output;
    - downgrade to `0059` works.
  - The QA lane independently ran 39/39 on exact `main` plus a production-shaped upgrade rehearsal.
- **Production GO/NO-GO:** NO-GO for a broad deploy until the owner gives an explicit go. The read-only production preflight (`scripts/preflight/kiosk_trust_20261203.sql`) has NOT been run, because no agent here has production DB access; it must be run by someone with production admin access before deploy.
  - Deploy ONLY with `MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe`. Leave the bridge and autobind OFF.
  - Then run the Origin/Host smoke test from the manifest.
  - Then rotate the exposed kiosk credential with the new UI; the deploy itself does not rotate it. Details are in the private report, not in this public repo.
  - Switch to `enforce` only after `scripts/preflight/kiosk_token_enforce_gate.sql` is clean following a soak.
- **Migration risks:**
  - `0060`: concurrent index; safe online.
  - `0061`: data-only and irreversible. It clears hashes on non-ACTIVE rows, which are already revoked credentials.
  - `0062`: adds a table and a column, and is reversible.
  - Rollback: `alembic downgrade 0059…` with the `.399` image, then the `.398` image by digest.
- **Hard deploy gate found in the 2026-12-03 audit:** `scripts/deploy.sh` and `scripts/deploy-remote-test.sh` neither set nor check `MESFLOW_KIOSK_TOKEN_ENFORCEMENT`, and the code default is `enforce`. This was verified on the `.399` image with `MESFLOW_ENV=production`: with no variable, tokenless or wrong-token kiosk calls get 403, and the firmware then drops START/FINISH.
  - Before deploying, add `MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe` to the target `.env`; compose `env_file` passes it through.
  - After deploying, `docker exec mesflow-app printenv MESFLOW_KIOSK_TOKEN_ENFORCEMENT` must print `observe`, or roll back.
  - Neither deploy script has an approval prompt; the owner's explicit go is the control.
- **Next:** #73 (kiosk device details) bumps to `71.0.0.400` with `0063` on `0062`; it is owned by another lane, and coordination is posted on the PR.
  - Recommended sequence: `.399` in observe mode first, then `.400` as a separate step. If `.400` ships alone, it needs its own full isolated qualification (`.398`@`0059` → `0063`, plus rollback).
  - After #73, a heartbeat without the kiosk's own token no longer refreshes liveness or OTA readiness, in every enforcement mode. During the observe soak, an "offline" kiosk can mean a token problem.
- **Residual P2 findings, still on `main`, not regressions from this release:**
  - anonymous `/api/lookup` badge lookup with predictable badge QRs. This is an owner decision; it likely blocks any public-ready claim.
  - anonymous kiosk event ingest;
  - `ota-readiness` writing the binding when UNBOUND;
  - no CSP;
  - the instance secret falling back to the internal API token;
  - anonymous route map and version endpoints;
  - the #70 unknown-client throttle bucket.

## Current handoff — Kiosk token observe→enforce rollout (2026-12-03)
- Branch `agent/claude/kiosk-token-observe`, stacked on #74 (`agent/claude/kiosk-revoke-durable`); migration `0062` follows `0061`.
- **Why:** ESP firmware treats a 403 on START/FINISH as a final business rejection and DROPS the transaction (review of #69). Enforcing #69's own-token gate on a kiosk with a missing or mismatched token would silently lose work.
- **`MESFLOW_KIOSK_TOKEN_ENFORCEMENT`** = `enforce` (default; any value other than `observe`) or `observe`. In observe mode, failing requests on the token-gated routes are allowed but recorded.
- **`kiosk_token_observations`** (device_uuid, route, reason ok|missing|mismatch, outcome telemetry|refused|allowed_observe|allowed_bridge as part of the key, hits, first/last seen; heartbeat telemetry sampled at most once per key per minute):
  - written on every gated-route failure;
  - written on every `/api/station/heartbeat` as telemetry; the heartbeat never refuses;
  - never stores the token itself.
- **`kiosk_identities.credential_revoked_at`:**
  - set by `set_status` when it clears a hash (B8); cleared by approve / enrollment claim / bind_legacy;
  - backfilled for rows that are DISABLED, or PENDING with a station;
  - token-gated routes refuse a revoked identity in EVERY mode (`KIOSK_REENROLL_REQUIRED`). This closes the #74 review finding that the bridge or observe mode would reopen a revoked-then-reactivated kiosk by uuid. Legacy kiosks that never held a token still use the bridge.
- **Rollout rule:**
  1. deploy with `observe`;
  2. watch `kiosk_token_observations` until no ACTIVE hardware kiosk has missing/mismatch rows after a soak window;
  3. switch to `enforce`.
- **Tests:**
  - `tests/test_kiosk_token_observe_unit.py` and `tests/integration/test_kiosk_token_observe_pg.py`;
  - every kiosk/login/offline integration file: 241 passed;
  - migration round trip `0062` → `0060` → head.

## Current handoff — Durable kiosk credential revocation, B8 (2026-12-03)
- Branch `agent/claude/kiosk-revoke-durable`, stacked on `agent/claude/login-hardening` (#70), because migration `0061` follows #70's `0060`.
- **Defect:** `POST /api/kiosk-management/<id>/status` only flipped the status. PENDING/DISABLED kept `token_hash`, and a later `{ACTIVE}` revived the old (possibly leaked) token.
- **Fix:** `KioskRepository.set_status` (`db/repositories/execution.py`) clears `token_hash` on every transition except ACTIVE→ACTIVE, so a legacy non-ACTIVE row that still has a hash is also cleaned on reactivation.
  - It closes any approval window when leaving the current status, and returns `previous_status` / `token_revoked`.
  - The route audits `KIOSK_STATUS_CHANGE {status, previous_status, token_revoked, device_uuid}`, and never echoes `token_hash` or `enroll_secret_hash` to the browser.
- **New credential:** issued only through approve-enrollment → the device's own claim (an atomic, single-use UPDATE under `FOR UPDATE`), USB provisioning, or "Cấp token". USB provisioning still refuses previously bound identities, because `station_id` is kept.
- **Migration `0061_kiosk_inactive_no_token`:**
  - data only: clears hashes on non-ACTIVE rows and stale approval windows on non-PENDING rows;
  - downgrade is a no-op (revoked credentials are never restored);
  - no CHECK constraint, on purpose: existing defence-in-depth tests insert legacy non-ACTIVE rows that still carry a hash.
- **CSRF guard:** `web/execution.py` `_require_same_origin_json()` on the kiosk credential admin routes (approve, status, approve-enrollment, USB challenge/complete, rename).
  - It refuses `Sec-Fetch-Site: cross-site|same-site` and an `Origin` whose host ≠ the request Host (`MESFLOW_TRUSTED_ADMIN_ORIGINS` adds extra hosts for a Host-rewriting proxy).
  - It requires an application/json body, except for the USB routes and rename.
  - nginx and the test edge both preserve Host.
- **Tests:** `tests/integration/test_kiosk_revoke_durable_pg.py` (16). `test_kiosk_display_numbers_pg.py` now asserts the hash is cleared after the DISABLED→ACTIVE round trip.

## Current handoff — Login hardening (2026-12-03 trust-boundary audit)
- Branch `agent/claude/login-hardening` (PR #70) off main `9801f94`.
- **Post-login redirect:** `/login?next=` used to reach `location.href` unchecked. That was an open redirect, and with `javascript:` it ran script in the origin. `web/app.py` `safe_next_url()` now allows same-origin paths only, and `static/login.js` `safeNext()` repeats the check.
- **Failed-login throttle on `/api/auth/login`** (`MESFLOW_LOGIN_MAX_FAILURES`, default 10, `MESFLOW_LOGIN_FAILURE_WINDOW_MINUTES`, default 15, 0 disables). It is checked BEFORE the password and counts the `LOGIN_FAILED` audit rows.
  - **Lockout-DoS resistant (OWASP device cookies):** a successful login sets the signed `mf_login_device` cookie (itsdangerous, salt `mesflow-login-device-v1`, HttpOnly, SameSite=Lax, Path=/api/auth/login, `MESFLOW_LOGIN_DEVICE_COOKIE_DAYS`, default 180).
  - **Buckets:** failures are counted per cookie nonce (`details_json.device`), plus ONE bucket for unknown clients (`device=''`). A guesser throttles only unknown clients; the user's known browsers keep working.
  - **Cookies that don't count:** tampered cookies, cookies signed with another key, and cookies issued to another user are all treated as unknown clients.
  - **Kiosk-mode logins** (shared walk-up terminals) never get the device cookie and stay unknown clients.
  - **Bounded audit growth:** `LOGIN_THROTTLED` is written at most once per minute per bucket (`recently_throttled`).
- **Migration `0060_audit_login_failure_index`:** a partial index on `LOGIN_FAILED` rows, built CONCURRENTLY, with a downgrade.
- **Tests:** `tests/test_login_hardening_unit.py` and `tests/integration/test_login_hardening_pg.py` (37 pass on an isolated stack; unit/static/behavior 1540 passed, 58 skipped).
- **Residual:**
  - A new or unknown device can be throttled for the window while an attack is going on.
  - There is no per-IP limit (`X-Forwarded-For` is spoofable behind the tunnel).
  - There is no CSP header (P2).

## Current handoff — Legacy ESP routes require the kiosk's own token (2026-12-03 trust-boundary audit)
- Branch `agent/claude/kiosk-trust-audit` off main `9801f94`.
- **Defect:** `/api/kiosk/offline-snapshot`, `/api/station/events/sync`, `/api/kiosk/offline-sync`, `/api/kiosk/reconcile` and `/api/session/group/start|finish` identified the device by its public `device_uuid` alone, through `_legacy_kiosk_identity`. Anyone who knew a uuid could read the active roster with badge QR values and post START/FINISH as that kiosk.
- **Fix:** `web/execution.py` `_require_device_token()` requires THIS identity's current `X-Kiosk-Token` (hmac compare against its `token_hash`). Otherwise it returns 403 `KIOSK_TOKEN_REQUIRED`.
  - **Bridge:** `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK` (default 0) admits tokenless requests only, with a warning on every use. The compatibility test API (`mesflow-test-api`) sets it to 1; the strict API keeps the production default.
  - **Firmware:** ESP firmware already sends the token on every request.
  - **Unchanged:** the telemetry heartbeat and kiosk_v2 bootstrap/heartbeat stay identity-only by design.
- **Tests:** `tests/integration/test_kiosk_device_token_strict_pg.py` (strict API).
- **Local isolated stack:**
  - kiosk, offline and legacy-route files: 377 passed;
  - strict file: 5 passed; against the tokenless API, 4 of 5 fail (mutation check);
  - unit/static/behavior: 1522 passed, 58 skipped.
- **Deploy note:** production needs firmware that sends `X-Kiosk-Token`. Set the bridge only for tokenless hardware.

## Current handoff — DEV snapshot sanitizer + preflight (mesflow#64, PR #65 merged)
- **2026-12-03 — #66 merged** as `824ac3bdb593fe9b4acc28423c73f90928ddb4f0` (squash; tree identical to the reviewed `3b2011f`).
  - **CI gap closed:** branch `agent/claude/dev-snapshot-docs-scan-64` makes `Dockerfile.test` copy `docs/` and the root `*.md`. Before this, the Markdown scan and runbook test passed vacuously in CI.
  - **Scan coverage:** the scan now reads ``` and ~~~ fences (closed only by the same marker, at least as long, or EOF) and 4-space/tab indented blocks. Prose and inline code are still not scanned.
  - **Guard:** `test_ci_image_carries_the_markdown_the_scan_reads` pins the `COPY` lines.
  - **Verified on the disposable `mf64c` stack:**
    - full unit/static in the CI-layout image: 1475 passed, 58 skipped; 2 failed, both `test_autologin_guard_unit`, which needs a DB;
    - integration with QR, offline, snapshot and resolve: 610 passed, 1 skipped;
    - mutations caught: the old backtick-only regex fails 6 fence tests, and dropping `COPY docs` fails the COPY guard.
  - **Prepared refresh artifact (not executed):** `/home/dell/workspace/task-artifacts/dev-snapshot-refresh-824ac3b/`, containing `REFRESH-PLAN.md`, the image tar `mesflow-app:dev-snapshot-guard-824ac3b`, the scripts, the runbook and `SHA256SUMS`.
  - **Rehearsal:** the full runbook ran on disposable data plus a scratch copy of `compose.dev.yml`. Staging PASS; activation BLOCKED before `new-install`/`reset-password` and READY after; the diff is exactly the 2 URL lines; the backup is 0600. The real compose file and the live DB checksums were unchanged, and DEV was not restarted.
  - **Remaining:** steps 6–7 (`new-install`/`reset-password`, activation, restart) wait until the ESP soak ends. #64 stays open until a real guarded refresh is verified.
- **Merged:** PR #65 merged 2026-12-02T14:51:47Z as `4c7a6a87e415c91ba941467d66c377fa24395de7` (head `5471db2`, merge pinned to that head). CI on `5471db2` passed (runs 46896848973, 46896836220). workspace-dc reviewed the incremental change (docs only) with no finding. Follow-up branch `agent/claude/dev-snapshot-activation-gate-64` adds `scripts/dev-snapshot/activate-dev-snapshot.sh`. It runs the activation gate, and only on PASS rewrites the compose `DATABASE_URL`/`WORKSHOP_DATABASE_URL` database name after a backup, with no restart. It also adds `tests/test_dev_snapshot_activation.py`: a fake-docker script test, plus a static scan that fails on any committed ad-hoc sanitizer. It flags any `'DEV-WORKER-` SQL literal, a `dev-admin` rename, or a `DEV-` employee rewrite outside the codified SQL. It covers code, extension-less `scripts/` files, executable Python (docstrings stripped), and fenced blocks in Markdown. Following workspace-dc's review of `b4bc9c5`, the URL rewrite is anchored on the authority, so a slash in a query string cannot give a false READY. Quoted, list-form, single-URL and mismatched compose files are refused with exit 3 and a reason. The backup is 0600. Without `docs/` in the CI image, the runbook test skips.
- **Post-merge validation (image `mesflow-app:main-4c7a6a8` built from the merge commit, disposable `--network none` tmpfs copy of DEV):**
  - The staging name guard refused `mesflow-dev-postgres` (exit 3).
  - The staging gate PASSED: 26/26 canonical employees, 1,246 operations (287 non-ASCII), operation md5 unchanged.
  - Activation FAILED before `new-install`/`reset-password` (`DEV_ADMIN_PASSWORD_NOT_SET`, `INSTANCE_NOT_VERIFIED`) and PASSED after.
  - `INSTANCE_ID_NOT_ISOLATED` was raised when the source id equals the current id, and one bare `DEV-WORKER` badge raised `SYNTHETIC_QR_NOT_CANONICAL`.
  - Live DEV read-only gate PASSED: 0 failures, 0 warnings. All 572 PO6391 operations resolve by legacy QR and OPID, including all 287 Unicode ones. Live md5 is unchanged, readiness is 200, and DEV was not restarted (still image `dev-71.0.0.398-b7e1923`).
- Original branch `agent/claude/dev-snapshot-qr-guard-64` off main `b7e1923`. **Root cause:** the 2026-12-01 DEV refresh sanitizer was an uncommitted inline psql heredoc, run in a tmpfs staging container (Codex session `01a220ff…`, committed run 2026-12-01T01:44:09Z). It caused three regressions:
  - bare `qr='DEV-WORKER-'||id`, so kiosks returned UNKNOWN_QR;
  - the admin was renamed `dev-admin`, so login failed;
  - a random instance id/binding with no DEV secret, so identity was UNVERIFIED and kiosk approval and OTA failed closed until a manual `new-install`.
- **Codified sanitizer:** `scripts/dev-snapshot/sanitize-dev-snapshot.sql`.
  - `qr='WF|EMP|'||employee_no`; `employee_no` is `DEV-` plus the id padded to at least 5 digits, never truncated.
  - A single `admin` with an unusable hash.
  - Operation code and QR are never touched.
  - A closing assertion raises and aborts the transaction.
- **Wrapper:** `scripts/dev-snapshot/sanitize-and-verify.sh`.
  - The staging gate records the source instance id, sanitizes in one transaction, then runs `verify-dev-snapshot`.
  - `--verify-only` is the activation gate: `verify-dev-snapshot --activation` with `MESFLOW_INSTANCE_SECRET` and an optional `SOURCE_INSTANCE_ID`.
  - It refuses non-staging containers and runs the image with `--entrypoint python`.
  - Runbook: `docs/dev-snapshot-refresh.md`.
- **Read-only checks:**
  - `services/snapshot_qr_guard.py` (CLI `verify-snapshot-employee-qr`) compares the stored qr, the label payload, offline `workers[].qr` and `resolve_employee_id`. It includes inactive rows, checking only the stored qr and label for them.
  - `services/dev_snapshot_preflight.py` (CLI `verify-dev-snapshot`) adds operation lookup (OPID plus legacy/Unicode; a mis-map fails, an unresolved legacy QR warns), one active `admin` (activation: real password), and identity (activation: VERIFIED and id differs from source). It never calls `instance_identity.current()`, which writes on first bind.
  - The label SQL is single-sourced in `qr_identity.employee_badge_payload_sql`, with output unchanged.
- **Verified 2026-12-02 (local stack `mesflow-qrg64`, explicit subnet override because Docker's pool is exhausted):**
  - Unit/static 1441 passed, 60 skipped. Related integration 103 passed. New guard tests pass.
  - Mutations caught: `DEV-WORKER` qr, `lpad(id,5)`, a sanitizer that rewrites operation qr, a guard that skips inactive rows.
  - Disposable copy of the DEV snapshot: staging PASS; 1,246 operations (287 non-ASCII PO6391) resolve, operation code/qr md5 identical before and after. Activation FAIL before `new-install`/`reset-password`, PASS after. Isolation FAIL when the source id equals the current id.
  - Live DEV `mesflow_snapshot_dev_20261201`, read-only activation gate with the DEV secret: PASS; employees, `system_meta` and users md5 unchanged; readiness 200.
- **Review:** workspace-dc reviewed `629aed6` with no blocker; findings (lpad truncation, inactive rows, PGPASSFILE) are fixed in the follow-up commit.
- **CI:** `d71ecf9` passed: PR run 46891452428 and push run 46891437397 SUCCESS (unit 464/11 skipped, static 1036/52, behavior 45/2, PG/API 685/3, Playwright 617). workspace-dc re-review: no blocker.
- **Remaining:** The preflight ships only in images built from `4c7a6a8` or later (`.398` lacks it). The next DEV refresh must follow the runbook, including step 6 `activate-dev-snapshot.sh` once the follow-up PR merges. Restarts must wait until the ESP soak ends. mesflow#64 stays open until a real refresh has gone through the codified scripts. Nothing was done to production, firmware, USB/OTA or the kiosk catalog.

## Current handoff — Operation QR identity / clone safety
- Operation QR identity fix merged in PR #63 at `fa8f54761b318e039e0900025bf874e92cabdb9c` (`71.0.0.398`); feature commit `6a2c9f500d3b134063b75d6e20e6fabd203aee01`. Exact `pull_request` CI run 46375292794 passed; GitHub reports no branch protection/review requirement. Release artifact built and deployed to the verified `PRODUCTION_TEST` target on 2026-11-30; receipt `/opt/mesflow/deploy-state.json`. Private evidence checkpoint: `/home/dell/workspace/task-artifacts/operation-qr-63-20261130.md`.
- New Operation labels use `WF|OPID|<operations.id>` through `printable_qr_payload_sql`; stored `operations.qr` stays unchanged. Legacy exact QR lookup remains; `WF|OP|` requests may match only the exact ASCII projection of a stored non-ASCII legacy QR. Exact-vs-alias collisions and multiple aliases reject as ambiguous. Migration `0059_operation_legacy_qr_ascii_alias_index` adds a non-unique expression index; it does not rewrite production rows.
- `resolve_operation_id` now applies supplied `part_id` and `production_order_id` filters to OPID as well as legacy QR. Excel imports remap a copied OPID to the new inserted row ID and reject an OPID that disagrees with an existing row. `TemplateTreeRepository.instantiate` in `app/mesflow/db/repositories/master_data.py` snapshots template rows, then inserts each operation with `RETURNING id`; it never copies a template/source `operations.id`. Same template Part and OP01/OP02 keys clone to distinct rows and QR IDs. Generated business codes remain PO/Part scoped under the existing global `operations.code` unique constraint.
- Read-only VPS check via `mesflow-test` at 2026-11-30: `public.operations.id` is PRIMARY KEY; default is `nextval('operations_id_seq')`, not an identity column. `max(id)=4151`, sequence last value 4151 with `is_called=true`, next 4152, so sequence is ahead. This proves uniqueness within this PostgreSQL database only; independent databases do not share a global ID namespace. `pg_dump`/`pg_restore` preserve sequence state as part of normal full database backup/restore; no production sequence changes were made.
- Isolated stack `mesflow-opidqr-20261130`: 122 PostgreSQL/API integrations passed, QR catalogue E2E 11/11, stale QR assertion fixes 3/3, router-export unit 1/1. Exact PR-head CI run 46375292794 passed on 6a2c9f5: unit 436/11 skipped, static/package 1,012/52 skipped, behavior 45/2 skipped, remaining PostgreSQL/API 679/3 skipped, Playwright 616/4 skipped. Migration 0059 downgrade to 0058 removed only its expression index; re-upgrade restored it. Backend offline sync resolves OPID and legacy payloads, but current ESP offline cache stores and exact-matches only the legacy `qr` string; OPID labels are not yet verified offline. Track a separate firmware/cache update; no firmware was flashed.
- Postdeploy readiness: healthy `.398`, commit `fa8f54761b31`, migration `0059_operation_legacy_qr_ascii_alias_index`, role `PRODUCTION_TEST`; deployment receipt records previous `.397` digest. Read-only GETs for OPID 3730/3732, exact legacy OP01/OP02, and damaged ASCII projections all returned HTTP 200 with matching IDs; unknown returned 404. Production collision scan found zero alias/QR/code collision groups. No business rows changed. USB provisioning remains OFF. One physical M910 scan of a newly generated short OPID label is still needed to complete hardware acceptance.

## Current source and runtime
- Current application release source: PR #63 merge commit `fa8f54761b318e039e0900025bf874e92cabdb9c`, version `71.0.0.398`; feature commit `6a2c9f500d3b134063b75d6e20e6fabd203aee01`. Previous `.397` source `b50760964dbf247cf54aaf4e252a102a32b344a2` is retained as the rollback version. PR #50/#52 remain closed; no refs/history were deleted.
- `https://mesflow.net` is served by the verified `PRODUCTION_TEST` target. It now reports healthy `71.0.0.398`, source `fa8f54761b31`, Alembic head `0059_operation_legacy_qr_ascii_alias_index`, image digest `sha256:4a4657076b5ccdc1015990490f4d57daee48fbf13ce0af13c8370ea6ee9fe785`. No separate `PRODUCTION` target was verified or deployed.
- PR #60 reconciles the exact deployed `.396` tree with #57/#58/#59, keeps deployed migration `0057_kiosk_display_number` and appends USB provisioning as `0058_kiosk_usb_provisioning`. USB stays disabled: `MESFLOW_KIOSK_PROVISIONER_TOKEN_SHA256` and UUID allowlist are unset; USB status responds 503. Do not enable or configure production credentials without staged hardware acceptance.

## Recovery, release, and rollback evidence
- Exact former `.396` source: commit `9a128a9cfa27077bcc75ae2b35f2a55191b2858e`, tree `b33172e7363e5da0b3deead1764e518d09abeb73`, local-only ref `recovery/production-71.0.0.396-9a128a9`. Do not push this ref to public origin; the recovery tree contains employee/PO identifiers in golden screenshots. Verified `.396` deploy ZIP SHA-256: `30a5bc6d1efcb70bf446322f3b675057f9996f9cf309728051af66d6b0fd4283`.
- `.397` artifact was built from exact main SHA `b50760964dbf247cf54aaf4e252a102a32b344a2`: image ID/digest `sha256:aefe3f874f9ffc520c049f612f3fade6f0f5b764600245c5642a836d72eeb96d`; Alembic head `0058_kiosk_usb_provisioning`; ZIP `/home/dell/workspace/mesflow/artifacts/releases/71.0.0.397/MESFlow_71.0.0.397.deploy.zip`, SHA-256 `c7bc7a7ad6d2972e9071a522d54cee20418181348bee15b2555574242a9f510b`. `image-info.json`, `release.json`, `PROMOTION.json`, and `deployment-receipt.json` record source and runtime state.
- The prior `.396` image digest `sha256:12bf6be06895dff8d4b5f80b825d3b1b9332c785de37d5b7e470303e13dcd9f6` is retained on the VPS as the recovery image. A clone restored from the `.396` backup passed migration `0057 → 0058`, verified all 7 new kiosk USB columns and the MAC index, downgraded to `0057`, started the exact `.396` image healthy at `0057`, then re-upgraded to `0058`. Employees/work sessions/POs/kiosk counts remained `26/298/12/27` throughout.
- A fresh private predeploy backup (mode 0600) passed the official restore drill at `0057` (69 public tables, 298 work sessions, 26 employees) and is marked `.verified`. Its path and checksum remain in the restricted release checkpoint; do not copy the dump or its metadata into the public repository.
- Deploy used `scripts/deploy-remote-test.sh` at `2026-11-29T00:05:10Z`; health, public and local readiness, exact image ID, DB readiness, `/api/kiosk/v2/health` (200), PO row count and migration head passed. There were zero open work sessions before deploy. The deploy changed only the app service; the DB and nginx were not recreated.

## Verification and retained work
- Full local ProjectFlow gate on the tree-identical PR head `88227d6`: unit 436 passed/11 skipped; static/package 1,012/52; behavior 45/2; PostgreSQL/API integration 672/3; Playwright 616/4; `TEST PASS`, exit 0. Exact-head CI runs `46199373314` and `46199370441` passed. Post-merge CI `46201897340` passed on `b507609`.
- The `.398` release smoke ran migration + boot + readiness and kiosk v2 health. Remote deploy receipt at `/opt/mesflow/deploy-state.json` records successful app-only rollout at 2026-11-30T08:09:47Z, `.397` previous digest, migration `0058 → 0059`, and matching image digest. Postdeploy public and DB checks passed. USB status remains disabled/503.
- ESP firmware main remains `5.6.17` (`8687c97a5fc25da3b15c76db9d0e1c94c8fa86ec`); artifacts are under `/home/dell/workspace/task-artifacts/po6391-diagnosis-20261128/firmware-main-5.6.17-8687c97/`. No flash/pilot occurred. JC4827W543 remains inactive: no verified NV3041A driver, wiring, flash/partition receipt, or target identity/idle/backup/rollback set. Do not use an ES3C28P/ILI9341 binary for it.

## Next actions / limits
- Keep `.397` image digest and private predeploy bundle at `/opt/mesflow/runtime/backups/opid-qr-71.0.0.398/`; DB archive SHA-256 `c7cb96edab44b6f2c2a519e3464f64367584d63f165b7109ea991a6f6b546f93`, exact `.397` image archive SHA-256 `16cfe60cdd5f6447d349344f28f19290aa63b0dba932af9e441dcfda8e43937f`. Rollback: downgrade `0059 → 0058`, then restore saved `mesflow-app:71.0.0.397`; do not use `.381` or unrelated targets.
- `mesflow.net` is verified as `PRODUCTION_TEST`; do not describe it as a separate production system. Verify any distinct production target and its rollback path before deploying there.
- JC4827W543 stays inactive until actual board, driver, wiring, flash/partition and identity are evidenced. No device currently meets the exact pilot gates.
