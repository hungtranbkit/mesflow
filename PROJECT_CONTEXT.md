# MESFlow project snapshot — 2026-11-29

## Current source and runtime
- GitHub `main`: `b50760964dbf247cf54aaf4e252a102a32b344a2`, version `71.0.0.397`; PR #60 merged. Source tree matches PR head `88227d6d0b627c78ae76d7b719d95dbaadcc56d4` exactly. PR #50 is closed as superseded; PR #52 was already closed. No ref/history was deleted.
- `https://mesflow.net` is served by the verified `PRODUCTION_TEST` target. It now reports healthy `71.0.0.397`, source `b507609`, Alembic head `0058_kiosk_usb_provisioning`, image digest `sha256:aefe3f874f9ffc520c049f612f3fade6f0f5b764600245c5642a836d72eeb96d`. No separate `PRODUCTION` target was verified or deployed.
- PR #60 reconciles the exact deployed `.396` tree with #57/#58/#59, keeps deployed migration `0057_kiosk_display_number` and appends USB provisioning as `0058_kiosk_usb_provisioning`. USB stays disabled: `MESFLOW_KIOSK_PROVISIONER_TOKEN_SHA256` and UUID allowlist are unset; USB status responds 503. Do not enable or configure production credentials without staged hardware acceptance.

## Recovery, release, and rollback evidence
- Exact former `.396` source: commit `9a128a9cfa27077bcc75ae2b35f2a55191b2858e`, tree `b33172e7363e5da0b3deead1764e518d09abeb73`, local-only ref `recovery/production-71.0.0.396-9a128a9`. Do not push this ref to public origin; the recovery tree contains employee/PO identifiers in golden screenshots. Verified `.396` deploy ZIP SHA-256: `30a5bc6d1efcb70bf446322f3b675057f9996f9cf309728051af66d6b0fd4283`.
- `.397` artifact was built from exact main SHA `b50760964dbf247cf54aaf4e252a102a32b344a2`: image ID/digest `sha256:aefe3f874f9ffc520c049f612f3fade6f0f5b764600245c5642a836d72eeb96d`; Alembic head `0058_kiosk_usb_provisioning`; ZIP `/home/dell/workspace/mesflow/artifacts/releases/71.0.0.397/MESFlow_71.0.0.397.deploy.zip`, SHA-256 `c7bc7a7ad6d2972e9071a522d54cee20418181348bee15b2555574242a9f510b`. `image-info.json`, `release.json`, `PROMOTION.json`, and `deployment-receipt.json` record source and runtime state.
- The prior `.396` image digest `sha256:12bf6be06895dff8d4b5f80b825d3b1b9332c785de37d5b7e470303e13dcd9f6` is retained on the VPS as the recovery image. A clone restored from the `.396` backup passed migration `0057 → 0058`, verified all 7 new kiosk USB columns and the MAC index, downgraded to `0057`, started the exact `.396` image healthy at `0057`, then re-upgraded to `0058`. Employees/work sessions/POs/kiosk counts remained `26/298/12/27` throughout.
- A fresh private predeploy backup (mode 0600) passed the official restore drill at `0057` (69 public tables, 298 work sessions, 26 employees) and is marked `.verified`. Its path and checksum remain in the restricted release checkpoint; do not copy the dump or its metadata into the public repository.
- Deploy used `scripts/deploy-remote-test.sh` at `2026-11-29T00:05:10Z`; health, public and local readiness, exact image ID, DB readiness, `/api/kiosk/v2/health` (200), PO row count and migration head passed. There were zero open work sessions before deploy. The deploy changed only the app service; the DB and nginx were not recreated.

## Verification and retained work
- Full local ProjectFlow gate on the tree-identical PR head `88227d6`: unit 436 passed/11 skipped; static/package 1,012/52; behavior 45/2; PostgreSQL/API integration 672/3; Playwright 616/4; `TEST PASS`, exit 0. Exact-head CI runs `46199373314` and `46199370441` passed. Post-merge CI `46201897340` passed on `b507609`.
- The restored-clone `.397` app reported healthy at migration `0058`; after deployment the public and local endpoints both report `.397`. USB status is disabled and remains 503.
- ESP firmware main remains `5.6.17` (`8687c97a5fc25da3b15c76db9d0e1c94c8fa86ec`); artifacts are under `/home/dell/workspace/task-artifacts/po6391-diagnosis-20261128/firmware-main-5.6.17-8687c97/`. No flash/pilot occurred. JC4827W543 remains inactive: no verified NV3041A driver, wiring, flash/partition receipt, or target identity/idle/backup/rollback set. Do not use an ES3C28P/ILI9341 binary for it.

## Next actions / limits
- Keep the private `.396` recovery ref, image, verified backup, and `.397` release artifact. Do not change live data or configure USB provisioning during routine rollout.
- `mesflow.net` is verified as `PRODUCTION_TEST`; do not describe it as a separate production system. Verify any distinct production target and its rollback path before deploying there.
- JC4827W543 stays inactive until actual board, driver, wiring, flash/partition and identity are evidenced. No device currently meets the exact pilot gates.
