"""Request-scoped connection reuse in mesflow.db.connection.transaction().

Inside ONE Flask request, sequential transaction() blocks reuse one physical
PostgreSQL connection instead of opening (and authenticating) a new one per
query (production audit 2026-12-07: 7 connections / ~105 ms of a ~185 ms
/api/lookup). Every transaction() must keep its OWN commit/rollback boundary,
exactly as before:

* nested transaction() blocks never share the outer one's connection;
* a rollback, a BaseException or a dead backend never leaks into the next block;
* nothing is shared between requests or threads, and outside a request the
  old open-per-call behaviour is unchanged;
* the connection is closed when the request ends, error or not.
"""
import threading
import uuid

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from mesflow.core.config import settings
from mesflow.db.connection import execute, fetch_all, fetch_one, transaction
from mesflow.web.app import create_app

TABLE = '_it_db_request_scoped_connection'


def _admin_conn():
    return psycopg.connect(settings.database_url, autocommit=True)


@pytest.fixture(scope='module')
def app():
    with _admin_conn() as c:
        c.execute(f'CREATE TABLE IF NOT EXISTS {TABLE} (k text PRIMARY KEY, v text)')
    app = create_app()
    routes = {}

    def route(rule):
        def deco(fn):
            app.add_url_rule(rule, endpoint=rule, view_func=fn)
            routes[rule] = fn
            return fn
        return deco

    @route('/_it/dbreuse/pids')
    def pids():
        out = [fetch_one('SELECT pg_backend_pid() pid')['pid'] for _ in range(5)]
        out.append(fetch_all('SELECT pg_backend_pid() pid')[0]['pid'])
        return {'pids': out}

    @route('/_it/dbreuse/boundaries')
    def boundaries():
        rows = []
        for _ in range(2):
            with transaction() as conn:
                rows.append(conn.execute(
                    'SELECT txid_current() x, clock_timestamp() t, now() n, current_setting(%s) tz, '
                    'pg_backend_pid() pid', ('TimeZone',)).fetchone())
        same_pid = rows[0]['pid'] == rows[1]['pid']
        return {'same_pid': same_pid, 'txids_differ': rows[0]['x'] != rows[1]['x'],
                'now_advanced': rows[1]['n'] > rows[0]['n'], 'tz': [r['tz'] for r in rows]}

    @route('/_it/dbreuse/nested')
    def nested():
        key = request_key()
        pids = {}
        try:
            with transaction() as outer:
                outer.execute(f'INSERT INTO {TABLE}(k,v) VALUES (%s,%s)', (key + '-outer', 'o'))
                pids['outer'] = outer.execute('SELECT pg_backend_pid() p').fetchone()['p']
                with transaction() as inner:
                    inner.execute(f'INSERT INTO {TABLE}(k,v) VALUES (%s,%s)', (key + '-inner', 'i'))
                    pids['inner'] = inner.execute('SELECT pg_backend_pid() p').fetchone()['p']
                raise RuntimeError('roll back the outer block only')
        except RuntimeError:
            pass
        after = fetch_one('SELECT pg_backend_pid() p')['p']
        found = sorted(r['k'] for r in fetch_all(f'SELECT k FROM {TABLE} WHERE k LIKE %s', (key + '%',)))
        return {'outer': pids['outer'], 'inner': pids['inner'], 'after': after, 'found': found, 'key': key}

    @route('/_it/dbreuse/rollback')
    def rollback():
        key = request_key()
        try:
            with transaction() as conn:
                conn.execute(f'INSERT INTO {TABLE}(k,v) VALUES (%s,%s)', (key, 'x'))
                first = conn.execute('SELECT pg_backend_pid() p').fetchone()['p']
                raise ValueError('business error')
        except ValueError:
            pass
        with transaction() as conn:
            state = {
                'pid': conn.execute('SELECT pg_backend_pid() p').fetchone()['p'],
                'row': conn.execute(f'SELECT count(*) n FROM {TABLE} WHERE k=%s', (key,)).fetchone()['n'],
                'tz': conn.execute('SHOW TIME ZONE').fetchone()['TimeZone'],
                'autocommit': conn.autocommit,
                'row_is_dict': isinstance(conn.execute('SELECT 1 a').fetchone(), dict),
            }
        return {'first': first, **state}

    class Abort(BaseException):
        pass

    @route('/_it/dbreuse/base-exception')
    def base_exception():
        key = request_key()
        try:
            with transaction() as conn:
                conn.execute(f'INSERT INTO {TABLE}(k,v) VALUES (%s,%s)', (key, 'x'))
                first = conn.execute('SELECT pg_backend_pid() p').fetchone()['p']
                raise Abort()
        except Abort:
            pass
        second = fetch_one('SELECT pg_backend_pid() p')['p']
        n = fetch_one(f'SELECT count(*) n FROM {TABLE} WHERE k=%s', (key,))['n']
        return {'first': first, 'second': second, 'committed': n}

    @route('/_it/dbreuse/terminated')
    def terminated():
        first = fetch_one('SELECT pg_backend_pid() p')['p']
        with _admin_conn() as admin:
            admin.execute('SELECT pg_terminate_backend(%s)', (first,))
            for _ in range(50):
                if not admin.execute('SELECT 1 FROM pg_stat_activity WHERE pid=%s', (first,)).fetchone():
                    break
                admin.execute('SELECT pg_sleep(0.02)')
        second = fetch_one('SELECT pg_backend_pid() p')['p']
        return {'first': first, 'second': second}

    @route('/_it/dbreuse/slow')
    def slow():
        a = fetch_one('SELECT pg_backend_pid() p, pg_sleep(0.2)')['p']
        b = fetch_one('SELECT pg_backend_pid() p')['p']
        return {'pids': [a, b]}

    @route('/_it/dbreuse/fail')
    def fail():
        pid = fetch_one('SELECT pg_backend_pid() p')['p']
        app.config['_it_last_pid'] = pid
        raise RuntimeError('unexpected failure after a query')

    @route('/_it/dbreuse/unicode')
    def unicode_roundtrip():
        key = request_key()
        text = 'Nguyễn Thị Ánh – Công đoạn MÀI ỹ ơ ư đ 💡 ｶﾀｶﾅ'
        execute(f'INSERT INTO {TABLE}(k,v) VALUES (%s,%s)', (key, text))
        back = fetch_one(f'SELECT v, length(v) n, octet_length(v) b FROM {TABLE} WHERE k=%s', (key,))
        return {'sent': text, 'back': back['v'], 'chars': back['n'], 'bytes': back['b']}

    app.config['PROPAGATE_EXCEPTIONS'] = False
    yield app
    with _admin_conn() as c:
        c.execute(f'DROP TABLE IF EXISTS {TABLE}')


