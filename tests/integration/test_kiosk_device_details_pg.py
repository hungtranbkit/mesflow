"""Kiosk device details against real PostgreSQL and the real API.

Only a heartbeat carrying THIS kiosk's current token may write identity,
network details or online status. Values are bounded (app + CHECK
constraints), the overview is admin/manager-only, and no secret is stored.
"""
from __future__ import annotations

import uuid

import psycopg
import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = pytest.mark.postgres

DETAILS = {'v': 1, 'wifi_ssid': '<script>alert("ssid")</script>', 'mac': '84:c7:bb:79:39:6c',
           'local_ip': '192.168.1.41', 'server_origin': 'https://mes.example.vn', 'reset_count': 12}


@pytest.fixture()
def kiosks(db):
    made = []
    with db.cursor() as cur:
        cur.execute("INSERT INTO stations(code,name,workshop,production_line) VALUES(%s,'KD station','TEST','TEST') RETURNING id,code",
                    (f'KD-{uuid.uuid4().hex[:10]}',))
        station = cur.fetchone()

    def make(api):
        device = f'KD-{uuid.uuid4()}'
        made.append(device)
        reg = requests.post(f'{BASE_URL}/api/kiosk/register', json={'device_uuid': device, 'device_name': 'KD kiosk'}, timeout=10)
        assert reg.status_code == 201, reg.text
        ok = api.post(f'{BASE_URL}/api/kiosk-identities/{reg.json()["identity"]["id"]}/approve', json={'station_id': station['id']}, timeout=10)
        assert ok.status_code == 200, ok.text
        return device, ok.json()['token']

    yield make
    with db.cursor() as cur:
        cur.execute('DELETE FROM kiosk_status WHERE device_uuid=ANY(%s)', (made,))
        cur.execute('DELETE FROM kiosk_identities WHERE device_uuid=ANY(%s)', (made,))
        cur.execute('DELETE FROM stations WHERE id=%s', (station['id'],))


def _hb(device, token=None, **extra):
    body = {'device_uuid': device, 'ui_state': 'READY', 'ip': '10.9.8.7', 'wifi_rssi': -63, 'firmware_version': '7.1.0',
            'firmware_build': 'B1', 'uptime_seconds': 3600, 'boot_reason': '1', 'details': DETAILS, **extra}
    headers = {'X-Kiosk-Token': token} if token is not None else {}
    return requests.post(f'{BASE_URL}/api/station/heartbeat', json=body, headers=headers, timeout=10)


def _identity(db, device):
    with db.cursor() as cur:
        cur.execute('SELECT * FROM kiosk_identities WHERE device_uuid=%s', (device,))
        return cur.fetchone()


def _status(db, device):
    with db.cursor() as cur:
        cur.execute('SELECT * FROM kiosk_status WHERE device_uuid=%s', (device,))
        return cur.fetchone()


def test_migration_columns_exist_nullable(db):
    with db.cursor() as cur:
        cur.execute("""SELECT column_name,is_nullable FROM information_schema.columns WHERE table_name='kiosk_identities'
                       AND column_name IN ('details_schema_version','wifi_ssid','reported_mac','reported_local_ip','reported_server_origin',
                       'observed_server_origin','reset_count','details_verified_at','last_unverified_heartbeat_at')""")
        rows = cur.fetchall()
    assert len(rows) == 9 and all(r['is_nullable'] == 'YES' for r in rows)


@pytest.mark.parametrize('token', [None, '', 'wrong-token'])
def test_unauthenticated_heartbeat_overwrites_nothing(db, api, kiosks, token):
    device, real = kiosks(api)
    assert _hb(device, real).status_code == 200
    before_identity, before_status = _identity(db, device), _status(db, device)
    r = _hb(device, token, ip='6.6.6.6', wifi_rssi=-99, firmware_version='EVIL', firmware_artifact_id='f' * 64,
            details={**DETAILS, 'wifi_ssid': 'evil', 'mac': '02:00:00:00:00:01', 'server_origin': 'https://evil.example'})
    assert r.status_code == 200 and r.json()['details_verified'] is False
    after_identity, after_status = _identity(db, device), _status(db, device)
    for key in ('firmware_version', 'firmware_artifact_id', 'wifi_ssid', 'reported_mac', 'reported_local_ip',
                'reported_server_origin', 'details_verified_at', 'last_seen_at', 'station_id', 'status', 'token_hash', 'last_ip'):
        assert after_identity[key] == before_identity[key], key
    assert after_status == before_status  # online state not refreshed
    assert after_identity['last_unverified_heartbeat_at'] is not None


def test_another_kiosks_token_is_not_accepted(db, api, kiosks):
    victim, _victim_token = kiosks(api)
    _attacker, attacker_token = kiosks(api)
    r = _hb(victim, attacker_token)
    assert r.status_code == 200 and r.json()['details_verified'] is False
    assert _identity(db, victim)['details_verified_at'] is None and _status(db, victim) is None


