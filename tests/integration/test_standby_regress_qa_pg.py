"""Independent QA regression tests for the PR #83 fixes requested after QA
findings F1/F2/L06/L07 (staging-first, no auto apply, separation of duties,
batch approval manifest, RETRY resolution, DRAINING with a frozen high-water
mark). Real laptop node <-> real Main standby API, synthetic DEV data only.

These tests encode the REQUIRED behaviour. On the pre-fix implementation
(PR #83 @ 446b2c9) they are expected to FAIL, and they are NOT marked xfail:
a red result there is the evidence that they detect the defect.

Routes for the new batch approval are not agreed yet; `Staging` below finds
them in app/mesflow/web/standby.py instead of hard-coding them. Until a fix
exists, it fails with NOT_IMPLEMENTED (a real failure, not a skip).
"""
import re
import threading
import uuid

import pytest

try:
    from standby_qa_support import (API, BASE_URL, ROOT, StandbyError, _activate, _ev, _sessions,  # noqa: F401
                                    admin, approver, node)
except ImportError as exc:
    pytest.skip(str(exc), allow_module_level=True)

pytestmark = pytest.mark.postgres


class Staging:
    """Binds 'approve the staged emergency events of a node as one batch' to whatever
    route the implementation exposes. Pre-fix there is none: NOT_IMPLEMENTED."""

    ROUTE_RX = re.compile(r"@bp\.(get|post)\('([^']+)'\)")

    def __init__(self):
        src = (ROOT / 'app' / 'mesflow' / 'web' / 'standby.py').read_text()
        self.routes = [(m, r) for m, r in self.ROUTE_RX.findall(src)
                       if re.search(r'batch|manifest|approval|staged', r) and not r.startswith('/admin/handbacks')]

    def require(self):
        if not self.routes:
            pytest.fail('NOT_IMPLEMENTED: no batch-approval/manifest route in app/mesflow/web/standby.py '
                        '(required: staged emergency events approved as a batch bound to a manifest)')
        pytest.fail(f'QA BINDING PENDING: batch-approval routes found {self.routes}; '
                    'bind manifest()/approve() in tests/integration/test_standby_regress_qa_pg.py to them')

    def manifest(self, session, node_id):
        self.require()

    def approve(self, session, node_id, manifest, request_id=None):
        self.require()

    def approve_all_if_supported(self, session, node_id):
        """For tests that are about something else: approve staged events when the
        implementation stages them; pre-fix (auto apply) there is nothing to approve."""
        if self.routes:
            return self.approve(session, node_id, self.manifest(session, node_id))
        return None


STAGING = Staging()


def _main_states(db, node_id):
    with db.cursor() as cur:
        cur.execute('SELECT event_id::text e, state, reason_code FROM standby_import_events WHERE node_id=%s ORDER BY seq',
                    (node_id,))
        return {r['e']: (r['state'], r['reason_code']) for r in cur.fetchall()}


def _handback_rows(db, node_id):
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
    """Fix requirement: every Emergency event is staged on Main; nothing reaches
    work_sessions until a person approves. Pre-fix: CONFIRMED_LOCAL with a live
    grant is APPLIED on import (auto apply)."""
    n = node
    _emergency(n)
    a, f = _start_finish(n)
    n['svc'].upload_all()
    states = _main_states(db, n['id'])
    assert set(states) == {a['event_id'], f['event_id']}, states        # Main received both
    assert _sessions(db, n['employee_id']) == [], f'auto-applied without approval: {states}'
    assert not any(s == 'APPLIED' for s, _ in states.values()), states


# --- R2: server-side separation of duties -----------------------------------------------------

def test_r2a_activator_cannot_approve_own_handback(node, db, admin, approver):
    """F1. A handback with no events at all, so the ONLY valid reason to refuse the
    activator is separation of duties; a different admin must then succeed."""
    n = node
    _emergency(n)                                                   # activated by 'admin'
    hb = n['svc'].request_handback(n['station'], 'admin')
    r = admin.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA self approve'}, timeout=15)
    assert r.status_code in (403, 409), f'activator approved own handback: {r.status_code} {r.text[:200]}'
    assert [h['state'] for h in _handback_rows(db, n['id'])] == ['PENDING']
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA four-eyes'}, timeout=15)
    assert r.status_code == 200, r.text


