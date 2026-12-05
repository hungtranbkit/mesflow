"""Offline-sync idempotency is scoped to the authenticated kiosk identity.

Production 2026-12-05: two physical boards (Máy 1 / Máy 2) both carried the
DEVICE_ID label ``ESP32-KIOSK-001``. Firmware builds client_event_id as
``<DEVICE_ID>-<counter>``, so Máy 2's genuine START reused Máy 1's id and was
refused as IDEMPOTENCY_PAYLOAD_CONFLICT. Two kiosk identities that share a
label and an event-id sequence must each keep exactly-once semantics without
seeing, adopting or blocking the other's events.
"""
import uuid

import pytest

from conftest import BASE_URL



def _event(event_id, sequence, kind, local_session, worker_qr, operation_qr, **extra):
    event = {
        'schema_version': 1,
        'client_event_id': event_id,
        'local_sequence': sequence,
        'local_session_id': local_session,
        'session_trace_id': local_session,
        'event_type': kind,
        'worker_qr': worker_qr,
        'operation_qr': operation_qr,
        'good_qty': extra.pop('good', 0),
        'defect_qty': extra.pop('defect', 0),
        'repairable_qty': 0,
        'scrap_qty': 0,
        'time_quality': 'unknown',
        'boot_id': extra.pop('boot', 'BOOT-1'),
        'device_uptime_ms': sequence * 100,
        'offline_snapshot_revision': 'TEST-REVISION',
        'offline': True,
    }
    event.update(extra)
    return event


def _post(api, kiosk, station, events):
    response = api.post(f'{BASE_URL}/api/kiosk/offline-sync', json={
        'device_id': kiosk, 'station_code': station, 'events': events,
    }, timeout=30)
    assert response.status_code == 200, response.text
    return response.json()['results']


@pytest.fixture()
def pair(seeded_factory):
    g = seeded_factory
    label = f'SHARED-LABEL-{uuid.uuid4().hex[:8]}'
    return {
        'g': g,
        'a': f'CODEX-KIOSK-A-{uuid.uuid4().hex[:8]}',
        'b': f'CODEX-KIOSK-B-{uuid.uuid4().hex[:8]}',
        'station': f'TEST-ST-{g["suffix"]}',
        'worker': f'WF|EMP|TEST-{g["suffix"]}',
        'operation': f'WF|OP|TEST-OP-{g["suffix"]}',
        # What both boards send: the same label-derived ids and local sessions.
        'start_id': f'{label}-0000000006',
        'finish_id': f'FINISH-{label}-79BBC784-1',
        'local': f'LS-{label}-0000000006',
    }


def _sessions(db, employee_id):
    with db.cursor() as cur:
        cur.execute("""SELECT id,device_uuid,status,good_qty,defect_qty,start_request_id,finish_request_id
                       FROM work_sessions WHERE employee_id=%s ORDER BY id""", (employee_id,))
        return cur.fetchall()


def _kiosk_ids(db, *kiosks):
    with db.cursor() as cur:
        cur.execute('SELECT device_uuid FROM kiosk_identities WHERE device_uuid=ANY(%s) OR device_id=ANY(%s)',
                    (list(kiosks), list(kiosks)))
        return [r['device_uuid'] for r in cur.fetchall()]


def _cycle(p, kiosk, good, **extra):
    start = _event(p['start_id'], 6, 'START', p['local'], p['worker'], p['operation'], **extra)
    finish = _event(p['finish_id'], 7, 'FINISH', p['local'], p['worker'], p['operation'], good=good, **extra)
    return start, finish


