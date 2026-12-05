"""'Cần duyệt lại': a known ACTIVE kiosk whose bind is refused (no/wrong token).

Synthetic identities only. The refusal is unauthenticated, so the server keeps
only a rate-limited, expiring HINT for admins; nothing changes status, token or
approval until an admin explicitly moves the kiosk to PENDING (existing flow).
"""
from __future__ import annotations

import json
import os
import uuid

import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = pytest.mark.postgres
STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')
MESSAGE_PART = 'đã kích hoạt -- cần đúng kiosk token hiện tại'


@pytest.fixture()
def devices(db):
    made = []

    def make():
        device = f'REAPPROVAL-{uuid.uuid4()}'
        made.append(device)
        return device

    yield make
    with db.cursor() as cur:
        cur.execute("DELETE FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id IN (SELECT id::text FROM kiosk_identities WHERE device_uuid=ANY(%s))", (made,))
        cur.execute('DELETE FROM kiosk_status WHERE device_uuid=ANY(%s)', (made,))
        cur.execute('DELETE FROM kiosk_identities WHERE device_uuid=ANY(%s)', (made,))


def _active(device):
    """First contact on the autobind test server: an ACTIVE identity + token."""
    r = requests.post(f'{BASE_URL}/api/kiosk/bind', json={'device_uuid': device}, timeout=10)
    assert r.status_code == 200, r.text
    return r.json()['kiosk_token']


def _row(db, device):
    with db.cursor() as cur:
        cur.execute('SELECT * FROM kiosk_identities WHERE device_uuid=%s', (device,))
        return cur.fetchone()


def _refuse(device, token=None):
    headers = {'X-Kiosk-Token': token} if token else {}
    return requests.post(f'{BASE_URL}/api/kiosk/connect', json={'device_uuid': device}, headers=headers, timeout=10)


def _overview_row(api, device):
    data = api.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=20).json()
    return data, next(x for x in data['kiosks'] if x['device_uuid'] == device)


def test_refused_active_bind_has_explicit_code_and_keeps_identity(db, devices):
    device = devices()
    token = _active(device)
    before = _row(db, device)
    for presented in (None, 'not-the-real-token'):
        r = _refuse(device, presented)
        assert r.status_code == 403, r.text
        body = r.json()
        assert body['error'] == 'KIOSK_REAPPROVAL_REQUIRED' and MESSAGE_PART in body['message']  # old firmware matches the text
        assert set(body) == {'ok', 'error', 'message'} and body['ok'] is False  # nothing secret, no token
    after = _row(db, device)
    # No automatic state change: same status, same credential, no approval window.
    assert (after['status'], after['token_hash'], after['enroll_approved_until']) == ('ACTIVE', before['token_hash'], None)
    # Rate limited: two refusals in one minute are one hint write.
    assert after['refused_bind_count'] == 1 and after['last_refused_bind_at'] is not None
    ok = requests.post(f'{BASE_URL}/api/kiosk/heartbeat', json={'device_uuid': device}, headers={'X-Kiosk-Token': token}, timeout=10)
    assert ok.status_code == 200, ok.text  # the real token still works


def test_normal_bind_unaffected(db, devices):
    device = devices()
    token = _active(device)
    r = requests.post(f'{BASE_URL}/api/kiosk/connect', json={'device_uuid': device}, headers={'X-Kiosk-Token': token}, timeout=10)
    assert r.status_code == 200 and r.json()['ok'] is True and r.json()['kiosk_token'], r.text
    row = _row(db, device)
    assert row['last_refused_bind_at'] is None and row['refused_bind_count'] == 0


def test_unknown_and_disabled_devices_leave_no_hint(db, api, devices):
    unknown = devices()
    strict = requests.post(f'{STRICT_URL}/api/kiosk/connect', json={'device_uuid': unknown}, timeout=10)
    assert strict.status_code == 403 and strict.json()['error'] != 'KIOSK_REAPPROVAL_REQUIRED', strict.text
    assert _row(db, unknown) is None  # a refusal never creates an identity

    locked = devices()
    _active(locked)
    identity_id = _row(db, locked)['id']
    assert api.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status', json={'status': 'DISABLED'}, timeout=10).status_code == 200
    r = _refuse(locked)
    assert r.status_code == 403 and r.json().get('error') != 'KIOSK_REAPPROVAL_REQUIRED', r.text
    assert _row(db, locked)['last_refused_bind_at'] is None


