"""Kiosk device details (heartbeat contract v1): validation, classification
and the authenticated-only write rule, without PostgreSQL.

The real-database half (columns, CHECK constraints, role-gated overview,
other-kiosk tokens) lives in tests/integration/test_kiosk_device_details_pg.py.
"""
import hashlib
from pathlib import Path

import pytest
from flask import Flask

from mesflow.domain import kiosk_details as kd
from mesflow.db.repositories.base import RepositoryError
from mesflow.db.repositories.execution import KioskRepository

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'kiosk-token-for-unit-tests'
TOKEN_HASH = hashlib.sha256(TOKEN.encode()).hexdigest()


# ---- validation -------------------------------------------------------------

@pytest.mark.parametrize('value,expected', [
    ('Xuong-2', 'Xuong-2'),
    ('Wi-Fi Xưởng 2', 'Wi-Fi Xưởng 2'),
    ('<script>alert(1)</script>', '<script>alert(1)</script>'),  # stored raw, escaped by the UI
    ('x' * 32, 'x' * 32),
    ('x' * 33, None),
    ('ư' * 17, None),          # 34 bytes UTF-8
    ('', None), ('bad\nssid', None), ('nul\x00', None), ('c1\x85', None),
    (None, None), (123, None), (['a'], None),
])
def test_ssid_is_bounded_to_32_bytes_without_control_chars(value, expected):
    assert kd.ssid(value) == expected


@pytest.mark.parametrize('value,expected', [
    ('84:c7:bb:79:39:6c', '84:C7:BB:79:39:6C'),
    ('84-C7-BB-79-39-6C', '84:C7:BB:79:39:6C'),
    ('84:C7:BB:79:39', None), ('84:C7:BB:79:39:6G', None), ('00:00:00:00:00:00', None),
    ('FF:FF:FF:FF:FF:FF', None), ("84:C7:BB:79:39:6C'--", None), (None, None), (0x84C7BB79396C, None),
])
def test_mac_is_canonical(value, expected):
    assert kd.mac(value) == expected


@pytest.mark.parametrize('value,expected', [
    ('192.168.1.23', '192.168.1.23'), ('fe80::1', 'fe80::1'), (' 10.0.0.5 ', '10.0.0.5'),
    ('0.0.0.0', None), ('224.0.0.1', None), ('999.1.1.1', None), ('host.local', None),
    ('1' * 46, None), (None, None),
])
def test_local_ip_must_be_an_address(value, expected):
    assert kd.local_ip(value) == expected


@pytest.mark.parametrize('value,expected', [
    ('https://MES.Example.vn', 'https://mes.example.vn'),
    ('https://mes.example.vn/', 'https://mes.example.vn'),
    ('https://mes.example.vn:443', 'https://mes.example.vn'),
    ('http://192.168.1.10:8080', 'http://192.168.1.10:8080'),
    ('http://[fe80::1]:8080', 'http://[fe80::1]:8080'),
    # Never keep credentials or anything that could carry a token.
    ('https://user:pass@mes.example.vn', None),
    ('https://mes.example.vn/?token=abc', None),
    ('https://mes.example.vn/#t', None),
    ('https://mes.example.vn/api', None),
    ('javascript:alert(1)', None), ('ftp://mes.example.vn', None), ('mes.example.vn', None),
    ('https://mes.example.vn:99999', None), ('https://' + 'a' * 200 + '.vn', None),
    ('https://mes.example.vn\n', None), (None, None),
])
def test_origin_keeps_only_a_bare_http_origin(value, expected):
    assert kd.origin(value) == expected


@pytest.mark.parametrize('value,expected', [
    ('https://mes.example.vn', 'PROD'),
    ('http://mes.example.vn', 'UNKNOWN'),
    ('https://dev.mes.example.vn', 'DEV'), ('https://mes-staging.example.vn', 'DEV'),
    ('http://localhost:8000', 'DEV'), ('http://192.168.1.10', 'DEV'), ('http://10.0.0.2', 'DEV'),
    ('http://mesflow.local', 'DEV'), ('http://mesflow-app:8000', 'DEV'),
    ('https://8.8.8.8', 'UNKNOWN'), (None, 'UNKNOWN'), ('', 'UNKNOWN'),
])
def test_origin_environment_is_labelled_not_guessed(value, expected):
    assert kd.classify_origin(value) == expected


