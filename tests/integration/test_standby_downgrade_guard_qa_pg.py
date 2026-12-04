"""Independent QA regression for finding I7 (PR #83): `0064_local_standby` downgrade must not
destroy the emergency ledger. Scratch databases only, synthetic rows only.

On 5a092f2 the downgrade DROPs all 8 standby tables unconditionally (append-only audit and
four-eyes decisions included), so the "non-empty is refused" and race tests FAIL there.
Contract checked here (implementation-agnostic):
  * any row in a ledger table (audit, decisions, import events, activations, handbacks)
    -> `alembic downgrade 0063` exits non-zero, version stays 0064, every standby table and
    every row is still there (the refusal is transactional: nothing half-dropped);
  * a completely empty standby schema -> downgrade succeeds and removes exactly the tables;
  * race: a ledger row committed while the downgrade is running must not be dropped
    (check-then-drop without a lock is the bug this guards against).
NOT xfail. Skips only when the tree has no 0064 migration.
"""
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / 'app' / 'migrations' / 'versions' / '0064_local_standby.py'
if not MIGRATION.is_file():
    pytest.skip('PENDING_INTEGRATION: no 0064_local_standby migration in this tree', allow_module_level=True)

pytestmark = pytest.mark.postgres
APP_DIR = str(ROOT / 'app')
BASE_DSN = os.environ.get('DATABASE_URL', 'postgresql://mesflow_test:mesflow_test_password@postgres-test:5432/mesflow_test')
STANDBY_TABLES = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', MIGRATION.read_text()))
NODE = 'qa-dg-node'
H = 'a' * 64


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn):
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=dict(os.environ, DATABASE_URL=dsn),
                          capture_output=True, text=True, timeout=180)