def test_two_identities_sharing_label_and_sequence_each_get_their_own_session(api, db, pair):
    p = pair
    a_start, a_finish = _cycle(p, p['a'], good=3)
    b_start, b_finish = _cycle(p, p['b'], good=5)

    assert [x['status'] for x in _post(api, p['a'], p['station'], [a_start, a_finish])] == ['accepted', 'accepted']
    # Before the fix this START was 'rejected' / IDEMPOTENCY_PAYLOAD_CONFLICT.
    b = _post(api, p['b'], p['station'], [b_start, b_finish])
    assert [x['status'] for x in b] == ['accepted', 'accepted'], b

    rows = _sessions(db, p['g']['employee_id'])
    assert len(rows) == 2
    assert rows[0]['id'] != rows[1]['id']
    assert [r['status'] for r in rows] == ['CLOSED', 'CLOSED']
    assert sorted(r['good_qty'] for r in rows) == [3, 5]
    # Each session carries its own authenticated identity, never the other's.
    assert len({r['device_uuid'] for r in rows}) == 2
    # The first kiosk keeps the raw key (unchanged contract); only the
    # colliding one is namespaced.
    assert rows[0]['start_request_id'] == p['start_id']
    assert rows[1]['start_request_id'].startswith('kiosk:') and rows[1]['start_request_id'].endswith(p['start_id'])

    with db.cursor() as cur:
        cur.execute('SELECT kiosk_id,status,server_session_id FROM kiosk_client_events WHERE client_event_id=%s ORDER BY id',
                    (p['start_id'],))
        ledger = cur.fetchall()
    assert [r['status'] for r in ledger] == ['accepted', 'accepted']
    assert len({r['kiosk_id'] for r in ledger}) == 2
    assert {r['server_session_id'] for r in ledger} == {rows[0]['id'], rows[1]['id']}


def test_retries_and_reboot_resend_stay_exactly_once_per_identity(api, db, pair):
    p = pair
    a_events = list(_cycle(p, p['a'], good=3))
    b_events = list(_cycle(p, p['b'], good=5))
    _post(api, p['a'], p['station'], a_events)
    first_b = _post(api, p['b'], p['station'], b_events)

    # Lost-response retry and a reboot replaying the persisted queue: the
    # device resends the exact same bytes, interleaved with the other kiosk.
    for _ in range(2):
        assert [x['status'] for x in _post(api, p['b'], p['station'], b_events)] == ['duplicate', 'duplicate']
        assert [x['status'] for x in _post(api, p['a'], p['station'], a_events)] == ['duplicate', 'duplicate']
    again = _post(api, p['b'], p['station'], b_events)
    assert [x['server_session_id'] for x in again] == [x['server_session_id'] for x in first_b]
    assert len(_sessions(db, p['g']['employee_id'])) == 2


def test_conflicting_payload_is_still_refused_within_one_identity(api, db, pair):
    p = pair
    _post(api, p['a'], p['station'], list(_cycle(p, p['a'], good=3)))
    _, b_finish = _cycle(p, p['b'], good=5)
    b_start, _ = _cycle(p, p['b'], good=5)
    _post(api, p['b'], p['station'], [b_start, b_finish])

    changed = dict(b_finish, good_qty=999)
    result = _post(api, p['b'], p['station'], [changed])[0]
    assert result['status'] == 'rejected' and result['reason_code'] == 'IDEMPOTENCY_PAYLOAD_CONFLICT'
    rows = _sessions(db, p['g']['employee_id'])
    assert sorted(r['good_qty'] for r in rows) == [3, 5]


def test_pre_fix_retryable_event_replays_its_own_raw_key_exactly_once(api, db, pair):
    """An event whose business effect committed under the raw key but whose
    ledger row was left 'retryable' (pre-0067 in-flight state) must replay
    that same session, not open a second one -- and a colliding kiosk that
    arrives afterwards still gets its own session."""
    p = pair
    a_start = _cycle(p, p['a'], good=3)[0]
    first = _post(api, p['a'], p['station'], [a_start])[0]
    assert first['status'] == 'accepted'
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_client_events SET status='retryable' WHERE client_event_id=%s", (p['start_id'],))
    replay = _post(api, p['a'], p['station'], [a_start])[0]
    assert replay['status'] == 'accepted' and replay['server_session_id'] == first['server_session_id']
    assert len(_sessions(db, p['g']['employee_id'])) == 1

    # Close A's session so the (single) test employee may start again on B.
    _post(api, p['a'], p['station'], [_cycle(p, p['a'], good=3)[1]])
    b = _post(api, p['b'], p['station'], [_cycle(p, p['b'], good=5)[0]])[0]
    assert b['status'] == 'accepted' and b['server_session_id'] != first['server_session_id']
    rows = _sessions(db, p['g']['employee_id'])
    assert len(rows) == 2 and len({r['device_uuid'] for r in rows}) == 2


