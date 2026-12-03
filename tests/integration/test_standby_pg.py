"""Local Standby (ADR-002) against real PostgreSQL and the real API.

Only mesflow-test-api-standby runs with MESFLOW_STANDBY_ENABLED=1 (TEST-ONLY
signing key); the default and strict APIs keep the production default (flag
unset -> 404). All three share one database.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from conftest import BASE_URL
from mesflow.domain import standby_signing

pytestmark = pytest.mark.postgres
STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')
STANDBY_URL = os.environ.get('MESFLOW_STANDBY_BASE_URL', 'http://mesflow-test-api-standby:8080').rstrip('/')
API = f'{STANDBY_URL}/api/standby/v1'
# Same TEST-ONLY seed as compose.test.yml; read lazily-safe so collecting this
# file (every CI stage collects all files) never fails when the env is absent.
PUB = standby_signing.public_key(standby_signing.seed_from_hex(
    os.environ.get('MESFLOW_STANDBY_SIGNING_KEY', '5e' * 32)))

_spec = importlib.util.spec_from_file_location(
    'standby_ed25519', Path(__file__).resolve().parents[2] / 'standby' / 'mesflow_standby' / 'ed25519.py')
node_ed25519 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(node_ed25519)


def _verify(doc: dict) -> bool:
    body = {k: v for k, v in doc.items() if k != 'sig'}
    return node_ed25519.verify(PUB, standby_signing.canonical(body), base64.b64decode(doc['sig']), force_pure=True)


@pytest.fixture(scope='module')
def sapi():
    s = requests.Session()
    r = s.post(f'{STANDBY_URL}/api/auth/login', json={'username': os.environ.get('MESFLOW_TEST_USERNAME', 'admin'),
                                                       'password': os.environ.get('MESFLOW_TEST_PASSWORD', 'Admin@123456')}, timeout=10)
    assert r.status_code == 200, r.text
    return s


@pytest.fixture()
def node(sapi, db, seeded_factory):
    api = sapi
    g = seeded_factory
    node_id = 'qa-' + g['suffix'][-10:]
    r = api.post(f'{API}/admin/nodes', json={'node_id': node_id, 'name': 'QA laptop'}, timeout=10)
    assert r.status_code == 201, r.text
    token = r.json()['node']['token']
    r = api.post(f'{API}/admin/grants', json={'node_id': node_id, 'station_id': g['station_id']}, timeout=10)
    assert r.status_code == 201, r.text
    epoch = r.json()['grant']['epoch']
    assert api.post(f'{API}/activator-pin', json={'pin': 'standby-pin-1'}, timeout=30).status_code == 200
    station = db.execute('SELECT code FROM stations WHERE id=%s', (g['station_id'],)).fetchone()['code']
    s = requests.Session()
    s.headers['Authorization'] = 'Bearer ' + token
    yield {'id': node_id, 'token': token, 'http': s, 'epoch': epoch, 'station': station, **g}
    with db.cursor() as cur:
        cur.execute("DELETE FROM kiosk_client_events WHERE kiosk_id=%s", ('STANDBY:' + node_id,))
        for t in ('standby_import_events', 'standby_handbacks', 'standby_station_grants'):
            cur.execute(f'DELETE FROM {t} WHERE node_id=%s', (node_id,))
        cur.execute('DELETE FROM standby_nodes WHERE node_id=%s', (node_id,))


_seq = {}


def item(n, kind='START', seq=None, status='CONFIRMED_LOCAL', reasons=(), session_key=None, epoch=None,
         ownership='VERIFIED', received=None, event_id=None, **over):
    if seq is None:
        _seq[n['id']] = _seq.get(n['id'], 0) + 1
        seq = _seq[n['id']]
    s = seq
    eid = event_id or str(uuid.uuid4())
    body = {
        'event_id': eid, 'seq': s, 'payload_hash': hashlib.sha256(f'{eid}{kind}{over}'.encode()).hexdigest(),
        'row_hash': hashlib.sha256(f'row{s}{eid}'.encode()).hexdigest(), 'station_code': n['station'],
        'epoch': n['epoch'] if epoch is None else epoch,
        'activation': {'id': 1, 'activated_by': 'admin', 'role': 'admin',
                       'activated_at': (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(),
                       'ownership': ownership, 'mode': 'CONFIRMED', 'snapshot_version': 1, 'main_probe': {'reachable': False}},
        'event_type': kind, 'session_key': session_key or ('LS:' + eid if kind == 'START' else ''),
        'employee_id': n['employee_id'], 'operation_id': n['operation_id'],
        'good_qty': 0, 'defect_qty': 0, 'rework_qty': 0, 'source': 'USB_HID',
        'received_at': (received or datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
        'client_time': '', 'local_status': status, 'reasons': list(reasons), 'evidence': {'snapshot_version': 1},
    }
    body.update(over)
    return body


def send(n, *events):
    r = n['http'].post(f'{API}/import', json={'node_id': n['id'], 'events': list(events)}, timeout=30)
    assert r.status_code == 200, r.text
    return {x['event_id']: x for x in r.json()['results']}


def sessions(db, employee_id):
    return db.execute('SELECT id,status,good_qty FROM work_sessions WHERE employee_id=%s ORDER BY id', (employee_id,)).fetchall()


def test_flag_off_by_default_and_node_auth_required(node, api):
    for base in (BASE_URL, STRICT_URL):                      # flag unset -> nothing exposed, even to an admin
        assert requests.get(f'{base}/api/standby/v1/snapshot', headers={'Authorization': 'Bearer ' + node['token']},
                            timeout=10).status_code == 404
        assert requests.post(f'{base}/api/standby/v1/import', json={}, timeout=10).status_code == 404
    assert api.get(f'{BASE_URL}/api/standby/v1/admin/quarantine', timeout=10).status_code == 404
    assert requests.get(f'{API}/snapshot', timeout=10).status_code == 401
    assert requests.get(f'{API}/snapshot', headers={'Authorization': 'Bearer nope'}, timeout=10).status_code == 401


def test_snapshot_is_signed_scoped_and_read_only(node, db):
    tables = ('work_sessions', 'kiosk_client_events', 'audit_logs', 'standby_import_events', 'standby_handbacks',
              'standby_station_grants', 'kiosk_idempotency')
    before = {t: db.execute(f'SELECT count(*) n FROM {t}').fetchone()['n'] for t in tables}
    r = node['http'].get(f'{API}/snapshot', timeout=30)
    assert r.status_code == 200, r.text
    doc = r.json()
    after = {t: db.execute(f'SELECT count(*) n FROM {t}').fetchone()['n'] for t in tables}
    assert before == after                                   # normal-mode poll writes nothing on Main
    assert _verify(doc) and doc['node_id'] == node['id']
    assert doc['key_id'] == os.environ.get('MESFLOW_STANDBY_KEY_ID', 'test-k1')
    assert doc['site_id'] == os.environ.get('MESFLOW_STANDBY_SITE_ID', 'SITE-TEST')
    tampered = {**doc, 'version': doc['version'] + 1}
    assert not _verify(tampered)
    assert 'WF|' not in r.text                               # QR payloads travel as hashes only
    emp = next(e for e in doc['employees'] if e['id'] == node['employee_id'])
    assert emp['qr_sha256'] == hashlib.sha256(f'WF|EMP|TEST-{node["suffix"]}'.upper().encode()).hexdigest()
    op = next(o for o in doc['operations'] if o['id'] == node['operation_id'])
    assert op['qc_hold'] is False and 'startable' in op
    assert [g['epoch'] for g in doc['grants'] if g['station_code'] == node['station']] == [node['epoch']]
    assert any(a['username'] == 'admin' and a['pin_kdf']['iterations'] >= 600000 for a in doc['activators'])
    assert 'standby-pin-1' not in r.text


def test_confirmed_events_apply_once_lost_ack_and_conflicts(node, db):
    start = item(node)
    finish = item(node, 'FINISH', session_key=start['session_key'], good_qty=5, defect_qty=1)
    res = send(node, start, finish)
    assert [res[start['event_id']]['state'], res[finish['event_id']]['state']] == ['APPLIED', 'APPLIED'], res
    rows = sessions(db, node['employee_id'])
    assert len(rows) == 1 and rows[0]['status'] == 'CLOSED' and rows[0]['good_qty'] == 5
    again = send(node, start, finish)                        # the node never saw our 200
    assert all(x['duplicate'] and x['state'] == 'APPLIED' for x in again.values())
    assert sessions(db, node['employee_id']) == rows         # nothing counted twice
    forged = {**start, 'payload_hash': 'f' * 64}
    assert send(node, forged)[start['event_id']]['reason_code'] == 'IDEMPOTENCY_PAYLOAD_CONFLICT'
    clash = item(node, seq=start['seq'])
    assert send(node, clash)[clash['event_id']]['reason_code'] == 'LOCAL_SEQUENCE_CONFLICT'
    rec = node['http'].get(f'{API}/reconcile', timeout=10).json()
    assert rec['missing_seqs'] == [] and rec['count'] == 2 and rec['by_state'] == {'APPLIED': 2}


def test_unverified_provisional_and_fenced_are_quarantined_not_applied(node, db, sapi):
    api = sapi
    prov = item(node, status='PROVISIONAL', reasons=['SNAPSHOT_STALE'])
    unv = item(node, ownership='UNVERIFIED', epoch=0)
    rej = item(node, status='REJECTED', reasons=['QC_HOLD'])
    res = send(node, prov, unv, rej)
    assert res[prov['event_id']]['state'] == 'QUARANTINED' and res[prov['event_id']]['reason_code'] == 'PROVISIONAL:SNAPSHOT_STALE'
    assert res[unv['event_id']]['reason_code'] == 'OWNERSHIP_UNVERIFIED'
    assert res[rej['event_id']]['state'] == 'LOCAL_REJECTED'
    assert sessions(db, node['employee_id']) == []
    # admin reviews: apply the provisional START (Main re-validates), discard the other
    r = api.post(f"{API}/admin/events/{prov['event_id']}/resolve", json={'action': 'apply', 'note': 'checked paper log'}, timeout=30)
    assert r.status_code == 200 and r.json()['item']['state'] == 'APPLIED', r.text
    assert len(sessions(db, node['employee_id'])) == 1
    assert api.post(f"{API}/admin/events/{prov['event_id']}/resolve", json={'action': 'apply', 'note': 'again please'},
                    timeout=10).status_code == 409
    assert api.post(f"{API}/admin/events/{unv['event_id']}/resolve", json={'action': 'discard', 'note': 'no'},
                    timeout=10).status_code == 400                # note too short
    assert api.post(f"{API}/admin/events/{unv['event_id']}/resolve", json={'action': 'discard', 'note': 'duplicate of paper ticket'},
                    timeout=10).json()['item']['state'] == 'DISCARDED'
    # fencing: once the grant is revoked, later writes with that epoch are refused
    api.post(f"{API}/admin/grants/{node['station_id']}/revoke", json={'reason': 'test fence'}, timeout=10)
    late = item(node, received=datetime.now(timezone.utc) + timedelta(seconds=5))
    assert send(node, late)[late['event_id']]['reason_code'] == 'FENCED'


def test_finish_before_start_waits_then_applies(node, db):
    start = item(node)
    finish = item(node, 'FINISH', session_key=start['session_key'], good_qty=2)
    assert send(node, finish)[finish['event_id']]['state'] == 'RETRY'
    res = send(node, start, finish)
    assert res[start['event_id']]['state'] == 'APPLIED' and res[finish['event_id']]['state'] == 'APPLIED'
    assert sessions(db, node['employee_id'])[0]['good_qty'] == 2


def test_partition_conflict_blocks_handback_until_resolved_then_signed_receipt(node, db, sapi):
    api = sapi
    # During the "outage" Main was actually alive and the same person started the
    # same operation ONLINE: the standby START must not create a second session.
    online = api.post(f'{STANDBY_URL}/api/work-sessions/start', json={
        'request_id': str(uuid.uuid4()), 'employee_id': node['employee_id'], 'operation_id': node['operation_id'],
        'station_id': node['station_id']}, timeout=30)
    assert online.status_code in (200, 201), online.text
    start = item(node)
    state = send(node, start)[start['event_id']]['state']
    assert state in ('RETRY', 'QUARANTINED')
    assert len(sessions(db, node['employee_id'])) == 1      # no double session / double output
    rec = node['http'].get(f'{API}/reconcile', timeout=10).json()
    hb = node['http'].post(f'{API}/handback', json={'station_code': node['station'], 'activation_id': 1, 'epoch': node['epoch'],
                                                    'max_seq': rec['max_seq'], 'count': rec['count'],
                                                    'last_row_hash': rec['last_row_hash'], 'requested_by': 'totruong'}, timeout=10)
    assert hb.status_code == 201
    hid = hb.json()['handback_id']
    refused = api.post(f'{API}/admin/handbacks/{hid}/approve', json={}, timeout=10)
    assert refused.status_code == 409 and 'not resolved' in refused.text
    if state == 'RETRY':
        db.execute("UPDATE standby_import_events SET state='QUARANTINED' WHERE event_id=%s", (start['event_id'],))
    assert api.post(f"{API}/admin/events/{start['event_id']}/resolve",
                    json={'action': 'discard', 'note': 'worker was on the online kiosk'}, timeout=10).status_code == 200
    assert node['http'].get(f'{API}/handback/{hid}', timeout=10).json()['state'] == 'PENDING'   # no auto failback
    ok = api.post(f'{API}/admin/handbacks/{hid}/approve', json={'note': 'reconciled'}, timeout=10)
    assert ok.status_code == 200, ok.text
    receipt = node['http'].get(f'{API}/handback/{hid}', timeout=10).json()['receipt']
    assert _verify(receipt) and receipt['last_row_hash'] == rec['last_row_hash'] and receipt['station_code'] == node['station']
    assert db.execute('SELECT count(*) n FROM standby_station_grants WHERE node_id=%s AND revoked_at IS NULL',
                      (node['id'],)).fetchone()['n'] == 0
    straggler = item(node, received=datetime.now(timezone.utc) - timedelta(hours=1))   # backdated clock
    assert send(node, straggler)[straggler['event_id']]['reason_code'] == 'FENCED'


def test_revoked_node_loses_token_and_grants(node, db, sapi):
    r = sapi.post(f"{API}/admin/nodes/{node['id']}/revoke", json={'reason': 'laptop stolen (drill)'}, timeout=10)
    assert r.status_code == 200 and r.json()['grants_revoked'], r.text
    assert node['http'].get(f'{API}/snapshot', timeout=10).status_code == 401
    assert node['http'].post(f'{API}/import', json={'node_id': node['id'], 'events': []}, timeout=10).status_code == 401
    assert db.execute('SELECT count(*) n FROM standby_station_grants WHERE node_id=%s AND revoked_at IS NULL',
                      (node['id'],)).fetchone()['n'] == 0
    assert sapi.post(f"{API}/admin/nodes/{node['id']}/revoke", json={}, timeout=10).status_code == 404
