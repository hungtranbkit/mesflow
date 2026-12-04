"""LocalStore binding for the Dell implementation (PR #83, ADR-002, `standby/mesflow_standby`).

Drives the REAL StandbyService/Journal/rules. Only the network side is
faked: Main is unreachable unless `observe_main_health(True)`. Snapshots
are signed with Main's own signer (app/mesflow/domain/standby_signing.py)
using a QA-only DEV seed. Thresholds are the DEV test defaults (1 h / 12 h),
configured through Config -- NOT production-approved values.

Mapping to the abstract contract (deviations are reported, not hidden):
* REJECTED decisions are journalled for audit by design; they surface as
  `Refused(<first reason>)` and are excluded from export_events().
* `local_epoch` = local activation id (ADR-002 epoch comes from a Main grant
  and is 0 while ownership is UNVERIFIED).
* ADR-002 rev.2 (contracts v1.1, 49b7232): drain() -> node drain (ACTIVE ->
  DRAINING, FROZEN when the last open session finishes); FROZEN maps to the
  abstract CLOSED. mark_handed_back() drives the real request_handback() /
  poll_handback() against the fake Main below, which answers PENDING or
  APPROVED with a receipt signed by the QA DEV key. The fake reconcile echoes
  the journal, so reconciliation itself is exercised against the REAL Main in
  tests/integration/test_standby_e2e_qa_pg.py, not here.
* `prior_unknown` is forwarded (contract v1.1 field). On a pre-v1.1 node it
  is ignored, so L07 fails there.
"""
from __future__ import annotations

import inspect
import importlib.util
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..adapters import DEV_THRESHOLDS, PendingIntegration, Refused

ROOT = Path(__file__).resolve().parents[3]
STANDBY_DIR = ROOT / 'standby'
SIGNER_PATH = ROOT / 'app' / 'mesflow' / 'domain' / 'standby_signing.py'
UTC = timezone.utc
QA_SEED = bytes.fromhex('a7' * 32)        # QA DEV-only signing seed, never used outside tests
KEY_ID, NODE, SITE, STATION = 'qa-dev-k1', 'qa-node-1', 'SITE-QA-DEV', 'ST-DEV-1'
ACTIVATORS = {'sup-a': ('supervisor', 'qa-pin-sup-a'), 'mgr-b': ('manager', 'qa-pin-mgr-b'),
              'op-1': ('operator', 'qa-pin-op-1')}


def available() -> bool:
    return (STANDBY_DIR / 'mesflow_standby' / 'service.py').is_file() and SIGNER_PATH.is_file()


def _modules():
    if not available():
        raise PendingIntegration('PENDING_INTEGRATION: standby/mesflow_standby not present in this tree')
    if str(STANDBY_DIR) not in sys.path:
        sys.path.insert(0, str(STANDBY_DIR))
    from mesflow_standby import config, service, snapshot
    spec = importlib.util.spec_from_file_location('qa_standby_signing', SIGNER_PATH)
    signing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(signing)
    return config, service, snapshot, signing


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, tz=UTC).isoformat()


def _kdf(pin: str) -> dict:
    import hashlib
    salt = 'b1' * 16
    return {'alg': 'pbkdf2_sha256', 'iterations': 1000, 'salt': salt,
            'hash': hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(salt), 1000).hex()}


def make_snapshot(version, generated_at, employees, operations, revoked=(), grant=False):
    _, _, snapmod, signing = _modules()
    h = snapmod.qr_hash
    issued = generated_at.timestamp()
    revoked = set(revoked)
    doc = {
        'schema': 'mesflow.standby_snapshot/1', 'site_id': SITE, 'node_id': NODE, 'version': int(version),
        'issued_at': _iso(issued), 'soft_expires_at': _iso(issued + 12 * 3600),
        'hard_expires_at': _iso(issued + 72 * 3600),
        'employees': [{'id': e['id'], 'employee_no': f"QA{e['id']}", 'name': f"QA {e['id']}", 'active': True,
                       'qr_sha256': h(e['qr']), 'no_sha256': h(f"QA{e['id']}")} for e in employees],
        'operations': [{'id': o['id'], 'code': f"OP{o['id']}", 'name': 'QA op', 'po_code': 'QA-PO',
                        'startable': True, 'qc_hold': bool(o.get('qc_hold')), 'qr_sha256': [h(o['qr'])]}
                       for o in operations],
        'open_sessions': [],
        'activators': [{'username': u, 'role': r, 'pin_kdf': _kdf(p)} for u, (r, p) in ACTIVATORS.items()],
        'grants': ([{'station_code': STATION, 'station_id': 1, 'node_id': NODE, 'epoch': 7,
                     'valid_until': _iso(issued + 30 * 86400)}] if grant else []),
        'revocations': {'employee_ids': [e['id'] for e in employees if e['qr'] in revoked],
                        'activators': [], 'key_ids': []},
    }
    return signing.sign_document(QA_SEED, KEY_ID, doc)


