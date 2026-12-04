"""Independent QA, end to end: the REAL laptop node (standby/mesflow_standby)
talking to the REAL Main standby API (mesflow-test-api-standby, flag ON,
TEST-ONLY key) on the shared test PostgreSQL. Synthetic fixtures only.

Faults are injected in the node's HTTP layer: Main "down" for the node's
own probe, and import responses dropped AFTER Main committed (lost ACK).
Skips as PENDING_INTEGRATION when the tree has no standby implementation.
"""
import json
import time
import uuid

import pytest

try:
    from standby_qa_support import (API, BASE_URL, StandbyError, _activate, _ev, _sessions, _sync,  # noqa: F401
                                    admin, approve_all, approver, drain_freeze, main_rows, node, preview)
except ImportError as exc:
    pytest.skip(str(exc), allow_module_level=True)

pytestmark = pytest.mark.postgres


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
    assert len(main_rows(db, n['id'])) == 2, 'Main committed although the node saw no ACK'
    svc.upload_all()                                     # resend after lost ACK: duplicates, not new rows
    assert len(main_rows(db, n['id'])) == 2
    assert {s for s, _ in _sync(n).values()} <= {'STAGED', 'QUARANTINED'}, _sync(n)   # sent, NOT official
    assert _sessions(db, n['employee_id']) == [], 'staged events applied without approval'
    approve_all(approver, n)                             # second person, contracts v1.1
    states = _sync(n)
    assert {s for s, _ in states.values()} == {'APPLIED'}, states
    rows = _sessions(db, n['employee_id'])
    assert len(rows) == 1 and rows[0]['good_qty'] == 5, rows   # no double count after lost ACK + resend
    assert abs(rows[0]['started_at'].timestamp() - received[a['event_id']]) < 1.0, 'START time is not the capture time'
    assert abs(rows[0]['ended_at'].timestamp() - received[f['event_id']]) < 1.0, 'FINISH time is not the capture time'

    assert svc.reconcile()['ok'] is True
    assert svc.mode(n['station']) == 'EMERGENCY', 'auto failback after Main became reachable'
    drain_freeze(n)
    with pytest.raises(StandbyError) as exc:          # frozen -> no new local writes
        svc.record_event(_ev(n, 'START'))
    assert exc.value.code == 'STANDBY_NOT_ACTIVE'
    hb = svc.request_handback(n['station'], 'admin')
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
    assert [s for s, _ in _sync(n).values()] == ['QUARANTINED'], _sync(n)
    assert main_rows(db, n['id'])[a['event_id']]['review_reasons'], 'provisional event staged without review flags'
    assert _sessions(db, n['employee_id']) == [], 'provisional event applied without review'
    drain_freeze(n)
    svc.upload_all()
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


def test_e2e_event_written_after_grant_revoke_is_fenced(node, db, admin, approver):
    n, svc, proxy = node, node['svc'], node['proxy']
    assert svc.refresh_snapshot()['accepted'] is True
    proxy.main_down = True                               # partition: the node cannot learn of the revoke
    assert _activate(n)['ownership'] == 'VERIFIED'
    before = svc.record_event(_ev(n, 'START'))           # owned at capture time -> may be applied
    r = admin.post(f"{API}/admin/grants/{n['station_id']}/revoke", json={'reason': 'QA fence'}, timeout=10)
    assert r.status_code == 200, r.text
    time.sleep(1.1)
    after = svc.record_event(_ev(n, 'FINISH', local_session_key=before['session_key'], good_qty=2,
                                  defect_qty=0, rework_qty=0))
    assert after['status'] == 'CONFIRMED_LOCAL', after  # the node still believes it owns the station
    svc.upload_all()
    rows = main_rows(db, n['id'])
    assert 'FENCED' in (rows[after['event_id']]['review_reasons'] or []), rows
    assert after['event_id'] in preview(approver, n)['hard'], 'FENCED must be a hard conflict (discard only)'
    approve_all(approver, n)                             # applies everything that is not hard
    rows = main_rows(db, n['id'])
    assert rows[before['event_id']]['state'] == 'APPLIED', rows
    assert rows[after['event_id']]['state'] != 'APPLIED', rows
    sess = _sessions(db, n['employee_id'])
    assert len(sess) == 1 and sess[0]['ended_at'] is None, 'fenced FINISH was applied'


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

# F1 (four-eyes) and F2 (RETRY not resolvable) are covered, without xfail, by
# test_standby_regress_qa_pg.py::test_r2a/r2b/r2c and ::test_r5.
