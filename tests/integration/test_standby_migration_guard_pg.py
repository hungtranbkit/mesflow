"""QA #82 I7: the 0064 downgrade never silently drops Local Standby data.

Scratch databases only (created and dropped here); synthetic rows.
- empty 0064 -> downgrade to 0063 is an exact inverse (fresh install / flag never used);
- any standby row -> downgrade REFUSES, version stays 0064, every table and row intact, no partial schema;
- explicit MESFLOW_STANDBY_DOWNGRADE=archive -> tables MOVED to standby_archive_<ts>, counts verified,
  version 0063, re-upgrade works and the archive is kept;
- a pg_dump of a non-empty 0064 DB restores into a fresh DB with the same rows, and the guard refuses there too;
- the .400-era rollback path (app image without 0064) cannot start on a 0064 DB, which is why the
  preferred rollback is flag OFF on .401 (asserted via the alembic error, not by running an old image).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

pytestmark = pytest.mark.postgres

APP_DIR = '/workspace/app'
BASE_DSN = os.environ.get('DATABASE_URL', 'postgresql://mesflow_test:mesflow_test_password@postgres-test:5432/mesflow_test')
TABLES = ('standby_audit', 'standby_decisions', 'standby_handbacks', 'standby_import_events',
          'standby_activations', 'standby_activators', 'standby_station_grants', 'standby_nodes')


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn, **env):
    e = dict(os.environ, DATABASE_URL=dsn)
    e.pop('MESFLOW_STANDBY_DOWNGRADE', None)
    e.update(env)
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=e, capture_output=True, text=True, timeout=300)


@pytest.fixture
def scratch():
    names = []

    def make():
        name = f'mesflow_sbguard_{uuid.uuid4().hex[:10]}'
        with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
            admin.execute(f'CREATE DATABASE "{name}"')
        names.append(name)
        return _dsn(name)
    yield make
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        for name in names:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _state(dsn):
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
        version = c.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
        public = {r['table_name'] for r in c.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE 'standby_%'")}
        counts = {t: c.execute(f'SELECT count(*) AS n FROM {t}').fetchone()['n'] for t in sorted(public)}
        archives = [r['nspname'] for r in c.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'standby_archive_%' ORDER BY 1")]
        fn = c.execute("SELECT n.nspname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                       "WHERE p.proname='standby_audit_append_only' ORDER BY 1").fetchall()
    return version, counts, archives, [r['nspname'] for r in fn]


def _seed(dsn):
    """One row in every standby table, as a real incident leaves them (synthetic)."""
    eid, hid, did = (str(uuid.uuid4()) for _ in range(3))
    h = 'b' * 64
    with psycopg.connect(dsn, autocommit=True) as c:
        st = c.execute("INSERT INTO stations(code,name,workshop,production_line) VALUES('SBG-1','g','DEV','DEV') RETURNING id").fetchone()[0]
        uid = c.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
        if uid is None:
            uid = c.execute("INSERT INTO users(username,display_name,password_hash,role) VALUES('sbguard','SB guard','x','supervisor') RETURNING id").fetchone()
        c.execute("INSERT INTO standby_nodes(node_id,name,token_sha256) VALUES('node-guard','g',%s)", ('a' * 64,))
        c.execute("INSERT INTO standby_station_grants(node_id,station_id,epoch,valid_until) VALUES('node-guard',%s,1,now()+interval '1 day')", (st,))
        c.execute("INSERT INTO standby_activators(user_id,pin_kdf) VALUES(%s,'{}')", (uid[0],))
        c.execute("""INSERT INTO standby_activations(node_id,activation_id,station_code,activated_by,activator_role,activated_at,mode,ownership,epoch)
                     VALUES('node-guard',1,'SBG-1','totruong','supervisor',now(),'CONFIRMED','VERIFIED',1)""")
        c.execute("""INSERT INTO standby_import_events(event_id,node_id,seq,payload_hash,row_hash,station_code,epoch,event_type,local_status,state,payload,received_at)
                     VALUES(%s,'node-guard',1,%s,%s,'SBG-1',1,'START','CONFIRMED_LOCAL','STAGED','{}',now())""", (eid, h, h))
        c.execute("""INSERT INTO standby_decisions(id,kind,node_id,station_code,actor,actor_role,manifest_sha256,request_sha256,event_ids,result)
                     VALUES(%s,'DISCARD','node-guard','SBG-1','quanly','manager',%s,%s,'[]','{}')""", (did, h, h))
        c.execute("""INSERT INTO standby_handbacks(id,node_id,station_code,activation_id,epoch,max_seq,event_count,last_row_hash)
                     VALUES(%s,'node-guard','SBG-1',1,1,1,1,%s)""", (hid, h))
        c.execute("INSERT INTO standby_audit(actor,action) VALUES('quanly','GUARD_TEST')")


def test_empty_0064_downgrades_to_0063_exactly(scratch):
    dsn = scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=dsn).returncode == 0
    assert set(_state(dsn)[1]) == set(TABLES)
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _state(dsn) == ('0063_kiosk_device_details', {}, [], [])
    assert _alembic('upgrade', 'head', dsn=dsn).returncode == 0


def test_nonempty_0064_downgrade_refuses_and_changes_nothing(scratch):
    dsn = scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=dsn).returncode == 0
    _seed(dsn)
    before = _state(dsn)
    assert before[0] == '0064_local_standby' and set(before[1]) == set(TABLES) and all(before[1].values()), before
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn)
    assert r.returncode != 0 and 'refusing to drop Local Standby data' in r.stderr, r.stderr[-1500:]
    assert _state(dsn) == before                     # same version, all 8 tables, same rows, no archive
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn, MESFLOW_STANDBY_DOWNGRADE='yes-drop-it')
    assert r.returncode != 0 and 'only "archive" is accepted' in r.stderr
    assert _state(dsn) == before
    with psycopg.connect(dsn, autocommit=True) as c:      # audit stays append-only
        with pytest.raises(psycopg.Error):
            c.execute('DELETE FROM standby_audit')


def test_refusal_holds_a_lock_so_no_write_slips_in(scratch):
    """The guard locks every table before counting: a concurrent writer holding a row lock makes the
    downgrade fail on lock_timeout (nothing changed) instead of dropping under it."""
    dsn = scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=dsn).returncode == 0
    with psycopg.connect(dsn) as writer:
        writer.execute("INSERT INTO standby_nodes(node_id,name,token_sha256) VALUES('node-race','r',%s)", ('c' * 64,))
        # transaction left open: the inserted row is invisible to the downgrade, but the table is locked
        r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn, MESFLOW_MIGRATION_LOCK_TIMEOUT='2s')
        assert r.returncode != 0, 'downgrade ran while a writer held standby_nodes'
        writer.commit()
    v, counts, archives, _ = _state(dsn)
    assert v == '0064_local_standby' and counts['standby_nodes'] == 1 and not archives


def test_archive_workflow_moves_verifies_and_reupgrades(scratch):
    dsn = scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=dsn).returncode == 0
    _seed(dsn)
    before = _state(dsn)[1]
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn, MESFLOW_STANDBY_DOWNGRADE='archive')
    assert r.returncode == 0, r.stderr[-2000:]
    v, counts, archives, fn = _state(dsn)
    assert v == '0063_kiosk_device_details' and counts == {} and len(archives) == 1
    with psycopg.connect(dsn, autocommit=True) as c:
        moved = {t: c.execute(f'SELECT count(*) FROM {archives[0]}.{t}').fetchone()[0] for t in TABLES}
        with pytest.raises(psycopg.Error):
            c.execute(f'DELETE FROM {archives[0]}.standby_audit')      # trigger travelled with the table
    assert moved == before and fn == [archives[0]]
    r = _alembic('upgrade', '0064_local_standby', dsn=dsn)   # re-upgrade 0064 itself (later heads add other tables)
    assert r.returncode == 0, r.stderr[-2000:]
    v, counts, archives2, fn = _state(dsn)
    assert v == '0064_local_standby' and set(counts) == set(TABLES) and not any(counts.values())
    assert archives2 == archives and sorted(fn) == sorted(['public', archives[0]])
    # RB-8 step 6: restore the archive over the fresh empty tables (one transaction, verified counts)
    sql = '/workspace/standby/packaging/restore-standby-archive.sql'
    r = subprocess.run(['psql', dsn, '-v', 'ON_ERROR_STOP=1', '-v', f'archive={archives[0]}', '-f', sql],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    v, counts, archives3, fn = _state(dsn)
    assert v == '0064_local_standby' and counts == before and archives3 == [] and fn == ['public']
    with psycopg.connect(dsn, autocommit=True) as c:
        with pytest.raises(psycopg.Error):
            c.execute('DELETE FROM standby_audit')                  # append-only again on the public function
    # restoring twice refuses: the live tables now hold rows
    r = subprocess.run(['psql', dsn, '-v', 'ON_ERROR_STOP=1', '-v', 'archive=standby_archive_20000101000000', '-f', sql],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and _state(dsn)[1] == before


def test_backup_restore_keeps_rows_and_guard_still_refuses(scratch, tmp_path):
    src, dst = scratch(), scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=src).returncode == 0
    _seed(src)
    dump = tmp_path / 'standby.dump'
    subprocess.run(['pg_dump', '-Fc', '-f', str(dump), src], check=True, timeout=300)
    subprocess.run(['pg_restore', '--no-owner', '-d', dst, str(dump)], check=True, timeout=300)
    assert _state(dst) == _state(src)
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dst)
    assert r.returncode != 0 and _state(dst) == _state(src)


def test_older_image_cannot_boot_on_0064_so_rollback_is_flag_off(scratch):
    """An app image built before 0064 runs `alembic upgrade head` at start; against a 0064 DB alembic
    cannot locate the revision and the container stops (fail closed). Simulated with a script dir that
    does not contain 0064."""
    dsn = scratch()
    assert _alembic('upgrade', '0064_local_standby', dsn=dsn).returncode == 0
    old = '/tmp/mig-before-0064'
    shutil.rmtree(old, ignore_errors=True)
    shutil.copytree(APP_DIR + '/migrations', old + '/migrations')
    for name in os.listdir(old + '/migrations/versions'):   # an image before 0064 has none of 0064+
        if name[:4].isdigit() and int(name[:4]) >= 64:
            os.remove(old + '/migrations/versions/' + name)
    shutil.copy(APP_DIR + '/alembic.ini', old + '/alembic.ini')
    e = dict(os.environ, DATABASE_URL=dsn, PYTHONPATH=APP_DIR)
    r = subprocess.run(['alembic', 'upgrade', 'head'], cwd=old, env=e, capture_output=True, text=True, timeout=300)
    assert r.returncode != 0 and "Can't locate revision" in (r.stderr + r.stdout), r.stderr[-1500:]
