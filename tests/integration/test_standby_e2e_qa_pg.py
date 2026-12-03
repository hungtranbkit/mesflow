"""Independent QA, end to end: the REAL laptop node (standby/mesflow_standby)
talking to the REAL Main standby API (mesflow-test-api-standby, flag ON,
TEST-ONLY key) on the shared test PostgreSQL. Synthetic fixtures only.

Faults are injected in the node's HTTP layer: Main "down" for the node's
own probe, and import responses dropped AFTER Main committed (lost ACK).
Skips as PENDING_INTEGRATION when the tree has no standby implementation.
"""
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
    pytest.skip('PENDING_INTEGRATION: no standby implementation in this tree', allow_module_level=True)
sys.path.insert(0, str(ROOT / 'standby'))
from mesflow.domain import standby_signing  # noqa: E402
from mesflow_standby.config import Config  # noqa: E402
from mesflow_standby.service import HttpClient, StandbyError, StandbyService  # noqa: E402

pytestmark = pytest.mark.postgres
SEED_HEX = os.environ.get('MESFLOW_STANDBY_SIGNING_KEY', '5e' * 32)
KEY_ID = os.environ.get('MESFLOW_STANDBY_KEY_ID', 'test-k1')
SITE = os.environ.get('MESFLOW_STANDBY_SITE_ID', 'SITE-TEST')


class FaultProxy:
    """Wraps the node's real HTTP client. main_down: the node's readiness probe fails.
    drop_import: N next import responses are lost after Main processed them."""

    def __init__(self, real):
        self.real, self.main_down, self.drop_import, self.calls = real, False, 0, []

    def request(self, method, path, body=None, *, auth=True, timeout=None):
        self.calls.append((method, path.split('?')[0]))
        if self.main_down and path == '/api/system/ready':
            raise OSError('QA: Main probe failed')
        out = self.real.request(method, path, body, auth=auth, timeout=timeout)
        if path == '/api/standby/v1/import' and self.drop_import > 0:
            self.drop_import -= 1
            raise OSError('QA: import response lost after commit')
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
        for t in ('standby_import_events', 'standby_handbacks', 'standby_station_grants'):
            cur.execute(f'DELETE FROM {t} WHERE node_id=%s', (node_id,))
        cur.execute('DELETE FROM standby_nodes WHERE node_id=%s', (node_id,))


def _ev(n, kind, **kw):
    body = {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': n['station'], 'source': 'USB_HID',
            'client_time': datetime.now().astimezone().isoformat()}
    if kind == 'START':
        body.update(employee_qr=n['emp_qr'], operation_qr=n['op_qr'])
    body.update(kw)
    return body


def _activate(n, override=False):
    return n['svc'].activate(station_code=n['station'], username='admin', pin=PIN,
                             reason='QA: Main failure verified on DEV', partition_override=override)


def _sessions(db, employee_id):
    with db.cursor() as cur:
        cur.execute('SELECT id,started_at,ended_at,good_qty,status FROM work_sessions WHERE employee_id=%s ORDER BY id',
                    (employee_id,))
        return cur.fetchall()


def _sync(n):
    return {r['event_id']: (r['sync_state'], json.loads(r['sync_result'] or '{}'))
            for r in n['svc'].journal.q('SELECT event_id,sync_state,sync_result FROM events ORDER BY seq')}


