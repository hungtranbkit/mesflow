"""Login hardening (2026-12-03 trust-boundary audit).

1. /login?next= flowed verbatim into location.href after authentication:
   an open redirect, and next=javascript:... ran script in the MESFlow origin.
2. /api/auth/login had no failed-attempt limit at all.
"""
from __future__ import annotations

import html
import re
import uuid

import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = [pytest.mark.postgres, pytest.mark.integration]


def _rendered_next(next_value):
    r = requests.get(f'{BASE_URL}/login', params={'next': next_value, 'noauto': '1'}, timeout=10)
    assert r.status_code == 200
    m = re.search(r'id="nextUrl" value="([^"]*)"', r.text)
    return html.unescape(m.group(1))


@pytest.mark.parametrize('evil', ['https://evil.example/x', '//evil.example', 'javascript:alert(1)',
                                  '/\\evil.example', 'JaVaScRiPt:alert(1)', 'data:text/html,x', ' /app'])
def test_login_page_never_renders_a_foreign_or_script_destination(evil):
    assert _rendered_next(evil) == '/app'


@pytest.mark.parametrize('ok', ['/app', '/kiosk-management', '/po?id=5#ops'])
def test_login_page_keeps_same_origin_paths(ok):
    assert _rendered_next(ok) == ok


@pytest.fixture()
def victim(db):
    username = f'throttle-{uuid.uuid4().hex[:10]}'
    password = 'Correct-Horse-9!'
    with db.cursor() as cur:
        cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) "
                    "VALUES(%s,'Throttle Test',%s,'operator',TRUE,FALSE) RETURNING id",
                    (username, generate_password_hash(password)))
        uid = cur.fetchone()['id']
    yield username, password
    with db.cursor() as cur:
        cur.execute("DELETE FROM audit_logs WHERE lower(actor_username)=lower(%s)", (username,))
        cur.execute("DELETE FROM users WHERE id=%s", (uid,))


def _login(username, password):
    return requests.post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10)


def test_failed_logins_are_throttled_per_username_even_for_the_right_password(db, victim):
    username, password = victim
    assert _login(username, password).status_code == 200          # works before any failure
    for _ in range(10):
        assert _login(username, 'wrong-' + uuid.uuid4().hex).status_code == 401
    blocked = _login(username, password)
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()['error'] == 'LOGIN_THROTTLED'
    assert int(blocked.headers['Retry-After']) == 15 * 60
    # Case variants count against the same account.
    assert _login(username.upper(), password).status_code == 429
    # Another account is unaffected.
    other = _login(f'nobody-{uuid.uuid4().hex[:8]}', 'x')
    assert other.status_code == 401
    with db.cursor() as cur:
        cur.execute("SELECT count(*) n FROM audit_logs WHERE action='LOGIN_THROTTLED' AND actor_username=%s", (username,))
        assert cur.fetchone()['n'] >= 1
        # The window is the only thing holding the lock: age the failures out and it clears.
        cur.execute("UPDATE audit_logs SET created_at=created_at-interval '16 minutes' "
                    "WHERE action='LOGIN_FAILED' AND actor_username=%s", (username,))
    assert _login(username, password).status_code == 200


def test_throttle_uses_the_partial_index(db):
    with db.cursor() as cur:
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname='ix_audit_logs_login_failed_actor'")
        row = cur.fetchone()
    assert row and "WHERE (action = 'LOGIN_FAILED'" in row['indexdef']
