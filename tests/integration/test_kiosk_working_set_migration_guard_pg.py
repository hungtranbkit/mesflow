"""0065 downgrade never drops working-set bookkeeping silently (scratch DBs, synthetic rows).

- empty 0065 -> downgrade to 0064 is an exact inverse, re-upgrade works;
- rows present -> downgrade REFUSES, version stays 0065, rows intact;
- MESFLOW_WORKING_SET_DOWNGRADE=archive -> table MOVED to kiosk_ws_archive_<ts>
  with the same rows, version 0064 (what an older image's `alembic upgrade
  head` can start on), and re-upgrade recreates an empty live table while the
  archive is kept.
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
HEAD, PREV = '0065_kiosk_working_set', '0064_local_standby'


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn, **env):
    e = dict(os.environ, DATABASE_URL=dsn)
    e.pop('MESFLOW_WORKING_SET_DOWNGRADE', None)
    e.update(env)
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=e, capture_output=True, text=True, timeout=300)


@pytest.fixture
def scratch():
    name = f'mesflow_wsguard_{uuid.uuid4().hex[:10]}'
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    yield _dsn(name)
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _state(dsn):
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        version = c.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
        live = c.execute("SELECT to_regclass('public.kiosk_working_set_manifests') t").fetchone()['t']
        rows = c.execute('SELECT count(*) n FROM kiosk_working_set_manifests').fetchone()['n'] if live else None
        archives = {}
        for r in c.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'kiosk_ws_archive_%' ORDER BY 1").fetchall():
            archives[r['nspname']] = c.execute(
                f'SELECT kiosk_id, seq FROM "{r["nspname"]}".kiosk_working_set_manifests ORDER BY seq').fetchall()
    return version, rows, archives


def _seed(dsn):
    with psycopg.connect(dsn, autocommit=True) as c:
        for seq in (1, 2):
            c.execute("""INSERT INTO kiosk_working_set_manifests(kiosk_id,seq,revision,capacity,eligible_total,entries)
                         VALUES('SYNTH-KIOSK',%s,'r','320','0','[]')""", (seq,))


def test_empty_0065_downgrades_exactly_and_reupgrades(scratch):
    assert _alembic('upgrade', HEAD, dsn=scratch).returncode == 0
    r = _alembic('downgrade', PREV, dsn=scratch)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _state(scratch) == (PREV, None, {})
    assert _alembic('upgrade', 'head', dsn=scratch).returncode == 0
    assert _state(scratch) == (HEAD, 0, {})


def test_nonempty_0065_refuses_then_archive_moves_rows(scratch):
    assert _alembic('upgrade', HEAD, dsn=scratch).returncode == 0
    _seed(scratch)
    r = _alembic('downgrade', PREV, dsn=scratch)
    assert r.returncode != 0 and 'refusing to drop kiosk_working_set_manifests' in r.stderr
    assert _state(scratch) == (HEAD, 2, {})
    r = _alembic('downgrade', PREV, dsn=scratch, MESFLOW_WORKING_SET_DOWNGRADE='archive')
    assert r.returncode == 0, r.stderr[-2000:]
    version, live, archives = _state(scratch)
    assert version == PREV and live is None and len(archives) == 1
    assert [tuple(x.values()) for x in next(iter(archives.values()))] == [('SYNTH-KIOSK', 1), ('SYNTH-KIOSK', 2)]
    assert _alembic('upgrade', 'head', dsn=scratch).returncode == 0
    version, live, archives2 = _state(scratch)
    assert (version, live) == (HEAD, 0) and archives2 == archives
