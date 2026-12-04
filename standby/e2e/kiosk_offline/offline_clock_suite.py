#!/usr/bin/env python3
"""DEV ONLY - offline activation + TTL/grant boundary suite for the Local Standby node, on a SYNTHETIC
clock (never the host clock) and a THROWAWAY journal in a temp dir. Runs the EXACT installed release:

    python3 offline_clock_suite.py --pkg ~/mesflow-standby-devtest/current --signer standby_signing.py --out r.json

`--signer` is Main's pure-Python signer (app/mesflow/domain/standby_signing.py), used with a TEST seed
only to mint snapshots. The node never reaches any network here: its HTTP client is replaced by fakes
for "refused", "timeout", "Main 502" and "Main ready". Prints PASS/FAIL lines; exit 1 on any FAIL.
"""
import argparse, hashlib, importlib.util, json, socket, sys, tempfile, uuid
from datetime import datetime, timezone
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument('--pkg', required=True); ap.add_argument('--signer', required=True); ap.add_argument('--out', required=True)
A = ap.parse_args()
sys.path.insert(0, A.pkg)
spec = importlib.util.spec_from_file_location('main_signing', A.signer)
signing = importlib.util.module_from_spec(spec); spec.loader.exec_module(signing)
from mesflow_standby.config import Config            # noqa: E402
from mesflow_standby.service import StandbyService, StandbyError, PIN_FAILURE_WINDOW_S  # noqa: E402
from mesflow_standby import service as service_mod   # noqa: E402

SEED = hashlib.sha256(b'offline-suite-test-seed-not-a-real-key').digest()
PUB = signing.public_key(SEED).hex()
NODE, SITE, ST = 'node-offline-suite', 'SITE-TEST', 'ST1'
T0 = datetime(2027, 1, 10, 0, 0, tzinfo=timezone.utc).timestamp()   # synthetic epoch, unrelated to the host clock
H, D = 3600, 86400
R = []


def log(name, ok, **d):
    R.append({'name': name, 'ok': bool(ok), **d})
    print(('PASS ' if ok else 'FAIL ') + name, json.dumps(d, ensure_ascii=False, default=str)[:300], flush=True)


def h(t):
    return hashlib.sha256(str(t).strip().upper().encode()).hexdigest()


def iso(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


def kdf(pin, salt='ab' * 16, it=2000):
    return {'alg': 'pbkdf2_sha256', 'iterations': it, 'salt': salt,
            'hash': hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(salt), it).hex()}


def snap(version=1, issued=T0, soft_h=12, hard_h=72, grant='ok', revoked_activators=(), node=NODE):
    g = {'station_code': ST, 'station_id': 1, 'node_id': node, 'epoch': 7, 'valid_until': iso(issued + 30 * D)}
    grants = {'ok': [g], 'none': [], 'revoked': [{**g, 'revoked': True}], 'other_node': [{**g, 'node_id': 'other'}],
              'short': [{**g, 'valid_until': iso(issued + 2 * H)}]}[grant]
    doc = {'schema': 'mesflow.standby_snapshot/1', 'site_id': SITE, 'node_id': node, 'version': version,
           'issued_at': iso(issued), 'soft_expires_at': iso(issued + soft_h * H), 'hard_expires_at': iso(issued + hard_h * H),
           'employees': [{'id': i, 'employee_no': f'E{i:03}', 'name': f'NV {i}', 'active': True,
                          'qr_sha256': h(f'WF|EMP|E{i:03}'), 'no_sha256': h(f'E{i:03}')} for i in range(1, 41)],
           'operations': [{'id': 10, 'code': 'OP10', 'name': 'Cắt', 'startable': True, 'qc_hold': False, 'qr_sha256': [h('WF|OP|OP10')]},
                          {'id': 11, 'code': 'OP11', 'name': 'QC', 'startable': True, 'qc_hold': True, 'qr_sha256': [h('WF|OP|OP11')]}],
           'open_sessions': [{'id': 900, 'employee_id': 40, 'operation_id': 10, 'station_code': ST, 'started_at': iso(issued - 600)}],
           'activators': [{'username': 'totruong', 'role': 'supervisor', 'pin_kdf': kdf('pin-12345678')},
                          {'username': 'xem', 'role': 'viewer', 'pin_kdf': kdf('pin-viewer01')}],
           'grants': grants, 'revocations': {'employee_ids': [], 'activators': list(revoked_activators), 'key_ids': []}}
    return signing.sign_document(SEED, 'test-k', doc)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Net:
    """Fake network for the node: mode = refused | timeout | http502 | ready."""
    def __init__(self, mode='refused'):
        self.mode, self.calls = mode, []

    def request(self, method, path, body=None, *, auth=True, timeout=None):
        self.calls.append((method, path))
        if self.mode == 'refused':
            raise ConnectionRefusedError(111, 'Connection refused')
        if self.mode == 'timeout':
            raise socket.timeout('timed out')
        if self.mode == 'http502':
            return 502, {'raw': 'Bad Gateway'}
        return 200, {'status': 'ready'}


