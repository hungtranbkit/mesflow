"""Local Standby (ADR-002) -- Main-side contract checks that need no database."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from mesflow.domain import standby_signing

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]

RFC8032 = [  # section 7.1, TEST 1..3
    ('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60',
     'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a', '',
     'e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b'),
    ('4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb',
     '3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c', '72',
     '92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00'),
    ('c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7',
     'fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025', 'af82',
     '6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a'),
]


@pytest.mark.parametrize('seed,pub,msg,sig', RFC8032)
def test_signer_matches_rfc8032_vectors(seed, pub, msg, sig):
    s = bytes.fromhex(seed)
    assert standby_signing.public_key(s).hex() == pub
    assert standby_signing.sign(s, bytes.fromhex(msg)).hex() == sig


def test_signer_agrees_with_cryptography_when_available():
    crypto = pytest.importorskip('cryptography.hazmat.primitives.asymmetric.ed25519')
    seed = os.urandom(32)
    key = crypto.Ed25519PrivateKey.from_private_bytes(seed)
    for msg in (b'', b'x', os.urandom(300)):
        assert standby_signing.sign(seed, msg) == key.sign(msg)


def test_sign_document_signs_canonical_body_without_sig():
    doc = standby_signing.sign_document(b'\x01' * 32, 'k', {'b': 1, 'a': 'Đ', 'sig': 'old'})
    assert doc['key_id'] == 'k' and doc['sig'] != 'old'
    assert standby_signing.canonical({'b': 1, 'a': 'Đ'}) == '{"a":"Đ","b":1}'.encode()


def test_seed_must_be_32_bytes_hex():
    with pytest.raises(ValueError):
        standby_signing.seed_from_hex('abc')


def test_flag_defaults_off(monkeypatch):
    from mesflow.db.repositories import standby
    monkeypatch.delenv('MESFLOW_STANDBY_ENABLED', raising=False)
    assert standby.enabled() is False
    monkeypatch.setenv('MESFLOW_STANDBY_ENABLED', 'true')     # only the exact "1" turns it on
    assert standby.enabled() is False
    monkeypatch.setenv('MESFLOW_STANDBY_ENABLED', '1')
    assert standby.enabled() is True


def test_migration_0064_is_additive_and_follows_0063():
    src = (ROOT / 'app/migrations/versions/0064_local_standby.py').read_text()
    assert 'down_revision = "0063_kiosk_device_details"' in src
    up = src.split('def downgrade')[0]
    body = up.split('op.execute(')[1]                          # the SQL, not the docstring
    assert 'ALTER TABLE' not in body.upper() and 'INSERT ' not in body.upper()
    # UPDATE/DELETE appear only in the audit trigger definition (append-only guard), never as statements
    assert not re.search(r';\s*(UPDATE|DELETE)\s', body, re.I)
    assert set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', up)) == {
        'standby_nodes', 'standby_station_grants', 'standby_activators', 'standby_import_events', 'standby_handbacks',
        'standby_activations', 'standby_decisions', 'standby_audit'}
    every = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', up))
    down = src.split('def downgrade')[1]
    tables = set(re.search(r'^TABLES = \(([^)]*)\)', src, re.M).group(1).replace("'", '').replace(',', ' ').split())
    assert tables == every and 'for table in TABLES' in down and 'standby_audit_append_only' in down
    # I7: the downgrade locks, counts and refuses on data; it never drops a non-empty table
    assert 'IN ACCESS EXCLUSIVE MODE' in down and 'raise StandbyDowngradeRefused' in down
    assert down.index('LOCK TABLE') < down.index('SELECT count(*)') < down.index('DROP TABLE')
    assert "mode != 'archive'" in down and 'SET SCHEMA' in down
    # Linear history, single head: no revision has two children, and 0064 has
    # exactly one (0065 kiosk working set builds on it).
    parents = [m.group(1) for p in (ROOT / 'app/migrations/versions').glob('*.py')
               for m in [re.search(r'^down_revision = "([^"]+)"', p.read_text(), re.M)] if m]
    assert len(parents) == len(set(parents))
    children = [p.name for p in (ROOT / 'app/migrations/versions').glob('*.py')
                if re.search(r'^down_revision = "0064_local_standby"', p.read_text(), re.M)]
    assert children == ['0065_kiosk_working_set_manifests.py']


def test_standby_node_is_not_shipped_in_the_production_image():
    dockerfile = (ROOT / 'Dockerfile').read_text()
    assert 'standby' not in dockerfile
    assert 'COPY app /app' in dockerfile


def test_standby_node_does_not_import_the_mesflow_app():
    for path in (ROOT / 'standby/mesflow_standby').glob('*.py'):
        text = path.read_text()
        assert not re.search(r'^\s*(from|import)\s+mesflow(\.|\s|$)', text, re.M), path.name


def test_standby_node_suite_passes():
    """The node's own suite (journal, rules, snapshot, durability, HTTP guards)."""
    out = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-c', os.devnull, '--rootdir', str(ROOT / 'standby'),
                          '-p', 'no:cacheprovider', str(ROOT / 'standby/tests')],
                         capture_output=True, text=True, timeout=600, cwd=ROOT / 'standby')
    assert out.returncode == 0, out.stdout[-3000:] + out.stderr[-2000:]
    assert re.search(r'\d+ passed', out.stdout)