class _Main:
    HANDBACK_ID = '00000000-0000-4000-8000-0000000000a7'

    def __init__(self):
        self.ready = False
        self.fetch = None
        self.calls = []
        self.journal = None            # set by DellLocalStore (fake reconcile echoes it)
        self.handback_state = 'PENDING'
        self.handback = None

    def request(self, method, path, body=None, *, auth=True, timeout=None):
        self.calls.append((method, path))
        if path == '/api/system/ready':
            if not self.ready:
                raise OSError('QA: Main unreachable')
            return 200, {'status': 'ready'}
        if path.startswith('/api/standby/v1/snapshot') and self.fetch:
            return 200, self.fetch(method, 'snapshot')
        if path.startswith('/api/standby/v1/ledger'):
            return 200, {'items': []}
        if path.startswith('/api/standby/v1/reconcile'):
            upto = int(path.split('upto=')[1]) if 'upto=' in path else None
            c = self.journal.counts_upto(upto) if upto is not None else None
            if c is None:
                return 200, {'max_seq': 0, 'count': 0, 'missing_seqs': [], 'last_row_hash': self.journal.digest()}
            return 200, {'max_seq': c['max_seq'], 'count': c['count'], 'missing_seqs': [], 'last_row_hash': c['row_hash']}
        if path == '/api/standby/v1/handback' and method == 'POST':
            if not body.get('frozen'):
                return 409, {'error': 'NOT_FROZEN'}
            self.handback = dict(body)
            return 201, {'handback_id': self.HANDBACK_ID, 'state': 'PENDING'}
        if path == f'/api/standby/v1/handback/{self.HANDBACK_ID}':
            if self.handback_state != 'APPROVED':
                return 200, {'handback_id': self.HANDBACK_ID, 'state': self.handback_state}
            _, _, _, signing = _modules()
            hb = self.handback
            receipt = signing.sign_document(QA_SEED, KEY_ID, {
                'schema': 'mesflow.standby_handback_receipt/1', 'handback_id': self.HANDBACK_ID, 'node_id': NODE,
                'station_code': hb['station_code'], 'activation_id': hb['activation_id'], 'max_seq': hb['max_seq'],
                'last_row_hash': hb['last_row_hash'], 'approved_by': 'qa-approver'})
            return 200, {'handback_id': self.HANDBACK_ID, 'state': 'APPROVED', 'receipt': receipt}
        raise OSError('QA: no route ' + path)


