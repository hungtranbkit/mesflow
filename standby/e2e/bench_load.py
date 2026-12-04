#!/usr/bin/env python3
"""Load client for the Local Standby bench (runs ON the bench machine, talks to the node on loopback).

    bench_load.py --port 8765 --station S --emp-prefix 'WF|EMP|X-' --op-qr 'WF|OP|Y' --n 300 --first 100 --out f.json

For each i: START (employee i) then FINISH of the returned session. A dropped connection resends the
SAME body (same event_id) until the node answers, as the kiosk does, so a kill -9 mid-run must lose no
ACKed event. Latency is measured per request that got an answer. Writes JSON; prints one summary line.
Stdlib only; synthetic QR codes only.
"""
from __future__ import annotations

import argparse
import http.client
import json
import time
import uuid


def post(port: int, path: str, body: dict, timeout: float = 10.0):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        c.request('POST', path, json.dumps(body), {'Content-Type': 'application/json', 'X-Standby-Client': 'kiosk',
                                                    'Host': f'127.0.0.1:{port}', 'Origin': f'http://127.0.0.1:{port}'})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b'{}')
    finally:
        c.close()


def send(port, body, lat, retries, deadline):
    while True:
        t0 = time.perf_counter()
        try:
            status, out = post(port, '/standby/v1/events', body)
            lat.append((time.perf_counter() - t0) * 1000)
            return status, out
        except OSError:
            retries[0] += 1
            if time.time() > deadline:
                raise
            time.sleep(0.2)


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 2) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765); ap.add_argument('--station', required=True)
    ap.add_argument('--emp-prefix', required=True); ap.add_argument('--op-qr', required=True)
    ap.add_argument('--n', type=int, default=100); ap.add_argument('--first', type=int, default=100)
    ap.add_argument('--out', required=True); ap.add_argument('--deadline-s', type=float, default=180)
    a = ap.parse_args()
    deadline = time.time() + a.deadline_s
    lat, retries, acked, statuses, codes = [], [0], [], {}, {}
    for i in range(a.first, a.first + a.n):
        for kind in ('START', 'FINISH'):
            body = {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': a.station, 'source': 'USB_HID',
                    'client_time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
            if kind == 'START':
                body.update(employee_qr=f'{a.emp_prefix}{i}', operation_qr=a.op_qr)
            else:
                if not key:
                    continue
                body.update(local_session_key=key, good_qty=1, defect_qty=0, rework_qty=0)
            status, out = send(a.port, body, lat, retries, deadline)
            codes[status] = codes.get(status, 0) + 1
            if status == 200 and out.get('committed'):
                acked.append(out['event_id'])
                statuses[out.get('status')] = statuses.get(out.get('status'), 0) + 1
            key = out.get('session_key') if kind == 'START' and status == 200 else None
    res = {'requests': len(lat), 'acked': len(acked), 'retries_after_conn_error': retries[0], 'http': codes,
           'statuses': statuses, 'p50_ms': pct(lat, 50), 'p95_ms': pct(lat, 95), 'p99_ms': pct(lat, 99),
           'max_ms': round(max(lat), 2) if lat else None, 'acked_ids': acked}
    with open(a.out, 'w') as f:
        json.dump(res, f)
    print(json.dumps({k: v for k, v in res.items() if k != 'acked_ids'}))


if __name__ == '__main__':
    main()
