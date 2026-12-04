"""mesflow#64: a sanitized DEV snapshot must never publish a synthetic
employee badge that is not exactly WF|EMP|<employee_no>.

Pure checks over synthetic fixture rows plus static checks on the codified
sanitizer. The PostgreSQL round trip (label page, QR image, offline
catalogue, lookup) is in tests/integration/test_snapshot_employee_qr_guard_pg.py.
"""
import re
from pathlib import Path

import pytest

from mesflow.domain.qr_identity import canonical_employee_qr, employee_badge_payload_sql
from mesflow.services.snapshot_qr_guard import classify_rows, is_synthetic

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SANITIZER = ROOT / 'scripts' / 'dev-snapshot' / 'sanitize-dev-snapshot.sql'
WRAPPER = ROOT / 'scripts' / 'dev-snapshot' / 'sanitize-and-verify.sh'


def row(id_, employee_no, qr, *, label=None, offline='same', resolved='same'):
    label = qr if label is None else label
    return {'id': id_, 'employee_no': employee_no, 'qr': qr, 'label_payload': label,
            'offline_qr': qr if offline == 'same' else offline,
            'resolved_id': id_ if resolved == 'same' else resolved}


def test_canonical_payload_matches_generator():
    assert canonical_employee_qr('DEV-00001') == 'WF|EMP|DEV-00001'
    assert canonical_employee_qr(' NV001 ') == 'WF|EMP|NV001'


def test_badge_payload_sql_prints_stored_qr_and_falls_back_only_when_empty():
    sql = employee_badge_payload_sql('e')
    assert "COALESCE(e.qr,'')=''" in sql and "'WF|EMP|'||e.employee_no" in sql and 'ELSE e.qr' in sql


def test_canonical_synthetic_snapshot_passes():
    rows = [row(i, f'DEV-{i:05d}', f'WF|EMP|DEV-{i:05d}', resolved=i) for i in range(1, 27)]
    result = classify_rows(rows, require_all_synthetic=True)
    assert result.ok and result.checked == 26 and result.synthetic == 26
    assert result.failures == [] and result.warnings == []


def test_the_2026_12_01_snapshot_is_rejected():
    # Exactly what the uncommitted sanitizer produced: bare DEV-WORKER-n,
    # printed verbatim, cached verbatim, not resolvable by the kiosk.
    rows = [row(i, f'DEV-{i:05d}', f'DEV-WORKER-{i}', resolved=None) for i in range(1, 27)]
    result = classify_rows(rows, require_all_synthetic=True)
    assert not result.ok
    assert len(result.failures) == 26
    assert {f['code'] for f in result.failures} == {'SYNTHETIC_QR_NOT_CANONICAL'}
    first = result.failures[0]
    assert first['expected'] == 'WF|EMP|DEV-00001' and first['stored_qr'] == 'DEV-WORKER-1'
    assert set(first['mismatch']) == {'stored_qr', 'label_payload', 'offline_qr', 'lookup'}


@pytest.mark.parametrize('qr', ['DEV-WORKER-3', 'dev-worker-3'])
def test_bare_worker_marker_alone_marks_row_synthetic(qr):
    assert is_synthetic({'employee_no': 'ANY', 'qr': qr})


@pytest.mark.parametrize('bad_qr', [
    '', 'wf|emp|DEV-00003', 'WF|EMP|DEV-00004', 'WF|EMP|DEV-00003 ', 'WF|EMP|dev-00003', 'EMP|DEV-00003'])
def test_any_non_exact_synthetic_badge_fails(bad_qr):
    result = classify_rows([row(3, 'DEV-00003', bad_qr)], require_all_synthetic=True)
    assert [f['code'] for f in result.failures] == ['SYNTHETIC_QR_NOT_CANONICAL']


def test_offline_catalogue_or_lookup_disagreeing_fails_even_with_canonical_row():
    good = 'WF|EMP|DEV-00001'
    missing = classify_rows([row(1, 'DEV-00001', good, offline=None)])
    wrong_id = classify_rows([row(1, 'DEV-00001', good, resolved=2)])
    assert missing.failures[0]['mismatch'] == ['offline_qr']
    assert wrong_id.failures[0]['mismatch'] == ['lookup']


def test_genuine_legacy_badges_only_warn_and_are_not_touched():
    rows = [
        row(10, 'NV001', 'NV001'),                            # bare legacy card
        row(11, 'NV002', '', label='WF|EMP|NV002', offline=''),  # empty -> label fallback
        row(12, 'NV003', 'WF|EMP|OLD-CARD-3'),                # renumbered, old card kept
        row(13, 'NV004', 'WF|EMP|NV004'),                     # canonical genuine
    ]
    before = [dict(r) for r in rows]
    result = classify_rows(rows)
    assert result.ok and result.failures == []
    assert {w['id']: w['code'] for w in result.warnings} == {
        10: 'LEGACY_BADGE_NO_PREFIX', 11: 'LEGACY_BADGE_NO_PREFIX', 12: 'LEGACY_BADGE_NOT_CANONICAL'}
    assert rows == before


