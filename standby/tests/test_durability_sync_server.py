import json
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
import urllib.error
import urllib.request
import uuid

import pytest
from conftest import NODE, ROOT, SEED, ev, signing

from mesflow_standby.journal import Journal, JournalReadOnly, restore
from mesflow_standby.server import serve
from mesflow_standby.service import StandbyError


# ----------------------------------------------------------------- integrity
def test_tampered_row_puts_journal_read_only_on_restart(active, make_service):
    active.record_event(ev())
    path = active.journal.path
    active.journal.close()
    db = sqlite3.connect(path)
    db.execute('UPDATE events SET good_qty=999')          # someone edits the DB by hand
    db.commit(); db.close()
    again = make_service()
    assert again.journal.read_only_reason.startswith('CHAIN_OR_INTEGRITY:')
    with pytest.raises(StandbyError) as e:
        again.record_event(ev(emp='WF|EMP|E002'))
    assert e.value.code in ('JOURNAL_READ_ONLY', 'STANDBY_NOT_ACTIVE')


def test_disk_below_reserve_fails_closed(active):
    active.record_event(ev())
    active.journal.min_free_mb = 10 ** 12                  # simulate a full disk
    with pytest.raises(StandbyError) as e:
        active.record_event(ev(emp='WF|EMP|E002'))
    assert e.value.code == 'JOURNAL_READ_ONLY' and e.value.http == 507
    assert active.journal.read_only_reason == 'DISK_FULL_READONLY'
    assert active.journal.counts()['count'] == 1           # nothing half-written
    assert active.status()['journal']['read_only_reason'] == 'DISK_FULL_READONLY'


def test_sqlite_full_error_fails_closed(tmp_path):
    j = Journal(tmp_path / 'j.sqlite3', min_free_mb=0)
    j.db.execute('PRAGMA max_page_count=' + str(j.db.execute('PRAGMA page_count').fetchone()[0] + 1))
    with pytest.raises(JournalReadOnly):
        for i in range(10000):
            j.audit('t', 'FILL', {'pad': 'x' * 2000, 'i': i})
    assert j.read_only_reason == 'DISK_FULL_READONLY'


def test_power_loss_every_acked_event_survives(tmp_path):
    """kill -9 a writer mid-stream; every event it ACKed (printed after COMMIT) must be there."""
    db = tmp_path / 'crash.sqlite3'
    script = textwrap.dedent(f'''
        import sys, uuid
        sys.path.insert(0, {str(ROOT)!r})
        from mesflow_standby.journal import Journal
        j = Journal({str(db)!r}, min_free_mb=0)
        j._write(lambda c: c.execute("INSERT INTO activations(station_code,node_id,epoch,ownership,mode,activated_at,"
                 "activated_by,activator_role,reason,main_probe,snapshot_version) VALUES('ST1','n',1,'VERIFIED','CONFIRMED',0,'t','supervisor','r','{{}}',1)"))
        for i in range(100000):
            eid = str(uuid.uuid4())
            j.append_event({{'event_id': eid, 'payload_hash': 'h', 'activation_id': 1, 'station_code': 'ST1',
                            'event_type': 'START', 'source': 'MANUAL', 'status': 'CONFIRMED_LOCAL'}}, 'crash')
            print('ACK', eid, flush=True)
    ''')
    proc = subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE, text=True)
    acked = []
    for line in proc.stdout:
        acked.append(line.split()[1])
        if len(acked) >= 300:
            proc.kill()                                    # SIGKILL: no cleanup, no final commit
            break
    proc.wait()
    acked += [line.split()[1] for line in proc.stdout.read().splitlines() if line.startswith('ACK')]
    j = Journal(db, min_free_mb=0)
    assert j.read_only_reason == '' and j.verify() == ''
    stored = {r['event_id'] for r in j.q('SELECT event_id FROM events')}
    assert set(acked) <= stored and len(acked) >= 300


