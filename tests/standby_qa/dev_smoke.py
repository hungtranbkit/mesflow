"""Read-only DEV smoke for Local Standby (PR #83), for the owner of an ISOLATED DEV stack to run
locally and paste the JSON output as evidence (the QA lane cannot reach another host's loopback).

    python3 -I tests/standby_qa/dev_smoke.py --on http://127.0.0.1:18401 --off http://127.0.0.1:18400 \
        --expect-version 71.0.0.401 --expect-head 0064_local_standby
    # optional two-identity check: passwords are read from the environment and never printed
    QA_SMOKE_USER_A=admin QA_SMOKE_PASS_A=... QA_SMOKE_USER_B=approver2 QA_SMOKE_PASS_B=... python3 -I ... --identities

Safety: refuses any URL that is not loopback / RFC1918 / link-local and anything under
mesflow.net. Only GETs plus POST /api/auth/test-auto-login (must be refused) and, with
--identities, POST /api/auth/login for the two given accounts. No business writes. Stdlib only.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import ipaddress
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def _guard(url: str) -> str:
    u = urllib.parse.urlparse(url)
    host = (u.hostname or '').lower()
    if u.scheme not in ('http', 'https') or not host or 'mesflow.net' in host:
        raise SystemExit(f'REFUSED_URL: {url}')
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host != 'localhost':
            raise SystemExit(f'REFUSED_URL (hostname, use an IP): {url}')
        return url.rstrip('/')
    if not (ip.is_loopback or ip.is_private or ip.is_link_local):
        raise SystemExit(f'REFUSED_URL (not loopback/private): {url}')
    return url.rstrip('/')


def _call(opener, method, url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={'Content-Type': 'application/json',
                                                                        **(headers or {})})
    try:
        with opener.open(req, timeout=10) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    except (urllib.error.URLError, OSError) as e:
        return 0, {'error': type(getattr(e, 'reason', e)).__name__}
    try:
        return status, json.loads(raw or b'{}')
    except ValueError:
        return status, {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--on', required=True)
    ap.add_argument('--off', required=True)
    ap.add_argument('--expect-version', default='')
    ap.add_argument('--expect-head', default='0064_local_standby')
    ap.add_argument('--identities', action='store_true')
    a = ap.parse_args(argv)
    on, off = _guard(a.on), _guard(a.off)
    anon = urllib.request.build_opener()
    checks = []

    def check(name, ok, detail):
        checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

    for label, base in (('on', on), ('off', off)):
        s, b = _call(anon, 'GET', f'{base}/api/system/ready')
        check(f'{label}.ready', s == 200 and b.get('status') == 'ready', {'http': s, 'status': b.get('status')})
        if a.expect_version:
            check(f'{label}.version', b.get('version') == a.expect_version, b.get('version'))
        check(f'{label}.migration_head', b.get('migration_head') == a.expect_head, b.get('migration_head'))
    for path in ('/api/standby/v1/snapshot', '/api/standby/v1/admin/console'):
        s, _ = _call(anon, 'GET', off + path)
        check(f'off.flag_off{path}', s == 404, s)
    s, _ = _call(anon, 'GET', on + '/api/standby/v1/snapshot')
    check('on.snapshot_needs_node_token', s == 401, s)
    s, _ = _call(anon, 'GET', on + '/api/standby/v1/admin/preview?node_id=x&station_code=x&action=apply')
    check('on.admin_preview_needs_login', s in (401, 403), s)
    for label, base in (('on', on), ('off', off)):
        s, b = _call(anon, 'POST', f'{base}/api/auth/test-auto-login', {})
        check(f'{label}.test_auto_login_refused', s == 403, {'http': s, 'error': b.get('error')})

    if a.identities:
        seen = []
        for k in ('A', 'B'):
            user, pw = os.environ.get(f'QA_SMOKE_USER_{k}', ''), os.environ.get(f'QA_SMOKE_PASS_{k}', '')
            jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            s, _ = _call(jar, 'POST', f'{on}/api/auth/login', {'username': user, 'password': pw})
            s2, me = _call(jar, 'GET', f'{on}/api/auth/me')
            u = (me.get('user') or {})
            seen.append((u.get('username'), u.get('role')))
            check(f'identity_{k}.login', s == 200 and s2 == 200 and u.get('username') == user.lower(),
                  {'http': [s, s2], 'username': u.get('username'), 'role': u.get('role')})
        check('identities.distinct_admin_or_manager', len({x[0] for x in seen}) == 2
              and all(r in ('admin', 'manager') for _, r in seen), seen)

    out = {'smoke': 'standby-dev', 'ok': all(c['ok'] for c in checks), 'checks': checks}
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0 if out['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
