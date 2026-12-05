"""Server-owned kiosk working set: selection, versioned instructions, parity.

Synthetic data only (no customer codes). The universe mirrors the measured
shape of the test server on 2026-12-05: 1246 operations in total, 1185
eligible (12 IN_PROGRESS POs), firmware capacity 320 on PSRAM boards.
"""
from __future__ import annotations

import json

import pytest

from mesflow.domain import kiosk_working_set as ws

CAPACITY = 320


def universe(eligible_per_po=(99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 96), completed=61):
    rows = []
    next_id = 10_000
    for po_index, count in enumerate(eligible_per_po):
        po = f'PO-{po_index:02d}'
        for k in range(count):
            next_id += 1
            rows.append({'id': next_id, 'code': f'{po}-OP{k:03d}', 'name': f'Op {k}',
                         'qr': f'WF|OPID|{next_id}', 'po': po, 'part': f'{po}-P', 'station_code': 'ST-1',
                         'status': 'PLANNED', 'po_status': 'IN_PROGRESS', 'po_id': po_index + 1})
    for k in range(completed):
        next_id += 1
        rows.append({'id': next_id, 'code': f'PO-00-DONE{k:03d}', 'name': 'done', 'qr': f'WF|OPID|{next_id}',
                     'po': 'PO-00', 'part': 'PO-00-P', 'station_code': 'ST-1', 'status': 'COMPLETED',
                     'po_status': 'IN_PROGRESS', 'po_id': 1})
    return rows


def eligible_of(rows):
    return [r for r in rows if r['po_status'] == 'IN_PROGRESS' and r['status'] not in ('COMPLETED', 'CANCELLED')]


class Server:
    """Pure stand-in for OfflineSyncRepository.working_set (manifest history)."""

    def __init__(self, rows):
        self.rows = {r['id']: dict(r) for r in rows}
        self.history: dict[int, ws.Manifest] = {}
        self.active: set[int] = set()
        self.scanned: dict[int, float] = {}
        self.po_activity: dict[int, float] = {}

    def sync(self, capacity, since=None):
        all_rows = list(self.rows.values())
        eligible = eligible_of(all_rows)
        selected = ws.select_working_set(eligible, capacity, active_ids=self.active,
                                         scanned_at=self.scanned, po_activity_at=self.po_activity)
        index = ws.AliasIndex.build(all_rows)
        for row in selected:
            row['alias_flags'] = index.flags(row)
        base = None
        if since and since[0] in self.history and self.history[since[0]].revision == since[1]:
            base = self.history[since[0]]
        entries, revision, ins = ws.plan(selected, capacity, base=base,
                                         eligible_ids={r['id'] for r in eligible}, state=self.rows)
        latest = self.history[max(self.history)] if self.history else None
        if latest and latest.revision == revision and latest.capacity == capacity:
            seq = latest.seq
        else:
            seq = (latest.seq if latest else 0) + 1
            self.history[seq] = ws.Manifest(seq, revision, capacity, tuple(entries))
        ws.number_instructions(ins)
        ins.update(seq=seq, revision=revision, order=[i for i, _ in entries],
                   eligible_total=len(eligible), selected_total=len(selected))
        return ins


class Kiosk:
    """Thin bounded consumer with a HARD cap: applies instructions in order."""

    def __init__(self, capacity):
        self.capacity = capacity
        self.rows: dict[int, dict] = {}
        self.seq = None
        self.revision = None
        self.peak = 0

    def since(self):
        return (self.seq, self.revision) if self.seq else None

    def apply(self, ins):
        if ins['mode'] == 'REPLACE':
            staged = {}
            for item in sorted(ins['upserts'], key=lambda x: x['n']):
                assert len(staged) < self.capacity
                staged[item['id']] = item
            self.rows = staged
        else:
            ordered = sorted([*ins['removes'], *ins['upserts']], key=lambda x: x['n'])
            for item in ordered:
                if 'reason' in item:
                    self.rows.pop(item['id'], None)
                else:
                    assert item['id'] in self.rows or len(self.rows) < self.capacity, 'cap exceeded mid-apply'
                    self.rows[item['id']] = item
                self.peak = max(self.peak, len(self.rows))
        assert set(self.rows) == set(ins['order']), 'gap: local set differs from server order'
        self.seq, self.revision = ins['seq'], ins['revision']