def test_unverified_heartbeat_never_marks_a_kiosk_online(db, api, kiosks):
    device, _token = kiosks(api)
    for _ in range(3):
        assert _hb(device).status_code == 200
    assert _status(db, device) is None
    row = next(x for x in api.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).json()['kiosks'] if x['device_uuid'] == device)
    assert row['online'] is False and row['details_verified_at'] is None and row['last_unverified_heartbeat_at']
    assert row['wifi_ssid'] is None and row['reported_mac'] is None


def test_authenticated_heartbeat_persists_bounded_details_and_overview_shows_them(db, api, kiosks):
    device, token = kiosks(api)
    r = _hb(device, token)
    assert r.status_code == 200 and r.json()['details_verified'] is True
    ident = _identity(db, device)
    assert ident['wifi_ssid'] == DETAILS['wifi_ssid'] and ident['reported_mac'] == '84:C7:BB:79:39:6C'
    assert ident['reported_local_ip'] == '192.168.1.41' and ident['reported_server_origin'] == 'https://mes.example.vn'
    assert ident['reset_count'] == 12 and ident['details_schema_version'] == 1 and ident['details_verified_at'] is not None
    assert ident['observed_server_origin'] and ident['observed_server_origin'].startswith('http')
    assert _status(db, device)['wifi_rssi'] == -63
    row = next(x for x in api.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).json()['kiosks'] if x['device_uuid'] == device)
    assert row['online'] is True and row['wifi_ssid'] == DETAILS['wifi_ssid'] and row['reported_server_env'] == 'PROD'
    assert 'token_hash' not in row and 'enroll_secret_hash' not in row


def test_invalid_values_are_stored_as_unknown_not_truncated(db, api, kiosks):
    device, token = kiosks(api)
    bad = {'v': 1, 'wifi_ssid': 'x' * 33, 'mac': 'nope', 'local_ip': '999.0.0.1',
           'server_origin': 'https://user:pass@mes.example.vn/?token=abc', 'reset_count': -5, 'wifi_password': 'hunter2'}
    assert _hb(device, token, details=bad, wifi_rssi=40, ip='x').status_code == 200
    ident = _identity(db, device)
    for key in ('wifi_ssid', 'reported_mac', 'reported_local_ip', 'reported_server_origin', 'reset_count'):
        assert ident[key] is None, key
    assert _status(db, device)['wifi_rssi'] is None
    assert 'hunter2' not in repr(ident) and 'pass' not in repr(ident.get('reported_server_origin'))


def test_legacy_firmware_without_details_shows_unknown_not_stale(db, api, kiosks):
    device, token = kiosks(api)
    assert _hb(device, token).status_code == 200
    legacy = {'device_uuid': device, 'ui_state': 'READY', 'firmware_version': '5.0.0'}
    assert requests.post(f'{BASE_URL}/api/station/heartbeat', json=legacy, headers={'X-Kiosk-Token': token}, timeout=10).status_code == 200
    ident = _identity(db, device)
    assert ident['wifi_ssid'] is None and ident['reported_mac'] is None and ident['details_schema_version'] is None


def test_steady_heartbeats_do_not_rewrite_the_identity_row(db, api, kiosks):
    device, token = kiosks(api)
    assert _hb(device, token).status_code == 200
    with db.cursor() as cur:
        cur.execute('SELECT xmin::text x FROM kiosk_identities WHERE device_uuid=%s', (device,))
        first = cur.fetchone()['x']
    for _ in range(3):
        assert _hb(device, token).status_code == 200
    with db.cursor() as cur:
        cur.execute('SELECT xmin::text x FROM kiosk_identities WHERE device_uuid=%s', (device,))
        assert cur.fetchone()['x'] == first
        cur.execute("SELECT COUNT(*) n FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id=(SELECT id::text FROM kiosk_identities WHERE device_uuid=%s) AND action ILIKE '%%HEARTBEAT%%'", (device,))
        assert cur.fetchone()['n'] == 0


def test_check_constraints_reject_out_of_bounds_values(db, api, kiosks):
    device, _token = kiosks(api)
    for sql in ("UPDATE kiosk_identities SET wifi_ssid=repeat('x',33) WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET reported_mac='not-a-mac' WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET reset_count=-1 WHERE device_uuid=%s"):
        with pytest.raises(psycopg.errors.CheckViolation):
            with db.cursor() as cur:
                cur.execute(sql, (device,))


@pytest.mark.parametrize('role', ['supervisor', 'operator', 'viewer'])
def test_overview_with_details_is_admin_manager_only(db, role):
    username, password = f'kd-{role}-{uuid.uuid4().hex[:8]}', 'Test@123456'
    with db.cursor() as cur:
        cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) VALUES(%s,%s,%s,%s,TRUE,FALSE) RETURNING id",
                    (username, role, generate_password_hash(password), role))
        user_id = cur.fetchone()['id']
    try:
        assert requests.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).status_code in (401, 403)
        session = requests.Session()
        assert session.post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10).status_code == 200
        r = session.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10)
        assert r.status_code == 403, r.text
        assert 'wifi_ssid' not in r.text
    finally:
        with db.cursor() as cur:
            cur.execute('DELETE FROM users WHERE id=%s', (user_id,))
