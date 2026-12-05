"""Server-owned kiosk working set through the real HTTP boundary + PostgreSQL.

Synthetic data only. The shared test DB holds other tests' rows, so every
assertion is about rows this test owns or about bounds that hold regardless.
"""
from __future__ import annotations

import hashlib
import uuid

import pytest

from conftest import BASE_URL

pytestmark = pytest.mark.postgres

URL = f'{BASE_URL}/api/kiosk/offline-snapshot'


@pytest.fixture
def ws_graph(db):
    suffix = uuid.uuid4().hex[:8].upper()
    g = {'suffix': suffix, 'kiosk': f'WS-KIOSK-{suffix}', 'ops': []}
    g['headers'] = {'X-Device-ID': g['kiosk']}
    with db.cursor() as cur:
        cur.execute("""INSERT INTO production_orders(code,product,planned_quantity,status)
            VALUES(%s,'SP',100,'IN_PROGRESS') RETURNING id""", (f'ZZ-WS-{suffix}',))
        g['po_id'] = cur.fetchone()['id']
        cur.execute("INSERT INTO parts(production_order_id,code,name,sort_order) VALUES(%s,%s,'Part',0) RETURNING id",
                    (g['po_id'], f'WSP-{suffix}'))
        g['part_id'] = cur.fetchone()['id']
        for k in range(30):
            code = f'WS{suffix}-{k:02d}'
            # op 0: damaged legacy label whose projection is NOT its own code
            qr = f'WF|OP|DMG{suffix}-Ê{k:02d}' if k == 0 else f'WF|OP|{code}'
            cur.execute("""INSERT INTO operations(production_order_id,part_id,code,name,status,qr,sort_order)
                VALUES(%s,%s,%s,'Công đoạn','PLANNED',%s,%s) RETURNING id""",
                        (g['po_id'], g['part_id'], code, qr, k))
            g['ops'].append({'id': cur.fetchone()['id'], 'code': code, 'qr': qr})
    yield g
    with db.cursor() as cur:
        # Test-owned rows only; manifests are history but these are synthetic.
        cur.execute("DELETE FROM kiosk_working_set_manifests WHERE kiosk_id LIKE %s", (f'%{suffix}%',))
        cur.execute("DELETE FROM kiosk_events WHERE operation_id = ANY(%s)", ([o['id'] for o in g['ops']],))
        cur.execute("DELETE FROM kiosk_identities WHERE device_uuid LIKE %s", (f'%{suffix}%',))
        cur.execute("DELETE FROM operations WHERE production_order_id=%s", (g['po_id'],))
        cur.execute("DELETE FROM parts WHERE id=%s", (g['part_id'],))
        cur.execute("DELETE FROM production_orders WHERE id=%s", (g['po_id'],))


def _auth(api, db, g):
    """Bind the synthetic kiosk (legacy autobind in the test stack) and give
    it a token, so its lookups count as VERIFIED scans for recency."""
    r = api.get(URL, headers=g['headers'], timeout=30)
    assert r.status_code == 200, r.text
    token = f"ws-token-{g['suffix']}"
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_identities SET token_hash=%s WHERE device_uuid=%s",
                    (hashlib.sha256(token.encode()).hexdigest(), g['kiosk']))
        assert cur.rowcount == 1
    g['headers'] = {'X-Device-ID': g['kiosk'], 'X-Kiosk-Token': token}


def _lookup(api, g, qr, headers=None):
    r = api.get(f'{BASE_URL}/api/lookup', params={'qr': qr}, headers=headers or g['headers'], timeout=30)
    assert r.status_code == 200, r.text
    return r


def _ws(api, g, capacity, since=None, delta=True):
    params = {'working_set': '1', 'capacity': str(capacity)}
    if delta:
        params['delta'] = '1'
    if since:
        params.update(since_seq=str(since[0]), since_revision=since[1])
    r = api.get(URL, params=params, headers=g['headers'], timeout=30)
    assert r.status_code == 200, r.text
    body = r.json()
    assert 'operations' not in body and body['employees'] is not None
    return body['working_set']


def test_legacy_snapshot_unchanged_without_flag(api, ws_graph):
    r = api.get(URL, headers={'X-Device-ID': ws_graph['kiosk']}, timeout=30)
    assert r.status_code == 200, r.text
    body = r.json()
    assert 'working_set' not in body and body['schema_version'] == 1
    ids = {o['id'] for o in body['operations']}
    assert {o['id'] for o in ws_graph['ops']} <= ids


