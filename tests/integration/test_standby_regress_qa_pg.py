"""Independent QA regression tests for the PR #83 fixes requested after QA
findings F1/F2/L06/L07: staging-first (no auto apply), server-side separation
of duties, batch approval bound to a manifest, idempotent decisions, RETRY /
conflict resolution, DRAINING -> FROZEN with a frozen high-water mark.
Real laptop node <-> real Main standby API, synthetic DEV data only.

NOT xfail. Evidence of detection: on the pre-fix 446b2c9 nine of these failed
(CI run 47137200605). They are bound to contracts v1.1 (49b7232):
GET /admin/preview + POST /admin/decisions, node drain()/freeze().
If the batch-decision routes disappear, `require_decision_routes` FAILS
(NOT_IMPLEMENTED) -- it never skips.
"""
import re
import threading
import uuid

import pytest

try:
    from standby_qa_support import (API, BASE_URL, PIN, ROOT, StandbyError, _activate, _ev, _sessions,  # noqa: F401
                                    _supports_second_path, admin, approve_all, approver, decide, drain_freeze,
                                    main_rows, node, preview)
except ImportError as exc:
    pytest.skip(str(exc), allow_module_level=True)

pytestmark = pytest.mark.postgres


def require_decision_routes():
    src = (ROOT / 'app' / 'mesflow' / 'web' / 'standby.py').read_text()
    routes = set(re.findall(r"@bp\.(?:get|post)\('([^']+)'\)", src))
    missing = {'/admin/preview', '/admin/decisions'} - routes
    if missing:
        pytest.fail(f'NOT_IMPLEMENTED: batch decision routes missing {sorted(missing)} '
                    '(required: staged emergency events approved as a batch bound to a manifest)')


def _handbacks(db, node_id):
    with db.cursor() as cur:
        cur.execute('SELECT id::text, state, max_seq, decided_by FROM standby_handbacks WHERE node_id=%s ORDER BY requested_at',
                    (node_id,))
        return cur.fetchall()


def _emergency(n):
    assert n['svc'].refresh_snapshot()['accepted'] is True
    n['proxy'].main_down = True
    act = _activate(n)
    assert (act['ownership'], act['mode']) == ('VERIFIED', 'CONFIRMED'), act
    return act


def _start_finish(n, good=3):
    svc = n['svc']
    a = svc.record_event(_ev(n, 'START'))
    f = svc.record_event(_ev(n, 'FINISH', local_session_key=a['session_key'], good_qty=good, defect_qty=0, rework_qty=0))
    assert a['status'] == f['status'] == 'CONFIRMED_LOCAL', (a, f)
    return a, f


# --- R1: staging first, no auto apply ---------------------------------------------------------

def test_r1_confirmed_emergency_events_are_staged_not_auto_applied(node, db):
    n = node
    _emergency(n)
    a, f = _start_finish(n)
    n['svc'].upload_all()
    rows = main_rows(db, n['id'])
    assert set(rows) == {a['event_id'], f['event_id']}, rows          # Main received both
    assert _sessions(db, n['employee_id']) == [], f'auto-applied without approval: {rows}'
    assert not any(r['state'] == 'APPLIED' for r in rows.values()), rows


# --- R2: server-side separation of duties -----------------------------------------------------

def test_r2a_activator_cannot_approve_own_handback(node, db, admin, approver):
    """F1. No events at all, so the ONLY valid reason to refuse the activator is
    separation of duties; a different admin must then succeed."""
    n = node
    _emergency(n)                                                   # activated by 'admin'
    drain_freeze(n)
    hb = n['svc'].request_handback(n['station'], 'admin')
    r = admin.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA self approve'}, timeout=15)
    assert r.status_code in (403, 409), f'activator approved own handback: {r.status_code} {r.text[:200]}'
    assert [h['state'] for h in _handbacks(db, n['id'])] == ['PENDING']
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA four-eyes'}, timeout=15)
    assert r.status_code == 200, r.text


def test_r2b_activator_cannot_resolve_own_event(node, db, admin, approver):
    """F1 on resolve: a provisional (partition-override) event activated by 'admin'."""
    n, svc = node, node['svc']
    assert svc.refresh_snapshot()['accepted'] is True
    assert _activate(n, override=True)['mode'] == 'PROVISIONAL_ONLY'
    a = svc.record_event(_ev(n, 'START'))
    svc.upload_all()
    r = admin.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA self resolve'}, timeout=15)
    assert r.status_code in (403, 409), f'activator resolved own event: {r.status_code} {r.text[:200]}'
    assert main_rows(db, n['id'])[a['event_id']]['state'] != 'DISCARDED'
    r = approver.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA four-eyes'}, timeout=15)
    assert r.status_code == 200, r.text
    assert main_rows(db, n['id'])[a['event_id']]['state'] == 'DISCARDED'