# ------------------------------------------------------------ backup/restore
def test_backup_and_restore_roundtrip_refuses_tampered_backup(active, tmp_path, make_service):
    active.record_event(ev())
    info = active.backup()
    assert info['events'] == 1 and os.stat(info['path']).st_mode & 0o077 == 0
    active.record_event(ev(emp='WF|EMP|E002'))
    db_path = active.journal.path
    active.journal.close()
    out = restore(info['path'], db_path)
    assert out['previous_kept_as']                        # replaced DB kept, never deleted
    assert make_service().journal.counts()['count'] == 1
    bad = tmp_path / 'bad.sqlite3'
    bad.write_bytes(open(info['path'], 'rb').read())
    con = sqlite3.connect(bad); con.execute("UPDATE events SET status='CONFIRMED_LOCAL', good_qty=7"); con.commit(); con.close()
    with pytest.raises(RuntimeError, match='refused'):
        restore(bad, db_path)


# ---------------------------------------------------------------- import/ACK
def test_upload_lost_ack_resend_is_identical_and_states_recorded(active, main):
    a = active.record_event(ev())
    p = active.record_event(ev(emp='WF|EMP|E004'))           # provisional
    seen = []

    def handler(body):
        seen.append(json.dumps(body, sort_keys=True))
        if len(seen) == 1:
            raise OSError('timed out')                        # Main committed but the reply was lost
        # Main STAGES everything; nothing is applied at import.
        return 200, {'results': [{'event_id': e['event_id'], 'seq': e['seq'], 'state': 'STAGED',
                                  'review': [] if e['local_status'] == 'CONFIRMED_LOCAL' else ['PROVISIONAL:x']}
                                 for e in body['events']]}
    main.import_handler = handler
    assert active.upload_once()['error'] == 'NO_RESPONSE'
    assert {e['sync_state'] for e in active.journal.q('SELECT sync_state FROM events')} == {'PENDING'}
    active.upload_once()
    assert seen[0] == seen[1]                                  # byte-identical resend, same event_ids
    states = {r['event_id']: r['sync_state'] for r in active.journal.q('SELECT event_id,sync_state FROM events')}
    assert states == {a['event_id']: 'STAGED', p['event_id']: 'QUARANTINED'}   # staged is NOT applied
    item = json.loads(seen[0])['events'][0]
    assert item['epoch'] == 3 and item['activation']['ownership'] == 'VERIFIED' and 'WF|' not in seen[0]
    # A second person applies `a` on Main; the node only learns it from Main's ledger.
    ledger = [{'event_id': a['event_id'], 'seq': a['seq'], 'state': 'APPLIED', 'review_reasons': []},
              {'event_id': p['event_id'], 'seq': p['seq'], 'state': 'STAGED', 'review_reasons': ['PROVISIONAL:x']}]
    main.routes = {'/api/standby/v1/ledger': lambda m, path, b: (200, {'items': [] if 'after_seq=0' not in path else ledger})}
    assert active.refresh_sync_states() == {'ok': True, 'changed': 1}
    status = active.status()
    assert status['sync']['APPLIED']['count'] == 1 and 'CHƯA' in status['sync']['QUARANTINED']['label']
    assert 'chính thức' in status['sync']['APPLIED']['label']


def _frozen(active, main, hwm=None):
    """Drain + freeze ST1 (no open session left) and serve a matching reconcile."""
    out = active.drain(station_code='ST1', username='totruong', pin='12345678', reason='Main phục hồi 10:20')
    assert out['status'] == 'FROZEN', out
    act = active.journal.open_activation('ST1')

    def reconcile(method, path, body):
        assert f"upto={act['hwm_seq']}" in path
        return 200, {'max_seq': act['hwm_seq'], 'count': act['hwm_seq'], 'missing_seqs': [],
                     'last_row_hash': act['hwm_hash']}
    main.routes['/api/standby/v1/reconcile'] = reconcile
    main.routes.setdefault('/api/standby/v1/ledger', lambda m, p, b: (200, {'items': []}))
    return act


