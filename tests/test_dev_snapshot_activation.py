"""mesflow#64: the DEV app may be pointed at a new snapshot only through the
activation gate, and the repo must not carry an ad-hoc sanitizer again.

The activation script runs against a fake ``docker`` on PATH, so no database or
container is touched.
"""
import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
ACTIVATE = ROOT / 'scripts' / 'dev-snapshot' / 'activate-dev-snapshot.sh'
NEW_DB = 'mesflow_snapshot_dev_20261215'
OLD_DB = 'mesflow_snapshot_dev_20261201'

COMPOSE = f"""services:
  app:
    environment:
      MESFLOW_ENV: production
      DATABASE_URL: postgresql://mesflow:devlocal@postgres:5432/{OLD_DB}
      WORKSHOP_DATABASE_URL: postgresql://mesflow:devlocal@postgres:5432/{OLD_DB}
      NOTE: keep {OLD_DB} mentioned here untouched
"""

FAKE_DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *verify-dev-snapshot*)
    echo "DEV_SNAPSHOT_PREFLIGHT=$FAKE_RESULT"
    [[ "$FAKE_RESULT" == PASS ]] && exit 0 || exit 2 ;;
esac
exit 0
"""


@pytest.fixture()
def env(tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    docker = bin_dir / 'docker'
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    compose = tmp_path / 'compose.dev.yml'
    compose.write_text(COMPOSE)
    e = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}', FAKE_LOG=str(tmp_path / 'docker.log'),
             PGPASSWORD='x', MESFLOW_INSTANCE_SECRET='dev-secret', SOURCE_INSTANCE_ID='src-uuid',
             FAKE_RESULT='PASS')
    return dict(env=e, compose=compose, log=tmp_path / 'docker.log', tmp=tmp_path)


def run(ctx, db=NEW_DB, **overrides):
    e = dict(ctx['env'], **overrides)
    e = {k: v for k, v in e.items() if v is not None}
    return subprocess.run(['bash', str(ACTIVATE), 'mesflow-dev-postgres', db, 'mesflow', 'img:test',
                           str(ctx['compose'])], env=e, capture_output=True, text=True, timeout=60)


def test_pass_switches_only_the_two_database_urls_and_never_restarts(env):
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert 'ACTIVATION=READY' in r.stdout
    text = env['compose'].read_text()
    assert text == COMPOSE.replace(f'5432/{OLD_DB}', f'5432/{NEW_DB}')
    assert f'keep {OLD_DB} mentioned' in text
    assert list(env['tmp'].glob('compose.dev.yml.bak-*'))[0].read_text() == COMPOSE
    calls = env['log'].read_text()
    assert 'verify-dev-snapshot --activation --source-instance-id=src-uuid' in calls
    assert 'compose' not in calls and ' up ' not in calls  # restart is left to the operator


def test_failed_gate_leaves_compose_untouched(env):
    r = run(env, FAKE_RESULT='FAIL')
    assert r.returncode == 2
    assert 'ACTIVATION=BLOCKED' in r.stderr
    assert env['compose'].read_text() == COMPOSE
    assert not list(env['tmp'].glob('compose.dev.yml.bak-*'))


@pytest.mark.parametrize('overrides, db, why', [
    ({'SOURCE_INSTANCE_ID': None}, NEW_DB, 'SOURCE_INSTANCE_ID'),
    ({'SOURCE_INSTANCE_ID': ''}, NEW_DB, 'SOURCE_INSTANCE_ID'),
    ({'MESFLOW_INSTANCE_SECRET': None}, NEW_DB, 'MESFLOW_INSTANCE_SECRET'),
    ({}, OLD_DB, 'already the active database'),
    ({}, 'mesflow', 'not a DEV snapshot database name'),
    ({}, 'mesflow_prod', 'not a DEV snapshot database name'),
])
def test_refusals_happen_before_any_gate_or_edit(env, overrides, db, why):
    r = run(env, db=db, **overrides)
    assert r.returncode == 3 and why in r.stderr, (r.stdout, r.stderr)
    assert env['compose'].read_text() == COMPOSE
    assert not env['log'].exists()


def test_runbook_activates_through_the_gated_script():
    doc = (ROOT / 'docs' / 'dev-snapshot-refresh.md').read_text(encoding='utf-8')
    assert 'activate-dev-snapshot.sh' in doc
    assert 'Do not edit `DATABASE_URL` by hand' in doc


# Committed sources must not carry another sanitizer that bypasses the codified
# one. The 2026-12-01 heredoc wrote bare DEV-WORKER-n and renamed admin.
ADHOC = [
    (re.compile(r"'DEV-WORKER-'\s*\|\|", re.I), 'bare DEV-WORKER badge'),
    (re.compile(r"username\s*=\s*'dev-admin'", re.I), 'dev-admin rename'),
    (re.compile(r"UPDATE\s+employees\s+SET\s+(?:[^;]*,\s*)?employee_no\s*=\s*'DEV-", re.I), 'synthetic employee rewrite'),
]
ALLOWED = {'scripts/dev-snapshot/sanitize-dev-snapshot.sql',
           'app/mesflow/services/snapshot_qr_guard.py'}  # its docstring describes the defect


SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', 'runtime', 'data', 'logs',
             'test-results', 'playwright-report', '.worktrees', 'tests', 'docs', 'reports'}


def _sources():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            if f.endswith(('.sql', '.sh', '.py', '.yml', '.yaml', '.ps1')):
                yield Path(dirpath, f)


def _code(text):
    # Comments may describe the old defect; only executable lines count.
    return '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith(('--', '#')))


def test_no_adhoc_snapshot_sanitizer_is_committed():
    offenders, scanned = [], 0
    for path in _sources():
        name = path.relative_to(ROOT).as_posix()
        if name in ALLOWED:
            continue
        try:
            text = _code(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        offenders += [f'{name}: {why}' for rx, why in ADHOC if rx.search(text)]
    assert scanned > 50 and offenders == []


def test_adhoc_patterns_catch_the_2026_12_01_heredoc():
    heredoc = ("UPDATE employees SET employee_no='DEV-'||lpad(id::text,5,'0'), name='DEV Worker', "
               "team='DEV QA', qr='DEV-WORKER-'||id;\nUPDATE users SET username='dev-admin' WHERE id=1;")
    assert {why for rx, why in ADHOC if rx.search(heredoc)} == {w for _, w in ADHOC}
    codified = _code((ROOT / 'scripts' / 'dev-snapshot' / 'sanitize-dev-snapshot.sql').read_text(encoding='utf-8'))
    assert not ADHOC[0][0].search(codified) and not ADHOC[1][0].search(codified)
