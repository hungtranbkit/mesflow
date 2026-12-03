"""Main-side scenarios M01..M10 (PR #81 §5-§8). Adapter-agnostic.

Events are produced by a LocalStore (reference or real), so the canonical
event shape is whatever the laptop exports; a Main binding translates it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from .adapters import Refused
from .faults import LostAck, lose_ack
from .scenarios_local import CHECKLIST_OK, Clock, LocalCtx, _expect_refused, ops, people


@dataclass
class MainCtx:
    local: LocalCtx
    new_main: Callable[..., object]  # new_main(clock=Clock, flag_enabled=bool) -> MainClient


def _window(ctx, clock, emps=None, operations=None, station=None):
    emps, operations = emps or people(4), operations or ops(2)
    s = ctx.local.new_store(path=ctx.local.path(), clock=clock)
    assert s.load_snapshot(ctx.local.make_snapshot(1, clock(), emps, operations))['accepted']
    win = s.enable_emergency('sup-a', 'supervisor', CHECKLIST_OK, 'MAIN_DOWN')
    return s, win, emps, operations


def _import_all(m, s, win):
    evs = s.export_events()
    res = m.import_events(win['window_id'], evs)
    m.manifest(win['window_id'], min(e['local_seq'] for e in evs), max(e['local_seq'] for e in evs), len(evs))
    return evs, res


def _all_apply(m, win):
    rec = m.reconcile(win['window_id'])
    return m.apply(win['window_id'], 'mgr-b', {e['client_event_id']: 'apply' for e in rec['events']})


def M01_flag_off_default_legacy_unchanged(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock, flag_enabled=False)
    s, win, e, o = _window(ctx, clock)
    s.start(e[0]['qr'], o[0]['qr'])
    for call in (lambda: m.register_claim(win), lambda: m.import_events(win['window_id'], s.export_events()),
                 lambda: m.reconcile(win['window_id']), lambda: m.handback(win['window_id'], 'mgr-b')):
        _expect_refused(call, 'FEATURE_DISABLED')
    sess = m.direct_start(e[1]['id'], o[0]['id'], 'ST-OTHER', clock())
    assert sess and m.sessions(e[1]['id']), 'legacy direct START broken while standby flag OFF'
    assert m.sessions(e[0]['id']) == [], 'flag OFF still created sessions from emergency events'


def M02_idempotent_import_duplicate_hash_mismatch(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    a = s.start(e[0]['qr'], o[0]['qr'])
    s.finish(a['client_event_id'], good=7)
    evs = s.export_events()
    try:
        lose_ack(m.import_events)(win['window_id'], evs)
    except LostAck:
        pass
    again = m.import_events(win['window_id'], evs)
    assert [r['status'] for r in again] == ['duplicate', 'duplicate'], f'retry after lost ACK: {again}'
    forged = [dict(evs[1], quantities={'good': 999, 'defect': 0, 'rework': 0})]
    r = m.import_events(win['window_id'], forged)[0]
    assert r['status'] == 'rejected' and r['reason_code'] == 'IDEMPOTENCY_PAYLOAD_CONFLICT', r
    m.manifest(win['window_id'], 1, max(x['local_seq'] for x in evs), len(evs))
    _all_apply(m, win)
    sess = m.sessions(e[0]['id'])
    assert len(sess) == 1, f'double session: {sess}'
    assert sess[0].get('good', 7) == 7, 'hash-mismatched replay overwrote staged payload'


def M03_manifest_gap_blocks_apply(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    for i in range(3):
        s.start(e[i]['qr'], o[0]['qr'])
    evs = s.export_events()
    m.import_events(win['window_id'], [evs[0], evs[2]])
    man = m.manifest(win['window_id'], 1, 3, 3)
    assert man['missing_seq'] == [evs[1]['local_seq']], man
    _expect_refused(lambda: _all_apply(m, win), 'MANIFEST_INCOMPLETE')
    _expect_refused(lambda: m.handback(win['window_id'], 'mgr-b'), 'HANDBACK_PRECONDITION')
    assert all(not m.sessions(x['id']) for x in e[:3]), 'applied despite manifest gap'


def M04_partition_fence_and_overlap(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)                       # F2: claim recorded at activation
    clock.advance(minutes=20)
    m.direct_start(e[0]['id'], o[0]['id'], win['station_code'], clock())  # another device kept writing Main
    a = s.start(e[0]['qr'], o[0]['qr'])
    clock.advance(minutes=30)
    s.finish(a['client_event_id'], good=4)
    _import_all(m, s, win)
    rec = {x['client_event_id']: x for x in m.reconcile(win['window_id'])['events']}
    c = rec[a['client_event_id']]['conflicts']
    assert 'CONFLICT_FENCE' in c and 'CONFLICT_OVERLAP' in c, f'partition not detected: {c}'
    m.apply(win['window_id'], 'mgr-b', {a['client_event_id']: 'apply'})  # plain apply must not override a conflict
    assert len(m.sessions(e[0]['id'])) == 1, 'conflicting emergency START applied without explicit decision'

    # full partition: Main learns of the window only at import time
    clock2 = Clock(clock() + timedelta(hours=1))
    m2 = ctx.new_main(clock=clock2)
    s2, win2, e2, o2 = _window(ctx, clock2, emps=people(2, prefix='P'))
    m2.direct_start(e2[0]['id'], o2[0]['id'], 'ST-ESP', clock2())          # ESP journal synced later
    b = s2.start(e2[0]['qr'], o2[0]['qr'])
    clock2.advance(minutes=40)
    s2.finish(b['client_event_id'], good=1)
    m2.register_claim(win2)
    _import_all(m2, s2, win2)
    c2 = {x['client_event_id']: x for x in m2.reconcile(win2['window_id'])['events']}[b['client_event_id']]['conflicts']
    assert 'OWNERSHIP_UNVERIFIED' in c2 and 'CONFLICT_OVERLAP' in c2, f'unverified ownership not flagged: {c2}'


def M05_lost_ack_possible_duplicate_start(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    pre = clock()
    clock.advance(minutes=5)
    s, win, e, o = _window(ctx, clock)
    m.direct_start(e[0]['id'], o[0]['id'], win['station_code'], pre)   # web START committed, response timed out
    m.register_claim(win)
    a = s.start(e[0]['qr'], o[0]['qr'])                                 # operator re-entered in emergency
    assert 'UNKNOWN_PRIOR_OUTCOME' in a['flags']
    s.finish(a['client_event_id'], good=2)
    _import_all(m, s, win)
    c = {x['client_event_id']: x for x in m.reconcile(win['window_id'])['events']}[a['client_event_id']]['conflicts']
    assert 'POSSIBLE_DUPLICATE_START' in c, f'timeout treated as not committed: {c}'
    m.apply(win['window_id'], 'mgr-b', {ev['client_event_id']: 'void' for ev in s.export_events()})
    assert len(m.sessions(e[0]['id'])) == 1, 'duplicate START created'


def M06_single_claim_per_station(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s1, w1, *_ = _window(ctx, clock)
    s2, w2, *_ = _window(ctx, clock)
    assert m.register_claim(w1)['status'] == 'registered'
    assert m.register_claim(w1)['status'] == 'existing', 'claim registration not idempotent'
    _expect_refused(lambda: m.register_claim(w2), 'CLAIM_EXISTS')


def M07_qc_hold_rejected_on_apply(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    a = s.start(e[0]['qr'], o[0]['qr'])
    s.finish(a['client_event_id'], good=9)
    m.set_qc_hold(o[0]['id'])                                            # hold placed on Main after cache taken
    _import_all(m, s, win)
    rec = {x['client_event_id']: x for x in m.reconcile(win['window_id'])['events']}
    assert 'RULE_REJECT_PENDING' in rec[a['client_event_id']]['conflicts']
    res = m.apply(win['window_id'], 'mgr-b', {a['client_event_id']: 'apply_conflict'})
    assert res and res[0]['status'] == 'REJECTED_ON_APPLY', f'QC bypassed on apply: {res}'
    assert m.sessions(e[0]['id']) == [], 'session created on a QC-held operation'


def M08_original_timestamps(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    clock.advance(minutes=20)
    t_start = clock()
    a = s.start(e[0]['qr'], o[0]['qr'])
    clock.advance(minutes=45)
    t_end = clock()
    s.finish(a['client_event_id'], good=1)
    clock.advance(hours=4)                                               # import much later
    _import_all(m, s, win)
    _all_apply(m, win)
    sess = m.sessions(e[0]['id'])[0]
    assert sess['started_at'] == t_start and sess['ended_at'] == t_end, \
        f'original timestamps lost: {sess["started_at"]}..{sess["ended_at"]} vs {t_start}..{t_end}'


def M09_apply_idempotent_under_lost_ack(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    clock.advance(minutes=20)
    a = s.start(e[0]['qr'], o[0]['qr'])
    s.finish(a['client_event_id'], good=3)
    _import_all(m, s, win)
    m.reconcile(win['window_id'])
    dec = {ev['client_event_id']: 'apply' for ev in s.export_events()}
    try:
        lose_ack(m.apply)(win['window_id'], 'mgr-b', dec)
    except LostAck:
        pass
    r2 = m.apply(win['window_id'], 'mgr-b', dec)
    assert len(m.sessions(e[0]['id'])) == 1, 'apply retry created a second session'
    assert {x.get('server_session_id') for x in r2 if x['status'] == 'APPLIED'} == {m.sessions(e[0]['id'])[0]['id']}


def M10_approved_handback_only(ctx):
    clock = Clock()
    m = ctx.new_main(clock=clock)
    s, win, e, o = _window(ctx, clock)
    m.register_claim(win)
    clock.advance(minutes=20)
    a = s.start(e[0]['qr'], o[0]['qr'])
    _import_all(m, s, win)
    _all_apply(m, win)
    _expect_refused(lambda: m.handback(win['window_id'], 'sup-a'), 'HANDBACK_PRECONDITION', 'FOUR_EYES_REQUIRED')
    _expect_refused(lambda: m.handback(win['window_id'], 'mgr-b'), 'HANDBACK_PRECONDITION')  # open session
    assert s.state() == 'EMERGENCY', 'laptop left emergency before approved handback'
    s.drain('sup-a', 'supervisor')
    s.finish(a['client_event_id'], good=6)
    _import_all(m, s, win)
    _all_apply(m, win)
    conf = m.handback(win['window_id'], 'mgr-b')
    assert conf['status'] == 'HANDED_BACK'
    s.mark_handed_back(win['window_id'], conf)
    assert s.state() == 'STANDBY'


ALL = [M01_flag_off_default_legacy_unchanged, M02_idempotent_import_duplicate_hash_mismatch,
       M03_manifest_gap_blocks_apply, M04_partition_fence_and_overlap, M05_lost_ack_possible_duplicate_start,
       M06_single_claim_per_station, M07_qc_hold_rejected_on_apply, M08_original_timestamps,
       M09_apply_idempotent_under_lost_ack, M10_approved_handback_only]
