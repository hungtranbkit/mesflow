"""Shared fixtures/helpers for the independent standby QA PostgreSQL tests
(real laptop node <-> real Main standby API, synthetic DEV data only).
Imported by test_standby_e2e_qa_pg.py and test_standby_regress_qa_pg.py."""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import pytest
import requests

from conftest import BASE_URL

ROOT = Path(__file__).resolve().parents[2]
STANDBY_URL = os.environ.get('MESFLOW_STANDBY_BASE_URL', 'http://mesflow-test-api-standby:8080').rstrip('/')
API = f'{STANDBY_URL}/api/standby/v1'
PIN = 'qa-e2e-pin-731'

if not (ROOT / 'standby' / 'mesflow_standby' / 'service.py').is_file():
    raise ImportError('PENDING_INTEGRATION: no standby implementation in this tree')
sys.path.insert(0, str(ROOT / 'standby'))
from mesflow.domain import standby_signing  # noqa: E402
from mesflow_standby.config import Config  # noqa: E402
from mesflow_standby.service import HttpClient, StandbyError, StandbyService  # noqa: E402

SEED_HEX = os.environ.get('MESFLOW_STANDBY_SIGNING_KEY', '5e' * 32)
KEY_ID = os.environ.get('MESFLOW_STANDBY_KEY_ID', 'test-k1')
SITE = os.environ.get('MESFLOW_STANDBY_SITE_ID', 'SITE-TEST')


class FaultProxy:
    """Wraps the node's real HTTP client. main_down: the node's readiness probe fails.
    drop_import: N next import responses are lost after Main processed them."""

    def __init__(self, real):
        self.real, self.main_down, self.drop_import, self.calls = real, False, 0, []
        self.drop = {}                                   # path -> N responses lost after Main processed them

    def request(self, method, path, body=None, *, auth=True, timeout=None):
        self.calls.append((method, path.split('?')[0]))
        if self.main_down and path == '/api/system/ready':
            raise OSError('QA: Main probe failed')
        out = self.real.request(method, path, body, auth=auth, timeout=timeout)
        if path == '/api/standby/v1/import' and self.drop_import > 0:
            self.drop_import -= 1
            raise OSError('QA: import response lost after commit')
        key = path.split('?')[0]
        if self.drop.get(key, 0) > 0:
            self.drop[key] -= 1
            raise OSError(f'QA: response to {key} lost after commit')
        return out


@pytest.fixture(scope='module')
def admin():
    s = requests.Session()
    r = s.post(f'{STANDBY_URL}/api/auth/login', json={'username': os.environ.get('MESFLOW_TEST_USERNAME', 'admin'),
                                                       'password': os.environ.get('MESFLOW_TEST_PASSWORD', 'Admin@123456')}, timeout=10)
    assert r.status_code == 200, r.text
    assert s.post(f'{API}/activator-pin', json={'pin': PIN}, timeout=30).status_code == 200
    return s