# The exact flat v1 body ESP #64 (fcac838) builds in addHeartbeatDeviceDetails().
ESP64_V1 = {
    'device_uuid': 'ESP-UNIT-1', 'device_id': 'ESP32-KIOSK-396C', 'ip': '192.168.1.41', 'wifi_rssi': -61,
    'uptime_seconds': 3600, 'boot_id': 'ab12', 'boot_reason': 1,
    'device_details_version': 1, 'wifi_ssid': 'Xưởng 2', 'mac_address': '84:C7:BB:79:39:6C',
    'server_origin': 'https://mes.example.vn', 'boot_count': 4_294_967_295, 'reset_reason': 'TASK-WDT',
    'abnormal_boot_streak': 3,
}


def test_from_heartbeat_matches_esp64_flat_v1_and_never_reads_secrets():
    body = {**ESP64_V1, 'wifi_password': 'hunter2', 'kiosk_token': 'leak', 'device_secret': 'leak', 'psk': 'leak'}
    out = kd.from_heartbeat(body, 'ESP-UNIT-1')
    assert out == {
        'details_schema_version': 1, 'wifi_ssid': 'Xưởng 2', 'reported_mac': '84:C7:BB:79:39:6C',
        'reported_local_ip': '192.168.1.41', 'reported_server_origin': 'https://mes.example.vn',
        'boot_count': 4_294_967_295, 'reset_reason': 'TASK-WDT', 'abnormal_boot_streak': 3,
        'uptime_seconds': 3600, 'wifi_rssi': -61, 'uuid_mismatch': False,
    }
    assert 'hunter2' not in repr(out) and 'leak' not in repr(out)


def test_legacy_firmware_without_version_keeps_only_base_fields():
    legacy = {k: v for k, v in ESP64_V1.items() if k != 'device_details_version'}
    out = kd.from_heartbeat(legacy, 'ESP-UNIT-1')
    assert out['reported_local_ip'] == '192.168.1.41' and out['wifi_rssi'] == -61 and out['uptime_seconds'] == 3600
    for key in ('details_schema_version', 'wifi_ssid', 'reported_mac', 'reported_server_origin', 'boot_count',
                'reset_reason', 'abnormal_boot_streak'):
        assert out[key] is None, key


def test_nested_details_object_is_not_a_supported_form():
    # Only the flat v1 form exists in firmware; a nested object is ignored.
    out = kd.from_heartbeat({'details': {'v': 1, 'wifi_ssid': 'x', 'mac': '84:C7:BB:79:39:6C'}}, 'ESP-UNIT-1')
    assert out['wifi_ssid'] is None and out['reported_mac'] is None and out['details_schema_version'] is None


@pytest.mark.parametrize('version', [0, -1, 'abc', True, None, 1.5, 40000])
def test_invalid_details_version_drops_all_v1_fields(version):
    out = kd.from_heartbeat({**ESP64_V1, 'device_details_version': version}, 'ESP-UNIT-1')
    assert out['wifi_ssid'] is None and out['details_schema_version'] is None and out['boot_count'] is None


def test_body_naming_another_kiosk_gets_no_device_details():
    out = kd.from_heartbeat({**ESP64_V1, 'device_uuid': 'SOMEONE-ELSE'}, 'ESP-UNIT-1')
    assert out['uuid_mismatch'] is True
    for key in ('details_schema_version', 'wifi_ssid', 'reported_mac', 'reported_local_ip', 'reported_server_origin',
                'boot_count', 'reset_reason', 'abnormal_boot_streak'):
        assert out[key] is None, key
    # Missing device_uuid in the body is fine: the token already names the kiosk.
    no_uuid = {k: v for k, v in ESP64_V1.items() if k != 'device_uuid'}
    assert kd.from_heartbeat(no_uuid, 'ESP-UNIT-1')['wifi_ssid'] == 'Xưởng 2'


@pytest.mark.parametrize('value', [-1, 4_294_967_296, True, '1e9', 1.5, 'x'])
def test_boot_count_bounds(value):
    assert kd.from_heartbeat({**ESP64_V1, 'boot_count': value}, 'ESP-UNIT-1')['boot_count'] is None


@pytest.mark.parametrize('value', ['poweron', 'REBOOT', '', 3, '<script>', 'PANIC ', None])
def test_reset_reason_is_limited_to_the_firmware_enum(value):
    assert kd.from_heartbeat({**ESP64_V1, 'reset_reason': value}, 'ESP-UNIT-1')['reset_reason'] is None


