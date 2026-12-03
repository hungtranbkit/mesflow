"""PR #81 standby/emergency: executable contract checks against the real API.

* Runs TODAY: default-OFF/no-exposure and the legacy behaviours the design
  depends on (kiosk-web START idempotency by request_id, read-only snapshot).
* Runs automatically once code lands: every standby/emergency route found in
  source (tests/standby_qa/discover.py, nothing hard-coded) must refuse and
  must not write while the feature flag is at its default.
* Bound scenarios (M01..M10, L01..L10) SKIP with PENDING_INTEGRATION until an
  adapter binding is provided (tests/standby_qa/adapters.py).
DEV/test database only; synthetic fixtures only.
"""
import os
import uuid

import pytest
import requests

from conftest import BASE_URL
from standby_qa import adapters, discover, scenarios_local as L, scenarios_main as M

FLAG_ON = any(os.environ.get(k, '').strip().lower() in ('1', 'true', 'on', 'yes')
              for k in adapters.contract()['flag_env_candidates'])


def _count(db, table):
    with db.cursor() as cur:
        cur.execute(f'SELECT COUNT(*) n FROM {table}')
        return cur.fetchone()['n']


def test_standby_surface_default_off_and_writes_nothing(api, db):
    found = discover.routes()
    before = {t: _count(db, t) for t in ('work_sessions', 'kiosk_client_events', 'kiosk_idempotency')}
    if not found:
        for prefix in adapters.contract()['candidate_prefixes']:
            for method in ('GET', 'POST'):
                r = api.request(method, f'{BASE_URL}{prefix}/status', json={}, timeout=10)
                assert r.status_code == 404, f'{method} {prefix}/status exposed without code: {r.status_code}'
    else:
        if FLAG_ON:
            pytest.skip('standby flag explicitly ON in this environment; default-OFF check not applicable')
        for route in found:
            url = BASE_URL + discover.concrete(route['path'])
            for client in (api, requests):
                r = client.request(route['method'], url, json={'qa_probe': True}, timeout=10)
                assert not (200 <= r.status_code < 300), \
                    f"{route['method']} {route['path']} ({route['file']}:{route['line']}) answered {r.status_code} with flag at default"
    after = {t: _count(db, t) for t in before}
    assert after == before, f'standby probe wrote production tables: {before} -> {after}'


def test_legacy_web_start_replay_same_request_id_is_one_session(api, db, seeded_factory, all_day_test_shift):
    """#81 §6.3 relies on this: a timed-out web START retried with the same request_id never doubles."""
    g = seeded_factory
    body = {'request_id': f'QA-STANDBY-{uuid.uuid4()}', 'employee_id': g['employee_id'],
            'operation_id': g['operation_id'], 'device_uuid': 'QA-STANDBY-WEB'}
    first = api.post(f'{BASE_URL}/api/kiosk-web/start', json=body, timeout=15)
    assert first.status_code == 201, first.text
    replay = api.post(f'{BASE_URL}/api/kiosk-web/start', json=body, timeout=15)
    assert replay.status_code in (200, 201), replay.text
    with db.cursor() as cur:
        cur.execute('SELECT COUNT(*) n FROM work_sessions WHERE employee_id=%s', (g['employee_id'],))
        assert cur.fetchone()['n'] == 1
        cur.execute('SELECT COUNT(*) n FROM kiosk_idempotency WHERE request_id=%s', (body['request_id'],))
        assert cur.fetchone()['n'] == 1


STRICT_URL = os.environ.get('MESFLOW_STRICT_BASE_URL', 'http://mesflow-test-api-strict:8080').rstrip('/')


def test_legacy_offline_snapshot_is_read_only_and_token_gated():
    """The standby cache source must stay GET-only and refuse callers without a kiosk token.

    Checked on the STRICT API (production-default kiosk settings). The default
    test API deliberately enables MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=1 and
    MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1 (compat mode) and DOES serve the
    snapshot without a token there -- so the laptop standby must always use an
    enrolled kiosk token, and production must not run with those flags ON
    (production values: NOT VERIFIED by this test).
    """
    for headers in ({}, {'X-Device-ID': f'QA-STANDBY-UNKNOWN-{uuid.uuid4().hex[:8]}'}):
        r = requests.get(f'{STRICT_URL}/api/kiosk/offline-snapshot', headers=headers, timeout=10)
        assert r.status_code in (400, 401, 403, 404), (headers, r.status_code)
        assert '"employees"' not in r.text
    post = requests.post(f'{STRICT_URL}/api/kiosk/offline-snapshot', json={}, timeout=10)
    assert post.status_code in (401, 403, 405), post.status_code  # never a write endpoint


def _bound(loader):
    try:
        return loader()
    except adapters.PendingIntegration as exc:
        from standby_qa.bindings import dell_adr002
        if dell_adr002.available():
            pytest.skip('BOUND ELSEWHERE: ADR-002 implementation is exercised by test_standby_qa_bound_dell_local.py '
                        '(laptop L01..L10) and test_standby_e2e_qa_pg.py (real node <-> Main); the abstract #81 Main '
                        'API (staging/apply) differs from ADR-002, see docs/business-continuity/qa/standby-emergency-qa.md §9.4')
        pytest.skip(str(exc))


@pytest.mark.parametrize('scenario', M.ALL, ids=lambda f: f.__name__)
def test_bound_main_scenario(scenario, tmp_path):
    factory = _bound(adapters.load_main_factory)
    from standby_qa import model
    local = L.LocalCtx(tmp=tmp_path, new_store=lambda path, clock=None: model.ReferenceLocalStore(path, clock=clock),
                       make_snapshot=model.make_snapshot)
    scenario(M.MainCtx(local=local, new_main=factory))


@pytest.mark.parametrize('scenario', L.ALL, ids=lambda f: f.__name__)
def test_bound_local_scenario(scenario, tmp_path):
    factory = _bound(adapters.load_local_factory)
    make_snapshot = getattr(__import__(factory.__module__, fromlist=['x']), 'make_snapshot', None)
    if make_snapshot is None:
        pytest.skip('PENDING_INTEGRATION: local binding has no DEV make_snapshot signer')
    scenario(L.LocalCtx(tmp=tmp_path, new_store=factory, make_snapshot=make_snapshot,
                        child_spec=os.environ.get('STANDBY_QA_LOCAL_CHILD')))