def test_e2e_confirmed_path_lost_ack_original_time_and_approved_handback(node, db, approver):
    n, svc, proxy = node, node['svc'], node['proxy']
    assert svc.refresh_snapshot()['accepted'] is True
    assert {m for m, p in proxy.calls if p.startswith('/api/standby')} == {'GET'}, 'normal mode must only GET'
    with pytest.raises(StandbyError) as exc:          # normal mode: no writes
        svc.record_event(_ev(n, 'START'))
    assert exc.value.code == 'STANDBY_NOT_ACTIVE'
    with pytest.raises(StandbyError) as exc:          # Main healthy -> activation refused (not verified failure)
        _activate(n)
    assert exc.value.code == 'MAIN_REACHABLE'

    proxy.main_down = True
    act = _activate(n)
    assert (act['ownership'], act['mode']) == ('VERIFIED', 'CONFIRMED')
    start = _ev(n, 'START')
    a = svc.record_event(start)
    assert a['status'] == 'CONFIRMED_LOCAL' and a['committed'], a
    assert svc.record_event(dict(start))['duplicate'] is True             # kiosk lost-ACK resend
    with pytest.raises(StandbyError) as exc:
        svc.record_event(dict(start, operation_qr='WF|OP|TAMPERED'))
    assert exc.value.code == 'IDEMPOTENCY_PAYLOAD_CONFLICT'
    f = svc.record_event(_ev(n, 'FINISH', local_session_key=a['session_key'], good_qty=5, defect_qty=0, rework_qty=0))
    assert f['status'] == 'CONFIRMED_LOCAL', f
    received = {r['event_id']: r['received_at'] for r in svc.journal.q('SELECT event_id,received_at FROM events')}

    time.sleep(3)                                        # import clearly later than capture
    proxy.drop_import = 1
    assert svc.upload_once().get('error') == 'NO_RESPONSE'
    assert len(_sessions(db, n['employee_id'])) == 1, 'Main committed although the node saw no ACK'
    svc.upload_all()
    states = _sync(n)
    assert {s for s, _ in states.values()} == {'APPLIED'}, states
    rows = _sessions(db, n['employee_id'])
    assert len(rows) == 1 and rows[0]['good_qty'] == 5, rows   # no double count after lost ACK + resend
    assert abs(rows[0]['started_at'].timestamp() - received[a['event_id']]) < 1.0, 'START time is not the capture time'
    assert abs(rows[0]['ended_at'].timestamp() - received[f['event_id']]) < 1.0, 'FINISH time is not the capture time'

    assert svc.reconcile()['ok'] is True
    assert svc.mode(n['station']) == 'EMERGENCY', 'auto failback after Main became reachable'
    hb = svc.request_handback(n['station'], 'admin')
    with pytest.raises(StandbyError) as exc:          # handback requested -> no new local writes
        svc.record_event(_ev(n, 'START'))
    assert exc.value.code == 'STANDBY_NOT_ACTIVE'
    assert svc.poll_handback(n['station'])['state'] != 'APPROVED'
    assert svc.mode(n['station']) != 'NORMAL'
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA approve'}, timeout=15)
    assert r.status_code == 200, r.text
    assert svc.poll_handback(n['station'])['state'] == 'APPROVED'
    assert svc.mode(n['station']) == 'NORMAL'


def test_e2e_partition_override_is_quarantined_and_blocks_handback(node, db, approver):
    n, svc = node, node['svc']
    assert svc.refresh_snapshot()['accepted'] is True
    act = _activate(n, override=True)                    # Main reachable: admin-only override
    assert act['mode'] == 'PROVISIONAL_ONLY'
    a = svc.record_event(_ev(n, 'START'))
    assert a['status'] == 'PROVISIONAL' and 'ACTIVATION_PROVISIONAL' in a['reasons'], a
    svc.upload_all()
    assert [s for s, _ in _sync(n).values()] == ['QUARANTINED']
    assert _sessions(db, n['employee_id']) == [], 'provisional event applied without review'
    hb = svc.request_handback(n['station'], 'admin')
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA too early'}, timeout=15)
    assert r.status_code == 409, r.text
    r = approver.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA partition discard'}, timeout=15)
    assert r.status_code == 200, r.text
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA approve'}, timeout=15)
    assert r.status_code == 200, r.text
    assert svc.poll_handback(n['station'])['state'] == 'APPROVED'


def _lost_ack_reentry(n, api):
    """Web START committed on Main but its response was lost; the node's snapshot predates it,
    so the operator re-enters the same work (same employee + operation) in emergency."""
    svc, proxy = n['svc'], n['proxy']
    assert svc.refresh_snapshot()['accepted'] is True
    web = api.post(f'{BASE_URL}/api/kiosk-web/start', json={
        'request_id': f'QA-LOSTACK-{uuid.uuid4()}', 'employee_id': n['employee_id'],
        'operation_id': n['operation_id'], 'device_uuid': 'QA-WEB-LOSTACK'}, timeout=15)
    assert web.status_code == 201, web.text              # committed; pretend the response never arrived
    proxy.main_down = True
    _activate(n)
    a = svc.record_event(_ev(n, 'START'))
    assert a['status'] in ('CONFIRMED_LOCAL', 'PROVISIONAL'), a
    svc.upload_all()
    svc.upload_all()                                     # a second pass must not change the outcome
    return a


