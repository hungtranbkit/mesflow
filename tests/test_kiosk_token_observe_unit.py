"""observe mode lets a wrong/missing kiosk token through and records it;
enforce refuses it (2026-12-03, ESP drops START/FINISH on 403)."""
import dataclasses
import hashlib

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def ctx(monkeypatch):
    from mesflow.web import execution
    from mesflow.web.app import create_app
    seen = []
    monkeypatch.setattr(execution, '_observe_kiosk_token', lambda identity, state, outcome: seen.append((state, outcome)))
    app = create_app()
    identity = {'device_uuid': 'OBS-1', 'token_hash': hashlib.sha256(b'right').hexdigest()}
    return execution, app, identity, seen


def _mode(monkeypatch, execution, mode, bridge=False):
    from mesflow.core import config
    monkeypatch.setattr(config, 'settings', dataclasses.replace(config.settings, kiosk_token_enforcement=mode, allow_legacy_tokenless_kiosk=bridge))


@pytest.mark.parametrize('headers,state', [({}, 'missing'), ({'X-Kiosk-Token': 'wrong'}, 'mismatch')])
def test_observe_allows_and_records(monkeypatch, ctx, headers, state):
    execution, app, identity, seen = ctx
    _mode(monkeypatch, execution, 'observe')
    with app.test_request_context('/api/kiosk/offline-snapshot', headers=headers):
        assert execution._require_device_token(identity) is identity
    assert seen == [(state, 'allowed_observe')]


@pytest.mark.parametrize('headers,state', [({}, 'missing'), ({'X-Kiosk-Token': 'wrong'}, 'mismatch')])
def test_enforce_refuses_and_records(monkeypatch, ctx, headers, state):
    from mesflow.domain.errors import PermissionDeniedError
    execution, app, identity, seen = ctx
    _mode(monkeypatch, execution, 'enforce')
    with app.test_request_context('/api/kiosk/offline-snapshot', headers=headers):
        with pytest.raises(PermissionDeniedError):
            execution._require_device_token(identity)
    assert seen == [(state, 'refused')]


def test_own_token_passes_in_both_modes_without_a_write(monkeypatch, ctx):
    execution, app, identity, seen = ctx
    for mode in ('observe', 'enforce'):
        _mode(monkeypatch, execution, mode)
        with app.test_request_context('/x', headers={'X-Kiosk-Token': 'right'}):
            assert execution._require_device_token(identity) is identity
    assert seen == []


@pytest.mark.parametrize('mode,bridge', [('observe', False), ('observe', True), ('enforce', True)])
def test_revoked_credential_is_refused_in_every_mode(monkeypatch, ctx, mode, bridge):
    from mesflow.domain.errors import PermissionDeniedError
    execution, app, identity, seen = ctx
    _mode(monkeypatch, execution, mode, bridge)
    with app.test_request_context('/api/kiosk/offline-snapshot'):
        with pytest.raises(PermissionDeniedError, match='KIOSK_REENROLL_REQUIRED'):
            execution._require_device_token({'device_uuid': 'OBS-2', 'token_hash': '', 'credential_revoked_at': '2026-12-03T05:00:00Z'})
    assert seen == [('missing', 'refused')]


def test_legacy_kiosk_that_never_held_a_token_still_uses_the_bridge(monkeypatch, ctx):
    execution, app, identity, seen = ctx
    _mode(monkeypatch, execution, 'enforce', bridge=True)
    legacy = {'device_uuid': 'OBS-3', 'token_hash': '', 'credential_revoked_at': None}
    with app.test_request_context('/api/kiosk/offline-snapshot'):
        assert execution._require_device_token(legacy) is legacy
    assert seen == [('missing', 'allowed_bridge')]
