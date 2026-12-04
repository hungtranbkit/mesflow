"""Laptop-side scenarios L01..L10 (PR #81 §3-§6). Adapter-agnostic.

Each scenario takes a LocalCtx and raises AssertionError on a defect.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .adapters import Refused
from .faults import crash_after_acks, disk_full_child

UTC = timezone.utc
CHECKLIST_OK = {'main_health_failed_3min': True, 'second_path_confirmed': True, 'reason_recorded': True}


class Clock:
    def __init__(self, now: datetime | None = None):
        self.now = now or datetime.now(UTC).replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += timedelta(**kw)


@dataclass
class LocalCtx:
    tmp: Path
    new_store: Callable[..., object]            # new_store(path=str, clock=Clock) -> LocalStore
    make_snapshot: Callable[..., dict]          # make_snapshot(version, generated_at, employees, operations, revoked=())
    child_spec: str | None = None               # "module:factory" reopenable with path=... (real clock)
    n: int = field(default=0)

    def path(self) -> str:
        self.n += 1
        return str(self.tmp / f'standby-{self.n}.sqlite3')


def people(n: int, prefix: str = 'E'):
    return [{'id': 1000 + i, 'qr': f'WF|EMP|QA-{prefix}{i}'} for i in range(n)]


def ops(n: int, hold: set[int] = frozenset()):
    return [{'id': 5000 + i, 'qr': f'WF|OP|QA-OP{i}', 'qc_hold': i in hold} for i in range(n)]


def _expect_refused(fn, *codes):
    try:
        fn()
    except Refused as exc:
        assert exc.code in codes, f'refused with {exc.code}, expected one of {codes}'
        return exc.code
    raise AssertionError(f'expected refusal {codes}, but the call was ACCEPTED')


def _ready(ctx: LocalCtx, clock: Clock, emps=None, operations=None, revoked=(), path=None, enable=True):
    emps, operations = emps or people(3), operations or ops(2)
    s = ctx.new_store(path=path or ctx.path(), clock=clock)
    assert s.load_snapshot(ctx.make_snapshot(1, clock(), emps, operations, revoked))['accepted']
    if enable:
        s.enable_emergency('sup-a', 'supervisor', CHECKLIST_OK, 'MAIN_DOWN')
    return s, emps, operations


def L01_no_writes_in_standby(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock, enable=False)
    assert s.state() == 'STANDBY'
    _expect_refused(lambda: s.start(e[0]['qr'], o[0]['qr']), 'EMERGENCY_OFF', 'STANDBY_NOT_ACTIVE')
    assert s.export_events() == [], 'standby wrote an event'
    calls = []

    def fetch(method, op):
        calls.append(method)
        return ctx.make_snapshot(2, clock(), e, o)
    assert s.refresh(fetch)['accepted']
    assert calls and set(calls) == {'GET'}, f'refresh issued non-GET calls: {calls}'
    assert s.export_events() == []


def L02_signed_snapshot_fail_closed(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock, enable=False)
    tampered = ctx.make_snapshot(2, clock(), e, o)
    tampered['operations'][0]['qc_hold'] = not tampered['operations'][0]['qc_hold']
    r = s.load_snapshot(tampered)
    assert not r['accepted'], 'tampered snapshot accepted'
    assert s.snapshot_status()['version'] == 1, 'tampered snapshot replaced the good one'
    assert not s.load_snapshot(ctx.make_snapshot(1, clock(), e, o))['accepted'], 'version rollback accepted'
    assert s.load_snapshot(ctx.make_snapshot(2, clock(), e, o))['accepted']
    assert s.snapshot_status()['version'] == 2


def L03_stale_thresholds_dev_defaults(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock)
    clock.advance(minutes=30)
    assert s.snapshot_status()['status'] == 'FRESH'
    clock.advance(minutes=90)  # 2 h
    assert s.snapshot_status()['status'] == 'STALE'
    ack = s.start(e[0]['qr'], o[0]['qr'])
    assert 'SNAPSHOT_STALE' in ack['flags'], f'stale START not flagged: {ack}'
    clock.advance(hours=11)  # 13 h
    assert s.snapshot_status()['status'] == 'EXPIRED'
    _expect_refused(lambda: s.start(e[1]['qr'], o[0]['qr']), 'SNAPSHOT_EXPIRED')
    s.finish(ack['client_event_id'], good=5)  # closing open work stays possible


def L04_revoke_and_qc_fail_closed(ctx):
    clock = Clock()
    e = people(3)
    s, e, o = _ready(ctx, clock, emps=e, operations=ops(2, hold={1}), revoked=[e[2]['qr']])
    _expect_refused(lambda: s.start(e[2]['qr'], o[0]['qr']), 'EMPLOYEE_REVOKED')
    _expect_refused(lambda: s.start(e[0]['qr'], o[1]['qr']), 'QC_HOLD', 'QC_RELEASE_REQUIRED')
    _expect_refused(lambda: s.start('WF|EMP|NOT-IN-CACHE', o[0]['qr']), 'EMPLOYEE_UNKNOWN')
    ack = s.start(e[0]['qr'], o[0]['qr'])
    assert ack['status'] == 'LOCAL_CAPTURED', 'emergency event must be provisional (local only)'
    assert 'OWNERSHIP_UNVERIFIED' in ack['flags'] or 'PERMISSION_UNVERIFIED' in ack['flags'], \
        f'provisional flags missing: {ack["flags"]}'
    assert len(s.export_events()) == 1, 'refused scans must not be written'


def L05_manual_emergency_only(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock, enable=False)
    for _ in range(10):
        s.observe_main_health(False)
        clock.advance(minutes=1)
    assert s.state() == 'STANDBY', 'emergency enabled automatically on health failures'
    _expect_refused(lambda: s.enable_emergency('op-1', 'operator', CHECKLIST_OK, 'MAIN_DOWN'), 'ROLE_NOT_ALLOWED', 'ACTIVATOR_NOT_AUTHORISED')
    _expect_refused(lambda: s.enable_emergency('sup-a', 'supervisor', dict(CHECKLIST_OK, second_path_confirmed=False),
                                               'MAIN_DOWN'), 'CHECKLIST_INCOMPLETE', 'MAIN_REACHABLE',
                    'SECOND_PATH_UNVERIFIED')   # contracts v1.2 (F5): node refuses without a second-path record
    _expect_refused(lambda: s.enable_emergency('sup-a', 'supervisor', dict(CHECKLIST_OK, main_health_failed_3min=False),
                                               'MAIN_DOWN'), 'CHECKLIST_INCOMPLETE', 'MAIN_REACHABLE')
    assert s.state() == 'STANDBY'
    win = s.enable_emergency('sup-a', 'supervisor', CHECKLIST_OK, 'MAIN_DOWN')
    assert s.state() == 'EMERGENCY'
    assert win['activated_by'] == 'sup-a' and win['local_epoch'] >= 1 and win['window_id']


def L06_no_auto_failback(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock)
    ack = s.start(e[0]['qr'], o[0]['qr'])
    for _ in range(5):
        s.observe_main_health(True)
    assert s.state() == 'EMERGENCY', 'auto failback when Main turned healthy'
    s.drain('sup-a', 'supervisor')
    assert s.state() == 'DRAINING'
    _expect_refused(lambda: s.start(e[1]['qr'], o[0]['qr']), 'DRAINING_NO_NEW_START', 'EMERGENCY_OFF', 'STANDBY_NOT_ACTIVE')
    s.finish(ack['client_event_id'], good=3)
    assert s.state() == 'CLOSED'
    wid = s.window()['window_id']
    _expect_refused(lambda: s.mark_handed_back(wid, {'status': 'PENDING'}), 'HANDBACK_NOT_CONFIRMED')
    assert s.state() == 'CLOSED'
    s.mark_handed_back(wid, {'status': 'HANDED_BACK', 'window_id': wid})
    assert s.state() == 'STANDBY'


def L07_unknown_prior_outcome_flag(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock, emps=people(3))
    a1 = s.start(e[0]['qr'], o[0]['qr'])
    assert 'UNKNOWN_PRIOR_OUTCOME' in a1['flags'], 'START right after activation must be flagged'
    clock.advance(minutes=20)
    a2 = s.start(e[1]['qr'], o[0]['qr'])
    assert 'UNKNOWN_PRIOR_OUTCOME' not in a2['flags']
    a3 = s.start(e[2]['qr'], o[0]['qr'], prior_unknown=True)
    assert 'UNKNOWN_PRIOR_OUTCOME' in a3['flags'], 'operator-declared uncertainty lost'


def _seqs_ok(events):
    seqs = [ev['local_seq'] for ev in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs), f'local_seq not unique/monotonic: {seqs}'


def L08_durable_restart_kill9(ctx):
    if not ctx.child_spec:
        raise AssertionError('child_spec required for crash test')
    clock = Clock()
    path = ctx.path()
    e = people(12)
    s, e, o = _ready(ctx, clock, emps=e, path=path)
    s.close()
    acked = crash_after_acks(ctx.child_spec, path, [[x['qr'], o[0]['qr']] for x in e[:10]], kill_after=5)
    s2 = ctx.new_store(path=path, clock=Clock())
    got = {ev['client_event_id'] for ev in s2.export_events()}
    lost = [a for a in acked if a not in got]
    assert not lost, f'ACKed events lost after kill -9: {lost}'
    _seqs_ok(s2.export_events())
    before = max(ev['local_seq'] for ev in s2.export_events())
    ack = s2.start(e[11]['qr'], o[0]['qr'])
    assert ack['local_seq'] > before, 'local_seq reused after restart'
    db_file = getattr(s2, 'sqlite_path', path)
    s2.close()
    with sqlite3.connect(db_file) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def L09_disk_full_no_false_ack(ctx):
    if not ctx.child_spec:
        raise AssertionError('child_spec required for disk-full test')
    clock = Clock()
    path = ctx.path()
    e = people(60)
    s, e, o = _ready(ctx, clock, emps=e, path=path)
    s.close()
    r = disk_full_child(ctx.child_spec, path, [[x['qr'], o[0]['qr']] for x in e[:59]])
    s2 = ctx.new_store(path=path, clock=Clock())
    got = {ev['client_event_id'] for ev in s2.export_events()}
    missing = [a for a in r['acked'] if a not in got]
    assert not missing, f'ACK returned but event not durable on disk-full: {missing}'
    assert r['errors'], 'file-size limit never hit; test inconclusive'
    assert len(got) == len(r['acked']), 'un-ACKed events persisted (ACK/commit mismatch)'
    s2.start(e[59]['qr'], o[0]['qr'])  # space back -> capture resumes
    s2.close()


def L10_original_timestamp_captured(ctx):
    clock = Clock()
    s, e, o = _ready(ctx, clock)
    t_capture = clock()
    ack = s.start(e[0]['qr'], o[0]['qr'])
    clock.advance(hours=3)
    ev = next(x for x in s.export_events() if x['client_event_id'] == ack['client_event_id'])
    assert datetime.fromisoformat(ev['device_utc']) == t_capture, 'event time is not the capture time'


ALL = [L01_no_writes_in_standby, L02_signed_snapshot_fail_closed, L03_stale_thresholds_dev_defaults,
       L04_revoke_and_qc_fail_closed, L05_manual_emergency_only, L06_no_auto_failback,
       L07_unknown_prior_outcome_flag, L08_durable_restart_kill9, L09_disk_full_no_false_ack,
       L10_original_timestamp_captured]