def test_drain_blocks_new_start_finish_freezes_and_hwm_is_fixed(active, main):
    a = active.record_event(ev())
    with pytest.raises(StandbyError) as e:
        active.request_handback('ST1', 'admin')                # not frozen yet
    assert e.value.code == 'NOT_FROZEN'
    with pytest.raises(StandbyError) as e:
        active.drain(station_code='ST1', username='totruong', pin='wrong-pin', reason='Main phục hồi')
    assert e.value.code == 'PIN_INVALID'
    out = active.drain(station_code='ST1', username='totruong', pin='12345678', reason='Main phục hồi 10:20')
    assert out['status'] == 'DRAINING' and out['open_sessions'] == [a['session_key']]
    assert active.mode('ST1') == 'DRAINING'
    for _ in range(3):                                         # Main healthy again changes nothing
        main.ready = True
        active.probe_main()
    with pytest.raises(StandbyError) as e:
        active.record_event(ev(emp='WF|EMP|E002'))
    assert e.value.code == 'DRAINING_NO_NEW_START'
    f = active.record_event(ev('FINISH', local_session_key=a['session_key'], good_qty=3, defect_qty=0, rework_qty=0))
    assert f['status'] == 'CONFIRMED_LOCAL'
    act = active.journal.open_activation('ST1')
    assert act['status'] == 'FROZEN' and act['hwm_seq'] == f['seq']          # frozen in the FINISH's transaction
    assert act['hwm_hash'] == active.journal.row_hash_at(f['seq'])
    with pytest.raises(StandbyError) as e:                     # frozen: nothing more, not even a FINISH
        active.record_event(ev('FINISH', local_session_key=a['session_key'], good_qty=1, defect_qty=0, rework_qty=0))
    assert e.value.code == 'STANDBY_NOT_ACTIVE'
    assert active.record_event(ev('FINISH', event_id=f['event_id'], local_session_key=a['session_key'], good_qty=3,
                                  defect_qty=0, rework_qty=0, client_time='2026-12-03T08:05:00Z'))['duplicate'] is True
    audit = [r['action'] for r in active.journal.q('SELECT action FROM audit ORDER BY id')]
    assert 'ACTIVATION_DRAINING' in audit and 'ACTIVATION_FROZEN' in audit


def test_force_freeze_carries_open_sessions_over(active, main):
    a = active.record_event(ev())
    with pytest.raises(StandbyError) as e:
        active.freeze(station_code='ST1', username='totruong', pin='12345678', reason='Ca kết thúc')
    assert e.value.code == 'NOT_DRAINING'
    active.drain(station_code='ST1', username='totruong', pin='12345678', reason='Main phục hồi 10:20')
    out = active.freeze(station_code='ST1', username='totruong', pin='12345678', reason='NV đã về, kết thúc trên Main')
    assert out['status'] == 'FROZEN' and out['carried_over'] == [a['session_key']] and out['hwm_seq'] == a['seq']
    assert active.status()['stations'][0]['carried_over'] == [a['session_key']]


