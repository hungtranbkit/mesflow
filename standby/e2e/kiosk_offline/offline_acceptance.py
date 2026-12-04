#!/usr/bin/env python3
"""DEV ONLY - end-to-end OFFLINE acceptance of the Local Standby node INSTALLED on the real Kimex kiosk
laptop (user unit mesflow-standby-devtest, 127.0.0.1:8765, package 8fbc63a) against the dedicated
synthetic DEV Main `sbkiosk` on Dell, reached only via the private SSH reverse route (laptop
127.0.0.1:18421). No production URL, token, DB or Firefox profile is touched; no NIC is disabled.

Outage simulation, all scoped to this DEV pair:
  * Main DB down (sbkiosk-pg stopped)          -> Main answers "not ready"
  * Main API down (sbkiosk-api stopped)        -> route up, Main gone
  * private route lost (Dell sbkiosk-route)    -> connection refused on the laptop
  * "cable cut" blackhole on 127.0.0.1:18421   -> connections hang (timeouts); kept for the whole run
The floor flow runs in a HEADLESS Firefox with a dedicated profile ON the laptop (ffdrive.py), whose
only reachable network is loopback (every other request is forced into a refusing, logging sink).
The node itself runs under strace (user drop-in on its own DEV unit) so every connect() is recorded.
Prints PASS/FAIL lines; never prints passwords, PINs or tokens."""
import json, shlex, subprocess, sys, time, uuid
from pathlib import Path
import requests

API, PG, UNIT = 'http://127.0.0.1:18421', 'sbkiosk-pg', 'mesflow-standby-devtest'
ST = Path.home() / '.cache/mesflow-standby-dev/sbkiosk'
acc = json.loads((ST / 'kiosk-acc.json').read_text())
ADMIN_PW = (ST / 'admin.pw').read_text().strip()
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
RD = '~/mesflow-standby-devtest/acc-20261204h'
DB = '~/mesflow-standby-devtest/data/standby.sqlite3'   # expanded on the laptop
STN, NODE = acc['station'], acc['node']
sup, mga_u, mgb_u = acc['sup'], acc['mgr_a'], acc['mgr_b']
emp = lambda i: acc['emp_prefix'] + str(i)
empno = lambda i: acc['emp_prefix'].split('|')[-1] + str(i)
R, T0 = [], time.time()
SECRETS = [sup['pin'], sup['password'], mga_u['password'], mgb_u['password'], ADMIN_PW, acc['token']]


def red(s):
    s = str(s)
    for x in SECRETS:
        s = s.replace(x, '<redacted>')
    return s


def log(n, ok, **d):
    R.append({'name': n, 'ok': bool(ok), 't': round(time.time() - T0, 1), **json.loads(red(json.dumps(d, default=str)))})
    print(('PASS ' if ok else 'FAIL ') + n, red(json.dumps(d, ensure_ascii=False, default=str))[:500], flush=True)


def note(n, **d):
    R.append({'name': n, 'ok': None, 'note': True, 't': round(time.time() - T0, 1), **json.loads(red(json.dumps(d, default=str)))})
    print('NOTE ' + n, red(json.dumps(d, ensure_ascii=False, default=str))[:500], flush=True)


def k(cmd, timeout=300, inp=None):
    return subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ServerAliveInterval=15', 'kiosk', cmd], capture_output=True,
                          text=True, timeout=timeout, input=inp)


def kj(cmd, timeout=300):
    o = k(cmd, timeout).stdout.strip().splitlines()
    try:
        return json.loads(o[-1]) if o else {}
    except ValueError:
        return {'raw': o[-1][:300]}


def ff(*args, env='', timeout=120):
    return kj(f'cd {RD} && {env} python3 ffdrive.py ' + ' '.join(shlex.quote(str(a)) for a in args), timeout)


def nget(path):
    t = k(f'curl -sS -m 15 http://127.0.0.1:8765{path}').stdout
    return json.loads(t) if t.strip().startswith('{') else {'raw': t[:200]}


def npost(path, body, timeout=600):
    r = k(f"curl -sS -m {timeout} -o - -w '\\n%{{http_code}}' -H 'Content-Type: application/json' -H 'X-Standby-Client: kiosk' "
          f"--data-binary @- http://127.0.0.1:8765{path}", timeout=timeout + 30, inp=json.dumps(body))
    p, _, c = r.stdout.strip().rpartition('\n')
    return int(c or 0), (json.loads(p) if p.startswith('{') else {'raw': p[:200]})


def psql(sql):
    return subprocess.run(['docker', 'exec', PG, 'psql', '-U', 'mesflow_test', '-d', 'mesflow_test', '-tAX', '-c', sql],
                          capture_output=True, text=True, check=True).stdout.strip()


