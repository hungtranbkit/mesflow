import hashlib
import importlib.util
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Main's signer, loaded by path (it imports nothing from mesflow): every test
# here therefore also proves Main-signed snapshots verify on the standby.
_spec = importlib.util.spec_from_file_location(
    'main_signing', ROOT.parent / 'app' / 'mesflow' / 'domain' / 'standby_signing.py')
signing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signing)

from mesflow_standby.config import Config  # noqa: E402
from mesflow_standby.service import StandbyService  # noqa: E402

SEED = bytes.fromhex('11' * 32)
PUB = signing.public_key(SEED).hex()
NODE = 'node-dev-1'
SITE = 'SITE-DEV'
T0 = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc).timestamp()


def h(text):
    return hashlib.sha256(str(text).strip().upper().encode()).hexdigest()


def kdf(pin, salt='aa' * 16, iterations=1000):
    return {'alg': 'pbkdf2_sha256', 'iterations': iterations, 'salt': salt,
            'hash': hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(salt), iterations).hex()}


def iso(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


def make_snapshot(version=1, issued=T0, soft_h=12, hard_h=72, node=NODE, site=SITE, grant=True, **over):
    doc = {
        'schema': 'mesflow.standby_snapshot/1', 'site_id': site, 'node_id': node, 'version': version,
        'issued_at': iso(issued), 'soft_expires_at': iso(issued + soft_h * 3600),
        'hard_expires_at': iso(issued + hard_h * 3600),
        'employees': [
            {'id': 1, 'employee_no': 'E001', 'name': 'An', 'active': True, 'qr_sha256': h('WF|EMP|E001'), 'no_sha256': h('E001')},
            {'id': 2, 'employee_no': 'E002', 'name': 'Bình', 'active': True, 'qr_sha256': h('WF|EMP|E002'), 'no_sha256': h('E002')},
            {'id': 3, 'employee_no': 'E003', 'name': 'Cúc', 'active': True, 'qr_sha256': h('WF|EMP|E003'), 'no_sha256': h('E003')},
            {'id': 4, 'employee_no': 'E004', 'name': 'Dũng', 'active': True, 'qr_sha256': h('WF|EMP|E004'), 'no_sha256': h('E004')},
        ],
        'operations': [
            {'id': 10, 'code': 'OP10', 'name': 'Cắt', 'po_code': 'PO1', 'startable': True, 'qc_hold': False,
             'qr_sha256': [h('WF|OP|OP10')]},
            {'id': 11, 'code': 'OP11', 'name': 'QC chờ', 'po_code': 'PO1', 'startable': True, 'qc_hold': True,
             'qr_sha256': [h('WF|OP|OP11')]},
            {'id': 12, 'code': 'OP12', 'name': 'Chưa sẵn sàng', 'po_code': 'PO1', 'startable': False,
             'blocked_reason': 'WAITING_INPUT', 'qc_hold': False, 'qr_sha256': [h('WF|OP|OP12')]},
        ],
        'open_sessions': [{'id': 900, 'employee_id': 4, 'operation_id': 10, 'station_code': 'ST1',
                           'started_at': iso(issued - 600)}],
        'activators': [
            {'username': 'totruong', 'role': 'supervisor', 'pin_kdf': kdf('12345678')},
            {'username': 'admin', 'role': 'admin', 'pin_kdf': kdf('adminpin1')},
            {'username': 'viewer', 'role': 'viewer', 'pin_kdf': kdf('viewer123')},
        ],
        'grants': ([{'station_code': 'ST1', 'station_id': 1, 'node_id': node, 'epoch': 3,
                     'valid_until': iso(issued + 30 * 24 * 3600)}] if grant else []),
        'revocations': {'employee_ids': [], 'activators': [], 'key_ids': []},
    }
    doc.update(over)
    return signing.sign_document(SEED, 'k1', doc)


class Clock:
    def __init__(self, t=T0 + 60):
        self.t = t

    def __call__(self):
        return self.t


class FakeMain:
    """Stand-in for Main's HTTP API; `ready` toggles the failure probe."""

    def __init__(self):
        self.ready = False
        self.calls = []
        self.snapshot = None
        self.import_handler = None
        self.routes = {}

    def request(self, method, path, body=None, *, auth=True, timeout=None):
        self.calls.append((method, path))
        if path == '/api/system/ready':
            if not self.ready:
                raise OSError('connection refused')
            return 200, {'status': 'ready'}
        if path == '/api/standby/v1/snapshot':
            return (200, self.snapshot) if self.snapshot else (503, {})
        if path == '/api/standby/v1/import' and self.import_handler:
            return self.import_handler(body)
        for prefix, fn in self.routes.items():
            if path.startswith(prefix):
                return fn(method, path, body)
        return 404, {}


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def main():
    return FakeMain()


@pytest.fixture
def make_service(tmp_path, clock, main):
    def factory(**cfg_over):
        cfg = Config(data_dir=tmp_path / 'data', node_id=NODE, site_id=SITE, trusted_keys={'k1': PUB},
                     min_free_mb=0, backup_dir=tmp_path / 'backup', main_base_url='http://main.invalid')
        for k, v in cfg_over.items():
            setattr(cfg, k, v)
        return StandbyService(cfg, http=main, clock=clock)
    return factory


@pytest.fixture
def svc(make_service):
    s = make_service()
    assert s.accept_snapshot(make_snapshot())['accepted']
    return s


@pytest.fixture
def active(svc):
    svc.activate(station_code='ST1', username='totruong', pin='12345678', reason='Main không phản hồi, đã gọi IT',
                 second_path='PHONE_4G', second_path_note='4G cũng lỗi')
    return svc


def ev(kind='START', emp='WF|EMP|E001', op='WF|OP|OP10', **over):
    body = {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': 'ST1', 'source': 'USB_HID',
            'client_time': '2026-12-03T08:05:00Z'}
    if kind == 'START':
        body.update(employee_qr=emp, operation_qr=op)
    body.update(over)
    return body
