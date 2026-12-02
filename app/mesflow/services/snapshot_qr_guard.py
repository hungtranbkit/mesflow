"""Read-only preflight for employee badge QR in a sanitized DEV snapshot.

Why it exists (mesflow#64): the DEV snapshot of 2026-12-01 was sanitized
with ``qr='DEV-WORKER-'||id``. That value has no ``WF|EMP|`` prefix, so the
labels page printed it verbatim, the offline worker cache stored it
verbatim, and every ESP kiosk rejected every printed badge as UNKNOWN_QR.
Nothing checked the badge before the snapshot was published.

This guard runs before a sanitized snapshot is published or activated. It
reads the same four things the shop floor reads: the stored ``qr``, the
printed label payload (``employee_badge_payload_sql``, which is what the
label page shows, copies, renders and prints), the kiosk offline catalogue
(``OfflineSyncRepository.snapshot``), and the server lookup
(``resolve_employee_id``). It never writes.

Scope, so genuine data is never broken:

* A row is *synthetic* when it carries a sanitizer marker: ``employee_no``
  like ``DEV-00001`` (5 or more digits) or ``qr`` like ``DEV-WORKER-1``. A synthetic row FAILS
  unless all four views agree on exactly ``WF|EMP|<employee_no>``.
* Any other row is genuine data. A non-canonical legacy badge there is only
  a WARNING: it may be a printed card that still works, and this guard
  never rewrites it.
* ``require_all_synthetic`` (snapshot mode) also FAILS on any genuine row,
  active or not, because a sanitized snapshot must contain no real employee.
* Inactive rows are checked on what they still expose -- the stored ``qr``
  and the label payload (the label page prints them with active_only=0).
  They are not in the kiosk catalogue and do not resolve, by design.
* A badge string that resolves to more than one active employee FAILS in
  snapshot mode and is a WARNING otherwise.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from mesflow.domain.qr_identity import (
    EMPLOYEE_PREFIX,
    canonical_employee_qr,
    employee_badge_payload_sql,
)

SYNTHETIC_EMPLOYEE_NO = re.compile(r'^DEV-\d{5,}$')
SYNTHETIC_QR = re.compile(r'^DEV-WORKER-\d+$', re.IGNORECASE)


def is_synthetic(row: dict[str, Any]) -> bool:
    return bool(SYNTHETIC_EMPLOYEE_NO.match(str(row.get('employee_no') or ''))
                or SYNTHETIC_QR.match(str(row.get('qr') or '')))


@dataclass
class GuardResult:
    failures: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    checked: int = 0
    synthetic: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures and self.checked > 0

    def as_dict(self) -> dict[str, Any]:
        return {'ok': self.ok, 'checked': self.checked, 'synthetic': self.synthetic,
                'failures': self.failures, 'warnings': self.warnings}


def classify_rows(rows: Iterable[dict[str, Any]], *,
                  require_all_synthetic: bool = False) -> GuardResult:
    """Pure check over employee rows.

    Each row needs ``id, employee_no, qr, label_payload, offline_qr``,
    optional ``active`` (default True) and ``resolved_id`` (the id ``resolve_employee_id(label_payload)`` returned,
    or None when it raised). ``offline_qr`` is None when the row is missing
    from the offline catalogue.
    """
    result = GuardResult()
    for row in rows:
        result.checked += 1
        synthetic = is_synthetic(row)
        result.synthetic += int(synthetic)
        expected = canonical_employee_qr(row.get('employee_no'))
        stored = row.get('qr') or ''
        views = {
            'stored_qr': stored,
            'label_payload': row.get('label_payload') or '',
            'offline_qr': row.get('offline_qr'),
        }
        base = {'id': row.get('id'), 'employee_no': row.get('employee_no'),
                'expected': expected, **views, 'resolved_id': row.get('resolved_id')}
        active = row.get('active', True) is not False
        if not active:
            # Not cached by kiosks and never resolvable: only what can be printed.
            views.pop('offline_qr')
        problems = [name for name, value in views.items() if value != expected]
        if active and row.get('resolved_id') != row.get('id'):
            problems.append('lookup')
        if synthetic:
            if problems:
                result.failures.append({**base, 'code': 'SYNTHETIC_QR_NOT_CANONICAL',
                                        'mismatch': problems})
            continue
        if require_all_synthetic:
            result.failures.append({**base, 'code': 'UNSANITIZED_EMPLOYEE'})
        elif problems:
            # Genuine data: report, never rewrite. A legacy badge that is not
            # WF|EMP|<employee_no> may still be a valid printed card.
            code = ('LEGACY_BADGE_NO_PREFIX' if not stored.upper().startswith(EMPLOYEE_PREFIX)
                    else 'LEGACY_BADGE_NOT_CANONICAL')
            result.warnings.append({**base, 'code': code, 'mismatch': problems})
    return result


def collect_rows() -> list[dict[str, Any]]:
    """Read every employee as the label page, kiosk catalogue and lookup see
    it (inactive rows included: they can still be printed). Read-only."""
    from mesflow.db.connection import fetch_all
    from mesflow.db.repositories.offline_sync import OfflineSyncRepository
    from mesflow.domain.qr_identity import resolve_employee_id

    rows = fetch_all(f"""SELECT e.id,e.employee_no,e.qr,COALESCE(e.active,TRUE) AS active,
            {employee_badge_payload_sql('e')} AS label_payload
        FROM employees e ORDER BY e.employee_no""")
    offline = {int(w['id']): w.get('qr') for w in
               OfflineSyncRepository().snapshot('SNAPSHOT-QR-GUARD')['workers']}
    for row in rows:
        row['offline_qr'] = offline.get(int(row['id']))
        if not row['active']:
            row['resolved_id'] = None
            continue
        try:
            row['resolved_id'] = resolve_employee_id(row['label_payload'])
        except Exception:  # NotFound/Ambiguous: the badge does not scan.
            row['resolved_id'] = None
    return rows


def run_guard(*, require_all_synthetic: bool = False) -> GuardResult:
    from mesflow.services.integrity_audit_service import _ambiguous_employee_badge

    result = classify_rows(collect_rows(), require_all_synthetic=require_all_synthetic)
    # A synthetic row caught in an ambiguity already fails through its lookup.
    # Genuine ambiguity is a warning here; in snapshot mode it fails.
    bucket = result.failures if require_all_synthetic else result.warnings
    for item in _ambiguous_employee_badge():
        bucket.append({**item, 'code': 'AMBIGUOUS_EMPLOYEE_BADGE'})
    return result
