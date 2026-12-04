import base64
import json

import pytest
import uuid

from conftest import NODE, PUB, SEED, T0, ev, iso, make_snapshot, signing

from mesflow_standby import ed25519
from mesflow_standby.service import StandbyError


def test_pure_and_cryptography_verifiers_agree_with_main_signer():
    msg = b'mesflow standby'
    sig = signing.sign(SEED, msg)
    assert ed25519.verify(bytes.fromhex(PUB), msg, sig, force_pure=True)
    assert ed25519.verify(bytes.fromhex(PUB), msg, sig)
    bad = bytes([sig[0] ^ 1]) + sig[1:]
    assert not ed25519.verify(bytes.fromhex(PUB), msg, bad, force_pure=True)
    assert not ed25519.verify(bytes.fromhex(PUB), msg + b'x', sig)


@pytest.mark.parametrize('mutate,code', [
    (lambda d: d.update(version=99), 'SIGNATURE_INVALID'),              # tampered after signing
    (lambda d: d.update(sig=base64.b64encode(b'x' * 64).decode()), 'SIGNATURE_INVALID'),
    (lambda d: d.update(key_id='k-other'), 'KEY_UNKNOWN'),
])
def test_forged_snapshot_quarantined_and_previous_kept(svc, mutate, code):
    doc = make_snapshot(version=2)
    mutate(doc)
    out = svc.accept_snapshot(doc)
    assert out == {'accepted': False, 'code': code}
    assert svc.snapshot().version == 1
    assert svc.journal.q1('SELECT code FROM snapshot_quarantine ORDER BY id DESC')['code'] == code


@pytest.mark.parametrize('kwargs,code', [
    ({'site': 'SITE-OTHER'}, 'SITE_MISMATCH'),
    ({'node': 'node-other'}, 'NODE_MISMATCH'),
    ({'issued': T0 + 3600}, 'ISSUED_IN_FUTURE'),
    ({'issued': T0 - 80 * 3600}, 'EXPIRED'),
])
def test_foreign_future_or_expired_snapshot_rejected(svc, kwargs, code):
    assert svc.accept_snapshot(make_snapshot(version=5, **kwargs))['code'] == code


def test_version_rollback_rejected(svc):
    assert svc.accept_snapshot(make_snapshot(version=3))['accepted']
    assert svc.accept_snapshot(make_snapshot(version=2))['code'] == 'VERSION_NOT_NEWER'
    assert svc.snapshot().version == 3


def test_revoked_key_rejected(make_service):
    s = make_service(revoked_key_ids=['k1'])
    assert s.accept_snapshot(make_snapshot())['code'] == 'KEY_REVOKED'


def test_normal_mode_refresh_is_one_read_only_get(svc, main):
    main.snapshot = make_snapshot(version=7)
    assert svc.refresh_snapshot()['accepted']
    assert main.calls == [('GET', '/api/standby/v1/snapshot')]


def test_normal_mode_takes_no_floor_writes(svc):
    with pytest.raises(StandbyError) as e:
        svc.record_event(ev())
    assert e.value.code == 'STANDBY_NOT_ACTIVE'
    assert svc.journal.counts()['count'] == 0


def _activate(svc, **kw):
    args = dict(station_code='ST1', username='totruong', pin='12345678', reason='Main không phản hồi',
                second_path='PHONE_4G', second_path_note='4G cũng lỗi')
    args.update(kw)
    return svc.activate(**args)


def test_activation_refused_while_main_is_healthy(svc, main):
    main.ready = True
    with pytest.raises(StandbyError) as e:
        _activate(svc)
    assert e.value.code == 'MAIN_REACHABLE'
    assert svc.mode('ST1') == 'NORMAL'


def test_partition_override_needs_admin_and_is_provisional_only(svc, main):
    main.ready = True
    with pytest.raises(StandbyError) as e:
        _activate(svc, partition_override=True)
    assert e.value.code == 'OVERRIDE_REQUIRES_ADMIN'
    out = _activate(svc, username='admin', pin='adminpin1', partition_override=True)
    assert out['mode'] == 'PROVISIONAL_ONLY'
    r = svc.record_event(ev())
    assert r['status'] == 'PROVISIONAL' and 'ACTIVATION_PROVISIONAL' in r['reasons']


