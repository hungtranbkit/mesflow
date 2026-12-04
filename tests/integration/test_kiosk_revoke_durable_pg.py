"""Kiosk credential revocation is durable (2026-12-03 trust-boundary audit, B8).

Before: POST /api/kiosk-management/<id>/status {PENDING|DISABLED} only flipped
the status and KEPT token_hash, so a later {ACTIVE} silently revived the old
(possibly leaked) token. Now leaving ACTIVE clears the hash in the same
statement, a DB CHECK forbids a hash on a non-ACTIVE row, any open approval
window is closed, and a new credential exists only through the device's own
claim after an explicit admin approval. Also covers authorization, the CSRF
guard, the audit trail and isolation from other kiosks.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = [pytest.mark.postgres, pytest.mark.integration]

STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')
PREFIX = 'REVOKE-B8-'


@pytest.fixture(autouse=True)
def _cleanup(db):
    yield
    with db.cursor() as cur:
        cur.execute("DELETE FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id IN "
                    "(SELECT id::text FROM kiosk_identities WHERE device_uuid LIKE %s)", (PREFIX + '%',))
        cur.execute("DELETE FROM kiosk_status WHERE device_uuid LIKE %s", (PREFIX + '%',))
        cur.execute("DELETE FROM kiosk_identities WHERE device_uuid LIKE %s", (PREFIX + '%',))


@pytest.fixture()
def station(db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO stations(code,name,workshop,production_line) VALUES(%s,'Revoke B8','TEST','TEST') RETURNING id,code",
                    (f'B8-{uuid.uuid4().hex[:8]}',))
        row = cur.fetchone()
    yield row
    with db.cursor() as cur:
        cur.execute("DELETE FROM stations WHERE id=%s", (row['id'],))


def _connect(device, secret):
    return requests.post(f'{STRICT_URL}/api/kiosk/connect', timeout=10, json={
        'device_uuid': device, 'device_id': 'ESP32-KIOSK-001', 'device_secret': secret,
        'firmware_version': '5.6.17', 'hardware_profile': 'es3c28p-n16r8-m910-gm65uart1'})


def _row(db, device):
    with db.cursor() as cur:
        cur.execute("SELECT * FROM kiosk_identities WHERE device_uuid=%s", (device,))
        return cur.fetchone()


def _status(client, identity_id, status, **kw):
    return client.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status', json={'status': status}, timeout=10, **kw)


def _approve(api, identity_id, station_id):
    r = api.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/approve-enrollment', json={'station_id': station_id}, timeout=10)
    assert r.status_code == 200, r.text
    return r


def _enrolled(api, db, station):
    """A hardware kiosk enrolled the real way: connect -> approve -> claim."""
    device, secret = f'{PREFIX}{uuid.uuid4()}', secrets.token_hex(32)
    assert _connect(device, secret).status_code == 403          # PENDING, code shown
    identity = _row(db, device)
    _approve(api, identity['id'], station['id'])
    claim = _connect(device, secret)
    assert claim.status_code == 200 and claim.json()['enrolled'] is True, claim.text
    return {'device': device, 'secret': secret, 'id': identity['id'], 'token': claim.json()['kiosk_token']}


def _token_ok(k, token):
    r = requests.post(f'{STRICT_URL}/api/kiosk/heartbeat', json={'device_uuid': k['device']},
                      headers={'X-Kiosk-Token': token}, timeout=10)
    return r.status_code == 200


@pytest.mark.parametrize('revoke_to', ['PENDING', 'DISABLED'])
def test_revoke_clears_the_hash_and_reactivation_cannot_revive_the_old_token(api, db, station, revoke_to):
    k = _enrolled(api, db, station)
    assert _token_ok(k, k['token'])
    r = _status(api, k['id'], revoke_to)
    assert r.status_code == 200, r.text
    item = r.json()['item']
    assert item['status'] == revoke_to and item['token_revoked'] is True and item['previous_status'] == 'ACTIVE'
    assert 'token_hash' not in item and 'enroll_secret_hash' not in item     # never echoed to the browser
    assert _row(db, k['device'])['token_hash'] == ''
    assert not _token_ok(k, k['token'])
    # The B8 bug: an explicit status flip back to ACTIVE used to revive it.
    assert _status(api, k['id'], 'ACTIVE').status_code == 200
    assert _row(db, k['device'])['token_hash'] == ''
    assert not _token_ok(k, k['token'])
    with db.cursor() as cur:
        cur.execute("SELECT details_json::jsonb d FROM audit_logs WHERE action='KIOSK_STATUS_CHANGE' AND entity_id=%s ORDER BY id",
                    (str(k['id']),))
        trail = [row['d'] for row in cur.fetchall()]
    assert [t['status'] for t in trail] == [revoke_to, 'ACTIVE']
    assert trail[0]['token_revoked'] is True and trail[0]['previous_status'] == 'ACTIVE' and trail[1]['token_revoked'] is False
    assert all('token' not in key or key == 'token_revoked' for t in trail for key in t)


def test_reenrollment_issues_a_new_single_use_credential(api, db, station):
    k = _enrolled(api, db, station)
    assert _status(api, k['id'], 'PENDING').status_code == 200
    pending = _connect(k['device'], k['secret'])
    assert pending.status_code == 403 and pending.json()['error'] == 'KIOSK_ENROLLMENT_PENDING'
    _approve(api, k['id'], station['id'])
    # Two concurrent claims: exactly one credential is minted.
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: _connect(k['device'], k['secret']), range(2)))
    winners = [c for c in claims if c.status_code == 200]
    assert len(winners) == 1, [c.text for c in claims]
    new = winners[0].json()['kiosk_token']
    assert new != k['token']
    row = _row(db, k['device'])
    assert row['status'] == 'ACTIVE' and row['token_hash'] == hashlib.sha256(new.encode()).hexdigest()
    assert row['enroll_approved_until'] is None and row['enroll_station_id'] is None
    assert _token_ok(k, new)
    assert not _token_ok(k, k['token'])
    assert _connect(k['device'], k['secret']).status_code == 403        # claim is single-use
    with db.cursor() as cur:
        cur.execute("SELECT action FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id=%s ORDER BY id", (str(k['id']),))
        actions = [r['action'] for r in cur.fetchall()]
    assert actions[-3:] == ['KIOSK_STATUS_CHANGE', 'KIOSK_ENROLLMENT_APPROVE', 'KIOSK_ENROLLMENT_CLAIMED']


def test_a_wrong_secret_cannot_claim_the_reenrollment(api, db, station):
    k = _enrolled(api, db, station)
    assert _status(api, k['id'], 'PENDING').status_code == 200
    _approve(api, k['id'], station['id'])
    thief = _connect(k['device'], secrets.token_hex(32))
    assert thief.status_code == 403 and 'kiosk_token' not in thief.text
    assert _row(db, k['device'])['status'] == 'PENDING'


def test_leaving_pending_closes_an_open_approval_window(api, db, station):
    k = _enrolled(api, db, station)
    assert _status(api, k['id'], 'PENDING').status_code == 200
    _approve(api, k['id'], station['id'])
    assert _status(api, k['id'], 'DISABLED').status_code == 200
    assert _status(api, k['id'], 'PENDING').status_code == 200
    row = _row(db, k['device'])
    assert row['enroll_approved_until'] is None and row['enroll_station_id'] is None
    r = _connect(k['device'], k['secret'])
    assert r.status_code == 403 and r.json()['error'] == 'KIOSK_ENROLLMENT_PENDING'   # needs a fresh approval


def test_a_legacy_non_active_row_with_a_hash_cannot_be_revived(api, db, station):
    """Data written before this fix (or by hand) may still be DISABLED with a
    hash. Migration 0061 clears those; independently, re-activation through
    the status route drops any such hash instead of reviving it."""
    k = _enrolled(api, db, station)
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_identities SET status='DISABLED' WHERE id=%s", (k['id'],))   # hash kept, old-app style
    assert not _token_ok(k, k['token'])
    r = _status(api, k['id'], 'ACTIVE')
    assert r.status_code == 200 and r.json()['item']['token_revoked'] is True
    assert _row(db, k['device'])['token_hash'] == ''
    assert not _token_ok(k, k['token'])


def test_active_to_active_status_update_keeps_the_credential(api, db, station):
    k = _enrolled(api, db, station)
    r = _status(api, k['id'], 'ACTIVE')
    assert r.status_code == 200 and r.json()['item']['token_revoked'] is False
    assert _token_ok(k, k['token'])


def test_other_kiosks_are_untouched(api, db, station):
    a, b = _enrolled(api, db, station), _enrolled(api, db, station)
    before = _row(db, b['device'])['token_hash']
    assert _status(api, a['id'], 'PENDING').status_code == 200
    assert _row(db, b['device'])['token_hash'] == before and _row(db, b['device'])['status'] == 'ACTIVE'
    assert _token_ok(b, b['token'])
    assert not _token_ok(a, b['token'])                                 # b's token never authenticates a


@pytest.fixture()
def low_role(db):
    made = []

    def login(role):
        username, password = f'b8-{role}-{uuid.uuid4().hex[:8]}', 'Low-Role-Pass-9!'
        with db.cursor() as cur:
            cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) "
                        "VALUES(%s,'B8',%s,%s,TRUE,FALSE) RETURNING id", (username, generate_password_hash(password), role))
            made.append(cur.fetchone()['id'])
        s = requests.Session()
        assert s.post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10).status_code == 200
        return s
    yield login
    with db.cursor() as cur:
        for uid in made:
            cur.execute("DELETE FROM users WHERE id=%s", (uid,))


@pytest.mark.parametrize('role', ['supervisor', 'operator'])
def test_only_admin_or_manager_can_revoke(api, db, station, low_role, role):
    k = _enrolled(api, db, station)
    for client in (low_role(role), requests):
        r = _status(client, k['id'], 'PENDING')
        assert r.status_code in (401, 403), (role, r.status_code, r.text[:200])
        r = client.post(f'{BASE_URL}/api/kiosk-management/{k["id"]}/approve-enrollment', json={'station_id': station['id']}, timeout=10)
        assert r.status_code in (401, 403)
    assert _row(db, k['device'])['status'] == 'ACTIVE' and _token_ok(k, k['token'])


@pytest.mark.parametrize('kw', [
    {'headers': {'Sec-Fetch-Site': 'cross-site'}},
    {'headers': {'Sec-Fetch-Site': 'same-site'}},        # sibling subdomain: SameSite=Lax would NOT stop it
    {'headers': {'Origin': 'http://evil.qa'}},           # non-browser client: Origin alone
    {'headers': {'Origin': 'https://dev.mesflow.net'}},
    {'headers': {'Origin': 'null'}},
])
def test_cross_site_requests_are_refused(api, db, station, kw):
    k = _enrolled(api, db, station)
    r = _status(api, k['id'], 'PENDING', **kw)
    assert r.status_code == 403 and 'CROSS_SITE_REQUEST_REFUSED' in r.text
    assert _row(db, k['device'])['status'] == 'ACTIVE' and _token_ok(k, k['token'])


def test_non_json_form_post_is_refused(api, db, station):
    k = _enrolled(api, db, station)
    r = api.post(f'{BASE_URL}/api/kiosk-management/{k["id"]}/status', data={'status': 'PENDING'}, timeout=10)
    assert r.status_code == 403 and 'JSON_REQUIRED' in r.text
    r = api.post(f'{BASE_URL}/api/kiosk-identities/{k["id"]}/approve', data={'station_id': str(station['id'])}, timeout=10)
    assert r.status_code == 403
    assert _row(db, k['device'])['status'] == 'ACTIVE' and _token_ok(k, k['token'])
    host = BASE_URL.split('://', 1)[1]
    ok = _status(api, k['id'], 'PENDING', headers={'Sec-Fetch-Site': 'same-origin', 'Origin': f'http://{host}'})
    assert ok.status_code == 200
