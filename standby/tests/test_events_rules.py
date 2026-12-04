import pytest
from conftest import ev, make_snapshot

from mesflow_standby.service import StandbyError


def test_confirmed_start_finish_and_lost_ack_resend(active):
    start = ev()
    r = active.record_event(start)
    assert r['status'] == 'CONFIRMED_LOCAL' and r['committed'] and r['employee_id'] == 1 and r['operation_id'] == 10
    again = active.record_event(dict(start))          # kiosk never saw the ACK: identical resend
    assert again['duplicate'] and again['seq'] == r['seq'] and again['status'] == r['status']
    assert active.journal.counts()['count'] == 1
    fin = ev('FINISH', local_session_key=r['session_key'], good_qty=5, defect_qty=1, rework_qty=0)
    f = active.record_event(fin)
    assert f['status'] == 'CONFIRMED_LOCAL' and f['session_key'] == r['session_key']
    assert active.open_sessions('ST1') == []


def test_same_event_id_different_body_is_a_conflict(active):
    body = ev()
    active.record_event(body)
    with pytest.raises(StandbyError) as e:
        active.record_event({**body, 'operation_qr': 'WF|OP|OP12'})
    assert e.value.code == 'IDEMPOTENCY_PAYLOAD_CONFLICT'


@pytest.mark.parametrize('body,reason', [
    (dict(op='WF|OP|OP11'), 'QC_HOLD'),
    (dict(op='WF|OP|OP12'), 'OP_NOT_STARTABLE:WAITING_INPUT'),
    (dict(emp='WF|EMP|NOPE'), 'EMPLOYEE_UNKNOWN'),
    (dict(op='WF|OPID|999'), 'OP_UNKNOWN'),
])
def test_safety_failures_are_refused_not_recorded_as_work(active, body, reason):
    r = active.record_event(ev(**body))
    assert r['status'] == 'REJECTED' and r['reasons'] == [reason]
    assert active.open_sessions('ST1') == []


def test_opid_label_and_bare_employee_number_resolve(active):
    r = active.record_event(ev(emp='e002', op='WF|OPID|10'))
    assert r['status'] == 'CONFIRMED_LOCAL' and r['employee_id'] == 2


def test_revoked_employee_refused(make_service):
    s = make_service()
    s.accept_snapshot(make_snapshot(revocations={'employee_ids': [1], 'activators': [], 'key_ids': []}))
    s.activate(station_code='ST1', username='totruong', pin='12345678', reason='Main sập', second_path='ADMIN_CONFIRMED', second_path_note='IT xác nhận')
    assert s.record_event(ev())['reasons'] == ['EMPLOYEE_REVOKED']


def test_double_start_same_person_refused(active):
    first = active.record_event(ev())
    r = active.record_event(ev(op='WF|OPID|10'))
    assert r['status'] == 'REJECTED' and r['reasons'] == ['ALREADY_OPEN'] and r['session_key'] == first['session_key']


def test_main_side_open_session_makes_start_provisional(active):
    r = active.record_event(ev(emp='WF|EMP|E004'))
    assert r['status'] == 'PROVISIONAL' and r['reasons'] == ['MAIN_SESSION_STATE_UNKNOWN', 'UNKNOWN_PRIOR_OUTCOME']


def test_finishing_a_main_session_is_provisional(active):
    r = active.record_event(ev('FINISH', local_session_key='MAIN:900', good_qty=3))
    assert r['status'] == 'PROVISIONAL' and 'MAIN_SESSION_STATE_UNKNOWN' in r['reasons']
    assert active.record_event(ev('FINISH', local_session_key='MAIN:1234'))['reasons'] == ['SESSION_UNKNOWN_OR_CLOSED']


def test_stale_snapshot_makes_start_provisional_expired_refuses_start(active, clock):
    clock.t += 13 * 3600                                  # past the 12 h soft limit
    r = active.record_event(ev())
    assert r['status'] == 'PROVISIONAL' and r['reasons'] == ['SNAPSHOT_STALE']
    clock.t += 60 * 3600                                  # past the 72 h hard limit
    assert active.record_event(ev(emp='WF|EMP|E002'))['reasons'] == ['SNAPSHOT_EXPIRED']
    fin = active.record_event(ev('FINISH', local_session_key=r['session_key'], good_qty=1))
    assert fin['status'] == 'PROVISIONAL' and set(fin['reasons']) == {'START_PROVISIONAL', 'SNAPSHOT_EXPIRED'}


def test_finish_quantity_validation_and_unknown_session(active):
    s = active.record_event(ev())
    assert active.record_event(ev('FINISH', local_session_key=s['session_key'], good_qty=-1))['reasons'] == ['QTY_INVALID']
    assert active.record_event(ev('FINISH', local_session_key='LS:nope'))['reasons'] == ['SESSION_UNKNOWN_OR_CLOSED']
    assert active.record_event(ev('FINISH'))['reasons'] == ['SESSION_KEY_REQUIRED']


def test_event_id_must_be_uuid_and_source_known(active):
    with pytest.raises(StandbyError) as e:
        active.record_event(ev(event_id='123'))
    assert e.value.code == 'EVENT_ID_UUID_REQUIRED'
    with pytest.raises(StandbyError) as e:
        active.record_event(ev(source='TELEPATHY'))
    assert e.value.code == 'SOURCE_INVALID'


def test_journal_keeps_no_raw_qr_only_hashes(active):
    active.record_event(ev())
    row = active.journal.q1('SELECT * FROM events')
    assert 'WF|' not in str(row)


def test_open_sessions_rebuilt_from_journal_after_restart(active, make_service):
    s = active.record_event(ev())
    active.record_event(ev(emp='WF|EMP|E002'))
    active.record_event(ev('FINISH', local_session_key=s['session_key'], good_qty=1))
    active.journal.db.execute('DELETE FROM open_sessions')          # derived table lost/corrupted
    active.journal.close()
    again = make_service()
    assert [x['employee_no'] for x in again.open_sessions('ST1')] == ['E002']
    assert again.record_event(ev(emp='WF|EMP|E002'))['reasons'] == ['ALREADY_OPEN']


# ------------------------------------------------------- UNKNOWN_PRIOR_OUTCOME (QA L07)
def test_unknown_prior_outcome_flag_window_and_operator_declared(active, clock):
    """#81 §6.2: a START in the first 15 min of the window, or one the operator
    marks "earlier result unknown", carries UNKNOWN_PRIOR_OUTCOME. Advisory:
    status stays CONFIRMED_LOCAL; Main checks for a duplicate before applying."""
    a1 = active.record_event(ev(emp='WF|EMP|E001'))
    assert a1['status'] == 'CONFIRMED_LOCAL' and 'UNKNOWN_PRIOR_OUTCOME' in a1['reasons']
    clock.t += 20 * 60
    a2 = active.record_event(ev(emp='WF|EMP|E002'))
    assert a2['status'] == 'CONFIRMED_LOCAL' and 'UNKNOWN_PRIOR_OUTCOME' not in a2['reasons']
    body = ev(emp='WF|EMP|E003', prior_unknown=True)
    a3 = active.record_event(body)
    assert a3['status'] == 'CONFIRMED_LOCAL' and a3['reasons'] == ['UNKNOWN_PRIOR_OUTCOME']
    assert active.record_event(dict(body))['duplicate'] is True
    with pytest.raises(StandbyError) as e:            # the flag is part of the payload identity
        active.record_event(dict(body, prior_unknown=False))
    assert e.value.code == 'IDEMPOTENCY_PAYLOAD_CONFLICT'