def test_handback_needs_freeze_reconcile_and_a_valid_signed_receipt(active, main):
    active.record_event(ev('FINISH', local_session_key='MAIN:900', good_qty=1, defect_qty=0, rework_qty=0))
    act = _frozen(active, main)
    state = {'approved': False, 'rejected': False}
    posted = []

    def handback(method, path, body):
        if method == 'POST':
            posted.append(body)
            return 201, {'handback_id': 'hb-%d' % len(posted), 'state': 'PENDING'}
        if state['rejected']:
            return 200, {'state': 'REJECTED', 'note': 'còn 1 sự kiện cần xem'}
        if not state['approved']:
            return 200, {'state': 'PENDING'}
        receipt = signing.sign_document(SEED, 'k1', {
            'schema': 'mesflow.standby_handback_receipt/1', 'handback_id': 'hb-%d' % len(posted), 'node_id': NODE,
            'station_code': 'ST1', 'approved_by': 'quanly', 'max_seq': act['hwm_seq'], 'last_row_hash': act['hwm_hash']})
        if state.get('forge'):
            receipt['approved_by'] = 'mallory'
        return 200, {'state': 'APPROVED', 'receipt': receipt}
    main.routes['/api/standby/v1/handback'] = handback
    active.request_handback('ST1', 'totruong')
    assert posted[0]['frozen'] is True and posted[0]['max_seq'] == act['hwm_seq']
    assert posted[0]['last_row_hash'] == act['hwm_hash'] and posted[0]['activated_by'] == 'totruong'
    assert active.mode('ST1') == 'HANDBACK_REQUESTED'
    with pytest.raises(StandbyError) as e:                      # no writes once handback is requested
        active.record_event(ev(emp='WF|EMP|E002'))
    assert e.value.code == 'STANDBY_NOT_ACTIVE'
    assert active.poll_handback('ST1') == {'state': 'PENDING'}   # no automatic failback
    state['rejected'] = True
    assert active.poll_handback('ST1')['mode'] == 'FROZEN'      # rejected: back to FROZEN, never NORMAL
    assert active.mode('ST1') == 'FROZEN'
    state['rejected'] = False
    active.request_handback('ST1', 'totruong')
    state.update(approved=True, forge=True)
    assert active.poll_handback('ST1') == {'state': 'RECEIPT_INVALID'}
    state['forge'] = False
    assert active.poll_handback('ST1')['mode'] == 'NORMAL'
    assert active.mode('ST1') == 'NORMAL'


def test_handback_refused_when_main_is_missing_events(active, main):
    active.record_event(ev())
    active.drain(station_code='ST1', username='totruong', pin='12345678', reason='Main phục hồi 10:20')
    active.freeze(station_code='ST1', username='totruong', pin='12345678', reason='NV đã về ca')
    main.routes = {'/api/standby/v1/reconcile': lambda m, p, b: (200, {'max_seq': 0, 'count': 0, 'missing_seqs': [1]}),
                   '/api/standby/v1/ledger': lambda m, p, b: (200, {'items': []})}
    with pytest.raises(StandbyError) as e:
        active.request_handback('ST1', 'totruong')
    assert e.value.code == 'RECONCILE_MISMATCH'


def test_write_failure_eacces_vs_efbig_classification(active):
    """F4: EFBIG/ENOSPC/quota surface as SQLITE_IOERR_WRITE, not SQLITE_FULL: still DISK_FULL_READONLY."""
    def boom(code, text):
        def fn(c):
            exc = sqlite3.OperationalError(text)
            exc.sqlite_errorcode = code
            raise exc
        return fn
    with pytest.raises(JournalReadOnly):
        active.journal._write(boom(778, 'disk I/O error'))
    assert active.journal.read_only_reason == 'DISK_FULL_READONLY'
    active.journal.read_only_reason = ''
    with pytest.raises(JournalReadOnly):
        active.journal._write(boom(266, 'disk I/O error'))      # SQLITE_IOERR_READ: not a space problem
    assert active.journal.read_only_reason == 'STORAGE_ERROR'


def test_v1_journal_gets_drain_columns_without_losing_events(tmp_path, make_service):
    s = make_service()
    path = s.journal.path
    s.journal.close()
    db = sqlite3.connect(path)
    db.execute('ALTER TABLE activations DROP COLUMN hwm_seq')   # simulate a schema v1 file
    db.execute("UPDATE meta SET value='1' WHERE key='schema_version'")
    db.commit(); db.close()
    again = make_service()
    assert again.journal.meta('schema_version') == '2'
    assert 'hwm_seq' in {r['name'] for r in again.journal.q('PRAGMA table_info(activations)')}


# -------------------------------------------------------------------- server
@pytest.fixture
def http_server(active):
    active.cfg.port = 0
    httpd = serve(active, background=False)
    port = httpd.server_address[1]
    active.cfg.port = port
    from mesflow_standby.server import make_handler
    httpd.RequestHandlerClass = make_handler(active, port)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{port}'
    httpd.shutdown()