def test_hint_surfaces_until_verified_heartbeat_and_expires(db, api, devices):
    device = devices()
    token = _active(device)
    assert _refuse(device).status_code == 403
    data, row = _overview_row(api, device)
    assert row['reapproval_hint'] is True and row['refused_bind_count'] == 1
    assert data['summary']['reapproval_count'] >= 1
    assert 'token_hash' not in row and 'enroll_secret_hash' not in row
    first = data['kiosks'][0]
    assert first['reapproval_hint'] is True  # surfaced first in the list

    # A verified heartbeat newer than the refusal means the real device holds
    # its token: a (possibly forged) refusal must not keep flagging it.
    hb = requests.post(f'{BASE_URL}/api/station/heartbeat', json={'device_uuid': device, 'ui_state': 'READY'},
                       headers={'X-Kiosk-Token': token}, timeout=10)
    assert hb.status_code == 200 and hb.json()['details_verified'] is True, hb.text
    assert _overview_row(api, device)[1]['reapproval_hint'] is False

    # Expiry: a refusal older than 24 h is no longer a hint.
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_status SET last_heartbeat_at=CURRENT_TIMESTAMP-INTERVAL '3 days' WHERE device_uuid=%s", (device,))
        cur.execute("UPDATE kiosk_identities SET last_refused_bind_at=CURRENT_TIMESTAMP-INTERVAL '25 hours' WHERE device_uuid=%s", (device,))
    assert _overview_row(api, device)[1]['reapproval_hint'] is False
    # A new refusal after expiry restarts the window count at 1.
    assert _refuse(device).status_code == 403
    row = _row(db, device)
    assert row['refused_bind_count'] == 1
    assert _overview_row(api, device)[1]['reapproval_hint'] is True


def test_explicit_admin_action_is_audited_and_clears_hint(db, api, devices):
    device = devices()
    _active(device)
    assert _refuse(device).status_code == 403
    identity_id = _row(db, device)['id']

    bad = api.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status', json={'status': 'PENDING', 'reason': 'AUTO'}, timeout=10)
    assert bad.status_code == 400, bad.text
    assert _row(db, device)['status'] == 'ACTIVE'  # rejected request changed nothing

    r = api.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status',
                 json={'status': 'PENDING', 'reason': 'REAPPROVAL_REQUIRED'}, timeout=10)
    assert r.status_code == 200, r.text
    item = r.json()['item']
    assert item['status'] == 'PENDING' and item['token_revoked'] is True and 'token_hash' not in item
    row = _row(db, device)
    assert (row['status'], row['token_hash'], row['last_refused_bind_at'], row['refused_bind_count']) == ('PENDING', '', None, 0)
    with db.cursor() as cur:
        cur.execute("SELECT details_json FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id=%s AND action='KIOSK_STATUS_CHANGE' ORDER BY id DESC LIMIT 1",
                    (str(identity_id),))
        audit = cur.fetchone()
    detail = audit['details_json'] if isinstance(audit['details_json'], dict) else json.loads(audit['details_json'])
    assert detail['reason'] == 'REAPPROVAL_REQUIRED' and detail['refused_bind_count'] == 1 and detail['refused_bind_at']
    assert detail['previous_status'] == 'ACTIVE' and detail['token_revoked'] is True


@pytest.mark.parametrize(('role', 'expected'), [('viewer', 403), ('operator', 403), (None, 401)])
def test_hint_and_action_require_admin_or_manager(db, devices, role, expected):
    device = devices()
    _active(device)
    assert _refuse(device).status_code == 403
    identity_id = _row(db, device)['id']
    client, user_id = requests.Session(), None
    try:
        if role:
            username = f'ra-{role}-{uuid.uuid4().hex[:8]}'
            with db.cursor() as cur:
                cur.execute('INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) VALUES(%s,%s,%s,%s,TRUE,FALSE) RETURNING id',
                            (username, 'Reapproval test', generate_password_hash('Test@123456'), role))
                user_id = cur.fetchone()['id']
            assert client.post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': 'Test@123456'}, timeout=10).status_code == 200
        assert client.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).status_code == expected
        r = client.post(f'{BASE_URL}/api/kiosk-management/{identity_id}/status',
                        json={'status': 'PENDING', 'reason': 'REAPPROVAL_REQUIRED'}, timeout=10)
        assert r.status_code == expected, r.text
        assert _row(db, device)['status'] == 'ACTIVE'
    finally:
        client.close()
        if user_id:
            with db.cursor() as cur:
                cur.execute('DELETE FROM users WHERE id=%s', (user_id,))
