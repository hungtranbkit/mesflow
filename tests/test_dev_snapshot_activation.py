"""mesflow#64: the DEV app may be pointed at a new snapshot only through the
activation gate, and the repo must not carry an ad-hoc sanitizer again.

The activation script runs against a fake ``docker`` on PATH, so no database or
container is touched.
"""
import ast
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


@pytest.mark.parametrize('url_fmt', [
    'postgresql://m:pw@postgres:5432/{db}',
    '"postgresql://m:pw@postgres:5432/{db}"',
    "'postgresql://m:pw@postgres:5432/{db}?sslmode=disable'",
    'postgresql://m:pw@postgres/{db}?sslrootcert=/certs/ca.pem',
    'postgres://m:pw@postgres/{db}  # trailing comment',
])
def test_rewrites_only_the_database_segment(env, url_fmt):
    def compose(db):
        return (f"services:\n  app:\n    environment:\n"
                f"      DATABASE_URL: {url_fmt.format(db=db)}\n"
                f"      WORKSHOP_DATABASE_URL: {url_fmt.format(db=db)}\n")
    env['compose'].write_text(compose(OLD_DB))
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert env['compose'].read_text() == compose(NEW_DB)
    backup = list(env['tmp'].glob('compose.dev.yml.bak-*'))[0]
    assert backup.read_text() == compose(OLD_DB) and (backup.stat().st_mode & 0o077) == 0


@pytest.mark.parametrize('body, why', [
    (f"    environment:\n      - DATABASE_URL=postgresql://m@p/{OLD_DB}\n"
     f"      - WORKSHOP_DATABASE_URL=postgresql://m@p/{OLD_DB}\n", 'list-form'),
    (f"    environment:\n      DATABASE_URL: postgresql://m@p/{OLD_DB}\n", 'exactly one DATABASE_URL and one'),
    (f"    environment:\n      DATABASE_URL: postgresql://m@p/{OLD_DB}\n"
     f"      DATABASE_URL: postgresql://m@p/{OLD_DB}\n", 'exactly one DATABASE_URL and one'),
    (f"    environment:\n      DATABASE_URL: postgresql://m@p/{OLD_DB}\n"
     f"      WORKSHOP_DATABASE_URL: postgresql://m@p/mesflow_other\n", 'must name the same database'),
])
def test_unsupported_compose_shapes_are_refused_with_a_reason(env, body, why):
    text = 'services:\n  app:\n' + body
    env['compose'].write_text(text)
    r = run(env)
    assert r.returncode == 3 and why in r.stderr, (r.returncode, r.stdout, r.stderr)
    assert env['compose'].read_text() == text and not env['log'].exists()


def test_runbook_activates_through_the_gated_script():
    # No skip: Dockerfile.test copies docs/, so CI must see the runbook.
    doc = (ROOT / 'docs' / 'dev-snapshot-refresh.md').read_text(encoding='utf-8')
    assert 'activate-dev-snapshot.sh' in doc
    assert 'Do not edit `DATABASE_URL` by hand' in doc


# Committed sources must not carry another sanitizer that bypasses the codified
# one. The 2026-12-01 heredoc wrote bare DEV-WORKER-n and renamed admin.
ADHOC = [
    (re.compile(r"'DEV-WORKER-", re.I), 'bare DEV-WORKER badge literal'),
    (re.compile(r"username\s*=\s*'dev-admin'", re.I), 'dev-admin rename'),
    (re.compile(r"UPDATE\s+employees\s+SET\s+(?:[^;]*,\s*)?employee_no\s*=\s*'DEV-", re.I), 'synthetic employee rewrite'),
]
# (file, pattern-why) pairs that are expected; any other pattern in them still fails.
ALLOWED = {('scripts/dev-snapshot/sanitize-dev-snapshot.sql', 'synthetic employee rewrite')}
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', 'runtime', 'data', 'logs',
             'test-results', 'playwright-report', '.worktrees', '.hypothesis', 'tests'}
CODE_SUFFIXES = ('.sql', '.psql', '.sh', '.bash', '.py', '.yml', '.yaml', '.ps1', '.txt', '.env.example')
FENCE_OPEN = re.compile(r'^ {0,3}(`{3,}|~{3,})')


def _markdown_code(text):
    """Text of every code block: ``` and ~~~ fences (closed by the same marker,
    at least as long, or by end of file) and 4-space/tab indented blocks."""
    out, fence = [], None
    for line in text.splitlines():
        if fence:
            stripped = line.strip()
            if stripped and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = None
            else:
                out.append(line)
            continue
        m = FENCE_OPEN.match(line)
        if m:
            fence = m.group(1)
        elif line.startswith(('    ', '\t')):
            out.append(line.strip())
    return '\n'.join(out)


def _strip_docstrings(text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    lines = text.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, 'value', None), ast.Constant) \
                    and isinstance(first.value.value, str):
                for i in range(first.lineno - 1, first.end_lineno):
                    lines[i] = ''
    return '\n'.join(lines)


