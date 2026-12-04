#!/usr/bin/env python3
"""DEV-ONLY health / recovery checks for the user-level Local Standby bench. Never production.

  devtest_check.py node  [--unit mesflow-standby-devtest] [--port 8765] [--main-port 18421]
  devtest_check.py route [--unit sbkiosk-route] [--host kiosk] [--main-port 18421]

node  (runs on the kiosk laptop, user timer)
      GET the node's /standby/v1/health. Main is probed through the private route only to LOG it.
      After --fail-threshold consecutive failures while the unit is `active` (process up but not
      answering) it restarts ONLY its own unit, at most once per --restart-gap-s.
      It never activates Emergency, never hands back, never POSTs to the node or Main: losing Main
      is reported (MAIN_UNREACHABLE), not acted on. Emergency stays an explicit supervisor action.
route (runs on Dell, user timer)
      Is the synthetic DEV Main ready on Dell loopback? Does it answer end to end through
      `ssh <host>` -> laptop loopback:<main-port>? When Main is ready locally but the far end fails
      --fail-threshold times, restarts ONLY the route unit (a fresh connection through a stale remote
      listener also makes the laptop's sshd drop a dead session). Main down locally -> log only:
      an outage drill stops it on purpose and the check never starts containers.
Units deliberately stopped (`inactive`) are left alone in both modes.

Prints ONE line per run (status codes and field names only: health/ready bodies carry no secrets).
Exit 0 = healthy, 1 = unhealthy (also during a deliberate outage: the decision field then says HOLD,
meaning nothing was restarted). Failures show in `systemctl --user --failed` and the journal.
Stdlib only.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def decide(ok: bool, state: dict, now: float, *, threshold: int, gap_s: float, may_restart: bool) -> tuple[str, dict]:
    """Pure decision: OK | FAIL | RESTART | HOLD. HOLD = failing but a restart is not ours to do now."""
    st = dict(state)
    if ok:
        st['fails'] = 0
        return 'OK', st
    if not may_restart:
        st['fails'] = 0          # e.g. Main down locally / unit deliberately stopped: not a route/node fault
        return 'HOLD', st
    st['fails'] = int(st.get('fails', 0)) + 1
    if st['fails'] >= threshold and now - float(st.get('last_restart', 0)) >= gap_s:
        st['fails'] = 0
        st['last_restart'] = now
        st['restarts'] = int(st.get('restarts', 0)) + 1
        return 'RESTART', st
    return 'FAIL', st


def http_get(port: int, path: str, timeout: float = 5.0) -> tuple[int, dict]:
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        c.request('GET', path, headers={'Host': f'127.0.0.1:{port}'})
        r = c.getresponse()
        raw = r.read(65536)
        try:
            body = json.loads(raw or b'{}')
        except ValueError:
            body = {}
        return r.status, body if isinstance(body, dict) else {}
    finally:
        c.close()


def main_ready(port: int) -> tuple[bool, str]:
    try:
        status, body = http_get(port, '/api/system/ready')
    except OSError as exc:
        return False, type(exc).__name__
    return status == 200 and body.get('status') == 'ready', f'HTTP_{status}'


def unit_state(unit: str) -> str:
    r = subprocess.run(['systemctl', '--user', 'is-active', unit], capture_output=True, text=True, timeout=15)
    return (r.stdout.strip() or 'unknown').split()[0]


def restart_unit(unit: str) -> int:
    return subprocess.run(['systemctl', '--user', 'restart', '--no-block', unit], timeout=30).returncode


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_state(path: Path, st: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(st))
    os.replace(tmp, path)


def check_node(a) -> tuple[bool, bool, dict]:
    info: dict = {}
    ok = False
    for _ in range(2):                      # one retry: a busy single request must not count as a failure
        try:
            status, body = http_get(a.port, '/standby/v1/health')
            snap = body.get('snapshot') or {}
            info.update(node=f'HTTP_{status}', snapshot=snap.get('state'), snapshot_age_s=snap.get('age_s'),
                        read_only=body.get('read_only_reason') or '',
                        modes=sorted({s.get('mode') for s in body.get('stations') or []}) or ['NORMAL'])
            ok = status == 200 and bool(body.get('ok'))
        except OSError as exc:
            info['node'] = type(exc).__name__
        if ok:
            break
        time.sleep(2)
    m_ok, m_detail = main_ready(a.main_port)
    info['main'] = 'MAIN_REACHABLE' if m_ok else f'MAIN_UNREACHABLE({m_detail})'   # info only, never acted on
    st = unit_state(a.unit)
    info['unit'] = st
    return ok, st == 'active', info


def check_route(a) -> tuple[bool, bool, dict]:
    info: dict = {}
    local_ok, local_detail = main_ready(a.main_port)
    info['main_local'] = 'READY' if local_ok else f'DOWN({local_detail})'
    st = unit_state(a.unit)
    info['unit'] = st
    cmd = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', a.host,
           f"curl -s -m 8 -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{a.main_port}/api/system/ready"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        reach, code = r.returncode != 255, (r.stdout.strip() or '000')
    except subprocess.TimeoutExpired:
        reach, code = False, 'timeout'
    info['far_end'] = f'HTTP_{code}' if reach else 'LAPTOP_UNREACHABLE'
    ok = reach and code == '200'
    # Restart the route only when it is the route that is broken: Main up here, laptop reachable,
    # unit meant to run. A deliberate outage drill (Main stopped) or a powered-off laptop is not.
    return ok, local_ok and reach and st in ('active', 'activating'), info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=('node', 'route'))
    ap.add_argument('--unit')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--main-port', type=int, default=18421)
    ap.add_argument('--host', default='kiosk')
    ap.add_argument('--fail-threshold', type=int, default=3)
    ap.add_argument('--restart-gap-s', type=float, default=300)
    ap.add_argument('--state')
    ap.add_argument('--dry-run', action='store_true', help='never restart, only report the decision')
    a = ap.parse_args(argv)
    a.unit = a.unit or ('mesflow-standby-devtest' if a.mode == 'node' else 'sbkiosk-route')
    state_path = Path(a.state or Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state'))
                      / 'mesflow-standby-devtest' / f'{a.mode}-check.json')
    ok, may_restart, info = (check_node if a.mode == 'node' else check_route)(a)
    decision, st = decide(ok, load_state(state_path), time.time(), threshold=a.fail_threshold,
                          gap_s=a.restart_gap_s, may_restart=may_restart)
    if decision == 'RESTART' and not a.dry_run:
        info['restart_rc'] = restart_unit(a.unit)
    st['last'] = {'at': int(time.time()), 'decision': decision}
    save_state(state_path, st)
    print(json.dumps({'check': a.mode, 'decision': decision, 'fails': st.get('fails', 0),
                      'restarts': st.get('restarts', 0), **info}, sort_keys=True))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
