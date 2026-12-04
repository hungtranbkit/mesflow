#!/usr/bin/env python3
"""SIMULATED laptop bench (QA #82 §12 A/C + lifecycle/rollback/uninstall) for the Local Standby package.

DEV ONLY, and NOT a physical bench. It runs the package under real systemd inside a throwaway Ubuntu
24.04 container on this host, against a throwaway DEV Main (dev-main-stack.sh, e.g. prefix sbbench).
Synthetic data only. It cannot prove camera, USB scanner, AC/battery power loss or a real reboot;
those stay on the physical checklist.

  bench_sysd.py --prefix sbbench --api http://127.0.0.1:18411 --old OLD.tar.gz --new NEW.tar.gz \
                --install-script standby/packaging/install-dev.sh --out DIR

The node reaches Main through a forwarder inside the container; stopping the forwarder makes Main
unreachable from the node (Main itself stays up). Prints PASS/FAIL lines and writes bench.json.
Secrets (node token, PIN, passwords) are never printed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parents[1]
RESULTS: list[dict] = []
VM = 'sb-bench-vm'
FWD = r'''
import socket, sys, threading
lp, host, port = int(sys.argv[1]), sys.argv[2], int(sys.argv[3])
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('127.0.0.1', lp)); s.listen(64)
def pipe(a, b):
    try:
        while (d := a.recv(65536)):
            b.sendall(d)
    except OSError:
        pass
    finally:
        for x in (a, b):
            try: x.close()
            except OSError: pass
while True:
    c, _ = s.accept()
    try:
        u = socket.create_connection((host, port), timeout=5)
    except OSError:
        c.close(); continue
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
'''


def log(name, ok, **d):
    RESULTS.append({'name': name, 'ok': bool(ok), **d})
    print(('PASS ' if ok else 'FAIL ') + name, json.dumps(d, ensure_ascii=False, default=str)[:400], flush=True)


def sh(cmd, check=False, timeout=600, vm=VM):
    r = subprocess.run(['docker', 'exec', vm, 'bash', '-lc', cmd], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(cmd + '\n' + r.stdout[-1500:] + r.stderr[-1500:])
    return r


def psql(pg, sql):
    out = subprocess.run(['docker', 'exec', pg, 'psql', '-U', 'mesflow_test', '-d', 'mesflow_test', '-tAX', '-c', sql],
                         capture_output=True, text=True, check=True).stdout.strip()
    return out.split()[0] if out else ''


def boot_vm(name):
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
    subprocess.run(['docker', 'run', '-d', '--name', name, '--network', 'bridge', '--cgroupns=private', '--cap-add', 'SYS_ADMIN',
                    '--security-opt', 'apparmor=unconfined', '--tmpfs', '/run', '--tmpfs', '/run/lock', '-e', 'container=docker',
                    '--entrypoint', 'sh', 'standby-sysd-test:24.04', '-c',
                    'mount -o remount,rw /sys/fs/cgroup && exec /lib/systemd/systemd'], check=True, capture_output=True)
    wait_boot(name)


def wait_boot(name):
    for _ in range(60):
        r = sh('systemctl is-system-running', vm=name)
        if r.stdout.strip() in ('running', 'degraded'):
            return
        time.sleep(1)
    raise RuntimeError('systemd did not boot in ' + name)


def node(path, body=None, port=8765, vm=VM):
    if body is None:
        r = sh(f'curl -sS -m 10 http://127.0.0.1:{port}{path}', vm=vm)
    else:
        r = subprocess.run(['docker', 'exec', '-i', vm, 'curl', '-sS', '-m', '20', '-o', '-', '-w', '\n%{http_code}',
                            '-H', 'Content-Type: application/json', '-H', 'X-Standby-Client: kiosk',
                            '--data-binary', '@-', f'http://127.0.0.1:{port}{path}'],
                           input=json.dumps(body), capture_output=True, text=True, timeout=60)
    txt = r.stdout.strip()
    if body is None:
        return json.loads(txt) if txt.startswith('{') else {'raw': txt[:200]}
    payload, _, code = txt.rpartition('\n')
    return int(code or 0), (json.loads(payload) if payload.startswith('{') else {'raw': payload[:200]})


def sqlite(path, sql, vm=VM):
    r = sh(f"python3 -c \"import sqlite3,json;c=sqlite3.connect('file:{path}?mode=ro',uri=True);"
           f"print(json.dumps(c.execute('''{sql}''').fetchall()))\"", vm=vm)
    return json.loads(r.stdout or '[]')


def main():
    ap = argparse.ArgumentParser()
    for k in ('prefix', 'api', 'old', 'new', 'install_script', 'out'):
        ap.add_argument('--' + k.replace('_', '-'), required=True)
    ap.add_argument('--n', type=int, default=300)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    state = Path.home() / '.cache/mesflow-standby-dev' / a.prefix
    pw = (state / 'admin.pw').read_text().strip()
    sys.path.insert(0, str(HERE.parent / 'app'))
    from mesflow.domain import standby_signing  # public key only
    pub = standby_signing.public_key(bytes.fromhex((state / 'signing.hex').read_text().strip())).hex()
    pg = f'{a.prefix}-pg'
    api_ip = subprocess.run(['docker', 'inspect', '-f', '{{.NetworkSettings.Networks.bridge.IPAddress}}', f'{a.prefix}-api'],
                            capture_output=True, text=True, check=True).stdout.strip()
    sfx = uuid.uuid4().hex[:6]
    n_emp = a.n + 2000

    # ---------------------------------------------------------------- synthetic DEV Main data
    adm = requests.Session()
    assert adm.post(a.api + '/api/auth/login', json={'username': 'admin', 'password': pw}, timeout=10).ok
    st1 = psql(pg, f"INSERT INTO stations(code,name,workshop,production_line) VALUES('BN-{sfx}','Bench node','DEV','DEV') RETURNING id")
    st2 = psql(pg, f"INSERT INTO stations(code,name,workshop,production_line) VALUES('BF-{sfx}','Bench full','DEV','DEV') RETURNING id")
    po = psql(pg, f"INSERT INTO production_orders(code,product,planned_quantity,status) VALUES('BN-PO-{sfx}','DEV',1000000,'IN_PROGRESS') RETURNING id")
    part = psql(pg, f"INSERT INTO parts(production_order_id,code,name) VALUES({po},'BN-PART-{sfx}','DEV part') RETURNING id")
    psql(pg, f"INSERT INTO operations(production_order_id,part_id,code,name,status,qr) VALUES({po},{part},'BN-OPA-{sfx}','Cắt','IN_PROGRESS','WF|OP|BN-OPA-{sfx}') RETURNING id")
    op_q = psql(pg, f"INSERT INTO operations(production_order_id,part_id,code,name,status,qr) VALUES({po},{part},'BN-OPQ-{sfx}','Chờ QC','IN_PROGRESS','WF|OP|BN-OPQ-{sfx}') RETURNING id")
    psql(pg, f"INSERT INTO employees(employee_no,name,department,position,qr) SELECT 'BN{sfx}-'||g,'NV '||g,'DEV','W','WF|EMP|BN{sfx}-'||g FROM generate_series(1,{n_emp}) g RETURNING 1")
    # an open QC inspection on OP-QC: the node must refuse a START there (QC fail closed)
    op_a = psql(pg, f"SELECT id FROM operations WHERE code='BN-OPA-{sfx}'")
    e1 = psql(pg, f"SELECT id FROM employees WHERE employee_no='BN{sfx}-1'")
    r = adm.post(a.api + '/api/work-sessions/start', json={'request_id': str(uuid.uuid4()), 'employee_id': int(e1),
                                                          'operation_id': int(op_a), 'station_id': int(st1)}, timeout=30)
    assert r.status_code in (200, 201), r.text
    ws = psql(pg, f"SELECT id FROM work_sessions WHERE employee_id={e1} AND status='OPEN'")
    psql(pg, f"INSERT INTO qc_inspections(session_id,operation_id,status) VALUES({ws},{op_q},'OPEN') RETURNING 1")
    sup, sup_pw, pin = f'bn_totruong_{sfx}', 'Sup-' + uuid.uuid4().hex[:10] + '-Pw!9', 'pin-' + uuid.uuid4().hex[:8]
    assert adm.post(a.api + '/api/users', json={'username': sup, 'display_name': 'Tổ trưởng bench', 'role': 'supervisor',
                                               'password': sup_pw}, timeout=10).status_code in (200, 201)
    sups = requests.Session()
    assert sups.post(a.api + '/api/auth/login', json={'username': sup, 'password': sup_pw}, timeout=10).ok
    assert sups.post(a.api + '/api/standby/v1/activator-pin', json={'pin': pin}, timeout=60).ok
    tokens = {}
    for nid, st in ((f'bench-{sfx}', st1), (f'benchfull-{sfx}', st2)):
        tokens[nid] = adm.post(a.api + '/api/standby/v1/admin/nodes', json={'node_id': nid, 'name': 'bench'}, timeout=10).json()['node']['token']
        g = adm.post(a.api + '/api/standby/v1/admin/grants', json={'node_id': nid, 'station_id': int(st)}, timeout=10).json()['grant']
    log('setup.synthetic_main_data', True, stations=[f'BN-{sfx}', f'BF-{sfx}'], employees=n_emp, nodes=list(tokens))

    # ---------------------------------------------------------------- install OLD, upgrade to NEW
    boot_vm(VM)
    for p in (a.old, a.new):
        subprocess.run(['docker', 'cp', p, f'{VM}:/root/'], check=True)
        subprocess.run(['docker', 'cp', p + '.sha256', f'{VM}:/root/'], check=True)
    subprocess.run(['docker', 'cp', a.install_script, f'{VM}:/root/install-dev.sh'], check=True)
    subprocess.run(['docker', 'cp', str(HERE / 'e2e/bench_load.py'), f'{VM}:/root/bench_load.py'], check=True)
    subprocess.run(['docker', 'exec', '-i', VM, 'bash', '-c', 'cat > /root/fwd.py'], input=FWD, text=True, check=True)
    old, new = Path(a.old).name[:-7], Path(a.new).name[:-7]
    r = sh(f'cd /root && bash install-dev.sh /root/{old}.tar.gz')
    log('install.old_package_checksum_verified', r.returncode == 0, release=old, tail=r.stdout.strip().splitlines()[-1:])
    sh('nohup python3 /root/fwd.py 18080 %s 8080 >/dev/null 2>&1 &' % api_ip)
    cfg = {'data_dir': '/var/lib/mesflow-standby', 'bind_host': '127.0.0.1', 'port': 8765, 'main_base_url': 'http://127.0.0.1:18080',
           'node_id': f'bench-{sfx}', 'node_token_file': '/etc/mesflow-standby/node.token', 'site_id': 'SITE-DEV',
           'trusted_keys': {'dev-k1': pub}, 'min_free_mb': 50, 'snapshot_poll_s': 3600,
           'backup_dir': '/var/backups/mesflow-standby', 'backup_interval_s': 3600, 'main_probe_timeout_s': 3}
    put = lambda path, text, mode='0640', owner='root:mesflow-standby': subprocess.run(
        ['docker', 'exec', '-i', VM, 'bash', '-c', f'umask 077; cat > {path}; chown {owner} {path}; chmod {mode} {path}'],
        input=text, text=True, check=True)
    put('/etc/mesflow-standby/config.json', json.dumps(cfg, indent=1))
    put('/etc/mesflow-standby/node.token', tokens[f'bench-{sfx}'])
    r = sh('systemctl enable --now mesflow-standby && sleep 3 && systemctl is-active mesflow-standby')
    log('systemd.enabled_and_active', r.stdout.strip().endswith('active'), out=r.stdout.strip()[-40:])
    r = sh(f'cd /root && bash install-dev.sh /root/{new}.tar.gz && systemctl start mesflow-standby && sleep 3 && '
           'systemctl is-active mesflow-standby && readlink /opt/mesflow-standby')
    log('install.upgrade_to_final_package', r.returncode == 0 and new in r.stdout, active=r.stdout.strip().splitlines()[-2:])

    # ---------------------------------------------------------------- §12 A: systemd + hardening
    r = sh('systemd-analyze verify /etc/systemd/system/mesflow-standby.service 2>&1; echo rc=$?')
    log('A.systemd_analyze_verify_clean', r.stdout.strip().endswith('rc=0') and 'mesflow-standby' not in r.stdout.replace('rc=0', ''),
        out=r.stdout.strip()[-300:])
    r = sh('systemd-analyze security mesflow-standby --no-pager 2>/dev/null | tail -1')
    log('A.systemd_security_score_recorded', 'exposure' in r.stdout.lower(), score=r.stdout.strip())
    prop = sh('systemctl show mesflow-standby -p User -p NoNewPrivileges -p ProtectSystem -p ReadWritePaths -p Restart -p RestartUSec').stdout
    log('A.unit_user_and_hardening', 'User=mesflow-standby' in prop and 'NoNewPrivileges=yes' in prop and 'ProtectSystem=strict' in prop,
        props=prop.strip().splitlines())
    perm = sh('stat -c "%a %U:%G %n" /var/lib/mesflow-standby /etc/mesflow-standby/node.token /etc/mesflow-standby/config.json; '
              'ps -o user= -p $(systemctl show -p MainPID --value mesflow-standby)').stdout.split('\n')
    log('A.state_0700_token_not_world_readable_runs_as_service_user',
        perm[0].startswith('700 mesflow-standby') and perm[1].split()[0] in ('600', '640') and perm[3].strip() == 'mesflow-standby',
        perm=perm[:4])
    bind = sh("awk '$4==\"0A\" && $2 ~ /:223D$/ {print $2}' /proc/net/tcp /proc/net/tcp6").stdout.split()
    log('A.listens_on_loopback_8765_only', bind == ['0100007F:223D'], bind=bind)
    r = sh('curl -s -m 3 -o /dev/null -w "%{http_code}" http://$(hostname -I | awk "{print \\$1}"):8765/standby/v1/health')
    log('A.not_reachable_from_lan_ip', r.stdout.strip() in ('000', ''), http=r.stdout.strip())
    # bad config -> ExecStartPre verify fails, the unit does not run, the reason is logged
    sh('cp -a /etc/mesflow-standby/config.json /root/config.good')
    bad = {**cfg, 'bind_host': '0.0.0.0'}
    put('/etc/mesflow-standby/config.json', json.dumps(bad))
    sh('systemctl restart mesflow-standby; sleep 12')
    st = sh('systemctl is-active mesflow-standby; systemctl show -p NRestarts --value mesflow-standby; '
            'journalctl -u mesflow-standby --no-pager -n 200 | grep -c "bind_host must be loopback"; '
            f"awk '$4==\"0A\" && $2 ~ /:223D$/' /proc/net/tcp | wc -l").stdout.split()
    log('A.bad_config_execstartpre_refuses_and_logs_reason', st[0] in ('activating', 'failed') and int(st[2]) >= 1 and st[3] == '0',
        state=st[0], restarts_in_12s=st[1], logged=st[2], listening=st[3])
    log('A.restart_loop_not_fast', int(st[1]) <= 4, restarts_in_12s=st[1], restart_sec=3)
    put('/etc/mesflow-standby/config.json', sh('cat /root/config.good').stdout)
    r = sh('systemctl reset-failed mesflow-standby; systemctl restart mesflow-standby; sleep 3; systemctl is-active mesflow-standby')
    log('A.recovers_with_good_config', r.stdout.strip() == 'active')
    r = sh('systemctl list-timers --all --no-legend | grep -ci standby; crontab -l 2>/dev/null | grep -ci standby; '
           'ls /etc/systemd/system | grep -i standby | grep -v "^mesflow-standby.service$" | wc -l')
    log('A.no_other_timer_cron_path_unit', r.stdout.split() == ['0', '0', '0'], counts=r.stdout.split())

    # ---------------------------------------------------------------- snapshot, then Main unreachable
    code, ref = node('/standby/v1/snapshot/refresh', {})
    log('node.signed_snapshot_from_dev_main', code == 200 and ref.get('accepted'), version=ref.get('version'))
    sh('pkill -f "fwd.py 18080"; sleep 1')
    act = {'station_code': f'BN-{sfx}', 'username': sup, 'pin': pin, 'reason': 'bench: Main unreachable',
           'second_path': 'OTHER_DEVICE', 'second_path_note': 'bench: second device also fails'}
    code, j = node('/standby/v1/emergency/activate', {k: v for k, v in act.items() if not k.startswith('second')})
    log('F5.activation_without_second_path_refused', code == 409 and j.get('code') == 'SECOND_PATH_UNVERIFIED', http=code)
    code, j = node('/standby/v1/emergency/activate', {**act, 'pin': 'wrong-pin-x'})
    log('F5.wrong_pin_refused', code == 403 and j.get('code') == 'PIN_INVALID', http=code)
    code, j = node('/standby/v1/emergency/activate', act)
    log('F5.activation_with_second_path_main_down', code == 200 and j.get('ownership') == 'VERIFIED', http=code, ownership=j.get('ownership'))

    # ---------------------------------------------------------------- Emergency rules + durable ACK
    ev = lambda kind, **kw: {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': f'BN-{sfx}', 'source': 'USB_HID', **kw}
    b = ev('START', employee_qr=f'WF|EMP|BN{sfx}-2', operation_qr=f'WF|OP|BN-OPA-{sfx}')
    c1, s1 = node('/standby/v1/events', b); c2, s2 = node('/standby/v1/events', b)
    log('journal.ack_then_resend_same_event_is_duplicate', c1 == 200 and s1.get('committed') and s2.get('duplicate') and s2.get('seq') == s1.get('seq'),
        status=s1.get('status'), seq=s1.get('seq'))
    c3, s3 = node('/standby/v1/events', ev('START', employee_qr=f'WF|EMP|BN{sfx}-2', operation_qr=f'WF|OP|BN-OPA-{sfx}'))
    log('journal.double_scan_same_employee_not_two_open_sessions', s3.get('status') != 'CONFIRMED_LOCAL' or s3.get('session_key') == s1.get('session_key'),
        status=s3.get('status'), reasons=s3.get('reasons'))
    _, sq = node('/standby/v1/events', ev('START', employee_qr=f'WF|EMP|BN{sfx}-3', operation_qr=f'WF|OP|BN-OPQ-{sfx}'))
    log('rules.qc_open_fails_closed', sq.get('status') == 'REJECTED' and 'QC_HOLD' in (sq.get('reasons') or []), reasons=sq.get('reasons'))
    _, su = node('/standby/v1/events', ev('START', employee_qr='WF|EMP|NOBODY', operation_qr=f'WF|OP|BN-OPA-{sfx}'))
    log('rules.unknown_employee_refused', su.get('status') == 'REJECTED', reasons=su.get('reasons'))

    # ---------------------------------------------------------------- latency + resources
    res0 = sh('systemctl show mesflow-standby -p MemoryCurrent -p CPUUsageNSec').stdout
    r = sh(f"python3 /root/bench_load.py --station BN-{sfx} --emp-prefix 'WF|EMP|BN{sfx}-' --op-qr 'WF|OP|BN-OPA-{sfx}' "
           f"--n {a.n} --first 10 --out /root/load1.json", timeout=900)
    load = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {'err': r.stderr[-300:]}
    res1 = sh('systemctl show mesflow-standby -p MemoryCurrent -p CPUUsageNSec; '
              'ps -o rss= -p $(systemctl show -p MainPID --value mesflow-standby); du -sb /var/lib/mesflow-standby | cut -f1').stdout.split()
    kv = lambda txt: {l.split('=', 1)[0]: l.split('=', 1)[1] for l in txt.split() if '=' in l}
    m0, m1 = kv(res0), kv(' '.join(res1[:2]))
    log('perf.event_write_latency', load.get('acked', 0) >= 2 * a.n * 0.95 and (load.get('p99_ms') or 9e9) < 500,
        **{k: load.get(k) for k in ('requests', 'acked', 'http', 'statuses', 'p50_ms', 'p95_ms', 'p99_ms', 'max_ms')},
        cpu_s=round((int(m1['CPUUsageNSec']) - int(m0['CPUUsageNSec'])) / 1e9, 2),
        service_rss_mb=round(int(res1[2]) / 1024, 1), memory_current_mb=round(int(m1['MemoryCurrent']) / 2**20, 1),
        data_dir_bytes=int(res1[3]))

    # ---------------------------------------------------------------- kill -9 mid-burst
    sh(f"nohup python3 /root/bench_load.py --station BN-{sfx} --emp-prefix 'WF|EMP|BN{sfx}-' --op-qr 'WF|OP|BN-OPA-{sfx}' "
       f"--n 1200 --first {a.n + 20} --out /root/load2.json >/root/load2.log 2>&1 &")
    time.sleep(1.5)
    pid = sh('systemctl show -p MainPID --value mesflow-standby').stdout.strip()
    sh('systemctl kill -s KILL mesflow-standby')
    for _ in range(120):
        if sh('test -s /root/load2.json && echo y').stdout.strip() == 'y':
            break
        time.sleep(1)
    l2 = json.loads(sh('cat /root/load2.json').stdout or '{}')
    stored = {x[0] for x in sqlite('/var/lib/mesflow-standby/standby.sqlite3', 'SELECT event_id FROM events')}
    ic = sqlite('/var/lib/mesflow-standby/standby.sqlite3', 'PRAGMA integrity_check')
    for _ in range(30):
        if sh('systemctl is-active mesflow-standby').stdout.strip() == 'active' and node('/standby/v1/health').get('ok') is not None:
            break
        time.sleep(1)
    pid2 = sh('systemctl show -p MainPID --value mesflow-standby').stdout.strip()
    mode = node(f'/standby/v1/mode?station_code=BN-{sfx}').get('mode')
    log('A.kill9_mid_write_restarts_no_acked_event_lost_mode_kept',
        pid2 not in ('', '0', pid) and set(l2.get('acked_ids', [])) <= stored and ic == [['ok']] and mode == 'EMERGENCY',
        acked=l2.get('acked'), retries=l2.get('retries_after_conn_error'), old_pid=pid, new_pid=pid2, stored=len(stored), integrity=ic, mode=mode)
    seqs = [x[0] for x in sqlite('/var/lib/mesflow-standby/standby.sqlite3', 'SELECT seq FROM events ORDER BY seq')]
    log('journal.seq_contiguous_no_reuse', seqs == list(range(1, len(seqs) + 1)), count=len(seqs), max=seqs[-1] if seqs else 0)

    # ---------------------------------------------------------------- §12 C: real ENOSPC on a small test volume
    sh('mkdir -p /mnt/sbfull && mount -t tmpfs -o size=16m,mode=0700 tmpfs /mnt/sbfull && chown mesflow-standby:mesflow-standby /mnt/sbfull '
       '&& install -d -m 0700 -o mesflow-standby -g mesflow-standby /var/backups/mesflow-standby-full', check=True)
    cfg2 = {**cfg, 'data_dir': '/mnt/sbfull', 'port': 8766, 'node_id': f'benchfull-{sfx}', 'min_free_mb': 0,
            'node_token_file': '/etc/mesflow-standby/node-full.token', 'backup_dir': '/var/backups/mesflow-standby-full'}
    put('/etc/mesflow-standby/config-full.json', json.dumps(cfg2)); put('/etc/mesflow-standby/node-full.token', tokens[f'benchfull-{sfx}'])
    start_full = ('systemd-run --unit sb-full --property=User=mesflow-standby --property=Group=mesflow-standby '
                  '--setenv=MESFLOW_STANDBY_CONFIG=/etc/mesflow-standby/config-full.json --setenv=PYTHONPATH=/opt/mesflow-standby '
                  '/usr/bin/python3 -m mesflow_standby serve; sleep 3')
    sh('nohup python3 /root/fwd.py 18080 %s 8080 >/dev/null 2>&1 & sleep 1' % api_ip)
    sh(start_full)
    code, ref = node('/standby/v1/snapshot/refresh', {}, port=8766)
    sh('pkill -f "fwd.py 18080"; sleep 1')
    code, j = node('/standby/v1/emergency/activate', {**act, 'station_code': f'BF-{sfx}'}, port=8766)
    log('C.test_instance_on_16MB_volume_active', code == 200, http=code, snapshot=ref.get('accepted'))
    fe = lambda i: {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'BF-{sfx}', 'source': 'MANUAL',
                    'employee_qr': f'WF|EMP|BN{sfx}-{i}', 'operation_qr': f'WF|OP|BN-OPA-{sfx}'}
    acked_before = []
    for i in range(a.n + 1300, a.n + 1330):
        c, o = node('/standby/v1/events', fe(i), port=8766)
        if c == 200 and o.get('committed'):
            acked_before.append(o['event_id'])
    sh('dd if=/dev/zero of=/mnt/sbfull/pad bs=64k 2>/dev/null; sync; df -k /mnt/sbfull | tail -1')
    full_codes, refused = [], None
    for i in range(a.n + 1330, a.n + 1430):
        c, o = node('/standby/v1/events', fe(i), port=8766)
        full_codes.append(c)
        if c != 200:
            refused = (c, o.get('code'), o.get('detail') or o.get('reason'))
            break
        acked_before.append(o['event_id'])
    log('C.real_enospc_fails_closed_507_no_fake_ack', refused is not None and refused[0] == 507 and refused[1] == 'JOURNAL_READ_ONLY',
        refused=refused, accepted_until_full=len(full_codes) - 1)
    c, o = node('/standby/v1/events', fe(a.n + 1440), port=8766)
    log('C.stays_read_only_until_space_freed', c == 507, http=c, code=o.get('code'))
    sh('rm -f /mnt/sbfull/pad; systemctl stop sb-full; sleep 1')
    stored2 = {x[0] for x in sqlite('/mnt/sbfull/standby.sqlite3', 'SELECT event_id FROM events')}
    log('C.acks_before_full_all_kept', set(acked_before) <= stored2, acked=len(acked_before), stored=len(stored2))
    sh(start_full)
    c, o = node('/standby/v1/events', fe(a.n + 1441), port=8766)
    seqs2 = [x[0] for x in sqlite('/mnt/sbfull/standby.sqlite3', 'SELECT seq FROM events ORDER BY seq')]
    ic2 = sqlite('/mnt/sbfull/standby.sqlite3', 'PRAGMA integrity_check')
    log('C.recovers_after_space_freed_seq_contiguous_integrity_ok', c == 200 and o.get('committed') and
        seqs2 == list(range(1, len(seqs2) + 1)) and ic2 == [['ok']], http=c, max_seq=seqs2[-1] if seqs2 else 0, integrity=ic2)
    sh('systemctl stop sb-full; umount /mnt/sbfull')

    # ---------------------------------------------------------------- drain survives a container restart (boot)
    code, d = node('/standby/v1/emergency/drain', {k: act[k] for k in ('station_code', 'username', 'pin')} | {'reason': 'bench drain'})
    log('drain.started', code == 200 and d.get('status') == 'DRAINING', http=code, open_sessions=len(d.get('open_sessions') or []))
    subprocess.run(['docker', 'restart', VM], check=True, capture_output=True); wait_boot(VM)
    for _ in range(20):
        if sh('systemctl is-active mesflow-standby').stdout.strip() == 'active':
            break
        time.sleep(1)
    time.sleep(2)
    mode = node(f'/standby/v1/mode?station_code=BN-{sfx}').get('mode')
    c, o = node('/standby/v1/events', ev('START', employee_qr=f'WF|EMP|BN{sfx}-5', operation_qr=f'WF|OP|BN-OPA-{sfx}'))
    log('A.container_restart_unit_starts_at_boot_still_draining_no_new_start', mode == 'DRAINING' and c == 409 and o.get('code') == 'DRAINING_NO_NEW_START',
        mode=mode, http=c, code=o.get('code'))

    # ---------------------------------------------------------------- package rollback keeps the journal
    before = sqlite('/var/lib/mesflow-standby/standby.sqlite3', 'SELECT count(*), max(seq) FROM events')
    r = sh('bash /root/install-dev.sh --rollback && sleep 3 && systemctl is-active mesflow-standby && readlink /opt/mesflow-standby')
    after = sqlite('/var/lib/mesflow-standby/standby.sqlite3', 'SELECT count(*), max(seq) FROM events')
    v = sh('sudo -u mesflow-standby env MESFLOW_STANDBY_CONFIG=/etc/mesflow-standby/config.json PYTHONPATH=/opt/mesflow-standby python3 -m mesflow_standby verify')
    log('rollback.to_previous_package_journal_kept', r.returncode == 0 and old in r.stdout and before == after and v.returncode == 0,
        active=r.stdout.strip().splitlines()[-1:], events=after, verify=(v.stdout or v.stderr).strip()[-120:])
    r = sh(f'bash /root/install-dev.sh --rollback {new} && sleep 3 && readlink /opt/mesflow-standby')
    mode = node(f'/standby/v1/mode?station_code=BN-{sfx}').get('mode')
    log('rollback.forward_again_explicit_mode_kept', r.returncode == 0 and new in r.stdout and mode == 'DRAINING', mode=mode)

    # ---------------------------------------------------------------- uninstall
    r = sh('bash /root/install-dev.sh --uninstall --purge-data; echo rc=$?')
    log('uninstall.purge_refused_while_events_unsettled', 'rc=1' in r.stdout and 'refusing to purge' in r.stdout, out=r.stdout.strip().splitlines()[-2:])
    r = sh('bash /root/install-dev.sh --uninstall; echo rc=$?; systemctl is-active mesflow-standby; ls /etc/systemd/system/mesflow-standby.service /opt/mesflow-standby /opt/mesflow-standby-releases 2>&1 | grep -c "No such"; '
           "test -s /var/lib/mesflow-standby/standby.sqlite3 && echo journal-kept; awk '$4==\"0A\" && $2 ~ /:223D$/' /proc/net/tcp | wc -l")
    o = r.stdout.split()
    log('uninstall.default_removes_service_keeps_journal', 'rc=0' in o and 'inactive' in o and 'journal-kept' in o and o[-1] == '0',
        out=o[-6:])
    boot_vm(VM + '2')
    for p in (a.new, a.new + '.sha256', a.install_script):
        subprocess.run(['docker', 'cp', p, f'{VM}2:/root/'], check=True)
    sh(f'cd /root && bash install-dev.sh /root/{new}.tar.gz --enable', vm=VM + '2')
    r = sh('bash /root/install-dev.sh --uninstall --purge-data; echo rc=$?; id mesflow-standby 2>&1 | grep -c "no such user"; '
           'ls -d /opt/mesflow-standby* /var/lib/mesflow-standby /var/backups/mesflow-standby /etc/mesflow-standby /etc/systemd/system/mesflow-standby.service 2>/dev/null | wc -l; '
           'systemctl list-units --all --no-legend "mesflow*" | wc -l', vm=VM + '2')
    o = r.stdout.split()
    log('uninstall.purge_on_fresh_install_leaves_nothing', 'rc=0' in o and o[-3:] == ['1', '0', '0'], out=o[-4:])
    subprocess.run(['docker', 'rm', '-f', VM + '2'], capture_output=True)

    (out / 'bench.json').write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    fails = [x['name'] for x in RESULTS if not x['ok']]
    print(f'SUMMARY {len(RESULTS) - len(fails)}/{len(RESULTS)} passed; fails={fails}')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
