from pathlib import Path

from mesflow.domain.qr_identity import employee_badge_payload_sql


def test_employee_qr_query_uses_only_stable_columns():
    source = Path('app/mesflow/web/master_data.py').read_text(encoding='utf-8')
    block = source.split("if kind=='EMPLOYEE':", 1)[1].split("elif kind=='OPERATION':", 1)[0]
    assert 'e.employee_no' in block
    assert 'e.name' in block
    assert 'e.department' not in block
    assert 'e.position' not in block
    # The printed payload comes from the one helper the snapshot QR guard
    # also reads (mesflow#64): stored qr verbatim, canonical only when empty.
    assert "employee_badge_payload_sql('e')" in block
    payload = employee_badge_payload_sql('e')
    assert 'e.qr' in payload
    assert "CASE WHEN COALESCE(e.qr,'')=''" in payload