@pytest.mark.parametrize('value,expected', [(0, 0), (255, 255), (256, None), (-1, None), (True, None)])
def test_abnormal_boot_streak_is_uint8(value, expected):
    assert kd.from_heartbeat({**ESP64_V1, 'abnormal_boot_streak': value}, 'ESP-UNIT-1')['abnormal_boot_streak'] == expected


@pytest.mark.parametrize('ssid,expected', [
    ('"quoted"\'ssid', '"quoted"\'ssid'), ('<img src=x onerror=alert(1)>', '<img src=x onerror=alert(1)>'),
    ('???', '???'), ('a\nb', None), ('x' * 40, None),
])
def test_hostile_ssid_from_firmware(ssid, expected):
    assert kd.from_heartbeat({**ESP64_V1, 'wifi_ssid': ssid}, 'ESP-UNIT-1')['wifi_ssid'] == expected


@pytest.mark.parametrize('rssi,expected', [(-55, -55), (0, 0), (-127, -127), (5, None), (-200, None), ('x', None), (True, None)])
def test_rssi_bounds(rssi, expected):
    assert kd.from_heartbeat({'wifi_rssi': rssi})['wifi_rssi'] == expected


def test_observed_origin_uses_forwarded_proto_only_from_trusted_proxy():
    assert kd.observed_origin('http', 'mes.example.vn', 'https') == 'https://mes.example.vn'
    assert kd.observed_origin('http', 'mes.example.vn', 'https', trust_proxy=False) == 'http://mes.example.vn'
    assert kd.observed_origin('http', 'mes.example.vn:8080', 'gopher') == 'http://mes.example.vn:8080'
    assert kd.observed_origin('http', '') is None
    assert kd.observed_origin('http', 'evil.example/<x>') is None


# ---- token check ------------------------------------------------------------

def test_token_matches_is_constant_time_and_requires_a_stored_hash():
    assert KioskRepository.token_matches(TOKEN_HASH, TOKEN)
    assert KioskRepository.token_matches(TOKEN_HASH, f'  {TOKEN} ')
    assert not KioskRepository.token_matches(TOKEN_HASH, TOKEN + 'x')
    assert not KioskRepository.token_matches(TOKEN_HASH, '')
    assert not KioskRepository.token_matches('', TOKEN)
    assert not KioskRepository.token_matches(None, None)
    src = (ROOT / 'app/mesflow/db/repositories/execution.py').read_text(encoding='utf-8')
    block = src[src.index('def token_matches'):src.index('def heartbeat(')]
    assert 'hmac.compare_digest' in block
    verify = src[src.index('def verify_token(self'):src.index('def verify_token_any')]
    assert 'token_matches' in verify and "!=row['token_hash']" not in verify


# ---- routes: only an authenticated heartbeat writes -------------------------

class _Recorder:
    def __init__(self):
        self.calls = []

    def heartbeat(self, device, data, details=None):
        self.calls.append(('heartbeat', device, data, details))
        return {'device_uuid': device, 'display_number': 7}

    def record_unverified_heartbeat(self, device):
        self.calls.append(('unverified', device))


@pytest.fixture()
def wired(monkeypatch):
    from mesflow.web import execution, kiosk_v2
    rec = _Recorder()
    identity = {'device_uuid': 'ESP-UNIT-1', 'status': 'ACTIVE', 'token_hash': TOKEN_HASH,
                'device_name': 'Máy 7', 'display_number': 7}

    class Repo:
        token_matches = staticmethod(KioskRepository.token_matches)

        def __init__(self):
            pass

        def heartbeat(self, *a, **k):
            return rec.heartbeat(*a, **k)

        def record_unverified_heartbeat(self, *a):
            return rec.record_unverified_heartbeat(*a)

        def verify_token(self, device, token):
            if not KioskRepository.token_matches(identity['token_hash'], token):
                raise RepositoryError('invalid kiosk token')
            return identity

    monkeypatch.setattr(execution, 'KioskRepository', Repo)
    monkeypatch.setattr(kiosk_v2, 'KioskRepository', Repo)
    monkeypatch.setattr(execution, '_legacy_kiosk_identity', lambda body: dict(identity))
    monkeypatch.setattr(kiosk_v2, '_legacy_kiosk_identity', lambda body: dict(identity))
    monkeypatch.setattr(execution.ServerGenerationRepository, 'current', lambda self: {'cluster_id': 'C', 'generation_id': 'G'})
    monkeypatch.setattr(execution.instance_identity, 'current', lambda: {'instance_id': 'I', 'state': 'VERIFIED', 'ota_agent_url': ''})
    app = Flask(__name__)
    app.register_blueprint(execution.bp)
    app.register_blueprint(kiosk_v2.bp)
    return app.test_client(), rec