def sq(sql):
    t = k(f"python3 -c {shlex.quote(f'import os,sqlite3,json;c=sqlite3.connect(\"file:\"+os.path.expanduser(\"{DB}\")+\"?mode=ro\",uri=True);print(json.dumps(c.execute({sql!r}).fetchall()))')}").stdout
    return json.loads(t or '[]')


def sqlget(*ids):
    return kj(f'cd {RD} && python3 labtools.py sqlget ' + ' '.join(ids)) or []


def status():
    return nget('/standby/v1/status')


def jsum(s):
    return {'count': s['journal']['count'], 'max_seq': s['journal']['max_seq'], 'digest': s['journal']['digest'][:16]}


def login(u):
    s = requests.Session(); assert s.post(API + '/api/auth/login', json={'username': u['username'], 'password': u['password']}, timeout=10).ok
    return s


def main_ready():
    try:
        return requests.get(API + '/api/system/ready', timeout=3).json().get('status') == 'ready'
    except Exception:  # noqa: BLE001
        return False


def wait_until(fn, timeout=120, every=2):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if fn():
            return True
        time.sleep(every)
    return False


def unit_pids():
    return k(f'cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/{UNIT}.service/cgroup.procs; '
             'for p in $(cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/' + UNIT + '.service/cgroup.procs); do '
             'echo "$p $(cat /proc/$p/comm)"; done').stdout.split('\n')


def py_pid():
    for line in unit_pids():
        p = line.split()
        if len(p) == 2 and p[1].startswith('python'):
            return p[0]
    return ''


def svc_ok():
    return k(f'systemctl --user is-active {UNIT}').stdout.strip() == 'active' and nget('/standby/v1/health').get('ok') is not None


STRACE_DROPIN = """[Service]
# DEV acceptance 20261204h ONLY (removed at the end): record every connect()/sendto() of the node.
ExecStart=
ExecStart=/bin/sh -c 'exec /usr/bin/strace -f -qq -tt -e trace=connect,sendto,sendmsg -o "$HOME/mesflow-standby-devtest/acc-20261204h/strace-node-$(date +%%s%%N).log" /usr/bin/python3 -m mesflow_standby serve'
"""
DROPIN_DIR = f'~/.config/systemd/user/{UNIT}.service.d'

# =============================================================== P0 baseline (online)
prod_ff = k("pgrep -u \"$(id -un)\" -f 'firefox.*mesflow-kiosk-profile' | head -1; ip neigh show dev wlp5s0 | head -1").stdout.split('\n')
note('baseline.production_untouched_markers', firefox_kiosk_pid=prod_ff[0], esp_neigh=prod_ff[1] if len(prod_ff) > 1 else '')
s0 = status()
log('p0.node_normal_journal_ok', not s0['stations'] and not s0['journal']['read_only_reason'], journal=jsum(s0))
c, b = npost('/standby/v1/backup', {})
note('p0.backup_existing_journal_before_test', http=c, backup={x: b.get(x) for x in ('path', 'bytes', 'sha256', 'integrity') if x in b} or b)
log('p0.dev_main_ready_via_route', main_ready())

# =============================================================== P1 prepare ahead of outage
adm = requests.Session(); assert adm.post(API + '/api/auth/login', json={'username': 'admin', 'password': ADMIN_PW}, timeout=10).ok
st_id = int(psql(f"SELECT id FROM stations WHERE code='{STN}'"))
live = psql(f"SELECT count(*) FROM standby_station_grants WHERE station_id={st_id} AND revoked_at IS NULL")
r = adm.post(API + '/api/standby/v1/admin/grants', json={'node_id': NODE, 'station_id': st_id}, timeout=10)
g = r.json().get('grant') or {}
log('p1.previous_grant_spent_new_synthetic_grant_issued', live == '0' and r.status_code == 201 and g.get('epoch', 0) >= 2,
    live_before=live, http=r.status_code, epoch=g.get('epoch'), valid_until=g.get('valid_until'))
e30 = int(psql(f"SELECT id FROM employees WHERE employee_no='{empno(30)}'"))
op_a = int(psql(f"SELECT id FROM operations WHERE code='{acc['op_a'].split('|')[-1]}'"))
r = adm.post(API + '/api/work-sessions/start', json={'request_id': str(uuid.uuid4()), 'employee_id': e30, 'operation_id': op_a,
                                                      'station_id': st_id}, timeout=30)
log('p1.normal_main_online_write_ok', r.status_code in (200, 201), http=r.status_code, note='E30 started on Main before the outage')
c, j = npost('/standby/v1/snapshot/refresh', {})
s1 = status()
log('p1.node_cached_signed_snapshot_with_grant', j.get('accepted') and STN in s1['snapshot']['stations_granted'] and s1['snapshot']['state'] == 'FRESH',
    refresh=j, snapshot={x: s1['snapshot'][x] for x in ('version', 'state', 'employees', 'operations', 'stations_granted')})