def _post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST')
    for k, v in {'Content-Type': 'application/json', 'X-Standby-Client': 'kiosk', **(headers or {})}.items():
        if v is not None:
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_http_event_roundtrip_and_csrf_guards(http_server):
    body = ev()
    assert _post(http_server + '/standby/v1/events', body)[1]['status'] == 'CONFIRMED_LOCAL'
    assert _post(http_server + '/standby/v1/events', body)[1]['duplicate'] is True
    assert _post(http_server + '/standby/v1/events', ev(), {'Origin': 'https://evil.example'})[1]['code'] == 'CROSS_ORIGIN'
    assert _post(http_server + '/standby/v1/events', ev(), {'Sec-Fetch-Site': 'cross-site'})[1]['code'] == 'CROSS_SITE'
    assert _post(http_server + '/standby/v1/events', ev(), {'X-Standby-Client': None})[1]['code'] == 'CLIENT_HEADER_REQUIRED'
    assert _post(http_server + '/standby/v1/events', ev(), {'Content-Type': 'text/plain'})[0] == 415
    assert _post(http_server + '/standby/v1/events', ev(), {'Host': 'attacker.example:80'})[1]['code'] == 'HOST_NOT_ALLOWED'


def test_http_static_and_traversal(http_server):
    with urllib.request.urlopen(http_server + '/') as r:
        assert r.status == 200 and b'MESFlow' in r.read()
        assert "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
    for bad in ('/../mesflow_standby/service.py', '/%2e%2e/mesflow_standby/journal.py', '/nope.js'):
        try:
            urllib.request.urlopen(http_server + bad)
            raise AssertionError(bad)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    with urllib.request.urlopen(http_server + '/standby/v1/health') as r:
        assert json.loads(r.read())['ok'] is True


def test_sigterm_stops_serve_cleanly(tmp_path):
    """systemd stop sends SIGTERM: the service must exit promptly (no shutdown deadlock)."""
    import signal
    import socket
    import time
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    cfg = tmp_path / 'c.json'
    cfg.write_text(json.dumps({'data_dir': str(tmp_path / 'd'), 'port': port, 'min_free_mb': 0}))
    proc = subprocess.Popen([sys.executable, '-m', 'mesflow_standby', 'serve'], cwd=str(ROOT),
                            env={**os.environ, 'PYTHONPATH': str(ROOT), 'MESFLOW_STANDBY_CONFIG': str(cfg)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/standby/v1/health', timeout=1); break
        except OSError:
            time.sleep(0.1)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=10) == 0


def test_carried_over_session_does_not_leak_into_the_next_emergency(active):
    """2026-12-04 kiosk-laptop run: a session carried over to Main at a freeze stayed "open" locally after
    the handback, then blocked that worker's START (ALREADY_OPEN) and was listed as finishable."""
    a = active.record_event(ev(emp='WF|EMP|E001'))
    act = active.journal.open_activation('ST1')
    active.drain(station_code='ST1', username='totruong', pin='12345678', reason='Main phục hồi')
    out = active.freeze(station_code='ST1', username='totruong', pin='12345678', reason='chuyển phiên sang Main')
    assert out['carried_over'] == [a['session_key']]
    active.journal.set_activation_status(act['id'], 'CLOSED', 'main:mgr_b', {'test': 'handback approved'})
    assert active.open_sessions('ST1') == []
    active.activate(station_code='ST1', username='totruong', pin='12345678', reason='sự cố lần 2',
                    second_path='PHONE_4G', second_path_note='4G cũng lỗi')
    assert active.open_sessions('ST1') == []
    again = active.record_event(ev(emp='WF|EMP|E001'))
    assert again['status'] in ('CONFIRMED_LOCAL', 'PROVISIONAL') and 'ALREADY_OPEN' not in again['reasons']
    stale = active.record_event(ev('FINISH', local_session_key=a['session_key'], good_qty=1, defect_qty=0, rework_qty=0))
    assert stale['status'] == 'REJECTED' and stale['reasons'] == ['SESSION_UNKNOWN_OR_CLOSED']
    keys = [s['session_key'] for s in active.open_sessions('ST1')]
    assert keys == [again['session_key']]