def test_1185_eligible_bounded_to_320_deterministic():
    rows = universe()
    assert len(rows) == 1246 and len(eligible_of(rows)) == 1185
    server = Server(rows)
    first = server.sync(CAPACITY)
    assert first['mode'] == 'REPLACE' and len(first['upserts']) == CAPACITY
    assert first['eligible_total'] == 1185 and first['selected_total'] == CAPACITY
    assert all(r['status'] != 'COMPLETED' for r in first['upserts'])
    again = Server(rows).sync(CAPACITY)
    assert again['revision'] == first['revision'] and again['order'] == first['order']
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(first)
    assert len(kiosk.rows) == CAPACITY


def test_unchanged_sync_is_empty_and_keeps_seq():
    server = Server(universe())
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(server.sync(CAPACITY))
    ins = server.sync(CAPACITY, kiosk.since())
    assert ins['mode'] == 'UNCHANGED' and ins['instruction_count'] == 0 and ins['seq'] == kiosk.seq
    kiosk.apply(ins)


def test_active_session_and_cache_miss_scan_are_pinned_and_evict_lowest():
    rows = universe()
    server = Server(rows)
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(server.sync(CAPACITY))
    last = max(r['id'] for r in eligible_of(rows))          # alphabetically last eligible
    scanned = last - 5
    assert last not in kiosk.rows and scanned not in kiosk.rows
    server.active.add(last)
    server.scanned[scanned] = 1_000.0                        # online lookup after a cache miss
    ins = server.sync(CAPACITY, kiosk.since())
    assert ins['mode'] == 'DELTA'
    assert {r['id'] for r in ins['upserts']} == {last, scanned}
    assert [r['reason'] for r in ins['removes']] == ['EVICTED_CAPACITY'] * 2
    assert all(r['n'] < u['n'] for r in ins['removes'] for u in ins['upserts'])
    kiosk.apply(ins)
    assert kiosk.peak <= CAPACITY
    assert ins['order'][0] == last and ins['order'][1] == scanned  # explicit priority order
    pinned = {r['id']: r['priority'] for r in ins['upserts']}
    assert pinned == {last: 'ACTIVE_SESSION', scanned: 'RECENT_SCAN'}


def test_active_sessions_survive_even_when_they_alone_fill_capacity():
    rows = universe()
    server = Server(rows)
    ids = [r['id'] for r in eligible_of(rows)][-10:]
    server.active.update(ids)
    ins = server.sync(8)
    assert ins['selected_total'] == 8 and set(ins['order']) <= set(ids)


def test_completion_partial_reopen_and_po_closure():
    rows = universe()
    server = Server(rows)
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(server.sync(CAPACITY))
    held = sorted(kiosk.rows)
    done, partial = held[0], held[1]

    server.rows[done]['status'] = 'COMPLETED'                # completion invalidates
    server.rows[partial]['status'] = 'IN_PROGRESS'           # partial qty: stays, updated in place
    ins = server.sync(CAPACITY, kiosk.since())
    assert {'id': done, 'reason': 'COMPLETED'} in [{k: r[k] for k in ('id', 'reason')} for r in ins['removes']]
    up = {r['id']: r for r in ins['upserts']}
    assert partial in up and up[partial]['priority'] == 'OP_IN_PROGRESS'
    assert len(ins['removes']) == 1 and len(up) == 2          # one backfill row replaces the completed one
    kiosk.apply(ins)
    assert done not in kiosk.rows and len(kiosk.rows) == CAPACITY

    server.rows[done]['status'] = 'IN_PROGRESS'              # reopen
    ins = server.sync(CAPACITY, kiosk.since())
    assert done in {r['id'] for r in ins['upserts']}
    kiosk.apply(ins)
    assert done in kiosk.rows

    po_ids = {server.rows[i]['po_id'] for i, r in kiosk.rows.items() if r['priority'] == 'ELIGIBLE'}
    closing = sorted(po_ids)[0]
    for row in server.rows.values():
        if row['po_id'] == closing:
            row['po_status'] = 'COMPLETED'
    ins = server.sync(CAPACITY, kiosk.since())
    reasons = {r['reason'] for r in ins['removes']}
    assert reasons == {'PO_INACTIVE'}
    kiosk.apply(ins)
    assert all(server.rows[i]['po_id'] != closing for i in kiosk.rows)


def test_cancelled_and_deleted_reasons():
    rows = universe()
    server = Server(rows)
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(server.sync(CAPACITY))
    a, b = sorted(kiosk.rows)[:2]
    server.rows[a]['status'] = 'CANCELLED'
    del server.rows[b]
    ins = server.sync(CAPACITY, kiosk.since())
    assert {(r['id'], r['reason']) for r in ins['removes']} == {(a, 'CANCELLED'), (b, 'DELETED')}


