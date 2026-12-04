"""DEV-only recovery checks (packaging/devtest/devtest_check.py): decision rules and safety."""
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / 'packaging' / 'devtest' / 'devtest_check.py'
spec = importlib.util.spec_from_file_location('devtest_check', SRC)
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)


def run(seq, *, threshold=3, gap=300, may=True, t0=1000.0, step=60.0):
    st, out = {}, []
    for i, ok in enumerate(seq):
        d, st = dc.decide(ok, st, t0 + i * step, threshold=threshold, gap_s=gap, may_restart=may)
        out.append(d)
    return out, st


def test_restart_only_after_threshold_consecutive_failures():
    out, st = run([False, False, True, False, False, False])
    assert out == ['FAIL', 'FAIL', 'OK', 'FAIL', 'FAIL', 'RESTART']
    assert st['restarts'] == 1 and st['fails'] == 0


def test_restart_is_rate_limited():
    out, st = run([False] * 9, threshold=3, gap=600, step=60)
    assert out.count('RESTART') == 1           # second burst falls inside the 600 s gap
    out, st = run([False] * 12, threshold=3, gap=300, step=60)
    assert out.count('RESTART') == 2


def test_hold_never_restarts_and_resets():
    out, st = run([False] * 10, may=False)
    assert set(out) == {'HOLD'} and st.get('restarts', 0) == 0 and st['fails'] == 0


class _H(BaseHTTPRequestHandler):
    calls = []

    def do_GET(self):
        _H.calls.append(('GET', self.path))
        body = {'/standby/v1/health': {'ok': True, 'read_only_reason': '', 'stations': [],
                                       'snapshot': {'state': 'FRESH', 'age_s': 5}},
                '/api/system/ready': {'status': 'ready'}}.get(self.path)
        self.send_response(200 if body else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body or {}).encode())

    def do_POST(self):                      # the check must never write
        _H.calls.append(('POST', self.path))
        self.send_response(405)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def fake():
    srv = ThreadingHTTPServer(('127.0.0.1', 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _H.calls.clear()
    yield srv.server_address[1]
    srv.shutdown()


def test_node_check_is_read_only_and_never_restarts_for_main_loss(fake, tmp_path, monkeypatch, capsys):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'active')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)
    # node healthy, Main unreachable (closed port): OK, logged, nothing restarted, nothing written
    for _ in range(5):
        rc = dc.main(['node', '--port', str(fake), '--main-port', '1', '--state', str(tmp_path / 's.json')])
        assert rc == 0
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line['decision'] == 'OK' and line['main'].startswith('MAIN_UNREACHABLE') and line['modes'] == ['NORMAL']
    assert restarts == [] and all(m == 'GET' for m, _ in _H.calls)


def test_node_check_restarts_only_own_unit_when_hung(tmp_path, monkeypatch, capsys):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'active')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)
    monkeypatch.setattr(dc.time, 'sleep', lambda s: None)
    args = ['node', '--unit', 'own-unit', '--port', '1', '--main-port', '1', '--state', str(tmp_path / 's.json')]
    rcs = [dc.main(args) for _ in range(3)]
    assert rcs == [1, 1, 1] and restarts == ['own-unit']


def test_node_check_leaves_a_deliberately_stopped_unit_alone(tmp_path, monkeypatch):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'inactive')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)
    monkeypatch.setattr(dc.time, 'sleep', lambda s: None)
    for _ in range(6):
        dc.main(['node', '--port', '1', '--main-port', '1', '--state', str(tmp_path / 's.json')])
    assert restarts == []


def test_route_check_does_not_restart_when_main_is_down_locally(tmp_path, monkeypatch):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'active')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)

    class R:
        returncode, stdout = 7, '000'
    monkeypatch.setattr(dc.subprocess, 'run', lambda *a, **k: R())
    for _ in range(5):   # outage drill: Main stopped on purpose -> HOLD, never restart, never start containers
        assert dc.main(['route', '--main-port', '1', '--fail-threshold', '2', '--state', str(tmp_path / 'r.json')]) == 1
    assert restarts == []


def test_route_check_restarts_route_when_main_up_but_far_end_dead(fake, tmp_path, monkeypatch):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'active')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)

    class R:
        returncode, stdout = 7, '000'       # ssh ok, curl on the laptop could not connect
    monkeypatch.setattr(dc.subprocess, 'run', lambda *a, **k: R())
    for _ in range(2):
        dc.main(['route', '--main-port', str(fake), '--fail-threshold', '2', '--state', str(tmp_path / 'r.json')])
    assert restarts == ['sbkiosk-route']


def test_route_check_does_not_restart_when_laptop_unreachable(fake, tmp_path, monkeypatch):
    restarts = []
    monkeypatch.setattr(dc, 'unit_state', lambda u: 'active')
    monkeypatch.setattr(dc, 'restart_unit', lambda u: restarts.append(u) or 0)

    class R:
        returncode, stdout = 255, ''
    monkeypatch.setattr(dc.subprocess, 'run', lambda *a, **k: R())
    for _ in range(5):
        dc.main(['route', '--main-port', str(fake), '--fail-threshold', '2', '--state', str(tmp_path / 'r.json')])
    assert restarts == []


def test_unit_files_are_dev_only_loopback_and_bounded():
    d = SRC.parent
    route = (d / 'sbkiosk-route.service').read_text()
    assert '-R 127.0.0.1:18421:127.0.0.1:18421' in route and 'StartLimitIntervalSec=0' in route
    assert 'RestartMaxDelaySec=120' in route and 'ExitOnForwardFailure=yes' in route
    node = (d / 'mesflow-standby-devtest.service').read_text()
    assert 'ExecStartPre=/usr/bin/python3 -m mesflow_standby verify' in node and 'RestartMaxDelaySec=60' in node
    for f in (p for p in d.iterdir() if p.is_file()):
        t = f.read_text()
        assert 'sudo' not in t.replace('no sudo', '') and 'mesflow.net' not in t and '0.0.0.0' not in t
