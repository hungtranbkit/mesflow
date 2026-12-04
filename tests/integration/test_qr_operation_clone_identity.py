"""A cloned template gets new immutable OPIDs and keeps every workflow bound to them."""
from __future__ import annotations

import uuid

import pytest

from conftest import BASE_URL

pytestmark = [pytest.mark.postgres, pytest.mark.integration,
              pytest.mark.usefixtures('all_day_test_shift')]


def test_two_clones_have_distinct_opids_and_start_finish_the_scanned_rows(api, db):
    from mesflow.db.repositories.master_data import TemplateTreeRepository
    from mesflow.domain.qr_identity import resolve_operation_id
    from mesflow.db.repositories.base import NotFoundError

    suffix = uuid.uuid4().hex[:9].upper()
    repo = TemplateTreeRepository()
    with db.cursor() as cur:
        template_id = cur.execute(
            "INSERT INTO templates(code,name,product,version,active) "
            "VALUES(%s,'Clone identity test','Test product','1',true) RETURNING id",
            (f'TPL-CLONE-{suffix}',)).fetchone()['id']
    repo.replace_tree(template_id, {
        'parts': [{'key': 'part', 'code': 'PART-A', 'name': 'Part A', 'sort_order': 0}],
        'operations': [
            {'part_key': 'part', 'code': 'OP01', 'name': 'Cắt laser', 'sort_order': 0},
            {'part_key': 'part', 'code': 'OP02', 'name': 'Làm nguội', 'sort_order': 1},
        ],
        'equipment': [],
    })
    po_a = repo.instantiate(template_id, code=f'PO-CLONE-A-{suffix}', planned_quantity=10)
    po_b = repo.instantiate(template_id, code=f'PO-CLONE-B-{suffix}', planned_quantity=10)
    po_ids = [po_a['production_order_id'], po_b['production_order_id']]
    employee_ids: list[int] = []
    session_ids: list[int] = []
    try:
        with db.cursor() as cur:
            cur.execute('UPDATE production_orders SET status=\'IN_PROGRESS\' WHERE id=ANY(%s)', (po_ids,))
            cur.execute("""UPDATE operations SET status='IN_PROGRESS'
                WHERE production_order_id=ANY(%s)""", (po_ids,))
            cur.execute("""SELECT o.id,o.code,o.qr,o.production_order_id,p.id part_id,p.code part_code
                FROM operations o JOIN parts p ON p.id=o.part_id
                WHERE o.production_order_id=ANY(%s) ORDER BY o.production_order_id,o.sort_order""",
                (po_ids,))
            operations = [dict(row) for row in cur.fetchall()]

        assert len(operations) == 4
        for code in ('OP01', 'OP02'):
            a = [row for row in operations if int(row['production_order_id']) == int(po_ids[0])
                 and row['code'].endswith(code)][0]
            b = [row for row in operations if int(row['production_order_id']) == int(po_ids[1])
                 and row['code'].endswith(code)][0]
            assert a['part_code'] == b['part_code'] == 'PART-A'
            assert a['id'] != b['id']
            assert a['code'].endswith(code) and b['code'].endswith(code)

        labels_by_po = {}
        for po_id in po_ids:
            response = api.get(f'{BASE_URL}/api/qr-labels', params={
                'type': 'OPERATION', 'production_order_id': po_id, 'active_only': 0,
            }, timeout=20)
            assert response.status_code == 200, response.text[:300]
            labels = {int(item['id']): item['qr_payload'] for item in response.json()['items']}
            labels_by_po[int(po_id)] = labels
        all_ids = [int(row['id']) for row in operations]
        all_payloads = [labels_by_po[int(row['production_order_id'])][int(row['id'])]
                        for row in operations]
        assert len(set(all_ids)) == 4
        assert all(payload == f'WF|OPID|{op_id}' for payload, op_id in zip(all_payloads, all_ids))
        assert len(set(all_payloads)) == 4

        # Even when two cloned POs use the same Part/OP template keys, both
        # public lookup routes and the start/finish write path keep the row ID.
        for index, operation in enumerate(operations):
            op_id = int(operation['id'])
            payload = f'WF|OPID|{op_id}'
            lookup = api.get(f'{BASE_URL}/api/lookup', params={'qr': payload}, timeout=15)
            assert lookup.status_code == 200, lookup.text[:300]
            assert int(lookup.json()['operation']['id']) == op_id
            scanned = api.post(f'{BASE_URL}/api/kiosk-web/scan', json={'qr': payload}, timeout=20)
            assert scanned.status_code == 200, scanned.text[:300]
            assert int(scanned.json()['operation']['id']) == op_id

            with db.cursor() as cur:
                emp = cur.execute("""INSERT INTO employees(employee_no,name,department,position,active,qr)
                    VALUES(%s,'Clone test worker','TEST','Worker',true,%s) RETURNING id""",
                    (f'CLONE-{suffix}-{index}', f'WF|EMP|CLONE-{suffix}-{index}')).fetchone()
                employee_id = int(emp['id'])
            employee_ids.append(employee_id)
            started = api.post(f'{BASE_URL}/api/kiosk-web/start', json={
                'employee_id': employee_id, 'operation_id': op_id,
                'device_uuid': f'CLONE-TEST-{suffix}',
                'request_id': f'CLONE-{suffix}-START-{index}',
            }, timeout=25)
            assert started.status_code == 201, started.text[:400]
            session_id = int(started.json()['session']['id'])
            session_ids.append(session_id)
            assert int(started.json()['session']['operation_id']) == op_id
            with db.cursor() as cur:
                cur.execute('SELECT operation_id,status FROM work_sessions WHERE id=%s', (session_id,))
                actual = cur.fetchone()
            assert int(actual['operation_id']) == op_id and actual['status'] == 'OPEN'

            finished = api.post(f'{BASE_URL}/api/kiosk-web/finish/{session_id}', json={
                'good_qty': 1, 'defect_qty': 0, 'rework_qty': 0,
                'request_id': f'CLONE-{suffix}-FINISH-{index}',
            }, timeout=25)
            assert finished.status_code == 200, finished.text[:400]
            with db.cursor() as cur:
                cur.execute('SELECT operation_id,status FROM work_sessions WHERE id=%s', (session_id,))
                actual = cur.fetchone()
            assert int(actual['operation_id']) == op_id and actual['status'] == 'CLOSED'

        # QR identity survives code rename, while explicit PO context rejects
        # a valid immutable ID belonging to the other cloned PO.
        renamed = operations[0]
        original_id = int(renamed['id'])
        foreign_po = int(po_ids[1] if int(renamed['production_order_id']) == int(po_ids[0]) else po_ids[0])
        with db.cursor() as cur:
            cur.execute('UPDATE operations SET code=%s WHERE id=%s',
                        (f'{renamed["code"]}-RENAMED', original_id))
        assert resolve_operation_id(f'WF|OPID|{original_id}') == original_id
        assert resolve_operation_id(f'WF|OPID|{original_id}',
                                    production_order_id=int(renamed['production_order_id'])) == original_id
        with pytest.raises(NotFoundError):
            resolve_operation_id(f'WF|OPID|{original_id}', production_order_id=foreign_po)
    finally:
        with db.cursor() as cur:
            if session_ids:
                cur.execute('DELETE FROM work_sessions WHERE id=ANY(%s)', (session_ids,))
            if employee_ids:
                cur.execute('DELETE FROM employees WHERE id=ANY(%s)', (employee_ids,))
            cur.execute('DELETE FROM production_trace_events WHERE production_order_id=ANY(%s)', (po_ids,))
            cur.execute('DELETE FROM operations WHERE production_order_id=ANY(%s)', (po_ids,))
            cur.execute('DELETE FROM parts WHERE production_order_id=ANY(%s)', (po_ids,))
            cur.execute('DELETE FROM production_orders WHERE id=ANY(%s)', (po_ids,))
            cur.execute('DELETE FROM template_operations WHERE template_id=%s', (template_id,))
            cur.execute('DELETE FROM template_parts WHERE template_id=%s', (template_id,))
            cur.execute('DELETE FROM templates WHERE id=%s', (template_id,))


