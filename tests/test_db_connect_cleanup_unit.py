"""_connect() must not leak a connection when its own setup fails.

transaction() calls _connect(), which opens a psycopg connection and then runs
SET TIME ZONE + COMMIT on it. If either step raises, the caller never receives
the connection, so nobody else can close it: _connect() itself must close it
and re-raise the ORIGINAL error unchanged (a failing close() must not mask it).
Fault injection only: no PostgreSQL needed.
"""
import psycopg
import pytest

from mesflow.db import connection as dbc


class FakeConn:
    def __init__(self, fail_on=None, exc=None, close_exc=None):
        self.fail_on, self.exc, self.close_exc = fail_on, exc, close_exc
        self.closed = False
        self.close_calls = 0

    def execute(self, sql, *a, **k):
        if self.fail_on == 'execute':
            raise self.exc
        return self

    def commit(self):
        if self.fail_on == 'commit':
            raise self.exc

    def rollback(self):
        pass

    def close(self):
        self.close_calls += 1
        self.closed = True
        if self.close_exc is not None:
            raise self.close_exc


@pytest.fixture
def fake(monkeypatch):
    holder = {}

    def install(**kw):
        conn = FakeConn(**kw)
        holder['conn'] = conn
        monkeypatch.setattr(dbc.psycopg, 'connect', lambda *a, **k: conn)
        return conn
    return install


@pytest.mark.parametrize('step', ['execute', 'commit'])
def test_setup_failure_closes_the_connection_and_reraises_the_original(fake, step):
    original = psycopg.OperationalError(f'boom in {step}')
    conn = fake(fail_on=step, exc=original)
    with pytest.raises(psycopg.OperationalError) as info:
        dbc._connect()
    assert info.value is original
    assert conn.closed and conn.close_calls == 1


def test_base_exception_during_setup_still_closes(fake):
    conn = fake(fail_on='execute', exc=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        dbc._connect()
    assert conn.closed


def test_failing_close_does_not_mask_the_setup_error(fake):
    original = psycopg.OperationalError('SET TIME ZONE failed')
    conn = fake(fail_on='commit', exc=original, close_exc=RuntimeError('close failed too'))
    with pytest.raises(psycopg.OperationalError) as info:
        dbc._connect()
    assert info.value is original
    assert conn.close_calls == 1


def test_transaction_outside_a_request_does_not_leak_on_setup_failure(fake):
    conn = fake(fail_on='execute', exc=psycopg.OperationalError('boom'))
    with pytest.raises(psycopg.OperationalError):
        with dbc.transaction():
            pytest.fail('body must not run when setup failed')
    assert conn.closed


def test_successful_setup_returns_an_open_connection(fake):
    conn = fake()
    assert dbc._connect() is conn
    assert not conn.closed
