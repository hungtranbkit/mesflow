"""Unit contract for OfflineSyncRepository._business_once (no database).

Covers the interleavings the integration suite cannot force deterministically:
another kiosk claims the raw key between the pre-check and the business
repository's advisory lock.
"""
import pytest

from mesflow.db.repositories import offline_sync
from mesflow.db.repositories.base import ConflictError
from mesflow.db.repositories.offline_sync import OfflineSyncRepository, scoped_request_id


def _run(monkeypatch, taken, outcomes, is_ours=lambda out: True):
    calls = []
    states = iter(taken)
    monkeypatch.setattr(offline_sync, '_raw_key_taken_by_other_action', lambda *_: next(states))

    def call(key):
        calls.append(key)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return OfflineSyncRepository._business_once('UUID-B', 'LABEL-6', 'START', call, is_ours), calls


def test_fresh_key_uses_raw_id_once(monkeypatch):
    out, calls = _run(monkeypatch, [False], [{'session': {'id': 1}}])
    assert calls == ['LABEL-6'] and out['session']['id'] == 1


def test_key_claimed_by_other_action_after_precheck_retries_scoped(monkeypatch):
    out, calls = _run(monkeypatch, [False, True], [ConflictError('idempotency key used'), {'session': {'id': 2}}])
    assert calls == ['LABEL-6', scoped_request_id('UUID-B', 'LABEL-6')] and out['session']['id'] == 2


def test_genuine_business_conflict_is_not_masked(monkeypatch):
    with pytest.raises(ConflictError):
        _run(monkeypatch, [False, False], [ConflictError('operation not startable')])


def test_replay_of_another_kiosks_outcome_is_never_adopted(monkeypatch):
    theirs = {'idempotent_replay': True, 'session': {'id': 9, 'device_uuid': 'UUID-A'}}
    mine = {'session': {'id': 10, 'device_uuid': 'UUID-B'}}
    out, calls = _run(monkeypatch, [False], [theirs, mine],
                      is_ours=lambda o: o['session']['device_uuid'] == 'UUID-B')
    assert calls == ['LABEL-6', scoped_request_id('UUID-B', 'LABEL-6')] and out is mine


def test_own_replay_stays_on_raw_key(monkeypatch):
    own = {'idempotent_replay': True, 'session': {'id': 9, 'device_uuid': 'UUID-B'}}
    out, calls = _run(monkeypatch, [False], [own], is_ours=lambda o: o['session']['device_uuid'] == 'UUID-B')
    assert calls == ['LABEL-6'] and out is own
