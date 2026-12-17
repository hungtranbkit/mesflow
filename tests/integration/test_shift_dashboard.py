from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.postgres
HCM = ZoneInfo('Asia/Ho_Chi_Minh')


def test_night_shift_keeps_after_midnight_session_in_previous_shift_date(db, api, seeded_factory, cross_midnight_shift):
    # Fix Plan Phase 8: uses the dedicated cross_midnight_shift fixture
    # (22:00->06:00, cross_midnight=TRUE) -- the real NIGHT shift no
    # longer crosses midnight (18:00-00:00, see test_postgres_schema.py's
    # fixed assertion), so this test's own premise (a session starting
    # before midnight, ending after, attributed to the PREVIOUS day's
    # shift_date) needs a shift that genuinely has that property.
    g = seeded_factory
    night = cross_midnight_shift['id']
    start = datetime(2026, 8, 6, 23, 30, tzinfo=HCM)
    end = datetime(2026, 8, 7, 1, 15, tzinfo=HCM)
    row = db.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,started_at,ended_at,good_qty,defect_qty,start_request_id,finish_request_id)
                      VALUES(%s,%s,%s,'docker-e2e','CLOSED',%s,%s,12,1,%s,%s) RETURNING id""",
                     (g['employee_id'], g['operation_id'], g['station_id'], start, end,
                      f"start-night-{g['suffix']}", f"finish-night-{g['suffix']}" )).fetchone()

    response = api.get(f'http://mesflow-test-api:8080/api/dashboard/shift?shift_date=2026-08-06&shift_id={night}&limit=1000', timeout=10)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['context']['shift_date'] == '2026-08-06'
    assert body['context']['cross_midnight'] is True
    assert body['context']['range_start'].startswith('2026-08-06T22:00:00')
    assert body['context']['range_end'].startswith('2026-08-07T06:00:00')
    session_ids = {item['session_id'] for item in body['sessions']}
    assert row['id'] in session_ids


def test_day_shift_session_list_still_includes_same_calendar_date_night_session(db, api, seeded_factory):
    # "Session theo ngày" lists by calendar date, not by the requested
    # shift's own time window -- shift_id only selects which shift's WORK
    # windows are used for work_duration_seconds; it no longer excludes an
    # otherwise same-day session from the list. (Was
    # test_day_shift_does_not_include_night_session, asserting the opposite
    # -- that contract was the bug: see test_early_morning_session_before_
    # shift_anchor_is_listed_for_its_calendar_date below.)
    g = seeded_factory
    day = db.execute("SELECT id FROM work_shifts WHERE code='DAY'").fetchone()['id']
    start = datetime(2026, 8, 6, 18, 30, tzinfo=HCM)
    end = datetime(2026, 8, 6, 19, 0, tzinfo=HCM)
    row = db.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,started_at,ended_at,good_qty,defect_qty,start_request_id,finish_request_id)
                      VALUES(%s,%s,%s,'docker-e2e','CLOSED',%s,%s,3,0,%s,%s) RETURNING id""",
                     (g['employee_id'], g['operation_id'], g['station_id'], start, end,
                      f"start-day-include-{g['suffix']}", f"finish-day-include-{g['suffix']}" )).fetchone()
    response = api.get(f'http://mesflow-test-api:8080/api/dashboard/shift?shift_date=2026-08-06&shift_id={day}&limit=1000', timeout=10)
    assert response.status_code == 200, response.text
    assert row['id'] in {item['session_id'] for item in response.json()['sessions']}