def test_r2c_activator_cannot_approve_own_batch(node, db, admin, approver):
    require_decision_routes()
    n = node
    _emergency(n)
    a, f = _start_finish(n)
    n['svc'].upload_all()
    ids = [a['event_id'], f['event_id']]
    m = preview(approver, n, ids)['manifest_sha256']
    r = decide(admin, n, ids, m)
    assert r.status_code == 403, f'activator approved own batch: {r.status_code} {r.text[:200]}'
    assert _sessions(db, n['employee_id']) == []
    assert decide(approver, n, ids, m).status_code == 200
    assert len(_sessions(db, n['employee_id'])) == 1


# --- R3/R4: batch approval manifest and idempotency -------------------------------------------

def test_r3_batch_approval_is_bound_to_its_manifest(node, db, approver):
    """An approval covers exactly what the approver previewed: extra events or another
    action under the same manifest are refused and nothing is applied."""
    require_decision_routes()
    n = node
    _emergency(n)
    a, f = _start_finish(n)
    g = n['svc'].record_event(_ev(n, 'START'))
    n['svc'].upload_all()
    ids = [a['event_id'], f['event_id']]
    m = preview(approver, n, ids)['manifest_sha256']
    r = decide(approver, n, ids + [g['event_id']], m)
    assert r.status_code == 409, f'manifest did not bind the event set: {r.status_code} {r.text[:200]}'
    r = decide(approver, n, ids, m, action='discard', note='QA wrong action')
    assert r.status_code == 409, f'manifest did not bind the action: {r.status_code} {r.text[:200]}'
    assert _sessions(db, n['employee_id']) == []
    assert decide(approver, n, ids, m).status_code == 200
    rows = main_rows(db, n['id'])
    assert rows[a['event_id']]['state'] == rows[f['event_id']]['state'] == 'APPLIED'
    assert rows[g['event_id']]['state'] != 'APPLIED', 'an event outside the manifest was applied'


def test_r4_batch_approval_is_idempotent_under_lost_ack(node, db, approver):
    require_decision_routes()
    n = node
    _emergency(n)
    a, f = _start_finish(n, good=4)
    n['svc'].upload_all()
    ids = [a['event_id'], f['event_id']]
    m = preview(approver, n, ids)['manifest_sha256']
    did = str(uuid.uuid4())
    first = decide(approver, n, ids, m, decision_id=did)
    again = decide(approver, n, ids, m, decision_id=did)           # response of `first` "lost"
    assert first.status_code == 200 and again.status_code == 200, (first.text, again.text)
    assert again.json().get('duplicate') is True, again.text
    rows = _sessions(db, n['employee_id'])
    assert len(rows) == 1 and rows[0]['good_qty'] == 4, rows
    reused = decide(approver, n, ids, m, decision_id=did, note='QA different body')
    assert reused.status_code == 409, f'decision_id reused with another body: {reused.status_code}'


# --- R5: the lost-ACK conflict must be resolvable (F2) ----------------------------------------

def test_r5_overlap_conflict_is_resolvable_and_unblocks_handback(node, db, api, approver):
    """F2. Web START committed on Main, response lost; the operator re-enters the same
    work in Emergency. It must never double, must be reviewable, and once decided the
    handback must be approvable. Pre-fix: RETRY, resolve -> 409, station stuck."""
    n, svc = node, node['svc']
    assert svc.refresh_snapshot()['accepted'] is True
    web = api.post(f'{BASE_URL}/api/kiosk-web/start', json={
        'request_id': f'QA-F2-{uuid.uuid4()}', 'employee_id': n['employee_id'],
        'operation_id': n['operation_id'], 'device_uuid': 'QA-WEB-F2'}, timeout=15)
    assert web.status_code == 201, web.text
    n['proxy'].main_down = True
    _activate(n)
    a = svc.record_event(_ev(n, 'START'))
    svc.upload_all()
    row = main_rows(db, n['id'])[a['event_id']]
    assert row['state'] != 'APPLIED' and row['review_reasons'], f'conflict not flagged for review: {row}'
    # Even if someone tries to apply it, Main must not create a second session.
    approver.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'apply', 'note': 'QA try apply'}, timeout=15)
    assert len(_sessions(db, n['employee_id'])) == 1, 'duplicate session'
    if main_rows(db, n['id'])[a['event_id']]['state'] != 'DISCARDED':
        r = approver.post(f"{API}/admin/events/{a['event_id']}/resolve",
                          json={'action': 'discard', 'note': 'QA duplicate of web START'}, timeout=15)
        assert r.status_code == 200, f'conflict not resolvable: {r.status_code} {r.text[:200]} {main_rows(db, n["id"])}'
    drain_freeze(n)
    svc.upload_all()
    hb = svc.request_handback(n['station'], 'admin')
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA'}, timeout=15)
    assert r.status_code == 200, r.text
    assert len(_sessions(db, n['employee_id'])) == 1