def test_r2b_activator_cannot_resolve_own_quarantined_event(node, db, admin, approver):
    """F1 on resolve: a provisional (partition-override) event activated by 'admin'."""
    n, svc = node, node['svc']
    assert svc.refresh_snapshot()['accepted'] is True
    assert _activate(n, override=True)['mode'] == 'PROVISIONAL_ONLY'
    a = svc.record_event(_ev(n, 'START'))
    svc.upload_all()
    r = admin.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA self resolve'}, timeout=15)
    assert r.status_code in (403, 409), f'activator resolved own event: {r.status_code} {r.text[:200]}'
    assert _main_states(db, n['id'])[a['event_id']][0] != 'DISCARDED'
    r = approver.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA four-eyes'}, timeout=15)
    assert r.status_code == 200, r.text


def test_r2c_activator_cannot_approve_own_batch(node, db, admin, approver):
    n = node
    _emergency(n)
    _start_finish(n)
    n['svc'].upload_all()
    m = STAGING.manifest(approver, n['id'])
    r = STAGING.approve(admin, n['id'], m)
    assert r.status_code in (403, 409), f'activator approved own batch: {r.status_code}'
    assert _sessions(db, n['employee_id']) == []
    assert STAGING.approve(approver, n['id'], m).status_code == 200


# --- R3/R4: batch approval manifest and idempotency -------------------------------------------

def test_r3_batch_approval_is_bound_to_its_manifest(node, db, approver):
    """An approval covers exactly the events the approver saw. An event staged after the
    manifest was read must make that approval fail, and nothing may be applied."""
    n = node
    _emergency(n)
    _start_finish(n)
    n['svc'].upload_all()
    m = STAGING.manifest(approver, n['id'])
    n['svc'].record_event(_ev(n, 'START'))
    n['svc'].upload_all()
    r = STAGING.approve(approver, n['id'], m)
    assert r.status_code == 409, f'stale manifest accepted: {r.status_code}'
    assert _sessions(db, n['employee_id']) == []


def test_r4_batch_approval_is_idempotent_under_lost_ack(node, db, approver):
    n = node
    _emergency(n)
    _start_finish(n, good=4)
    n['svc'].upload_all()
    m = STAGING.manifest(approver, n['id'])
    rid = f'QA-APPROVE-{uuid.uuid4()}'
    first = STAGING.approve(approver, n['id'], m, request_id=rid)
    again = STAGING.approve(approver, n['id'], m, request_id=rid)     # response of `first` "lost"
    assert first.status_code == 200 and again.status_code == 200, (first.text, again.text)
    rows = _sessions(db, n['employee_id'])
    assert len(rows) == 1 and rows[0]['good_qty'] == 4, rows


# --- R5: RETRY must be resolvable (F2) ---------------------------------------------------------

def test_r5_overlap_conflict_is_resolvable_and_unblocks_handback(node, db, api, approver):
    """F2. Web START committed on Main, response lost; the operator re-enters the same
    work in Emergency. The conflict must be reviewable (resolve accepted) and, once
    resolved, the handback must be approvable. Pre-fix: RETRY, resolve -> 409, stuck."""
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
    STAGING.approve_all_if_supported(approver, n['id'])
    svc.upload_all()
    assert len(_sessions(db, n['employee_id'])) == 1, 'duplicate session'
    r = approver.post(f"{API}/admin/events/{a['event_id']}/resolve", json={'action': 'discard', 'note': 'QA duplicate of web START'}, timeout=15)
    assert r.status_code == 200, f'conflict not resolvable: {r.status_code} {r.text[:200]} state={_main_states(db, n["id"])}'
    hb = svc.request_handback(n['station'], 'admin')
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA'}, timeout=15)
    assert r.status_code == 200, r.text
    assert len(_sessions(db, n['employee_id'])) == 1


