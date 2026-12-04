"""Kiosk device details (ESP #64 flat v1) against real PostgreSQL and the real API.

Only a heartbeat carrying THIS kiosk's current token may write identity,
network details or online status. Values are bounded (app + CHECK
constraints), the overview is admin/manager-only, and no secret is stored.
"""
from __future__ import annotations

import os
import subprocess
import uuid

import psycopg
from psycopg.rows import dict_row
import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = pytest.mark.postgres

# Exactly the flat v1 keys ESP #64 adds to the existing heartbeat.
V1 = {'device_details_version': 1, 'wifi_ssid': '<script>alert("ssid")</script>', 'mac_address': '84:C7:BB:79:39:6C',
      'server_origin': 'https://mes.example.vn', 'boot_count': 12, 'reset_reason': 'BROWNOUT', 'abnormal_boot_streak': 2}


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


def _hb(device, token=None, v1=True, **extra):
    body = {'device_uuid': device, 'ui_state': 'READY', 'ip': '192.168.1.41', 'wifi_rssi': -63, 'firmware_version': '7.1.0',
            'firmware_build': 'B1', 'uptime_seconds': 3600, 'boot_reason': 9, **(V1 if v1 else {}), **extra}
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
                       'observed_server_origin','boot_count','reset_reason','abnormal_boot_streak','details_verified_at',
                       'last_unverified_heartbeat_at')""")
        rows = cur.fetchall()
    assert len(rows) == 11 and all(r['is_nullable'] == 'YES' for r in rows)


@pytest.mark.parametrize('token', [None, '', 'wrong-token'])
def test_unauthenticated_heartbeat_overwrites_nothing(db, api, kiosks, token):
    device, real = kiosks(api)
    assert _hb(device, real).status_code == 200
    before_identity, before_status = _identity(db, device), _status(db, device)
    r = _hb(device, token, ip='6.6.6.6', wifi_rssi=-99, firmware_version='EVIL', firmware_artifact_id='f' * 64,
            wifi_ssid='evil', mac_address='02:00:00:00:00:01', server_origin='https://evil.example', boot_count=999)
    assert r.status_code == 200 and r.json()['details_verified'] is False
    after_identity, after_status = _identity(db, device), _status(db, device)
    for key in ('firmware_version', 'firmware_artifact_id', 'wifi_ssid', 'reported_mac', 'reported_local_ip',
                'reported_server_origin', 'boot_count', 'details_verified_at', 'last_seen_at', 'station_id', 'status', 'token_hash', 'last_ip'):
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
    assert ident['wifi_ssid'] == V1['wifi_ssid'] and ident['reported_mac'] == '84:C7:BB:79:39:6C'
    assert ident['reported_local_ip'] == '192.168.1.41' and ident['reported_server_origin'] == 'https://mes.example.vn'
    assert ident['boot_count'] == 12 and ident['reset_reason'] == 'BROWNOUT' and ident['abnormal_boot_streak'] == 2
    assert ident['details_schema_version'] == 1 and ident['details_verified_at'] is not None
    assert ident['observed_server_origin'] and ident['observed_server_origin'].startswith('http')
    assert _status(db, device)['wifi_rssi'] == -63
    row = next(x for x in api.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).json()['kiosks'] if x['device_uuid'] == device)
    assert row['online'] is True and row['wifi_ssid'] == V1['wifi_ssid'] and row['reported_server_env'] == 'PROD'
    assert 'token_hash' not in row and 'enroll_secret_hash' not in row


def test_invalid_values_are_stored_as_unknown_not_truncated(db, api, kiosks):
    device, token = kiosks(api)
    bad = {'wifi_ssid': 'x' * 33, 'mac_address': 'nope', 'server_origin': 'https://user:pass@mes.example.vn/?token=abc',
           'boot_count': 2**40, 'reset_reason': "PANIC'; DROP TABLE kiosk_identities;--", 'abnormal_boot_streak': 300,
           'wifi_password': 'hunter2', 'kiosk_token': 'leak'}
    assert _hb(device, token, wifi_rssi=40, ip='x', **bad).status_code == 200
    ident = _identity(db, device)
    for key in ('wifi_ssid', 'reported_mac', 'reported_local_ip', 'reported_server_origin', 'boot_count', 'reset_reason',
                'abnormal_boot_streak'):
        assert ident[key] is None, key
    assert _status(db, device)['wifi_rssi'] is None
    assert ident['details_schema_version'] == 1
    assert 'hunter2' not in repr(ident) and 'leak' not in repr(ident) and 'pass' not in repr(ident.get('reported_server_origin'))


def test_legacy_firmware_without_details_shows_unknown_not_stale(db, api, kiosks):
    # New firmware first, then the kiosk is rolled back to firmware without
    # device_details_version: the v1 values are cleared, not left stale.
    device, token = kiosks(api)
    assert _hb(device, token).status_code == 200
    assert _hb(device, token, v1=False, firmware_version='5.0.0').status_code == 200
    ident = _identity(db, device)
    assert ident['wifi_ssid'] is None and ident['reported_mac'] is None and ident['details_schema_version'] is None
    assert ident['boot_count'] is None and ident['reset_reason'] is None
    assert ident['reported_local_ip'] == '192.168.1.41' and ident['firmware_version'] == '5.0.0'
    assert _status(db, device)['wifi_rssi'] == -63


def test_body_naming_another_kiosk_stores_no_details(db, api, kiosks):
    device, token = kiosks(api)
    other, _ = kiosks(api)
    # v2 resolves the kiosk from device_id; the token is valid for it, but the
    # body's device_uuid claims another kiosk -> liveness yes, details no.
    r = requests.post(f'{BASE_URL}/api/kiosk/v2/heartbeat', json={'device_id': device, 'ui_state': 'READY', 'ip': '10.1.1.1',
                      'wifi_rssi': -50, **V1, 'device_uuid': other}, headers={'X-Kiosk-Token': token}, timeout=10)
    assert r.status_code == 200 and r.json()['accepted'] is True, r.text
    assert _status(db, device)['wifi_rssi'] == -50
    for d in (device, other):
        ident = _identity(db, d)
        assert ident['wifi_ssid'] is None and ident['reported_mac'] is None and ident['reported_local_ip'] is None, d
    # Station route: the body's device_uuid selects the identity, so this
    # kiosk's token presented for `other` is simply the wrong token.
    r = _hb(other, token)
    assert r.status_code == 200 and r.json()['details_verified'] is False
    assert _identity(db, other)['details_verified_at'] is None


def test_reported_mac_never_overwrites_usb_proven_mac(db, api, kiosks):
    device, token = kiosks(api)
    with db.cursor() as cur:
        cur.execute("UPDATE kiosk_identities SET usb_provision_mac='84:C7:BB:00:00:01' WHERE device_uuid=%s", (device,))
    assert _hb(device, token).status_code == 200
    ident = _identity(db, device)
    assert ident['usb_provision_mac'] == '84:C7:BB:00:00:01' and ident['reported_mac'] == '84:C7:BB:79:39:6C'
    row = next(x for x in api.get(f'{BASE_URL}/api/kiosk-management/overview', timeout=10).json()['kiosks'] if x['device_uuid'] == device)
    assert row['usb_provision_mac'] == '84:C7:BB:00:00:01' and row['reported_mac'] == '84:C7:BB:79:39:6C'


def test_steady_heartbeats_do_not_rewrite_the_identity_row(db, api, kiosks):
    device, token = kiosks(api)
    assert _hb(device, token).status_code == 200
    with db.cursor() as cur:
        cur.execute('SELECT xmin::text x FROM kiosk_identities WHERE device_uuid=%s', (device,))
        first = cur.fetchone()['x']
    # Real firmware: uptime grows on every heartbeat (20 s apart); that alone
    # must not rewrite the identity row inside the once-a-minute window.
    for uptime in (3620, 3640, 3660):
        assert _hb(device, token, uptime_seconds=uptime).status_code == 200
    with db.cursor() as cur:
        cur.execute('SELECT xmin::text x FROM kiosk_identities WHERE device_uuid=%s', (device,))
        assert cur.fetchone()['x'] == first
    # ...while liveness keeps moving and a real change is still written.
    assert _status(db, device)['last_heartbeat_at'] is not None
    assert _hb(device, token, uptime_seconds=3680, firmware_version='7.2.0').status_code == 200
    with db.cursor() as cur:
        cur.execute('SELECT xmin::text x, firmware_version, uptime_seconds FROM kiosk_identities WHERE device_uuid=%s', (device,))
        row = cur.fetchone()
    assert row['x'] != first and row['firmware_version'] == '7.2.0' and row['uptime_seconds'] == 3680
    # No audit row per heartbeat.
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) n FROM audit_logs WHERE entity_type='kiosk_identity' AND entity_id=(SELECT id::text FROM kiosk_identities WHERE device_uuid=%s) AND action ILIKE '%%HEARTBEAT%%'", (device,))
        assert cur.fetchone()['n'] == 0


def test_check_constraints_reject_out_of_bounds_values(db, api, kiosks):
    device, _token = kiosks(api)
    for sql in ("UPDATE kiosk_identities SET wifi_ssid=repeat('x',33) WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET reported_mac='not-a-mac' WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET boot_count=-1 WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET reset_reason='REBOOT' WHERE device_uuid=%s",
                "UPDATE kiosk_identities SET abnormal_boot_streak=256 WHERE device_uuid=%s"):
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


# ---- migration 0062 -> 0063 on a scratch database ---------------------------
APP_DIR = '/workspace/app'
BASE_DSN = os.environ.get('DATABASE_URL', 'postgresql://mesflow_test:mesflow_test_password@postgres-test:5432/mesflow_test')


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn):
    env = dict(os.environ, DATABASE_URL=dsn)
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=env, capture_output=True, text=True)


def test_upgrade_0062_to_0063_keeps_rows_downgrades_and_reupgrades():
    name = f'mesflow_kd_scratch_{uuid.uuid4().hex[:10]}'
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    dsn = _dsn(name)
    try:
        r = _alembic('upgrade', '0062_kiosk_token_observations', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
            conn.execute("""INSERT INTO kiosk_identities(device_uuid,device_name,status,token_hash,firmware_version,last_ip)
                            VALUES('KD-LEGACY-1','Legacy','ACTIVE','abc','4.0.0','10.0.0.9')""")
        r = _alembic('upgrade', '0063_kiosk_device_details', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
            assert conn.execute('SELECT version_num FROM alembic_version').fetchall() == [{'version_num': '0063_kiosk_device_details'}]
            row = conn.execute("SELECT * FROM kiosk_identities WHERE device_uuid='KD-LEGACY-1'").fetchone()
            assert row['firmware_version'] == '4.0.0' and row['last_ip'] == '10.0.0.9' and row['token_hash'] == 'abc'
            for key in ('wifi_ssid', 'reported_mac', 'boot_count', 'reset_reason', 'details_verified_at'):
                assert row[key] is None, key
        r = _alembic('downgrade', '0062_kiosk_token_observations', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
            cols = {x['column_name'] for x in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='kiosk_identities'").fetchall()}
            assert 'wifi_ssid' not in cols and 'boot_count' not in cols
            assert conn.execute("SELECT 1 FROM kiosk_identities WHERE device_uuid='KD-LEGACY-1'").fetchone()
        r = _alembic('upgrade', '0063_kiosk_device_details', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
    finally:
        with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
            admin.execute(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='{name}' AND pid<>pg_backend_pid()")
            admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
