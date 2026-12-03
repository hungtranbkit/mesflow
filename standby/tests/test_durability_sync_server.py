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
        return 200, {'results': [{'event_id': e['event_id'],
                                  'state': 'APPLIED' if e['local_status'] == 'CONFIRMED_LOCAL' else 'QUARANTINED'}
                                 for e in body['events']]}
    main.import_handler = handler
    assert active.upload_once()['error'] == 'NO_RESPONSE'
    assert {e['sync_state'] for e in active.journal.q('SELECT sync_state FROM events')} == {'PENDING'}
    active.upload_once()
    assert seen[0] == seen[1]                                  # byte-identical resend, same event_ids
    states = {r['event_id']: r['sync_state'] for r in active.journal.q('SELECT event_id,sync_state FROM events')}
    assert states == {a['event_id']: 'APPLIED', p['event_id']: 'QUARANTINED'}
    item = json.loads(seen[0])['events'][0]
    assert item['epoch'] == 3 and item['activation']['ownership'] == 'VERIFIED' and 'WF|' not in seen[0]


def test_handback_needs_reconcile_and_a_valid_signed_receipt(active, main):
    active.record_event(ev())
    counts = active.journal.counts()
    state = {'approved': False}

    def reconcile(method, path, body):
        return 200, {'max_seq': counts['max_seq'], 'count': counts['count'], 'missing_seqs': [],
                     'last_row_hash': active.journal.digest()}

    def handback(method, path, body):
        if method == 'POST':
            return 201, {'handback_id': 'hb-1', 'state': 'PENDING'}
        if not state['approved']:
            return 200, {'state': 'PENDING'}
        receipt = signing.sign_document(SEED, 'k1', {
            'schema': 'mesflow.standby_handback_receipt/1', 'handback_id': 'hb-1', 'node_id': NODE,
            'station_code': 'ST1', 'approved_by': 'admin', 'last_row_hash': active.journal.digest()})
        if state.get('forge'):
            receipt['approved_by'] = 'mallory'
        return 200, {'state': 'APPROVED', 'receipt': receipt}
    main.routes = {'/api/standby/v1/reconcile': reconcile, '/api/standby/v1/handback': handback}
    active.request_handback('ST1', 'totruong')
    assert active.mode('ST1') == 'HANDBACK_REQUESTED'
    with pytest.raises(StandbyError) as e:                      # no writes once handback is requested
        active.record_event(ev(emp='WF|EMP|E002'))
    assert e.value.code == 'STANDBY_NOT_ACTIVE'
    assert active.poll_handback('ST1') == {'state': 'PENDING'}   # no automatic failback
    state.update(approved=True, forge=True)
    assert active.poll_handback('ST1') == {'state': 'RECEIPT_INVALID'}
    state['forge'] = False
    assert active.poll_handback('ST1')['mode'] == 'NORMAL'
    assert active.mode('ST1') == 'NORMAL'


def test_handback_refused_when_main_is_missing_events(active, main):
    active.record_event(ev())
    main.routes = {'/api/standby/v1/reconcile': lambda m, p, b: (200, {'max_seq': 0, 'count': 0, 'missing_seqs': [1]})}
    with pytest.raises(StandbyError) as e:
        active.request_handback('ST1', 'totruong')
    assert e.value.code == 'RECONCILE_MISMATCH'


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
