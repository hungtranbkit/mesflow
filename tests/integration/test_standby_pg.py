"""Local Standby (ADR-002) against real PostgreSQL and the real API.

Only mesflow-test-api-standby runs with MESFLOW_STANDBY_ENABLED=1 (TEST-ONLY
signing key); the default and strict APIs keep the production default (flag
unset -> 404). All three share one database.

Admin decision 2026-12-03: import is STAGING ONLY; a second authorised person
(admin/manager, never the activator) applies or discards a previewed manifest.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import threading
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


ACTIVATOR = os.environ.get('MESFLOW_TEST_USERNAME', 'admin')
BUSINESS = ('work_sessions', 'kiosk_client_events', 'kiosk_idempotency', 'audit_logs')


def _login(username, password):
    s = requests.Session()
    r = s.post(f'{STANDBY_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10)
    assert r.status_code == 200, r.text
    return s


@pytest.fixture(scope='module')
def sapi():
    return _login(ACTIVATOR, os.environ.get('MESFLOW_TEST_PASSWORD', 'Admin@123456'))


@pytest.fixture(scope='module')
def people(db):
    """Second persons for four-eyes: a manager, another admin, and a supervisor (not an approver role)."""
    from werkzeug.security import generate_password_hash
    tag, made = uuid.uuid4().hex[:6], {}
    with db.cursor() as cur:
        for role in ('manager', 'admin', 'supervisor'):
            name = f'qa-{role[:3]}-{tag}'
            cur.execute("""INSERT INTO users(username,display_name,password_hash,role,active,must_change_password)
                           VALUES(%s,%s,%s,%s,TRUE,FALSE) RETURNING id""",
                        (name, 'QA ' + role, generate_password_hash('Test@123456'), role))
            made[role] = (cur.fetchone()['id'], name)
    out = {role: _login(name, 'Test@123456') for role, (_, name) in made.items()}
    out['names'] = {role: name for role, (_, name) in made.items()}
    yield out
    with db.cursor() as cur:
        for uid, _ in made.values():
            cur.execute('DELETE FROM users WHERE id=%s', (uid,))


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
        cur.execute('DELETE FROM qc_inspections WHERE operation_id=%s', (g['operation_id'],))
        cur.execute("DELETE FROM kiosk_client_events WHERE kiosk_id=%s", ('STANDBY:' + node_id,))
        for t in ('standby_import_events', 'standby_handbacks', 'standby_station_grants', 'standby_activations',
                  'standby_decisions'):
            cur.execute(f'DELETE FROM {t} WHERE node_id=%s', (node_id,))
        cur.execute('DELETE FROM standby_nodes WHERE node_id=%s', (node_id,))


_seq = {}


def item(n, kind='START', seq=None, status='CONFIRMED_LOCAL', reasons=(), session_key=None, epoch=None,
         ownership='VERIFIED', received=None, event_id=None, activated_by=ACTIVATOR, **over):
    if seq is None:
        _seq[n['id']] = _seq.get(n['id'], 0) + 1
        seq = _seq[n['id']]
    s = seq
    eid = event_id or str(uuid.uuid4())
    body = {
        'event_id': eid, 'seq': s, 'payload_hash': hashlib.sha256(f'{eid}{kind}{over}'.encode()).hexdigest(),
        'row_hash': hashlib.sha256(f'row{s}{eid}'.encode()).hexdigest(), 'station_code': n['station'],
        'epoch': n['epoch'] if epoch is None else epoch,
        'activation': {'id': 1, 'activated_by': activated_by, 'role': 'admin',
                       'activated_at': n.setdefault('activated_at', (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()),
                       'ownership': ownership, 'mode': 'CONFIRMED', 'snapshot_version': 1,
                       'main_probe': {'reachable': False, 'second_path': {'path': 'PHONE_4G', 'note': '4G also down'}}},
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


def preview(who, n, action, *events):
    ids = ','.join(e['event_id'] for e in events)
    r = who.get(f'{API}/admin/preview', params={'node_id': n['id'], 'station_code': n['station'], 'action': action,
                                                 'event_ids': ids}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def decide(who, n, action, *events, note='', decision_id=None, manifest=None):
    if manifest is None:
        manifest = preview(who, n, action, *events)['manifest_sha256']
    return who.post(f'{API}/admin/decisions', json={
        'decision_id': decision_id or str(uuid.uuid4()), 'node_id': n['id'], 'station_code': n['station'],
        'action': action, 'event_ids': [e['event_id'] for e in events], 'manifest_sha256': manifest, 'note': note},
        timeout=60)


def states(db, *events):
    rows = db.execute('SELECT event_id::text e, state FROM standby_import_events WHERE event_id = ANY(%s::uuid[])',
                      ([e['event_id'] for e in events],)).fetchall()
    return {r['e']: r['state'] for r in rows}


def counts(db):
    return {t: db.execute(f'SELECT count(*) n FROM {t}').fetchone()['n'] for t in BUSINESS}


def sessions(db, employee_id):
    return db.execute('SELECT id,status,good_qty FROM work_sessions WHERE employee_id=%s ORDER BY id', (employee_id,)).fetchall()


def test_flag_off_by_default_and_node_auth_required(node, api):
    for base in (BASE_URL, STRICT_URL):                      # flag unset -> nothing exposed, even to an admin
        assert requests.get(f'{base}/api/standby/v1/snapshot', headers={'Authorization': 'Bearer ' + node['token']},
                            timeout=10).status_code == 404
        assert requests.post(f'{base}/api/standby/v1/import', json={}, timeout=10).status_code == 404
    for path in ('/admin/quarantine', '/admin/incidents', '/admin/console', '/admin/console/console.js', '/admin/audit'):
        assert api.get(f'{BASE_URL}/api/standby/v1{path}', timeout=10).status_code == 404, path
    assert requests.get(f'{API}/snapshot', timeout=10).status_code == 401
    assert requests.get(f'{API}/snapshot', headers={'Authorization': 'Bearer nope'}, timeout=10).status_code == 401
    assert requests.get(f'{API}/admin/console', timeout=10).status_code in (401, 302, 403)


def test_admin_console_served_only_with_flag_and_strict_csp(sapi, people):
    r = sapi.get(f'{API}/admin/console', timeout=10)
    assert r.status_code == 200 and 'staging' in r.text and "script-src 'self'" in r.headers['Content-Security-Policy']
    assert sapi.get(f'{API}/admin/console/console.js', timeout=10).status_code == 200
    assert sapi.get(f'{API}/admin/console/..%2Fstandby.py', timeout=10).status_code == 404
    assert people['supervisor'].get(f'{API}/admin/console', timeout=10).status_code == 403


def test_snapshot_is_signed_scoped_and_read_only(node, db):
    tables = ('work_sessions', 'kiosk_client_events', 'audit_logs', 'standby_import_events', 'standby_handbacks',
              'standby_station_grants', 'kiosk_idempotency', 'standby_audit', 'standby_activations')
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


def test_import_is_staging_only_then_four_eyes_batch_apply_once(node, db, sapi, people):
    start = item(node)
    finish = item(node, 'FINISH', session_key=start['session_key'], good_qty=5, defect_qty=1)
    before = counts(db)
    res = send(node, start, finish)
    assert {x['state'] for x in res.values()} == {'STAGED'} and all(not x['review'] for x in res.values()), res
    assert counts(db) == before, 'import touched a business table'                  # staging only
    assert sessions(db, node['employee_id']) == []
    again = send(node, start, finish)                        # lost import ACK: same answer, nothing new
    assert all(x['duplicate'] and x['state'] == 'STAGED' for x in again.values())
    # Four eyes: the activator, and a non-approver role, are refused before anything happens.
    r = decide(sapi, node, 'apply', start, finish)
    assert r.status_code == 403 and 'FOUR_EYES' in r.text, r.text
    r = decide(people['supervisor'], node, 'apply', start, finish, manifest='0' * 64)
    assert r.status_code == 403, r.text
    assert set(states(db, start, finish).values()) == {'STAGED'}
    # A wrong manifest (not what the approver previewed) is refused.
    assert decide(people['manager'], node, 'apply', start, finish, manifest='0' * 64).status_code == 409
    did = str(uuid.uuid4())
    ok = decide(people['manager'], node, 'apply', start, finish, decision_id=did)
    assert ok.status_code == 200, ok.text
    assert {x['state'] for x in ok.json()['results']} == {'APPLIED'}
    rows = sessions(db, node['employee_id'])
    assert len(rows) == 1 and rows[0]['status'] == 'CLOSED' and rows[0]['good_qty'] == 5
    # Lost decision ACK: the same decision_id returns the stored result, no second effect.
    replay = decide(people['manager'], node, 'apply', start, finish, decision_id=did, manifest=ok.json()['manifest_sha256'])
    assert replay.status_code == 200 and replay.json()['duplicate'] is True
    assert decide(people['admin'], node, 'apply', start, finish).status_code == 409    # already decided
    assert sessions(db, node['employee_id']) == rows                                   # nothing counted twice
    assert all(x['state'] == 'APPLIED' and x['duplicate'] for x in send(node, start, finish).values())
    forged = {**start, 'payload_hash': 'f' * 64}
    assert send(node, forged)[start['event_id']]['reason_code'] == 'IDEMPOTENCY_PAYLOAD_CONFLICT'
    clash = item(node, seq=start['seq'])
    assert send(node, clash)[clash['event_id']]['reason_code'] == 'LOCAL_SEQUENCE_CONFLICT'
    rec = node['http'].get(f'{API}/reconcile', timeout=10).json()
    assert rec['missing_seqs'] == [] and rec['count'] == 2 and rec['by_state'] == {'APPLIED': 2}
    ledger = node['http'].get(f'{API}/ledger', params={'after_seq': 0}, timeout=10).json()['items']
    assert [x['state'] for x in ledger] == ['APPLIED', 'APPLIED']
    audit = db.execute("SELECT action, actor FROM standby_audit WHERE node_id=%s ORDER BY id", (node['id'],)).fetchall()
    assert ('DECISION_APPLY', people['names']['manager']) in [(a['action'], a['actor']) for a in audit]
    with pytest.raises(Exception, match='append-only'):
        with db.cursor() as cur:
            cur.execute("UPDATE standby_audit SET actor='x' WHERE node_id=%s", (node['id'],))


def test_flags_need_a_note_hard_conflicts_discard_only(node, db, people, sapi):
    prov = item(node, status='PROVISIONAL', reasons=['SNAPSHOT_STALE'])
    rej = item(node, status='REJECTED', reasons=['QC_HOLD'])
    res = send(node, prov, rej)
    assert res[prov['event_id']]['state'] == 'STAGED' and res[prov['event_id']]['review'] == ['PROVISIONAL:SNAPSHOT_STALE']
    assert res[rej['event_id']]['state'] == 'LOCAL_REJECTED'
    mgr = people['manager']
    assert decide(mgr, node, 'apply', prov).status_code == 400            # flagged: a reasoned note is mandatory
    r = decide(mgr, node, 'apply', prov, note='paper log confirms the START')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'APPLIED', r.text
    assert len(sessions(db, node['employee_id'])) == 1
    # fencing: once the grant is revoked, later writes with that epoch are a HARD conflict
    sapi.post(f"{API}/admin/grants/{node['station_id']}/revoke", json={'reason': 'test fence'}, timeout=10)
    late = item(node, 'FINISH', session_key=prov['session_key'], good_qty=4,
                received=datetime.now(timezone.utc) + timedelta(seconds=5))
    assert 'FENCED' in send(node, late)[late['event_id']]['review']
    r = decide(mgr, node, 'apply', late, note='trying to apply a fenced finish')
    assert r.status_code == 409 and 'HARD_CONFLICT' in r.text
    assert decide(mgr, node, 'discard', late, note='nope').status_code == 400   # discard needs a reason too
    r = decide(mgr, node, 'discard', late, note='written after the grant was revoked')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'DISCARDED'
    assert sessions(db, node['employee_id'])[0]['status'] == 'OPEN'           # fenced FINISH never applied
    assert db.execute('SELECT decided_by, decision_note FROM standby_import_events WHERE event_id=%s',
                      (late['event_id'],)).fetchone()['decided_by'] == people['names']['manager']


def test_f5_activation_without_second_path_is_flagged_and_needs_a_note(node, db, people):
    """Defence in depth for F5: an activation that did not record a second-path check (old node,
    or require_second_path=false) is staged with SECOND_PATH_UNVERIFIED; applying it needs a note."""
    ev = item(node)
    ev['activation']['main_probe'] = {'reachable': False}
    odd = item(node)
    odd['activation']['main_probe'] = {'reachable': False, 'second_path': {'path': 'NOT_REQUIRED_BY_CONFIG'}}
    res = send(node, ev, odd)
    assert res[ev['event_id']]['review'] == ['SECOND_PATH_UNVERIFIED']
    assert res[odd['event_id']]['review'] == ['SECOND_PATH_UNVERIFIED']
    mgr = people['manager']
    assert decide(mgr, node, 'apply', ev).status_code == 400              # flagged: note required
    r = decide(mgr, node, 'apply', ev, note='IT confirmed the Main outage by phone at 08:12')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'APPLIED', r.text


@pytest.mark.usefixtures('all_day_test_shift')
def test_lost_ack_web_start_is_flagged_rejected_on_apply_then_discarded(node, db, api, people):
    """F2: a web START committed just before the outage (ACK lost) + the same work
    re-entered in emergency must be REVIEWABLE (not stuck RETRY) and never double.

    The web START goes through the real kiosk shift gate, so the test brings its own
    all-day shift: without it the test failed with SHF-409 OUTSIDE_SHIFT whenever CI ran
    outside the seeded DAY/NIGHT windows (runs 47548721743, 47583290612)."""
    web = api.post(f'{BASE_URL}/api/kiosk-web/start', json={
        'request_id': f'PG-LOSTACK-{uuid.uuid4()}', 'employee_id': node['employee_id'],
        'operation_id': node['operation_id'], 'device_uuid': 'PG-WEB-LOSTACK'}, timeout=15)
    assert web.status_code == 201, web.text
    s = item(node, received=datetime.now(timezone.utc) + timedelta(seconds=2), reasons=['UNKNOWN_PRIOR_OUTCOME'])
    res = send(node, s)[s['event_id']]
    assert res['state'] == 'STAGED' and 'POSSIBLE_DUPLICATE_START' in res['review'], res
    mgr = people['manager']
    p = preview(mgr, node, 'apply', s)
    assert p['needs_review'] == [s['event_id']] and 'POSSIBLE_DUPLICATE_START' in p['events'][0]['live']
    r = decide(mgr, node, 'apply', s, note='trying anyway to prove Main refuses')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'REJECTED_ON_APPLY', r.text
    assert len(sessions(db, node['employee_id'])) == 1                         # no double count
    r = decide(mgr, node, 'discard', s, note='same work as the lost-ACK web START')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'DISCARDED'
    ledger = node['http'].get(f'{API}/ledger', timeout=10).json()['items']
    assert [x['state'] for x in ledger] == ['DISCARDED']


def test_open_session_from_an_earlier_emergency_of_the_same_node_is_flagged_on_preview(node, db, people):
    """Real kiosk laptop, 2026-12-06: a START carried over at an earlier freeze is applied and stays OPEN on Main
    with device_uuid 'STANDBY:<node>'. In the NEXT emergency the same worker STARTs again on the same node. The
    preview must show that overlap (the reviewer decides), instead of reporting the event clean and letting the
    apply end in REJECTED_ON_APPLY that then blocks the handback with a 409."""
    mgr = people['manager']
    t0 = datetime.now(timezone.utc)
    act1 = {'id': 1, 'activated_by': ACTIVATOR, 'role': 'admin', 'activated_at': (t0 - timedelta(hours=3)).isoformat(),
            'ownership': 'VERIFIED', 'mode': 'CONFIRMED', 'snapshot_version': 1,
            'main_probe': {'reachable': False, 'second_path': {'path': 'PHONE_4G', 'note': '4G also down'}}}
    carried = item(node, received=t0 - timedelta(hours=2), activation=act1)
    send(node, carried)
    r = decide(mgr, node, 'apply', carried)
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'APPLIED', r.text
    open_ = [x for x in sessions(db, node['employee_id']) if x['status'] == 'OPEN']
    assert len(open_) == 1, open_                                    # carried over: still open on Main
    act2 = {**act1, 'id': 2, 'activated_at': (t0 - timedelta(minutes=30)).isoformat()}
    again = item(node, received=t0 - timedelta(minutes=5), activation=act2)
    send(node, again)
    pv = preview(mgr, node, 'apply', again)
    ev = next(e for e in pv['events'] if e['event_id'] == again['event_id'])
    assert 'POSSIBLE_DUPLICATE_START' in (ev.get('live') or []), ev     # was [] (own-node sessions were invisible)
    # Within ONE activation the node's own sessions stay invisible to this check (unchanged behaviour).
    same = item(node, received=t0 - timedelta(minutes=4), activation=act1)
    send(node, same)
    ev1 = next(e for e in preview(mgr, node, 'apply', same)['events'] if e['event_id'] == same['event_id'])
    assert 'POSSIBLE_DUPLICATE_START' not in (ev1.get('live') or []) and 'CONFLICT_OVERLAP' not in (ev1.get('live') or []), ev1


def test_qc_revalidated_at_apply_manifest_changes_and_retry_after_release(node, db, people):
    with db.cursor() as cur:                                  # an older, finished session whose QC is still open
        cur.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,start_request_id,started_at,
                         ended_at,status) VALUES(%s,%s,%s,'PG-OLD',%s,now()-interval '3 hours',now()-interval '2 hours','CLOSED')
                       RETURNING id""", (node['employee_id'], node['operation_id'], node['station_id'], f'PG-OLD-{uuid.uuid4()}'))
        old = cur.fetchone()['id']
    s = item(node)
    assert send(node, s)[s['event_id']]['review'] == []
    mgr = people['manager']
    seen = preview(mgr, node, 'apply', s)['manifest_sha256']
    with db.cursor() as cur:
        cur.execute("INSERT INTO qc_inspections(session_id,operation_id,status) VALUES(%s,%s,'OPEN') RETURNING id",
                    (old, node['operation_id']))
        qc = cur.fetchone()['id']
    r = decide(mgr, node, 'apply', s, manifest=seen)       # world changed after the preview
    assert r.status_code == 409 and 'MANIFEST_MISMATCH' in r.text
    r = decide(mgr, node, 'apply', s, note='QC still open, expect refusal')
    assert r.status_code == 200 and r.json()['results'][0] == {**r.json()['results'][0], 'state': 'REJECTED_ON_APPLY',
                                                               'reason_code': 'QC_HOLD'}
    with db.cursor() as cur:
        cur.execute("UPDATE qc_inspections SET status='COMPLETED' WHERE id=%s", (qc,))
    r = decide(mgr, node, 'retry', s, note='QC released, retrying')
    assert r.status_code == 200 and r.json()['results'][0]['state'] == 'APPLIED', r.text
    assert db.execute('SELECT attempts FROM standby_import_events WHERE event_id=%s', (s['event_id'],)).fetchone()['attempts'] == 2


