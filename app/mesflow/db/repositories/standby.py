"""Main side of Local Standby (ADR-002), behind MESFLOW_STANDBY_ENABLED.

* snapshot(): READ-ONLY (plain SELECTs, no row locks, no writes) -- normal
  mode costs Main one query batch per poll and changes nothing.
* import_events(): the only write path, used after Main recovers. Idempotent
  per event UUID and per (node, seq). Ownership is fenced by the station
  grant epoch. Only events the standby CONFIRMED, under a live grant and a
  valid activator, are applied -- and they are applied through the existing
  OfflineSyncRepository, so every Main rule (employee active, PO running,
  readiness, overlap, idempotent session start/finish) is re-checked and a
  replay can never count output twice. Everything else is QUARANTINED for a
  person to resolve.
* handback approve(): only when the ledger reconciles exactly with the
  node's journal and nothing is RETRY/QUARANTINED; it revokes the grant
  (fencing any straggler) and returns a signed receipt. Never automatic.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.types.json import Jsonb

from mesflow.db.connection import fetch_all, fetch_one, transaction
from mesflow.db.repositories.base import ConflictError, NotFoundError
from mesflow.db.repositories.scheduling import operation_wip
from mesflow.domain import standby_signing
from mesflow.domain.policy import STARTABLE_TYPES, type_in_sql

ACTIVATOR_ROLES = ('supervisor', 'manager', 'admin')
PIN_ITERATIONS = 600_000
SOFT_LIMIT_H = int(os.environ.get('MESFLOW_STANDBY_SOFT_LIMIT_HOURS', '12'))
HARD_LIMIT_H = int(os.environ.get('MESFLOW_STANDBY_HARD_LIMIT_HOURS', '72'))
MAX_BATCH = 25


def enabled() -> bool:
    return os.environ.get('MESFLOW_STANDBY_ENABLED', '').strip() == '1'


def _signing() -> tuple[bytes, str]:
    seed = standby_signing.seed_from_hex(os.environ.get('MESFLOW_STANDBY_SIGNING_KEY', ''))
    return seed, os.environ.get('MESFLOW_STANDBY_KEY_ID', 'standby-k1').strip() or 'standby-k1'


def _site_id() -> str:
    return os.environ.get('MESFLOW_STANDBY_SITE_ID', '').strip() or 'SITE-DEFAULT'


def _h(text: Any) -> str:
    return hashlib.sha256(str(text or '').strip().upper().encode('utf-8')).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def token_sha256(token: str) -> str:
    return hashlib.sha256(str(token or '').encode('utf-8')).hexdigest()


class StandbyRepository:
    # ------------------------------------------------------------ node admin
    def create_node(self, node_id: str, name: str, actor: str) -> dict:
        token = secrets.token_urlsafe(32)
        with transaction() as conn, conn.cursor() as cur:
            cur.execute('INSERT INTO standby_nodes(node_id,name,token_sha256,created_by) VALUES(%s,%s,%s,%s) RETURNING node_id,name,created_at',
                        (node_id, name, token_sha256(token), actor))
            row = cur.fetchone()
        return {**row, 'token': token}                      # shown once, stored only as SHA-256

    def node_for_token(self, token: str) -> dict | None:
        if not token:
            return None
        return fetch_one('SELECT node_id,name FROM standby_nodes WHERE token_sha256=%s AND revoked_at IS NULL',
                         (token_sha256(token),))

    def revoke_node(self, node_id: str, actor: str, reason: str) -> dict:
        """Lost/stolen/compromised laptop: its token stops working and every live
        grant of the node is revoked in the same transaction (later imports FENCED)."""
        with transaction() as conn, conn.cursor() as cur:
            cur.execute('UPDATE standby_nodes SET revoked_at=CURRENT_TIMESTAMP WHERE node_id=%s AND revoked_at IS NULL RETURNING node_id',
                        (node_id,))
            if not cur.fetchone():
                raise NotFoundError('standby node not found or already revoked')
            cur.execute("""UPDATE standby_station_grants SET revoked_at=CURRENT_TIMESTAMP, revoked_by=%s, revoke_reason=%s
                           WHERE node_id=%s AND revoked_at IS NULL RETURNING station_id, epoch""",
                        (actor, ('NODE REVOKED: ' + str(reason or ''))[:300], node_id))
            grants = cur.fetchall()
        return {'node_id': node_id, 'revoked': True, 'grants_revoked': grants}

    def grant_station(self, node_id: str, station_id: int, actor: str, days: int = 30) -> dict:
        with transaction() as conn, conn.cursor() as cur:
            cur.execute('SELECT 1 FROM standby_nodes WHERE node_id=%s AND revoked_at IS NULL', (node_id,))
            if not cur.fetchone():
                raise NotFoundError('standby node not found')
            cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('standby-grant-%s' % station_id,))
            cur.execute('SELECT id FROM standby_station_grants WHERE station_id=%s AND revoked_at IS NULL', (station_id,))
            if cur.fetchone():
                raise ConflictError('station already has a live standby grant; revoke it first (single writer)')
            cur.execute('SELECT COALESCE(max(epoch),0)+1 e FROM standby_station_grants WHERE station_id=%s', (station_id,))
            epoch = cur.fetchone()['e']
            cur.execute("""INSERT INTO standby_station_grants(node_id,station_id,epoch,valid_until,created_by)
                           VALUES(%s,%s,%s,CURRENT_TIMESTAMP + make_interval(days => %s),%s) RETURNING *""",
                        (node_id, station_id, epoch, days, actor))
            return cur.fetchone()

    def revoke_grant(self, station_id: int, actor: str, reason: str, cur=None) -> dict | None:
        sql = """UPDATE standby_station_grants SET revoked_at=CURRENT_TIMESTAMP, revoked_by=%s, revoke_reason=%s
                 WHERE station_id=%s AND revoked_at IS NULL RETURNING *"""
        if cur is not None:
            cur.execute(sql, (actor, reason[:300], station_id))
            return cur.fetchone()
        with transaction() as conn, conn.cursor() as c:
            c.execute(sql, (actor, reason[:300], station_id))
            return c.fetchone()

    def set_activator_pin(self, user_id: int, pin: str) -> None:
        pin = str(pin or '')
        if len(pin) < 8:
            raise ValueError('standby PIN must have at least 8 characters')
        salt = secrets.token_bytes(16)
        kdf = {'alg': 'pbkdf2_sha256', 'iterations': PIN_ITERATIONS, 'salt': salt.hex(),
               'hash': hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), salt, PIN_ITERATIONS).hex()}
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("""INSERT INTO standby_activators(user_id,pin_kdf) VALUES(%s,%s)
                           ON CONFLICT(user_id) DO UPDATE SET pin_kdf=EXCLUDED.pin_kdf, updated_at=CURRENT_TIMESTAMP, revoked_at=NULL""",
                        (user_id, Jsonb(kdf)))

    # -------------------------------------------------------------- snapshot
    def snapshot(self, node_id: str) -> dict:
        """Signed snapshot for one node. Plain SELECTs only (no FOR UPDATE, no writes)."""
        now = datetime.now(timezone.utc)
        employees = fetch_all('SELECT id,employee_no,name,qr,active FROM employees ORDER BY id')
        ops = fetch_all(f"""SELECT o.*, o.status operation_status, po.status po_status, po.code po_code,
                   po.planned_quantity, p.code part_code,
                   src.done_qty source_done_qty, src.repaired_qty source_repaired_qty,
                   pred.id predecessor_id, pred.status predecessor_status, pred.done_qty predecessor_done_qty,
                   COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c
                     WHERE c.source_operation_id=o.input_source_operation_id AND c.source_qty_kind=o.input_source_kind),0) source_consumed_qty,
                   EXISTS(SELECT 1 FROM work_sessions ws WHERE ws.operation_id=o.input_source_operation_id) source_started,
                   EXISTS(SELECT 1 FROM qc_inspections q WHERE q.operation_id=o.id AND q.status<>'COMPLETED') qc_open
              FROM operations o JOIN production_orders po ON po.id=o.production_order_id
              LEFT JOIN parts p ON p.id=o.part_id
              LEFT JOIN operations src ON src.id=o.input_source_operation_id
              LEFT JOIN operations pred ON pred.id=o.predecessor_operation_id
             WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED') AND o.status NOT IN ('COMPLETED','CANCELLED')
               AND {type_in_sql(STARTABLE_TYPES, 'o')}
             ORDER BY o.id""")
        op_items = []
        for o in ops:
            item = dict(o)
            supplied = int(item.get('source_repaired_qty') or 0) if str(item.get('input_source_kind') or 'GOOD').upper() == 'REWORK' \
                else int(item.get('source_done_qty') or 0)
            item['input_available_qty'] = max(supplied - int(item.get('source_consumed_qty') or 0), 0)
            pred = {'done_qty': item.get('predecessor_done_qty'), 'operation_status': item.get('predecessor_status')} \
                if item.get('predecessor_id') else None
            wip = operation_wip(item, pred)
            reason = wip['readiness_reason']
            startable = bool(wip['actionable']) and str(item.get('po_status')).upper() == 'IN_PROGRESS'
            if str(item.get('po_status')).upper() != 'IN_PROGRESS':
                reason = 'PO_NOT_IN_PROGRESS'
            if item.get('input_flow_enabled') and item.get('input_source_operation_id') and not item.get('source_started'):
                startable, reason = False, 'INPUT_SOURCE_NOT_STARTED'
            op_items.append({'id': int(item['id']), 'code': item.get('code') or '', 'name': item.get('name') or '',
                             'po_code': item.get('po_code') or '', 'part_code': item.get('part_code') or '',
                             'startable': startable, 'blocked_reason': '' if startable else reason,
                             'qc_hold': bool(item.get('qc_open')),
                             'qr_sha256': [_h(item['qr'])] if item.get('qr') else []})
        grants = fetch_all("""SELECT g.epoch, g.valid_until, g.node_id, s.id station_id, s.code station_code
                                FROM standby_station_grants g JOIN stations s ON s.id=g.station_id
                               WHERE g.node_id=%s AND g.revoked_at IS NULL AND g.valid_until > CURRENT_TIMESTAMP""", (node_id,))
        sessions = fetch_all("""SELECT ws.id, ws.employee_id, ws.operation_id, ws.started_at, s.code station_code
                                  FROM work_sessions ws LEFT JOIN stations s ON s.id=ws.station_id
                                 WHERE ws.status='OPEN' ORDER BY ws.id""")
        activators = fetch_all(f"""SELECT u.username, u.role, a.pin_kdf FROM standby_activators a JOIN users u ON u.id=a.user_id
                                    WHERE a.revoked_at IS NULL AND u.active AND lower(u.role) IN ({','.join(['%s'] * len(ACTIVATOR_ROLES))})""",
                                 ACTIVATOR_ROLES)
        revoked_activators = fetch_all("""SELECT u.username FROM standby_activators a JOIN users u ON u.id=a.user_id
                                           WHERE a.revoked_at IS NOT NULL OR NOT u.active""")
        doc = {
            'schema': 'mesflow.standby_snapshot/1', 'site_id': _site_id(), 'node_id': node_id,
            'version': int(time.time() * 1000),
            'issued_at': _iso(now), 'soft_expires_at': _iso(now + timedelta(hours=SOFT_LIMIT_H)),
            'hard_expires_at': _iso(now + timedelta(hours=HARD_LIMIT_H)),
            'employees': [{'id': int(e['id']), 'employee_no': e['employee_no'], 'name': e['name'], 'active': bool(e['active']),
                           'qr_sha256': _h(e['qr'] or ('WF|EMP|' + str(e['employee_no']))), 'no_sha256': _h(e['employee_no'])}
                          for e in employees if e['active']],
            'operations': op_items,
            'open_sessions': [{'id': int(s['id']), 'employee_id': s['employee_id'], 'operation_id': s['operation_id'],
                               'station_code': s.get('station_code') or '', 'started_at': _iso(s['started_at'])} for s in sessions],
            'activators': [{'username': str(a['username']).lower(), 'role': str(a['role']).lower(), 'pin_kdf': a['pin_kdf']}
                           for a in activators],
            'grants': [{'station_code': g['station_code'], 'station_id': int(g['station_id']), 'node_id': g['node_id'],
                        'epoch': int(g['epoch']), 'valid_until': _iso(g['valid_until'])} for g in grants],
            'revocations': {'employee_ids': [int(e['id']) for e in employees if not e['active']],
                            'activators': sorted({str(a['username']).lower() for a in revoked_activators}),
                            'key_ids': [k.strip() for k in os.environ.get('MESFLOW_STANDBY_REVOKED_KEY_IDS', '').split(',') if k.strip()]},
        }
        seed, key_id = _signing()
        return standby_signing.sign_document(seed, key_id, doc)

    # ---------------------------------------------------------------- import
    def _result(self, item: dict, state: str, reason: str = '', **extra) -> dict:
        return {'event_id': item['event_id'], 'seq': item.get('seq'), 'state': state, 'reason_code': reason, **extra}

    def _store(self, item: dict, node_id: str, state: str, reason: str, result: dict, session_id=None) -> None:
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("""INSERT INTO standby_import_events(event_id,node_id,seq,payload_hash,row_hash,station_code,epoch,
                             event_type,local_status,state,reason_code,server_session_id,payload,result,received_at)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT(event_id) DO UPDATE SET state=EXCLUDED.state, reason_code=EXCLUDED.reason_code,
                             server_session_id=COALESCE(EXCLUDED.server_session_id, standby_import_events.server_session_id),
                             result=EXCLUDED.result, attempts=standby_import_events.attempts+1, imported_at=CURRENT_TIMESTAMP
                           WHERE standby_import_events.state IN ('RETRY')""",
                        (item['event_id'], node_id, int(item['seq']), item['payload_hash'], item['row_hash'],
                         str(item.get('station_code') or ''), int(item.get('epoch') or 0), str(item.get('event_type') or ''),
                         str(item.get('local_status') or ''), state, reason, session_id, Jsonb(item), Jsonb(result),
                         item['received_at']))

    def _station(self, code: str) -> dict | None:
        return fetch_one('SELECT id,code FROM stations WHERE code=%s', (code,))

    def _fence(self, item: dict, node_id: str, station: dict | None) -> str:
        if not station:
            return 'STATION_UNKNOWN'
        epoch = int(item.get('epoch') or 0)
        if epoch <= 0 or (item.get('activation') or {}).get('ownership') != 'VERIFIED':
            return 'OWNERSHIP_UNVERIFIED'
        g = fetch_one("""SELECT revoked_at, valid_until FROM standby_station_grants
                          WHERE node_id=%s AND station_id=%s AND epoch=%s""", (node_id, station['id'], epoch))
        received = datetime.fromisoformat(str(item['received_at']).replace('Z', '+00:00'))
        if not g:
            return 'FENCED'
        # Clock-independent fence: after an approved handback, nothing past the
        # sequence it reconciled can be imported (a wrong laptop clock cannot
        # backdate its way in).
        hb = fetch_one("""SELECT max(max_seq) m FROM standby_handbacks
                           WHERE node_id=%s AND station_code=%s AND state='APPROVED'""", (node_id, station['code']))
        if hb and hb['m'] is not None and int(item.get('seq') or 0) > int(hb['m']) and g['revoked_at'] is not None:
            return 'FENCED'
        if g['revoked_at'] is not None and g['revoked_at'] <= received:
            return 'FENCED'                                   # written after the grant was taken back
        if g['valid_until'] <= received:
            return 'FENCED'
        return ''

    def _activator_ok(self, item: dict) -> str:
        act = item.get('activation') or {}
        row = fetch_one("""SELECT u.active, lower(u.role) role, a.revoked_at FROM users u
                             LEFT JOIN standby_activators a ON a.user_id=u.id WHERE lower(u.username)=lower(%s)""",
                        (str(act.get('activated_by') or ''),))
        if not row or not row['active'] or row['role'] not in ACTIVATOR_ROLES:
            return 'ACTIVATOR_INVALID'
        activated = datetime.fromisoformat(str(act.get('activated_at')).replace('Z', '+00:00'))
        if row['revoked_at'] is not None and row['revoked_at'] <= activated:
            return 'ACTIVATOR_REVOKED'
        if act.get('mode') != 'CONFIRMED':
            return 'ACTIVATION_PROVISIONAL'
        return ''

    def _apply(self, item: dict, node_id: str, station: dict) -> tuple[str, str, dict, int | None]:
        """Apply through the existing offline-sync path (Main re-validates)."""
        from mesflow.db.repositories.offline_sync import OfflineSyncRepository
        kind = item['event_type']
        key = str(item.get('session_key') or '')
        mapped = {'client_event_id': item['event_id'], 'local_sequence': int(item['seq']), 'event_type': kind,
                  'event_time': item['received_at'], 'time_quality': 'synced', 'sync_source': 'standby',
                  'employee_id': item.get('employee_id'), 'operation_id': item.get('operation_id'),
                  'offline_snapshot_revision': str((item.get('evidence') or {}).get('snapshot_version') or '')}
        if kind == 'START':
            mapped['local_session_id'] = key
        elif kind == 'FINISH':
            if key.startswith('LS:'):
                start = fetch_one('SELECT state FROM standby_import_events WHERE event_id=%s', (key[3:],))
                if not start:
                    return 'RETRY', 'START_NOT_IMPORTED_YET', {}, None
                if start['state'] != 'APPLIED':
                    return 'QUARANTINED', 'START_NOT_APPLIED', {}, None
                mapped['local_session_id'] = key
            elif key.startswith('MAIN:'):
                mapped['local_session_id'] = 'SERVER:' + key[5:]
            mapped.update(good_qty=item.get('good_qty', 0), defect_qty=item.get('defect_qty', 0),
                          rework_qty=item.get('rework_qty', 0))
        out = OfflineSyncRepository().process_event('STANDBY:' + node_id, station['id'], mapped)
        status = out.get('status')
        if status in ('accepted', 'duplicate'):
            return 'APPLIED', '', out, out.get('server_session_id')
        if status == 'transient':
            return 'RETRY', out.get('reason_code') or 'TRANSIENT', out, None
        return 'QUARANTINED', 'MAIN_REJECTED:' + str(out.get('reason_code') or ''), out, None

    def import_events(self, node_id: str, events: list[dict]) -> list[dict]:
        if len(events) > MAX_BATCH:
            raise ValueError(f'at most {MAX_BATCH} events per batch')
        results = []
        for item in sorted(events, key=lambda e: int(e.get('seq') or 0)):
            try:
                item = {**item, 'event_id': str(uuid.UUID(str(item.get('event_id'))))}
            except ValueError:
                results.append({'event_id': str(item.get('event_id')), 'state': 'QUARANTINED', 'reason_code': 'EVENT_ID_INVALID'})
                continue
            existing = fetch_one('SELECT * FROM standby_import_events WHERE event_id=%s', (item['event_id'],))
            if existing and existing['payload_hash'] != item.get('payload_hash'):
                results.append(self._result(item, 'QUARANTINED', 'IDEMPOTENCY_PAYLOAD_CONFLICT', stored=False))
                continue
            if existing and existing['node_id'] != node_id:
                results.append(self._result(item, 'QUARANTINED', 'NODE_MISMATCH', stored=False))
                continue
            if existing and existing['state'] != 'RETRY':
                results.append(self._result(item, existing['state'], existing['reason_code'], duplicate=True,
                                            server_session_id=existing['server_session_id']))
                continue                                              # lost ACK: same answer, no second effect
            owner = fetch_one('SELECT event_id FROM standby_import_events WHERE node_id=%s AND seq=%s',
                              (node_id, int(item.get('seq') or 0)))
            if owner and str(owner['event_id']) != item['event_id']:
                results.append(self._result(item, 'QUARANTINED', 'LOCAL_SEQUENCE_CONFLICT', stored=False))
                continue
            station = self._station(str(item.get('station_code') or ''))
            state, reason, out, session_id = 'QUARANTINED', '', {}, None
            if item.get('local_status') == 'REJECTED':
                state, reason = 'LOCAL_REJECTED', ','.join(item.get('reasons') or [])
            elif item.get('local_status') != 'CONFIRMED_LOCAL':
                reason = 'PROVISIONAL:' + ','.join(item.get('reasons') or [])
            else:
                reason = self._fence(item, node_id, station) or self._activator_ok(item)
                if not reason:
                    state, reason, out, session_id = self._apply(item, node_id, station)
            result = self._result(item, state, reason, server_session_id=session_id)
            self._store(item, node_id, state, reason, {**result, 'main': out}, session_id)
            results.append(result)
        return results

    def resolve(self, event_id: str, action: str, actor: str, note: str) -> dict:
        """A person decides a QUARANTINED event: apply (Main re-validates) or discard."""
        row = fetch_one('SELECT * FROM standby_import_events WHERE event_id=%s', (event_id,))
        if not row:
            raise NotFoundError('import event not found')
        if row['state'] != 'QUARANTINED':
            raise ConflictError(f"only QUARANTINED events can be resolved (state={row['state']})")
        if len(str(note or '').strip()) < 5:
            raise ValueError('a resolution note (>=5 chars) is required')
        if action == 'discard':
            state, reason, out, session_id = 'DISCARDED', row['reason_code'], {}, None
        elif action == 'apply':
            item = row['payload']
            station = self._station(str(item.get('station_code') or ''))
            if not station:
                raise ConflictError('station unknown')
            state, reason, out, session_id = self._apply(item, row['node_id'], station)
            if state != 'APPLIED':
                with transaction() as conn, conn.cursor() as cur:
                    cur.execute("UPDATE standby_import_events SET result=%s WHERE event_id=%s",
                                (Jsonb({**(row['result'] or {}), 'last_apply_attempt': out, 'last_apply_reason': reason}), event_id))
                raise ConflictError(f'Main refused to apply: {reason}')
        else:
            raise ValueError('action must be apply or discard')
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("""UPDATE standby_import_events SET state=%s, server_session_id=COALESCE(%s,server_session_id),
                             resolved_by=%s, resolved_at=CURRENT_TIMESTAMP, resolution_note=%s,
                             result=result || %s WHERE event_id=%s AND state='QUARANTINED' RETURNING event_id,state""",
                        (state, session_id, actor, str(note)[:500], Jsonb({'resolution': out}), event_id))
            return cur.fetchone()

    # ------------------------------------------------------------- reconcile
    def reconcile(self, node_id: str) -> dict:
        agg = fetch_one('SELECT COALESCE(max(seq),0) max_seq, count(*) n FROM standby_import_events WHERE node_id=%s', (node_id,))
        missing = fetch_all("""SELECT g s FROM generate_series(1, %s) g
                                WHERE NOT EXISTS(SELECT 1 FROM standby_import_events e WHERE e.node_id=%s AND e.seq=g)
                                LIMIT 200""", (int(agg['max_seq']), node_id))
        last = fetch_one('SELECT row_hash FROM standby_import_events WHERE node_id=%s ORDER BY seq DESC LIMIT 1', (node_id,))
        states = {r['state']: r['n'] for r in fetch_all(
            'SELECT state, count(*) n FROM standby_import_events WHERE node_id=%s GROUP BY state', (node_id,))}
        return {'node_id': node_id, 'max_seq': int(agg['max_seq']), 'count': int(agg['n']),
                'missing_seqs': [int(r['s']) for r in missing], 'last_row_hash': last['row_hash'] if last else '0' * 64,
                'by_state': states}

    # -------------------------------------------------------------- handback
    def request_handback(self, node_id: str, body: dict) -> dict:
        hid = str(uuid.uuid4())
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM standby_handbacks WHERE node_id=%s AND station_code=%s AND state='PENDING'",
                        (node_id, str(body.get('station_code') or '')))
            row = cur.fetchone()
            if row:
                return {'handback_id': str(row['id']), 'state': 'PENDING', 'existing': True}
            cur.execute("""INSERT INTO standby_handbacks(id,node_id,station_code,activation_id,epoch,max_seq,event_count,
                             last_row_hash,requested_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (hid, node_id, str(body.get('station_code') or ''), int(body.get('activation_id') or 0),
                         int(body.get('epoch') or 0), int(body.get('max_seq') or 0), int(body.get('count') or 0),
                         str(body.get('last_row_hash') or ''), str(body.get('requested_by') or '')[:80]))
        return {'handback_id': hid, 'state': 'PENDING'}

    def handback(self, handback_id: str, node_id: str | None = None) -> dict:
        row = fetch_one('SELECT * FROM standby_handbacks WHERE id=%s', (handback_id,))
        if not row or (node_id and row['node_id'] != node_id):
            raise NotFoundError('handback not found')
        return {'handback_id': str(row['id']), 'state': row['state'], 'station_code': row['station_code'],
                'receipt': row['receipt'] if row['state'] == 'APPROVED' else None}

    def list_handbacks(self) -> list[dict]:
        return fetch_all('SELECT id,node_id,station_code,state,max_seq,event_count,requested_by,requested_at,decided_by,decided_at FROM standby_handbacks ORDER BY requested_at DESC LIMIT 100')

    def approve_handback(self, handback_id: str, actor: str, note: str = '') -> dict:
        row = fetch_one('SELECT * FROM standby_handbacks WHERE id=%s', (handback_id,))
        if not row:
            raise NotFoundError('handback not found')
        if row['state'] != 'PENDING':
            raise ConflictError(f"handback is {row['state']}")
        rec = self.reconcile(row['node_id'])
        problems = []
        if rec['missing_seqs']:
            problems.append(f"missing seqs {rec['missing_seqs'][:10]}")
        if rec['max_seq'] != int(row['max_seq']) or rec['count'] != int(row['event_count']):
            problems.append(f"ledger {rec['count']}/{rec['max_seq']} != node {row['event_count']}/{row['max_seq']}")
        if rec['last_row_hash'] != row['last_row_hash']:
            problems.append('last row hash differs')
        for bad in ('RETRY', 'QUARANTINED'):
            if rec['by_state'].get(bad):
                problems.append(f"{rec['by_state'][bad]} {bad} event(s) not resolved")
        if problems:
            raise ConflictError('handback not reconciled: ' + '; '.join(problems))
        station = self._station(row['station_code'])
        seed, key_id = _signing()
        receipt = standby_signing.sign_document(seed, key_id, {
            'schema': 'mesflow.standby_handback_receipt/1', 'handback_id': str(row['id']), 'node_id': row['node_id'],
            'station_code': row['station_code'], 'approved_by': actor, 'approved_at': _iso(datetime.now(timezone.utc)),
            'last_row_hash': row['last_row_hash'], 'max_seq': int(row['max_seq']), 'event_count': int(row['event_count']),
            'ledger': rec['by_state']})
        with transaction() as conn, conn.cursor() as cur:
            if station:
                self.revoke_grant(station['id'], actor, 'HANDBACK ' + str(row['id']), cur=cur)
            cur.execute("""UPDATE standby_handbacks SET state='APPROVED', decided_by=%s, decided_at=CURRENT_TIMESTAMP,
                             note=%s, receipt=%s WHERE id=%s AND state='PENDING' RETURNING id""",
                        (actor, str(note or '')[:500], Jsonb(receipt), handback_id))
            if not cur.fetchone():
                raise ConflictError('handback changed concurrently')
        return {'handback_id': str(row['id']), 'state': 'APPROVED', 'receipt': receipt,
                'grant_revoked': bool(station)}

    def quarantined(self, node_id: str | None = None) -> list[dict]:
        sql = "SELECT event_id,node_id,seq,station_code,event_type,state,reason_code,received_at,payload FROM standby_import_events WHERE state='QUARANTINED'"
        params: tuple = ()
        if node_id:
            sql += ' AND node_id=%s'
            params = (node_id,)
        return fetch_all(sql + ' ORDER BY node_id, seq LIMIT 500', params)
