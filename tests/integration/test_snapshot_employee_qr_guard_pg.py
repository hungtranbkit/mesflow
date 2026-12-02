"""mesflow#64 end to end on PostgreSQL with synthetic fixtures only.

A synthetic badge must read the same in all the places the shop floor reads
it: the label catalogue (what the page shows, copies and prints), the QR
image it renders, the kiosk offline catalogue, and the server lookup. The
guard must reject the 2026-12-01 shape (bare DEV-WORKER-n) and leave genuine
legacy badges untouched. The codified sanitizer is applied inside a
transaction that is always rolled back.
"""
import random
from io import BytesIO
from pathlib import Path

import psycopg
import pytest
import qrcode
import qrcode.image.svg

from conftest import BASE_URL, DATABASE_URL
from mesflow.domain.qr_identity import resolve_employee_id
from mesflow.services.snapshot_qr_guard import run_guard

pytestmark = [pytest.mark.postgres, pytest.mark.integration]

SANITIZER = Path(__file__).resolve().parents[2] / 'scripts' / 'dev-snapshot' / 'sanitize-dev-snapshot.sql'


def _svg(payload):
    # Same call as web/master_data.qr_image; qrcode output is deterministic.
    img = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2,
                      error_correction=qrcode.constants.ERROR_CORRECT_M)
    out = BytesIO(); img.save(out)
    return out.getvalue()


@pytest.fixture()
def synthetic(db):
    base = random.randint(90000, 99000)
    nos = [f'DEV-{base + i:05d}' for i in range(3)]
    bad_no = f'DEV-{base + 5:05d}'
    legacy_no = f'LEGACY-QRG-{base}'
    ids = {}
    with db.cursor() as cur:
        for no in nos:
            cur.execute("INSERT INTO employees(employee_no,name,department,position,qr) "
                        "VALUES(%s,'DEV QA Worker','DEV QA','QA Operator',%s) RETURNING id", (no, f'WF|EMP|{no}'))
            ids[no] = cur.fetchone()['id']
        cur.execute("INSERT INTO employees(employee_no,name,department,position,qr) "
                    "VALUES(%s,'DEV QA Worker','DEV QA','QA Operator',%s) RETURNING id",
                    (bad_no, f'DEV-WORKER-{base + 5}'))
        ids['bad'] = cur.fetchone()['id']
        cur.execute("INSERT INTO employees(employee_no,name,department,position,qr) "
                    "VALUES(%s,'Legacy Card','TEST','Worker',%s) RETURNING id", (legacy_no, legacy_no))
        ids['legacy'] = cur.fetchone()['id']
    yield dict(nos=nos, bad_no=bad_no, legacy_no=legacy_no, ids=ids)
    with db.cursor() as cur:
        cur.execute('DELETE FROM employees WHERE id=ANY(%s)', (list(ids.values()),))


def _label_payload(api, employee_no):
    r = api.get(f'{BASE_URL}/api/qr-labels', params={'type': 'EMPLOYEE', 'q': employee_no}, timeout=15)
    assert r.status_code == 200, r.text
    body = r.json()
    items = body.get('items') or body.get('rows') or body.get('data') or []
    match = [x for x in items if x.get('code') == employee_no]
    assert len(match) == 1, body
    return match[0]['qr_payload']


def test_canonical_badge_is_identical_across_label_image_offline_and_lookup(api, synthetic):
    snapshot = api.get(f'{BASE_URL}/api/kiosk/offline-snapshot', headers={'X-Device-ID': 'QRG-TEST-KIOSK'}, timeout=30)
    assert snapshot.status_code == 200, snapshot.text
    offline = {w['id']: w['qr'] for w in snapshot.json()['workers']}
    for no in synthetic['nos']:
        emp_id = synthetic['ids'][no]
        expected = f'WF|EMP|{no}'
        payload = _label_payload(api, no)
        assert payload == expected                      # shown / copied / printed text
        image = api.get(f'{BASE_URL}/api/qr-image', params={'data': payload}, timeout=15)
        assert image.status_code == 200 and image.content == _svg(expected)  # rendered QR
        assert offline[emp_id] == expected              # ESP offline cache, exact string
        assert resolve_employee_id(payload) == emp_id   # server lookup


def test_guard_rejects_bare_dev_worker_and_spares_legacy(api, db, synthetic):
    with db.cursor() as cur:
        cur.execute('SELECT id,qr FROM employees WHERE id=ANY(%s) ORDER BY id', (list(synthetic['ids'].values()),))
        before = cur.fetchall()
    # The bare value is printed verbatim: that is why kiosks saw UNKNOWN_QR.
    assert _label_payload(api, synthetic['bad_no']).startswith('DEV-WORKER-')

    result = run_guard()
    failed = {f.get('id'): f for f in result.failures}
    bad = failed[synthetic['ids']['bad']]
    assert bad['code'] == 'SYNTHETIC_QR_NOT_CANONICAL'
    assert bad['expected'] == f"WF|EMP|{synthetic['bad_no']}"
    assert {'stored_qr', 'label_payload', 'offline_qr'} <= set(bad['mismatch'])
    for no in synthetic['nos']:
        assert synthetic['ids'][no] not in failed
    legacy = [w for w in result.warnings if w.get('id') == synthetic['ids']['legacy']]
    assert [w['code'] for w in legacy] == ['LEGACY_BADGE_NO_PREFIX']
    assert synthetic['ids']['legacy'] not in failed
    assert not result.ok

    with db.cursor() as cur:
        cur.execute('SELECT id,qr FROM employees WHERE id=ANY(%s) ORDER BY id', (list(synthetic['ids'].values()),))
        assert cur.fetchall() == before                 # read-only: nothing rewritten


def test_codified_sanitizer_produces_canonical_badges_and_fails_closed(synthetic):
    sql = SANITIZER.read_text(encoding='utf-8')
    with psycopg.connect(DATABASE_URL, row_factory=psycopg.rows.dict_row) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute("SELECT count(*) n, count(*) FILTER (WHERE qr='WF|EMP|'||employee_no "
                            "AND employee_no ~ '^DEV-[0-9]{5}$') ok FROM employees")
                counts = cur.fetchone()
                assert counts['n'] > 0 and counts['ok'] == counts['n']
                cur.execute("SELECT count(*) n FROM employees WHERE qr LIKE 'DEV-WORKER-%%'")
                assert cur.fetchone()['n'] == 0
                cur.execute('SELECT username,role FROM users WHERE active')
                assert cur.fetchall() == [{'username': 'admin', 'role': 'admin'}]
                # Re-introduce the original defect: the closing assertion aborts.
                cur.execute("UPDATE employees SET qr='DEV-WORKER-'||id")
                assertion = sql[sql.index('DO $$'):]
                with pytest.raises(psycopg.errors.RaiseException, match='non-canonical badge QR'):
                    cur.execute(assertion)
        finally:
            conn.rollback()