# --- R6/R7: DRAINING, frozen high-water mark, lost ACK, concurrency (L06) ---------------------

def test_r6_drain_freezes_high_water_mark_under_concurrent_writes(node, db):
    """L06. Requesting handback enters DRAINING: the high-water mark sent to Main is
    final, and no write committed concurrently may land above it or after it."""
    n, svc = node, node['svc']
    _emergency(n)
    _start_finish(n)
    acks, errors, go = [], [], threading.Event()

    def writer():
        go.wait()
        for _ in range(10):
            try:
                acks.append(svc.record_event(_ev(n, 'START')))
            except StandbyError as exc:
                errors.append(exc.code)

    threads = [threading.Thread(target=writer) for _ in range(4)]
    for t in threads:
        t.start()
    svc.upload_all()
    go.set()
    try:
        hb = svc.request_handback(n['station'], 'admin')
    except StandbyError as exc:                     # events captured meanwhile are not uploaded yet
        assert exc.code == 'RECONCILE_MISMATCH', exc.code
        svc.upload_all()
        hb = svc.request_handback(n['station'], 'admin')
    for t in threads:
        t.join(30)
    assert svc.mode(n['station']) == 'DRAINING', f"mode={svc.mode(n['station'])} (required: DRAINING)"
    hwm = int(_handback_rows(db, n['id'])[0]['max_seq'])
    local = svc.journal.q('SELECT max(seq) m, count(*) c FROM events')[0]
    assert int(local['m']) == hwm, f'local journal grew past the frozen high-water mark {hwm}: {local}'
    assert all(int(x['seq']) <= hwm for x in acks if x.get('committed')), (hwm, acks)
    with pytest.raises(StandbyError):
        svc.record_event(_ev(n, 'START'))
    assert hb['max_seq'] == hwm


def test_r7_handback_request_with_lost_ack_is_idempotent(node, db):
    """Drain request committed on Main but the response was lost: retrying must return
    the same handback (same id, same high-water mark), not fail or open a second one."""
    n, svc = node, node['svc']
    _emergency(n)
    _start_finish(n)
    svc.upload_all()
    n['proxy'].main_down = False
    n['proxy'].drop['/api/standby/v1/handback'] = 1
    with pytest.raises(Exception):
        svc.request_handback(n['station'], 'admin')
    rows = _handback_rows(db, n['id'])
    assert [r['state'] for r in rows] == ['PENDING'], rows                # Main did commit it
    with pytest.raises(StandbyError) as exc:                            # writes stay frozen meanwhile
        svc.record_event(_ev(n, 'START'))
    assert exc.value.code in ('STANDBY_NOT_ACTIVE', 'DRAINING'), exc.value.code
    hb = svc.request_handback(n['station'], 'admin')
    rows = _handback_rows(db, n['id'])
    assert len(rows) == 1 and hb['handback_id'] == rows[0]['id'] and hb['max_seq'] == rows[0]['max_seq'], (hb, rows)


def test_r8_no_auto_failback_until_approved_receipt(node, db, approver):
    n, svc = node, node['svc']
    _emergency(n)
    _start_finish(n)
    svc.upload_all()
    n['proxy'].main_down = False                                        # Main is back
    STAGING.approve_all_if_supported(approver, n['id'])
    assert svc.mode(n['station']) != 'NORMAL'
    hb = svc.request_handback(n['station'], 'admin')
    assert svc.poll_handback(n['station'])['state'] != 'APPROVED'
    assert svc.mode(n['station']) != 'NORMAL', 'failback without an approved receipt'
    r = approver.post(f"{API}/admin/handbacks/{hb['handback_id']}/approve", json={'note': 'QA'}, timeout=15)
    assert r.status_code == 200, r.text
    assert svc.poll_handback(n['station'])['state'] == 'APPROVED' and svc.mode(n['station']) == 'NORMAL'