def test_old_firmware_event_id_and_device_sequence_fields_are_scoped_too(api, db, pair):
    p = pair
    _post(api, p['a'], p['station'], list(_cycle(p, p['a'], good=3)))
    old = []
    for event in _cycle(p, p['b'], good=5):
        legacy = dict(event)
        legacy['event_id'] = legacy.pop('client_event_id')
        legacy['device_sequence'] = legacy.pop('local_sequence')
        old.append(legacy)
    result = _post(api, p['b'], p['station'], old)
    assert [x['status'] for x in result] == ['accepted', 'accepted'], result
    # The firmware-compat echo key is still returned.
    assert [x['event_id'] for x in result] == [p['start_id'], p['finish_id']]
    assert sorted(r['good_qty'] for r in _sessions(db, p['g']['employee_id'])) == [3, 5]


def test_colliding_telemetry_is_recorded_for_each_identity(api, db, pair):
    p = pair
    event_id = f'{p["start_id"]}-TELEMETRY'
    for kiosk in (p['a'], p['b']):
        telemetry = _event(event_id, 20, 'ERROR', '', '', '', message=f'from {kiosk}')
        assert _post(api, kiosk, p['station'], [telemetry])[0]['status'] == 'accepted'
    kiosks = _kiosk_ids(db, p['a'], p['b'])
    with db.cursor() as cur:
        cur.execute('SELECT device_uuid,event_uuid,message FROM kiosk_events WHERE device_uuid=ANY(%s) ORDER BY id', (kiosks,))
        rows = cur.fetchall()
    assert len(rows) == 2
    assert len({r['device_uuid'] for r in rows}) == 2
    assert rows[0]['event_uuid'] == event_id and rows[1]['event_uuid'].endswith(event_id)


def test_concurrent_colliding_telemetry_never_swallows_either_identity(api, db, pair):
    import concurrent.futures
    import requests
    p = pair
    event_id = f'{p["start_id"]}-RACE'

    def send(kiosk):
        telemetry = _event(event_id, 30, 'ERROR', '', '', '', message=f'race {kiosk}')
        return requests.post(f'{BASE_URL}/api/kiosk/offline-sync', json={
            'device_id': kiosk, 'station_code': p['station'], 'events': [telemetry]}, timeout=30).json()['results'][0]['status']

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(send, [p['a'], p['b']])) == ['accepted', 'accepted']
    kiosks = _kiosk_ids(db, p['a'], p['b'])
    with db.cursor() as cur:
        cur.execute('SELECT device_uuid FROM kiosk_events WHERE device_uuid=ANY(%s) AND event_uuid LIKE %s',
                    (kiosks, f'%{event_id}'))
        assert len({r['device_uuid'] for r in cur.fetchall()}) == 2


def test_raw_key_holding_another_action_falls_back_to_scoped_key(api, db, pair):
    """Another kiosk's FINISH already owns the raw key that this kiosk's START
    uses: the START must get its own session, not a permanent ConflictError."""
    p = pair
    with db.cursor() as cur:
        cur.execute("""INSERT INTO kiosk_idempotency(request_id,action,response_json)
                       VALUES(%s,'FINISH','{"ok": true, "session": {"id": -1}}'::jsonb)""", (p['start_id'],))
    try:
        result = _post(api, p['b'], p['station'], [_cycle(p, p['b'], good=5)[0]])[0]
        assert result['status'] == 'accepted', result
        rows = _sessions(db, p['g']['employee_id'])
        assert len(rows) == 1 and rows[0]['start_request_id'].startswith('kiosk:')
    finally:
        with db.cursor() as cur:
            cur.execute("DELETE FROM kiosk_idempotency WHERE request_id=%s AND action='FINISH'", (p['start_id'],))