def node(clock, net, **cfg):
    d = Path(tempfile.mkdtemp(prefix='sb-offline-suite-'))
    c = Config(data_dir=d, node_id=NODE, site_id=SITE, trusted_keys={'test-k': PUB}, min_free_mb=1, **cfg)
    return StandbyService(c, http=net, clock=clock)


ACT = {'station_code': ST, 'username': 'totruong', 'pin': 'pin-12345678', 'reason': 'Main mất, mạng xưởng mất',
       'second_path': 'PHONE_4G', 'second_path_note': '4G điện thoại cũng không vào được Main'}


def code_of(fn):
    try:
        r = fn()
        return 'OK', r
    except StandbyError as e:
        return e.code, None


def ev(kind, **kw):
    return {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': ST, 'source': 'USB_HID', **kw}


def prepared(t_issue=T0, t_now=None, grant='ok', net_mode='refused', **cfg):
    clk = Clock(t_now if t_now is not None else t_issue + 60)
    n = node(clk, Net(net_mode), **cfg)
    clk_save = clk.t; clk.t = t_issue + 1                 # snapshot cached while Main was healthy
    assert n.accept_snapshot(snap(issued=t_issue, grant=grant))['accepted']
    clk.t = clk_save
    return n, clk


# 1. Unprepared node: no snapshot at all -> activation impossible offline (fail closed)
n = node(Clock(T0), Net('refused'))
c, _ = code_of(lambda: n.activate(**ACT))
log('unprepared.no_snapshot_activation_refused', c == 'SNAPSHOT_EXPIRED', code=c)

# 2. Prepared node, each kind of outage: activation works with NO network (PIN verified from the signed cache)
for mode in ('refused', 'timeout', 'http502'):
    n, clk = prepared(net_mode=mode)
    c, r = code_of(lambda: n.activate(**ACT))
    log(f'prepared.activation_offline_{mode}', c == 'OK' and r['ownership'] == 'VERIFIED' and r['mode'] == 'CONFIRMED'
        and r['main_probe']['ready'] is False, code=c, ownership=(r or {}).get('ownership'), probe=(r or {}).get('main_probe'))
n, clk = prepared(net_mode='ready')
c, _ = code_of(lambda: n.activate(**ACT))
log('prepared.main_ready_activation_refused', c == 'MAIN_REACHABLE', code=c)
n, clk = prepared()
c, _ = code_of(lambda: n.activate(**{k: v for k, v in ACT.items() if not k.startswith('second')}))
log('f5.no_second_path_refused_offline', c == 'SECOND_PATH_UNVERIFIED', code=c)
c, r = code_of(lambda: n.activate(**{**ACT, 'second_path': 'ADMIN_CONFIRMED', 'second_path_note': 'IT gọi điện xác nhận'}))
log('f5.second_path_is_a_recorded_declaration_no_otp_needed', c == 'OK', code=c)
c, _ = code_of(lambda: n.activate(**ACT))
log('single_writer.second_activation_refused', c == 'ALREADY_ACTIVE', code=c)

# 3. Credentials: wrong PIN, lockout window on the synthetic clock, non-activator role, revoked activator
n, clk = prepared()
codes = [code_of(lambda: n.activate(**{**ACT, 'pin': 'wrong-pin-0'}))[0] for _ in range(5)]
c6, _ = code_of(lambda: n.activate(**ACT))
clk.t += PIN_FAILURE_WINDOW_S + 1
c7, _ = code_of(lambda: n.activate(**ACT))
log('pin.five_failures_lock_then_window_expires', codes == ['PIN_INVALID'] * 5 and c6 == 'ACTIVATOR_LOCKED' and c7 == 'OK', codes=codes + [c6, c7])
n, clk = prepared()
c, _ = code_of(lambda: n.activate(**{**ACT, 'username': 'xem', 'pin': 'pin-viewer01'}))
log('role.viewer_cannot_activate', c == 'ACTIVATOR_NOT_AUTHORISED', code=c)
clk2 = Clock(T0 + 60); n = node(clk2, Net()); clk2.t = T0 + 1
n.accept_snapshot(snap(revoked_activators=['totruong'])); clk2.t = T0 + 60
c, _ = code_of(lambda: n.activate(**ACT))
log('revoked_activator_in_snapshot_refused', c == 'ACTIVATOR_NOT_AUTHORISED', code=c)

# 4. Snapshot TTL boundaries (signed 12h soft / 72h hard and the local caps)
n, clk = prepared(t_now=T0 + 72 * H - 1)
c, r = code_of(lambda: n.activate(**ACT))
log('ttl.activation_at_hard_minus_1s_allowed', c == 'OK', code=c)
n, clk = prepared(t_now=T0 + 72 * H)
c, _ = code_of(lambda: n.activate(**ACT))
log('ttl.activation_at_hard_exactly_refused', c == 'SNAPSHOT_EXPIRED', code=c)
n, clk = prepared(t_now=T0 + 60)
n.activate(**ACT)
clk.t = T0 + 12 * H - 1
a = n.record_event(ev('START', employee_qr='WF|EMP|E001', operation_qr='WF|OP|OP10'))
clk.t = T0 + 12 * H
b = n.record_event(ev('START', employee_qr='WF|EMP|E002', operation_qr='WF|OP|OP10'))
log('ttl.soft_boundary_fresh_vs_stale', a['status'] == 'CONFIRMED_LOCAL' and b['status'] == 'PROVISIONAL' and 'SNAPSHOT_STALE' in b['reasons'],
    before=a['status'], at=[b['status'], b['reasons']])
# long offline: 71h59m59s START still recorded (provisional); at 72h START refused, FINISH of open work still recorded
clk.t = T0 + 72 * H - 1
c1 = n.record_event(ev('START', employee_qr='WF|EMP|E003', operation_qr='WF|OP|OP10'))
clk.t = T0 + 72 * H
c2 = n.record_event(ev('START', employee_qr='WF|EMP|E004', operation_qr='WF|OP|OP10'))
f = n.record_event(ev('FINISH', local_session_key=a['session_key'], good_qty=7, defect_qty=0, rework_qty=0))
log('ttl.long_offline_72h_start_refused_finish_kept', c1['status'] == 'PROVISIONAL' and c2['status'] == 'REJECTED'
    and c2['reasons'] == ['SNAPSHOT_EXPIRED'] and f['status'] == 'PROVISIONAL' and 'SNAPSHOT_EXPIRED' in f['reasons'],
    at_71h59=c1['status'], at_72h=[c2['status'], c2['reasons']], finish=[f['status'], f['reasons']])
# local cap wins over a longer Main-signed expiry
clk3 = Clock(T0 + 1); n = node(clk3, Net()); n.accept_snapshot(snap(soft_h=24 * 20, hard_h=24 * 30))
clk3.t = T0 + 72 * H
c, _ = code_of(lambda: n.activate(**ACT))
log('ttl.local_72h_cap_beats_30d_signed_expiry', c == 'SNAPSHOT_EXPIRED', code=c)
clk3 = Clock(T0 + 1); n = node(clk3, Net(), max_soft_age_s=2 * H, max_hard_age_s=6 * H); n.accept_snapshot(snap())
clk3.t = T0 + 6 * H
c, _ = code_of(lambda: n.activate(**ACT))
log('ttl.configured_shorter_local_cap_applies', c == 'SNAPSHOT_EXPIRED', code=c)
# a snapshot "issued in the future" (clock skew/forgery) is never cached
clk4 = Clock(T0); n = node(clk4, Net())
r = n.accept_snapshot(snap(issued=T0 + 301 + 0))
log('snapshot.future_issued_rejected', r.get('code') == 'ISSUED_IN_FUTURE', r=r)
r = n.accept_snapshot({**snap(), 'version': 99})
log('snapshot.tampered_signature_rejected', r.get('code') == 'SIGNATURE_INVALID', r=r)

# 5. Grants (fencing): valid / missing (spent) / revoked / other node / expired at activation
for g, want in (('ok', 'VERIFIED'), ('none', 'UNVERIFIED'), ('revoked', 'UNVERIFIED'), ('other_node', 'UNVERIFIED')):
    n, clk = prepared(grant=g)
    r = n.activate(**ACT)
    e = n.record_event(ev('START', employee_qr='WF|EMP|E005', operation_qr='WF|OP|OP10'))
    ok = r['ownership'] == want and ((e['status'] == 'CONFIRMED_LOCAL') if want == 'VERIFIED' else
                                     (e['status'] == 'PROVISIONAL' and 'OWNERSHIP_UNVERIFIED' in e['reasons']))
    log(f'grant.{g}_ownership_{want.lower()}', ok, ownership=r['ownership'], event=[e['status'], e['reasons']])
n, clk = prepared(grant='short', t_now=T0 + 2 * H - 1)
r1 = n.activate(**ACT)
n2, clk2 = prepared(grant='short', t_now=T0 + 2 * H)
r2 = n2.activate(**ACT)
log('grant.valid_until_boundary', r1['ownership'] == 'VERIFIED' and r2['ownership'] == 'UNVERIFIED',
    at_minus_1s=r1['ownership'], at_boundary=r2['ownership'])

# 5b. FINDING probe: grant expires DURING an emergency (Main fences events received after valid_until)
n, clk = prepared(grant='short', t_now=T0 + 60); n.activate(**ACT)
clk.t = T0 + 2 * H + 10
e = n.record_event(ev('START', employee_qr='WF|EMP|E008', operation_qr='WF|OP|OP10'))
expired_flagged = e['status'] == 'PROVISIONAL' and any(r in e['reasons'] for r in ('GRANT_EXPIRED', 'OWNERSHIP_UNVERIFIED'))
R.append({'name': 'finding.grant_expiring_mid_emergency_flagged_locally', 'ok': None, 'flagged': expired_flagged,
          'event': [e['status'], e['reasons']]})
print(('INFO ' if expired_flagged else 'FINDING ') + 'grant_expiring_mid_emergency: node status ' + json.dumps([e['status'], e['reasons']])
      + (' (Main will FENCE it: hard, discard-only)' if not expired_flagged else ''), flush=True)

# 6. Rules offline: QC hold, unknown, already open, Main-open session, idempotent resend
n, clk = prepared(); n.activate(**ACT)
q = n.record_event(ev('START', employee_qr='WF|EMP|E006', operation_qr='WF|OP|OP11'))
u = n.record_event(ev('START', employee_qr='WF|EMP|NOBODY', operation_qr='WF|OP|OP10'))
o = n.record_event(ev('START', employee_qr='WF|EMP|E006', operation_qr='WF|OP|NOPE'))
s1 = ev('START', employee_qr='WF|EMP|E007', operation_qr='WF|OP|OP10')
x1 = n.record_event(s1); x2 = n.record_event(s1)
x3 = n.record_event(ev('START', employee_qr='WF|EMP|E007', operation_qr='WF|OP|OP10'))
m = n.record_event(ev('START', employee_qr='WF|EMP|E040', operation_qr='WF|OP|OP10'))
c, _ = code_of(lambda: n.record_event({**s1, 'operation_qr': 'WF|OP|OP11'}))
log('rules.offline_decisions', q['reasons'] == ['QC_HOLD'] and u['reasons'] == ['EMPLOYEE_UNKNOWN'] and o['reasons'] == ['OP_UNKNOWN']
    and x2['duplicate'] and x2['seq'] == x1['seq'] and x3['reasons'] == ['ALREADY_OPEN']
    and m['status'] == 'PROVISIONAL' and 'MAIN_SESSION_STATE_UNKNOWN' in m['reasons'] and c == 'IDEMPOTENCY_PAYLOAD_CONFLICT',
    qc=q['reasons'], unknown=u['reasons'], op=o['reasons'], repeat=x3['reasons'], main_open=m['reasons'], same_id_other_body=c)

# 7. Nothing tried to leave the box except the probe/snapshot calls to the configured Main URL (all failed here)
n, clk = prepared(net_mode='refused'); n.activate(**ACT)
for i in range(10, 40):
    n.record_event(ev('START', employee_qr=f'WF|EMP|E{i:03}', operation_qr='WF|OP|OP10'))
log('net.only_probe_called_during_activation_and_events', n.http.calls == [('GET', '/api/system/ready')], calls=n.http.calls)
C = [r for r in R if r['ok'] is not None]
print('SUMMARY', sum(r['ok'] for r in C), '/', len(C))
Path(A.out).write_text(json.dumps(R, ensure_ascii=False, indent=1))
sys.exit(0 if all(r['ok'] for r in C) else 1)