# ------------------------------------------------- staging / four-eyes logic (no DB)
def test_manifest_is_order_independent_and_sensitive_to_every_checked_field():
    from mesflow.db.repositories.standby import StandbyRepository as R
    rows = [{'event_id': 'b', 'seq': 2, 'payload_hash': 'p2', 'state': 'STAGED', 'review_reasons': []},
            {'event_id': 'a', 'seq': 1, 'payload_hash': 'p1', 'state': 'STAGED', 'review_reasons': ['X']}]
    base = R._manifest('APPLY', 'n', 'S1', rows, {'a': [], 'b': []})
    assert base == R._manifest('APPLY', 'n', 'S1', list(reversed(rows)), {'a': [], 'b': []})
    assert base != R._manifest('DISCARD', 'n', 'S1', rows, {'a': [], 'b': []})
    assert base != R._manifest('APPLY', 'n', 'S1', rows, {'a': ['QC_HOLD_NOW'], 'b': []})      # a live check changed
    changed = [dict(rows[0], state='RETRY'), rows[1]]
    assert base != R._manifest('APPLY', 'n', 'S1', changed, {'a': [], 'b': []})
    assert base != R._manifest('APPLY', 'n', 'S1', [dict(rows[0], payload_hash='px'), rows[1]], {'a': [], 'b': []})


def test_hard_reasons_and_action_names():
    from mesflow.db.repositories import standby as sb
    assert sb.StandbyRepository._hard(['FENCED', 'PROVISIONAL:SNAPSHOT_STALE'], []) == ['FENCED']
    assert sb.StandbyRepository._hard(['OWNERSHIP_UNVERIFIED'], ['POSSIBLE_DUPLICATE_START']) == []
    assert sb._action('retry') == 'APPLY' and sb._action('Discard') == 'DISCARD'
    with pytest.raises(ValueError):
        sb._action('force')


@pytest.mark.parametrize('role', ['supervisor', 'operator', 'viewer', ''])
def test_only_admin_or_manager_may_decide(role):
    from mesflow.db.repositories import standby as sb
    with pytest.raises(sb.FourEyesError):
        sb._require_approver('someone', role)
    sb._require_approver('someone', 'manager')
    sb._require_approver('someone', 'ADMIN')


def _row(kind='START', **over):
    item = {'event_type': kind, 'station_code': 'S1', 'employee_id': 1, 'operation_id': 2,
            'received_at': '2026-12-03T08:00:00+00:00', 'session_key': 'LS:x', 'good_qty': 1}
    return {'event_id': '00000000-0000-0000-0000-000000000001', 'node_id': 'n1', 'payload': {**item, **over}}


def test_apply_classifies_business_refusal_vs_infrastructure(monkeypatch):
    """Business refusals are REJECTED_ON_APPLY (reviewable), infrastructure is RETRY
    (actionable) -- never a silent drop, never a stuck state."""
    from mesflow.db.repositories import execution, standby as sb
    from mesflow.db.repositories.base import ConflictError
    repo = sb.StandbyRepository()
    monkeypatch.setattr(repo, '_station', lambda code: {'id': 9, 'code': code})
    calls = []

    class Fake:
        def __init__(self, exc=None):
            self.exc = exc

        def start(self, data, **kw):
            calls.append(data)
            if self.exc:
                raise self.exc
            return {'session': {'id': 77}, 'idempotent_replay': False}
    for exc, want in ((ConflictError('overlap'), 'REJECTED_ON_APPLY'), (RuntimeError('db gone'), 'RETRY'),
                      (OSError('reset'), 'RETRY'), (None, 'APPLIED')):
        monkeypatch.setattr(execution, 'WorkSessionRepository', lambda e=exc: Fake(e))
        state, reason, detail, sid = repo._apply_one(None, _row(), 'quanly', [])
        assert state == want, (exc, state, reason)
    assert all(c['request_id'] == 'EMG-00000000-0000-0000-0000-000000000001' for c in calls)   # stable idempotency key
    assert calls[-1]['device_uuid'] == 'STANDBY:n1' and calls[-1]['occurred_at'].isoformat().startswith('2026-12-03T08:00')
    state, reason, _, _ = repo._apply_one(None, _row(), 'quanly', ['QC_HOLD_NOW'])
    assert (state, reason) == ('REJECTED_ON_APPLY', 'QC_HOLD')                                 # QC re-checked first


@pytest.mark.parametrize('probe,flag', [
    ({'second_path': {'path': 'PHONE_4G', 'note': 'x'}}, ''),
    ({'second_path': {'path': 'OTHER_DEVICE'}}, ''),
    ({'second_path': {'path': 'ADMIN_CONFIRMED'}}, ''),
    ({'second_path': {'path': 'NOT_REQUIRED_BY_CONFIG'}}, 'SECOND_PATH_UNVERIFIED'),
    ({'second_path': {'path': 'phone_4g'}}, 'SECOND_PATH_UNVERIFIED'),     # the node upper-cases; Main is exact
    ({'reachable': False}, 'SECOND_PATH_UNVERIFIED'),                      # older node: no record at all
    ({'second_path': 'PHONE_4G'}, 'SECOND_PATH_UNVERIFIED'),               # malformed: never crashes the import
    ('not-a-dict', 'SECOND_PATH_UNVERIFIED'),
    (None, 'SECOND_PATH_UNVERIFIED'),
])
def test_f5_second_path_flag_fails_closed(probe, flag):
    from mesflow.db.repositories import standby as sb
    assert sb.StandbyRepository._second_path({'activation': {'main_probe': probe}}) == flag
    assert sb.StandbyRepository._second_path({}) == 'SECOND_PATH_UNVERIFIED'
    assert sb.StandbyRepository._second_path({'activation': 'x'}) == 'SECOND_PATH_UNVERIFIED'
    assert 'SECOND_PATH_UNVERIFIED' not in sb.HARD_REASONS          # reviewable with a note, not discard-only
