"""0067: kiosk_client_events UNIQUE moves from client_event_id to
(kiosk_id, client_event_id). Scratch databases and synthetic rows only.

- upgrade keeps every row and swaps the constraint;
- after upgrade the same id from two kiosks is allowed, from one kiosk is not;
- downgrade REFUSES while an id is shared by two kiosks (restoring the global
  constraint would mean deleting a real device's event), and is an exact
  inverse once it is not.
"""
from __future__ import annotations

import os
import subprocess
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

pytestmark = pytest.mark.postgres

APP_DIR = '/workspace/app'
BASE_DSN = os.environ.get('DATABASE_URL', 'postgresql://mesflow_test:mesflow_test_password@postgres-test:5432/mesflow_test')
HEAD, PREV = '0067_kiosk_client_event_scope', '0066_kiosk_refused_bind_hint'


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn):
    env = dict(os.environ, DATABASE_URL=dsn)
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=env, capture_output=True, text=True, timeout=300)


@pytest.fixture
def scratch():
    name = f'mesflow_cescope_{uuid.uuid4().hex[:10]}'
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    yield _dsn(name)
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _constraints(dsn):
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        rows = c.execute("""SELECT conname, pg_get_constraintdef(oid) d FROM pg_constraint
                            WHERE conrelid='kiosk_client_events'::regclass AND contype='u'""").fetchall()
        version = c.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
    return version, {r['conname']: r['d'] for r in rows}


def _insert(dsn, kiosk, event_id, seq):
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("""INSERT INTO kiosk_client_events(client_event_id,payload_hash,kiosk_id,local_sequence,event_type)
                     VALUES(%s,'H',%s,%s,'START')""", (event_id, kiosk, seq))


def test_upgrade_keeps_rows_and_scopes_uniqueness_per_kiosk(scratch):
    assert _alembic('upgrade', PREV, dsn=scratch).returncode == 0
    _insert(scratch, 'KIOSK-A', 'LABEL-0000000006', 6)
    r = _alembic('upgrade', HEAD, dsn=scratch)
    assert r.returncode == 0, r.stderr[-2000:]
    version, cons = _constraints(scratch)
    assert version == HEAD
    assert cons.get('uq_kiosk_client_event_identity') == 'UNIQUE (kiosk_id, client_event_id)'
    assert 'kiosk_client_events_client_event_id_key' not in cons
    assert cons.get('uq_kiosk_client_event_sequence') == 'UNIQUE (kiosk_id, local_sequence)'
    with psycopg.connect(scratch) as c:
        assert c.execute('SELECT count(*) FROM kiosk_client_events').fetchone()[0] == 1

    _insert(scratch, 'KIOSK-B', 'LABEL-0000000006', 6)  # other identity: allowed
    with pytest.raises(psycopg.errors.UniqueViolation):
        _insert(scratch, 'KIOSK-A', 'LABEL-0000000006', 99)  # same identity: refused


def test_downgrade_refuses_shared_ids_then_is_exact_inverse(scratch):
    assert _alembic('upgrade', HEAD, dsn=scratch).returncode == 0
    _insert(scratch, 'KIOSK-A', 'LABEL-0000000006', 6)
    _insert(scratch, 'KIOSK-B', 'LABEL-0000000006', 6)
    r = _alembic('downgrade', PREV, dsn=scratch)
    assert r.returncode != 0 and 'cannot downgrade 0067' in r.stderr
    assert _constraints(scratch)[0] == HEAD
    with psycopg.connect(scratch) as c:
        assert c.execute('SELECT count(*) FROM kiosk_client_events').fetchone()[0] == 2

    with psycopg.connect(scratch, autocommit=True) as c:
        c.execute("DELETE FROM kiosk_client_events WHERE kiosk_id='KIOSK-B'")
    r = _alembic('downgrade', PREV, dsn=scratch)
    assert r.returncode == 0, r.stderr[-2000:]
    version, cons = _constraints(scratch)
    assert version == PREV
    assert cons.get('kiosk_client_events_client_event_id_key') == 'UNIQUE (client_event_id)'
    assert 'uq_kiosk_client_event_identity' not in cons
    assert _alembic('upgrade', HEAD, dsn=scratch).returncode == 0