BODY = {'device_uuid': 'ESP-UNIT-1', 'ui_state': 'READY', 'ip': '192.168.1.9', 'wifi_rssi': -58,
        'firmware_version': '9.9.9', 'device_details_version': 1, 'wifi_ssid': '<img src=x onerror=alert(1)>',
        'mac_address': '84:C7:BB:79:39:6C', 'server_origin': 'https://mes.example.vn', 'reset_reason': 'PANIC'}


@pytest.mark.parametrize('headers', [{}, {'X-Kiosk-Token': ''}, {'X-Kiosk-Token': 'wrong'},
                                     {'X-Kiosk-Token': TOKEN_HASH}])
def test_station_heartbeat_without_valid_token_writes_only_the_unverified_marker(wired, headers):
    client, rec = wired
    r = client.post('/api/station/heartbeat', json=BODY, headers=headers)
    # Unchanged 200 shape: no fielded kiosk is pushed into a rebind loop.
    assert r.status_code == 200, r.text
    body = r.get_json()
    assert body['ok'] is True and body['details_verified'] is False and body['device_name'] == 'Máy 7'
    assert rec.calls == [('unverified', 'ESP-UNIT-1')]


def test_station_heartbeat_with_token_persists_validated_details(wired):
    client, rec = wired
    r = client.post('/api/station/heartbeat', json=BODY, headers={'X-Kiosk-Token': TOKEN, 'Host': 'mes.example.vn',
                                                                   'X-Forwarded-Proto': 'https'})
    assert r.status_code == 200, r.text
    assert r.get_json()['details_verified'] is True
    [(kind, device, mapped, details)] = rec.calls
    assert kind == 'heartbeat' and device == 'ESP-UNIT-1' and mapped['firmware_version'] == '9.9.9'
    assert details['wifi_ssid'] == '<img src=x onerror=alert(1)>'
    assert details['reported_mac'] == '84:C7:BB:79:39:6C' and details['reported_local_ip'] == '192.168.1.9'
    assert details['reported_server_origin'] == 'https://mes.example.vn'
    assert details['observed_server_origin'] == 'https://mes.example.vn' and details['reset_reason'] == 'PANIC'
    assert 'uuid_mismatch' not in details


def test_v2_heartbeat_body_naming_another_kiosk_stores_no_details(wired):
    # v2 resolves the kiosk from device_id and the token is valid for it; the
    # body's device_uuid names another kiosk, so liveness is recorded but no
    # device detail is. (On /station/heartbeat the body's device_uuid selects
    # the identity itself, so there a foreign uuid is simply a wrong token.)
    client, rec = wired
    r = client.post('/api/kiosk/v2/heartbeat', json={**BODY, 'device_id': 'ESP-UNIT-1', 'device_uuid': 'OTHER-KIOSK'},
                    headers={'X-Kiosk-Token': TOKEN})
    assert r.status_code == 200 and r.get_json()['accepted'] is True
    [(kind, device, _mapped, details)] = rec.calls
    assert kind == 'heartbeat' and device == 'ESP-UNIT-1'
    for key in ('wifi_ssid', 'reported_mac', 'reported_local_ip', 'reported_server_origin', 'reset_reason'):
        assert details[key] is None, key


# ---- repository: no redundant identity writes --------------------------------

class _FakeCursor:
    def __init__(self, current):
        self.current, self.sql, self._last = current, [], None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql.append(' '.join(sql.split()))
        if 'FOR UPDATE' in sql and 'FROM kiosk_identities' in sql:
            self._last = dict(self.current)
        elif sql.lstrip().startswith('UPDATE kiosk_identities'):
            self._last = {k: self.current[k] for k in ('id', 'device_uuid', 'status', 'station_id', 'display_number')}
        else:
            self._last = {'device_uuid': self.current['device_uuid'], 'wifi_rssi': -60}

    def fetchone(self):
        return self._last


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