def request_key():
    return f'it-{uuid.uuid4()}'


def _alive(pid):
    with _admin_conn() as c:
        return c.execute('SELECT 1 FROM pg_stat_activity WHERE pid=%s', (pid,)).fetchone() is not None


def test_sequential_transactions_in_one_request_reuse_one_connection(app):
    pids = app.test_client().get('/_it/dbreuse/pids').get_json()['pids']
    assert len(pids) == 6
    assert len(set(pids)) == 1, pids


def test_connection_is_closed_when_the_request_ends(app):
    pid = app.test_client().get('/_it/dbreuse/pids').get_json()['pids'][0]
    assert not _alive(pid)


def test_two_requests_never_share_a_connection(app):
    client = app.test_client()
    a = set(client.get('/_it/dbreuse/pids').get_json()['pids'])
    b = set(client.get('/_it/dbreuse/pids').get_json()['pids'])
    assert not (a & b) or not any(_alive(p) for p in a)


def test_each_block_is_still_its_own_transaction(app):
    body = app.test_client().get('/_it/dbreuse/boundaries').get_json()
    assert body['txids_differ'] is True
    assert body['now_advanced'] is True
    assert body['tz'] == ['UTC', 'UTC']


def test_nested_block_keeps_its_own_connection_and_commit_boundary(app):
    body = app.test_client().get('/_it/dbreuse/nested').get_json()
    assert body['inner'] != body['outer']
    # inner committed on its own; outer rolled back
    assert body['found'] == [body['key'] + '-inner']


def test_rollback_leaves_a_clean_connection_for_the_next_block(app):
    body = app.test_client().get('/_it/dbreuse/rollback').get_json()
    assert body['row'] == 0
    assert body['tz'] == 'UTC'
    assert body['autocommit'] is False
    assert body['row_is_dict'] is True


def test_base_exception_discards_the_connection_and_commits_nothing(app):
    body = app.test_client().get('/_it/dbreuse/base-exception').get_json()
    assert body['committed'] == 0
    assert body['second'] != body['first']
    assert not _alive(body['first'])


def test_terminated_backend_is_replaced_by_a_fresh_connection(app):
    body = app.test_client().get('/_it/dbreuse/terminated').get_json()
    assert body['second'] != body['first']


def test_request_error_still_closes_the_connection(app):
    response = app.test_client().get('/_it/dbreuse/fail')
    assert response.status_code == 500
    assert not _alive(app.config['_it_last_pid'])


def test_concurrent_requests_use_disjoint_connections(app):
    results, errors = [], []

    def worker():
        try:
            results.append(app.test_client().get('/_it/dbreuse/slow').get_json()['pids'])
        except Exception as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors
    assert len(results) == 8
    for pids in results:
        assert pids[0] == pids[1]
    firsts = [pids[0] for pids in results]
    assert len(set(firsts)) == 8, firsts


def test_outside_a_request_every_call_still_opens_and_closes_its_own_connection():
    a = fetch_one('SELECT pg_backend_pid() p')['p']
    b = fetch_one('SELECT pg_backend_pid() p')['p']
    assert a != b
    assert not _alive(a) and not _alive(b)


def test_unicode_round_trip_through_a_reused_connection(app):
    body = app.test_client().get('/_it/dbreuse/unicode').get_json()
    assert body['back'] == body['sent']
    assert body['chars'] == len(body['sent'])
    assert body['bytes'] == len(body['sent'].encode('utf-8'))
