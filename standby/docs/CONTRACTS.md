# Local Standby: contracts v1.2 (staging-first, four-eyes, drain/freeze, F5 second path)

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
- **Body:** `{event_id: UUID (client-generated, persisted before send), event_type: START|FINISH, station_code, employee_qr, operation_qr | local_session_key, good_qty, defect_qty, rework_qty, source: CAMERA|USB_HID|MANUAL|SCANNER, client_time, prior_unknown?: true}`.
  - `prior_unknown` is the operator's "an earlier scan's result is unknown". It is included in the payload hash only when true.
- **Mode:**
  - `409 STANDBY_NOT_ACTIVE` in NORMAL, FROZEN or HANDBACK_REQUESTED.
  - `409 DRAINING_NO_NEW_START` for a START while DRAINING.
- **Reply:** returned **after COMMIT**: `{committed:true, seq, status, reasons[], session_key, duplicate}`.
  - Same `event_id` + same body: the stored answer is returned (`duplicate:true`).
  - Same `event_id` + different body: `409 IDEMPOTENCY_PAYLOAD_CONFLICT`.
  - Normal mode: `409 STANDBY_NOT_ACTIVE`.
  - Fail-closed: `507 JOURNAL_READ_ONLY` (disk reserve, SQLITE_FULL, broken hash chain or integrity failure).
- **Status:**
  - `CONFIRMED_LOCAL`: all checks verified. It can still carry the advisory flag `UNKNOWN_PRIOR_OUTCOME` (START within 15 min of activation, or `prior_unknown`).
  - `PROVISIONAL`: reasons are `OWNERSHIP_UNVERIFIED`, `ACTIVATION_PROVISIONAL`, `SNAPSHOT_STALE`, `MAIN_SESSION_STATE_UNKNOWN`, `START_PROVISIONAL`, `SNAPSHOT_EXPIRED` (FINISH only).
  - `REJECTED`: reasons are `QC_HOLD`, `OP_NOT_STARTABLE:<why>`, `EMPLOYEE_UNKNOWN`, `EMPLOYEE_REVOKED`, `OP_UNKNOWN`, `AMBIGUOUS_*`, `ALREADY_OPEN`, `SNAPSHOT_EXPIRED` (START), `QTY_INVALID`, `SESSION_UNKNOWN_OR_CLOSED`, `SESSION_KEY_REQUIRED`.
- **Session keys:** `LS:<START event_id>` for a session started on the standby; `MAIN:<work_session id>` to finish a Main session from the snapshot (always PROVISIONAL).

## Emergency activation on the node (loopback)
- `POST /standby/v1/emergency/activate {station_code, username, pin, reason (>=5), second_path, second_path_note (>=3), partition_override?}`.
- **F5, fail closed by default:** `second_path` must be `PHONE_4G`, `OTHER_DEVICE` or `ADMIN_CONFIRMED`; otherwise `409 SECOND_PATH_UNVERIFIED` and nothing is written. Only `require_second_path=false` in the node config (an owner decision) disables it. Node config booleans are strict: only `1/true/yes` or `0/false/no` (JSON `true/false`); any other value (e.g. `on`) is a configuration error and the node does not start (fail closed).
- The attestation is stored as `main_probe.second_path {path, note}` (or `{path: NOT_REQUIRED_BY_CONFIG}`) and reaches Main in every import item's `activation.main_probe`.

## Emergency lifecycle on the node (loopback)
- `POST /standby/v1/emergency/drain {station_code, username, pin, reason}` moves ACTIVE → DRAINING. With no open session it goes straight to FROZEN.
- `POST /standby/v1/emergency/freeze {…}` moves DRAINING → FROZEN with the open sessions listed as `carried_over`.
- **FROZEN** stores `hwm_seq` and `hwm_hash`, the last seq and its row hash. The FINISH that closes the last open session sets them in its own transaction.
- `POST /standby/v1/handback/request` is allowed only when FROZEN. Otherwise the answer is `409 NOT_FROZEN`.
- `POST /standby/v1/sync/ledger` reads Main's ledger (GET) and updates the local sync labels.

## Import `POST /api/standby/v1/import` (node token, ≤ 25 events, ordered by seq): STAGING ONLY
- **Item:**
  - `{event_id, seq, payload_hash, row_hash, station_code, epoch, activation{id, activated_by, role, activated_at, ownership, mode, snapshot_version, main_probe}, event_type, session_key, employee_id, operation_id, good_qty, defect_qty, rework_qty, source, received_at, client_time, local_status, reasons[], evidence{employee_qr_sha256, operation_qr_sha256, snapshot_version}}`.
- **Per-event result:** `{event_id, seq, state, reason_code, review[], duplicate?}`. No business table is written.
  - `STAGED`: waits for a second person. `review[]` lists what they must look at:
    - `PROVISIONAL:<local reasons>`, `OWNERSHIP_UNVERIFIED`, `ACTIVATION_PROVISIONAL`;
    - `FENCED`, `STATION_UNKNOWN`, `ACTIVATOR_INVALID`, `ACTIVATOR_REVOKED`, `ACTIVATION_MISMATCH`, `ACTIVATION_MISSING`. These are **hard**: discard only;
    - `POSSIBLE_DUPLICATE_START`, `CONFLICT_OVERLAP`, `QC_HOLD_NOW`, `EMPLOYEE_INACTIVE_NOW`, `MAIN_SESSION_NOT_OPEN`.
  - `LOCAL_REJECTED`: recorded, never applied.
  - `REFUSED`: not stored. Reasons are `IDEMPOTENCY_PAYLOAD_CONFLICT`, `NODE_MISMATCH`, `LOCAL_SEQUENCE_CONFLICT` or `EVENT_INVALID`.
