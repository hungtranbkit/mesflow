"""Independent QA regression for PR #83 findings F5-bool / I9 / I8 / I5 (no PostgreSQL, no Docker).

* F5-bool: a security boolean in the node config with an unknown value ("on", "", "maybe")
  must fail closed: `config.load` raises, or the value stays at its safe default. On 5a092f2
  `MESFLOW_STANDBY_REQUIRE_SECOND_PATH=on` silently turns the second-path check OFF.
* I9: the CI gate must run the node package's own tests (standby/tests) and leave the full
  suite enough time (run 47249497424 was cancelled at timeout-minutes: 40).
* I8: installer rollback must target the release that was live before (recorded), not the
  2nd-newest directory by mtime, and must refuse a journal newer than the target code.
* I5: the DEV stack must not hand out admin sessions (test auto-login) on any API and must
  publish ports on loopback only. Exercised by RUNNING dev-main-stack.sh against a fake
  `docker`/`curl` on PATH (nothing is started; arguments are recorded).
NOT xfail. Skips only when the tree has no standby implementation.
"""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDBY = ROOT / 'standby'
if not (STANDBY / 'mesflow_standby' / 'config.py').is_file():
    pytest.skip('PENDING_INTEGRATION: no standby implementation in this tree', allow_module_level=True)
sys.path.insert(0, str(STANDBY))
from mesflow_standby import config as node_config  # noqa: E402

SAFE_BOOLS = {'require_second_path': True, 'tls_verify': True}


# --- F5: strict booleans ------------------------------------------------------------------------

