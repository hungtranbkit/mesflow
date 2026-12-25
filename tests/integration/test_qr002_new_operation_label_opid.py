"""QR-002: a newly created Operation's stored label is WF|OPID|<id>.

Owner decision 2026-12-21: fix the generator, not the requirement. Every
creation path that system-generates a label (repository create, template
clone, rework bench) stores the immutable row id; already-printed legacy
``WF|OP|<code>`` labels keep resolving, and reusing a code an old label
still claims stays a 409-class conflict.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.postgres


def _suffix() -> str:
    return uuid.uuid4().hex[:8].upper()


def _po_part(db, sfx):
    with db.cursor() as cur:
        cur.execute("""INSERT INTO production_orders(code,product,planned_quantity,status)
            VALUES(%s,'SP',100,'IN_PROGRESS') RETURNING id""", (f'PO-QR002-{sfx}',))
        po_id = cur.fetchone()['id']
        cur.execute("""INSERT INTO parts(production_order_id,code,name,sort_order,active)
            VALUES(%s,%s,'Part',0,true) RETURNING id""", (po_id, f'PQR002-{sfx}'))
        part_id = cur.fetchone()['id']
    return po_id, part_id


def _stored_qr(db, op_id):
    return db.execute('SELECT qr FROM operations WHERE id=%s', (op_id,)).fetchone()['qr']


def test_repository_create_stores_opid_label(db):
    from mesflow.db.repositories.master_data import OperationRepository
    from mesflow.domain.qr_identity import resolve_operation_id

    sfx = _suffix()
    po_id, part_id = _po_part(db, sfx)
    op_id = OperationRepository().create({
        'production_order_id': po_id, 'part_id': part_id,
        'code': f'NEW-{sfx}', 'name': 'Mới'})
    assert _stored_qr(db, op_id) == f'WF|OPID|{op_id}'
    assert resolve_operation_id(f'WF|OPID|{op_id}') == op_id


def test_legacy_printed_label_still_resolves_and_claimed_code_stays_blocked(db):
    from mesflow.db.repositories.base import ConflictError
    from mesflow.db.repositories.master_data import OperationRepository
    from mesflow.domain.qr_identity import resolve_operation_id

    sfx = _suffix()
    po_id, part_id = _po_part(db, sfx)
    code = f'OLD-{sfx}'
    with db.cursor() as cur:
        cur.execute("""INSERT INTO operations(production_order_id,part_id,code,name,status,qr,sort_order)
            VALUES(%s,%s,%s,'Cũ','PLANNED',%s,0) RETURNING id""",
            (po_id, part_id, code, f'WF|OP|{code}'))
        old_id = cur.fetchone()['id']
        cur.execute('UPDATE operations SET code=%s WHERE id=%s', (f'{code}-RENAMED', old_id))

    # Tem đã in ngoài xưởng vẫn quét được sau khi đổi mã.
    assert resolve_operation_id(f'WF|OP|{code}') == old_id
    # Cấp lại mã tem cũ đang đòi vẫn bị chặn (409), không tạo mơ hồ.
    with pytest.raises(ConflictError):
        OperationRepository().create({
            'production_order_id': po_id, 'part_id': part_id,
            'code': code, 'name': 'Trùng tem cũ'})


def test_template_clone_and_rework_store_opid_labels(db):
    from mesflow.db.connection import fetch_all, transaction
    from mesflow.db.repositories.master_data import TemplateTreeRepository
    from mesflow.db.repositories.rework import _rework_operation

    sfx = _suffix()
    with transaction() as conn:
        template_id = conn.execute(
            """INSERT INTO templates(code,name,product,version,active)
               VALUES(%s,'QR002','SP','1',true) RETURNING id""",
            (f'TPL-QR002-{sfx}',)).fetchone()['id']
    repo = TemplateTreeRepository()
    repo.replace_tree(template_id, {
        'parts': [{'key': 'a', 'code': 'PARTA', 'name': 'A', 'sort_order': 0}],
        'operations': [{'part_key': 'a', 'code': 'OP01', 'name': 'A1', 'sort_order': 0}],
        'equipment': []})
    out = repo.instantiate(template_id, code=f'PO-QR002C-{sfx}', planned_quantity=10)
    rows = fetch_all(
        'SELECT id,part_id,qr FROM operations WHERE production_order_id=%s',
        (out['production_order_id'],))
    assert rows, 'template clone created no operations'
    for row in rows:
        assert row['qr'] == f"WF|OPID|{row['id']}", row

    with transaction() as conn:
        with conn.cursor() as cur:
            rework = _rework_operation(cur, out['production_order_id'], rows[0]['part_id'])
    assert rework['qr'] == f"WF|OPID|{rework['id']}", rework
