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


def _login(username, password, client=None):
    return (client or requests).post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': password}, timeout=10)


def _fail(username, n, client=None):
    for _ in range(n):
        assert _login(username, 'wrong-' + uuid.uuid4().hex, client).status_code == 401


def test_unknown_clients_are_throttled_even_for_the_right_password(db, victim):
    username, password = victim
    assert _login(username, password).status_code == 200          # works before any failure
    _fail(username, 10)
    blocked = _login(username, password)
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()['error'] == 'LOGIN_THROTTLED'
    assert int(blocked.headers['Retry-After']) == 15 * 60
    assert _login(username.upper(), password).status_code == 429   # case variants share the bucket
    assert _login(f'nobody-{uuid.uuid4().hex[:8]}', 'x').status_code == 401   # other accounts unaffected
    for _ in range(5):
        _login(username, password)
    with db.cursor() as cur:
        cur.execute("SELECT count(*) n FROM audit_logs WHERE action='LOGIN_THROTTLED' AND actor_username=%s", (username,))
        assert cur.fetchone()['n'] == 1                             # audit growth bounded (1/min/bucket)
        cur.execute("UPDATE audit_logs SET created_at=created_at-interval '16 minutes' "
                    "WHERE action='LOGIN_FAILED' AND actor_username=%s", (username,))
    assert _login(username, password).status_code == 200          # the window is the only lock


def test_guessing_cannot_lock_the_user_out_of_a_device_they_already_use(victim):
    """Account-lockout DoS: an attacker without the user's device cookie
    exhausts only the unknown-client bucket."""
    username, password = victim
    known = requests.Session()
    assert _login(username, password, known).status_code == 200
    assert known.cookies.get('mf_login_device')
    _fail(username, 10)                                             # attacker, no cookie
    for _ in range(15):                                             # keeps guessing: throttled, not counted
        assert _login(username, 'wrong-' + uuid.uuid4().hex).status_code == 429
    assert _login(username, password).status_code == 429           # unknown clients throttled
    assert _login(username, password, known).status_code == 200   # real user's browser still logs in


def test_a_known_device_has_its_own_bounded_bucket(victim):
    username, password = victim
    known = requests.Session()
    assert _login(username, password, known).status_code == 200
    _fail(username, 10, known)
    assert _login(username, password, known).status_code == 429   # guessing from a stolen/known device is limited too
    assert _login(username, password).status_code == 200           # ...without throttling other clients


@pytest.mark.parametrize('cookie', ['garbage', 'eyJ1IjoieCJ9.forged.sig'])
def test_tampered_device_cookie_is_an_unknown_client(victim, cookie):
    username, password = victim
    _fail(username, 10)
    s = requests.Session()
    s.cookies.set('mf_login_device', cookie, path='/api/auth/login')
    assert _login(username, password, s).status_code == 429


def test_device_cookie_of_another_user_does_not_bypass(db, victim):
    username, password = victim
    other = f'throttle-{uuid.uuid4().hex[:10]}'
    with db.cursor() as cur:
        cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) "
                    "VALUES(%s,'Other',%s,'operator',TRUE,FALSE) RETURNING id", (other, generate_password_hash('Other-Pass-9!')))
        oid = cur.fetchone()['id']
    try:
        s = requests.Session()
        assert _login(other, 'Other-Pass-9!', s).status_code == 200
        _fail(username, 10)
        assert _login(username, password, s).status_code == 429
    finally:
        with db.cursor() as cur:
            cur.execute("DELETE FROM audit_logs WHERE actor_username=%s", (other,))
            cur.execute("DELETE FROM users WHERE id=%s", (oid,))


def test_device_cookie_is_httponly_and_scoped_to_the_login_endpoint(victim):
    username, password = victim
    r = _login(username, password)
    header = r.headers.get('Set-Cookie', '')
    cookie = next(c for c in header.split(', mf') if 'login_device' in c)
    assert 'HttpOnly' in cookie and 'Path=/api/auth/login' in cookie and 'SameSite=Lax' in cookie


def test_throttle_uses_the_partial_index(db):
    with db.cursor() as cur:
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname='ix_audit_logs_login_failed_actor'")
        row = cur.fetchone()
    assert row and "WHERE (action = 'LOGIN_FAILED'" in row['indexdef']


def test_kiosk_mode_login_never_becomes_a_known_device(victim):
    username, password = victim
    shared = requests.Session()
    r = shared.post(f'{BASE_URL}/api/auth/login', json={'username': username, 'password': password, 'kiosk_mode': True}, timeout=10)
    assert r.status_code == 200
    assert 'mf_login_device' not in r.headers.get('Set-Cookie', '')
    _fail(username, 10)
    assert _login(username, password, shared).status_code == 429     # the shared terminal is an unknown client