# --- R6/R7/R8: DRAINING, frozen high-water mark, lost ACK, no auto failback (L06) -------------

def test_r6_drain_freezes_high_water_mark_under_concurrent_writes(node, db):
    """L06. drain() under concurrent STARTs: no START requested after drain() returned may
    be accepted; FINISH of the open session freezes the station; the high-water mark is
    the last journal row and is what Main receives with the handback."""
    n, svc = node, node['svc']
    _emergency(n)
    a = svc.record_event(_ev(n, 'START'))
    drained = threading.Event()
    go = threading.Event()
    late_accepted, errors = [], []

    def writer():
        go.wait()
        for _ in range(15):
            after = drained.is_set()
            try:
                r = svc.record_event(_ev(n, 'START'))
                if after:                              # even a rule-REJECTED START must not be journalled now
                    late_accepted.append(r)
            except StandbyError as exc:
                errors.append(exc.code)

    threads = [threading.Thread(target=writer) for _ in range(4)]
    for t in threads:
        t.start()
    go.set()
    svc.drain(station_code=n['station'], username='admin', pin=PIN, reason='QA drain under load')
    drained.set()
    for t in threads:
        t.join(30)
    assert not late_accepted, f'START accepted after drain: {late_accepted}'
    assert set(errors) <= {'DRAINING_NO_NEW_START'}, errors
    assert svc.mode(n['station']) == 'DRAINING', svc.mode(n['station'])
    with pytest.raises(StandbyError) as exc:
        svc.record_event(_ev(n, 'START'))
    assert exc.value.code == 'DRAINING_NO_NEW_START'
    f = svc.record_event(_ev(n, 'FINISH', local_session_key=a['session_key'], good_qty=1, defect_qty=0, rework_qty=0))
    assert f['committed']
    assert svc.mode(n['station']) == 'FROZEN', 'closing the last open session must freeze the station'
    act = svc.journal.open_activation(n['station'])
    top = svc.journal.q('SELECT max(seq) m FROM events')[0]['m']
    assert int(act['hwm_seq']) == int(top) == int(f['seq']), (dict(act), top, f)
    with pytest.raises(StandbyError):
        svc.record_event(_ev(n, 'FINISH', local_session_key=a['session_key'], good_qty=1, defect_qty=0, rework_qty=0)
                         | {'event_id': str(uuid.uuid4())})
    svc.upload_all()
    svc.request_handback(n['station'], 'admin')
    assert int(_handbacks(db, n['id'])[0]['max_seq']) == int(act['hwm_seq'])


def test_r7_handback_request_with_lost_ack_is_idempotent(node, db):
    """Handback request committed on Main but the response was lost: writes stay frozen,
    and retrying returns the same handback (same id, same high-water mark)."""
    n, svc = node, node['svc']
    _emergency(n)
    _start_finish(n)
    drain_freeze(n)
    svc.upload_all()
    hwm = int(svc.journal.open_activation(n['station'])['hwm_seq'])
    n['proxy'].main_down = False
    n['proxy'].drop['/api/standby/v1/handback'] = 1
    with pytest.raises(Exception):
        svc.request_handback(n['station'], 'admin')
    rows = _handbacks(db, n['id'])
    assert [r['state'] for r in rows] == ['PENDING'], rows                # Main did commit it
    with pytest.raises(StandbyError):                                   # writes stay frozen meanwhile
        svc.record_event(_ev(n, 'START'))
    hb = svc.request_handback(n['station'], 'admin')
    rows = _handbacks(db, n['id'])
    assert len(rows) == 1 and hb['handback_id'] == rows[0]['id'] and int(rows[0]['max_seq']) == hwm, (hb, rows)