def test_replay_reconnect_and_gap_recovery():
    server = Server(universe())
    kiosk = Kiosk(CAPACITY)
    kiosk.apply(server.sync(CAPACITY))
    base = kiosk.since()
    victim = sorted(kiosk.rows)[0]
    server.rows[victim]['status'] = 'COMPLETED'
    d1 = server.sync(CAPACITY, base)
    d1_again = server.sync(CAPACITY, base)                   # ACK lost, kiosk retries same base
    assert d1_again == d1
    kiosk.apply(d1)
    kiosk.apply(server.sync(CAPACITY, kiosk.since()))       # reconnect: nothing new
    # Kiosk fell behind two versions (missed d2): delta from its OLD base still exact.
    stale = Kiosk(CAPACITY)
    stale.apply(server.sync(CAPACITY))
    old = stale.since()
    server.rows[sorted(stale.rows)[3]]['status'] = 'COMPLETED'
    server.sync(CAPACITY, old)
    server.rows[sorted(stale.rows)[4]]['status'] = 'COMPLETED'
    jump = server.sync(CAPACITY, old)
    assert jump['mode'] == 'DELTA' and len(jump['removes']) == 2
    stale.apply(jump)
    # Unknown / forged / mismatching base => explicit REPLACE, never a guess.
    for bad in [(999, 'x' * 20), (old[0], 'deadbeef'), None]:
        ins = server.sync(CAPACITY, bad)
        assert ins['mode'] == 'REPLACE' and len(ins['upserts']) == CAPACITY
    # Capacity change (e.g. non-PSRAM fallback 120) => REPLACE sized to it.
    small = server.sync(120, kiosk.since())
    assert small['mode'] == 'REPLACE' and len(small['upserts']) == 120


def test_alias_flags_cover_rows_the_kiosk_cannot_see():
    rows = universe()
    rows[0].update(qr='WF|OP|BÀN 70X70', code='B-A')         # damaged legacy label, eligible
    rows[-1].update(qr='WF|OP|BẢN 70X70', code='B-Z')        # same projection, COMPLETED row
    rows[1].update(qr='WF|OP|SHARED', code='C-1')
    rows[-2].update(qr='WF|OPID|1', code='C-1')              # code collision on a completed row
    rows[2].update(qr='WF|OP|UNIQUE-Ê', code='U-1')
    index = ws.AliasIndex.build(rows)
    assert index.flags(rows[0]) & 4
    assert index.flags(rows[1]) == 2
    assert index.flags(rows[2]) == 0
    assert ws.projection_key('WF|OP|BÀN 70X70') == 'WF|OP|BN 70X70'
    assert ws.projection_key('WF|OP|PLAIN') is None and ws.projection_key('WF|OPID|1') is None
    assert index.candidates('wf|op|bn 70x70') == {rows[0]['id'], rows[-1]['id']}


def test_recent_scans_cannot_flood_the_working_set():
    # /api/lookup is anonymous: forged scans for a device id are bounded.
    rows = universe()
    server = Server(rows)
    tail = [r['id'] for r in eligible_of(rows)][-200:]
    server.scanned.update({i: float(1000 + k) for k, i in enumerate(tail)})
    ins = server.sync(CAPACITY)
    pinned = [u for u in ins['upserts'] if u['priority'] == 'RECENT_SCAN']
    assert len(pinned) == ws.recent_scan_cap(CAPACITY) == 32
    assert [u['id'] for u in pinned] == sorted(tail, reverse=True)[:32]   # newest scans win
    assert ws.recent_scan_cap(8) == 2 and ws.recent_scan_cap(1) == 1
    # Active sessions are never displaced by scans.
    server.active.update(tail[:5])
    ins = server.sync(CAPACITY)
    assert {u['id'] for u in ins['upserts'] if u['priority'] == 'ACTIVE_SESSION'} == set(tail[:5])


def test_targeted_alias_query_equals_whole_table_index():
    # The repository fetches only rows matching the selected rows' scan forms
    # (SQL emulated here); flags must equal a whole-table index exactly.
    import random
    rnd = random.Random(20261205)
    parts = ['M', 'm', 'Ã', 'Ê', ' ', 'X', '9']
    for _ in range(200):
        rows = []
        for i in range(rnd.randint(2, 12)):
            label = 'WF|OP|' + ''.join(rnd.choice(parts) for _ in range(rnd.randint(1, 3)))
            rows.append({'id': i + 1, 'qr': label if rnd.random() < 0.7 else f'WF|OPID|{i + 1}',
                         'code': ''.join(rnd.choice(parts) for _ in range(rnd.randint(1, 3)))})
        selected = rows[: rnd.randint(1, len(rows))]
        qf, cf, pf = map(set, ws.alias_query_forms(selected))
        fetched = [r for r in rows if r['qr'].upper() in qf or r['code'].upper() in cf
                   or (ws.projection_key(r['qr']) or '\0') in pf]
        full, part = ws.AliasIndex.build(rows), ws.AliasIndex.build(fetched)
        assert [full.flags(r) for r in selected] == [part.flags(r) for r in selected]