@pytest.fixture()
def scratch():
    name = f'mesflow_qa_dg_{uuid.uuid4().hex[:10]}'
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    dsn = _dsn(name)
    try:
        r = _alembic('upgrade', '0064_local_standby', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        yield dsn
    finally:
        with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _snapshot(dsn):
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
        version = c.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
        present = {r['table_name'] for r in c.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE 'standby\\_%'")}
        counts = {t: c.execute(f'SELECT count(*) n FROM {t}').fetchone()['n'] for t in sorted(present)}
        audit = [dict(r) for r in c.execute('SELECT id, actor, action FROM standby_audit ORDER BY id')] \
            if 'standby_audit' in present else None
    return version, present, counts, audit


def _node(c):
    c.execute("INSERT INTO standby_nodes(node_id,name,token_sha256) VALUES(%s,'QA','" + H + "') ON CONFLICT DO NOTHING",
              (NODE,))


LEDGER = {
    'standby_audit': lambda c: c.execute(
        "INSERT INTO standby_audit(actor,action,node_id,detail) VALUES('qa-admin','DECISION_APPLY',%s,'{}')", (NODE,)),
    'standby_decisions': lambda c: c.execute(
        """INSERT INTO standby_decisions(id,kind,node_id,station_code,actor,actor_role,manifest_sha256,request_sha256,
                                         event_ids,result) VALUES(%s,'APPLY',%s,'QA-ST','qa-approver','admin',%s,%s,'[]','{}')""",
        (uuid.uuid4(), NODE, H, H)),
    'standby_import_events': lambda c: c.execute(
        """INSERT INTO standby_import_events(event_id,node_id,seq,payload_hash,row_hash,station_code,epoch,event_type,
                                             local_status,state,payload,received_at)
           VALUES(%s,%s,1,%s,%s,'QA-ST',1,'START','CONFIRMED_LOCAL','STAGED',%s,now())""",
        (uuid.uuid4(), NODE, H, H, json.dumps({'qa': True}))),
    'standby_activations': lambda c: c.execute(
        """INSERT INTO standby_activations(node_id,activation_id,station_code,activated_by,activator_role,activated_at,
                                           mode,ownership,epoch) VALUES(%s,1,'QA-ST','qa-sup','supervisor',now(),
                                           'CONFIRMED','VERIFIED',1)""", (NODE,)),
    'standby_handbacks': lambda c: c.execute(
        """INSERT INTO standby_handbacks(id,node_id,station_code,activation_id,epoch,max_seq,event_count,last_row_hash)
           VALUES(%s,%s,'QA-ST',1,1,1,1,%s)""", (uuid.uuid4(), NODE, H)),
}


NEEDS_NODE = {'standby_import_events', 'standby_activations', 'standby_handbacks'}


@pytest.mark.parametrize('table', sorted(LEDGER))
def test_i7_nonempty_ledger_downgrade_is_refused_and_preserves_everything(scratch, table):
    with psycopg.connect(scratch, autocommit=True) as c:
        if table in NEEDS_NODE:                      # FK; audit/decisions are tested with NO other row
            _node(c)
        LEDGER[table](c)
    before = _snapshot(scratch)
    assert before[0] == '0064_local_standby' and before[1] == STANDBY_TABLES and before[2][table] == 1
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=scratch)
    after = _snapshot(scratch)
    assert r.returncode != 0, f'downgrade DROPPED a non-empty standby ledger ({table}); now: {after}'
    assert after == before, f'refused downgrade still changed schema/rows: {before} -> {after}'


def test_i7_empty_standby_schema_downgrades_cleanly(scratch):
    v, present, counts, _ = _snapshot(scratch)
    assert present == STANDBY_TABLES and not any(counts.values())
    r = _alembic('downgrade', '0063_kiosk_device_details', dsn=scratch)
    assert r.returncode == 0, r.stderr[-2000:]
    v2, present2, _, _ = _snapshot(scratch)
    assert v2 == '0063_kiosk_device_details' and present2 == set()
    r = _alembic('upgrade', '0064_local_standby', dsn=scratch)       # and back again
    assert r.returncode == 0, r.stderr[-2000:]
    assert _snapshot(scratch)[1] == STANDBY_TABLES


def test_i7_row_committed_during_downgrade_is_not_dropped(scratch):
    """Writer A inserts an audit row and holds its transaction open; the downgrade starts;
    A commits. A correct guard locks before counting (or fails on the lock), so it refuses;
    check-then-DROP would count 0, wait on the DROP lock, then destroy A's row."""
    # No other row anywhere: the ONLY reason to refuse is the row committed during the downgrade.
    assert not any(_snapshot(scratch)[2].values())
    writer = psycopg.connect(scratch, autocommit=False)
    try:
        writer.execute("INSERT INTO standby_audit(actor,action) VALUES('qa-writer','RACE_ROW')")
        proc = subprocess.Popen(['alembic', 'downgrade', '0063_kiosk_device_details'], cwd=APP_DIR,
                                env=dict(os.environ, DATABASE_URL=scratch), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 30
        with psycopg.connect(scratch, autocommit=True, row_factory=dict_row) as mon:
            while time.time() < deadline and proc.poll() is None:
                waiting = mon.execute("""SELECT count(*) n FROM pg_stat_activity
                                          WHERE datname=current_database() AND wait_event_type='Lock'""").fetchone()['n']
                if waiting:
                    break
                time.sleep(0.2)
        writer.commit()
        out, err = proc.communicate(timeout=120)
    finally:
        writer.close()
    v, present, counts, audit = _snapshot(scratch)
    assert proc.returncode != 0, f'downgrade succeeded although a ledger row was committed meanwhile: {v} {present}'
    assert present == STANDBY_TABLES and audit and audit[-1]['action'] == 'RACE_ROW', (v, present, audit)


# --- explicit operator archive path (contract of 120a8a3: MESFLOW_STANDBY_DOWNGRADE=archive) -------

def _archive_supported():
    return 'MESFLOW_STANDBY_DOWNGRADE' in MIGRATION.read_text()


def test_i7_unknown_downgrade_mode_is_refused(scratch):
    if not _archive_supported():
        pytest.fail('NOT_IMPLEMENTED: no explicit operator downgrade mode in 0064')
    with psycopg.connect(scratch, autocommit=True) as c:
        LEDGER['standby_audit'](c)
    before = _snapshot(scratch)
    r = subprocess.run(['alembic', 'downgrade', '0063_kiosk_device_details'], cwd=APP_DIR, capture_output=True,
                       text=True, timeout=180, env=dict(os.environ, DATABASE_URL=scratch, MESFLOW_STANDBY_DOWNGRADE='drop'))
    assert r.returncode != 0 and _snapshot(scratch) == before


def test_i7_archive_mode_moves_every_row_and_allows_reupgrade(scratch):
    if not _archive_supported():
        pytest.fail('NOT_IMPLEMENTED: no explicit operator downgrade mode in 0064')
    with psycopg.connect(scratch, autocommit=True) as c:
        for t in ('standby_import_events', 'standby_audit', 'standby_decisions'):
            if t in NEEDS_NODE:
                _node(c)
            LEDGER[t](c)
    _, _, counts, audit = _snapshot(scratch)
    r = subprocess.run(['alembic', 'downgrade', '0063_kiosk_device_details'], cwd=APP_DIR, capture_output=True,
                       text=True, timeout=180, env=dict(os.environ, DATABASE_URL=scratch, MESFLOW_STANDBY_DOWNGRADE='archive'))
    assert r.returncode == 0, r.stderr[-2000:]
    v, present, _, _ = _snapshot(scratch)
    assert v == '0063_kiosk_device_details' and present == set()
    with psycopg.connect(scratch, autocommit=True, row_factory=dict_row) as c:
        schemas = [x['nspname'] for x in c.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'standby_archive_%'")]
        assert len(schemas) == 1, schemas
        sch = schemas[0]
        moved = {t: c.execute(f'SELECT count(*) n FROM {sch}.{t}').fetchone()['n'] for t in counts}
        assert moved == counts, (counts, moved)
        assert [dict(x) for x in c.execute(f'SELECT id, actor, action FROM {sch}.standby_audit ORDER BY id')] == audit
        with pytest.raises(psycopg.Error):                       # archived audit stays append-only
            c.execute(f'DELETE FROM {sch}.standby_audit')
    r = _alembic('upgrade', '0064_local_standby', dsn=scratch)
    assert r.returncode == 0, r.stderr[-2000:]
    _, present, counts2, _ = _snapshot(scratch)
    assert present == STANDBY_TABLES and not any(counts2.values())