def test_snapshot_mode_rejects_any_unsanitized_employee():
    rows = [row(1, 'DEV-00001', 'WF|EMP|DEV-00001'), row(2, 'NV777', 'WF|EMP|NV777')]
    result = classify_rows(rows, require_all_synthetic=True)
    assert [(f['id'], f['code']) for f in result.failures] == [(2, 'UNSANITIZED_EMPLOYEE')]


def test_empty_employee_table_is_not_a_pass():
    assert not classify_rows([], require_all_synthetic=True).ok


def _statements(sql):
    body = '\n'.join(line for line in sql.splitlines() if not line.lstrip().startswith('--'))
    return [s.strip() for s in body.split(';') if s.strip()]


def test_codified_sanitizer_writes_canonical_badge_and_fails_closed():
    sql = SANITIZER.read_text(encoding='utf-8')
    statements = _statements(sql)
    employee_updates = [s for s in statements if s.startswith('UPDATE employees')]
    assert employee_updates, 'sanitizer must rewrite employees'
    joined = ' '.join(employee_updates)
    assert 'DEV-WORKER' not in joined
    assert "UPDATE employees SET qr='WF|EMP|'||employee_no" in employee_updates
    # Badge is written after the employee_no rewrite, so it follows it.
    assert employee_updates.index("UPDATE employees SET qr='WF|EMP|'||employee_no") > 0
    # No psql variables / copied credentials; caller owns the transaction.
    assert not re.search(r":'?\w+'?", ' '.join(s for s in statements if not s.startswith('DO $$')).replace('::', ''))
    assert not re.search(r'^\s*(BEGIN|COMMIT)\s*;', sql, re.M)
    assert "qr IS DISTINCT FROM 'WF|EMP|'||employee_no" in sql and 'RAISE EXCEPTION' in sql


def test_wrapper_sanitizes_in_one_transaction_then_gates_on_guard():
    text = WRAPPER.read_text(encoding='utf-8')
    assert '--single-transaction' in text and 'ON_ERROR_STOP=1' in text
    assert 'verify-dev-snapshot' in text and '--activation' in text
    # The app image's entrypoint runs migrations and seeds; the guard must not.
    assert '--entrypoint python' in text
    staging = text[text.index('REFUSED'):]
    assert staging.index('sanitize-dev-snapshot.sql') < staging.index('preflight ')
    # Source id captured BEFORE the sanitizer regenerates it.
    assert staging.index("key='mesflow_instance_id'") < staging.index('sanitize-dev-snapshot.sql')
    assert 'PGPASSFILE' not in text
    assert 'snapshot-stage' in text and 'REFUSED' in text


def test_cli_registers_the_guard():
    cli = (ROOT / 'app' / 'mesflow' / 'cli.py').read_text(encoding='utf-8')
    assert "'verify-snapshot-employee-qr':verify_snapshot_employee_qr" in cli
    assert "'verify-dev-snapshot':verify_dev_snapshot" in cli


def test_large_ids_are_padded_not_truncated():
    sql = SANITIZER.read_text(encoding='utf-8')
    assert "lpad(id::text,greatest(5,length(id::text)),'0')" in sql
    assert "lpad(id::text,5,'0')" not in sql
    assert "'^DEV-[0-9]{5,}$'" in sql
    assert is_synthetic({'employee_no': 'DEV-123456', 'qr': 'WF|EMP|DEV-123456'})
    assert classify_rows([row(123456, 'DEV-123456', 'WF|EMP|DEV-123456')], require_all_synthetic=True).ok


def test_inactive_rows_are_checked_on_what_they_still_print():
    # Inactive: not in the kiosk catalogue, never resolvable -- by design.
    ok = row(5, 'DEV-00005', 'WF|EMP|DEV-00005', offline=None, resolved=None)
    ok['active'] = False
    assert classify_rows([ok], require_all_synthetic=True).ok
    bare = row(6, 'DEV-00006', 'DEV-WORKER-6', offline=None, resolved=None)
    bare['active'] = False
    failure = classify_rows([bare], require_all_synthetic=True).failures[0]
    assert failure['code'] == 'SYNTHETIC_QR_NOT_CANONICAL'
    assert set(failure['mismatch']) == {'stored_qr', 'label_payload'}
    real = row(7, 'NV007', 'WF|EMP|NV007', offline=None, resolved=None)
    real['active'] = False
    assert [f['code'] for f in classify_rows([real], require_all_synthetic=True).failures] == ['UNSANITIZED_EMPLOYEE']
    assert classify_rows([real]).ok  # outside snapshot mode genuine data is left alone


def test_sanitizer_never_rewrites_operation_qr_or_code():
    # Legacy Unicode labels (PO6391 OP01/OP02) must survive byte for byte.
    for stmt in _statements(SANITIZER.read_text(encoding='utf-8')):
        if stmt.startswith('UPDATE operations'):
            assert not re.search(r'\b(qr|code)\s*=', stmt), stmt
        assert not stmt.startswith('DELETE FROM operations'), stmt