def test_active_sessions_beyond_capacity_keep_most_recent():
    rows = universe()
    ids = [r['id'] for r in eligible_of(rows)][:12]
    started = {i: float(k) for k, i in enumerate(ids)}          # later index = started later
    sel = ws.select_working_set(eligible_of(rows), 8, active_ids=ids, active_started_at=started)
    assert [r['id'] for r in sel] == list(reversed(ids))[:8]
    assert all(r['priority'] == 'ACTIVE_SESSION' for r in sel)


def test_priority_change_alone_is_an_upsert():
    # Review r2: one selected op moving PLANNED -> IN_PROGRESS keeps its order
    # and fields but changes tier; the kiosk must get an upsert.
    row = dict(eligible_of(universe())[0], status='PLANNED')
    sel = ws.select_working_set([row], 4)
    entries, revision, _ = ws.plan(sel, 4, base=None, eligible_ids={row['id']}, state={})
    base = ws.Manifest(1, revision, 4, tuple(entries))
    sel2 = ws.select_working_set([dict(row, status='IN_PROGRESS')], 4)
    assert sel[0]['priority'] != sel2[0]['priority']
    entries2, revision2, instr = ws.plan(sel2, 4, base=base, eligible_ids={row['id']}, state={})
    assert revision2 != revision and instr['mode'] == 'DELTA' and [u['id'] for u in instr['upserts']] == [row['id']]


def test_scan_forms_match_alias_bits():
    assert ws.scan_forms({'qr': 'WF|OP|BÀN', 'code': 'B1'}) == [(1, 'WF|OP|BÀN'), (2, 'WF|OP|B1'), (4, 'WF|OP|BN')]
    assert ws.scan_forms({'qr': 'WF|OPID|7', 'code': ''}) == []


def test_request_parsing_is_strict():
    assert ws.parse_delta('1') is True and ws.parse_delta(None) is False and ws.parse_delta('0') is False
    with pytest.raises(ws.WorkingSetRequestError):
        ws.parse_delta('yes')
    assert ws.parse_capacity('320') == 320
    for bad in ('0', '-1', '2001', 'abc', None, ''):
        with pytest.raises(ws.WorkingSetRequestError):
            ws.parse_capacity(bad)
    assert ws.parse_since('', '') is None and ws.parse_since('3', '') is None
    assert ws.parse_since('3', 'abc123') == (3, 'abc123')
    for seq, rev in (('-1', 'a'), ('1', 'a b'), ('1', 'x' * 65), ('x', 'a')):
        with pytest.raises(ws.WorkingSetRequestError):
            ws.parse_since(seq, rev)


def test_payload_is_bounded_by_capacity_not_by_eligible_total():
    # Worst case per row at firmware field limits (qr/code 95, name 71, po/part 39).
    rows = universe()
    for r in rows:
        r.update(qr='WF|OP|' + 'Q' * 89, code='C' * 95, name='N' * 71, po='P' * 39, part='T' * 39)
    for i, r in enumerate(rows):
        r['code'] = f"{i:06d}" + r['code'][6:]
    server = Server(rows)
    full = json.dumps(server.sync(CAPACITY), ensure_ascii=False).encode()
    legacy = json.dumps([{k: r[k] for k in ws.ROW_KEYS} for r in eligible_of(rows)], ensure_ascii=False).encode()
    assert len(full) < 0.34 * len(legacy)                    # ~320/1185 of the legacy body
    # Worst case at every firmware field limit stays well under the ~336 KB
    # legacy body measured on the test server (1185 real rows), which the
    # device already parses from PSRAM today.
    assert len(full) < 180_000


def test_since_seq_is_bounded_to_the_column_range():
    for bad in ('0', '2147483648', '9' * 21, '١٢', '-1', '1.0'):
        with pytest.raises(ws.WorkingSetRequestError):
            ws.parse_since(bad, 'abc123')
    assert ws.parse_since('2147483647', 'abc123') == (2147483647, 'abc123')
    assert ws.parse_since('', 'abc123') is None