def _run_heartbeat(monkeypatch, current, data, details):
    from contextlib import contextmanager
    from mesflow.db.repositories import execution as repo_module
    cur = _FakeCursor(current)

    @contextmanager
    def fake_transaction():
        yield _FakeConn(cur)

    monkeypatch.setattr(repo_module, 'transaction', fake_transaction)
    KioskRepository().heartbeat(current['device_uuid'], data, details=details)
    return [q for q in cur.sql if q.startswith('UPDATE kiosk_identities')]


def _steady_state(**overrides):
    details = kd.from_heartbeat(ESP64_V1, 'ESP-UNIT-1')
    details.pop('uuid_mismatch')
    details['observed_server_origin'] = 'https://mes.example.vn'
    data = {'firmware_version': '7.1.0', 'firmware_build': 'B1', 'hardware_model': '', 'hardware_profile': '',
            'firmware_artifact_id': '', 'ota_capable': False, 'boot_id': 'ab12', 'uptime_seconds': 3600,
            'boot_reason': '1', 'ui_state': 'READY', 'wifi_rssi': -61}
    current = {'id': 1, 'device_uuid': 'ESP-UNIT-1', 'status': 'ACTIVE', 'station_id': 3, 'display_number': 7,
               'boot_recent': False, 'verified_due': False, **{k: data[k] for k in KioskRepository._HB_IDENTITY_FIELDS},
               **{k: details.get(k) for k in KioskRepository._HB_DETAIL_FIELDS}}
    current.update(overrides)
    return current, data, details


def test_increasing_uptime_alone_does_not_rewrite_the_identity_row(monkeypatch):
    current, data, details = _steady_state()
    for uptime in (3620, 3640, 3660):  # firmware heartbeats every 20 s
        assert _run_heartbeat(monkeypatch, current, {**data, 'uptime_seconds': uptime}, details) == []


def test_identity_row_is_written_when_due_or_when_a_value_changes(monkeypatch):
    current, data, details = _steady_state(verified_due=True)
    assert len(_run_heartbeat(monkeypatch, current, {**data, 'uptime_seconds': 3620}, details)) == 1
    current, data, details = _steady_state()
    assert len(_run_heartbeat(monkeypatch, current, {**data, 'firmware_version': '7.2.0'}, details)) == 1
    assert len(_run_heartbeat(monkeypatch, current, data, {**details, 'wifi_ssid': 'Kho'})) == 1


@pytest.mark.parametrize('headers', [{}, {'X-Kiosk-Token': 'wrong'}])
def test_v2_heartbeat_without_valid_token_writes_only_the_unverified_marker(wired, headers):
    client, rec = wired
    r = client.post('/api/kiosk/v2/heartbeat', json={'device_id': 'ESP-UNIT-1', 'ui_state': 'READY'}, headers=headers)
    assert r.status_code == 200 and r.get_json() == {'accepted': True, 'details_verified': False}
    assert rec.calls == [('unverified', 'ESP-UNIT-1')]


def test_v2_heartbeat_with_token_writes(wired):
    client, rec = wired
    r = client.post('/api/kiosk/v2/heartbeat', json={'device_id': 'ESP-UNIT-1', 'ui_state': 'READY', 'wifi_rssi': -50},
                    headers={'X-Kiosk-Token': TOKEN})
    assert r.status_code == 200 and r.get_json()['accepted'] is True
    assert [c[0] for c in rec.calls] == ['heartbeat'] and rec.calls[0][3]['wifi_rssi'] == -50


def test_tokened_kiosk_heartbeat_rejects_wrong_token_without_writing(wired):
    client, rec = wired
    bad = client.post('/api/kiosk/heartbeat', json=BODY, headers={'X-Kiosk-Token': 'wrong'})
    assert bad.status_code >= 400 and rec.calls == []
    ok = client.post('/api/kiosk/heartbeat', json=BODY, headers={'X-Kiosk-Token': TOKEN})
    assert ok.status_code == 200 and ok.get_json()['details_verified'] is True
    assert [c[0] for c in rec.calls] == ['heartbeat'] and rec.calls[0][3]['reported_mac'] == '84:C7:BB:79:39:6C'


# ---- read side --------------------------------------------------------------

