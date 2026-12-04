#!/usr/bin/env python3
"""DEV end-to-end for Local Standby: a real standby process against a real Main
container (standby/packaging/dev-main-stack.sh). Synthetic data only; never a
production URL, database or secret. Writes evidence JSON lines to --out.

Scenarios: normal mode (read-only cache, no standby writes, online path
unchanged), refusal while Main is healthy, Main crash, DB failure probe,
manual activation, START/FINISH/QC/stale/provisional rules, client lost ACK,
power loss (kill -9 mid-burst), disk-full fail closed, drain -> freeze
(high-water mark), Main schema rollback with the outbox kept, import with a
dropped ACK (lossy proxy) into STAGING ONLY, four-eyes batch decision on a
previewed manifest (activator refused, lost decision ACK idempotent),
partition conflict reviewed, reconciliation to the frozen mark, approved
handback (no auto failback), no double count.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import requests

HERE = Path(__file__).resolve().parents[1]
EVIDENCE: list[dict] = []
FAILS: list[str] = []


def log(step, ok, **detail):
    rec = {'t': time.strftime('%H:%M:%S'), 'step': step, 'ok': bool(ok), **detail}
    EVIDENCE.append(rec)
    print(('PASS ' if ok else 'FAIL ') + step + ' ' + json.dumps(detail, ensure_ascii=False, default=str)[:300], flush=True)
    if not ok:
        FAILS.append(step)


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


def psql(container, sql):
    out = subprocess.run(['docker', 'exec', '-i', container, 'psql', '-U', 'mesflow_test', '-d', 'mesflow_test', '-tAX',
                          '-v', 'ON_ERROR_STOP=1', '-c', sql], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise RuntimeError(out.stderr[-500:])
    return out.stdout.strip()


class LossyProxy:
    """Forwards to Main; can swallow the response of the next N import calls
    after Main has processed them (the classic lost-ACK)."""

    def __init__(self, upstream):
        self.upstream = urlparse(upstream)
        self.drop_next_imports = 0
        self.forwarded_imports = 0
        proxy = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0)) if self.command == 'POST' else None
                try:
                    c = http.client.HTTPConnection(proxy.upstream.hostname, proxy.upstream.port, timeout=30)
                    hdrs = {k: v for k, v in self.headers.items() if k.lower() not in ('host', 'content-length')}
                    c.request(self.command, self.path, body=body, headers=hdrs)
                    r = c.getresponse(); data = r.read()
                except OSError:
                    self.send_response(502); self.send_header('Content-Length', '0'); self.end_headers(); return
                if self.path.startswith('/api/standby/v1/import'):
                    proxy.forwarded_imports += 1
                    if proxy.drop_next_imports > 0:
                        proxy.drop_next_imports -= 1
                        self.close_connection = True
                        self.connection.shutdown(socket.SHUT_RDWR)  # Main committed; caller never hears back
                        return
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in ('transfer-encoding', 'connection', 'content-length'):
                        self.send_header(k, v)
                self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

            do_GET = do_POST = _do

        self.port = free_port()
        self.httpd = ThreadingHTTPServer(('127.0.0.1', self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


class Standby:
    def __init__(self, workdir: Path, cfg: dict):
        self.workdir, self.cfg = workdir, cfg
        self.port = cfg['port']
        self.base = f'http://127.0.0.1:{self.port}'
        self.proc = None

    def write_cfg(self, **over):
        cfg = {**self.cfg, **over}
        (self.workdir / 'config.json').write_text(json.dumps(cfg))

    def start(self, **over):
        self.write_cfg(**over)
        env = {**os.environ, 'PYTHONPATH': str(HERE), 'MESFLOW_STANDBY_CONFIG': str(self.workdir / 'config.json')}
        self.proc = subprocess.Popen([sys.executable, '-m', 'mesflow_standby', 'serve'], cwd=str(HERE), env=env,
                                     stdout=open(self.workdir / 'standby.log', 'ab'), stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                requests.get(self.base + '/standby/v1/health', timeout=1); return
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError('standby did not start')

    def kill9(self):
        self.proc.kill(); self.proc.wait()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate(); self.proc.wait(10)

    def post(self, path, body, **kw):
        return requests.post(self.base + path, json=body, timeout=kw.get('timeout', 30),
                             headers={'X-Standby-Client': 'kiosk', 'Origin': self.base})

    def get(self, path):
        return requests.get(self.base + path, timeout=10).json()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api', required=True); ap.add_argument('--strict', required=True)
    ap.add_argument('--prefix', required=True); ap.add_argument('--state', required=True)
    ap.add_argument('--out', required=True); ap.add_argument('--burst', type=int, default=120)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    state = Path(a.state)
    pw = (state / 'admin.pw').read_text().strip()
    seed_hex = (state / 'signing.hex').read_text().strip()
    sys.path.insert(0, str(HERE.parent / 'app'))
    from mesflow.domain import standby_signing                       # only to derive the PUBLIC key
    pub = standby_signing.public_key(bytes.fromhex(seed_hex)).hex()
    pg, apic = f'{a.prefix}-pg', f'{a.prefix}-api'
    sfx = uuid.uuid4().hex[:8]

    adm = requests.Session()
    assert adm.post(a.api + '/api/auth/login', json={'username': 'admin', 'password': pw}, timeout=10).ok
    # ---- synthetic factory: station, 1 PO IN_PROGRESS, OP-A startable, OP-QC with an open QC inspection
    st_id = psql(pg, f"INSERT INTO stations(code,name,workshop,production_line) VALUES('SB-{sfx}','Standby DEV','DEV','DEV') RETURNING id").split()[0]
    po = psql(pg, f"INSERT INTO production_orders(code,product,planned_quantity,status) VALUES('SB-PO-{sfx}','DEV',100000,'IN_PROGRESS') RETURNING id").split()[0]
    part = psql(pg, f"INSERT INTO parts(production_order_id,code,name) VALUES({po},'SB-PART-{sfx}','DEV part') RETURNING id").split()[0]
    op_a = psql(pg, f"INSERT INTO operations(production_order_id,part_id,code,name,status,qr) VALUES({po},{part},'SB-OPA-{sfx}','Cắt','IN_PROGRESS','WF|OP|SB-OPA-{sfx}') RETURNING id").split()[0]
    op_q = psql(pg, f"INSERT INTO operations(production_order_id,part_id,code,name,status,qr) VALUES({po},{part},'SB-OPQ-{sfx}','Chờ QC','IN_PROGRESS','WF|OP|SB-OPQ-{sfx}') RETURNING id").split()[0]
    n_emp = a.burst + 10
    psql(pg, f"INSERT INTO employees(employee_no,name,department,position,qr) SELECT 'SB{sfx}-'||g,'NV '||g,'DEV','W','WF|EMP|SB{sfx}-'||g FROM generate_series(1,{n_emp}) g")
    emp = lambda i: f'WF|EMP|SB{sfx}-{i}'
    emp_id = lambda i: int(psql(pg, f"SELECT id FROM employees WHERE employee_no='SB{sfx}-{i}'"))
    # an open online session for employee 4 (Main-side state the standby cannot know the fate of)
    r = adm.post(a.api + '/api/work-sessions/start', json={'request_id': str(uuid.uuid4()), 'employee_id': emp_id(4),
                                                          'operation_id': int(op_a), 'station_id': int(st_id)}, timeout=30)
    assert r.status_code in (200, 201), r.text
    ws_id = int(psql(pg, f"SELECT id FROM work_sessions WHERE employee_id={emp_id(4)} AND status='OPEN'"))
    psql(pg, f"INSERT INTO qc_inspections(session_id,operation_id,status) VALUES({ws_id},{op_q},'OPEN')")
    # supervisor (tổ trưởng) who sets their own standby PIN while Main is up
    sup = f'sb_totruong_{sfx}'
    r = adm.post(a.api + '/api/users', json={'username': sup, 'display_name': 'Tổ trưởng DEV', 'role': 'supervisor',
                                            'password': 'Sup-' + sfx + '-Pw!9'}, timeout=10)
    assert r.status_code in (200, 201), r.text
    sups = requests.Session()
    assert sups.post(a.api + '/api/auth/login', json={'username': sup, 'password': 'Sup-' + sfx + '-Pw!9'}, timeout=10).ok
    assert sups.post(a.api + '/api/standby/v1/activator-pin', json={'pin': 'pin-' + sfx}, timeout=60).ok
    node = f'laptop-{sfx}'
    r = adm.post(a.api + '/api/standby/v1/admin/nodes', json={'node_id': node, 'name': 'DEV laptop'}, timeout=10)
    token = r.json()['node']['token']
    tok = out / 'node.token'; tok.write_text(token); os.chmod(tok, 0o600)
    g = adm.post(a.api + '/api/standby/v1/admin/grants', json={'node_id': node, 'station_id': int(st_id)}, timeout=10).json()['grant']
    log('setup', True, station=f'SB-{sfx}', node=node, epoch=g['epoch'], employees=n_emp)

    proxy = LossyProxy(a.api)
    wd = out / 'node'; wd.mkdir(exist_ok=True)
    sb = Standby(wd, {'data_dir': str(wd / 'data'), 'port': free_port(), 'main_base_url': f'http://127.0.0.1:{proxy.port}',
                      'node_id': node, 'node_token_file': str(tok), 'site_id': 'SITE-DEV', 'trusted_keys': {'dev-k1': pub},
                      'min_free_mb': 50, 'snapshot_poll_s': 3600, 'backup_dir': str(wd / 'backup'), 'main_probe_timeout_s': 3})
    sb.start()
    counts_sql = "SELECT (SELECT count(*) FROM work_sessions)||','||(SELECT count(*) FROM kiosk_client_events)||','||(SELECT count(*) FROM standby_import_events)||','||(SELECT count(*) FROM audit_logs)||','||(SELECT count(*) FROM kiosk_idempotency)"

    # ---------------------------------------------------------------- NORMAL
    before = psql(pg, counts_sql)
    refresh = [sb.post('/standby/v1/snapshot/refresh', {}).json() for _ in range(3)]
    after = psql(pg, counts_sql)
    log('normal.snapshot_read_only_cache', refresh[0].get('accepted') and before == after,
        refreshes=[x.get('code') or x.get('version') for x in refresh], main_counts_before=before, main_counts_after=after)
    r = sb.post('/standby/v1/events', {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'SB-{sfx}',
                                        'employee_qr': emp(1), 'operation_qr': f'WF|OP|SB-OPA-{sfx}', 'source': 'USB_HID'})
    log('normal.no_standby_writes', r.status_code == 409 and r.json()['code'] == 'STANDBY_NOT_ACTIVE',
        http=r.status_code, journal=sb.get('/standby/v1/status')['journal']['count'])
    # normal online path, flag ON vs flag OFF (strict) API: same behaviour
    for label, base in (('flag_on', a.api), ('flag_off', a.strict)):
        s = requests.Session(); s.post(base + '/api/auth/login', json={'username': 'admin', 'password': pw}, timeout=10)
        i = 5 if label == 'flag_on' else 6
        st = s.post(base + '/api/work-sessions/start', json={'request_id': str(uuid.uuid4()), 'employee_id': emp_id(i),
                                                            'operation_id': int(op_a), 'station_id': int(st_id)}, timeout=30)
        sid = st.json()['session']['id']
        fin = s.post(base + f'/api/work-sessions/{sid}/finish', json={'request_id': str(uuid.uuid4()), 'good_qty': 3}, timeout=30)
        log(f'normal.online_path_unchanged.{label}', st.status_code == 201 and fin.status_code == 200,
            start=st.status_code, finish=fin.status_code)
    log('normal.flag_off_404', requests.get(a.strict + '/api/standby/v1/snapshot', headers={'Authorization': 'Bearer ' + token},
                                            timeout=10).status_code == 404)

    act = {'station_code': f'SB-{sfx}', 'username': sup, 'pin': 'pin-' + sfx, 'reason': 'DEV drill: Main stopped',
           'second_path': 'PHONE_4G', 'second_path_note': 'DEV drill: 4G phone also fails'}
    r = sb.post('/standby/v1/emergency/activate', act)
    log('activation.refused_while_main_healthy', r.status_code == 409 and r.json()['code'] == 'MAIN_REACHABLE', http=r.status_code)

    # ------------------------------------------------------------ DB failure
    subprocess.run(['docker', 'pause', pg], capture_output=True, timeout=60)      # DB hangs (keeps its IP)
    try:
        probe = requests.get(f'http://127.0.0.1:{proxy.port}/api/system/ready', timeout=15)
        db_down = probe.status_code != 200 or probe.json().get('status') != 'ready'
        detail = probe.status_code
    except requests.RequestException as exc:
        db_down, detail = True, type(exc).__name__
    log('fault.db_down_main_not_ready', db_down, probe=detail)
    subprocess.run(['docker', 'unpause', pg], capture_output=True, timeout=60); time.sleep(3)

    # ------------------------------------------------------------ Main crash
    subprocess.run(['docker', 'stop', apic], capture_output=True, timeout=60)
    no_second = {k: v for k, v in act.items() if not k.startswith('second_path')}
    r = sb.post('/standby/v1/emergency/activate', no_second)
    log('activation.f5_second_path_required', r.status_code == 409 and r.json()['code'] == 'SECOND_PATH_UNVERIFIED',
        http=r.status_code)
    r = sb.post('/standby/v1/emergency/activate', {**act, 'pin': 'wrong-pin-x'})
    log('activation.wrong_pin_refused', r.status_code == 403 and r.json()['code'] == 'PIN_INVALID')
    r = sb.post('/standby/v1/emergency/activate', act)
    j = r.json()
    log('activation.main_down_supervisor', r.status_code == 200 and j['ownership'] == 'VERIFIED' and j['epoch'] == g['epoch'],
        ownership=j.get('ownership'), epoch=j.get('epoch'), probe=j.get('main_probe'))
    r = sb.post('/standby/v1/emergency/activate', act)
    log('activation.single_writer', r.status_code == 409 and r.json()['code'] == 'ALREADY_ACTIVE')

    def event(kind, **kw):
        body = {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': f'SB-{sfx}', 'source': 'USB_HID',
                'client_time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), **kw}
        return body, sb.post('/standby/v1/events', body).json()

    b1, s1 = event('START', employee_qr=emp(1), operation_qr=f'WF|OP|SB-OPA-{sfx}')
    s1b = sb.post('/standby/v1/events', b1).json()
    log('emergency.start_confirmed_and_lost_ack_resend', s1['status'] == 'CONFIRMED_LOCAL' and s1b['duplicate'] and s1b['seq'] == s1['seq'],
        status=s1['status'], seq=s1['seq'])
    _, sq = event('START', employee_qr=emp(2), operation_qr=f'WF|OP|SB-OPQ-{sfx}')
    log('emergency.qc_hold_refused', sq['status'] == 'REJECTED' and sq['reasons'] == ['QC_HOLD'], reasons=sq['reasons'])
    _, s4 = event('START', employee_qr=emp(4), operation_qr=f'WF|OP|SB-OPA-{sfx}')
    log('emergency.main_session_unknown_provisional', s4['status'] == 'PROVISIONAL', reasons=s4['reasons'])
    _, f1 = event('FINISH', local_session_key=s1['session_key'], good_qty=7, defect_qty=1, rework_qty=0)
    log('emergency.finish_confirmed', f1['status'] == 'CONFIRMED_LOCAL')
    _, unk = event('START', employee_qr='WF|EMP|NOBODY', operation_qr=f'WF|OP|SB-OPA-{sfx}')
    log('emergency.unknown_employee_refused', unk['status'] == 'REJECTED' and unk['reasons'] == ['EMPLOYEE_UNKNOWN'])

    # ----------------------------------------------------- power loss (kill -9)
    acked, lock = [], threading.Lock()
    stop = threading.Event()

    def burst():
        i = 10
        body = None
        while not stop.is_set() and i < 10 + a.burst:
            # a new UUID only for a NEW event; after a dropped connection the SAME body is resent
            body = body or {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'SB-{sfx}', 'source': 'CAMERA',
                            'employee_qr': emp(i), 'operation_qr': f'WF|OPID|{op_a}'}
            try:
                r = sb.post('/standby/v1/events', body, timeout=5)
                if r.ok and r.json().get('committed'):
                    with lock:
                        acked.append(r.json()['event_id'])
                    i += 1
                    body = None
            except requests.RequestException:
                time.sleep(0.2)                                    # service down: keep the event, retry it
    t = threading.Thread(target=burst); t.start()
    while len(acked) < a.burst // 2:
        time.sleep(0.01)
    sb.kill9()
    n_before_restart = len(acked)
    time.sleep(1); sb.start()
    t.join(timeout=120); stop.set()
    v = subprocess.run([sys.executable, '-m', 'mesflow_standby', 'verify'], cwd=str(HERE), capture_output=True, text=True,
                       env={**os.environ, 'PYTHONPATH': str(HERE), 'MESFLOW_STANDBY_CONFIG': str(wd / 'config.json')})
    import sqlite3
    con = sqlite3.connect(f"file:{wd / 'data' / 'standby.sqlite3'}?mode=ro", uri=True)
    stored = {r[0] for r in con.execute('SELECT event_id FROM events')}
    con.close()
    log('fault.power_loss_kill9_no_acked_event_lost', set(acked) <= stored and v.returncode == 0,
        acked=len(acked), acked_before_kill=n_before_restart, stored=len(stored), verify=v.stdout.strip()[:120])

    # ------------------------------------------------------------- disk full
    sb.stop(); sb.start(min_free_mb=10 ** 9)
    h = requests.get(sb.base + '/standby/v1/health', timeout=5)
    _, df = event('FINISH', local_session_key=s4['session_key'], good_qty=1)
    r = sb.post('/standby/v1/events', {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'SB-{sfx}',
                                        'employee_qr': emp(3), 'operation_qr': f'WF|OPID|{op_a}', 'source': 'MANUAL'})
    log('fault.disk_full_fail_closed', r.status_code == 507 and r.json()['code'] == 'JOURNAL_READ_ONLY',
        http=r.status_code, health_after_trip=requests.get(sb.base + '/standby/v1/health', timeout=5).status_code)
    sb.stop(); sb.start()
    log('fault.disk_full_recovers_after_space_freed', requests.get(sb.base + '/standby/v1/health', timeout=5).status_code == 200)
    bk = sb.post('/standby/v1/backup', {}).json()
    log('backup.online_backup_verified', bool(bk.get('sha256')) and bk.get('events', 0) > 0, events=bk.get('events'))
    journal_before = sb.get('/standby/v1/status')['journal']

    # ------------------------------------------- Main back: drain, then freeze (high-water mark)
    subprocess.run(['docker', 'start', apic], capture_output=True, timeout=60)
    ip = subprocess.run(['docker', 'inspect', '-f', '{{.NetworkSettings.Networks.bridge.IPAddress}}', apic],
                        capture_output=True, text=True).stdout.strip()
    a.api = f'http://{ip}:8080'; proxy.upstream = urlparse(a.api)          # a restart may move the container IP
    for _ in range(60):
        try:
            if requests.get(a.api + '/api/system/ready', timeout=2).ok:
                break
        except requests.RequestException:
            pass
        time.sleep(2)
    mode = sb.get(f'/standby/v1/mode?station_code=SB-{sfx}')['mode']
    log('recovery.main_healthy_no_auto_failback', mode == 'EMERGENCY', mode=mode)
    r = sb.post('/standby/v1/handback/request', {'station_code': f'SB-{sfx}', 'actor': sup})
    log('handback.refused_before_freeze', r.status_code == 409 and r.json()['code'] == 'NOT_FROZEN')
    drn = {k: act[k] for k in ('station_code', 'username', 'pin')}
    r = sb.post('/standby/v1/emergency/drain', {**drn, 'reason': 'DEV drill: Main recovered'})
    open_n = len(r.json().get('open_sessions') or [])
    log('drain.started', r.status_code == 200 and r.json()['status'] == 'DRAINING' and open_n >= 1, open_sessions=open_n)
    rr = sb.post('/standby/v1/events', {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'SB-{sfx}',
                                         'employee_qr': emp(3), 'operation_qr': f'WF|OPID|{op_a}', 'source': 'MANUAL'})
    log('drain.no_new_start', rr.status_code == 409 and rr.json()['code'] == 'DRAINING_NO_NEW_START')
    r = sb.post('/standby/v1/emergency/freeze', {**drn, 'reason': 'DEV drill: carry burst sessions over to Main'})
    fz = r.json()
    log('drain.freeze_high_water_mark', r.status_code == 200 and fz['status'] == 'FROZEN' and len(fz['carried_over']) == open_n,
        hwm_seq=fz.get('hwm_seq'), carried_over=len(fz.get('carried_over') or []))
    rr = sb.post('/standby/v1/events', {'event_id': str(uuid.uuid4()), 'event_type': 'FINISH', 'station_code': f'SB-{sfx}',
                                         'local_session_key': fz['carried_over'][0], 'good_qty': 1, 'source': 'MANUAL'})
    log('freeze.no_event_after_mark', rr.status_code == 409 and sb.get('/standby/v1/status')['journal']['max_seq'] == fz['hwm_seq'])
    journal_before = sb.get('/standby/v1/status')['journal']

    # ------------------------------------------- Main schema rollback (I7): guard, backup, archive, restore
    counts_q = ("SELECT string_agg(t||'='||n, ',' ORDER BY t) FROM (SELECT 'nodes' t, count(*) n FROM standby_nodes UNION ALL "
                "SELECT 'grants', count(*) FROM standby_station_grants UNION ALL SELECT 'activators', count(*) FROM standby_activators) x")
    rows_before = psql(pg, counts_q)
    down = subprocess.run(['docker', 'exec', apic, 'sh', '-c', 'cd /app && alembic downgrade 0063_kiosk_device_details'],
                          capture_output=True, text=True, timeout=120)
    log('rollback.guard_refuses_nonempty_downgrade', down.returncode != 0 and 'refusing to drop Local Standby data' in down.stderr
        and psql(pg, 'SELECT version_num FROM alembic_version') == '0064_local_standby' and psql(pg, counts_q) == rows_before,
        rc=down.returncode, rows=rows_before)
    dump = subprocess.run(['docker', 'exec', pg, 'sh', '-c', "pg_dump -U mesflow_test -d mesflow_test -Fc -t 'standby_*' -f /tmp/standby.dump "
                           "&& pg_restore -l /tmp/standby.dump | grep -c 'TABLE DATA public standby_'"],
                          capture_output=True, text=True, timeout=120)
    log('rollback.backup_verified', dump.returncode == 0 and dump.stdout.strip() == '8', tables_in_dump=dump.stdout.strip())
    down = subprocess.run(['docker', 'exec', '-e', 'MESFLOW_STANDBY_DOWNGRADE=archive', apic, 'sh', '-c',
                           'cd /app && alembic downgrade 0063_kiosk_device_details'], capture_output=True, text=True, timeout=120)
    archive = psql(pg, "SELECT COALESCE(max(nspname),'') FROM pg_namespace WHERE nspname LIKE 'standby_archive_%'")
    up1 = sb.post('/standby/v1/sync/upload', {}).json()
    journal_mid = sb.get('/standby/v1/status')['journal']
    log('rollback.archived_downgrade_outbox_kept', down.returncode == 0 and archive and
        psql(pg, 'SELECT version_num FROM alembic_version') == '0063_kiosk_device_details' and up1.get('error') and
        journal_mid['by_sync_state'].get('PENDING') == journal_before['count'],
        downgrade_rc=down.returncode, archive=archive, upload=up1.get('error'), pending=journal_mid['by_sync_state'])
    upg = subprocess.run(['docker', 'exec', apic, 'sh', '-c', 'cd /app && alembic upgrade head'], capture_output=True, text=True, timeout=120)
    log('rollback.reupgrade', upg.returncode == 0, rc=upg.returncode, err=upg.stderr[-200:])
    sql = (HERE / 'packaging' / 'restore-standby-archive.sql').read_text()
    rst = subprocess.run(['docker', 'exec', '-i', pg, 'psql', '-U', 'mesflow_test', '-d', 'mesflow_test', '-v', 'ON_ERROR_STOP=1',
                          '-v', f'archive={archive}', '-f', '-'], input=sql, capture_output=True, text=True, timeout=120)
    log('rollback.archive_restored_same_rows', rst.returncode == 0 and psql(pg, counts_q) == rows_before and
        psql(pg, "SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'standby_archive_%'") == '0',
        rc=rst.returncode, rows=psql(pg, counts_q), err=rst.stderr[-300:])
    sups.post(a.api + '/api/auth/login', json={'username': sup, 'password': 'Sup-' + sfx + '-Pw!9'}, timeout=10)
    adm.post(a.api + '/api/auth/login', json={'username': 'admin', 'password': pw}, timeout=10)

    # ------------------------------------------- import with a dropped ACK: STAGING ONLY
    standby_rows = f"SELECT count(*) FROM work_sessions WHERE station_id={st_id} AND device_uuid='STANDBY:{node}'"
    biz_before = psql(pg, "SELECT (SELECT count(*) FROM work_sessions)||','||(SELECT count(*) FROM kiosk_idempotency)")
    proxy.drop_next_imports = 1
    up2 = sb.post('/standby/v1/sync/upload', {}, timeout=600).json()
    up3 = sb.post('/standby/v1/sync/upload', {}, timeout=600).json()
    jn = sb.get('/standby/v1/status')
    ledger = psql(pg, f"SELECT state||':'||count(*) FROM standby_import_events WHERE node_id='{node}' GROUP BY state ORDER BY 1").split()
    log('import.lost_ack_resend_idempotent', up2.get('error') == 'NO_RESPONSE' or proxy.forwarded_imports >= 2,
        first=up2, second=up3, node_states=jn['journal']['by_sync_state'], main_ledger=ledger)
    biz_after = psql(pg, "SELECT (SELECT count(*) FROM work_sessions)||','||(SELECT count(*) FROM kiosk_idempotency)")
    log('import.staging_only_no_business_write', biz_before == biz_after and psql(pg, standby_rows) == '0'
        and 'APPLIED' not in jn['journal']['by_sync_state'],
        business_before=biz_before, business_after=biz_after, node_sync=jn['sync'])
    rec = sb.post('/standby/v1/sync/reconcile', {}).json()
    log('reconcile.journal_equals_main_ledger', rec.get('ok') is True, main=rec.get('main', {}).get('by_state'),
        local_count=rec.get('local', {}).get('count'))

    # ------------------------------------------- four-eyes decisions on a previewed manifest
    mgr_name = f'sb_quanly_{sfx}'
    r = adm.post(a.api + '/api/users', json={'username': mgr_name, 'display_name': 'Quản lý DEV', 'role': 'manager',
                                            'password': 'Mgr-' + sfx + '-Pw!9'}, timeout=10)
    mgr = requests.Session()
    assert mgr.post(a.api + '/api/auth/login', json={'username': mgr_name, 'password': 'Mgr-' + sfx + '-Pw!9'}, timeout=10).ok
    q = {'node_id': node, 'station_code': f'SB-{sfx}', 'action': 'apply'}
    pv = mgr.get(a.api + '/api/standby/v1/admin/preview', params=q, timeout=60).json()
    clean = pv['clean']
    pv = mgr.get(a.api + '/api/standby/v1/admin/preview', params={**q, 'event_ids': ','.join(clean)}, timeout=60).json()
    body = {'decision_id': str(uuid.uuid4()), 'node_id': node, 'station_code': f'SB-{sfx}', 'action': 'apply',
            'event_ids': clean, 'manifest_sha256': pv['manifest_sha256'], 'note': ''}
    r = sups.post(a.api + '/api/standby/v1/admin/decisions', json=body, timeout=60)
    log('decision.activator_refused', r.status_code == 403, http=r.status_code)
    r1 = mgr.post(a.api + '/api/standby/v1/admin/decisions', json=body, timeout=600)
    r2 = mgr.post(a.api + '/api/standby/v1/admin/decisions', json=body, timeout=600)     # response "lost": same id again
    res = r1.json().get('results') or []
    log('decision.second_person_applies_clean_batch', r1.status_code == 200 and {x['state'] for x in res} == {'APPLIED'},
        http=r1.status_code, events=len(res), states=sorted({x['state'] for x in res}))
    log('decision.lost_ack_idempotent', r2.status_code == 200 and r2.json().get('duplicate') is True)
    review = mgr.get(a.api + '/api/standby/v1/admin/preview', params=q, timeout=60).json()
    flagged = review['needs_review'] + review['hard']
    tried = mgr.post(a.api + '/api/standby/v1/admin/decisions', json={
        'decision_id': str(uuid.uuid4()), 'node_id': node, 'station_code': f'SB-{sfx}', 'action': 'apply',
        'event_ids': review['needs_review'], 'note': 'DEV drill: try to apply flagged events',
        'manifest_sha256': mgr.get(a.api + '/api/standby/v1/admin/preview',
                                   params={**q, 'event_ids': ','.join(review['needs_review'])}, timeout=60).json()['manifest_sha256']},
        timeout=120).json() if review['needs_review'] else {'results': []}
    left = mgr.get(a.api + '/api/standby/v1/admin/preview', params={**q, 'action': 'discard'}, timeout=60).json()
    disc = mgr.post(a.api + '/api/standby/v1/admin/decisions', json={
        'decision_id': str(uuid.uuid4()), 'node_id': node, 'station_code': f'SB-{sfx}', 'action': 'discard',
        'event_ids': left['event_ids'], 'manifest_sha256': left['manifest_sha256'],
        'note': 'reviewed with supervisor: duplicate of online work'}, timeout=120) if left['event_ids'] else None
    log('decision.flagged_reviewed_then_discarded', len(flagged) >= 1 and (disc is None or disc.status_code == 200),
        flagged=[(e['event_type'], e['review'] + e['live']) for e in review['events']],
        apply_attempt=sorted({x['state'] + ':' + x['reason_code'][:40] for x in tried['results']}),
        discarded=len(left['event_ids']))
    good = int(psql(pg, f"SELECT COALESCE(sum(good_qty),0) FROM work_sessions WHERE station_id={st_id} AND device_uuid='STANDBY:{node}'") or 0)
    n_sessions = int(psql(pg, standby_rows))
    up4 = sb.post('/standby/v1/sync/upload', {}).json()
    good2 = int(psql(pg, f"SELECT COALESCE(sum(good_qty),0) FROM work_sessions WHERE station_id={st_id} AND device_uuid='STANDBY:{node}'") or 0)
    log('import.no_double_count', good == 7 and good2 == good and n_sessions == 1 + len(acked),
        good_qty=good, after_reupload=good2, sessions=n_sessions, expected_sessions=1 + len(acked), reupload=up4)
    led = sb.post('/standby/v1/sync/ledger', {}).json()
    sync = sb.get('/standby/v1/status')['sync']
    log('node.learns_official_state_from_ledger', led.get('ok') and 'APPLIED' in sync and 'STAGED' not in sync,
        sync={k: v['count'] for k, v in sync.items()})

    # ------------------------------------------- handback (frozen mark, second person, never automatic)
    r = sb.post('/standby/v1/handback/request', {'station_code': f'SB-{sfx}', 'actor': sup})
    hid = r.json().get('handback_id')
    log('handback.requested_at_frozen_mark', r.status_code == 200 and hid, http=r.status_code, body=r.json())
    r = sups.post(a.api + f'/api/standby/v1/admin/handbacks/{hid}/approve', json={}, timeout=30)
    log('handback.activator_cannot_approve', r.status_code == 403, http=r.status_code)
    poll = sb.post('/standby/v1/handback/poll', {'station_code': f'SB-{sfx}'}).json()
    log('handback.no_auto_failback', poll.get('state') == 'PENDING' and sb.get(f'/standby/v1/mode?station_code=SB-{sfx}')['mode'] == 'HANDBACK_REQUESTED')
    # a SECOND distinct real account approves the handback (password login, no auto-login)
    mgr2_name = f'sb_quanly2_{sfx}'
    r = adm.post(a.api + '/api/users', json={'username': mgr2_name, 'display_name': 'Quản lý DEV 2', 'role': 'manager',
                                            'password': 'Mgr2-' + sfx + '-Pw!9'}, timeout=10)
    assert r.status_code in (200, 201), r.text
    mgr2 = requests.Session()
    assert mgr2.post(a.api + '/api/auth/login', json={'username': mgr2_name, 'password': 'Mgr2-' + sfx + '-Pw!9'}, timeout=10).ok
    r = mgr2.post(a.api + f'/api/standby/v1/admin/handbacks/{hid}/approve', json={'note': 'DEV drill reconciled'}, timeout=30)
    log('handback.approved_by_second_person', r.status_code == 200 and r.json().get('grant_revoked'), http=r.status_code,
        msg=r.json().get('message'))
    who = psql(pg, f"""SELECT (SELECT string_agg(DISTINCT decided_by, ',') FROM standby_import_events WHERE node_id='{node}' AND state='APPLIED')
                         ||'|'||(SELECT string_agg(DISTINCT decided_by, ',') FROM standby_handbacks WHERE node_id='{node}' AND state='APPROVED')""")
    applied_by, approved_by = (who.split('|') + [''])[:2]
    log('four_eyes.distinct_real_accounts', applied_by == mgr_name and approved_by == mgr2_name and sup not in (applied_by, approved_by),
        activator=sup, applied_by=applied_by, handback_approved_by=approved_by)
    poll = sb.post('/standby/v1/handback/poll', {'station_code': f'SB-{sfx}'}).json()
    mode = sb.get(f'/standby/v1/mode?station_code=SB-{sfx}')['mode']
    log('handback.signed_receipt_back_to_normal', poll.get('state') == 'APPROVED' and mode == 'NORMAL', poll=poll, mode=mode)
    r = sb.post('/standby/v1/events', {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'SB-{sfx}',
                                        'employee_qr': emp(3), 'operation_qr': f'WF|OPID|{op_a}', 'source': 'MANUAL'})
    log('handback.normal_again_no_standby_writes', r.status_code == 409 and r.json()['code'] == 'STANDBY_NOT_ACTIVE')
    audit = psql(pg, f"SELECT action||':'||count(*) FROM standby_audit WHERE node_id='{node}' GROUP BY action ORDER BY 1").split()
    log('audit.server_side_trail', any(x.startswith('DECISION_APPLY') for x in audit) and any(x.startswith('HANDBACK_APPROVED') for x in audit),
        audit=audit)
    sb.stop()
    (out / 'evidence.json').write_text(json.dumps(EVIDENCE, ensure_ascii=False, indent=1, default=str))
    print(f'SUMMARY {len(EVIDENCE) - len(FAILS)}/{len(EVIDENCE)} passed; fails={FAILS}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