@pytest.fixture(scope='module')
def approver(db):
    """A second admin, distinct from the activator ('admin'), for four-eyes approval."""
    from werkzeug.security import generate_password_hash
    username, password = f'qa-approver-{uuid.uuid4().hex[:8]}', 'Test@123456'
    with db.cursor() as cur:
        cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) "
                    "VALUES(%s,'QA Approver',%s,'admin',TRUE,FALSE) RETURNING id", (username, generate_password_hash(password)))
        user_id = cur.fetchone()['id']
    s = requests.Session()
    assert s.post(f'{STANDBY_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10).status_code == 200
    yield s
    with db.cursor() as cur:
        cur.execute('DELETE FROM users WHERE id=%s', (user_id,))


@pytest.fixture()
def node(admin, db, seeded_factory, all_day_test_shift, tmp_path):
    g = seeded_factory
    node_id = 'qa-e2e-' + uuid.uuid4().hex[:8]
    r = admin.post(f'{API}/admin/nodes', json={'node_id': node_id, 'name': 'QA e2e laptop'}, timeout=10)
    assert r.status_code == 201, r.text
    token_file = tmp_path / 'token'
    token_file.write_text(r.json()['node']['token'])
    token_file.chmod(0o600)
    r = admin.post(f'{API}/admin/grants', json={'node_id': node_id, 'station_id': g['station_id']}, timeout=10)
    assert r.status_code == 201, r.text
    with db.cursor() as cur:
        cur.execute('SELECT code FROM stations WHERE id=%s', (g['station_id'],))
        station = cur.fetchone()['code']
    pub = standby_signing.public_key(standby_signing.seed_from_hex(SEED_HEX)).hex()
    cfg = Config(data_dir=tmp_path / 'node', main_base_url=STANDBY_URL, node_id=node_id, node_token_file=token_file,
                 site_id=SITE, trusted_keys={KEY_ID: pub}, min_free_mb=0)
    proxy = FaultProxy(HttpClient(cfg))
    svc = StandbyService(cfg, http=proxy)
    yield {'svc': svc, 'proxy': proxy, 'id': node_id, 'station': station, **g,
           'emp_qr': f'WF|EMP|TEST-{g["suffix"]}', 'op_qr': f'WF|OP|TEST-OP-{g["suffix"]}'}
    svc.journal.close()
    with db.cursor() as cur:
        cur.execute('DELETE FROM qc_inspections WHERE operation_id=%s', (g['operation_id'],))
        cur.execute('DELETE FROM kiosk_client_events WHERE kiosk_id=%s', ('STANDBY:' + node_id,))
        for t in ('standby_import_events', 'standby_handbacks', 'standby_station_grants', 'standby_decisions'):
            cur.execute("SELECT to_regclass(%s) r", (t,))
            if cur.fetchone()['r'] is None:          # table absent on older 0064 revisions
                continue
            cur.execute(f'DELETE FROM {t} WHERE node_id=%s', (node_id,))
        cur.execute('DELETE FROM standby_nodes WHERE node_id=%s', (node_id,))


def _ev(n, kind, **kw):
    body = {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': n['station'], 'source': 'USB_HID',
            'client_time': datetime.now().astimezone().isoformat()}
    if kind == 'START':
        body.update(employee_qr=n['emp_qr'], operation_qr=n['op_qr'])
    body.update(kw)
    return body


def _supports_second_path(svc) -> bool:
    import inspect
    return 'second_path' in inspect.signature(svc.activate).parameters


def _activate(n, override=False, second_path='OTHER_DEVICE'):
    """Contracts v1.2 (F5): record the second-path check when the node supports it.
    second_path=None omits it (used to prove the node fails closed)."""
    kw = {}
    if second_path is not None and _supports_second_path(n['svc']):
        kw = {'second_path': second_path, 'second_path_note': 'QA DEV: Main checked from a second synthetic client'}
    return n['svc'].activate(station_code=n['station'], username='admin', pin=PIN,
                             reason='QA: Main failure verified on DEV', partition_override=override, **kw)


def _sessions(db, employee_id):
    with db.cursor() as cur:
        cur.execute('SELECT id,started_at,ended_at,good_qty,status FROM work_sessions WHERE employee_id=%s ORDER BY id',
                    (employee_id,))
        return cur.fetchall()


def _sync(n):
    return {r['event_id']: (r['sync_state'], json.loads(r['sync_result'] or '{}'))
            for r in n['svc'].journal.q('SELECT event_id,sync_state,sync_result FROM events ORDER BY seq')}




# --- contracts v1.1 (PR #83 @ 49b7232): staging-first, four-eyes decisions, drain/freeze ----------

def main_rows(db, node_id):
    with db.cursor() as cur:
        cur.execute('SELECT event_id::text e, state, reason_code, review_reasons FROM standby_import_events '
                    'WHERE node_id=%s ORDER BY seq', (node_id,))
        return {r['e']: r for r in cur.fetchall()}


def drain_freeze(n, who='admin'):
    """Operator closes the station: DRAINING, then FROZEN (carry over anything still open)."""
    svc = n['svc']
    svc.drain(station_code=n['station'], username=who, pin=PIN, reason='QA drain for handback')
    if svc.mode(n['station']) == 'DRAINING':
        svc.freeze(station_code=n['station'], username=who, pin=PIN, reason='QA freeze, carry over')
    assert svc.mode(n['station']) == 'FROZEN', svc.mode(n['station'])


def preview(sess, n, ids=None, action='apply'):
    q = {'node_id': n['id'], 'station_code': n['station'], 'action': action}
    if ids:
        q['event_ids'] = ','.join(ids)
    r = sess.get(f'{API}/admin/preview', params=q, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()


def decide(sess, n, ids, manifest, action='apply', decision_id=None, note='QA batch decision'):
    return sess.post(f'{API}/admin/decisions', json={
        'decision_id': decision_id or str(uuid.uuid4()), 'node_id': n['id'], 'station_code': n['station'],
        'action': action, 'event_ids': list(ids), 'manifest_sha256': manifest, 'note': note}, timeout=30)


def approve_all(sess, n):
    """Second person applies every staged event that has no hard conflict."""
    p = preview(sess, n)
    ids = [i for i in p['event_ids'] if i not in p['hard']]
    if not ids:
        return None
    r = decide(sess, n, ids, preview(sess, n, ids)['manifest_sha256'])
    assert r.status_code == 200, r.text
    n['svc'].upload_all()                              # refresh the node's sync labels from Main's ledger
    return r.json()
