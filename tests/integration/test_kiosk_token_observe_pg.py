"""Kiosk token telemetry for the observe -> enforce rollout (2026-12-03).

ESP firmware treats a 403 on START/FINISH as final and DROPS the
transaction, so enforcing #69's own-token gate on a fleet with a missing or
mismatched token would silently lose work. Every would-be refusal (and the
token state each heartbeat presents) is counted per device/route/reason in
kiosk_token_observations, so the switch to enforce is decided on evidence.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid

import pytest
import requests

from conftest import BASE_URL

pytestmark = [pytest.mark.postgres, pytest.mark.integration]

STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')
PREFIX = 'TOKOBS-'


@pytest.fixture()
def kiosk(db):
    token = secrets.token_urlsafe(32)
    device = f'{PREFIX}{uuid.uuid4()}'
    with db.cursor() as cur:
        cur.execute("INSERT INTO kiosk_identities(device_uuid,device_id,status,token_hash) VALUES(%s,'ESP32-OBS','ACTIVE',%s)",
                    (device, hashlib.sha256(token.encode()).hexdigest()))
    yield {'uuid': device, 'token': token}
    with db.cursor() as cur:
        for table in ('kiosk_token_observations', 'kiosk_status', 'kiosk_identities'):
            cur.execute(f"DELETE FROM {table} WHERE device_uuid LIKE %s", (PREFIX + '%',))


def _obs(db, device):
    with db.cursor() as cur:
        cur.execute("SELECT route,reason,outcome,hits FROM kiosk_token_observations WHERE device_uuid=%s ORDER BY route,reason,outcome", (device,))
        return {(r['route'], r['reason'], r['outcome']): r['hits'] for r in cur.fetchall()}


def _snapshot(base, kiosk, token=None):
    h = {'X-Device-UUID': kiosk['uuid']}
    if token is not None:
        h['X-Kiosk-Token'] = token
    return requests.get(f'{base}/api/kiosk/offline-snapshot', headers=h, timeout=20)


def test_enforced_refusals_are_counted_per_device_route_and_reason(db, kiosk):
    assert _snapshot(STRICT_URL, kiosk).status_code == 403
    assert _snapshot(STRICT_URL, kiosk).status_code == 403
    assert _snapshot(STRICT_URL, kiosk, secrets.token_urlsafe(32)).status_code == 403
    assert _snapshot(STRICT_URL, kiosk, kiosk['token']).status_code == 200
    obs = _obs(db, kiosk['uuid'])
    assert obs[('/api/kiosk/offline-snapshot', 'missing', 'refused')] == 2
    assert obs[('/api/kiosk/offline-snapshot', 'mismatch', 'refused')] == 1
    assert not [k for k in obs if k[1] == 'ok']                           # successful data calls are not written


def test_bridge_allows_only_tokenless_and_records_it(db, kiosk):
    # The compat API runs with MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1.
    assert _snapshot(BASE_URL, kiosk, secrets.token_urlsafe(32)).status_code == 403
    assert _snapshot(BASE_URL, kiosk).status_code == 200
    obs = _obs(db, kiosk['uuid'])
    assert obs[('/api/kiosk/offline-snapshot', 'missing', 'allowed_bridge')] == 1
    assert obs[('/api/kiosk/offline-snapshot', 'mismatch', 'refused')] == 1   # a later allow never hides it


def test_heartbeat_reports_token_state_without_refusing(db, kiosk):
    def hb(token=None):
        h = {'X-Kiosk-Token': token} if token is not None else {}
        return requests.post(f'{STRICT_URL}/api/station/heartbeat', json={'device_uuid': kiosk['uuid']}, headers=h, timeout=10)
    assert hb().status_code == 200
    assert hb(secrets.token_urlsafe(32)).status_code == 200
    assert hb(kiosk['token']).status_code == 200
    assert hb(kiosk['token']).status_code == 200
    obs = _obs(db, kiosk['uuid'])
    assert obs[('/api/station/heartbeat', 'missing', 'telemetry')] == 1
    assert obs[('/api/station/heartbeat', 'mismatch', 'telemetry')] == 1
    assert obs[('/api/station/heartbeat', 'ok', 'telemetry')] == 1          # sampled: at most one write per minute
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_token_observations SET last_seen_at=last_seen_at-interval '2 minutes' WHERE device_uuid=%s", (kiosk['uuid'],))
    assert hb(kiosk['token']).status_code == 200
    assert _obs(db, kiosk['uuid'])[('/api/station/heartbeat', 'ok', 'telemetry')] == 2
    with db.cursor() as cur:
        cur.execute("SELECT * FROM kiosk_token_observations WHERE device_uuid=%s", (kiosk['uuid'],))
        for row in cur.fetchall():
            assert kiosk['token'] not in str(row)                        # never stores the token itself


def test_a_revoked_then_reactivated_kiosk_is_refused_even_with_the_bridge(db, api, kiosk):
    """Review finding on #74: B8 leaves an ACTIVE identity with an empty hash
    after /status ACTIVE; the tokenless bridge must not reopen it by uuid."""
    with db.cursor() as cur:
        cur.execute("SELECT id FROM kiosk_identities WHERE device_uuid=%s", (kiosk['uuid'],))
        identity_id = cur.fetchone()['id']
    for status in ('PENDING', 'ACTIVE'):
        assert api.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status', json={'status': status}, timeout=10).status_code == 200
    r = _snapshot(BASE_URL, kiosk)                                       # compat API: bridge ON
    assert r.status_code == 403 and 'KIOSK_REENROLL_REQUIRED' in r.text
    assert _snapshot(BASE_URL, kiosk, kiosk['token']).status_code == 403  # the old token is dead too