def test_bounded_versioned_pinned_and_invalidated(api, db, ws_graph):
    g = ws_graph
    _auth(api, db, g)
    # capacity 8 => recent_scan_cap = 2, so both scans below stay pinned
    first = _ws(api, g, 8)
    assert first['mode'] == 'REPLACE' and len(first['upserts']) <= 8 and first['selected_total'] <= 8
    assert first['eligible_total'] >= 30 and first['truncated'] is True
    assert [u['n'] for u in first['upserts']] == list(range(1, len(first['upserts']) + 1))
    since = (first['seq'], first['revision'])

    # Unchanged resync (reconnect / lost ACK): no instructions, same seq.
    again = _ws(api, g, 8, since)
    assert again['mode'] in ('UNCHANGED', 'DELTA')  # other tests may move shared rows
    assert again['base_seq'] == first['seq']

    # Cache miss on the device -> existing online lookup -> server pins it.
    target = g['ops'][29]
    _lookup(api, g, target['qr'])
    pinned = _ws(api, g, 8, since)
    assert target['id'] in pinned['order']
    assert any(u['id'] == target['id'] and u['priority'] == 'RECENT_SCAN' for u in pinned['upserts'])
    assert pinned['seq'] > first['seq'] and pinned['mode'] == 'DELTA'
    assert len(pinned['order']) <= 8

    # Damaged legacy label scanned as its ASCII projection pins too, and
    # its alias evidence is carried for the device.
    damaged = g['ops'][0]
    projected = damaged['qr'].replace('Ê', '')
    _lookup(api, g, projected)
    cur_ws = _ws(api, g, 8, (pinned['seq'], pinned['revision']))
    assert damaged['id'] in cur_ws['order']

    # Completion invalidates: explicit COMPLETED removal against the base.
    base = (cur_ws['seq'], cur_ws['revision'])
    with db.cursor() as cur:
        cur.execute("UPDATE operations SET status='COMPLETED' WHERE id=%s", (target['id'],))
    done = _ws(api, g, 8, base)
    assert {'id': target['id'], 'reason': 'COMPLETED'} in [{k: x[k] for k in ('id', 'reason')} for x in done['removes']]
    assert target['id'] not in done['order']
    assert all(x['n'] < u['n'] for x in done['removes'] for u in done['upserts'])

    # Reopen brings it back (still recently scanned -> pinned).
    with db.cursor() as cur:
        cur.execute("UPDATE operations SET status='IN_PROGRESS' WHERE id=%s", (target['id'],))
    reopened = _ws(api, g, 8, (done['seq'], done['revision']))
    assert target['id'] in {u['id'] for u in reopened['upserts']}

    # Unknown base => REPLACE; manifests are append-only history.
    replace = _ws(api, g, 8, (10_000, 'a' * 20))
    assert replace['mode'] == 'REPLACE' and replace['base_seq'] is None
    seqs = _manifests(db, g)
    assert seqs == list(range(1, len(seqs) + 1)) and 4 <= len(seqs) <= 8


def _manifests(db, g):
    with db.cursor() as cur:
        cur.execute("SELECT seq FROM kiosk_working_set_manifests WHERE kiosk_id LIKE %s ORDER BY seq",
                    (f"%{g['suffix']}%",))
        return [row['seq'] for row in cur.fetchall()]


def test_replace_only_client_writes_nothing(api, db, ws_graph):
    for _ in range(3):
        body = _ws(api, ws_graph, 5, delta=False)
        assert body['mode'] == 'REPLACE' and body['seq'] is None and body['delta_capable'] is False
        assert body['active_sessions_omitted'] >= 0 and body['active_sessions_total'] >= body['active_sessions_omitted']
    assert _manifests(db, ws_graph) == []


def test_manifest_history_is_bounded(api, db, ws_graph):
    g = ws_graph
    _auth(api, db, g)
    since = None
    for k in range(12):   # 12 distinct contents -> 12 seqs, only 8 kept
        with db.cursor() as cur:
            cur.execute("UPDATE operations SET name=%s WHERE id=%s", (f'Đổi {k}', g['ops'][0]['id']))
        _lookup(api, g, g['ops'][0]['qr'])
        body = _ws(api, g, 5, since)
        since = (body['seq'], body['revision'])
    seqs = _manifests(db, g)
    assert len(seqs) == 8 and seqs[-1] == since[0] and seqs == list(range(since[0] - 7, since[0] + 1))
    old = _ws(api, g, 5, (seqs[0] - 1, 'a' * 20))
    assert old['mode'] == 'REPLACE'


