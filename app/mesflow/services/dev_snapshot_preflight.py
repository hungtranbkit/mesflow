"""Read-only preflight for a sanitized DEV snapshot (mesflow#64).

The 2026-12-01 DEV refresh caused three regressions, each found only after
activation:

* employee badges were bare ``DEV-WORKER-n`` (kiosks: UNKNOWN_QR);
* the only active account was renamed ``dev-admin`` (login page: ``admin``);
* the clone carried a random instance id/binding and no install secret, so
  ``instance_identity`` was UNVERIFIED and kiosk approval/OTA failed closed
  until an operator ran ``new-install`` by hand.

This preflight checks all three, plus the operation QR lookup the sanitizer
must not disturb (including legacy Unicode labels like PO6391 OP01/OP02).
It never writes: unlike ``instance_identity.current()`` it does not record a
first binding, so an UNBOUND clone is reported, not silently bound.

Two stages:

* staging (default): right after sanitizing, before dump/encrypt/publish.
  Identity is expected to be unverified there; only "id regenerated" is
  checked.
* activation (``activation=True``): on the restored DEV database, after
  ``new-install`` and ``reset-password admin``, before DATABASE_URL points at
  it. Identity must be VERIFIED with this install's secret and differ from the
  source; the admin must have a real password.
"""
from __future__ import annotations

from typing import Any

DISABLED_HASH = 'disabled-dev-account'


def _check_operations(failures: list, warnings: list) -> dict[str, int]:
    from mesflow.db.connection import fetch_all
    from mesflow.domain.qr_identity import OPID_PREFIX, resolve_operation_id

    rows = fetch_all('SELECT id,code,qr FROM operations ORDER BY id')
    non_ascii = 0
    for row in rows:
        op_id = int(row['id'])
        try:
            got = resolve_operation_id(f'{OPID_PREFIX}{op_id}')
        except Exception as exc:  # noqa: BLE001 - reported, not raised
            got, err = None, type(exc).__name__
        else:
            err = ''
        if got != op_id:
            failures.append({'code': 'OPID_LOOKUP_MISMATCH', 'id': op_id, 'resolved_id': got, 'error': err})
        qr = row.get('qr') or ''
        if not qr:
            continue
        if not qr.isascii():
            non_ascii += 1
        try:
            got = resolve_operation_id(qr)
        except Exception as exc:  # noqa: BLE001
            # Genuine legacy data the sanitizer never touches: report only.
            warnings.append({'code': 'LEGACY_OPERATION_QR_UNRESOLVED', 'id': op_id,
                             'error': type(exc).__name__, 'non_ascii': not qr.isascii()})
            continue
        if got != op_id:
            # A printed label opening a different operation is never acceptable.
            failures.append({'code': 'LEGACY_OPERATION_QR_MISMAPS', 'id': op_id, 'resolved_id': got,
                             'non_ascii': not qr.isascii()})
    return {'operations': len(rows), 'non_ascii_operation_qr': non_ascii}


def _check_login(failures: list, *, activation: bool) -> dict[str, Any]:
    from mesflow.db.connection import fetch_all

    active = fetch_all('SELECT id,username,role,password_hash FROM users WHERE active ORDER BY id')
    names = [u['username'] for u in active]
    if len(active) != 1 or active[0]['username'] != 'admin' or active[0]['role'] != 'admin':
        failures.append({'area': 'login', 'code': 'DEV_LOGIN_ACCOUNT', 'active_usernames': names,
                         'expected': ['admin']})
    elif activation and active[0]['password_hash'] in ('', DISABLED_HASH):
        failures.append({'area': 'login', 'code': 'DEV_ADMIN_PASSWORD_NOT_SET',
                         'action': 'python -m mesflow.cli reset-password admin'})
    return {'active_users': names}


def _check_identity(failures: list, *, activation: bool, source_instance_id: str) -> dict[str, Any]:
    from mesflow.core import instance_identity as ident

    instance_id = ident._meta(ident.ID_KEY)
    binding = ident._meta(ident.BINDING_KEY)
    secret = ident._secret()
    state = ident.evaluate(instance_id, binding, secret)
    if not instance_id:
        failures.append({'area': 'identity', 'code': 'INSTANCE_ID_MISSING'})
    if source_instance_id and instance_id == source_instance_id:
        failures.append({'area': 'identity', 'code': 'INSTANCE_ID_NOT_ISOLATED', 'instance_id': instance_id})
    if activation and state != 'VERIFIED':
        failures.append({'area': 'identity', 'code': 'INSTANCE_NOT_VERIFIED', 'state': state,
                         'action': 'set a unique MESFLOW_INSTANCE_SECRET for DEV, then '
                                   'python -m mesflow.core.instance_identity new-install'})
    return {'instance_id': instance_id, 'instance_state': state}


def run_preflight(*, activation: bool = False, source_instance_id: str = '') -> dict[str, Any]:
    from mesflow.services.snapshot_qr_guard import run_guard

    employees = run_guard(require_all_synthetic=True)
    failures: list[dict[str, Any]] = [dict(f, area='employee_qr') for f in employees.failures]
    if employees.checked == 0:
        failures.append({'area': 'employee_qr', 'code': 'NO_EMPLOYEES'})
    warnings: list[dict[str, Any]] = [dict(w, area='employee_qr') for w in employees.warnings]
    op_failures: list = []
    op_warnings: list = []
    ops = _check_operations(op_failures, op_warnings)
    failures += [dict(f, area='operation_qr') for f in op_failures]
    warnings += [dict(w, area='operation_qr') for w in op_warnings]
    other: list = []
    login = _check_login(other, activation=activation)
    identity = _check_identity(other, activation=activation, source_instance_id=source_instance_id)
    failures += other
    return {
        'ok': not failures,
        'stage': 'activation' if activation else 'staging',
        'employees': employees.checked, 'synthetic_employees': employees.synthetic,
        **ops, **login, **identity,
        'failures': failures, 'warnings': warnings,
    }
