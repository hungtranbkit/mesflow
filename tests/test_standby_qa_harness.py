"""Self-test of the PR #81 standby/emergency QA harness (pure unit, no DB).

1. Every scenario PASSES against the reference oracle.
2. Every targeted mutant (an injected defect) makes its scenario FAIL,
   which proves the scenario really detects that class of bug.
The real implementation is exercised by tests/integration/test_standby_contract_pg.py.
"""
import pytest

from standby_qa import model, scenarios_local as L, scenarios_main as M
from standby_qa.scenarios_local import LocalCtx
from standby_qa.scenarios_main import MainCtx

pytestmark = pytest.mark.unit

REF_CHILD = 'standby_qa.reference_factories:reference'


def _local_ctx(tmp_path, mutants=(), child=REF_CHILD):
    def new_store(path, clock=None):
        return model.ReferenceLocalStore(path, **({'clock': clock} if clock else {}), mutants=set(mutants))
    return LocalCtx(tmp=tmp_path, new_store=new_store, make_snapshot=model.make_snapshot, child_spec=child)


def _main_ctx(tmp_path, mutants=()):
    def new_main(clock=None, flag_enabled=True):
        return model.ReferenceMain(**({'clock': clock} if clock else {}), flag_enabled=flag_enabled,
                                   mutants=set(mutants))
    return MainCtx(local=_local_ctx(tmp_path), new_main=new_main)


@pytest.mark.parametrize('scenario', L.ALL, ids=lambda f: f.__name__)
def test_local_scenario_passes_on_reference(scenario, tmp_path):
    scenario(_local_ctx(tmp_path))


@pytest.mark.parametrize('scenario', M.ALL, ids=lambda f: f.__name__)
def test_main_scenario_passes_on_reference(scenario, tmp_path):
    scenario(_main_ctx(tmp_path))


LOCAL_MUTANTS = [
    ('write_in_standby', L.L01_no_writes_in_standby),
    ('skip_sig_check', L.L02_signed_snapshot_fail_closed),
    ('allow_rollback', L.L02_signed_snapshot_fail_closed),
    ('ignore_expiry', L.L03_stale_thresholds_dev_defaults),
    ('ignore_revoke', L.L04_revoke_and_qc_fail_closed),
    ('ignore_qc', L.L04_revoke_and_qc_fail_closed),
    ('skip_checklist', L.L05_manual_emergency_only),
    ('auto_failback', L.L06_no_auto_failback),
]

CHILD_MUTANTS = [
    ('standby_qa.reference_factories:mutant_ack_before_commit', L.L08_durable_restart_kill9),
    ('standby_qa.reference_factories:mutant_swallow_write_error', L.L09_disk_full_no_false_ack),
]

MAIN_MUTANTS = [
    ('ignore_flag', M.M01_flag_off_default_legacy_unchanged),
    ('ignore_hash', M.M02_idempotent_import_duplicate_hash_mismatch),
    ('ignore_manifest', M.M03_manifest_gap_blocks_apply),
    ('skip_conflicts', M.M04_partition_fence_and_overlap),
    ('skip_conflicts', M.M05_lost_ack_possible_duplicate_start),
    ('allow_double_claim', M.M06_single_claim_per_station),
    ('force_apply', M.M07_qc_hold_rejected_on_apply),
    ('use_import_time', M.M08_original_timestamps),
    ('no_apply_idempotency', M.M09_apply_idempotent_under_lost_ack),
    ('skip_handback_checks', M.M10_approved_handback_only),
]


@pytest.mark.parametrize('mutant,scenario', LOCAL_MUTANTS, ids=lambda x: getattr(x, '__name__', x))
def test_local_mutant_is_detected(mutant, scenario, tmp_path):
    with pytest.raises(AssertionError):
        scenario(_local_ctx(tmp_path, mutants={mutant}))


@pytest.mark.parametrize('child,scenario', CHILD_MUTANTS, ids=lambda x: x.__name__ if callable(x) else x.split(':')[-1])
def test_crash_and_diskfull_mutants_are_detected(child, scenario, tmp_path):
    with pytest.raises(AssertionError):
        scenario(_local_ctx(tmp_path, child=child))


@pytest.mark.parametrize('mutant,scenario', MAIN_MUTANTS, ids=lambda x: getattr(x, '__name__', x))
def test_main_mutant_is_detected(mutant, scenario, tmp_path):
    with pytest.raises(AssertionError):
        scenario(_main_ctx(tmp_path, mutants={mutant}))


def test_discover_finds_prefixed_standby_routes_without_hardcoding(tmp_path):
    from standby_qa import discover
    web = tmp_path / 'app' / 'mesflow' / 'web'
    web.mkdir(parents=True)
    (tmp_path / 'app' / 'migrations' / 'versions').mkdir(parents=True)
    (tmp_path / 'app' / 'migrations' / 'versions' / '0064_standby_windows.py').write_text('x=1\n')
    (web / 'standby.py').write_text(
        "bp = Blueprint('standby', __name__, url_prefix='/api/standby/v1')\n"
        "@bp.post('/windows/<int:window_id>/apply')\ndef a(): pass\n"
        "@bp.route('/status', methods=['GET'])\ndef s(): pass\n"
        "@bp.get('/kiosk/other')\ndef o(): pass\n")
    found = {(r['method'], r['path']) for r in discover.routes(tmp_path)}
    assert ('POST', '/api/standby/v1/windows/<int:window_id>/apply') in found
    assert ('GET', '/api/standby/v1/status') in found
    assert discover.migrations(tmp_path) == ['0064_standby_windows.py']
    assert discover.concrete('/w/<int:window_id>/x/<code>') == '/w/999999/x/QA-PROBE-NONEXISTENT'
