# Local Standby: contracts v1

This is a public repository. No hosts, IPs, Wi‑Fi names, device IDs or secrets appear here.

## Snapshot `mesflow.standby_snapshot/1`
- **Request:** `GET /api/standby/v1/snapshot` with `Authorization: Bearer <node token>`. Main stores only `sha256(token)`.
- **Signing:** Ed25519 over `canonical(doc without sig)`. Canonical form is JSON with sorted keys, separators `,` and `:`, UTF-8 and `ensure_ascii=False`.
- **Fields:**
  - `site_id`, `node_id`, `version` (monotonic, ms), `issued_at`, `soft_expires_at` (12 h), `hard_expires_at` (72 h), `key_id`.
  - `employees[]`: `{id, employee_no, name, active, qr_sha256, no_sha256}`. The hash is `sha256(upper(trim(x)))`. Raw QR is never sent.
  - `operations[]`: `{id, code, name, po_code, part_code, startable, blocked_reason, qc_hold, qr_sha256[]}`.
    - `startable` is the pure `operation_wip()` result, AND `po.status = IN_PROGRESS`, AND the input source has started.
    - `qc_hold` means at least one QC inspection that is not `COMPLETED`.
  - `open_sessions[]`: `{id, employee_id, operation_id, station_code, started_at}`.
  - `activators[]`: `{username, role, pin_kdf{alg:pbkdf2_sha256, iterations, salt, hash}}`. Only active `supervisor`/`manager`/`admin` users with a PIN.
  - `grants[]`: `{station_code, station_id, node_id, epoch, valid_until}`. Only this node's live grants.
  - `revocations`: `{employee_ids[], activators[], key_ids[]}`.
- **The node accepts only if:**
  - the key is trusted and not revoked, and the signature is valid;
  - `site_id` and `node_id` match;
  - `version` is greater than the current version;
  - `issued_at` is no more than 5 min in the future;
  - `hard_expires_at` has not passed.
  Otherwise the document goes to quarantine and the previous snapshot is kept.

## Local events `POST /standby/v1/events` (loopback only)
- **Guards:**
  - `Host` must be loopback:port;
  - `Origin`, if present, must be the same origin;
  - `Sec-Fetch-Site` must be `same-origin` or `none`;
  - the request needs `X-Standby-Client: kiosk` and `application/json`, with a body of at most 64 KiB.
- **Body:** `{event_id: UUID (client-generated, persisted before send), event_type: START|FINISH, station_code, employee_qr, operation_qr | local_session_key, good_qty, defect_qty, rework_qty, source: CAMERA|USB_HID|MANUAL|SCANNER, client_time}`.
- **Reply:** returned **after COMMIT**: `{committed:true, seq, status, reasons[], session_key, duplicate}`.
  - Same `event_id` + same body: the stored answer is returned (`duplicate:true`).
  - Same `event_id` + different body: `409 IDEMPOTENCY_PAYLOAD_CONFLICT`.
  - Normal mode: `409 STANDBY_NOT_ACTIVE`.
  - Fail-closed: `507 JOURNAL_READ_ONLY` (disk reserve, SQLITE_FULL, broken hash chain or integrity failure).
- **Status:**
  - `CONFIRMED_LOCAL`: all checks verified.
  - `PROVISIONAL`: reasons are `OWNERSHIP_UNVERIFIED`, `ACTIVATION_PROVISIONAL`, `SNAPSHOT_STALE`, `MAIN_SESSION_STATE_UNKNOWN`, `START_PROVISIONAL`, `SNAPSHOT_EXPIRED` (FINISH only).
  - `REJECTED`: reasons are `QC_HOLD`, `OP_NOT_STARTABLE:<why>`, `EMPLOYEE_UNKNOWN`, `EMPLOYEE_REVOKED`, `OP_UNKNOWN`, `AMBIGUOUS_*`, `ALREADY_OPEN`, `SNAPSHOT_EXPIRED` (START), `QTY_INVALID`, `SESSION_UNKNOWN_OR_CLOSED`, `SESSION_KEY_REQUIRED`.
