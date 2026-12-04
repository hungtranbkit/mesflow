"""Reference ORACLE for the PR #81 semantics. Test-only; not product code.

Purpose: make every scenario in scenarios_*.py executable today, and let
the mutants (`mutants=` sets) prove each scenario actually detects the
defect it targets. The real implementation is tested through adapters.
HMAC-SHA256 with a DEV-only key stands in for the snapshot signature.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .adapters import DEV_THRESHOLDS, Refused

DEV_SNAPSHOT_KEY = b'standby-qa-dev-only-not-a-secret'
UTC = timezone.utc


def utcnow() -> datetime:
    return datetime.now(UTC)


def qr_hash(qr: str) -> str:
    return hashlib.sha256(qr.encode()).hexdigest()


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)


def payload_hash(event: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in event.items() if k != 'flags'}).encode()).hexdigest()


def sign_snapshot(body: dict, key: bytes = DEV_SNAPSHOT_KEY) -> dict:
    body = {k: v for k, v in body.items() if k != 'sig'}
    return dict(body, sig=hmac.new(key, canonical(body).encode(), 'sha256').hexdigest())


def make_snapshot(version: int, generated_at: datetime, employees: list[dict], operations: list[dict],
                  revoked: list[str] = ()) -> dict:
    """Synthetic DEV snapshot. employees/operations: {'id','qr', 'qc_hold'?}."""
    return sign_snapshot({
        'schema': 'standby_snapshot/1', 'version': version, 'generated_at': generated_at.isoformat(),
        'employees': [{'id': e['id'], 'qr_sha256': qr_hash(e['qr'])} for e in employees],
        'operations': [{'id': o['id'], 'qr_sha256': qr_hash(o['qr']), 'qc_hold': bool(o.get('qc_hold'))}
                       for o in operations],
        'revoked_employee_qr_sha256': [qr_hash(q) for q in revoked],
    })


class ReferenceLocalStore:
    ROLES_MAY_ENABLE = {'supervisor', 'admin'}
    CHECKLIST = ('main_health_failed_3min', 'second_path_confirmed', 'reason_recorded')

    def __init__(self, path: str, clock: Callable[[], datetime] = utcnow, edge_id: str = 'EDGE-DEV-1',
                 station: str = 'ST-DEV-1', thresholds: dict | None = None, mutants: set[str] | None = None):
        self.clock, self.edge_id, self.station = clock, edge_id, station
        self.t = dict(DEV_THRESHOLDS, **(thresholds or {}))
        self.mutants = set(mutants or ())
        self._pending_mem: list[tuple] = []
        self.db = sqlite3.connect(path, isolation_level=None)
        if 'no_fsync' not in self.mutants:
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
          CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY CHECK(id=1), version INT, body TEXT);
          CREATE TABLE IF NOT EXISTS events(client_event_id TEXT PRIMARY KEY, local_seq INT UNIQUE NOT NULL,
                                            body TEXT NOT NULL);''')

    # -- meta helpers
    def _get(self, k, default=None):
        row = self.db.execute('SELECT v FROM meta WHERE k=?', (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def _set(self, k, v):
        self.db.execute('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (k, json.dumps(v)))

    def state(self) -> str:
        return self._get('state', 'STANDBY')

    def window(self):
        return self._get('window')

    # -- snapshot
    def _snapshot(self):
        row = self.db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()
        return json.loads(row[0]) if row else None

    def load_snapshot(self, snap: dict) -> dict:
        cur = self._snapshot()
        expected = sign_snapshot(snap)['sig']
        if 'skip_sig_check' not in self.mutants and not hmac.compare_digest(str(snap.get('sig')), expected):
            return {'accepted': False, 'reason': 'SNAPSHOT_SIGNATURE_INVALID'}
        if cur and int(snap['version']) <= int(cur['version']) and 'allow_rollback' not in self.mutants:
            return {'accepted': False, 'reason': 'SNAPSHOT_VERSION_ROLLBACK'}
        if datetime.fromisoformat(snap['generated_at']) > self.clock() + timedelta(minutes=5):
            return {'accepted': False, 'reason': 'SNAPSHOT_FROM_FUTURE'}
        self.db.execute('INSERT INTO snapshot(id,version,body) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET '
                        'version=excluded.version, body=excluded.body', (snap['version'], json.dumps(snap)))
        return {'accepted': True, 'reason': ''}

    def snapshot_status(self) -> dict:
        snap = self._snapshot()
        if not snap:
            return {'version': None, 'age_s': None, 'status': 'NONE'}
        age = (self.clock() - datetime.fromisoformat(snap['generated_at'])).total_seconds()
        status = ('EXPIRED' if age > self.t['block_start_age_s'] else 'STALE' if age > self.t['warn_age_s'] else 'FRESH')
        return {'version': snap['version'], 'age_s': age, 'status': status}

    def refresh(self, fetch):
        snap = fetch('GET', 'snapshot')
        return self.load_snapshot(snap)

    # -- emergency lifecycle
    def enable_emergency(self, actor, role, checklist, reason):
        if self.state() != 'STANDBY':
            raise Refused('WINDOW_ALREADY_OPEN')
        if role not in self.ROLES_MAY_ENABLE:
            raise Refused('ROLE_NOT_ALLOWED')
        if 'skip_checklist' not in self.mutants and not all(checklist.get(k) for k in self.CHECKLIST):
            raise Refused('CHECKLIST_INCOMPLETE')
        if not reason:
            raise Refused('REASON_REQUIRED')
        epoch = int(self._get('epoch', 0)) + 1
        win = {'window_id': str(uuid.uuid4()), 'edge_id': self.edge_id, 'station_code': self.station,
               'local_epoch': epoch, 'activated_by': actor, 'activated_at': self.clock().isoformat(),
               'reason': reason, 'main_last_ok_at': self._get('main_last_ok_at'),
               'snapshot_version': (self._snapshot() or {}).get('version')}
        self.db.execute('BEGIN IMMEDIATE')
        self._set('epoch', epoch); self._set('window', win); self._set('state', 'EMERGENCY')
        self.db.execute('COMMIT')
        return win

    def observe_main_health(self, ok: bool) -> None:
        if ok:
            self._set('main_last_ok_at', self.clock().isoformat())
            if 'auto_failback' in self.mutants and self.state() in ('EMERGENCY', 'DRAINING'):
                self._set('state', 'STANDBY')

    def drain(self, actor, role):
        if self.state() != 'EMERGENCY':
            raise Refused('NOT_IN_EMERGENCY')
        if role not in self.ROLES_MAY_ENABLE:
            raise Refused('ROLE_NOT_ALLOWED')
        self._set('state', 'DRAINING')
        if not self._open_sessions():
            self._set('state', 'CLOSED')
        return {'state': self.state()}

    def mark_handed_back(self, window_id, main_confirmation):
        win = self.window()
        if not win or win['window_id'] != window_id or main_confirmation.get('status') != 'HANDED_BACK':
            raise Refused('HANDBACK_NOT_CONFIRMED')
        self._set('state', 'STANDBY'); self._set('window', None)

    # -- capture
    def _lookup(self, key, qr):
        snap = self._snapshot() or {}
        h = qr_hash(qr)
        return next((x for x in snap.get(key, []) if x['qr_sha256'] == h), None), snap

    def _events(self):
        return [json.loads(r[0]) for r in self.db.execute('SELECT body FROM events ORDER BY local_seq')]

    def _open_sessions(self):
        evs = self._events()
        finished = {e['session_key'] for e in evs if e['event_type'] == 'FINISH'}
        return [e for e in evs if e['event_type'] == 'START' and e['client_event_id'] not in finished]

    def _append(self, event: dict) -> dict:
        seq = int(self._get('local_seq', 0)) + 1
        event = dict(event, local_seq=seq)
        if 'ack_before_commit' in self.mutants:
            self._pending_mem.append((event['client_event_id'], seq, json.dumps(event)))
            return {'client_event_id': event['client_event_id'], 'local_seq': seq, 'flags': event['flags'],
                    'status': 'LOCAL_CAPTURED'}
        try:
            self.db.execute('BEGIN IMMEDIATE')
            self.db.execute('INSERT INTO events(client_event_id,local_seq,body) VALUES(?,?,?)',
                            (event['client_event_id'], seq, json.dumps(event)))
            self._set('local_seq', seq)
            self.db.execute('COMMIT')
        except Exception:
            try:
                self.db.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            if 'swallow_write_error' in self.mutants:
                return {'client_event_id': event['client_event_id'], 'local_seq': seq, 'flags': event['flags'],
                        'status': 'LOCAL_CAPTURED'}
            raise
        return {'client_event_id': event['client_event_id'], 'local_seq': seq, 'flags': event['flags'],
                'status': 'LOCAL_CAPTURED'}

    def _base(self, kind):
        win = self.window() or {'window_id': None, 'local_epoch': 0}
        now = self.clock()
        flags = ['QC_UNVERIFIED', 'PERMISSION_UNVERIFIED']
        if 'drop_flags' in self.mutants:
            flags = []
        st = self.snapshot_status()
        if st['status'] == 'STALE':
            flags.append('SNAPSHOT_STALE')
        return {'client_event_id': str(uuid.uuid4()), 'window_id': win['window_id'], 'local_epoch': win['local_epoch'],
                'edge_id': self.edge_id, 'station_code': self.station, 'event_type': kind,
                'device_utc': now.isoformat(), 'time_quality': 'synced', 'flags': flags}

    def start(self, employee_qr, operation_qr, prior_unknown=False):
        if self.state() != 'EMERGENCY' and 'write_in_standby' not in self.mutants:
            raise Refused('EMERGENCY_OFF' if self.state() == 'STANDBY' else 'DRAINING_NO_NEW_START')
        st = self.snapshot_status()
        if st['status'] == 'NONE':
            raise Refused('SNAPSHOT_MISSING')
        if st['status'] == 'EXPIRED' and 'ignore_expiry' not in self.mutants:
            raise Refused('SNAPSHOT_EXPIRED')
        emp, snap = self._lookup('employees', employee_qr)
        if not emp:
            raise Refused('EMPLOYEE_UNKNOWN')
        if qr_hash(employee_qr) in snap.get('revoked_employee_qr_sha256', []) and 'ignore_revoke' not in self.mutants:
            raise Refused('EMPLOYEE_REVOKED')
        op, _ = self._lookup('operations', operation_qr)
        if not op:
            raise Refused('OP_UNKNOWN')
        if op.get('qc_hold') and 'ignore_qc' not in self.mutants:
            raise Refused('QC_HOLD')
        if any(e['employee_id'] == emp['id'] for e in self._open_sessions()):
            raise Refused('ALREADY_OPEN')
        ev = self._base('START')
        ev.update(employee_id=emp['id'], operation_id=op['id'])
        ev['session_key'] = ev['client_event_id']
        win = self.window() or {'activated_at': self.clock().isoformat()}
        if prior_unknown or (self.clock() - datetime.fromisoformat(win['activated_at'])).total_seconds() \
                <= self.t['unknown_prior_window_s']:
            ev['flags'].append('UNKNOWN_PRIOR_OUTCOME')
        ev['flags'].append('OWNERSHIP_UNVERIFIED')  # cleared only by Main once a pre-event claim is confirmed
        return self._append(ev)

    def finish(self, session_key, good, defect=0, rework=0):
        if self.state() not in ('EMERGENCY', 'DRAINING'):
            raise Refused('EMERGENCY_OFF')
        start = next((e for e in self._open_sessions() if e['session_key'] == session_key), None)
        if not start:
            raise Refused('SESSION_UNKNOWN')
        ev = self._base('FINISH')
        ev.update(employee_id=start['employee_id'], operation_id=start['operation_id'], session_key=session_key,
                  quantities={'good': good, 'defect': defect, 'rework': rework})
        ack = self._append(ev)
        if self.state() == 'DRAINING' and not self._open_sessions():
            self._set('state', 'CLOSED')
        return ack

    def export_events(self):
        return self._events()

    def close(self):
        self.db.close()


# ---------------------------------------------------------------- Main side
class ReferenceMain:
    """In-memory Main: staging import, manifest, reconcile, apply, handback."""

    def __init__(self, clock: Callable[[], datetime] = utcnow, flag_enabled: bool = True,
                 thresholds: dict | None = None, mutants: set[str] | None = None):
        self.clock, self.flag = clock, flag_enabled
        self.t = dict(DEV_THRESHOLDS, **(thresholds or {}))
        self.mutants = set(mutants or ())
        self.windows: dict[str, dict] = {}
        self.staging: dict[str, dict] = {}
        self.sessions_: list[dict] = []
        self.idem: dict[str, dict] = {}
        self.qc_hold: set[int] = set()
        self.legacy_calls: list[str] = []

    def _on(self):
        if not self.flag and 'ignore_flag' not in self.mutants:
            raise Refused('FEATURE_DISABLED')

    def register_claim(self, window):
        self._on()
        cur = self.windows.get(window['window_id'])
        if cur:
            return {'status': 'existing', 'claimed_at': cur['claimed_at']}
        if 'allow_double_claim' not in self.mutants:
            for w in self.windows.values():
                if w['station_code'] == window['station_code'] and w['status'] != 'HANDED_BACK':
                    raise Refused('CLAIM_EXISTS')
        self.windows[window['window_id']] = dict(window, claimed_at=self.clock().isoformat(), status='OPEN')
        return {'status': 'registered', 'claimed_at': self.windows[window['window_id']]['claimed_at']}

    def import_events(self, window_id, events):
        self._on()
        if window_id not in self.windows:
            raise Refused('WINDOW_UNKNOWN')
        out = []
        for ev in sorted(events, key=lambda e: e['local_seq']):
            h = payload_hash(ev)
            cur = self.staging.get(ev['client_event_id'])
            if ev.get('window_id') != window_id or ev.get('edge_id') != self.windows[window_id]['edge_id']:
                out.append({'client_event_id': ev['client_event_id'], 'status': 'rejected', 'reason_code': 'NOT_WINDOW_OWNER'})
            elif cur and (cur['hash'] == h or 'ignore_hash' in self.mutants):
                if 'ignore_hash' in self.mutants:
                    cur['event'], cur['hash'] = ev, h
                out.append({'client_event_id': ev['client_event_id'], 'status': 'duplicate'})
            elif cur:
                out.append({'client_event_id': ev['client_event_id'], 'status': 'rejected',
                            'reason_code': 'IDEMPOTENCY_PAYLOAD_CONFLICT'})
            else:
                self.staging[ev['client_event_id']] = {'event': ev, 'hash': h, 'state': 'STAGED', 'window_id': window_id}
                out.append({'client_event_id': ev['client_event_id'], 'status': 'staged'})
        return out

    def _win_events(self, wid):
        return sorted((s for s in self.staging.values() if s['window_id'] == wid), key=lambda s: s['event']['local_seq'])

    def manifest(self, window_id, seq_min, seq_max, count):
        self._on()
        have = {s['event']['local_seq'] for s in self._win_events(window_id)}
        missing = [] if 'ignore_manifest' in self.mutants else [q for q in range(seq_min, seq_max + 1) if q not in have]
        self.windows[window_id]['manifest'] = {'min': seq_min, 'max': seq_max, 'count': count, 'missing': missing}
        return {'missing_seq': missing}

    @staticmethod
    def _t(x):
        return datetime.fromisoformat(x) if isinstance(x, str) else x

    def _conflicts(self, wid, s):
        ev, win, codes = s['event'], self.windows[wid], []
        if ev['event_type'] == 'FINISH':
            if ev['session_key'] not in self.staging and 'skip_conflicts' not in self.mutants:
                codes.append('ORPHAN_FINISH')
            return codes
        if 'skip_conflicts' in self.mutants:
            return codes
        t0 = self._t(ev['device_utc'])
        fin = next((x['event'] for x in self.staging.values()
                    if x['event']['event_type'] == 'FINISH' and x['event']['session_key'] == ev['session_key']), None)
        t1 = self._t(fin['device_utc']) if fin else self.clock()
        act = self._t(win['activated_at'])
        claimed = self._t(win['claimed_at'])
        for d in self.sessions_:
            if d['source'] == 'EMERGENCY' or d['employee_id'] != ev['employee_id']:
                continue
            ds, de = self._t(d['started_at']), self._t(d['ended_at']) if d['ended_at'] else self.clock()
            if ds < t1 and t0 < de:
                codes.append('CONFLICT_OVERLAP')
            if d['station'] == win['station_code'] and ds >= claimed and claimed <= t0:
                codes.append('CONFLICT_FENCE')
            if d['ended_at'] is None and act - timedelta(seconds=self.t['duplicate_lookback_s']) <= ds <= act:
                codes.append('POSSIBLE_DUPLICATE_START')
        if ev['operation_id'] in self.qc_hold:
            codes.append('RULE_REJECT_PENDING')
        if claimed > t0:
            codes.append('OWNERSHIP_UNVERIFIED')
        return sorted(set(codes))

    def reconcile(self, window_id):
        self._on()
        out = []
        for s in self._win_events(window_id):
            if s['state'] in ('STAGED', 'CONFLICT', 'READY'):
                c = self._conflicts(window_id, s)
                s['conflicts'] = c
                s['state'] = 'CONFLICT' if [x for x in c if x != 'OWNERSHIP_UNVERIFIED'] else 'READY'
            out.append({'client_event_id': s['event']['client_event_id'], 'state': s['state'],
                        'conflicts': s.get('conflicts', [])})
        return {'events': out, 'manifest': self.windows[window_id].get('manifest')}

    def _event_time(self, ev):
        t = self._t(ev['device_utc'])
        now = self.clock()
        if ev.get('time_quality') == 'synced' and now - timedelta(days=30) <= t <= now + timedelta(minutes=5) \
                and 'use_import_time' not in self.mutants:
            return t, 'DEVICE'
        return now, 'IMPORT'

    def apply(self, window_id, approver, decisions):
        self._on()
        win = self.windows[window_id]
        if approver == win['activated_by'] and 'skip_four_eyes' not in self.mutants:
            raise Refused('FOUR_EYES_REQUIRED')
        man = win.get('manifest')
        if (not man or man['missing']) and 'ignore_manifest' not in self.mutants:
            raise Refused('MANIFEST_INCOMPLETE')
        self.reconcile(window_id)
        results = []
        for s in self._win_events(window_id):
            ev, eid = s['event'], s['event']['client_event_id']
            if eid not in decisions:
                continue
            if decisions[eid] == 'void':
                s['state'] = 'VOIDED'
            elif s['state'] == 'CONFLICT' and decisions[eid] != 'apply_conflict':
                pass
            elif s['state'] in ('READY', 'CONFLICT', 'APPLIED'):
                results.append(self._apply_one(s))
                continue
            results.append({'client_event_id': eid, 'status': s['state']})
        return results

    def _apply_one(self, s):
        ev, rid = s['event'], 'EMG-' + s['event']['client_event_id']
        if rid in self.idem and 'no_apply_idempotency' not in self.mutants:
            return dict(self.idem[rid])
        if ev['event_type'] == 'START':
            if ev['operation_id'] in self.qc_hold and 'force_apply' not in self.mutants:
                s['state'] = 'REJECTED_ON_APPLY'
                return {'client_event_id': ev['client_event_id'], 'status': 'REJECTED_ON_APPLY', 'reason_code': 'QC_HOLD'}
            t, src = self._event_time(ev)
            sess = {'id': len(self.sessions_) + 1, 'employee_id': ev['employee_id'], 'operation_id': ev['operation_id'],
                    'station': ev['station_code'], 'started_at': t, 'ended_at': None, 'source': 'EMERGENCY',
                    'time_source': src, 'session_key': ev['session_key'], 'good': 0}
            self.sessions_.append(sess)
        else:
            sess = next((x for x in self.sessions_ if x.get('session_key') == ev['session_key']), None)
            if not sess:
                s['state'] = 'REJECTED_ON_APPLY'
                return {'client_event_id': ev['client_event_id'], 'status': 'REJECTED_ON_APPLY', 'reason_code': 'ORPHAN_FINISH'}
            sess['ended_at'], sess['time_source_end'] = self._event_time(ev)
            sess['good'] = ev['quantities']['good']
        s['state'] = 'APPLIED'
        res = {'client_event_id': ev['client_event_id'], 'status': 'APPLIED', 'server_session_id': sess['id']}
        self.idem[rid] = res
        return dict(res)

    def handback(self, window_id, approver):
        self._on()
        win = self.windows[window_id]
        evs = self._win_events(window_id)
        if 'skip_handback_checks' not in self.mutants:
            if approver == win['activated_by']:
                raise Refused('HANDBACK_PRECONDITION', 'four eyes')
            if any(s['state'] not in ('APPLIED', 'VOIDED') for s in evs):
                raise Refused('HANDBACK_PRECONDITION', 'unresolved events')
            if not win.get('manifest') or win['manifest']['missing']:
                raise Refused('HANDBACK_PRECONDITION', 'manifest')
            starts = {s['event']['session_key'] for s in evs if s['event']['event_type'] == 'START' and s['state'] == 'APPLIED'}
            finished = {s['event']['session_key'] for s in evs if s['event']['event_type'] == 'FINISH' and s['state'] == 'APPLIED'}
            if starts - finished:
                raise Refused('HANDBACK_PRECONDITION', 'open sessions')
        win['status'] = 'HANDED_BACK'
        return {'status': 'HANDED_BACK', 'window_id': window_id}

    # legacy side-channel
    def direct_start(self, employee_id, operation_id, station, at):
        self.legacy_calls.append('direct_start')
        sess = {'id': len(self.sessions_) + 1, 'employee_id': employee_id, 'operation_id': operation_id,
                'station': station, 'started_at': at, 'ended_at': None, 'source': 'DIRECT'}
        self.sessions_.append(sess)
        return sess

    def sessions(self, employee_id):
        return [dict(s) for s in self.sessions_ if s['employee_id'] == employee_id]

    def set_qc_hold(self, operation_id, hold=True):
        (self.qc_hold.add if hold else self.qc_hold.discard)(operation_id)