def test_r8_no_auto_failback_until_approved_receipt(node, db, approver):
    n, svc = node, node['svc']
    _emergency(n)
    _start_finish(n)
    svc.upload_all()
    n['proxy'].main_down = False                                        # Main is back
    approve_all(approver, n)
    assert svc.mode(n['station']) == 'EMERGENCY', 'failback without an operator action'
    drain_freeze(n)
    hb = svc.request_handback(n['station'], 'admin')
    assert svc.poll_handback(n['station'])['state'] != 'APPROVED'
    assert svc.mode(n['station']) != 'NORMAL', 'failback without an approved receipt'
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA'}, timeout=15)
    assert r.status_code == 200, r.text
    assert svc.poll_handback(n['station'])['state'] == 'APPROVED' and svc.mode(n['station']) == 'NORMAL'


# --- R9/R10: F5 second-path activation (contracts v1.2, 5a092f2) ------------------------------
# Before v1.2 (49b7232) a single supervisor+PIN activated CONFIRMED on the node's own probe alone:
# r9 fails there (activation succeeds) and r10 fails there (events are clean, no review reason).

def test_r9_activation_without_second_path_fails_closed_on_node(node):
    n, svc = node, node['svc']
    assert svc.refresh_snapshot()['accepted'] is True
    n['proxy'].main_down = True
    assert getattr(svc.cfg, 'require_second_path', None) is True, 'F5: second-path check must default ON'
    with pytest.raises(StandbyError) as exc:
        _activate(n, second_path=None)
    assert exc.value.code == 'SECOND_PATH_UNVERIFIED', exc.value.code
    with pytest.raises(StandbyError) as exc:                      # unknown path value is not accepted either
        svc.activate(station_code=n['station'], username='admin', pin=PIN, reason='QA: bogus second path',
                     second_path='TRUST_ME', second_path_note='nope')
    assert exc.value.code == 'SECOND_PATH_UNVERIFIED'
    with pytest.raises(StandbyError):                             # nothing was activated: no write accepted
        svc.record_event(_ev(n, 'START'))
    act = _activate(n)                                            # with a recorded second path it works
    assert (act['ownership'], act['mode']) == ('VERIFIED', 'CONFIRMED'), act


def test_r10_activation_without_second_path_record_is_flagged_on_main(node, db, admin, approver):
    """Defence in depth: a node with the check configured off (or an older node) still
    activates, but Main must flag every event SECOND_PATH_UNVERIFIED -- never clean."""
    require_decision_routes()
    n, svc = node, node['svc']
    assert _supports_second_path(svc), 'node has no second-path support (pre-v1.2)'
    svc.cfg.require_second_path = False
    assert svc.refresh_snapshot()['accepted'] is True
    n['proxy'].main_down = True
    _activate(n, second_path=None)
    a, f = _start_finish(n)
    svc.upload_all()
    n['proxy'].main_down = False
    ids = [a['event_id'], f['event_id']]
    p = preview(approver, n, ids)
    assert not set(ids) & set(p['clean']), p
    assert set(ids) <= set(p['needs_review']), p
    for e in p['events']:
        assert 'SECOND_PATH_UNVERIFIED' in (e.get('review') or []), e
    assert _sessions(db, n['employee_id']) == []                  # still nothing official
    r = decide(admin, n, ids, p['manifest_sha256'])               # activator: four-eyes still applies
    assert r.status_code == 403, r.text
    r = decide(approver, n, ids, p['manifest_sha256'], note='QA: second path confirmed by phone after the fact')
    assert r.status_code == 200, r.text
    assert len(_sessions(db, n['employee_id'])) == 1


# --- R11: two real identities on the flag-ON API (I5) ------------------------------------------

def test_r11_flag_on_api_refuses_test_auto_login():
    """Four-eyes is only meaningful if nobody can become admin without credentials."""
    import requests
    base = API.rsplit('/api/standby/v1', 1)[0]
    r = requests.post(f'{base}/api/auth/test-auto-login', json={}, timeout=10)
    assert r.status_code == 403, f'flag-ON API hands out sessions via test-auto-login: {r.status_code} {r.text[:200]}'
    s = requests.Session()
    assert s.get(f'{API}/admin/preview', params={'node_id': 'x', 'station_code': 'x', 'action': 'apply'},
                 timeout=10).status_code in (401, 403)