def test_wrong_pin_role_and_lockout(svc):
    with pytest.raises(StandbyError) as e:
        _activate(svc, username='viewer', pin='viewer123')
    assert e.value.code == 'ACTIVATOR_NOT_AUTHORISED'
    for _ in range(5):
        with pytest.raises(StandbyError) as e:
            _activate(svc, pin='wrong-pin')
        assert e.value.code == 'PIN_INVALID'
    with pytest.raises(StandbyError) as e:
        _activate(svc)                       # correct PIN, but locked after 5 failures
    assert e.value.code == 'ACTIVATOR_LOCKED'


def test_revoked_activator_refused(make_service):
    s = make_service()
    s.accept_snapshot(make_snapshot(revocations={'employee_ids': [], 'activators': ['totruong'], 'key_ids': []}))
    with pytest.raises(StandbyError) as e:
        _activate(s)
    assert e.value.code == 'ACTIVATOR_NOT_AUTHORISED'


def test_verified_grant_gives_ownership_and_single_writer(svc):
    out = _activate(svc)
    assert (out['ownership'], out['epoch'], out['mode']) == ('VERIFIED', 3, 'CONFIRMED')
    with pytest.raises(StandbyError) as e:
        _activate(svc, username='admin', pin='adminpin1')
    assert e.value.code == 'ALREADY_ACTIVE'
    audit = [r['action'] for r in svc.journal.q('SELECT action FROM audit ORDER BY id')]
    assert 'EMERGENCY_ACTIVATED' in audit


def test_no_grant_means_unverified_ownership_and_provisional(make_service):
    s = make_service()
    s.accept_snapshot(make_snapshot(grant=False))
    out = _activate(s)
    assert out['ownership'] == 'UNVERIFIED' and out['epoch'] == 0
    r = s.record_event(ev())
    assert r['status'] == 'PROVISIONAL' and r['reasons'] == ['OWNERSHIP_UNVERIFIED', 'UNKNOWN_PRIOR_OUTCOME']


def test_activation_needs_a_snapshot(make_service):
    s = make_service()
    with pytest.raises(StandbyError) as e:
        _activate(s)
    assert e.value.code == 'SNAPSHOT_EXPIRED'


def test_snapshot_stored_without_raw_qr(svc):
    raw = svc.journal.latest_snapshot()['doc']
    assert 'WF|EMP|' not in raw and 'WF|OP|' not in raw
    assert json.loads(raw)['node_id'] == NODE


# ------------------------------------------------ F5: second path, fail closed by default
@pytest.mark.parametrize('kw', [dict(second_path=None, second_path_note=''),
                                dict(second_path='PHONE_4G', second_path_note=''),
                                dict(second_path='GUESS', second_path_note='trust me'),
                                dict(second_path='', second_path_note='4G cũng lỗi')])
def test_f5_activation_needs_a_recorded_second_path(svc, kw):
    assert svc.cfg.require_second_path is True                    # default ON
    with pytest.raises(StandbyError) as e:
        _activate(svc, **kw)
    assert e.value.code == 'SECOND_PATH_UNVERIFIED' and e.value.http == 409
    assert svc.mode('ST1') == 'NORMAL'
    assert svc.journal.q1('SELECT COUNT(*) AS n FROM activations')['n'] == 0     # nothing written


def test_f5_second_path_is_recorded_and_sent_to_main(svc):
    out = _activate(svc, second_path='other_device', second_path_note='máy phòng QC cũng lỗi')
    assert out['main_probe']['second_path'] == {'path': 'OTHER_DEVICE', 'note': 'máy phòng QC cũng lỗi'}
    svc.record_event(ev())
    ev_row = svc.journal.q1('SELECT * FROM events ORDER BY seq LIMIT 1')
    item = svc._import_item(ev_row)
    assert item['activation']['main_probe']['second_path']['path'] == 'OTHER_DEVICE'


def test_f5_can_only_be_disabled_by_explicit_config(tmp_path, monkeypatch):
    from mesflow_standby import config
    monkeypatch.setenv('MESFLOW_STANDBY_REQUIRE_SECOND_PATH', '0')
    assert config.load(None).require_second_path is False
    monkeypatch.delenv('MESFLOW_STANDBY_REQUIRE_SECOND_PATH')
    assert config.load(None).require_second_path is True