def test_overview_stays_role_gated_and_no_new_public_route():
    src = (ROOT / 'app/mesflow/web/execution.py').read_text(encoding='utf-8')
    head = src[src.index("@bp.get('/kiosk-management/overview')"):src.index('def kiosk_management_overview')]
    assert "@roles_required('admin','manager')" in head
    repo = (ROOT / 'app/mesflow/db/repositories/execution.py').read_text(encoding='utf-8')
    overview = repo[repo.index('def management_overview'):repo.index('ENROLL_PENDING_CAP')]
    for column in ('wifi_ssid', 'reported_mac', 'reported_local_ip', 'reported_server_origin', 'observed_server_origin',
                   'boot_count', 'reset_reason', 'abnormal_boot_streak', 'details_verified_at',
                   'last_unverified_heartbeat_at', 'usb_provision_mac'):
        assert f'ki.{column}' in overview
    assert 'ki.token_hash' not in overview


def test_migration_graph_has_one_head_and_0063_follows_0062():
    # Alembic's own resolver over the real versions directory, not a
    # hand-parsed guess: exactly one head, and 0063 sits on 0062 (#76), 0061
    # (#74) and 0060 (#70).
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    config = Config()
    config.set_main_option('script_location', str(ROOT / 'app/migrations'))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert len(heads) == 1, heads                          # exactly one head; later migrations (0064 standby) build on 0063
    assert '0063_kiosk_device_details' in [r.revision for r in script.iterate_revisions(heads[0], 'base')]
    assert script.get_revision('0063_kiosk_device_details').down_revision == '0062_kiosk_token_observations'
    assert script.get_revision('0062_kiosk_token_observations').down_revision == '0061_kiosk_inactive_no_token'
    assert script.get_revision('0061_kiosk_inactive_no_token').down_revision == '0060_audit_login_failure_index'
    chain = [rev.revision for rev in script.walk_revisions('base', 'heads')]
    assert len(chain) == len(set(chain)) and chain[0] == heads[0]


def test_migration_is_additive_bounded_and_stores_no_secret():
    import re
    text = (ROOT / 'app/migrations/versions/0063_kiosk_device_details.py').read_text(encoding='utf-8')
    assert 'octet_length(wifi_ssid) BETWEEN 1 AND 32' in text
    assert 'boot_count BETWEEN 0 AND 4294967295' in text and 'abnormal_boot_streak BETWEEN 0 AND 255' in text
    for reason in kd.RESET_REASONS:
        assert f"'{reason}'" in text
    assert 'NOT NULL' not in text and 'DEFAULT' not in text.upper()
    names = re.findall(r'^\s*\("([a-z_]+)",', text, re.M)
    assert len(names) == 11
    for secret in ('password', 'token', 'secret', 'psk'):
        assert not any(secret in n for n in names)


def test_ui_module_escapes_device_strings_and_is_loaded_before_app_js():
    js = (ROOT / 'app/mesflow/web/static/pages/kiosk-details.js').read_text(encoding='utf-8')
    assert 'innerHTML' not in js  # builds strings only; app.js inserts them
    for field in ('wifi_ssid', 'reported_server_origin', 'reported_local_ip', 'reported_mac'):
        assert f'esc(k.{field})' in js or f'reported(k,k.{field})' in js
    html = (ROOT / 'app/mesflow/web/templates/app.html').read_text(encoding='utf-8')
    assert html.index('/static/pages/kiosk-details.js') < html.index('/static/app.js')


def test_lone_surrogates_become_null_instead_of_failing_the_heartbeat():
    # json.loads('"\\ud800"') yields a lone surrogate; it must never raise.
    import json
    body = json.loads('{"device_details_version": 1, "wifi_ssid": "ab\\ud800", "server_origin": "http://h\\udfff.example", "mac_address": "84:C7:BB:79:39:6C", "boot_count": 3}')
    d = kd.from_heartbeat(body)
    assert d['wifi_ssid'] is None and d['reported_server_origin'] is None
    assert d['reported_mac'] == '84:C7:BB:79:39:6C' and d['boot_count'] == 3
    assert kd.ssid('\ud800') is None and kd.origin('https://\ud800') is None


@pytest.mark.parametrize('raw', ['"fe80::1%\\ud800"', '"fe80::1%eth\\u0000"', '"fe80::1%eth0"'])
def test_ipv6_zone_ids_are_rejected_so_no_raw_text_reaches_the_db(raw):
    import json
    value = json.loads(raw)
    assert kd.local_ip(value) is None
    assert kd.from_heartbeat({'device_details_version': 1, 'ip': value})['reported_local_ip'] is None
    assert kd.local_ip('fe80::1') == 'fe80::1' and kd.local_ip('192.168.1.41') == '192.168.1.41'
