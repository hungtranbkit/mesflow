"""mesflow#64: read-only preflight for login and instance isolation, the two
other regressions of the 2026-12-01 DEV refresh. DB access is stubbed."""
import pytest

from mesflow.core import instance_identity as ident
from mesflow.services import dev_snapshot_preflight as pf

pytestmark = pytest.mark.unit


@pytest.fixture()
def users(monkeypatch):
    holder = {}
    monkeypatch.setattr('mesflow.db.connection.fetch_all', lambda sql, params=None: holder['rows'])
    return holder


def test_login_requires_single_active_admin_named_admin(users):
    users['rows'] = [{'id': 1, 'username': 'dev-admin', 'role': 'admin', 'password_hash': 'x'}]
    failures = []
    pf._check_login(failures, activation=False)
    assert failures[0]['code'] == 'DEV_LOGIN_ACCOUNT' and failures[0]['active_usernames'] == ['dev-admin']
    users['rows'] = [{'id': 1, 'username': 'admin', 'role': 'admin', 'password_hash': 'h'},
                     {'id': 2, 'username': 'op', 'role': 'supervisor', 'password_hash': 'h'}]
    failures = []
    pf._check_login(failures, activation=False)
    assert failures[0]['code'] == 'DEV_LOGIN_ACCOUNT'


def test_activation_requires_a_real_admin_password(users):
    users['rows'] = [{'id': 1, 'username': 'admin', 'role': 'admin', 'password_hash': pf.DISABLED_HASH}]
    staging, activation = [], []
    pf._check_login(staging, activation=False)
    pf._check_login(activation, activation=True)
    assert staging == []
    assert activation[0]['code'] == 'DEV_ADMIN_PASSWORD_NOT_SET'


def _identity(monkeypatch, instance_id, binding, secret):
    meta = {ident.ID_KEY: instance_id, ident.BINDING_KEY: binding}
    monkeypatch.setattr(ident, '_meta', lambda key: meta.get(key, ''))
    monkeypatch.setattr(ident, '_secret', lambda: secret)
    # Never the writing path: current() records a first binding.
    monkeypatch.setattr(ident, 'current', lambda: pytest.fail('preflight must not call current()'))


@pytest.mark.parametrize('binding,secret,state', [
    ('random-from-sanitizer', 'dev-secret', 'UNVERIFIED_CLONE'),
    ('', '', 'UNVERIFIED_NO_SECRET'),
    ('', 'dev-secret', 'UNBOUND'),
])
def test_activation_rejects_unverified_clone(monkeypatch, binding, secret, state):
    _identity(monkeypatch, 'new-id', binding, secret)
    failures = []
    info = pf._check_identity(failures, activation=True, source_instance_id='src-id')
    assert info['instance_state'] == state
    assert [f['code'] for f in failures] == ['INSTANCE_NOT_VERIFIED']
    staging = []
    pf._check_identity(staging, activation=False, source_instance_id='src-id')
    assert staging == []  # expected before new-install


def test_activation_passes_after_new_install_and_rejects_source_id(monkeypatch):
    _identity(monkeypatch, 'new-id', ident._binding('new-id', 'dev-secret'), 'dev-secret')
    failures = []
    assert pf._check_identity(failures, activation=True, source_instance_id='src-id')['instance_state'] == 'VERIFIED'
    assert failures == []
    _identity(monkeypatch, 'src-id', ident._binding('src-id', 'dev-secret'), 'dev-secret')
    failures = []
    pf._check_identity(failures, activation=True, source_instance_id='src-id')
    assert [f['code'] for f in failures] == ['INSTANCE_ID_NOT_ISOLATED']