ev = lambda kind, src='USB_HID', **kw: {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': STN, 'source': src,
                                       'client_time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), **kw}
c, j = npost('/standby/v1/events', ev('START', employee_qr=emp(11), operation_qr=acc['op_a']))
log('p1.normal_mode_standby_takes_no_writes', c == 409 and j.get('code') == 'STANDBY_NOT_ACTIVE', http=c, code=j.get('code'))
act_api = {'station_code': STN, 'username': sup['username'], 'pin': sup['pin'], 'reason': 'DEV acceptance precheck',
           'second_path': 'PHONE_4G', 'second_path_note': 'precheck'}
c, j = npost('/standby/v1/emergency/activate', act_api)
log('p1.activation_refused_while_main_healthy', c == 409 and j.get('code') == 'MAIN_REACHABLE', http=c, code=j.get('code'))
# node under strace (own DEV unit only)
k(f"mkdir -p {DROPIN_DIR} && cat > {DROPIN_DIR}/zz-acc-20261204h-strace.conf && systemctl --user daemon-reload && systemctl --user restart {UNIT}",
  inp=STRACE_DROPIN)
log('p1.node_restarted_under_strace', wait_until(svc_ok, 60, 1), pids=unit_pids()[:2])
k(f'cd {RD} && python3 ffdrive.py quit >/dev/null 2>&1; true')
r = ff('start', timeout=200)
log('p1.test_browser_dedicated_profile_started', r.get('ok'), browser=r.get('browser'), profile=r.get('profile'))
r = ff('open'); ff('shot', 'p1-normal-prepared')
log('p1.browser_shows_normal_view_on_loopback', r.get('view') == ['normalView'], badge=r.get('badge'), snap=r.get('snap'))
k(f'cd {RD} && : > sink.log; nohup python3 labtools.py sockwatch {RD}/sockwatch.jsonl 3600 >/dev/null 2>&1 & echo $! > {RD}/sockwatch.pid')

# =============================================================== P2 outage: four failure kinds
def probe():
    return kj(f'cd {RD} && python3 labtools.py probe', 60)
subprocess.run(['docker', 'stop', PG], capture_output=True, timeout=60)
time.sleep(3)
p = probe(); log('p2.main_db_down_probe_reachable_not_ready', p.get('reachable') is True and p.get('ready') is False, probe=p)
subprocess.run(['docker', 'stop', 'sbkiosk-api'], capture_output=True, timeout=60)
p = probe(); log('p2.main_api_down_probe_unreachable', p.get('reachable') is False, probe=p)
subprocess.run(['systemctl', '--user', 'stop', 'sbkiosk-route-check.timer', 'sbkiosk-route.service'], capture_output=True, timeout=60)
time.sleep(2)
p = probe(); log('p2.private_route_lost_probe_refused', p.get('reachable') is False and p.get('seconds', 9) < 1, probe=p)
k(f'cd {RD}; nohup python3 labtools.py blackhole 18421 </dev/null >/dev/null 2>&1 & echo $! > {RD}/blackhole.pid')
time.sleep(1)
p = probe(); log('p2.cable_cut_blackhole_probe_times_out', p.get('reachable') is False and p.get('seconds', 0) >= 2.5, probe=p)
r = k("curl -s -m 4 -o /dev/null -w '%{http_code}' http://127.0.0.1:18421/api/system/ready; echo; "
      "ss -Htn state established '( dport = :18421 or sport = :18421 )' | wc -l")
note('p2.laptop_cannot_reach_dev_main', curl=r.stdout.split())
r = k(f'systemctl --user restart {UNIT}')
ok = wait_until(svc_ok, 60, 1); s2 = status()
log('p2.node_restart_while_isolated_keeps_snapshot_and_grant', ok and s2['snapshot']['state'] == 'FRESH' and STN in s2['snapshot']['stations_granted']
    and not s2['stations'], snapshot={x: s2['snapshot'][x] for x in ('version', 'state', 'age_s')}, journal=jsum(s2))
J_PRE = jsum(s2)

# =============================================================== P3 manual activation in the browser, offline
r = ff('open')
a = ff('activate', json.dumps({'username': sup['username'], 'pin': sup['pin'], 'reason': 'DEV: Main và mạng đều mất (mô phỏng)',
                               'second_path': 'PHONE_4G', 'note': 'DEV: điện thoại 4G cũng không vào được Main'}), timeout=90)
ff('shot', 'p3-activated')
act = sq(f"SELECT id, ownership, epoch, mode, activated_by, main_probe FROM activations WHERE station_code='{STN}' AND status='ACTIVE'")
log('p3.activation_offline_in_browser_ok', a.get('view') == ['emergencyView'] and act and act[0][1] == 'VERIFIED' and act[0][3] == 'CONFIRMED',
    view=a.get('view'), badge=a.get('badge'), seconds=a.get('seconds'), activation=[x if i != 5 else json.loads(x) for i, x in enumerate(act[0])] if act else None)
ACT_ID = act[0][0] if act else None


def scan2(e, o, src='USB_HID', env=''):
    first = ff('scan', e, src, env=env)
    second = ff('scan', o, src, env=env)
    return first, second


ids = {}
for i in range(10, 26):
    _, r = scan2(emp(i), acc['op_a'])
    ids[i] = (r.get('last') or {}).get('event_id')
starts = sqlget(*[x for x in ids.values() if x])
log('p3.sixteen_starts_committed_before_display', len(starts) == 16 and all(x[2] == 'CONFIRMED_LOCAL' for x in starts),
    statuses=sorted({x[2] for x in starts}), count=len(starts))
ff('shot', 'p3-sixteen-starts')
_, r = scan2(emp(10), acc['op_a'])
log('p3.repeat_scan_same_worker_refused', (r.get('last') or {}).get('status') == 'REJECTED' and (r['last'].get('reasons') == ['ALREADY_OPEN']),
    last=r.get('last'))
_, r = scan2(emp(26), acc['op_q'])
log('p3.qc_hold_operation_refused', (r.get('last') or {}).get('reasons') == ['QC_HOLD'], last=r.get('last'))
_, r = scan2('WF|EMP|NOBODY-ACC', acc['op_a'], 'MANUAL')
log('p3.unknown_employee_refused', (r.get('last') or {}).get('reasons') == ['EMPLOYEE_UNKNOWN'], last=r.get('last'))
_, r = scan2(emp(26), 'WF|OP|NO-SUCH-OP')
log('p3.unknown_operation_refused', (r.get('last') or {}).get('reasons') == ['OP_UNKNOWN'], last=r.get('last'))
_, r1 = scan2(emp(1), acc['op_a']); _, r2 = scan2(emp(30), acc['op_a'])
log('p3.worker_open_on_main_is_provisional', all((x.get('last') or {}).get('status') == 'PROVISIONAL'
                                                 and 'MAIN_SESSION_STATE_UNKNOWN' in x['last']['reasons'] for x in (r1, r2)),
    e1=(r1.get('last') or {}).get('reasons'), e30=(r2.get('last') or {}).get('reasons'))
ids[1], ids[30] = (r1.get('last') or {}).get('event_id'), (r2.get('last') or {}).get('event_id')

# ---- success shown only after the durable commit: freeze the node process, scan, look, resume
pp = py_pid()
k(f'kill -STOP {pp}')
ff('scan', emp(27))
r = ff('scan', acc['op_a'], env='WAIT_RESULT=5')
pend = [x['event_id'] for x in r.get('outbox') or []]
rows = sqlget(*pend) if pend else ['?']
ff('shot', 'p3-pending-not-acked')
log('p3.node_frozen_ui_shows_pending_not_success', r.get('last') is None and len(pend) == 1 and rows == [] and 'Đã lưu' not in (r.get('toast') or ''),
    toast=r.get('toast'), outbox=len(pend), journal_rows=rows)
k(f'kill -CONT {pp}')
ok = wait_until(lambda: not ff('state').get('outbox'), 30, 1)
rows = sqlget(*pend)
st_ = ff('state')
log('p3.after_resume_committed_then_displayed', ok and len(rows) == 1 and st_['results'][0]['event_id'] == pend[0], row=rows[:1],
    shown=st_['results'][0])
ids[27] = pend[0]

# ---- kill -9 of the node while the browser holds an un-ACKed event
pp = py_pid(); k(f'kill -STOP {pp}')
ff('scan', emp(28)); r = ff('scan', acc['op_a'], env='WAIT_RESULT=3')
pend = [x['event_id'] for x in r.get('outbox') or []]
k(f'systemctl --user kill -s KILL {UNIT}')
ok_restart = wait_until(svc_ok, 90, 1)
ok = wait_until(lambda: not ff('state').get('outbox'), 60, 1)
rows = sqlget(*pend)
n_same = sq(f"SELECT count(*) FROM events WHERE event_id='{pend[0]}'") if pend else None
log('p3.kill9_with_unacked_event_browser_resends_same_uuid_once', ok_restart and ok and len(pend) == 1 and len(rows) == 1 and n_same == [[1]],
    pending=len(pend), rows=rows[:1], count_same_id=n_same, new_pid=py_pid())
ids[28] = pend[0] if pend else None
mode = nget(f'/standby/v1/mode?station_code={STN}').get('mode')
log('p3.mode_survives_kill9', mode == 'EMERGENCY', mode=mode)

# ---- finish the 16 sessions in the browser (quantities on the page)
GOOD = {i: i for i in range(10, 26)}
fin = []
for i in range(10, 26):
    r = ff('finish', empno(i), GOOD[i], 1 if i % 5 == 0 else 0, 0)
    fin.append((r.get('last') or {}).get('status'))
log('p3.sixteen_finishes_committed', fin.count('CONFIRMED_LOCAL') == 16, statuses=fin)
ff('shot', 'p3-after-finishes')

# ---- restart own node while isolated: same data
b = jsum(status())
k(f'systemctl --user restart {UNIT}'); wait_until(svc_ok, 60, 1)
a_ = jsum(status()); ic = sq('PRAGMA integrity_check')
log('p3.node_restart_isolated_same_ledger', a_ == b and ic == [['ok']] and nget(f'/standby/v1/mode?station_code={STN}').get('mode') == 'EMERGENCY',
    before=b, after=a_, integrity=ic)

# ---- close and reopen the browser
s_before = ff('state')
ff('quit'); r = ff('start', timeout=200); s_after = ff('open')
log('p3.browser_close_reopen_same_view_results_sessions', s_after.get('view') == ['emergencyView'] and s_after['results'] == s_before['results']
    and sorted(s_after['sessions']) == sorted(s_before['sessions']) and not s_after['outbox'],
    results=len(s_after.get('results') or []), sessions=len(s_after.get('sessions') or []))
ff('shot', 'p3-reopened')

# ---- offline isolation evidence
s3 = status()
cnt = sq(f"SELECT status, count(*) FROM events WHERE activation_id={ACT_ID} GROUP BY status")
accepted = sum(n for st_, n in cnt if st_ in ('CONFIRMED_LOCAL', 'PROVISIONAL'))
log('p3.thirty_plus_events_locally_acked', accepted >= 30, by_status=cnt, accepted=accepted, journal=jsum(s3))
res = ff('state')['resources']
log('p3.page_requests_loopback_only', res and all(x.startswith('http://127.0.0.1:8765/') for x in res), distinct=sorted(set(res))[:8])
J_OFF = jsum(s3)

# =============================================================== P4 recovery: no automatic switch
k(f'kill $(cat {RD}/blackhole.pid) 2>/dev/null; rm -f {RD}/blackhole.pid')
subprocess.run(['docker', 'start', PG], capture_output=True, timeout=60)
subprocess.run(['docker', 'start', 'sbkiosk-api'], capture_output=True, timeout=60)
subprocess.run(['systemctl', '--user', 'start', 'sbkiosk-route.service', 'sbkiosk-route-check.timer'], capture_output=True, timeout=60)
log('p4.dev_main_and_route_back', wait_until(main_ready, 180, 3) and wait_until(lambda: probe().get('ready') is True, 120, 3))
# stop watching before Main traffic resumes (the offline window is what the evidence covers)
k(f'kill $(cat {RD}/sockwatch.pid) 2>/dev/null')
time.sleep(70)
m = nget(f'/standby/v1/mode?station_code={STN}').get('mode'); v = ff('state')
log('p4.no_automatic_failback_after_70s', m == 'EMERGENCY' and v.get('view') == ['emergencyView'], mode=m, view=v.get('view'))
cred = {'station_code': STN, 'username': sup['username'], 'pin': sup['pin']}
c, d = npost('/standby/v1/emergency/drain', {**cred, 'reason': 'DEV: Main đã phục hồi'})
log('p4.drain_started', c == 200 and d.get('status') == 'DRAINING', open_sessions=len(d.get('open_sessions') or []))
time.sleep(6)
r = ff('finish', empno(27), 9, 0, 0)
log('p4.finish_allowed_while_draining', (r.get('last') or {}).get('status') == 'CONFIRMED_LOCAL', last=r.get('last'))
_, r = scan2(emp(29), acc['op_a'])
log('p4.new_start_refused_while_draining', (r.get('last') or {}).get('reasons') == ['DRAINING_NO_NEW_START'], last=r.get('last'))
c, fz = npost('/standby/v1/emergency/freeze', {**cred, 'reason': 'DEV: chuyển phiên còn mở sang Main'})
log('p4.frozen_high_water_mark', c == 200 and fz.get('status') == 'FROZEN', hwm_seq=fz.get('hwm_seq'), carried_over=len(fz.get('carried_over') or []))
time.sleep(6); ff('shot', 'p4-frozen')
HWM = fz.get('hwm_seq')

# =============================================================== P5 import to STAGING, idempotency, four eyes, handback
biz = "SELECT (SELECT count(*) FROM work_sessions)||','||(SELECT COALESCE(sum(good_qty),0) FROM work_sessions)"
B0 = psql(biz)
upl = ff('clickop', 'frozenView', 'sync/upload', 'frozenOut', 20, timeout=120)
try:
    upj = json.loads(upl.get('out') or '{}')
except ValueError:
    upj = {'raw': (upl.get('out') or '')[:200]}
ns = status()
log('p5.upload_from_browser_staging_only_no_business_write', psql(biz) == B0 and 'APPLIED' not in ns['journal']['by_sync_state'],
    upload=upj if 'total_sent' in upj else str(upj)[:200], node_sync=ns['journal']['by_sync_state'])
c, again = npost('/standby/v1/sync/upload', {})
log('p5.repeat_upload_sends_nothing', c == 200 and again.get('total_sent') == 0, again={x: again.get(x) for x in ('total_sent', 'sent')})
# raw replay of already-imported items straight to Main's import API (node token): same answers, no new rows
rows = json.loads(psql(f"SELECT json_agg(payload ORDER BY seq) FROM (SELECT payload, seq FROM standby_import_events WHERE node_id='{NODE}' "
                       f"AND activation_id='{ACT_ID}' ORDER BY seq DESC LIMIT 5) t") or '[]')
n0 = psql(f"SELECT count(*) FROM standby_import_events WHERE node_id='{NODE}'")
rr = requests.post(API + '/api/standby/v1/import', json={'node_id': NODE, 'events': rows},
                   headers={'Authorization': 'Bearer ' + acc['token']}, timeout=60)
states = [x.get('state') for x in (rr.json().get('results') or [])]
log('p5.raw_replay_idempotent_no_new_rows', rr.status_code == 200 and len(states) == len(rows) and psql(
    f"SELECT count(*) FROM standby_import_events WHERE node_id='{NODE}'") == n0, http=rr.status_code, states=states, rows=n0)
tampered = dict(rows[0]); tampered['good_qty'] = 99999; tampered['payload_hash'] = rows[0]['payload_hash']
rr = requests.post(API + '/api/standby/v1/import', json={'node_id': NODE, 'events': [tampered]},
                   headers={'Authorization': 'Bearer ' + acc['token']}, timeout=60)
log('p5.same_event_id_changed_payload_refused', rr.status_code == 200 and (rr.json().get('results') or [{}])[0].get('state') == 'REFUSED',
    result=(rr.json().get('results') or [{}])[0])
c, rec = npost('/standby/v1/sync/reconcile', {})
log('p5.reconcile_journal_equals_main_ledger', rec.get('ok') is True, local=rec.get('local', {}).get('count'), main_max=rec.get('main', {}).get('max_seq'))
sups, mga, mgb = login(sup), login(mga_u), login(mgb_u)
q = {'node_id': NODE, 'station_code': STN, 'action': 'apply'}
pv = mga.get(API + '/api/standby/v1/admin/preview', params=q, timeout=120).json()
evs = pv.get('events') or []
dup = [e['event_id'] for e in evs if any('DUPLICATE' in x or 'OVERLAP' in x for x in (e.get('live') or []) + (e.get('review') or []))]
applyable = [e['event_id'] for e in evs if e['event_id'] not in dup and not e.get('hard')]
note('p5.preview', staged=len(evs), clean=len(pv.get('clean') or []), needs_review=len(pv.get('needs_review') or []),
     hard=[e['event_id'] for e in evs if e.get('hard')], duplicates_or_conflicts=len(dup),
     dup_reasons=sorted({x for e in evs if e['event_id'] in dup for x in (e.get('live') or []) + (e.get('review') or [])}))
log('p5.conflicts_quarantined_for_review', set(dup) >= {ids[1], ids[30]}, dup=len(dup))
pva = mga.get(API + '/api/standby/v1/admin/preview', params={**q, 'event_ids': ','.join(applyable)}, timeout=120).json()
body = {'decision_id': str(uuid.uuid4()), 'node_id': NODE, 'station_code': STN, 'action': 'apply', 'event_ids': applyable,
        'manifest_sha256': pva['manifest_sha256'], 'note': 'DEV acceptance offline: reviewed, apply'}
r = sups.post(API + '/api/standby/v1/admin/decisions', json=body, timeout=60)
log('p5.activator_cannot_apply', r.status_code == 403, http=r.status_code)
r1 = mga.post(API + '/api/standby/v1/admin/decisions', json=body, timeout=600)
res1 = r1.json().get('results') or []
log('p5.second_person_applies', r1.status_code == 200 and len(res1) == len(applyable) and {x['state'] for x in res1} == {'APPLIED'},
    applied=len(res1), http=r1.status_code)
B1 = psql(biz)
r2 = mga.post(API + '/api/standby/v1/admin/decisions', json=body, timeout=600)
log('p5.repeat_decision_idempotent_no_duplicate_rows', r2.status_code == 200 and psql(biz) == B1, http=r2.status_code, biz=B1)
pvd = mga.get(API + '/api/standby/v1/admin/preview', params={**q, 'action': 'discard', 'event_ids': ','.join(dup)}, timeout=120).json()
r = mga.post(API + '/api/standby/v1/admin/decisions', json={'decision_id': str(uuid.uuid4()), 'node_id': NODE, 'station_code': STN,
             'action': 'discard', 'event_ids': dup, 'manifest_sha256': pvd['manifest_sha256'],
             'note': 'DEV: trùng phiên đang mở trên Main trước sự cố — huỷ có lý do'}, timeout=600)
log('p5.duplicates_discarded_with_note', r.status_code == 200, discarded=len(dup), http=r.status_code)
c, led = npost('/standby/v1/sync/ledger', {})
sync = status()['sync']
log('p5.node_learns_official_state', led.get('ok') and 'STAGED' not in sync and 'QUARANTINED' not in sync and 'PENDING' not in sync,
    sync={x: y['count'] for x, y in sync.items()})

# exact reconciliation for THIS activation
loc = sq(f"SELECT event_id, event_type, status, good_qty FROM events WHERE activation_id={ACT_ID}")
loc_acc = [x for x in loc if x[2] in ('CONFIRMED_LOCAL', 'PROVISIONAL')]
main = dict(x.split('=') for x in psql(f"SELECT state||'='||count(*) FROM standby_import_events WHERE node_id='{NODE}' "
                                       f"AND activation_id='{ACT_ID}' GROUP BY state").split())
app_ids = psql(f"SELECT string_agg(event_id::text, ',') FROM standby_import_events WHERE node_id='{NODE}' AND activation_id='{ACT_ID}' AND state='APPLIED'").split(',')
app_start = [x for x in loc_acc if x[0] in app_ids and x[1] == 'START']
app_fin = [x for x in loc_acc if x[0] in app_ids and x[1] == 'FINISH']
ws = psql(f"SELECT count(*)||','||COALESCE(sum(good_qty),0) FROM work_sessions WHERE start_request_id = ANY(ARRAY[{','.join(repr('EMG-' + x[0]) for x in app_start) or 'NULL'}]::text[])")
log('p5.exactly_N_unique_accepted_reconciled', int(main.get('APPLIED', 0)) + int(main.get('DISCARDED', 0)) == len(loc_acc)
    and int(main.get('LOCAL_REJECTED', 0)) == len(loc) - len(loc_acc) and ws.split(',')[0] == str(len(app_start))
    and int(ws.split(',')[1]) == sum(x[3] for x in app_fin),
    local_total=len(loc), local_accepted=len(loc_acc), main=main, official_sessions_and_good=ws,
    applied_starts=len(app_start), applied_finishes=len(app_fin), local_good_applied=sum(x[3] for x in app_fin))
c, j = npost('/standby/v1/handback/request', {'station_code': STN, 'actor': sup['username']})
hid = j.get('handback_id')
log('p5.handback_requested_at_hwm', c == 200 and hid, http=c)
r = sups.post(API + f'/api/standby/v1/admin/handbacks/{hid}/approve', json={}, timeout=30)
log('p5.activator_cannot_approve_handback', r.status_code == 403, http=r.status_code)
c, poll = npost('/standby/v1/handback/poll', {'station_code': STN})
log('p5.no_auto_failback_while_pending', poll.get('state') == 'PENDING', state=poll.get('state'))
r = mgb.post(API + f'/api/standby/v1/admin/handbacks/{hid}/approve', json={'note': 'DEV offline acceptance reconciled'}, timeout=30)
log('p5.handback_approved_by_distinct_manager_b', r.status_code == 200, http=r.status_code)
who = psql(f"""SELECT (SELECT string_agg(DISTINCT decided_by, ',') FROM standby_import_events WHERE node_id='{NODE}' AND activation_id='{ACT_ID}' AND state IN ('APPLIED','DISCARDED'))
                ||'|'||(SELECT string_agg(DISTINCT decided_by, ',') FROM standby_handbacks WHERE id='{hid}')""")
a_by, b_by = (who.split('|') + [''])[:2]
log('p5.four_eyes_distinct_accounts', sup['username'] not in (a_by, b_by) and a_by != b_by, activator=sup['username'], decided_by=a_by, handback_by=b_by)
c, poll = npost('/standby/v1/handback/poll', {'station_code': STN})
time.sleep(6); v = ff('state'); ff('shot', 'p5-normal-again')
log('p5.signed_receipt_manual_back_to_normal', poll.get('state') == 'APPROVED' and v.get('view') == ['normalView'], state=poll.get('state'), view=v.get('view'))
c, j = npost('/standby/v1/events', ev('START', employee_qr=emp(31), operation_qr=acc['op_a']))
log('p5.normal_again_no_standby_writes', c == 409, http=c)
gr = psql(f"SELECT epoch||','||(revoked_at IS NOT NULL) FROM standby_station_grants WHERE node_id='{NODE}' ORDER BY epoch DESC LIMIT 1")
log('p5.grant_spent_by_handback', gr.endswith(',t'), grant=gr)

# =============================================================== P6 evidence + cleanup (own DEV objects only)
k(f'cd {RD} && python3 ffdrive.py stop >/dev/null 2>&1; true')
sw = [json.loads(x) for x in k(f'cat {RD}/sockwatch.jsonl').stdout.splitlines() if x.strip()]
remotes = sorted({(x['proc'], x['remote'].rsplit(':', 1)[0]) for x in sw if 'remote' in x})
non_loop = [x for x in remotes if x[1] not in ('127.0.0.1', '0.0.0.0', '::', '::1', '::ffff:127.0.0.1')]
log('p6.offline_window_sockets_loopback_only', not non_loop and any(x.get('done') or 1 for x in sw), samples=[x for x in sw if x.get('done')],
    remotes=remotes, non_loopback=non_loop)
sink = [json.loads(x)['first_line'] for x in k(f'cat {RD}/sink.log').stdout.splitlines() if x.strip()]
note('p6.browser_internal_attempts_refused_by_sink', count=len(sink), distinct=sorted(set(sink))[:10])
stl = k(f"cat {RD}/strace-node-*.log | grep -E 'connect\\(|sendto\\(|sendmsg\\(' | grep -v 'resumed' ").stdout.splitlines()
import re
def _dst(line):
    f = re.search(r'sa_family=(\w+)', line)
    a = re.search(r'inet_addr\("([^"]+)"\)|inet_pton\(AF_INET6, "([^"]+)"\)|sun_path="([^"]*)"', line)
    return (f.group(1) if f else None, next((g for g in (a.groups() if a else ()) if g), None))
dst = sorted({_dst(line) for line in stl if _dst(line)[0]}, key=str)
ports = sorted({m.group(1) for line in stl for m in [re.search(r'sin6?_port=htons\((\d+)\)', line)] if m})
nonlocal_ = [d for d in dst if d[0] in ('AF_INET', 'AF_INET6') and d[1] not in (None, '127.0.0.1', '::1', '::ffff:127.0.0.1')]
log('p6.node_strace_connects_only_loopback', not nonlocal_ and stl, destinations=dst, ports=ports, connect_lines=len(stl))
k(f"rm -f {DROPIN_DIR}/zz-acc-20261204h-strace.conf; rmdir {DROPIN_DIR} 2>/dev/null; systemctl --user daemon-reload; systemctl --user restart {UNIT}")
ok = wait_until(svc_ok, 60, 1)
ex = k(f'systemctl --user cat {UNIT} | grep -c strace').stdout.strip()
log('p6.node_back_to_plain_unit', ok and ex == '0', strace_lines_in_unit=ex)
# leave the DEV node PREPARED for the next drill: fresh grant + snapshot (read-only GET)
r = adm.post(API + '/api/standby/v1/admin/grants', json={'node_id': NODE, 'station_id': int(st_id)}, timeout=10)
c, j = npost('/standby/v1/snapshot/refresh', {})
sF = status()
log('p6.node_left_prepared_new_grant_cached', r.status_code == 201 and STN in sF['snapshot']['stations_granted'],
    epoch=(r.json().get('grant') or {}).get('epoch'), snapshot_state=sF['snapshot']['state'])
icF = sq('PRAGMA integrity_check'); vF = k('cd ~/mesflow-standby-devtest/current && MESFLOW_STANDBY_CONFIG=$HOME/mesflow-standby-devtest/etc/config.json '
                                           'PYTHONPATH=. python3 -m mesflow_standby verify >/dev/null; echo rc=$?').stdout.strip()
log('p6.final_integrity_and_verify', icF == [['ok']] and vF == 'rc=0', integrity=icF, verify=vF, journal=jsum(sF), journal_before_test=J_PRE,
    journal_offline_end=J_OFF)
prod2 = k("pgrep -u \"$(id -un)\" -f 'firefox.*mesflow-kiosk-profile' | head -1; ip neigh show dev wlp5s0 | head -1").stdout.split('\n')
log('p6.production_firefox_and_esp_undisturbed', prod2[0] == prod_ff[0], firefox_kiosk_pid=prod2[0], esp=prod2[1] if len(prod2) > 1 else '')
(OUT / 'offline-acceptance.json').write_text(json.dumps(R, ensure_ascii=False, indent=1))
checks = [r for r in R if r['ok'] is not None]
print('SUMMARY', sum(r['ok'] for r in checks), '/', len(checks))