def test_delete_then_recreate_does_not_reuse_an_operation_id(db):
    suffix = uuid.uuid4().hex[:8].upper()
    with db.cursor() as cur:
        po_id = cur.execute("""INSERT INTO production_orders(code,product,planned_quantity,status)
            VALUES(%s,'Test','1','PLANNED') RETURNING id""", (f'PO-SEQ-{suffix}',)).fetchone()['id']
        part_id = cur.execute("""INSERT INTO parts(production_order_id,code,name,sort_order)
            VALUES(%s,%s,'Part',0) RETURNING id""", (po_id, f'PART-SEQ-{suffix}')).fetchone()['id']
        first_id = cur.execute("""INSERT INTO operations(production_order_id,part_id,code,name,status,qr)
            VALUES(%s,%s,%s,'Operation','PLANNED',%s) RETURNING id""",
            (po_id, part_id, f'OP-SEQ-{suffix}', f'WF|OP|OP-SEQ-{suffix}')).fetchone()['id']
        cur.execute('DELETE FROM operations WHERE id=%s', (first_id,))
        second_id = cur.execute("""INSERT INTO operations(production_order_id,part_id,code,name,status,qr)
            VALUES(%s,%s,%s,'Operation','PLANNED',%s) RETURNING id""",
            (po_id, part_id, f'OP-SEQ-{suffix}', f'WF|OP|OP-SEQ-{suffix}')).fetchone()['id']
        assert second_id > first_id
        cur.execute('DELETE FROM operations WHERE id=%s', (second_id,))
        cur.execute('DELETE FROM parts WHERE id=%s', (part_id,))
        cur.execute('DELETE FROM production_orders WHERE id=%s', (po_id,))
