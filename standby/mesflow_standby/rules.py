"""Offline decision table for one floor event (ADR-002 §5).

Outcomes:
  REJECTED          -- not recorded as work: safety/QC/identity cannot be met
                       (QC hold, op not startable, unknown/revoked employee,
                       snapshot hard-expired for START, already open locally).
  PROVISIONAL       -- recorded durably, but Main must review before it counts:
                       ownership, state or permission could not be VERIFIED
                       (no valid station grant -- also one that expired
                       during the emergency --, stale snapshot, a Main-side
                       session whose fate is unknown, partition override).
  CONFIRMED_LOCAL   -- every check verified against a fresh signed snapshot
                       under a verified station grant. Main still re-validates
                       on import; "confirmed" never bypasses Main's own rules.

Advisory flags (recorded with the event, never cleared, do NOT downgrade the
status): UNKNOWN_PRIOR_OUTCOME -- a START within `unknown_prior_window_s` of
activation, or one the operator marked "an earlier scan's result is unknown".
Main checks such STARTs for a possible duplicate before anyone applies them.

The standby never decides QC release or master data. When in doubt about
safety it refuses; when in doubt about bookkeeping it marks PROVISIONAL.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .snapshot import Snapshot

MAX_QTY = 100_000


@dataclass
class Decision:
    status: str
    reasons: list[str] = field(default_factory=list)
    employee_id: int | None = None
    operation_id: int | None = None
    session_key: str = ''

    @property
    def stored(self) -> bool:
        return self.status in ('CONFIRMED_LOCAL', 'PROVISIONAL')


def _qty(value) -> int | None:
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= MAX_QTY else None


def decide(event: dict, *, snapshot: Snapshot | None, activation: dict, open_local: dict[str, dict],
           now: float, max_soft_age_s: int, max_hard_age_s: int, unknown_prior_window_s: int = 900) -> Decision:
    """`open_local`: local_session_key -> START row still open on this station."""
    kind = str(event.get('event_type') or '').upper()
    provisional: list[str] = []
    if activation.get('ownership') == 'GRANT_EXPIRED':
        provisional.append('GRANT_EXPIRED')          # verified at activation, ran out (or was revoked) since
    elif activation.get('ownership') != 'VERIFIED':
        provisional.append('OWNERSHIP_UNVERIFIED')
    if activation.get('mode') == 'PROVISIONAL_ONLY':
        provisional.append('ACTIVATION_PROVISIONAL')
    age = snapshot.age_state(now, max_soft_age_s, max_hard_age_s) if snapshot else 'EXPIRED'

    if kind == 'START':
        if snapshot is None or age == 'EXPIRED':
            return Decision('REJECTED', ['SNAPSHOT_EXPIRED'])        # cannot check QC/permission: fail closed
        emp_id, why = snapshot.resolve_employee(event.get('employee_qr'))
        if emp_id is None:
            return Decision('REJECTED', [why])
        emp = snapshot.employees[emp_id]
        if not emp.get('active') or emp_id in snapshot.revoked_employee_ids:
            return Decision('REJECTED', ['EMPLOYEE_REVOKED'], employee_id=emp_id)
        op_id, why = snapshot.resolve_operation(event.get('operation_qr'))
        if op_id is None:
            return Decision('REJECTED', [why], employee_id=emp_id)
        op = snapshot.operations[op_id]
        if op.get('qc_hold'):
            return Decision('REJECTED', ['QC_HOLD'], employee_id=emp_id, operation_id=op_id)
        if not op.get('startable'):
            return Decision('REJECTED', ['OP_NOT_STARTABLE:' + str(op.get('blocked_reason') or 'UNKNOWN')],
                            employee_id=emp_id, operation_id=op_id)
        for key, row in open_local.items():
            if int(row.get('employee_id') or 0) == emp_id:
                return Decision('REJECTED', ['ALREADY_OPEN'], employee_id=emp_id, operation_id=op_id, session_key=key)
        if age == 'STALE':
            provisional.append('SNAPSHOT_STALE')
        if snapshot.main_open_session_for(emp_id):
            # Main showed this person working when the snapshot was taken; the
            # session may have been finished after it (or with a lost ACK).
            provisional.append('MAIN_SESSION_STATE_UNKNOWN')
        status = 'PROVISIONAL' if provisional else 'CONFIRMED_LOCAL'
        flags = []
        activated_at = activation.get('activated_at')
        if event.get('prior_unknown') or (activated_at is not None and now - float(activated_at) < unknown_prior_window_s):
            flags.append('UNKNOWN_PRIOR_OUTCOME')
        return Decision(status, provisional + flags, employee_id=emp_id, operation_id=op_id,
                        session_key='LS:' + str(event['event_id']))

    if kind == 'FINISH':
        good, defect, rework = (_qty(event.get(k)) for k in ('good_qty', 'defect_qty', 'rework_qty'))
        if None in (good, defect, rework):
            return Decision('REJECTED', ['QTY_INVALID'])
        key = str(event.get('local_session_key') or '')
        if key.startswith('LS:'):
            start = open_local.get(key)
            if not start:
                return Decision('REJECTED', ['SESSION_UNKNOWN_OR_CLOSED'], session_key=key)
            if start.get('status') != 'CONFIRMED_LOCAL':
                provisional.append('START_PROVISIONAL')
            if age == 'EXPIRED':
                provisional.append('SNAPSHOT_EXPIRED')
            status = 'PROVISIONAL' if provisional else 'CONFIRMED_LOCAL'
            return Decision(status, provisional, employee_id=start.get('employee_id'),
                            operation_id=start.get('operation_id'), session_key=key)
        if key.startswith('MAIN:'):
            # Finishing a session that lives on Main: its state after the
            # snapshot is unknown (maybe already finished there) -> review.
            sid = key[5:]
            row = next((s for s in (snapshot.open_sessions if snapshot else []) if str(s.get('id')) == sid), None)
            if row is None:
                return Decision('REJECTED', ['SESSION_UNKNOWN_OR_CLOSED'], session_key=key)
            return Decision('PROVISIONAL', provisional + ['MAIN_SESSION_STATE_UNKNOWN'],
                            employee_id=row.get('employee_id'), operation_id=row.get('operation_id'), session_key=key)
        return Decision('REJECTED', ['SESSION_KEY_REQUIRED'])

    return Decision('REJECTED', ['EVENT_TYPE_UNSUPPORTED'])
