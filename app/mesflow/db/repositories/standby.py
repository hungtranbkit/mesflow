"""Main side of Local Standby (ADR-002), behind MESFLOW_STANDBY_ENABLED.

* snapshot(): READ-ONLY (plain SELECTs, no row locks, no writes) -- normal
  mode costs Main one query batch per poll and changes nothing.
* import_events(): STAGING ONLY. Every emergency event, CONFIRMED_LOCAL
  included, is stored in standby_import_events as STAGED with the review
  reasons Main can see (provisional flags, fencing, activator, overlap /
  possible duplicate START, QC hold now). Import never writes a business
  table. Idempotent per event UUID and per (node, seq).
* preview() / decide(): a SECOND authorised person (admin/manager, never the
  person who activated emergency) applies or discards a batch whose manifest
  hash they previewed. Apply re-validates Main's CURRENT rules through the
  normal WorkSessionRepository path (request_id EMG-<uuid>, so a lost ACK or
  a crash between commits cannot count twice). Business refusals become
  REJECTED_ON_APPLY, infrastructure errors RETRY -- both stay actionable
  (retry / discard with a reason); nothing is ever deleted.
* handback: requested by the node after it FROZE the station (high-water
  mark); approved by a second person only when the ledger up to that mark is
  complete, hash-identical and fully decided. Approval revokes the grant and
  returns a signed receipt. Never automatic.
* every decision is audited server-side (standby_decisions, standby_audit).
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
from mesflow.db.repositories.base import ConflictError, NotFoundError, RepositoryError
from mesflow.db.repositories.scheduling import operation_wip
from mesflow.domain import standby_signing
from mesflow.domain.policy import STARTABLE_TYPES, type_in_sql

ACTIVATOR_ROLES = ('supervisor', 'manager', 'admin')
PIN_ITERATIONS = 600_000
SOFT_LIMIT_H = int(os.environ.get('MESFLOW_STANDBY_SOFT_LIMIT_HOURS', '12'))
HARD_LIMIT_H = int(os.environ.get('MESFLOW_STANDBY_HARD_LIMIT_HOURS', '72'))
MAX_BATCH = 25
MAX_DECISION = 200
APPROVER_ROLES = ('admin', 'manager')
ACTIONABLE = ('STAGED', 'RETRY', 'REJECTED_ON_APPLY')     # waiting for a person
TERMINAL = ('APPLIED', 'DISCARDED', 'LOCAL_REJECTED')
# Reasons that can never be applied, only discarded with a note.
HARD_REASONS = ('FENCED', 'STATION_UNKNOWN', 'ACTIVATOR_INVALID', 'ACTIVATOR_REVOKED', 'ACTIVATION_MISMATCH',
                'ACTIVATION_MISSING')
DUP_LOOKBACK = timedelta(minutes=30)
# F5 (contracts v1.2): how the activator checked Main from a second path. Anything else (an older
# node, or a node with the check configured off) is flagged for review: fail closed, never silent.
SECOND_PATHS = ('PHONE_4G', 'OTHER_DEVICE', 'ADMIN_CONFIRMED')


class FourEyesError(PermissionError):
    """The caller is not allowed to make this decision (role or same person)."""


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


def _ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _canon(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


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
    # Admin decision (2026-12-03, after #82 QA): EVERY emergency event --
    # CONFIRMED_LOCAL included -- lands in STAGING first. Import never touches
    # a business table; nothing reaches the production ledger until a second,
    # authorised person approves it (decide()).
    def _result(self, item: dict, state: str, reason: str = '', **extra) -> dict:
        return {'event_id': item['event_id'], 'seq': item.get('seq'), 'state': state, 'reason_code': reason, **extra}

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
        received = _ts(item['received_at'])
        if not g:
            return 'FENCED'
        # Clock-independent fence: past an approved handback's frozen
        # high-water mark nothing can be imported for that station, whatever
        # the laptop clock says.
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
        if row['revoked_at'] is not None and row['revoked_at'] <= _ts(act.get('activated_at')):
            return 'ACTIVATOR_REVOKED'
        if act.get('mode') != 'CONFIRMED':
            return 'ACTIVATION_PROVISIONAL'
        return ''

    @staticmethod
    def _activation_fields(item: dict) -> dict:
        act = item.get('activation') or {}
        return {'station_code': str(item.get('station_code') or ''),
                'activated_by': str(act.get('activated_by') or '').strip().lower(),
                'activator_role': str(act.get('role') or '').lower(), 'activated_at': _ts(act.get('activated_at')),
                'mode': str(act.get('mode') or ''), 'ownership': str(act.get('ownership') or ''),
                'epoch': int(item.get('epoch') or 0)}

    def _register_activation(self, cur, node_id: str, item: dict) -> str:
        """First import of an activation pins who activated it (the four-eyes
        reference). A later event claiming different facts is a hard conflict."""
        aid = int((item.get('activation') or {}).get('id') or 0)
        if aid <= 0:
            return 'ACTIVATION_MISSING'
        f = self._activation_fields(item)
        cur.execute("""INSERT INTO standby_activations(node_id,activation_id,station_code,activated_by,activator_role,
                         activated_at,mode,ownership,epoch) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(node_id,activation_id) DO NOTHING""",
                    (node_id, aid, f['station_code'], f['activated_by'], f['activator_role'], f['activated_at'],
                     f['mode'], f['ownership'], f['epoch']))
        cur.execute('SELECT * FROM standby_activations WHERE node_id=%s AND activation_id=%s', (node_id, aid))
        row = cur.fetchone()
        same = all((row[k] == f[k]) if k != 'activated_at' else abs((row[k] - f[k]).total_seconds()) < 0.001 for k in f)
        return '' if same else 'ACTIVATION_MISMATCH'

    @staticmethod
    def _second_path(item: dict) -> str:
        act = item.get('activation') if isinstance(item.get('activation'), dict) else {}
        probe = act.get('main_probe') if isinstance(act.get('main_probe'), dict) else {}
        sp = probe.get('second_path')
        path = sp.get('path') if isinstance(sp, dict) else None
        return '' if path in SECOND_PATHS else 'SECOND_PATH_UNVERIFIED'

    def _live_checks(self, node_id: str, item: dict, batch_ids: set[str] = frozenset(), cur=None) -> list[str]:
        """Conditions re-read from Main NOW (preview and apply). Read-only."""
        q1 = (lambda sql, p: (cur.execute(sql, p), cur.fetchone())[1]) if cur is not None else fetch_one
        qa = (lambda sql, p: (cur.execute(sql, p), cur.fetchall())[1]) if cur is not None else fetch_all
        out: list[str] = []
        kind = str(item.get('event_type') or '')
        op_id, emp_id = item.get('operation_id'), item.get('employee_id')
        if kind == 'START':
            if op_id and q1("SELECT 1 x FROM qc_inspections WHERE operation_id=%s AND status<>'COMPLETED' LIMIT 1", (op_id,)):
                out.append('QC_HOLD_NOW')
            emp = q1('SELECT active FROM employees WHERE id=%s', (emp_id,)) if emp_id else None
            if not emp or not emp['active']:
                out.append('EMPLOYEE_INACTIVE_NOW')
            received = _ts(item['received_at'])
            own = 'STANDBY:' + node_id
            # This node's OWN sessions are skipped only when they come from the SAME activation (the node already
            # serialises those). A session it carried over at an EARLIER emergency's freeze is a real Main session
            # now: hiding it let an overlapping START preview clean and end REJECTED_ON_APPLY (laptop, 2026-12-06).
            act_id = int((item.get('activation') or {}).get('id') or 0)
            rows = qa("""SELECT w.id, w.operation_id, w.started_at, w.ended_at FROM work_sessions w
                          WHERE w.employee_id=%s AND COALESCE(w.start_request_id,'')<>%s
                            AND w.started_at <= %s AND (w.ended_at IS NULL OR w.ended_at > %s)
                            AND NOT (COALESCE(w.device_uuid,'')=%s AND EXISTS (
                                SELECT 1 FROM standby_import_events x WHERE x.node_id=%s AND x.activation_id=%s
                                   AND 'EMG-'||x.event_id::text = w.start_request_id))""",
                      (emp_id, 'EMG-' + item['event_id'], received, received, own, node_id, act_id)) if emp_id else []
            for r in rows:
                out.append('POSSIBLE_DUPLICATE_START' if r['operation_id'] == op_id else 'CONFLICT_OVERLAP')
            if 'UNKNOWN_PRIOR_OUTCOME' in (item.get('reasons') or []) and emp_id:
                since = _ts((item.get('activation') or {}).get('activated_at')) - DUP_LOOKBACK
                if q1("""SELECT 1 x FROM work_sessions WHERE employee_id=%s AND COALESCE(device_uuid,'')<>%s
                           AND started_at BETWEEN %s AND %s LIMIT 1""", (emp_id, own, since, received)):
                    out.append('POSSIBLE_DUPLICATE_START')
        elif kind == 'FINISH':
            key = str(item.get('session_key') or '')
            if key.startswith('LS:') and key[3:] not in batch_ids:
                start = q1('SELECT state FROM standby_import_events WHERE event_id=%s', (key[3:],))
                if not start or start['state'] != 'APPLIED':
                    out.append('START_NOT_APPLIED')
            elif key.startswith('MAIN:'):
                ws = q1('SELECT status FROM work_sessions WHERE id=%s', (int(key[5:]),))
                if not ws or ws['status'] != 'OPEN':
                    out.append('MAIN_SESSION_NOT_OPEN')
        return sorted(set(out))

    def import_events(self, node_id: str, events: list[dict]) -> list[dict]:
        if len(events) > MAX_BATCH:
            raise ValueError(f'at most {MAX_BATCH} events per batch')
        results = []
        for item in sorted(events, key=lambda e: int(e.get('seq') or 0)):
            try:
                item = {**item, 'event_id': str(uuid.UUID(str(item.get('event_id'))))}
                int(item.get('seq'))
                _ts(item.get('received_at'))
            except (TypeError, ValueError):
                results.append({'event_id': str(item.get('event_id')), 'state': 'REFUSED', 'reason_code': 'EVENT_INVALID'})
                continue
            existing = fetch_one('SELECT * FROM standby_import_events WHERE event_id=%s', (item['event_id'],))
            if existing and existing['payload_hash'] != item.get('payload_hash'):
                results.append(self._result(item, 'REFUSED', 'IDEMPOTENCY_PAYLOAD_CONFLICT', stored=False))
                continue
            if existing and existing['node_id'] != node_id:
                results.append(self._result(item, 'REFUSED', 'NODE_MISMATCH', stored=False))
                continue
            if existing:                                       # lost ACK: same answer, no second effect
                results.append(self._result(item, existing['state'], existing['reason_code'], duplicate=True,
                                            review=existing['review_reasons'],
                                            server_session_id=existing['server_session_id']))
                continue
            station = self._station(str(item.get('station_code') or ''))
            review: list[str] = []
            state = 'STAGED'
            if item.get('local_status') == 'REJECTED':
                state = 'LOCAL_REJECTED'
            else:
                if item.get('local_status') != 'CONFIRMED_LOCAL':
                    review.append('PROVISIONAL:' + ','.join(item.get('reasons') or []))
                for code in (self._fence(item, node_id, station), self._activator_ok(item), self._second_path(item)):
                    if code:
                        review.append(code)
                # START_NOT_APPLIED is an ordering dependency, not a conflict: only checked at decision time.
                review += [c for c in self._live_checks(node_id, item) if c != 'START_NOT_APPLIED']
            reason = ','.join(review) if state == 'STAGED' else ','.join(item.get('reasons') or [])
            with transaction() as conn, conn.cursor() as cur:
                mismatch = self._register_activation(cur, node_id, item)
                if mismatch and state == 'STAGED':
                    review.append(mismatch)
                    reason = ','.join(review)
                cur.execute("""INSERT INTO standby_import_events(event_id,node_id,seq,payload_hash,row_hash,station_code,epoch,
                                 activation_id,event_type,local_status,state,reason_code,review_reasons,payload,result,received_at)
                               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT DO NOTHING RETURNING event_id""",
                            (item['event_id'], node_id, int(item['seq']), item['payload_hash'], item['row_hash'],
                             str(item.get('station_code') or ''), int(item.get('epoch') or 0),
                             int((item.get('activation') or {}).get('id') or 0), str(item.get('event_type') or ''),
                             str(item.get('local_status') or ''), state, reason, Jsonb(review), Jsonb(item),
                             Jsonb({'staged_review': review}), item['received_at']))
                if not cur.fetchone():
                    # A concurrent import of the same event won, or (node, seq) belongs to another event.
                    cur.execute('SELECT event_id FROM standby_import_events WHERE node_id=%s AND seq=%s',
                                (node_id, int(item['seq'])))
                    owner = cur.fetchone()
                    if owner and str(owner['event_id']) != item['event_id']:
                        results.append(self._result(item, 'REFUSED', 'LOCAL_SEQUENCE_CONFLICT', stored=False))
                        continue
                    cur.execute('SELECT state, reason_code, review_reasons FROM standby_import_events WHERE event_id=%s',
                                (item['event_id'],))
                    row = cur.fetchone()
                    results.append(self._result(item, row['state'], row['reason_code'], duplicate=True,
                                                review=row['review_reasons']))
                    continue
            results.append(self._result(item, state, reason, review=review))
        if results:
            with transaction() as conn, conn.cursor() as cur:
                states: dict[str, int] = {}
                for r in results:
                    states[r['state']] = states.get(r['state'], 0) + 1
                self._audit(cur, 'node:' + node_id, 'IMPORT_BATCH', node_id, '', '',
                            {'events': len(results), 'states': states,
                             'seqs': [r.get('seq') for r in results][:MAX_BATCH]})
        return results

    def ledger(self, node_id: str, after_seq: int = 0, limit: int = 500) -> list[dict]:
        return fetch_all("""SELECT event_id, seq, station_code, state, reason_code, review_reasons, server_session_id,
                                   decided_by, decided_at FROM standby_import_events
                             WHERE node_id=%s AND seq>%s ORDER BY seq LIMIT %s""",
                         (node_id, int(after_seq), max(1, min(int(limit), 1000))))

    # ------------------------------------------------------- review / apply
    @staticmethod
    def _audit(cur, actor: str, action: str, node_id: str, station_code: str, target: str, detail: dict) -> None:
        cur.execute("""INSERT INTO standby_audit(actor,action,node_id,station_code,target,detail)
                       VALUES(%s,%s,%s,%s,%s,%s)""",
                    (str(actor)[:80], action, node_id or '', station_code or '', str(target or '')[:80], Jsonb(detail)))

    @staticmethod
    def _manifest(action: str, node_id: str, station_code: str, rows: list[dict], live: dict[str, list[str]]) -> str:
        items = [{'event_id': str(r['event_id']), 'seq': int(r['seq']), 'payload_hash': r['payload_hash'],
                  'state': r['state'], 'review': sorted(r['review_reasons'] or []),
                  'live': sorted(live.get(str(r['event_id'])) or [])}
                 for r in sorted(rows, key=lambda r: int(r['seq']))]
        doc = {'action': action, 'node_id': node_id, 'station_code': station_code, 'events': items}
        return hashlib.sha256(_canon(doc).encode('utf-8')).hexdigest()

    @staticmethod
    def _hard(review: list[str], live: list[str]) -> list[str]:
        return sorted({c for c in list(review or []) + list(live or []) if c.split(':', 1)[0] in HARD_REASONS})

    def preview(self, node_id: str, station_code: str, action: str = 'APPLY', event_ids: list[str] | None = None) -> dict:
        """Read-only: exactly what a decision would act on, plus its manifest hash."""
        action = _action(action)
        rows = fetch_all("""SELECT e.event_id, e.seq, e.payload_hash, e.state, e.review_reasons, e.reason_code, e.event_type,
                                   e.payload, e.received_at, e.attempts, a.activated_by
                              FROM standby_import_events e
                              LEFT JOIN standby_activations a ON a.node_id=e.node_id AND a.activation_id=e.activation_id
                             WHERE e.node_id=%s AND e.station_code=%s AND e.state = ANY(%s) ORDER BY e.seq""",
                         (node_id, station_code, list(ACTIONABLE)))
        if event_ids:
            wanted = {str(uuid.UUID(str(x))) for x in event_ids}
            rows = [r for r in rows if str(r['event_id']) in wanted]
        ids = {str(r['event_id']) for r in rows}
        live = {str(r['event_id']): self._live_checks(node_id, {**r['payload'], 'event_id': str(r['event_id'])}, ids)
                for r in rows}
        events = []
        for r in rows:
            eid = str(r['event_id'])
            p = r['payload'] or {}
            events.append({'event_id': eid, 'seq': int(r['seq']), 'state': r['state'], 'event_type': r['event_type'],
                           'employee_id': p.get('employee_id'), 'operation_id': p.get('operation_id'),
                           'good_qty': p.get('good_qty'), 'defect_qty': p.get('defect_qty'),
                           'rework_qty': p.get('rework_qty'), 'received_at': r['received_at'],
                           'local_status': p.get('local_status'), 'local_reasons': p.get('reasons') or [],
                           'review': r['review_reasons'] or [], 'live': live[eid], 'reason_code': r['reason_code'],
                           'attempts': int(r['attempts'] or 0), 'hard': self._hard(r['review_reasons'], live[eid]),
                           'activated_by': r['activated_by'] or ''})
        return {'node_id': node_id, 'station_code': station_code, 'action': action, 'events': events,
                'event_ids': [e['event_id'] for e in events],
                'clean': [e['event_id'] for e in events if not e['review'] and not e['live']],
                'needs_review': [e['event_id'] for e in events if (e['review'] or e['live']) and not e['hard']],
                'hard': [e['event_id'] for e in events if e['hard']],
                'activated_by': sorted({e['activated_by'] for e in events if e['activated_by']}),
                'manifest_sha256': self._manifest(action, node_id, station_code, rows, live)}

    def _apply_one(self, cur, row: dict, actor: str, live: list[str]) -> tuple[str, str, dict, int | None]:
        """Re-validate with Main's CURRENT rules and apply through the normal
        WorkSessionRepository path (request_id EMG-<uuid>: a replay after a lost
        ACK or a crash between the two commits returns the same session)."""
        from mesflow.db.repositories.execution import WorkSessionRepository
        from mesflow.db.repositories.offline_sync import _event_time
        item, eid = row['payload'], str(row['event_id'])
        if 'QC_HOLD_NOW' in live:
            return 'REJECTED_ON_APPLY', 'QC_HOLD', {}, None
        station = self._station(str(item.get('station_code') or ''))
        if not station:
            return 'REJECTED_ON_APPLY', 'STATION_UNKNOWN', {}, None
        occurred = _event_time(item.get('received_at'), 'synced')
        request_id = 'EMG-' + eid
        correlation = 'standby:' + eid
        try:
            if item['event_type'] == 'START':
                out = WorkSessionRepository().start(
                    {'request_id': request_id, 'employee_id': item.get('employee_id'),
                     'operation_id': item.get('operation_id'), 'station_id': station['id'],
                     'device_uuid': 'STANDBY:' + row['node_id'], 'occurred_at': occurred},
                    audit_actor_username=actor, audit_correlation_id=correlation)
            elif item['event_type'] == 'FINISH':
                key = str(item.get('session_key') or '')
                if key.startswith('LS:'):
                    cur.execute('SELECT state, server_session_id FROM standby_import_events WHERE event_id=%s', (key[3:],))
                    start = cur.fetchone()
                    if not start or start['state'] != 'APPLIED' or not start['server_session_id']:
                        return 'REJECTED_ON_APPLY', 'START_NOT_APPLIED', {}, None
                    session_id = int(start['server_session_id'])
                elif key.startswith('MAIN:'):
                    session_id = int(key[5:])
                else:
                    return 'REJECTED_ON_APPLY', 'SESSION_KEY_INVALID', {}, None
                out = WorkSessionRepository().finish(
                    session_id, {'request_id': request_id, 'good_qty': item.get('good_qty', 0),
                                 'defect_qty': item.get('defect_qty', 0), 'rework_qty': item.get('rework_qty', 0),
                                 'note': 'STANDBY EMERGENCY ' + eid[:8], 'occurred_at': occurred},
                    audit_actor_username=actor, audit_correlation_id=correlation)
            else:
                return 'REJECTED_ON_APPLY', 'EVENT_TYPE_UNSUPPORTED', {}, None
        except (ValueError, KeyError, TypeError, RepositoryError) as exc:
            return 'REJECTED_ON_APPLY', 'MAIN_REJECTED:' + type(exc).__name__, {'message': str(exc)[:300]}, None
        except Exception as exc:  # noqa: BLE001 - infrastructure: retryable, visible, never silent
            if type(exc).__name__ == 'PermissionDeniedError':
                return 'REJECTED_ON_APPLY', 'MAIN_REJECTED:PermissionDenied', {'message': str(exc)[:300]}, None
            return 'RETRY', 'TEMPORARY_FAILURE', {'message': str(exc)[:300], 'type': type(exc).__name__}, None
        session = (out or {}).get('session') or {}
        return 'APPLIED', '', {'session_id': session.get('id'), 'idempotent_replay': bool(out.get('idempotent_replay'))}, \
            session.get('id')

    def decide(self, *, decision_id: str, node_id: str, station_code: str, action: str, event_ids: list[str],
               manifest_sha256: str, note: str, actor: str, actor_role: str) -> dict:
        """Batch decision by a SECOND authorised person: APPLY (incl. retry) or
        DISCARD. Fail closed: wrong role, the activator themself, a changed
        manifest, a hard conflict or an unactionable event refuses the WHOLE
        batch before anything is applied. Idempotent per decision_id."""
        action = _action(action)
        actor = str(actor or '').strip().lower()
        _require_approver(actor, actor_role)
        decision_id = str(uuid.UUID(str(decision_id)))
        ids = sorted({str(uuid.UUID(str(x))) for x in (event_ids or [])})
        if not ids or len(ids) > MAX_DECISION:
            raise ValueError(f'1..{MAX_DECISION} event_ids required')
        note = str(note or '').strip()
        req_sha = hashlib.sha256(_canon({'action': action, 'node_id': node_id, 'station_code': station_code,
                                         'event_ids': ids, 'manifest': manifest_sha256, 'note': note}).encode()).hexdigest()
        with transaction() as conn, conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (f'standby-station:{node_id}:{station_code}',))
            prior = self._prior_decision(cur, decision_id, req_sha, actor)
            if prior is not None:
                return prior
            cur.execute("""SELECT e.*, a.activated_by FROM standby_import_events e
                             LEFT JOIN standby_activations a ON a.node_id=e.node_id AND a.activation_id=e.activation_id
                            WHERE e.node_id=%s AND e.station_code=%s AND e.event_id = ANY(%s::uuid[])
                            ORDER BY e.seq FOR UPDATE OF e""", (node_id, station_code, ids))
            rows = cur.fetchall()
            if len(rows) != len(ids):
                raise ConflictError('EVENT_NOT_IN_INCIDENT: some event_ids are not staged for this node/station')
            stuck = [f"{r['event_id']}={r['state']}" for r in rows if r['state'] not in ACTIONABLE]
            if stuck:
                raise ConflictError('NOT_ACTIONABLE (already decided?): ' + ', '.join(stuck[:5]))
            own = sorted({str(r['event_id']) for r in rows if not r['activated_by'] or r['activated_by'].lower() == actor})
            if own:
                raise FourEyesError('FOUR_EYES: the person who activated emergency (or an unknown activator) '
                                    'cannot approve these events: ' + ', '.join(own[:5]))
            live = {str(r['event_id']): self._live_checks(node_id, {**r['payload'], 'event_id': str(r['event_id'])},
                                                          set(ids), cur=cur) for r in rows}
            if self._manifest(action, node_id, station_code, rows, live) != str(manifest_sha256 or ''):
                raise ConflictError('MANIFEST_MISMATCH: the staged events or their checks changed; preview again')
            flagged = any(r['review_reasons'] or live[str(r['event_id'])] for r in rows)
            if (action == 'DISCARD' or flagged) and len(note) < 5:
                raise ValueError('a decision note (>=5 chars) is required for a discard or for flagged events')
            if action == 'APPLY':
                hard = [str(r['event_id']) for r in rows if self._hard(r['review_reasons'], live[str(r['event_id'])])]
                if hard:
                    raise ConflictError('HARD_CONFLICT (discard only): ' + ', '.join(hard[:5]))
            out = []
            for r in rows:
                eid = str(r['event_id'])
                if action == 'DISCARD':
                    state, reason, detail, sid = 'DISCARDED', r['reason_code'], {}, None
                else:
                    state, reason, detail, sid = self._apply_one(cur, r, actor, live[eid])
                cur.execute("""UPDATE standby_import_events SET state=%s, reason_code=%s,
                                 server_session_id=COALESCE(%s, server_session_id),
                                 attempts=attempts + %s, decided_by=%s, decided_at=CURRENT_TIMESTAMP, decision_note=%s,
                                 decision_id=%s, result=result || %s WHERE event_id=%s""",
                            (state, reason, sid, 1 if action == 'APPLY' else 0, actor, note[:500], decision_id,
                             Jsonb({'last_decision': {'action': action, 'state': state, 'reason': reason, **detail}}), eid))
                out.append({'event_id': eid, 'seq': int(r['seq']), 'state': state, 'reason_code': reason,
                            'server_session_id': sid})
            result = {'decision_id': decision_id, 'action': action, 'node_id': node_id, 'station_code': station_code,
                      'manifest_sha256': manifest_sha256, 'decided_by': actor, 'results': out}
            cur.execute("""INSERT INTO standby_decisions(id,kind,node_id,station_code,actor,actor_role,manifest_sha256,
                             request_sha256,event_ids,note,result) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (decision_id, action, node_id, station_code, actor, str(actor_role).lower(), manifest_sha256,
                         req_sha, Jsonb(ids), note[:500], Jsonb(result)))
            self._audit(cur, actor, 'DECISION_' + action, node_id, station_code, decision_id,
                        {'events': len(out), 'states': sorted({o['state'] for o in out}), 'manifest': manifest_sha256})
        return result

    @staticmethod
    def _prior_decision(cur, decision_id: str, req_sha: str, actor: str) -> dict | None:
        cur.execute('SELECT * FROM standby_decisions WHERE id=%s', (decision_id,))
        prior = cur.fetchone()
        if not prior:
            return None
        if prior['request_sha256'] != req_sha or prior['actor'] != actor:
            raise ConflictError('DECISION_ID_REUSED with a different request')
        return {**prior['result'], 'duplicate': True}

    def resolve(self, event_id: str, action: str, actor: str, note: str, actor_role: str = 'admin',
                decision_id: str | None = None, manifest_sha256: str | None = None) -> dict:
        """Single-event decision (apply / retry / discard): a one-event batch."""
        row = fetch_one('SELECT node_id, station_code FROM standby_import_events WHERE event_id=%s',
                        (str(uuid.UUID(str(event_id))),))
        if not row:
            raise NotFoundError('import event not found')
        act = _action(action)
        if not manifest_sha256:
            manifest_sha256 = self.preview(row['node_id'], row['station_code'], act, [event_id])['manifest_sha256']
        return self.decide(decision_id=decision_id or str(uuid.uuid5(uuid.NAMESPACE_URL, f'resolve:{event_id}:{act}:{actor}:{note}')),
                           node_id=row['node_id'], station_code=row['station_code'], action=act,
                           event_ids=[event_id], manifest_sha256=manifest_sha256, note=note, actor=actor,
                           actor_role=actor_role)

    # ------------------------------------------------------------- reconcile
    def reconcile(self, node_id: str, upto: int | None = None) -> dict:
        cond, params = ('AND seq<=%s', (node_id, int(upto))) if upto is not None else ('', (node_id,))
        agg = fetch_one(f'SELECT COALESCE(max(seq),0) max_seq, count(*) n FROM standby_import_events WHERE node_id=%s {cond}', params)
        top = int(upto) if upto is not None else int(agg['max_seq'])
        missing = fetch_all("""SELECT g s FROM generate_series(1, %s) g
                                WHERE NOT EXISTS(SELECT 1 FROM standby_import_events e WHERE e.node_id=%s AND e.seq=g)
                                LIMIT 200""", (top, node_id))
        last = fetch_one(f'SELECT row_hash FROM standby_import_events WHERE node_id=%s {cond} ORDER BY seq DESC LIMIT 1', params)
        states = {r['state']: r['n'] for r in fetch_all(
            f'SELECT state, count(*) n FROM standby_import_events WHERE node_id=%s {cond} GROUP BY state', params)}
        return {'node_id': node_id, 'upto': upto, 'max_seq': int(agg['max_seq']), 'count': int(agg['n']),
                'missing_seqs': [int(r['s']) for r in missing], 'last_row_hash': last['row_hash'] if last else '0' * 64,
                'by_state': states}

    # -------------------------------------------------------------- handback
    def request_handback(self, node_id: str, body: dict) -> dict:
        """The node asks after FREEZING the station: max_seq/last_row_hash are
        the frozen high-water mark. Nothing is decided here."""
        station = str(body.get('station_code') or '')
        if not body.get('frozen'):
            raise ConflictError('NOT_FROZEN: drain and freeze the station before asking for handback')
        hid = str(uuid.uuid4())
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM standby_handbacks WHERE node_id=%s AND station_code=%s AND state='PENDING'",
                        (node_id, station))
            row = cur.fetchone()
            if row:
                return {'handback_id': str(row['id']), 'state': 'PENDING', 'existing': True}
            cur.execute("""INSERT INTO standby_handbacks(id,node_id,station_code,activation_id,epoch,max_seq,event_count,
                             last_row_hash,requested_by,activated_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (hid, node_id, station, int(body.get('activation_id') or 0),
                         int(body.get('epoch') or 0), int(body.get('max_seq') or 0), int(body.get('count') or 0),
                         str(body.get('last_row_hash') or ''), str(body.get('requested_by') or '').lower()[:80],
                         str(body.get('activated_by') or '').lower()[:80]))
            self._audit(cur, 'node:' + node_id, 'HANDBACK_REQUESTED', node_id, station, hid,
                        {'max_seq': int(body.get('max_seq') or 0), 'requested_by': body.get('requested_by')})
        return {'handback_id': hid, 'state': 'PENDING'}

    def handback(self, handback_id: str, node_id: str | None = None) -> dict:
        row = fetch_one('SELECT * FROM standby_handbacks WHERE id=%s', (handback_id,))
        if not row or (node_id and row['node_id'] != node_id):
            raise NotFoundError('handback not found')
        return {'handback_id': str(row['id']), 'state': row['state'], 'station_code': row['station_code'],
                'note': row['note'] if row['state'] == 'REJECTED' else '',
                'receipt': row['receipt'] if row['state'] == 'APPROVED' else None}

    def list_handbacks(self) -> list[dict]:
        return fetch_all("""SELECT id,node_id,station_code,activation_id,state,max_seq,event_count,requested_by,activated_by,
                                   requested_at,decided_by,decided_at,note FROM standby_handbacks
                             ORDER BY requested_at DESC LIMIT 100""")

    def _handback_problems(self, row: dict) -> list[str]:
        hwm = int(row['max_seq'])
        rec = self.reconcile(row['node_id'], upto=hwm)
        problems = []
        if rec['missing_seqs']:
            problems.append(f"missing seqs {rec['missing_seqs'][:10]}")
        if rec['max_seq'] != hwm or rec['count'] != int(row['event_count']):
            problems.append(f"ledger {rec['count']}/{rec['max_seq']} != frozen {row['event_count']}/{hwm}")
        if rec['last_row_hash'] != row['last_row_hash']:
            problems.append('row hash at the frozen high-water mark differs')
        open_rows = fetch_all("""SELECT state, count(*) n FROM standby_import_events
                                  WHERE node_id=%s AND station_code=%s AND state <> ALL(%s) GROUP BY state""",
                              (row['node_id'], row['station_code'], list(TERMINAL)))
        for r in open_rows:
            problems.append(f"{r['n']} {r['state']} event(s) not decided")
        return problems

    def approve_handback(self, handback_id: str, actor: str, note: str = '', actor_role: str = 'admin') -> dict:
        actor = str(actor or '').strip().lower()
        _require_approver(actor, actor_role)
        with transaction() as conn, conn.cursor() as cur:
            cur.execute('SELECT * FROM standby_handbacks WHERE id=%s FOR UPDATE', (handback_id,))
            row = cur.fetchone()
            if not row:
                raise NotFoundError('handback not found')
            if row['state'] == 'APPROVED' and row['decided_by'] == actor:
                return {'handback_id': str(row['id']), 'state': 'APPROVED', 'receipt': row['receipt'], 'duplicate': True}
            if row['state'] != 'PENDING':
                raise ConflictError(f"handback is {row['state']}")
            cur.execute('SELECT activated_by FROM standby_activations WHERE node_id=%s AND activation_id=%s',
                        (row['node_id'], row['activation_id']))
            act = cur.fetchone()
            people = {p for p in (row['activated_by'], row['requested_by'], (act or {}).get('activated_by')) if p}
            if not (act or row['activated_by']) or actor in people:
                raise FourEyesError('FOUR_EYES: the activator/requester cannot approve their own handback')
            problems = self._handback_problems(row)
            if problems:
                raise ConflictError('handback not reconciled: ' + '; '.join(problems))
            station = self._station(row['station_code'])
            rec = self.reconcile(row['node_id'], upto=int(row['max_seq']))
            seed, key_id = _signing()
            receipt = standby_signing.sign_document(seed, key_id, {
                'schema': 'mesflow.standby_handback_receipt/1', 'handback_id': str(row['id']), 'node_id': row['node_id'],
                'station_code': row['station_code'], 'activation_id': int(row['activation_id']),
                'approved_by': actor, 'approved_at': _iso(datetime.now(timezone.utc)),
                'last_row_hash': row['last_row_hash'], 'max_seq': int(row['max_seq']),
                'event_count': int(row['event_count']), 'ledger': rec['by_state']})
            if station:
                self.revoke_grant(station['id'], actor, 'HANDBACK ' + str(row['id']), cur=cur)
            cur.execute("""UPDATE standby_handbacks SET state='APPROVED', decided_by=%s, decided_at=CURRENT_TIMESTAMP,
                             note=%s, receipt=%s WHERE id=%s AND state='PENDING' RETURNING id""",
                        (actor, str(note or '')[:500], Jsonb(receipt), handback_id))
            if not cur.fetchone():
                raise ConflictError('handback changed concurrently')
            self._audit(cur, actor, 'HANDBACK_APPROVED', row['node_id'], row['station_code'], str(row['id']),
                        {'max_seq': int(row['max_seq']), 'grant_revoked': bool(station), 'note': str(note or '')[:200]})
        return {'handback_id': str(row['id']), 'state': 'APPROVED', 'receipt': receipt, 'grant_revoked': bool(station)}

    def reject_handback(self, handback_id: str, actor: str, note: str, actor_role: str = 'admin') -> dict:
        actor = str(actor or '').strip().lower()
        _require_approver(actor, actor_role)
        if len(str(note or '').strip()) < 5:
            raise ValueError('a rejection note (>=5 chars) is required')
        with transaction() as conn, conn.cursor() as cur:
            cur.execute("""UPDATE standby_handbacks SET state='REJECTED', decided_by=%s, decided_at=CURRENT_TIMESTAMP, note=%s
                            WHERE id=%s AND state='PENDING' RETURNING node_id, station_code""",
                        (actor, str(note).strip()[:500], handback_id))
            row = cur.fetchone()
            if not row:
                raise ConflictError('handback is not PENDING')
            self._audit(cur, actor, 'HANDBACK_REJECTED', row['node_id'], row['station_code'], handback_id,
                        {'note': str(note).strip()[:200]})
        return {'handback_id': handback_id, 'state': 'REJECTED'}

    # ---------------------------------------------------------------- views
    def incidents(self) -> list[dict]:
        acts = fetch_all("""SELECT node_id, activation_id, station_code, activated_by, activator_role, activated_at, mode,
                                   ownership, epoch, first_seen_at FROM standby_activations
                             ORDER BY first_seen_at DESC LIMIT 200""")
        counts = fetch_all("""SELECT node_id, activation_id, state, count(*) n,
                                     count(*) FILTER (WHERE jsonb_array_length(review_reasons) > 0) flagged
                                FROM standby_import_events GROUP BY node_id, activation_id, state""")
        hbs = fetch_all("""SELECT DISTINCT ON (node_id, activation_id) node_id, activation_id, id, state
                             FROM standby_handbacks ORDER BY node_id, activation_id, requested_at DESC""")
        out = []
        for a in acts:
            key = (a['node_id'], a['activation_id'])
            by_state = {c['state']: int(c['n']) for c in counts if (c['node_id'], c['activation_id']) == key}
            flagged = sum(int(c['flagged']) for c in counts if (c['node_id'], c['activation_id']) == key
                          and c['state'] in ACTIONABLE)
            hb = next((h for h in hbs if (h['node_id'], h['activation_id']) == key), None)
            out.append({**a, 'by_state': by_state, 'flagged_open': flagged,
                        'open': sum(v for k, v in by_state.items() if k in ACTIONABLE),
                        'handback': {'id': str(hb['id']), 'state': hb['state']} if hb else None})
        return out

    def quarantined(self, node_id: str | None = None) -> list[dict]:
        """Everything still waiting for a person (STAGED / RETRY / REJECTED_ON_APPLY)."""
        sql = """SELECT event_id,node_id,seq,station_code,event_type,state,reason_code,review_reasons,attempts,received_at,payload
                   FROM standby_import_events WHERE state = ANY(%s)"""
        params: list = [list(ACTIONABLE)]
        if node_id:
            sql += ' AND node_id=%s'
            params.append(node_id)
        return fetch_all(sql + ' ORDER BY node_id, seq LIMIT 500', tuple(params))

    def audit_log(self, limit: int = 200) -> list[dict]:
        return fetch_all('SELECT * FROM standby_audit ORDER BY id DESC LIMIT %s', (max(1, min(int(limit), 1000)),))


def _action(action: str) -> str:
    a = str(action or '').strip().upper()
    a = 'APPLY' if a == 'RETRY' else a
    if a not in ('APPLY', 'DISCARD'):
        raise ValueError('action must be apply, retry or discard')
    return a


def _require_approver(actor: str, role: str) -> None:
    if not actor or str(role or '').strip().lower() not in APPROVER_ROLES:
        raise FourEyesError('APPROVER_ROLE_REQUIRED: only admin/manager may decide standby events or handbacks')
