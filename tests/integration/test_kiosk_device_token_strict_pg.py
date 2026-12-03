"""Legacy ESP data/mutation routes require the kiosk's OWN token (2026-12-03
trust-boundary audit), against the STRICT API (production defaults).

Before: /api/kiosk/offline-snapshot, /api/station/events/sync,
/api/kiosk/offline-sync, /api/kiosk/reconcile and /api/session/group/start|
finish identified the device by its public device_uuid alone. Anyone who knew
a uuid (maintenance page, every request, and the same value on DEV and
PRODUCTION for one board) could read the active roster with badge QR values
and post START/FINISH as that kiosk.

Proves: no token, another kiosk's valid token, or a token from a different
server -> 403 KIOSK_TOKEN_REQUIRED, with no roster in the body and no event
written; the kiosk's own token -> unchanged behavior; telemetry heartbeat is
unchanged (still identity-only, by design).
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid

import pytest
import requests

pytestmark = [pytest.mark.postgres, pytest.mark.integration]

STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')
PREFIX = 'TOKBIND-'


@pytest.fixture()
def kiosks(db):
    suffix = uuid.uuid4().hex[:8]
    with db.cursor() as cur:
        cur.execute("INSERT INTO stations(code,name,workshop,production_line) VALUES(%s,'TokBind','TEST','TEST') RETURNING id,code",
                    (f'TB-{suffix}',))
        station = cur.fetchone()
        made = {}
        for name in ('a', 'b'):
            token = secrets.token_urlsafe(32)
            device = f'{PREFIX}{name}-{uuid.uuid4()}'
            cur.execute("INSERT INTO kiosk_identities(device_uuid,device_id,status,station_id,token_hash) "
                        "VALUES(%s,%s,'ACTIVE',%s,%s)",
                        (device, f'ESP32-TB-{name}', station['id'], hashlib.sha256(token.encode()).hexdigest()))
            made[name] = {'uuid': device, 'token': token}
    yield {'station': station, **made}
    with db.cursor() as cur:
        cur.execute("DELETE FROM kiosk_client_events WHERE kiosk_id LIKE %s", (PREFIX + '%',))
        for table in ('kiosk_status', 'kiosk_identities'):
            cur.execute(f"DELETE FROM {table} WHERE device_uuid LIKE %s", (PREFIX + '%',))
        cur.execute("DELETE FROM stations WHERE id=%s", (station['id'],))


def _headers(kiosk, token=None):
    h = {'X-Device-ID': 'ESP32-KIOSK-001', 'X-Device-UUID': kiosk['uuid']}
    if token is not None:
        h['X-Kiosk-Token'] = token
    return h


def _forbidden(r):
    assert r.status_code == 403, (r.status_code, r.text[:300])
    body = r.json()
    assert 'KIOSK_TOKEN_REQUIRED' in str(body.get('message') or body.get('error'))
    assert 'workers' not in body and 'operations' not in body and 'results' not in body


def _snapshot(kiosk, token=None):
    return requests.get(f'{STRICT_URL}/api/kiosk/offline-snapshot', headers=_headers(kiosk, token), timeout=30)


def test_snapshot_requires_the_kiosks_own_token(kiosks):
    a, b = kiosks['a'], kiosks['b']
    _forbidden(_snapshot(a))                                   # uuid alone
    _forbidden(_snapshot(a, token=b['token']))                 # another kiosk's valid token
    _forbidden(_snapshot(a, token=secrets.token_urlsafe(32)))  # e.g. a token from another server
    ok = _snapshot(a, token=a['token'])
    assert ok.status_code == 200, ok.text[:300]
    assert ok.json()['ok'] is True and 'workers' in ok.json()


def _event(kiosk, seq):
    return {'client_event_id': f'{kiosk["uuid"]}-{seq}', 'event_id': f'{kiosk["uuid"]}-{seq}', 'event_type': 'START',
            'local_sequence': seq, 'local_session_id': f'{kiosk["uuid"]}-S', 'worker_qr': 'WF|EMP|NOPE',
            'operation_qr': 'WF|OP|NOPE', 'device_uptime_ms': 100}


@pytest.mark.parametrize('path', ['/api/station/events/sync', '/api/kiosk/offline-sync'])
def test_event_sync_without_own_token_writes_nothing(db, kiosks, path):
    a, b = kiosks['a'], kiosks['b']
    body = {'device_uuid': a['uuid'], 'station_code': kiosks['station']['code'], 'events': [_event(a, 1)]}
    for token in (None, b['token']):
        _forbidden(requests.post(f'{STRICT_URL}{path}', json=body, headers=_headers(a, token), timeout=15))
    with db.cursor() as cur:
        cur.execute("SELECT count(*) n FROM kiosk_client_events WHERE kiosk_id=%s", (a['uuid'],))
        assert cur.fetchone()['n'] == 0
    ok = requests.post(f'{STRICT_URL}{path}', json=body, headers=_headers(a, a['token']), timeout=15)
    assert ok.status_code == 200 and len(ok.json()['results']) == 1, ok.text[:300]


def test_reconcile_and_group_routes_require_own_token(kiosks):
    a, b = kiosks['a'], kiosks['b']
    rec = {'device_uuid': a['uuid'], 'sequence_min': 0, 'sequence_max': 0, 'recent_event_ids': []}
    _forbidden(requests.post(f'{STRICT_URL}/api/kiosk/reconcile', json=rec, headers=_headers(a), timeout=15))
    assert requests.post(f'{STRICT_URL}/api/kiosk/reconcile', json=rec, headers=_headers(a, a['token']),
                         timeout=15).status_code == 200
    start = {'device_uuid': a['uuid'], 'worker_qr': 'WF|EMP|NOPE', 'operation_qrs': ['WF|OP|NOPE'],
             'station_code': kiosks['station']['code']}
    _forbidden(requests.post(f'{STRICT_URL}/api/session/group/start', json=start, headers=_headers(a, b['token']), timeout=15))
    fin = {'device_uuid': a['uuid'], 'items': [{'session_id': 0}]}
    _forbidden(requests.post(f'{STRICT_URL}/api/session/group/finish', json=fin, headers=_headers(a), timeout=15))
    # With its own token the request reaches business validation (unknown QR), not the token gate.
    r = requests.post(f'{STRICT_URL}/api/session/group/start', json=start, headers=_headers(a, a['token']), timeout=15)
    assert 'KIOSK_TOKEN_REQUIRED' not in r.text


def test_telemetry_heartbeat_is_unchanged(kiosks):
    a = kiosks['a']
    r = requests.post(f'{STRICT_URL}/api/station/heartbeat', json={'device_uuid': a['uuid'], 'ui_state': 'IDLE'},
                      headers=_headers(a), timeout=15)
    assert r.status_code == 200 and r.json()['ok'] is True