def _code(text):
    # Comments may describe the old defect; only executable lines count.
    return '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith(('--', '#')))


def _scannable(path, name):
    """Executable text of a file, or None. Markdown contributes fenced blocks only:
    a pasted heredoc in a runbook is the likeliest way the defect comes back."""
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return None
    if name.endswith('.md'):
        return _code(_markdown_code(text))
    if name.endswith('.py'):
        return _code(_strip_docstrings(text))
    if name.endswith(CODE_SUFFIXES) or (name.startswith(('scripts/', 'bin/')) and '.' not in Path(name).name):
        return _code(text)
    return None


def _sources():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            yield Path(dirpath, f)


def test_no_adhoc_snapshot_sanitizer_is_committed():
    offenders, scanned = [], 0
    for path in _sources():
        name = path.relative_to(ROOT).as_posix()
        text = _scannable(path, name)
        if text is None:
            continue
        scanned += 1
        offenders += [f'{name}: {why}' for rx, why in ADHOC if rx.search(text) and (name, why) not in ALLOWED]
    assert scanned > 50 and offenders == []


@pytest.mark.parametrize('snippet', [
    "UPDATE employees SET employee_no='DEV-'||lpad(id::text,5,'0'), team='DEV QA', qr='DEV-WORKER-'||id;",
    "UPDATE employees SET qr=concat('DEV-WORKER-', id);",
    "UPDATE employees SET qr=format('DEV-WORKER-%s', id);",
    "UPDATE users SET username='dev-admin' WHERE id=1;",
])
def test_adhoc_patterns_catch_the_2026_12_01_heredoc_and_variants(snippet):
    assert any(rx.search(snippet) for rx, _ in ADHOC)


def test_scan_reads_markdown_fences_and_executable_python_but_not_prose(tmp_path):
    md = tmp_path / 'x.md'
    md.write_text("The old value was `qr='DEV-WORKER-'||id`.\n\n```bash\npsql <<SQL\n"
                  "UPDATE employees SET qr='DEV-WORKER-'||id;\nSQL\n```\n")
    assert ADHOC[0][0].search(_scannable(md, 'docs/x.md'))
    prose = tmp_path / 'y.md'
    prose.write_text("The old value was `qr='DEV-WORKER-'||id`.\n")
    assert not ADHOC[0][0].search(_scannable(prose, 'docs/y.md'))
    py = tmp_path / 'z.py'
    py.write_text('"""Defect: qr=\'DEV-WORKER-\'||id."""\nSQL = "UPDATE employees SET qr=\'DEV-WORKER-\'||id"\n')
    assert ADHOC[0][0].search(_scannable(py, 'app/z.py'))
    py.write_text('"""Defect: qr=\'DEV-WORKER-\'||id."""\nX = 1\n')
    assert not ADHOC[0][0].search(_scannable(py, 'app/z.py'))


@pytest.mark.parametrize('block', [
    "```bash\nUPDATE employees SET qr='DEV-WORKER-'||id;\n```\n",
    "~~~sql\nUPDATE employees SET qr='DEV-WORKER-'||id;\n~~~\n",
    "````\n```\nUPDATE employees SET qr='DEV-WORKER-'||id;\n````\n",
    "Run:\n\n    UPDATE employees SET qr='DEV-WORKER-'||id;\n",
    "Run:\n\n\tUPDATE users SET username='dev-admin';\n",
    "  ```\nUPDATE employees SET qr='DEV-WORKER-'||id;\n",  # unclosed fence runs to EOF
    "1. step\n   ~~~\n   UPDATE employees SET qr='DEV-WORKER-'||id;\n   ~~~\n",
])
def test_markdown_code_blocks_of_every_form_are_scanned(tmp_path, block):
    md = tmp_path / 'r.md'
    md.write_text('# Runbook\n\n' + block)
    text = _scannable(md, 'docs/r.md')
    assert any(rx.search(text) for rx, _ in ADHOC), text


def test_markdown_prose_and_inline_code_stay_unscanned(tmp_path):
    md = tmp_path / 'p.md'
    md.write_text("The bad value was `qr='DEV-WORKER-'||id` and admin became `username='dev-admin'`.\n"
                  "~~ strikethrough ~~ and a `` `code` `` span.\n")
    assert _scannable(md, 'docs/p.md').strip() == ''


def test_ci_image_carries_the_markdown_the_scan_reads():
    # Without these COPY lines the Markdown scan and runbook test pass vacuously in CI.
    dockerfile = (ROOT / 'Dockerfile.test').read_text(encoding='utf-8')
    assert re.search(r'^COPY docs \./docs$', dockerfile, re.M)
    assert re.search(r'^COPY \*\.md \./$', dockerfile, re.M)
    scanned = {p.relative_to(ROOT).as_posix() for p in _sources()
               if p.suffix == '.md' and _scannable(p, p.relative_to(ROOT).as_posix()) is not None}
    assert {'docs/dev-snapshot-refresh.md', 'PROJECT_CONTEXT.md'} <= scanned
