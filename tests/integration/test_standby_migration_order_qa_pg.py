"""Independent QA (read-only review of PR #73 -> PR #83 order): 0063 -> 0064 upgrade,
downgrade and re-upgrade on a scratch database. Synthetic rows only.

0064_local_standby has down_revision 0063_kiosk_device_details (PR #73), so #83 is
stacked on #73. This checks that 0064 is purely additive on top of 0063: existing
kiosk rows and #73's device-detail columns survive, and downgrade to 0063 removes
only the standby_* tables. Skips when the tree has no 0064 migration.
"""
import os
import re
import subprocess
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / 'app' / 'migrations' / 'versions' / '0064_local_standby.py').is_file():
    pytest.skip('PENDING_INTEGRATION: no 0064_local_standby migration in this tree', allow_module_level=True)

pytestmark = pytest.mark.postgres
APP_DIR = str(ROOT / 'app')
BASE_DSN = os.environ.get('DATABASE_URL', 'postgresql://mesflow_test:mesflow_test_password@postgres-test:5432/mesflow_test')
MIGRATION = ROOT / 'app' / 'migrations' / 'versions' / '0064_local_standby.py'
# Whatever 0064 creates (5 tables at 446b2c9, 8 at 49b7232): all must be new and named standby_*.
STANDBY_TABLES = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)', MIGRATION.read_text()))


def _dsn(name):
    return BASE_DSN.rpartition('/')[0] + '/' + name


def _alembic(*args, dsn):
    return subprocess.run(['alembic', *args], cwd=APP_DIR, env=dict(os.environ, DATABASE_URL=dsn),
                          capture_output=True, text=True)


def _state(dsn):
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
        version = c.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
        tables = {r['table_name'] for r in c.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'").fetchall()}
        cols = {r['column_name'] for r in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='kiosk_identities'").fetchall()}
        row = c.execute("SELECT wifi_ssid, boot_count FROM kiosk_identities WHERE device_uuid='QA-MIG-1'").fetchone()
    return version, tables, cols, row


def test_0063_to_0064_is_additive_and_round_trips():
    name = f'mesflow_qa_mig_{uuid.uuid4().hex[:10]}'
    with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    dsn = _dsn(name)
    try:
        r = _alembic('upgrade', '0063_kiosk_device_details', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute("""INSERT INTO kiosk_identities(device_uuid,device_name,status,token_hash,firmware_version,wifi_ssid,boot_count)
                         VALUES('QA-MIG-1','QA synthetic','ACTIVE','qa','4.0.0','QA-DEV-NET',7)""")
        v0, t0, c0, row0 = _state(dsn)
        assert v0 == '0063_kiosk_device_details' and not (STANDBY_TABLES & t0)
        assert STANDBY_TABLES and all(t.startswith('standby_') for t in STANDBY_TABLES), STANDBY_TABLES

        r = _alembic('upgrade', '0064_local_standby', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        v1, t1, c1, row1 = _state(dsn)
        assert v1 == '0064_local_standby'
        assert t1 - t0 == STANDBY_TABLES, f'0064 must add exactly the standby tables: {sorted(t1 - t0)}'
        assert c1 == c0 and row1 == row0, '0064 changed kiosk_identities (#73 columns/rows)'

        r = _alembic('downgrade', '0063_kiosk_device_details', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        assert _state(dsn) == (v0, t0, c0, row0), 'downgrade to 0063 is not an exact inverse'

        r = _alembic('upgrade', '0064_local_standby', dsn=dsn)
        assert r.returncode == 0, r.stderr[-2000:]
        assert _state(dsn)[:2] == (v1, t1)
        r = _alembic('heads', dsn=dsn)
        assert r.returncode == 0 and r.stdout.count('(head)') == 1, f'multiple alembic heads: {r.stdout}'
    finally:
        with psycopg.connect(_dsn('postgres'), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