class DellLocalStore:
    def __init__(self, path, clock=None, thresholds=None):
        config, service, _, signing = _modules()
        self._service_mod = service
        t = dict(DEV_THRESHOLDS, **(thresholds or {}))
        cfg = config.Config(data_dir=Path(str(path) + '.d'), node_id=NODE, site_id=SITE,
                            trusted_keys={KEY_ID: signing.public_key(QA_SEED).hex()}, min_free_mb=0,
                            main_base_url='http://main.invalid', max_soft_age_s=t['warn_age_s'],
                            max_hard_age_s=t['block_start_age_s'])
        self._clock = clock
        self.main = _Main()
        self.svc = service.StandbyService(cfg, http=self.main, clock=self._now)
        self.main.journal = self.svc.journal
        self.sqlite_path = str(cfg.db_path)

    def _now(self) -> float:
        return (self._clock() if self._clock else datetime.now(UTC)).timestamp()

    def _call(self, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except self._service_mod.StandbyError as exc:
            raise Refused(exc.code, exc.detail) from exc

    # -- contract
    def state(self):
        mode = self.svc.mode(STATION)
        return {'NORMAL': 'STANDBY', 'EMERGENCY': 'EMERGENCY', 'FROZEN': 'CLOSED', 'HANDBACK_REQUESTED': 'CLOSED'}.get(mode, mode)

    def load_snapshot(self, snap):
        r = self.svc.accept_snapshot(snap)
        return {'accepted': bool(r.get('accepted')), 'reason': r.get('code', '')}

    def snapshot_status(self):
        snap = self.svc.snapshot()
        if not snap:
            return {'version': None, 'age_s': None, 'status': 'NONE'}
        now = self._now()
        return {'version': snap.version, 'age_s': now - snap.issued_at,
                'status': snap.age_state(now, self.svc.cfg.max_soft_age_s, self.svc.cfg.max_hard_age_s)}

    def refresh(self, fetch):
        self.main.fetch = fetch
        try:
            r = self.svc.refresh_snapshot()
        finally:
            self.main.fetch = None
        return {'accepted': bool(r.get('accepted')), 'reason': r.get('code', '')}

    def enable_emergency(self, actor, role, checklist, reason):
        prev = self.main.ready
        if not all(checklist.values()):
            self.main.ready = True    # failure NOT verified: the node's own probe sees Main alive
        try:
            pin = ACTIVATORS.get(actor, (role, 'wrong-pin'))[1]
            kw = {}
            if 'second_path' in inspect.signature(self.svc.activate).parameters and checklist.get('second_path_confirmed'):
                kw = {'second_path': 'OTHER_DEVICE', 'second_path_note': 'QA bound: second path confirmed'}
            r = self._call(self.svc.activate, station_code=STATION, username=actor, pin=pin, reason=reason, **kw)
        finally:
            self.main.ready = prev
        return {'window_id': str(r['activation_id']), 'local_epoch': int(r['activation_id']),
                'activated_by': r['activated_by'], 'station_code': STATION, 'edge_id': NODE,
                'ownership': r['ownership'], 'mode': r['mode']}

    def observe_main_health(self, ok):
        self.main.ready = bool(ok)
        self.svc.probe_main()

    def _record(self, body):
        body = {'event_id': str(uuid.uuid4()), 'station_code': STATION, 'source': 'USB_HID',
                'client_time': _iso(self._now()), **body}
        r = self._call(self.svc.record_event, body)
        if r['status'] == 'REJECTED':
            raise Refused(str(r['reasons'][0]).split(':')[0] if r['reasons'] else 'REJECTED')
        return {'client_event_id': r['event_id'], 'local_seq': r['seq'], 'flags': list(r['reasons']),
                'status': 'LOCAL_CAPTURED', 'local_status': r['status'], 'session_key': r['session_key']}

    def start(self, employee_qr, operation_qr, prior_unknown=False):
        body = {'event_type': 'START', 'employee_qr': employee_qr, 'operation_qr': operation_qr}
        if prior_unknown:
            body['prior_unknown'] = True
        return self._record(body)

    def finish(self, session_key, good, defect=0, rework=0):
        key = session_key if str(session_key).startswith(('LS:', 'MAIN:')) else 'LS:' + str(session_key)
        return self._record({'event_type': 'FINISH', 'local_session_key': key, 'good_qty': good,
                             'defect_qty': defect, 'rework_qty': rework})

    def drain(self, actor, role):
        pin = ACTIVATORS.get(actor, (role, 'wrong-pin'))[1]
        r = self._call(self.svc.drain, station_code=STATION, username=actor, pin=pin, reason='QA drain for handback')
        return {'state': self.state(), **r}

    def mark_handed_back(self, window_id, main_confirmation):
        """Main's answer is `main_confirmation`: PENDING -> refused, HANDED_BACK -> signed receipt."""
        self.main.handback_state = 'APPROVED' if main_confirmation.get('status') == 'HANDED_BACK' else 'PENDING'
        if self.svc.mode(STATION) != 'HANDBACK_REQUESTED':
            self._call(self.svc.request_handback, STATION, 'qa-requester')
        r = self._call(self.svc.poll_handback, STATION)
        if r.get('state') != 'APPROVED':
            raise Refused('HANDBACK_NOT_CONFIRMED', str(r))

    def window(self):
        act = self.svc.journal.open_activation(STATION)
        return None if not act else {'window_id': str(act['id']), 'activated_at': _iso(act['activated_at'])}

    def export_events(self):
        rows = self.svc.journal.q("SELECT * FROM events WHERE status<>'REJECTED' ORDER BY seq")
        return [{'client_event_id': r['event_id'], 'local_seq': r['seq'], 'event_type': r['event_type'],
                 'employee_id': r['employee_id'], 'operation_id': r['operation_id'],
                 'session_key': r['session_key'], 'device_utc': _iso(r['received_at']),
                 'local_status': r['status']} for r in rows]

    def close(self):
        self.svc.journal.close()


def factory(path, clock=None, **kw):
    return DellLocalStore(path, clock=clock, **kw)


def child_factory(path):
    """Reopen with only `path=` (subprocess crash / disk-full tests, real clock)."""
    return DellLocalStore(path)