- **Replay:** a replay returns the stored current state (it may be `APPLIED` by then) with `duplicate:true`.
- **Activation pinning:** the first import of `(node, activation.id)` pins `activated_by`, which is the four-eyes reference.
- **Node mapping** (sync label):
  - `STAGED` with no review → `STAGED` ("sent to Main, awaiting approval, NOT official");
  - `STAGED` with review, `REJECTED_ON_APPLY`, `RETRY` or `REFUSED` → `QUARANTINED` ("needs review, NOT official");
  - `APPLIED` → `APPLIED` (official);
  - `DISCARDED` → `DISCARDED`;
  - `LOCAL_REJECTED` → `RECORDED`;
  - no answer → local `RETRY` (resend).
- `GET /api/standby/v1/ledger?after_seq=&limit=` (node token) returns `[{event_id, seq, state, reason_code, review_reasons, server_session_id, decided_by, decided_at}]`.

## Review and decision (admin/manager session, same-origin JSON, flag ON)
- `GET /admin/incidents` lists each activation: node, station, `activated_by`, counts by state, open, flagged, last handback.
- `GET /admin/quarantine?node_id=` lists everything waiting for a person: `STAGED`, `RETRY`, `REJECTED_ON_APPLY`.
- `GET /admin/preview?node_id&station_code&action=apply|retry|discard&event_ids=a,b` is read-only. It returns `{events[{…, review, live, hard, activated_by}], clean[], needs_review[], hard[], manifest_sha256}`.
  - The manifest is `sha256(canonical({action, node_id, station_code, events:[{event_id, seq, payload_hash, state, review, live}] by seq}))`.
- `POST /admin/decisions {decision_id (UUID), node_id, station_code, action: apply|retry|discard, event_ids[] (≤200), manifest_sha256, note}`:
  - **Refused (nothing applied):**
    - 403 `APPROVER_ROLE_REQUIRED`, or 403 `FOUR_EYES` when the caller is the activator;
    - 409 `MANIFEST_MISMATCH`, `NOT_ACTIONABLE`, `HARD_CONFLICT` (apply), `EVENT_NOT_IN_INCIDENT`, `DECISION_ID_REUSED`;
    - 400 when the note is under 5 characters for a discard or for flagged events.
  - **Apply:**
    - It runs in seq order through `WorkSessionRepository` with `request_id = EMG-<event_id>`, `device_uuid = STANDBY:<node>` and the event's `received_at` (trusted-time policy).
    - QC is re-checked first.
    - Result per event:
      - `APPLIED` with a `server_session_id`;
      - `REJECTED_ON_APPLY` with `QC_HOLD`, `START_NOT_APPLIED` or `MAIN_REJECTED:<type>`;
      - `RETRY` with `TEMPORARY_FAILURE`.
  - **Replay** with the same `decision_id` and body returns the stored result with `duplicate:true`.
  - Every decision writes `standby_decisions` plus an append-only `standby_audit` row.
- `POST /admin/events/<id>/resolve {action, note, decision_id?, manifest_sha256?}` is a one-event decision. The same rules apply.

## Reconcile, handback
- `GET /api/standby/v1/reconcile[?upto=N]` returns `{max_seq, count, missing_seqs[], last_row_hash, by_state}`, up to N when given.
- `POST /api/standby/v1/handback {station_code, activation_id, epoch, frozen:true, max_seq (=hwm), count, last_row_hash (=hash at hwm), activated_by, requested_by}`.
  - Without `frozen` the answer is `409 NOT_FROZEN`.
  - At most one PENDING handback per node and station.
- `POST /admin/handbacks/<id>/approve`:
  - **Refused:**
    - 403 when the caller is not admin/manager, or is the activator or the requester;
    - 409 unless the ledger 1..hwm is contiguous, `count` and the row hash at hwm match, and every event of the station is `APPLIED`/`DISCARDED`/`LOCAL_REJECTED`.
  - **On approval:** the grant is revoked, and a signed receipt `mesflow.standby_handback_receipt/1` is issued containing `max_seq`, `last_row_hash` and `activation_id`.
  - A repeat call by the same approver returns the same receipt (`duplicate:true`).
- `POST /admin/handbacks/<id>/reject {note ≥5}` makes it REJECTED. The node's poll then returns it to FROZEN.
- The node returns to NORMAL **only** when the receipt verifies (`max_seq` and hash equal its own frozen mark).
- `GET /admin/audit`, and `GET /admin/console` (minimal HTML UI with strict CSP, served from outside `/static`: 404 while the flag is OFF).

## Node revoke
`POST /api/standby/v1/admin/nodes/<node_id>/revoke {reason}` (admin, same-origin JSON) is for a lost, stolen or suspect laptop.
- The token stops working (401), and all of the node's live grants are revoked in the same transaction.
- To re-enrol: create a new node with a new token, issue new grants, and have each activator change their PIN.

## Feature flag and rollback
- **Migration 0064 downgrade is guarded** (QA I7): it locks the 8 tables, then refuses if any row exists. Empty tables are dropped. `MESFLOW_STANDBY_DOWNGRADE=archive` (after a verified dump) moves them to `standby_archive_<UTC>`; `packaging/restore-standby-archive.sql` restores them. Preferred rollback: keep 0064, flag OFF. See RUNBOOK RB-8.
- `MESFLOW_STANDBY_ENABLED=1` turns on `/api/standby/v1/*`. Any other value gives 404. Production default: unset.
- **Rollback:**
  1. Set the flag OFF.
  2. Run `alembic downgrade 0063_kiosk_device_details`; this drops only the 8 standby tables (and the audit trigger function).
  3. Deploy the previous image by digest.
- The node keeps every event PENDING in its outbox until a later import succeeds (rehearsed in E2E: 125 PENDING kept across a Main downgrade and upgrade).
