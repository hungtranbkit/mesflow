"""Independent QA: abstract laptop scenarios L01..L10 against the REAL Dell
standby node (PR #83, ADR-002) -- no Main, no network, synthetic DEV data.

Skips as PENDING_INTEGRATION on trees without standby/mesflow_standby.
"""
import pytest

from standby_qa import adapters, scenarios_local as L
from standby_qa.bindings import dell_adr002 as B

pytestmark = pytest.mark.unit

CHILD = 'standby_qa.bindings.dell_adr002:child_factory'

DEVIATIONS = {
    'L07_unknown_prior_outcome_flag': (
        'DEVIATION vs #81 §6.2: ADR-002 has no time-window/operator UNKNOWN_PRIOR_OUTCOME flag; it marks '
        'MAIN_SESSION_STATE_UNKNOWN only when the snapshot shows an open Main session, and relies on Main '
        'validation at import (see test_standby_e2e_qa_pg.py lost-ACK case)'),
}


@pytest.mark.parametrize('scenario', L.ALL, ids=lambda f: f.__name__)
def test_dell_node_scenario(scenario, tmp_path, request):
    if not B.available():
        pytest.skip('PENDING_INTEGRATION: standby/mesflow_standby not in this tree')
    if scenario.__name__ in DEVIATIONS:
        request.applymarker(pytest.mark.xfail(strict=True, reason=DEVIATIONS[scenario.__name__]))
    ctx = L.LocalCtx(tmp=tmp_path, new_store=B.factory, make_snapshot=B.make_snapshot, child_spec=CHILD)
    try:
        scenario(ctx)
    except adapters.PendingIntegration as exc:
        pytest.skip(f'partial: steps before this point passed; {exc}')


def test_dell_node_verified_grant_confirms_and_unverified_stays_provisional(tmp_path):
    """Ownership: a live grant for this node -> CONFIRMED_LOCAL; no grant -> PROVISIONAL(OWNERSHIP_UNVERIFIED)."""
    if not B.available():
        pytest.skip('PENDING_INTEGRATION')
    clock = L.Clock()
    e, o = L.people(2), L.ops(1)
    for grant, expect in ((True, 'CONFIRMED_LOCAL'), (False, 'PROVISIONAL')):
        s = B.factory(str(tmp_path / f'g{grant}.sqlite3'), clock=clock)
        assert s.load_snapshot(B.make_snapshot(1, clock(), e, o, grant=grant))['accepted']
        s.enable_emergency('sup-a', 'supervisor', L.CHECKLIST_OK, 'Main down, verified')
        ack = s.start(e[0]['qr'], o[0]['qr'])
        assert ack['local_status'] == expect, (grant, ack)
        assert ('OWNERSHIP_UNVERIFIED' in ack['flags']) is (not grant)
        s.close()


def test_dell_node_snapshot_refresh_is_get_only_and_wrong_key_rejected(tmp_path):
    if not B.available():
        pytest.skip('PENDING_INTEGRATION')
    clock = L.Clock()
    s = B.factory(str(tmp_path / 'k.sqlite3'), clock=clock)
    e, o = L.people(1), L.ops(1)
    assert s.load_snapshot(B.make_snapshot(1, clock(), e, o))['accepted']
    forged = B.make_snapshot(2, clock(), e, o)
    forged['key_id'] = 'unknown-key'
    r = s.load_snapshot(forged)
    assert not r['accepted'] and s.snapshot_status()['version'] == 1, r
    assert all(m == 'GET' for m, _ in s.main.calls)
