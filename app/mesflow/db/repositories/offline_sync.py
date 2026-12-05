from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from mesflow.db.connection import fetch_all, fetch_one, transaction
from mesflow.db.repositories.base import ConflictError, NotFoundError, RepositoryError
from mesflow.db.repositories.execution import WorkSessionRepository
from mesflow.domain.qr_identity import (AmbiguousEmployeeQR, AmbiguousOperationQR,
                                        resolve_employee_id, resolve_operation_id)
from mesflow.domain.policy import STARTABLE_TYPES, type_in_sql



def _positive_int(value) -> int | None:
    """Một id do thiết bị gửi lên, hoặc None nếu nó không phải id.

    Cố ý khắt khe: chỉ nhận số nguyên dương. Chuỗi rỗng, 0, 'null', rác --
    tất cả rơi về đường giải theo chuỗi quét được, chứ không được biến thành
    một id nào đó.
    """
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _retryable_reason_code(exc: Exception) -> str:
    """Nhãn cho một sự kiện được giữ lại chờ thử lại.

    Tem trùng có nhãn riêng vì việc cần làm khác hẳn: mọi
    RETRYABLE_CONFLICT khác tự đúng lại khi công đoạn trước nhập số hoặc người
    khác kết thúc việc của họ, còn cái này chỉ hết khi có người in lại tem.
    """
    if isinstance(exc, AmbiguousOperationQR):
        return 'AMBIGUOUS_OPERATION_QR'
    if isinstance(exc, AmbiguousEmployeeQR):
        return 'AMBIGUOUS_EMPLOYEE_QR'
    return 'RETRYABLE_CONFLICT'
from mesflow.services.kiosk_reconciliation import ReconciliationResult, compute_missing, ranges


# Snapshot offline chỉ mang loại Operation MỞ ĐƯỢC session. Thiết bị dùng
# snapshot này làm danh sách việc khi mất mạng; một bàn SỬA HÀNG trong đó là
# một dòng việc mà server sẽ từ chối lúc đồng bộ ngược -- tức là công đã làm
# nhưng không ghi được, đúng thứ chế độ offline sinh ra để tránh.
STARTABLE_ONLY_O = type_in_sql(STARTABLE_TYPES, 'o')
# THE working-set eligibility rule (aliases o = operations, po = its PO).
# /api/lookup reports the same verdict as `cacheable`, so a kiosk never
# decides lifecycle itself.
WS_ELIGIBLE_WHERE = (f"po.status='IN_PROGRESS' AND o.status NOT IN ('COMPLETED','CANCELLED') "
                     f"AND {STARTABLE_ONLY_O}")

BUSINESS_ERRORS = (ValueError, ConflictError, NotFoundError, RepositoryError)

# Thử lại tối đa bao nhiêu lần trước khi coi là hỏng hẳn. Thử mãi không được
# thì phải dừng -- nhưng dừng một cách NHÌN THẤY ĐƯỢC, có reason_code riêng,
# chứ không im lặng bỏ như trước.
MAX_RETRY_ATTEMPTS = 8


def _is_retryable(exc: Exception) -> bool:
    """Lỗi này có thể tự hết theo thời gian không?

    ConflictError là đụng độ TRẠNG THÁI: OP nguồn chưa có sản lượng để cấp,
    Operation chưa được phép bắt đầu, session khác đang mở trên cùng chỗ. Tất
    cả đều có thể đúng lại khi công đoạn phía trước nhập số hoặc người khác kết
    thúc việc của họ. Trước đây chúng bị ghi 'rejected' -- trạng thái cuối --
    nên thiết bị bỏ luôn sự kiện, và một ca làm việc CÓ THẬT biến mất chỉ vì
    lúc đồng bộ thì thứ tự chưa tới.

    ValueError / NotFoundError là dữ liệu sai hoặc thực thể không tồn tại: mã
    nhân viên không có, Operation đã bị xoá. Thời gian không chữa được, thử lại
    chỉ tốn công -- những cái này FINAL ngay.

    Mặc định nghiêng về "thử lại được": đoán sai theo hướng này chỉ tốn vài lần
    gửi lại rồi RETRY_EXHAUSTED; đoán sai theo hướng kia thì mất dữ liệu sản
    xuất, không lấy lại được.
    """
    return isinstance(exc, ConflictError)


def _canonical_hash(event: dict[str, Any]) -> str:
    encoded = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _normalized_quality(event: dict[str, Any]) -> str:
    quality = str(event.get('time_quality') or 'unknown').lower()
    return quality if quality in {'synced', 'estimated', 'unknown'} else 'unknown'