- **Session keys:** `LS:<START event_id>` for a session started on the standby; `MAIN:<work_session id>` to finish a Main session from the snapshot (always PROVISIONAL).

## Import `POST /api/standby/v1/import` (node token, ≤ 25 events, ordered by seq)
- **Item:**
  - `{event_id, seq, payload_hash, row_hash, station_code, epoch, activation{id, activated_by, role, activated_at, ownership, mode, snapshot_version, main_probe}, event_type, session_key, employee_id, operation_id, good_qty, defect_qty, rework_qty, source, received_at, client_time, local_status, reasons[], evidence{employee_qr_sha256, operation_qr_sha256, snapshot_version}}`.
- **Per-event `state`:**
  - `APPLIED`: through `OfflineSyncRepository` (kiosk_id `STANDBY:<node>`, `local_sequence = seq`, `time_quality = synced`, `event_time = received_at`).
  - `QUARANTINED`: reasons are `PROVISIONAL:*`, `OWNERSHIP_UNVERIFIED`, `FENCED`, `ACTIVATOR_*`, `ACTIVATION_PROVISIONAL`, `START_NOT_APPLIED`, `MAIN_REJECTED:*`, `IDEMPOTENCY_PAYLOAD_CONFLICT`, `LOCAL_SEQUENCE_CONFLICT`.
  - `RETRY`: e.g. `START_NOT_IMPORTED_YET`, or a transient error.
  - `LOCAL_REJECTED`: recorded, never applied.
  - `DISCARDED`: decided by an admin.
- **Replay:** a replay of a stored event returns the stored state with `duplicate:true` and has no second effect.
- **Node mapping:** `APPLIED` → `APPLIED`, `QUARANTINED` → `QUARANTINED`, `LOCAL_REJECTED` → `RECORDED`, `RETRY`/other → `RETRY` (resend later).

## Reconcile, handback, resolve
- `GET /api/standby/v1/reconcile` returns `{max_seq, count, missing_seqs[], last_row_hash, by_state}`. The node requires `max_seq`, `count` and `last_row_hash` to equal its own journal, with no `missing_seqs`.
- `POST /api/standby/v1/handback` records the node's request (`PENDING`, at most one per node and station). From then on the node accepts no new events for that station.
- `POST /api/standby/v1/admin/handbacks/<id>/approve` (admin, same-origin JSON):
  - **Refused** unless the ledger equals the request and `RETRY` = `QUARANTINED` = 0.
  - **On approval:** the grant is revoked and Main returns a receipt `mesflow.standby_handback_receipt/1`, signed and bound to `last_row_hash`.
  - The node returns to NORMAL **only** when that receipt verifies.
- `POST /api/standby/v1/admin/events/<id>/resolve {action: apply|discard, note ≥ 5}`: `apply` re-runs Main validation; if Main still refuses, the response is 409 and the event stays quarantined.

## Node revoke
`POST /api/standby/v1/admin/nodes/<node_id>/revoke {reason}` (admin, same-origin JSON) is for a lost, stolen or suspect laptop.
- The token stops working (401), and all of the node's live grants are revoked in the same transaction.
- To re-enrol: create a new node with a new token, issue new grants, and have each activator change their PIN.

## Feature flag and rollback
- `MESFLOW_STANDBY_ENABLED=1` turns on `/api/standby/v1/*`. Any other value gives 404. Production default: unset.
- **Rollback:**
  1. Set the flag OFF.
  2. Run `alembic downgrade 0063_kiosk_device_details`; this drops only the 5 standby tables.
  3. Deploy the previous image by digest.
- The node keeps every event PENDING in its outbox until a later import succeeds (rehearsed in E2E: 125 PENDING kept across a Main downgrade and upgrade).