def _load(tmp_path, monkeypatch, env=None, raw=None):
    import json
    p = tmp_path / 'config.json'
    p.write_text(json.dumps(raw or {}))
    for k in list(os.environ):
        if k.startswith('MESFLOW_STANDBY_'):
            monkeypatch.delenv(k, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    return node_config.load(p)


@pytest.mark.parametrize('value', ['on', 'ON', 'maybe', '', '2', 'enable', 'tru'])
@pytest.mark.parametrize('key', sorted(k for k in SAFE_BOOLS if hasattr(node_config.Config, k)))
def test_f5_unknown_boolean_env_fails_closed(tmp_path, monkeypatch, key, value):
    env = {'MESFLOW_STANDBY_' + key.upper(): value}
    try:
        cfg = _load(tmp_path, monkeypatch, env=env)
    except ValueError:
        return                                            # refused: fails closed
    assert getattr(cfg, key) is SAFE_BOOLS[key], f'{key}={value!r} silently became {getattr(cfg, key)!r}'


@pytest.mark.parametrize('value', ['on', 'yes please', 2, None, [], 'off '])
@pytest.mark.parametrize('key', sorted(k for k in SAFE_BOOLS if hasattr(node_config.Config, k)))
def test_f5_unknown_boolean_in_json_fails_closed(tmp_path, monkeypatch, key, value):
    try:
        cfg = _load(tmp_path, monkeypatch, raw={key: value})
    except (ValueError, TypeError):
        return
    assert getattr(cfg, key) is SAFE_BOOLS[key], f'json {key}={value!r} silently became {getattr(cfg, key)!r}'


@pytest.mark.parametrize('value,expected', [('1', True), ('true', True), ('0', False), ('false', False)])
def test_f5_explicit_boolean_values_still_work(tmp_path, monkeypatch, value, expected):
    cfg = _load(tmp_path, monkeypatch, env={'MESFLOW_STANDBY_REQUIRE_SECOND_PATH': value})
    assert cfg.require_second_path is expected


# --- I9: node tests in the CI gate, enough time -------------------------------------------------

def _gate_scripts():
    return '\n'.join(p.read_text() for p in (ROOT / 'scripts' / 'test').glob('*.sh'))


def test_i9_ci_gate_runs_node_package_tests():
    assert (STANDBY / 'tests').is_dir()
    assert re.search(r'standby/tests\b', _gate_scripts()), \
        'scripts/test/*.sh never runs standby/tests (node journal/durability/sync tests are outside the gate)'


def test_i9_ci_job_timeout_fits_full_suite():
    wf_path = ROOT / '.github' / 'workflows' / 'postgres-docker-tests.yml'
    if not wf_path.is_file():
        # Dockerfile.test does not COPY .github: this test runs from a checkout (local / runner), where
        # it is required; inside the tests image it cannot see the workflow at all.
        pytest.skip('EXPLAINED: .github is not copied into the tests image; checked from a real checkout')
    wf = wf_path.read_text()
    mins = [int(m) for m in re.findall(r'timeout-minutes:\s*(\d+)', wf)]
    assert mins, 'no timeout-minutes in postgres-docker-tests.yml'
    # observed: Python/PG ~33-40 min + Playwright ~17.5 min on a slow hosted runner (run 47249497424)
    assert max(mins) >= 60, f'timeout-minutes {mins} < 60: full suite was cancelled at 40 (run 47249497424)'


# --- I8: installer rollback ---------------------------------------------------------------------

def _rollback_branch():
    src = (STANDBY / 'packaging' / 'install-dev.sh').read_text()
    m = re.search(r'--rollback\s*\]\s*;\s*then(.*?)\nfi\n', src, re.S)
    assert m, 'install-dev.sh has no --rollback branch'
    return src, m.group(1)


def test_i8_rollback_target_is_recorded_not_mtime_guess():
    src, body = _rollback_branch()
    assert not re.search(r'ls\s+-\S*t', body), 'rollback picks the target by directory mtime (ls -t): ' \
        'running it twice rolls FORWARD; record the previous live release instead'


def test_i8_rollback_checks_journal_schema_compatibility():
    src, body = _rollback_branch()
    assert re.search(r'schema', body, re.I), \
        'rollback does not compare the journal schema_version with the target release (older code on newer journal)'


# --- I5: DEV stack, no auto-login, loopback only -----------------------------------------------

def _shim(dir_: Path, name: str, body: str):
    p = dir_ / name
    p.write_text('#!/usr/bin/env bash\n' + body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


def _run_dev_stack(tmp_path):
    bin_ = tmp_path / 'bin'
    bin_.mkdir()
    log = tmp_path / 'docker.log'
    _shim(bin_, 'docker', f'''printf '%s\\0' "$@" >> {log}; printf '\\n' >> {log}
case "$1" in inspect) echo 192.0.2.10;; esac
exit 0
''')
    _shim(bin_, 'curl', 'echo \'{"status":"ready","version":"qa","migration_head":"qa"}\'\n')
    script = STANDBY / 'packaging' / 'dev-main-stack.sh'
    env = {'PATH': f'{bin_}:{Path(sys.executable).parent}:/usr/local/bin:/usr/bin:/bin', 'HOME': str(tmp_path), 'STANDBY_DEV_STATE': str(tmp_path / 'state'),
           'PORT_ON': '18401', 'PORT_OFF': '18400'}
    r = subprocess.run(['bash', str(script), 'up', 'qadev', 'qa-image:test'], env=env, capture_output=True,
                       text=True, timeout=120)
    text = log.read_text() if log.exists() else ''
    runs = [line.split('\0') for line in text.splitlines() if line.startswith('run\0')]
    return r, runs


def test_i5_dev_stack_has_no_auto_login_and_loopback_ports(tmp_path):
    r, runs = _run_dev_stack(tmp_path)
    assert r.returncode == 0, r.stderr[-1500:]
    apps = [a for a in runs if 'qa-image:test' in a]
    assert len(apps) >= 2, f'expected flag-ON and flag-OFF API containers: {apps}'
    for args in apps:
        envs = [args[i + 1] for i, a in enumerate(args[:-1]) if a == '-e']
        assert 'MESFLOW_TEST_AUTO_LOGIN=1' not in envs, \
            'DEV API grants admin via /api/auth/test-auto-login: four-eyes on DEV needs two real accounts'
        assert not any(e.startswith(('MESFLOW_LOCAL_AUTO_LOGIN=1', 'MESFLOW_INTERNAL_QA_AUTO_LOGIN=1')) for e in envs)
        assert 'MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1' not in envs, 'default DEV stack serves tokenless legacy kiosk routes'
        pubs = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-p', '--publish')]
        assert all(p.startswith(('127.0.0.1:', '[::1]:')) for p in pubs), f'non-loopback publish: {pubs}'


# --- DEV smoke tool safety (tests/standby_qa/dev_smoke.py) --------------------------------------

def _dev_smoke():
    import importlib.util
    spec = importlib.util.spec_from_file_location('qa_dev_smoke', ROOT / 'tests' / 'standby_qa' / 'dev_smoke.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize('url', ['http://8.8.8.8:8080', 'https://dev.mesflow.net', 'http://example.com',
                                 'ftp://127.0.0.1', 'http://mesflow.net.127.0.0.1.nip.io'])
def test_dev_smoke_refuses_non_private_targets(url):
    dev_smoke = _dev_smoke()
    with pytest.raises(SystemExit):
        dev_smoke._guard(url)


@pytest.mark.parametrize('url', ['http://127.0.0.1:18401', 'http://localhost:18400', 'http://10.0.0.5:8080'])
def test_dev_smoke_accepts_loopback_and_private(url):
    dev_smoke = _dev_smoke()
    assert dev_smoke._guard(url) == url