def _event_time(value: Any, quality: str, epoch: Any = None):
    if quality != 'synced':
        return None
    if not value and epoch:
        try:
            return datetime.fromtimestamp(int(epoch), tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            return None
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None


def scoped_request_id(kiosk_id: str, event_id: str) -> str:
    """Business idempotency key of one device's event, namespaced by the
    authenticated kiosk identity.

    client_event_id is chosen by the DEVICE and is only unique per device: the
    firmware builds it from its configured DEVICE_ID label and a local counter
    (``ESP32-KIOSK-001-0000000006``). Two physical boards that carry the same
    label therefore send the same ids for different work. The raw id is still
    used first (unchanged for every non-colliding kiosk and for every row
    written before this fix); this scoped key is used only when the raw key is
    provably held by another kiosk.
    """
    return f'kiosk:{kiosk_id}:{event_id}'


def _raw_key_taken_by_other_action(request_id: str, action: str) -> bool:
    """True when the raw key already holds a DIFFERENT action (another kiosk's
    START vs this kiosk's FINISH, say). WorkSessionRepository._replay() would
    raise a ConflictError there, which the retry lifecycle would treat as
    retryable forever; such a key is simply not ours."""
    row = fetch_one('SELECT action FROM kiosk_idempotency WHERE request_id=%s', (request_id,))
    return bool(row) and str(row.get('action') or '').upper() != action


def _session_of(output: dict[str, Any]) -> dict[str, Any]:
    session = output.get('session') if isinstance(output, dict) else None
    return session if isinstance(session, dict) else {}


class OfflineSyncRepository:
    """Process durable kiosk events using production API idempotency keys.

    WorkSessionRepository owns the production transaction. Its advisory-lock +
    kiosk_idempotency row makes a lost HTTP response safe: replaying the exact
    client_event_id cannot create or finish a session twice. This ledger adds
    payload identity, kiosk ordering and offline audit metadata.
    """

    def snapshot(self, kiosk_id: str, station_code: str = '', include_operations: bool = True) -> dict[str, Any]:
        from mesflow.db.connection import fetch_all
        employees = fetch_all("""SELECT id,employee_no,employee_no code,name,qr,active
            FROM employees WHERE active=TRUE ORDER BY employee_no""")
        # `o.id` đi kèm code/qr chứ không thay chúng.
        #
        # An toàn với firmware v1 -- đã kiểm bằng mã nguồn, không phải đoán:
        # esp-kiosk/esp/mesflow_app.cpp dựng một DeserializationOption::Filter
        # liệt kê ĐÍCH DANH các khoá nó giữ (qr/name/po/part cho operations),
        # nên ArduinoJson vứt mọi khoá lạ NGAY TRONG LÚC phân tích: không cấp
        # phát, không tốn RAM, không thể tràn tài liệu.
        #
        # Vì sao đáng thêm: đây là thứ duy nhất còn thiếu để một sự kiện
        # offline có thể tự mang danh tính bất biến theo mình. Chừng nào
        # snapshot chỉ có mã, thiết bị chỉ có thể gửi lại mã, và đường phát lại
        # buộc phải giải một chuỗi có thể đã mơ hồ đi kể từ lúc chụp snapshot.
        # Firmware chưa dùng tới; server sẵn sàng trước.
        # Working-set callers get operations from working_set() instead.
        operations = [] if not include_operations else fetch_all(f"""SELECT o.id,o.code,o.name,o.qr,po.code po,p.code part,
                   %s::text station_code,o.status,po.status po_status
            FROM operations o
            JOIN production_orders po ON po.id=o.production_order_id
            LEFT JOIN parts p ON p.id=o.part_id
            WHERE po.status='IN_PROGRESS' AND o.status NOT IN ('COMPLETED','CANCELLED')
              AND {STARTABLE_ONLY_O}
            ORDER BY po.code,o.code""", (station_code,))
        revision_source = json.dumps({'e': employees, 'o': operations}, default=str, sort_keys=True, separators=(',', ':'))
        revision = hashlib.sha256(revision_source.encode()).hexdigest()[:20]
        return {
            'schema_version': 1,
            # Codex audit: was `datetime.now().astimezone()` --
            # the HOST/container OS-local timezone (whatever the `TZ` env
            # var or system tzdata happens to be), not an explicit business
            # timezone. Only ever "worked" because every compose file
            # currently sets TZ=Asia/Ho_Chi_Minh; a container started
            # without that env var would silently generate a snapshot
            # timestamp in a different zone. This is a pure freshness
            # marker (compared for equality/staleness by the kiosk, not
            # displayed as business-local wall time), so UTC with an
            # explicit offset is the correct, environment-independent choice.
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'revision': revision,
            'kiosk_id': kiosk_id,
            'employees': employees,
            'workers': employees,
            'operations': operations,
        }

    # Recent-activity windows for working-set priority (see kiosk_working_set).
    WS_SCAN_WINDOW = '12 hours'
    WS_PO_ACTIVITY_WINDOW = '7 days'

    def cacheable(self, operation_id: int) -> bool:
        """Would this operation be eligible for a kiosk working set now?"""
        row = fetch_one(f"""SELECT EXISTS(SELECT 1 FROM operations o
            JOIN production_orders po ON po.id=o.production_order_id
            WHERE o.id=%s AND {WS_ELIGIBLE_WHERE}) ok""", (operation_id,))
        return bool(row and row['ok'])

    def working_set(self, kiosk_id: str, station_code: str, capacity: int,
                    since: tuple[int, str] | None, delta: bool = False) -> dict[str, Any]:
        """Server-owned, capacity-bounded, versioned operation working set.

        Opt-in (``?working_set=1``); the legacy ``snapshot()`` is untouched.
        One transaction under a per-kiosk advisory lock, so two concurrent
        syncs of one kiosk can never be issued the same ``seq`` for different
        content. History rows are only ever inserted.
        """
        from mesflow.domain import kiosk_working_set as ws
        # Recency only from scans attributed to this canonical identity by a
        # verified kiosk token (payload.kiosk_uuid, set by /api/lookup), never
        # from a raw header; its share is capped in select_working_set().
        devices = (kiosk_id,) if kiosk_id else ()
        def bookkeep(cur, eligible, selected, eligible_ids, selected_ids):
            """DELTA bookkeeping; runs in the SAME locked transaction as the
            selection, so a later seq never carries an older selection."""
            base = None
            seq = None
            state: dict[int, dict[str, Any]] = {}
            cur.execute("""SELECT seq,revision,capacity,entries FROM kiosk_working_set_manifests
                WHERE kiosk_id=%s ORDER BY seq DESC LIMIT 1""", (kiosk_id,))
            latest = cur.fetchone()
            if since is not None:
                cur.execute("""SELECT seq,revision,capacity,entries FROM kiosk_working_set_manifests
                    WHERE kiosk_id=%s AND seq=%s AND revision=%s""", (kiosk_id, since[0], since[1]))
                found = cur.fetchone()
                if found:
                    base = ws.Manifest(int(found['seq']), found['revision'], int(found['capacity']),
                                       tuple((int(i), str(h)) for i, h in found['entries']))
            if base is not None:
                gone = [i for i, _ in base.entries if i not in selected_ids]
                if gone:
                    cur.execute(f"""SELECT o.id,o.status,po.status po_status,{STARTABLE_ONLY_O} startable
                        FROM operations o LEFT JOIN production_orders po ON po.id=o.production_order_id
                        WHERE o.id = ANY(%s)""", (gone,))
                    state = {int(r['id']): r for r in cur.fetchall()}
            entries, revision, instructions = ws.plan(selected, capacity, base=base,
                                                      eligible_ids=eligible_ids, state=state)
            if latest and latest['revision'] == revision and int(latest['capacity']) == capacity:
                seq = int(latest['seq'])
            else:
                seq = (int(latest['seq']) if latest else 0) + 1
                cur.execute("""INSERT INTO kiosk_working_set_manifests
                    (kiosk_id,seq,revision,capacity,eligible_total,entries)
                    VALUES(%s,%s,%s,%s,%s,%s)""",
                    (kiosk_id, seq, revision, capacity, len(eligible), Jsonb([list(e) for e in entries])))
                # Bounded bookkeeping (not business history): keep the
                # newest MANIFEST_RETENTION bases; older ones => REPLACE.
                cur.execute("""DELETE FROM kiosk_working_set_manifests
                    WHERE kiosk_id=%s AND seq <= %s""", (kiosk_id, seq - ws.MANIFEST_RETENTION))
            return base, seq, entries, revision, instructions

        # 1) Selection. REPLACE-only kiosks (all current firmware) write
        #    nothing and take no lock. DELTA-capable kiosks select AND publish
        #    inside one transaction under a per-kiosk advisory lock.
        with transaction() as conn:
            with conn.cursor() as cur:
                if delta:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('kiosk_working_set:' || %s, 0))", (kiosk_id,))
                cur.execute(f"""SELECT o.id,o.code,o.name,o.qr,po.code po,p.code part,
                           %s::text station_code,o.status,po.status po_status,po.id po_id
                    FROM operations o
                    JOIN production_orders po ON po.id=o.production_order_id
                    LEFT JOIN parts p ON p.id=o.part_id
                    WHERE {WS_ELIGIBLE_WHERE}""", (station_code,))
                eligible = cur.fetchall()
                cur.execute("""SELECT operation_id, extract(epoch FROM max(started_at))::float8 at
                    FROM work_sessions WHERE ended_at IS NULL AND operation_id IS NOT NULL
                    GROUP BY operation_id""")
                active_at = {int(r['operation_id']): float(r['at'] or 0) for r in cur.fetchall()}
                scanned: dict[int, float] = {}
                if devices:
                    # Raw ids this kiosk logs scans under (uuid, legacy device_id)
                    # keep the (device_uuid, occurred_at) index in play; the
                    # verified kiosk_uuid decides attribution.
                    cur.execute("SELECT device_id FROM kiosk_identities WHERE device_uuid=%s", (kiosk_id,))
                    ident = cur.fetchone()
                    raw_ids = sorted({kiosk_id, *([str(ident['device_id'])] if ident and ident['device_id'] else [])})
                    cur.execute(f"""SELECT operation_id, extract(epoch FROM max(occurred_at))::float8 at
                        FROM kiosk_events
                        WHERE device_uuid = ANY(%s) AND payload_json->>'kiosk_uuid' = %s
                          AND event_type='SCAN_OPERATION' AND operation_id IS NOT NULL
                          AND occurred_at > CURRENT_TIMESTAMP - interval '{self.WS_SCAN_WINDOW}'
                        GROUP BY operation_id""", (raw_ids, kiosk_id))
                    scanned = {int(r['operation_id']): float(r['at']) for r in cur.fetchall()}
                cur.execute(f"""SELECT o.production_order_id po_id, extract(epoch FROM max(ws.started_at))::float8 at
                    FROM work_sessions ws JOIN operations o ON o.id=ws.operation_id
                    WHERE ws.started_at > CURRENT_TIMESTAMP - interval '{self.WS_PO_ACTIVITY_WINDOW}'
                    GROUP BY o.production_order_id""")
                po_activity = {int(r['po_id']): float(r['at']) for r in cur.fetchall()}
                selected = ws.select_working_set(eligible, capacity, active_ids=set(active_at),
                                                 scanned_at=scanned, po_activity_at=po_activity,
                                                 active_started_at=active_at)
                # Ambiguity is judged against EVERY operation (like the online
                # resolver), but only rows matching a selected row's scan forms
                # can be candidates -- fetch just those, not the whole table.
                qr_forms, code_forms, proj_forms = ws.alias_query_forms(selected)
                cur.execute("""SELECT id,qr,code FROM operations
                    WHERE upper(qr) = ANY(%s) OR upper(code) = ANY(%s)
                       OR (left(upper(qr),6)='WF|OP|' AND qr ~ '[^ -~]'
                           AND upper(regexp_replace(qr,'[^ -~]','','g')) = ANY(%s))""",
                            (qr_forms, code_forms, proj_forms))
                index = ws.AliasIndex.build(cur.fetchall())
                for row in selected:
                    row['alias_flags'] = index.flags(row)
                if delta:
                    base, seq, entries, revision, instructions = bookkeep(
                        cur, eligible, selected, {int(r['id']) for r in eligible}, {int(r['id']) for r in selected})
        eligible_ids = {int(r['id']) for r in eligible}
        selected_ids = {int(r['id']) for r in selected}
        active_eligible = {i for i in active_at if i in eligible_ids}
        if not delta:
            base = None
            seq = None
            entries, revision, instructions = ws.plan(selected, capacity, base=None,
                                                      eligible_ids=eligible_ids, state={})
        ws.number_instructions(instructions)
        tiers: dict[str, int] = {}
        for row in selected:
            tiers[row['priority']] = tiers.get(row['priority'], 0) + 1
        return {
            'schema': ws.WS_SCHEMA,
            'seq': seq,
            'revision': revision,
            'base_seq': base.seq if base else None,
            'base_revision': base.revision if base else None,
            'requested_base': {'seq': since[0], 'revision': since[1]} if since else None,
            'delta_capable': delta,
            'capacity': capacity,
            'eligible_total': len(eligible),
            'selected_total': len(selected),
            'truncated': len(eligible) > len(selected),
            'protected_active_sessions': sum(1 for r in selected if r['priority'] == 'ACTIVE_SESSION'),
            # Open work beyond the device's hard capacity cannot be cached; it
            # is reported, never silently dropped (most recent starts are kept).
            'active_sessions_total': len(active_eligible),
            'active_sessions_omitted': len(active_eligible - selected_ids),
            'priority_counts': tiers,
            'order': [i for i, _ in entries],
            **instructions,
        }

    def _existing(self, kiosk_id: str, event_id: str):
        # Idempotency is per authenticated kiosk identity (migration 0067):
        # the same client_event_id from a DIFFERENT kiosk is a different event.
        return fetch_one('SELECT * FROM kiosk_client_events WHERE kiosk_id=%s AND client_event_id=%s',
                         (kiosk_id, event_id))

    @staticmethod
    def _business_once(kiosk_id: str, event_id: str, action: str, call, is_ours) -> dict[str, Any]:
        """Run a START/FINISH business call keyed first by the raw event id,
        then by the kiosk-scoped key when the raw key provably belongs to
        another kiosk.

        The raw attempt keeps exactly-once for every retry of an event
        processed before this fix (its outcome is stored under the raw key).
        It is NOT ours when the stored replay is another kiosk's outcome
        (``is_ours`` false) or when the raw key already holds a different
        action. The action is checked again after a locked ConflictError,
        because another kiosk may claim the key between the pre-check and
        WorkSessionRepository's advisory lock; any other ConflictError is the
        genuine business result and is re-raised unchanged."""
        scoped = scoped_request_id(kiosk_id, event_id)
        if _raw_key_taken_by_other_action(event_id, action):
            return call(scoped)
        try:
            output = call(event_id)
        except ConflictError:
            if _raw_key_taken_by_other_action(event_id, action):
                return call(scoped)
            raise
        if output.get('idempotent_replay') and not is_ours(output):
            output = call(scoped)
        return output

    @classmethod
    def _start_once(cls, kiosk_id: str, event_id: str, data: dict[str, Any]) -> dict[str, Any]:
        # A raw-key START replay is ours only if it opened a session for THIS
        # identity; otherwise it is another device's session and must never be
        # adopted.
        return cls._business_once(
            kiosk_id, event_id, 'START',
            lambda key: WorkSessionRepository().start({**data, 'request_id': key, 'device_uuid': kiosk_id}),
            lambda out: str(_session_of(out).get('device_uuid') or '') == kiosk_id)

    @classmethod
    def _finish_once(cls, kiosk_id: str, event_id: str, session_id: int, data: dict[str, Any]) -> dict[str, Any]:
        # A raw-key FINISH replay is ours only if it closed the very session
        # this event targets.
        return cls._business_once(
            kiosk_id, event_id, 'FINISH',
            lambda key: WorkSessionRepository().finish(session_id, {**data, 'request_id': key}),
            lambda out: _positive_int(_session_of(out).get('id')) == int(session_id))

    @staticmethod
    def _ingest_telemetry(kiosk_id: str, event_id: str, record: dict[str, Any]) -> dict[str, Any]:
        """kiosk_events.event_uuid is globally UNIQUE and its ON CONFLICT only
        bumps received_at, so a colliding id from another kiosk would be
        swallowed into that kiosk's row. Keep the raw id unless another device
        owns it: checked before the insert (common case, never touches the
        other row) and again on the returned row, which also covers two kiosks
        racing for the same new id."""
        from mesflow.db.repositories.analytics import KioskEventRepository
        repo = KioskEventRepository()
        owner = fetch_one('SELECT device_uuid FROM kiosk_events WHERE event_uuid=%s', (event_id,))
        if owner and str(owner.get('device_uuid') or '') != kiosk_id:
            return repo.ingest({**record, 'event_uuid': scoped_request_id(kiosk_id, event_id), 'device_uuid': kiosk_id})
        row = repo.ingest({**record, 'event_uuid': event_id, 'device_uuid': kiosk_id})
        if str((row or {}).get('device_uuid') or '') != kiosk_id:
            row = repo.ingest({**record, 'event_uuid': scoped_request_id(kiosk_id, event_id), 'device_uuid': kiosk_id})
        return row

    def _record(self, kiosk_id: str, event: dict[str, Any], payload_hash: str,
                status: str, result: dict[str, Any], session_id: int | None = None,
                reason_code: str = '', reason: str = '') -> None:
        quality = _normalized_quality(event)
        # 'sync_source' is set by the kiosk only when replaying a
        # previously-ACKed event during DR reconciliation (see
        # esp-kiosk/esp/mesflow_app.cpp's runGenerationReconciliation()); a
        # normal first-time sync omits it and keeps the column's own
        # 'OFFLINE_SYNC' default. This is how a reconciliation-triggered
        # conflict is told apart from an ordinary one for the Session
        # Exceptions KIOSK_SYNC_CONFLICT branch (see analytics.py) without a
        # dedicated column.
        source = 'RECONCILE_REPLAY' if str(event.get('sync_source') or '').lower() == 'reconcile_replay' else 'OFFLINE_SYNC'
        try:
            with transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute("""INSERT INTO kiosk_client_events(
                        client_event_id,payload_hash,kiosk_id,local_sequence,local_session_id,
                        session_trace_id,event_type,event_time,time_quality,device_uptime_ms,
                        boot_id,snapshot_revision,source,status,reason_code,reason,server_session_id,
                        payload_json,result_json,processed_at)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)
                      ON CONFLICT(kiosk_id, client_event_id) DO UPDATE SET
                        attempt_count=kiosk_client_events.attempt_count+1,
                        last_attempt_at=CURRENT_TIMESTAMP,
                        status=CASE WHEN kiosk_client_events.status IN ('accepted','duplicate')
                                    THEN kiosk_client_events.status ELSE EXCLUDED.status END,
                        reason_code=CASE WHEN kiosk_client_events.status IN ('accepted','duplicate')
                                    THEN kiosk_client_events.reason_code ELSE EXCLUDED.reason_code END,
                        reason=CASE WHEN kiosk_client_events.status IN ('accepted','duplicate')
                                    THEN kiosk_client_events.reason ELSE EXCLUDED.reason END""", (
                        str(event['client_event_id']), payload_hash, kiosk_id,
                        int(event.get('local_sequence') or 0), str(event.get('local_session_id') or ''),
                        str(event.get('session_trace_id') or ''), str(event.get('event_type') or '').upper(),
                        _event_time(event.get('event_time'), quality, event.get('event_time_epoch')), quality,
                        int(event.get('device_uptime_ms') or 0), str(event.get('boot_id') or ''),
                        str(event.get('offline_snapshot_revision') or ''), source, status, reason_code, reason,
                        session_id, Jsonb(event), Jsonb(result)))
                    cur.execute("""UPDATE kiosk_identities SET
                        last_sequence_received=GREATEST(last_sequence_received,%s)
                        WHERE device_uuid=%s""",
                        (int(event.get('local_sequence') or 0), kiosk_id))
        except UniqueViolation:
            # Codex audit: two threads
            # posting the EXACT same event concurrently can both pass the
            # `existing = self._existing(event_id)` check above (neither has
            # committed yet -- plain SELECT, no lock) and both reach this
            # INSERT. `ON CONFLICT(kiosk_id, client_event_id)` only arbitrates THAT
            # constraint; kiosk_client_events also has a separate
            # UNIQUE(kiosk_id, local_sequence) constraint
            # (uq_kiosk_client_event_sequence), which the loser of the race
            # can violate instead -- an unhandled UniqueViolation that used
            # to propagate all the way to a bare 409 with no `results` key,
            # exactly the flake this test caught.
            #
            # Re-check by client_event_id (not silently swallow-and-return):
            # if a row for THIS event_id now exists, a concurrent peer
            # request already recorded it -- fine, nothing lost, the
            # underlying business effect (WorkSessionRepository.start()/
            # finish(), already called above) is itself idempotent and only
            # ran its real effect once. If no such row exists, this was a
            # genuine conflict between two DIFFERENT events racing for the
            # same (kiosk_id, local_sequence) slot -- a real client protocol
            # bug, not safe to swallow, so it re-raises.
            if self._existing(kiosk_id, str(event['client_event_id'])) is None:
                raise

    def process_event(self, kiosk_id: str, station_id: int | None, event: dict[str, Any]) -> dict[str, Any]:
        event_id = str(event.get('client_event_id') or event.get('event_id') or '').strip()
        if not event_id:
            return {'client_event_id': '', 'status': 'rejected', 'reason_code': 'CLIENT_EVENT_ID_REQUIRED'}
        event = dict(event)
        event['client_event_id'] = event_id
        payload_hash = _canonical_hash(event)
        existing = self._existing(kiosk_id, event_id)
        # 'retryable' KHÔNG phải trạng thái cuối -- đó là cả điểm của nó. Dòng
        # ở trạng thái này phải được XỬ LÝ LẠI, không được coi là bản sao và
        # trả về ngay. Thiếu đúng chỗ này thì vòng đời retry chỉ ghi được nhật
        # ký đẹp mà chẳng bao giờ thử lại lần nào.
        if existing and str(existing.get('status') or '') == 'retryable':
            existing = None
        if existing:
            if existing['payload_hash'] != payload_hash:
                return {'client_event_id': event_id, 'status': 'rejected', 'reason_code': 'IDEMPOTENCY_PAYLOAD_CONFLICT'}
            # A genuine replay (reboot-before-local-ACK, lost response retry,
            # or DR reconciliation resending an already-ACKed event -- see
            # audit failure case B/C/E). Not an error: this is the exact
            # protection kiosk_client_events' UNIQUE(client_event_id) exists
            # for. Tracked (not silently a no-op) so the admin view can show
            # a real duplicate count instead of the previous "invisible"
            # behavior -- audit section 11/4.
            with transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute("""UPDATE kiosk_identities SET
                        duplicate_replay_count=duplicate_replay_count+1,
                        last_sequence_received=GREATEST(last_sequence_received,%s)
                        WHERE device_uuid=%s""",
                        (int(existing.get('local_sequence') or 0), kiosk_id))
            return {'client_event_id': event_id, 'status': 'duplicate', 'server_session_id': existing.get('server_session_id')}

        sequence = int(event.get('local_sequence') or event.get('device_sequence') or 0)
        if sequence <= 0:
            return {'client_event_id': event_id, 'status': 'rejected', 'reason_code': 'LOCAL_SEQUENCE_REQUIRED'}
        sequence_owner = fetch_one('SELECT client_event_id FROM kiosk_client_events WHERE kiosk_id=%s AND local_sequence=%s', (kiosk_id, sequence))
        if sequence_owner and sequence_owner['client_event_id'] != event_id:
            return {'client_event_id': event_id, 'status': 'rejected', 'reason_code': 'LOCAL_SEQUENCE_CONFLICT'}
        event['local_sequence'] = sequence
        kind = str(event.get('event_type') or '').upper()
        # The device's own trusted clock reading (only
        # non-None when time_quality=='synced' -- see _event_time()), threaded
        # into WorkSessionRepository so an offline-synced session's
        # started_at/ended_at reflects when the operator actually acted, not
        # merely when this sync request happened to reach the server (which
        # can be minutes to hours later after a real network outage).
        # WorkSessionRepository re-validates skew/ordering itself before
        # trusting it (see trusted_event_time()) -- this is best-effort, not
        # a bypass of that check.
        occurred_at = _event_time(event.get('event_time'), _normalized_quality(event), event.get('event_time_epoch'))
        try:
            if kind == 'START':
                worker_qr = str(event.get('employee_qr') or event.get('worker_qr') or '')
                operation_qr = str(event.get('operation_qr') or '')
                # Danh tính bất biến nếu thiết bị gửi kèm; chuỗi quét được chỉ
                # là đường lui. Một id không bao giờ mơ hồ đi theo thời gian,
                # còn một mã thì có -- và một sự kiện offline có thể nằm trong
                # hàng đợi hàng giờ, thừa thời gian để mã của nó bị đổi tên.
                explicit_operation_id = _positive_int(event.get('operation_id'))
                explicit_employee_id = _positive_int(event.get('employee_id'))
                # LIMIT 1 cũ ở đây cũng ĐOÁN, y như đường Operation ngay bên
                # dưới, và ở chế độ offline thì cả một lô sự kiện được áp dụng
                # hàng loạt: không ai đứng nhìn để thấy công vừa ghi sang tên
                # người khác.
                try:
                    employee = {'id': explicit_employee_id} if explicit_employee_id else {
                        'id': resolve_employee_id(worker_qr)}
                except NotFoundError:
                    employee = None
                # LIMIT 1 cũ ở đây ĐOÁN khi một mã trùng ở nhiều Part -- và
                # đường này còn nguy hiểm hơn kiosk trực tuyến: sự kiện offline
                # được áp dụng hàng loạt, không ai đứng nhìn để phát hiện sản
                # lượng vào nhầm công đoạn. Resolver chung từ chối ca mơ hồ, và
                # ConflictError được phân loại là RETRYABLE nên sự kiện được giữ
                # lại chờ người in lại tem thay vì mất luôn.
                try:
                    operation = {'id': explicit_operation_id} if explicit_operation_id else {
                        'id': resolve_operation_id(operation_qr)}
                except NotFoundError:
                    operation = None
                if not employee:
                    raise NotFoundError('employee missing or inactive')
                if not operation:
                    raise NotFoundError('operation missing')
                output = self._start_once(kiosk_id, event_id, {
                    'employee_id': employee['id'],
                    'operation_id': operation['id'], 'station_id': station_id,
                    'occurred_at': occurred_at,
                })
                session_id = int(output['session']['id'])
            elif kind == 'FINISH':
                local_session_id = str(event.get('local_session_id') or '')
                if local_session_id.startswith('SERVER:'):
                    session_id = int(local_session_id.split(':', 1)[1])
                else:
                    start = fetch_one("""SELECT server_session_id FROM kiosk_client_events
                        WHERE kiosk_id=%s AND local_session_id=%s AND event_type='START'
                          AND status='accepted' ORDER BY local_sequence LIMIT 1""",
                        (kiosk_id, local_session_id))
                    if not start or not start.get('server_session_id'):
                        raise ConflictError('offline START chưa được đồng bộ')
                    session_id = int(start['server_session_id'])
                output = self._finish_once(kiosk_id, event_id, session_id, {
                    'good_qty': event.get('good_qty', 0),
                    'defect_qty': event.get('defect_qty', 0),
                    'rework_qty': event.get('repairable_qty', event.get('rework_qty', 0)),
                    'note': 'OFFLINE SYNC',
                    'occurred_at': occurred_at,
                })
            elif kind:
                # Codex audit: this batch envelope was never
                # START/FINISH-only -- an offline kiosk queues EVERY event it
                # captures while disconnected (session lifecycle AND generic
                # device telemetry like ERROR) through this one endpoint for
                # ordered, idempotent delivery, same as it does for
                # START/FINISH. Telemetry (anything that isn't START/FINISH)
                # goes to kiosk_events -- the existing generic ingest table
                # /api/kiosk/events itself writes to (see KioskEventRepository
                # .ingest()) -- rather than WorkSessionRepository, which has
                # no notion of a non-session event. Idempotency here is
                # kiosk_events.event_uuid's own UNIQUE constraint (ON
                # CONFLICT DO UPDATE SET received_at, never a second row/
                # notification), on top of this method's own kiosk_client_events
                # dedup above -- belt and suspenders across a retry AND a
                # legitimate replay from a different sync path.
                telemetry = self._ingest_telemetry(kiosk_id, event_id, {
                    'station_id': station_id,
                    'event_type': kind, 'severity': str(event.get('severity') or 'INFO'),
                    'message': str(event.get('message') or ''), 'payload': event,
                })
                session_id = None
                kiosk_event_id = telemetry.get('id')
            else:
                raise ValueError('event_type is required')
        except BUSINESS_ERRORS as exc:
            attempts = int((self._existing(kiosk_id, event_id) or {}).get('attempt_count') or 0)
            if _is_retryable(exc) and attempts < MAX_RETRY_ATTEMPTS:
                # Máy chủ GIỮ dòng ở trạng thái retryable kèm lý do (nhìn thấy
                # được), còn thiết bị nhận 'transient' -- đúng thứ firmware
                # hiện tại đã hiểu là "giữ lại và gửi lại". Không đổi ESP.
                result = {'client_event_id': event_id, 'status': 'transient',
                          'reason_code': _retryable_reason_code(exc), 'reason': str(exc)}
                self._record(kiosk_id, event, payload_hash, 'retryable', result,
                             reason_code=_retryable_reason_code(exc), reason=str(exc))
                return result
            # Tem trùng vẫn GIỮ LẠI sự kiện (mất một sự kiện offline là mất
            # công có thật của một người đã làm), nhưng phải có nhãn riêng:
            # 'RETRYABLE_CONFLICT' chung chung trộn nó lẫn với "OP nguồn chưa
            # có hàng", và người trực không tìm ra được những sự kiện chỉ chờ
            # một việc duy nhất -- in lại tem.
            if isinstance(exc, (AmbiguousOperationQR, AmbiguousEmployeeQR)):
                reason_code = _retryable_reason_code(exc)
            else:
                reason_code = 'RETRY_EXHAUSTED' if _is_retryable(exc) else 'BUSINESS_REJECT'
            result = {'client_event_id': event_id, 'status': 'rejected',
                      'reason_code': reason_code, 'reason': str(exc)}
            self._record(kiosk_id, event, payload_hash, 'rejected', result,
                         reason_code=reason_code, reason=str(exc))
            return result
        except Exception as exc:            # noqa: BLE001 - hạ tầng, không phải nghiệp vụ
            # Lỗi hạ tầng/CSDL: thiết bị vẫn nhận 'transient' và giữ sự kiện.
            # Nhưng trước đây KHÔNG ghi dòng nào, nên phía máy chủ không có dấu
            # vết gì -- không ai biết có bao nhiêu sự kiện đang kẹt và vì sao.
            # Nay ghi 'retryable': không phải trạng thái cuối, chỉ là để nhìn
            # thấy được. Việc ghi này tự nó có thể hỏng nếu CSDL đang chết, nên
            # nó được bọc riêng và không bao giờ che mất câu trả lời cho thiết bị.
            result = {'client_event_id': event_id, 'status': 'transient',
                      'reason_code': 'TEMPORARY_FAILURE', 'reason': str(exc)[:300]}
            try:
                self._record(kiosk_id, event, payload_hash, 'retryable', result,
                             reason_code='TEMPORARY_FAILURE', reason=str(exc)[:300])
            except Exception:               # noqa: BLE001 - ghi nhật ký không được làm hỏng phản hồi
                pass
            return result

        result = {'client_event_id': event_id, 'status': 'accepted', 'server_session_id': session_id}
        if kind not in ('START', 'FINISH'):
            result['kiosk_event_id'] = kiosk_event_id
        self._record(kiosk_id, event, payload_hash, 'accepted', result, session_id=session_id)
        return result

    def reconcile(self, kiosk_id: str, seq_min: int, seq_max: int,
                   recent_event_ids: list[str]) -> dict[str, Any]:
        """DR reconciliation manifest compare -- audit section 7.

        The kiosk sends its local sequence range plus the event_ids it
        believes are already ACKed (its retained recent-ACK replay window).
        This never trusts the kiosk's belief about WHAT was accepted --
        only compares against what kiosk_client_events actually has a row
        for, terminal status or not. A REJECTED row still counts as
        "received" (the server resolved it; it does not need replay). Only
        a true gap -- a sequence/event_id the server has never seen at all
        -- is reported missing. Bounded to a sane manifest size so a
        misbehaving/very-old device can't force an unbounded query.
        """
        seq_min = max(int(seq_min or 0), 0)
        seq_max = max(int(seq_max or 0), seq_min)
        if seq_max - seq_min > 5000:
            seq_min = seq_max - 5000
        recent_event_ids = [str(x) for x in (recent_event_ids or [])][:500]

        rows = fetch_all(
            'SELECT local_sequence, client_event_id FROM kiosk_client_events '
            'WHERE kiosk_id=%s AND local_sequence BETWEEN %s AND %s',
            (kiosk_id, seq_min, seq_max),
        ) if seq_max >= seq_min else []
        known_sequences = {int(r['local_sequence']) for r in rows}

        known_event_ids: set[str] = set()
        if recent_event_ids:
            existing_rows = fetch_all(
                'SELECT client_event_id FROM kiosk_client_events WHERE kiosk_id=%s AND client_event_id = ANY(%s)',
                (kiosk_id, recent_event_ids),
            )
            known_event_ids = {r['client_event_id'] for r in existing_rows}

        result: ReconciliationResult = compute_missing(seq_min, seq_max, known_sequences, recent_event_ids, known_event_ids)

        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'UPDATE kiosk_identities SET last_generation_id=(SELECT generation_id FROM server_generation WHERE id=1) '
                    'WHERE device_uuid=%s',
                    (kiosk_id,),
                )

        return {
            'missing_sequences': result.missing_sequences,
            'missing_ranges': ranges(result.missing_sequences),
            'missing_event_ids': result.missing_event_ids,
        }