def test_retry_state_is_terminal_actionable_retry_or_discard(node, db, people):
    a, b = item(node), item(node, 'FINISH', session_key='MAIN:999999999', good_qty=1, status='PROVISIONAL',
                             reasons=['MAIN_SESSION_STATE_UNKNOWN'])
    send(node, a, b)
    with db.cursor() as cur:                                  # as left by an earlier TEMPORARY_FAILURE at apply
        cur.execute("UPDATE standby_import_events SET state='RETRY', reason_code='TEMPORARY_FAILURE', attempts=1 "
                    "WHERE event_id = ANY(%s::uuid[])", ([a['event_id'], b['event_id']],))
    mgr = people['manager']
    r = mgr.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'retry', 'note': 'DB back, retry'}, timeout=30)
    assert r.status_code == 200 and r.json()['item']['results'][0]['state'] == 'APPLIED', r.text
    assert mgr.post(f"{API}/admin/events/{b['event_id']}/resolve", json={'action': 'discard', 'note': 'no'},
                    timeout=10).status_code == 400
    r = mgr.post(f"{API}/admin/events/{b['event_id']}/resolve", json={'action': 'discard', 'note': 'Main session unknown'},
                 timeout=10)
    assert r.status_code == 200 and r.json()['item']['results'][0]['state'] == 'DISCARDED'
    assert db.execute('SELECT count(*) n FROM standby_import_events WHERE node_id=%s', (node['id'],)).fetchone()['n'] == 2


