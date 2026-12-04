import base64
import json

import pytest
from conftest import NODE, PUB, SEED, T0, ev, make_snapshot, signing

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
    args = dict(station_code='ST1', username='totruong', pin='12345678', reason='Main không phản hồi')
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
