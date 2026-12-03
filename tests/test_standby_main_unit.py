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
    assert 'ALTER TABLE' not in up.upper() and 'UPDATE ' not in up.upper() and 'DELETE ' not in up.upper()
    assert set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', up)) == {
        'standby_nodes', 'standby_station_grants', 'standby_activators', 'standby_import_events', 'standby_handbacks'}
    heads = [p.name for p in (ROOT / 'app/migrations/versions').glob('*.py')
             if '"0064_local_standby"' in p.read_text() and 'down_revision' in p.read_text() and p.name != '0064_local_standby.py']
    assert heads == []                                          # nobody else builds on 0064 yet: single head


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