def test_finish_before_start_waits_then_applies_in_one_batch(node, db, people):
    start = item(node)
    finish = item(node, 'FINISH', session_key=start['session_key'], good_qty=2)
    send(node, finish)
    mgr = people['manager']
    r = decide(mgr, node, 'apply', finish, note='finish arrived first')
    assert r.json()['results'][0]['reason_code'] == 'START_NOT_APPLIED'
    send(node, start)
    r = decide(mgr, node, 'apply', start, finish, note='both now staged')
    assert [x['state'] for x in r.json()['results']] == ['APPLIED', 'APPLIED'], r.text
    assert sessions(db, node['employee_id'])[0]['good_qty'] == 2


def test_concurrent_approvals_apply_exactly_once(node, db, people):
    start = item(node)
    send(node, start)
    manifest = preview(people['manager'], node, 'apply', start)['manifest_sha256']
    out = {}

    def go(role):
        out[role] = decide(people[role], node, 'apply', start, manifest=manifest)
    threads = [threading.Thread(target=go, args=(r,)) for r in ('manager', 'admin')]
    [t.start() for t in threads]
    [t.join() for t in threads]
    codes = sorted(r.status_code for r in out.values())
    assert codes == [200, 409], {k: (v.status_code, v.text[:200]) for k, v in out.items()}
    assert len(sessions(db, node['employee_id'])) == 1
    did, same = str(uuid.uuid4()), {}
    b = item(node, 'FINISH', session_key=start['session_key'], good_qty=1)
    send(node, b)
    m2 = preview(people['manager'], node, 'apply', b)['manifest_sha256']

    def again(i):
        same[i] = decide(people['manager'], node, 'apply', b, decision_id=did, manifest=m2)
    threads = [threading.Thread(target=again, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [r.status_code for r in same.values()] == [200, 200]
    assert sorted(bool(r.json().get('duplicate')) for r in same.values()) == [False, True]
    assert db.execute('SELECT count(*) n FROM standby_decisions WHERE id=%s', (did,)).fetchone()['n'] == 1


def _handback(n, last, count=None, frozen=True, by='totruong'):
    return n['http'].post(f'{API}/handback', json={
        'station_code': n['station'], 'activation_id': 1, 'epoch': n['epoch'], 'frozen': frozen,
        'max_seq': last['seq'], 'count': count or last['seq'], 'last_row_hash': last['row_hash'],
        'activated_by': ACTIVATOR, 'requested_by': by}, timeout=10)


def test_handback_frozen_hwm_four_eyes_signed_receipt_and_fence(node, db, sapi, people):
    s = item(node)
    f = item(node, 'FINISH', session_key=s['session_key'], good_qty=3)
    send(node, s, f)
    assert _handback(node, f, frozen=False).status_code == 409                  # must drain + freeze first
    hb = _handback(node, f)
    assert hb.status_code == 201, hb.text
    hid = hb.json()['handback_id']
    r = people['manager'].post(f'{API}/admin/handbacks/{hid}/approve', json={}, timeout=10)
    assert r.status_code == 409 and 'not decided' in r.text, r.text               # staged events block handback
    assert decide(people['manager'], node, 'apply', s, f).status_code == 200
    r = sapi.post(f'{API}/admin/handbacks/{hid}/approve', json={}, timeout=10)
    assert r.status_code == 403 and 'FOUR_EYES' in r.text                         # the activator cannot approve
    r = people['supervisor'].post(f'{API}/admin/handbacks/{hid}/approve', json={}, timeout=10)
    assert r.status_code == 403
    assert node['http'].get(f'{API}/handback/{hid}', timeout=10).json()['state'] == 'PENDING'   # no auto failback
    ok = people['manager'].post(f'{API}/admin/handbacks/{hid}/approve', json={'note': 'reconciled'}, timeout=10)
    assert ok.status_code == 200, ok.text
    again = people['manager'].post(f'{API}/admin/handbacks/{hid}/approve', json={'note': 'reconciled'}, timeout=10)
    assert again.status_code == 200 and again.json()['duplicate'] is True       # lost ACK on approve
    receipt = node['http'].get(f'{API}/handback/{hid}', timeout=10).json()['receipt']
    assert _verify(receipt) and receipt['last_row_hash'] == f['row_hash'] and receipt['max_seq'] == f['seq']
    assert receipt['approved_by'] == people['names']['manager']
    assert db.execute('SELECT count(*) n FROM standby_station_grants WHERE node_id=%s AND revoked_at IS NULL',
                      (node['id'],)).fetchone()['n'] == 0
    straggler = item(node, received=datetime.now(timezone.utc) - timedelta(hours=1))   # past the HWM, backdated clock
    assert 'FENCED' in send(node, straggler)[straggler['event_id']]['review']
    assert db.execute("SELECT count(*) n FROM standby_audit WHERE node_id=%s AND action='HANDBACK_APPROVED'",
                      (node['id'],)).fetchone()['n'] == 1


def test_handback_hwm_mismatch_refused_and_reject_returns_to_frozen(node, db, people):
    s = item(node)
    send(node, s)
    decide(people['manager'], node, 'discard', s, note='test: discard to reach terminal')
    bad = _handback(node, {**s, 'row_hash': 'a' * 64})
    hid = bad.json()['handback_id']
    r = people['admin'].post(f'{API}/admin/handbacks/{hid}/approve', json={}, timeout=10)
    assert r.status_code == 409 and 'hash' in r.text
    assert people['admin'].post(f'{API}/admin/handbacks/{hid}/reject', json={'note': 'no'}, timeout=10).status_code == 400
    r = people['admin'].post(f'{API}/admin/handbacks/{hid}/reject', json={'note': 'hash mismatch, re-request'}, timeout=10)
    assert r.status_code == 200
    got = node['http'].get(f'{API}/handback/{hid}', timeout=10).json()
    assert got['state'] == 'REJECTED' and 'mismatch' in got['note']
    assert _handback(node, s).status_code == 201                                  # can ask again after a rejection


def test_incidents_and_quarantine_views(node, people):
    p = item(node, status='PROVISIONAL', reasons=['SNAPSHOT_STALE'])
    send(node, p)
    inc = people['manager'].get(f'{API}/admin/incidents', timeout=10).json()['items']
    mine = next(i for i in inc if i['node_id'] == node['id'])
    assert mine['activated_by'] == ACTIVATOR and mine['open'] == 1 and mine['flagged_open'] == 1
    q = people['manager'].get(f'{API}/admin/quarantine', params={'node_id': node['id']}, timeout=10).json()['items']
    assert [x['state'] for x in q] == ['STAGED']
    changed = item(node, seq=99, activated_by='someone-else')                   # same activation id, other activator
    assert 'ACTIVATION_MISMATCH' in send(node, changed)[changed['event_id']]['review']


def test_revoked_node_loses_token_and_grants(node, db, sapi):
    r = sapi.post(f"{API}/admin/nodes/{node['id']}/revoke", json={'reason': 'laptop stolen (drill)'}, timeout=10)
    assert r.status_code == 200 and r.json()['grants_revoked'], r.text
    assert node['http'].get(f'{API}/snapshot', timeout=10).status_code == 401
    assert node['http'].post(f'{API}/import', json={'node_id': node['id'], 'events': []}, timeout=10).status_code == 401
    assert db.execute('SELECT count(*) n FROM standby_station_grants WHERE node_id=%s AND revoked_at IS NULL',
                      (node['id'],)).fetchone()['n'] == 0
    assert sapi.post(f"{API}/admin/nodes/{node['id']}/revoke", json={}, timeout=10).status_code == 404
