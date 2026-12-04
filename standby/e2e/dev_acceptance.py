#!/usr/bin/env python3
"""DEV ONLY acceptance smoke for an isolated Local Standby Main stack (QA #82 §13.1 + I5).

  dev_acceptance.py --prefix sbdev401 --on http://127.0.0.1:18401 --off http://127.0.0.1:18400 \
                    --sha <expected git sha> --version 71.0.0.401 --out <dir>

Read-only except for two synthetic logins it does NOT create (it only tries them). Checks:
- both APIs ready, the expected version and migration head 0064_local_standby;
- both containers run an image labelled with the expected git SHA, published on 127.0.0.1 only;
- strict auth: no test auto-login (the route refuses on both APIs), no legacy kiosk flags in the env;
- flag OFF API: every /api/standby/v1 route is 404;
- flag ON API: node routes 401 without a node token, admin routes refuse without a session.
Never prints secrets: only names of env keys, never their values.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import requests

ROUTES = [('GET', '/snapshot'), ('POST', '/import'), ('GET', '/reconcile'), ('GET', '/ledger'), ('POST', '/handback'),
          ('GET', '/handback/00000000-0000-0000-0000-000000000000'), ('POST', '/admin/nodes'),
          ('POST', '/admin/nodes/x/revoke'), ('POST', '/admin/grants'), ('POST', '/admin/grants/1/revoke'),
          ('POST', '/activator-pin'), ('GET', '/admin/quarantine'), ('GET', '/admin/incidents'),
          ('GET', '/admin/preview'), ('POST', '/admin/decisions'),
          ('POST', '/admin/events/00000000-0000-0000-0000-000000000000/resolve'), ('GET', '/admin/handbacks'),
          ('GET', '/admin/reconcile/x'), ('POST', '/admin/handbacks/00000000-0000-0000-0000-000000000000/approve'),
          ('POST', '/admin/handbacks/00000000-0000-0000-0000-000000000000/reject'), ('GET', '/admin/audit'),
          ('GET', '/admin/console'), ('GET', '/admin/console/console.js')]
NODE_ROUTES = {'/snapshot', '/import', '/reconcile', '/ledger', '/handback'}
FORBIDDEN_ENV = ('MESFLOW_TEST_AUTO_LOGIN', 'MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK', 'MESFLOW_ENABLE_FORCE_DELETE_PO')
RESULTS: list[dict] = []


def log(name, ok, **detail):
    RESULTS.append({'name': name, 'ok': bool(ok), **detail})
    print(('PASS ' if ok else 'FAIL ') + name, json.dumps(detail, ensure_ascii=False, default=str)[:300], flush=True)


def inspect(name):
    out = subprocess.run(['docker', 'inspect', name], capture_output=True, text=True, check=True).stdout
    return json.loads(out)[0]


def main():
    ap = argparse.ArgumentParser()
    for k in ('prefix', 'on', 'off', 'sha', 'version', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    for label, base, cname in (('on', a.on, f'{a.prefix}-api'), ('off', a.off, f'{a.prefix}-strict')):
        ready = requests.get(base + '/api/system/ready', timeout=10).json()
        ver = requests.get(base + '/api/system/version', timeout=10).json().get('version')
        log(f'{label}.ready_version_migration', ready.get('status') == 'ready' and ver == a.version
            and ready.get('migration_head') == '0064_local_standby', status=ready.get('status'), version=ver,
            migration_head=ready.get('migration_head'))
        info = inspect(cname)
        image_sha = (info['Config'].get('Labels') or {}).get('org.opencontainers.image.revision', '')
        log(f'{label}.image_is_exact_sha', image_sha == a.sha, image=info['Config']['Image'], revision=image_sha,
            image_id=info['Image'])
        binds = [b['HostIp'] for v in (info['HostConfig'].get('PortBindings') or {}).values() for b in v]
        log(f'{label}.published_on_loopback_only', binds == ['127.0.0.1'], host_ips=binds)
        env_keys = {e.split('=', 1)[0]: e.split('=', 1)[1] for e in info['Config']['Env']}
        bad = [k for k in FORBIDDEN_ENV if env_keys.get(k, '') not in ('', '0')]
        bad += [k for k in ('MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND',) if env_keys.get(k, '0') not in ('0', '')]
        log(f'{label}.strict_auth_env', not bad, permissive_keys=bad)
        r = requests.post(base + '/api/auth/test-auto-login', json={}, timeout=10)
        log(f'{label}.no_test_auto_login', r.status_code in (403, 404), http=r.status_code)
    off = []
    for method, path in ROUTES:
        r = requests.request(method, a.off + '/api/standby/v1' + path, json={}, timeout=10)
        off.append((path, r.status_code))
    log('off.every_standby_route_404', all(c == 404 for _, c in off) and len(off) == len(ROUTES),
        routes=len(off), not_404=[p for p, c in off if c != 404])
    on = []
    for method, path in ROUTES:
        r = requests.request(method, a.on + '/api/standby/v1' + path, json={}, timeout=10,
                             headers={'Content-Type': 'application/json', 'Origin': a.on})
        on.append((path, r.status_code))
    is_node = lambda p: p in NODE_ROUTES or p.startswith('/handback/')
    node_ok = all(c == 401 for p, c in on if is_node(p))
    admin_ok = all(c in (401, 403) for p, c in on if not is_node(p))
    log('on.node_routes_need_node_token', node_ok, codes={p: c for p, c in on if is_node(p)})
    log('on.admin_routes_need_a_session', admin_ok, codes={p: c for p, c in on if not is_node(p)})
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / 'acceptance.json').write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    fails = [r['name'] for r in RESULTS if not r['ok']]
    print(f'SUMMARY {len(RESULTS) - len(fails)}/{len(RESULTS)} passed; fails={fails}')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