def test_lookup_carries_status_and_server_alias_flags(api, db, ws_graph):
    g = ws_graph
    damaged = g['ops'][0]
    r = api.get(f'{BASE_URL}/api/lookup', params={'qr': damaged['qr'].replace('Ê', '')},
                headers={'X-Device-ID': g['kiosk']}, timeout=30)
    assert r.status_code == 200, r.text
    op = r.json()['operation']
    assert op['id'] == damaged['id'] and op['status'] == 'PLANNED' and op['po_status'] == 'IN_PROGRESS'
    assert op['cacheable'] is True
    assert op['alias_flags'] == 0
    # A second row whose CODE equals the damaged label's projection: the
    # projection form is now ambiguous server-wide (bit 2 = 4) for the first.
    with db.cursor() as cur:
        cur.execute("""INSERT INTO operations(production_order_id,part_id,code,name,status,qr,sort_order)
            VALUES(%s,%s,%s,'Trùng','PLANNED',%s,99) RETURNING id""",
            (g['po_id'], g['part_id'], damaged['qr'].replace('Ê', '')[6:], f"WF|OP|OTHER-{g['suffix']}"))
        other = cur.fetchone()['id']
    try:
        r = api.get(f'{BASE_URL}/api/lookup', params={'qr': damaged['qr']},
                    headers={'X-Device-ID': g['kiosk']}, timeout=30)
        assert r.status_code == 200, r.text
        assert r.json()['operation']['alias_flags'] & 4
        with db.cursor() as cur:
            cur.execute("UPDATE operations SET status='COMPLETED' WHERE id=%s", (damaged['id'],))
        r = api.get(f'{BASE_URL}/api/lookup', params={'qr': damaged['qr']},
                    headers={'X-Device-ID': g['kiosk']}, timeout=30)
        assert r.status_code == 200 and r.json()['operation']['status'] == 'COMPLETED'
        assert r.json()['operation']['cacheable'] is False         # server verdict, same rule as the working set
    finally:
        with db.cursor() as cur:
            cur.execute("DELETE FROM operations WHERE id=%s", (other,))


def test_bad_parameters_are_rejected(api, ws_graph):
    for params in ({'working_set': '1'}, {'working_set': '1', 'capacity': '0'},
                   {'working_set': '1', 'capacity': '320', 'delta': '1', 'since_seq': 'x', 'since_revision': 'r'},
                   {'working_set': '1', 'capacity': '320', 'since_seq': '1', 'since_revision': 'abc'},
                   {'working_set': '1', 'capacity': '320', 'delta': 'yes'},
                   {'working_set': 'true', 'capacity': '320'}, {'working_set': '2', 'capacity': '320'},
                   {'working_set': '1', 'capacity': '320', 'delta': '1', 'since_seq': '9' * 21, 'since_revision': 'abc123'},
                   {'working_set': '1', 'capacity': '320', 'delta': '1', 'since_seq': '0', 'since_revision': 'abc123'}):
        r = api.get(URL, params=params, headers=ws_graph['headers'], timeout=30)
        assert r.status_code == 400 and r.json()['code'] == 'BAD_WORKING_SET_REQUEST'


def test_tokenless_or_forged_scans_never_steer_recency(api, db, ws_graph):
    """/api/lookup is anonymous: a raw X-Device-ID (no token, wrong token, or
    another kiosk's token) is logged but never pins an op for this kiosk."""
    g = ws_graph
    _auth(api, db, g)
    victim = g['ops'][29]
    for headers in ({'X-Device-ID': g['kiosk']},
                    {'X-Device-ID': g['kiosk'], 'X-Kiosk-Token': 'forged'},
                    {'X-Device-UUID': g['kiosk'], 'X-Kiosk-Token': 'forged'}):
        _lookup(api, g, victim['qr'], headers=headers)
    body = _ws(api, g, 8, delta=False)
    assert not any(u['id'] == victim['id'] and u['priority'] == 'RECENT_SCAN' for u in body['upserts'])
    _lookup(api, g, victim['qr'])                       # the kiosk itself, token verified
    body = _ws(api, g, 8, delta=False)
    assert any(u['id'] == victim['id'] and u['priority'] == 'RECENT_SCAN' for u in body['upserts'])


def test_concurrent_delta_syncs_get_distinct_ordered_seqs(api, db, ws_graph):
    """DELTA bookkeeping is serialized per kiosk with the selection in the
    same transaction: parallel syncs never collide on seq (no 500s) and the
    newest manifest reflects state committed before it was issued."""
    from concurrent.futures import ThreadPoolExecutor
    g = ws_graph
    _ws(api, g, 8)

    import requests

    def one(k):
        with db.cursor() as cur:
            cur.execute("UPDATE operations SET name=%s WHERE id=%s", (f'Song song {k}', g['ops'][1]['id']))
        r = requests.get(URL, params={'working_set': '1', 'capacity': '8', 'delta': '1'},
                         headers=g['headers'], timeout=60)      # own connection per thread
        assert r.status_code == 200, r.text
        return r.json()['working_set']

    with ThreadPoolExecutor(max_workers=6) as pool:
        bodies = list(pool.map(one, range(12)))
    seqs = _manifests(db, g)
    assert seqs == sorted(set(seqs)) and len(seqs) <= 8
    final = _ws(api, g, 8, delta=False)   # REPLACE-only view of committed state
    with db.cursor() as cur:
        cur.execute("SELECT name FROM operations WHERE id=%s", (g['ops'][1]['id'],))
        name = cur.fetchone()['name']
    assert all(b['mode'] == 'REPLACE' for b in bodies) and final['mode'] == 'REPLACE'
    assert any(u['id'] == g['ops'][1]['id'] and u['name'] == name for u in final['upserts']) or \
        g['ops'][1]['id'] not in final['order']
