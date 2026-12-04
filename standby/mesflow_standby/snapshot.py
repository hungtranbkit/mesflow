"""Signed, versioned snapshot of what the standby may decide offline.

Main publishes `mesflow.standby_snapshot/1` (employees, operations with
startable/QC state, open sessions, activators, station grants, revocations),
signed with Ed25519. The standby accepts a snapshot only when every check in
`verify()` passes; otherwise it keeps the previous one and quarantines the
new document (never trusts a forged, rolled-back or foreign snapshot).
"""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from . import ed25519

SCHEMA = 'mesflow.standby_snapshot/1'
FUTURE_SKEW_S = 300


class SnapshotRejected(Exception):
    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code


def canonical(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), default=str).encode('utf-8')


def ts(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def qr_hash(text: str) -> str:
    """Hash of a scanned payload as Main hashes it: trimmed, upper-cased, UTF-8."""
    return hashlib.sha256(str(text or '').strip().upper().encode('utf-8')).hexdigest()


def verify(doc: dict, *, trusted_keys: dict[str, str], revoked_key_ids: list[str] | tuple[str, ...],
           site_id: str, node_id: str, current_version: int, now: float) -> None:
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA:
        raise SnapshotRejected('SCHEMA', str(doc.get('schema') if isinstance(doc, dict) else type(doc)))
    key_id = str(doc.get('key_id') or '')
    if key_id in set(revoked_key_ids) or key_id in set((doc.get('revocations') or {}).get('key_ids') or []):
        raise SnapshotRejected('KEY_REVOKED', key_id)
    pub_hex = trusted_keys.get(key_id)
    if not pub_hex:
        raise SnapshotRejected('KEY_UNKNOWN', key_id)
    try:
        sig = base64.b64decode(str(doc.get('sig') or ''), validate=True)
    except (ValueError, TypeError):
        raise SnapshotRejected('SIGNATURE_INVALID', 'not base64') from None
    body = {k: v for k, v in doc.items() if k != 'sig'}
    if not ed25519.verify(bytes.fromhex(pub_hex), canonical(body), sig):
        raise SnapshotRejected('SIGNATURE_INVALID')
    if site_id and doc.get('site_id') != site_id:
        raise SnapshotRejected('SITE_MISMATCH', str(doc.get('site_id')))
    if node_id and doc.get('node_id') != node_id:
        raise SnapshotRejected('NODE_MISMATCH', str(doc.get('node_id')))
    version = int(doc.get('version') or 0)
    if version <= current_version:
        raise SnapshotRejected('VERSION_NOT_NEWER', f'{version} <= {current_version}')
    issued = ts(doc.get('issued_at'))
    hard = ts(doc.get('hard_expires_at'))
    soft = ts(doc.get('soft_expires_at'))
    if issued is None or hard is None or soft is None or not issued <= soft <= hard:
        raise SnapshotRejected('EXPIRY_INVALID')
    if issued > now + FUTURE_SKEW_S:
        raise SnapshotRejected('ISSUED_IN_FUTURE')
    if hard <= now:
        raise SnapshotRejected('EXPIRED')


class Snapshot:
    """Read-only view with the lookups the rules need."""

    def __init__(self, doc: dict, received_at: float):
        self.doc = doc
        self.received_at = received_at
        self.version = int(doc['version'])
        self.issued_at = ts(doc['issued_at'])
        self.soft_expires_at = ts(doc['soft_expires_at'])
        self.hard_expires_at = ts(doc['hard_expires_at'])
        rev = doc.get('revocations') or {}
        self.revoked_employee_ids = {int(x) for x in rev.get('employee_ids') or []}
        self.revoked_activators = {str(x).lower() for x in rev.get('activators') or []}
        self.employees = {int(e['id']): e for e in doc.get('employees') or []}
        self._emp_by_qr: dict[str, list[int]] = {}
        self._emp_by_no: dict[str, list[int]] = {}
        for e in self.employees.values():
            if e.get('qr_sha256'):
                self._emp_by_qr.setdefault(e['qr_sha256'], []).append(int(e['id']))
            if e.get('no_sha256'):
                self._emp_by_no.setdefault(e['no_sha256'], []).append(int(e['id']))
        self.operations = {int(o['id']): o for o in doc.get('operations') or []}
        self._op_by_qr: dict[str, list[int]] = {}
        for o in self.operations.values():
            for h in o.get('qr_sha256') or []:
                self._op_by_qr.setdefault(h, []).append(int(o['id']))
        self.open_sessions = list(doc.get('open_sessions') or [])
        self.activators = {str(a['username']).lower(): a for a in doc.get('activators') or []}
        self.grants = {str(g['station_code']): g for g in doc.get('grants') or []}

    def age_state(self, now: float, max_soft_age_s: int, max_hard_age_s: int) -> str:
        """FRESH | STALE (soft limit passed) | EXPIRED (hard limit passed)."""
        hard = min(self.hard_expires_at, self.issued_at + max_hard_age_s)
        soft = min(self.soft_expires_at, self.issued_at + max_soft_age_s)
        if now >= hard:
            return 'EXPIRED'
        if now >= soft:
            return 'STALE'
        return 'FRESH'

    def resolve_employee(self, scanned: str) -> tuple[int | None, str]:
        text = str(scanned or '').strip()
        if not text:
            return None, 'EMPLOYEE_QR_REQUIRED'
        key = text[7:].strip() if text.upper().startswith('WF|EMP|') else text
        ids = set(self._emp_by_qr.get(qr_hash(text), [])) | set(self._emp_by_no.get(qr_hash(key), []))
        if not ids:
            return None, 'EMPLOYEE_UNKNOWN'
        if len(ids) > 1:
            return None, 'AMBIGUOUS_EMPLOYEE_QR'
        return ids.pop(), ''

    def resolve_operation(self, scanned: str) -> tuple[int | None, str]:
        text = str(scanned or '').strip()
        if not text:
            return None, 'OPERATION_QR_REQUIRED'
        if text.upper().startswith('WF|OPID|'):
            key = text[8:].strip()
            if key.isdigit() and int(key) in self.operations:
                return int(key), ''
            return None, 'OP_UNKNOWN'
        ids = set(self._op_by_qr.get(qr_hash(text), []))
        if not ids:
            return None, 'OP_UNKNOWN'
        if len(ids) > 1:
            return None, 'AMBIGUOUS_OPERATION_QR'
        return ids.pop(), ''

    def main_open_session_for(self, employee_id: int) -> dict | None:
        for s in self.open_sessions:
            if int(s.get('employee_id') or 0) == employee_id:
                return s
        return None