@pytest.mark.parametrize('raw', ['on', 'off', 'enabled', '', '2', 'True ', 'nope'])
def test_f5_unknown_boolean_is_a_config_error_not_off(monkeypatch, raw):
    from mesflow_standby import config
    monkeypatch.setenv('MESFLOW_STANDBY_REQUIRE_SECOND_PATH', raw)
    if raw.strip().lower() in config.TRUE_WORDS:
        assert config.load(None).require_second_path is True
        return
    with pytest.raises(ValueError, match='require_second_path'):
        config.load(None)


@pytest.mark.parametrize('raw,want', [('1', True), ('TRUE', True), ('yes', True), ('0', False), ('false', False), ('No', False)])
def test_f5_boolean_words_are_exact(monkeypatch, raw, want):
    from mesflow_standby import config
    monkeypatch.setenv('MESFLOW_STANDBY_REQUIRE_SECOND_PATH', raw)
    assert config.load(None).require_second_path is want


def test_f5_json_config_rejects_non_boolean(tmp_path):
    import json
    from mesflow_standby import config
    path = tmp_path / 'c.json'
    path.write_text(json.dumps({'require_second_path': 'maybe'}))
    with pytest.raises(ValueError):
        config.load(path)
    path.write_text(json.dumps({'require_second_path': False}))
    assert config.load(path).require_second_path is False


# --- offline acceptance 2026-12-04 (kiosk laptop): the grant is re-checked for every event -------------
def _short_grant_snapshot(valid_h, version=1, **over):
    snap = make_snapshot(version=version, **over)
    doc = {k: v for k, v in snap.items() if k != 'sig'}
    doc['grants'] = [{**doc['grants'][0], 'valid_until': iso(T0 + valid_h * 3600)}]
    return signing.sign_document(SEED, 'k1', doc)


def test_grant_expiring_during_emergency_turns_new_events_provisional(make_service, clock):
    s = make_service()
    assert s.accept_snapshot(_short_grant_snapshot(2))['accepted']
    assert _activate(s)['ownership'] == 'VERIFIED'
    clock.t = T0 + 2 * 3600 - 1
    before = s.record_event(ev(employee_qr='WF|EMP|E001'))
    clock.t = T0 + 2 * 3600                     # Main fences anything received from now on
    after = s.record_event(ev(employee_qr='WF|EMP|E002'))
    assert before['status'] == 'CONFIRMED_LOCAL'
    assert after['status'] == 'PROVISIONAL' and 'GRANT_EXPIRED' in after['reasons']
    assert 'OWNERSHIP_UNVERIFIED' not in after['reasons']
    st = s.status()['stations'][0]
    assert st['ownership'] == 'VERIFIED' and st['grant_valid_until'] == iso(T0 + 2 * 3600)


def test_grant_revoked_in_a_newer_snapshot_turns_new_events_provisional(make_service, clock):
    s = make_service()
    assert s.accept_snapshot(make_snapshot())['accepted']
    _activate(s)
    assert s.record_event(ev(employee_qr='WF|EMP|E001'))['status'] == 'CONFIRMED_LOCAL'
    assert s.accept_snapshot(make_snapshot(version=2, grant=False))['accepted']
    r = s.record_event(ev(employee_qr='WF|EMP|E002'))
    assert r['status'] == 'PROVISIONAL' and 'GRANT_EXPIRED' in r['reasons']


def test_finish_after_grant_expiry_is_provisional(make_service, clock):
    s = make_service()
    assert s.accept_snapshot(_short_grant_snapshot(2))['accepted']
    _activate(s)
    start = s.record_event(ev(employee_qr='WF|EMP|E001'))
    clock.t = T0 + 3 * 3600
    fin = s.record_event({'event_id': str(uuid.uuid4()), 'event_type': 'FINISH', 'station_code': 'ST1',
                          'local_session_key': start['session_key'], 'good_qty': 3, 'defect_qty': 0, 'rework_qty': 0})
    assert fin['status'] == 'PROVISIONAL' and 'GRANT_EXPIRED' in fin['reasons']
