#!/usr/bin/env python3
"""72 h emergency capacity drill on the journal (synthetic, no Main).

Drives the real StandbyService.record_event() path (rules + SQLite commit with
synchronous=FULL + hash chain) through 72 simulated hours on a fake clock:
--stations stations x --rate events/hour each (START/FINISH pairs, 30 workers
per station). Reports commit latency percentiles over time, DB size, chain
verification time and backup time. Run on the target laptop for real numbers;
results from another machine are only indicative.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / 'tests'))
from conftest import T0, Clock, FakeMain, h, kdf, make_snapshot, signing, SEED, PUB, NODE, SITE  # noqa: E402,F401

from mesflow_standby.config import Config  # noqa: E402
from mesflow_standby.service import StandbyService  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True); ap.add_argument('--stations', type=int, default=10)
    ap.add_argument('--rate', type=int, default=120, help='events per station per hour')
    ap.add_argument('--hours', type=int, default=72); ap.add_argument('--workers', type=int, default=30)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    n_emp = a.stations * a.workers
    employees = [{'id': i, 'employee_no': f'E{i}', 'name': f'NV {i}', 'active': True,
                  'qr_sha256': h(f'WF|EMP|E{i}'), 'no_sha256': h(f'E{i}')} for i in range(1, n_emp + 1)]
    ops = [{'id': 100 + s, 'code': f'OP{s}', 'name': 'op', 'po_code': 'PO', 'startable': True, 'qc_hold': False,
            'qr_sha256': [h(f'WF|OP|OP{s}')]} for s in range(a.stations)]
    grants = [{'station_code': f'ST{s}', 'station_id': s + 1, 'node_id': NODE, 'epoch': 1,
               'valid_until': '2027-01-31T00:00:00+00:00'} for s in range(a.stations)]
    clock = Clock(T0 + 60)
    cfg = Config(data_dir=out / 'data', node_id=NODE, site_id=SITE, trusted_keys={'k1': PUB}, min_free_mb=0,
                 backup_dir=out / 'backup', max_soft_age_s=96 * 3600, max_hard_age_s=96 * 3600)
    svc = StandbyService(cfg, http=FakeMain(), clock=clock)
    assert svc.accept_snapshot(make_snapshot(employees=employees, operations=ops, grants=grants, open_sessions=[],
                                             soft_h=96, hard_h=96))['accepted']
    for s in range(a.stations):
        svc.activate(station_code=f'ST{s}', username='totruong', pin='12345678', reason='capacity drill 72h',
                     second_path='ADMIN_CONFIRMED', second_path_note='capacity drill')
    total = a.stations * a.rate * a.hours
    step = 3600.0 / (a.rate * a.stations)
    open_by_worker: dict[int, str] = {}
    lat, per_hour, statuses = [], [], {}
    t_start = time.perf_counter()
    for n in range(total):
        clock.t += step
        st = n % a.stations
        w = st * a.workers + (n // a.stations) % a.workers + 1
        if w in open_by_worker:
            body = {'event_id': str(uuid.uuid4()), 'event_type': 'FINISH', 'station_code': f'ST{st}', 'source': 'USB_HID',
                    'local_session_key': open_by_worker.pop(w), 'good_qty': 5, 'defect_qty': 0, 'rework_qty': 0}
        else:
            body = {'event_id': str(uuid.uuid4()), 'event_type': 'START', 'station_code': f'ST{st}', 'source': 'USB_HID',
                    'employee_qr': f'WF|EMP|E{w}', 'operation_qr': f'WF|OP|OP{st}'}
        t0 = time.perf_counter()
        r = svc.record_event(body)
        lat.append((time.perf_counter() - t0) * 1000)
        statuses[r['status']] = statuses.get(r['status'], 0) + 1
        if body['event_type'] == 'START' and r['status'] != 'REJECTED':
            open_by_worker[w] = r['session_key']
        if (n + 1) % (a.stations * a.rate) == 0:
            hour = lat[-a.stations * a.rate:]
            per_hour.append({'hour': len(per_hour) + 1, 'p50_ms': round(statistics.median(hour), 2),
                             'p99_ms': round(sorted(hour)[int(len(hour) * 0.99) - 1], 2), 'max_ms': round(max(hour), 2)})
            if len(per_hour) % 12 == 0:
                print(json.dumps(per_hour[-1]), flush=True)
    wall = time.perf_counter() - t_start
    db = cfg.db_path
    size_mb = (db.stat().st_size + sum(p.stat().st_size for p in db.parent.glob(db.name + '-*'))) / 1e6
    t0 = time.perf_counter(); problem = svc.journal.verify(); verify_s = time.perf_counter() - t0
    t0 = time.perf_counter(); bk = svc.backup(); backup_s = time.perf_counter() - t0
    report = {'events': total, 'stations': a.stations, 'rate_per_station_h': a.rate, 'hours': a.hours,
              'wall_s': round(wall, 1), 'events_per_s': round(total / wall, 1), 'statuses': statuses,
              'latency_ms': {'p50': round(statistics.median(lat), 2), 'p99': round(sorted(lat)[int(len(lat) * 0.99) - 1], 2),
                             'max': round(max(lat), 2)},
              'first_hour': per_hour[0], 'last_hour': per_hour[-1], 'db_mb': round(size_mb, 1),
              'verify_s': round(verify_s, 2), 'verify_problem': problem, 'backup_s': round(backup_s, 2),
              'backup_mb': round(Path(bk['path']).stat().st_size / 1e6, 1), 'chain_digest': bk['digest'][:16]}
    (out / 'capacity.json').write_text(json.dumps({'report': report, 'per_hour': per_hour}, indent=1))
    print('REPORT ' + json.dumps(report))
    ok = not problem and statuses.get('REJECTED', 0) == 0 and report['last_hour']['p99_ms'] < 250
    print('CAPACITY ' + ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