def test_session_ending_exactly_at_midnight_is_not_counted_on_the_next_day(db, api, seeded_factory):
    """Session intervals are half-open: an end at 00:00 has no overlap with the new day."""
    g = seeded_factory
    start = datetime(2026, 9, 27, 6, 42, tzinfo=HCM)
    midnight = datetime(2026, 9, 28, 0, 0, tzinfo=HCM)
    row = db.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,
                      started_at,ended_at,good_qty,defect_qty,close_reason,closed_by_system,
                      start_request_id,finish_request_id)
                      VALUES(%s,%s,%s,'docker-e2e','CLOSED',%s,%s,0,0,'AUTO_CALENDAR_DAY_END',TRUE,%s,%s)
                      RETURNING id""",
                     (g['employee_id'], g['operation_id'], g['station_id'], start, midnight,
                      f"start-midnight-{g['suffix']}", f"finish-midnight-{g['suffix']}" )).fetchone()

    response = api.get('http://mesflow-test-api:8080/api/dashboard/day?date=2026-09-28&limit=1000', timeout=10)
    assert response.status_code == 200, response.text
    body = response.json()
    assert row['id'] not in {item['session_id'] for item in body['sessions']}
    assert g['operation_id'] not in {item['operation_id'] for item in body['items']}


def test_early_morning_session_before_shift_anchor_is_listed_for_its_calendar_date(db, api, seeded_factory):
    # Regression for the "Session theo ngày" bug: a session that starts
    # before the DAY shift's anchor_start (08:00 in this seed) must still
    # appear when listing sessions for that calendar date -- it must not
    # require started_at to be after the shift start.
    g = seeded_factory
    day = db.execute("SELECT id FROM work_shifts WHERE code='DAY'").fetchone()['id']
    start = datetime(2026, 8, 6, 6, 30, tzinfo=HCM)
    end = datetime(2026, 8, 6, 6, 50, tzinfo=HCM)
    row = db.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,started_at,ended_at,good_qty,defect_qty,start_request_id,finish_request_id)
                      VALUES(%s,%s,%s,'docker-e2e','CLOSED',%s,%s,5,0,%s,%s) RETURNING id""",
                     (g['employee_id'], g['operation_id'], g['station_id'], start, end,
                      f"start-early-{g['suffix']}", f"finish-early-{g['suffix']}" )).fetchone()
    response = api.get(f'http://mesflow-test-api:8080/api/dashboard/shift?shift_date=2026-08-06&shift_id={day}&limit=1000', timeout=10)
    assert response.status_code == 200, response.text
    assert row['id'] in {item['session_id'] for item in response.json()['sessions']}


@pytest.mark.parametrize('operation_type,status', [('SETUP','OPEN'), ('SETUP','CLOSED'), ('REWORK','CLOSED')])
def test_daily_dashboard_opt_in_support_labor(db, api, seeded_factory, operation_type, status):
    g = seeded_factory
    # The isolated fixture's operation becomes a support operation.
    db.execute("UPDATE operations SET operation_type=%s WHERE id=%s",
               (operation_type,g['operation_id']))
    start = datetime(2026, 8, 6, 8, 0, tzinfo=HCM)
    end = None if status == 'OPEN' else datetime(2026, 8, 6, 9, 0, tzinfo=HCM)
    row = db.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,
                      started_at,ended_at,good_qty,defect_qty,start_request_id,finish_request_id)
                      VALUES(%s,%s,%s,'docker-e2e',%s,%s,%s,0,0,%s,%s) RETURNING id""",
                     (g['employee_id'],g['operation_id'],g['station_id'],status,start,end,
                      f"start-support-{g['suffix']}",None if status == 'OPEN' else f"finish-support-{g['suffix']}")).fetchone()
    url = 'http://mesflow-test-api:8080/api/dashboard/day?date=2026-08-06&limit=1000'
    default = api.get(url, timeout=10)
    expanded = api.get(url + '&include_support=1', timeout=10)
    assert default.status_code == expanded.status_code == 200
    before, after = default.json(), expanded.json()
    assert 'support_items' not in before
    assert g['operation_id'] not in {x['operation_id'] for x in after['items']}
    assert row['id'] in {x['session_id'] for x in after['sessions']}
    support = next(x for x in after['support_items'] if x['operation_id'] == g['operation_id'])
    assert support['operation_type'] == operation_type
    assert support['session_count'] >= 1
    assert support['open_session_count'] == (1 if status == 'OPEN' else 0)
    assert support['day_work_seconds'] > 0
    assert before['items'] == after['items']
    assert support['day_good_qty'] == support['day_defect_qty'] == 0