def test_e2e_lost_ack_web_start_then_emergency_start_does_not_double(node, db, api):
    a = _lost_ack_reentry(node, api)
    state, result = _sync(node)[a['event_id']]
    assert state != 'APPLIED', (state, result)
    assert len(_sessions(db, node['employee_id'])) == 1, 'lost-ACK re-entry created a duplicate session'


@pytest.mark.xfail(strict=True, reason='LIVENESS GAP: Main answers the overlap with RETRY/RETRYABLE_CONFLICT; '
                   'RETRY cannot be resolved by an admin (resolve accepts only QUARANTINED) and blocks handback '
                   '(needs RETRY=0), so the station cannot be handed back without manual data repair')
def test_e2e_lost_ack_conflict_becomes_reviewable(node, db, api):
    a = _lost_ack_reentry(node, api)
    state, result = _sync(node)[a['event_id']]
    assert state == 'QUARANTINED', (state, result)


def test_e2e_event_written_after_grant_revoke_is_fenced(node, db, admin):
    n, svc, proxy = node, node['svc'], node['proxy']
    assert svc.refresh_snapshot()['accepted'] is True
    proxy.main_down = True                               # partition: the node cannot learn of the revoke
    assert _activate(n)['ownership'] == 'VERIFIED'
    before = svc.record_event(_ev(n, 'START'))           # owned at capture time -> legitimately applied
    r = admin.post(f"{API}/admin/grants/{n['station_id']}/revoke", json={'reason': 'QA fence'}, timeout=10)
    assert r.status_code == 200, r.text
    time.sleep(1.1)
    after = svc.record_event(_ev(n, 'FINISH', local_session_key=before['session_key'], good_qty=2,
                                  defect_qty=0, rework_qty=0))
    assert after['status'] == 'CONFIRMED_LOCAL', after  # the node still believes it owns the station
    svc.upload_all()
    states = _sync(n)
    assert states[before['event_id']][0] == 'APPLIED', states
    assert states[after['event_id']][0] == 'QUARANTINED' and 'FENCED' in json.dumps(states[after['event_id']][1]), states
    rows = _sessions(db, n['employee_id'])
    assert len(rows) == 1 and rows[0]['ended_at'] is None, 'fenced FINISH was applied'


def test_e2e_qc_hold_from_real_snapshot_fails_closed(node, db, api):
    n, svc, proxy = node, node['svc'], node['proxy']
    web = api.post(f'{BASE_URL}/api/kiosk-web/start', json={
        'request_id': f'QA-QC-{uuid.uuid4()}', 'employee_id': n['employee_id'],
        'operation_id': n['operation_id'], 'device_uuid': 'QA-WEB-QC'}, timeout=15)
    assert web.status_code == 201, web.text
    with db.cursor() as cur:
        cur.execute("INSERT INTO qc_inspections(session_id,operation_id,status) VALUES(%s,%s,'OPEN')",
                    (web.json()['session']['id'], n['operation_id']))
    assert svc.refresh_snapshot()['accepted'] is True
    op = next(o for o in svc.snapshot().operations.values() if o['id'] == n['operation_id'])
    assert op['qc_hold'] is True, op
    proxy.main_down = True
    _activate(n)
    r = svc.record_event(_ev(n, 'START'))
    assert r['status'] == 'REJECTED' and 'QC_HOLD' in r['reasons'], r


@pytest.mark.xfail(strict=True, reason='GAP vs #81 §7.3/§8: Main does not enforce approver != activator '
                   '(approve_handback/resolve accept the same user who activated emergency offline)')
def test_e2e_four_eyes_activator_cannot_approve_own_handback(node, db, admin):
    n, svc, proxy = node, node['svc'], node['proxy']
    assert svc.refresh_snapshot()['accepted'] is True
    proxy.main_down = True
    _activate(n)                                          # activated by 'admin'
    svc.record_event(_ev(n, 'START'))
    svc.upload_all()
    hb = svc.request_handback(n['station'], 'admin')
    r = admin.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'self approve'}, timeout=15)
    assert r.status_code in (403, 409), f'activator approved own handback: {r.status_code}'
