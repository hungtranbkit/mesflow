"""Server-owned kiosk operation working set (offline catalog v2).

The ESP kiosk keeps a small, fixed number of Operation rows (320 on PSRAM
boards). The legacy snapshot sends every eligible Operation (1185 on the test
server) in ``po.code,o.code`` order and the device keeps the first rows that
fit, so which work is usable offline was decided by alphabetical accident.

Here the SERVER decides, and says so explicitly:

* eligibility: Production Order IN_PROGRESS, Operation not COMPLETED/CANCELLED,
  startable type (same predicate as the legacy snapshot);
* priority (lower tier first, then most recent activity):
    0 ACTIVE_SESSION  an open work session exists -- never evicted for capacity
    1 RECENT_SCAN     this kiosk scanned it recently (a cache miss is answered
                      by the online lookup, and the next sync pins the row)
    2 OP_IN_PROGRESS  work already started on the Operation
    3 RECENT_PO       its PO had session activity recently
    4 ELIGIBLE        everything else, deterministic by PO / code / id
* capacity: the kiosk states how many rows it can hold; the server never sends
  more than that;
* versioning: every distinct working set gets a per-kiosk ``seq`` and a content
  ``revision``. A kiosk that presents the (seq, revision) it holds receives an
  ordered DELTA (removes first, then upserts, so it never exceeds capacity
  while applying). Anything else -- first sync, unknown or mismatching base,
  pruned history -- receives an explicit REPLACE. No guessing.
* collision evidence: legacy ``WF|OP|`` labels can be ambiguous across the
  WHOLE operations table (completed rows included), which the kiosk cannot see
  any more. Each row therefore carries ``alias_flags`` computed here with the
  same rules as ``qr_identity.resolve_operation_id`` (bit 0 stored QR,
  bit 1 code alias, bit 2 printable-ASCII projection of a damaged QR).

This module is pure: no database, no Flask. The repository feeds it rows.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

WS_SCHEMA = 1
MIN_CAPACITY = 1
MAX_CAPACITY = 2000
# Bookkeeping retention for DELTA-capable kiosks only (REPLACE-only kiosks
# write nothing). Older bases simply get an explicit REPLACE.
MANIFEST_RETENTION = 8


def recent_scan_cap(capacity: int) -> int:
    """RECENT_SCAN rows come from /api/lookup, an anonymous endpoint, so they
    may be forged for a device id. Cap their share so they can never displace
    more than a quarter of the working set (and never more than 32 rows)."""
    return max(1, min(32, capacity // 4))

TIER_ACTIVE_SESSION = 0
TIER_RECENT_SCAN = 1
TIER_OP_IN_PROGRESS = 2
TIER_RECENT_PO = 3
TIER_ELIGIBLE = 4
TIER_NAMES = {
    TIER_ACTIVE_SESSION: 'ACTIVE_SESSION',
    TIER_RECENT_SCAN: 'RECENT_SCAN',
    TIER_OP_IN_PROGRESS: 'OP_IN_PROGRESS',
    TIER_RECENT_PO: 'RECENT_PO',
    TIER_ELIGIBLE: 'ELIGIBLE',
}

# Removal reasons, most specific first. A kiosk must treat every one of them
# the same way for the CACHE (drop the row) -- the reason is for diagnostics
# and for the UI message, never for lifecycle decisions on the device.
REMOVE_COMPLETED = 'COMPLETED'
REMOVE_CANCELLED = 'CANCELLED'
REMOVE_PO_INACTIVE = 'PO_INACTIVE'
REMOVE_NOT_STARTABLE = 'NOT_STARTABLE'
REMOVE_DELETED = 'DELETED'
REMOVE_EVICTED = 'EVICTED_CAPACITY'

ROW_KEYS = ('id', 'code', 'name', 'qr', 'po', 'part', 'station_code', 'status', 'po_status')

_NON_PRINTABLE = re.compile(r'[^ -~]')


class WorkingSetRequestError(ValueError):
    """Bad client parameters (HTTP 400)."""


def parse_capacity(raw: Any) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        raise WorkingSetRequestError('capacity must be an integer') from None
    if value < MIN_CAPACITY or value > MAX_CAPACITY:
        raise WorkingSetRequestError(f'capacity must be between {MIN_CAPACITY} and {MAX_CAPACITY}')
    return value


def parse_delta(raw: Any) -> bool:
    text = str(raw or '').strip()
    if text in ('', '0'):
        return False
    if text == '1':
        return True
    raise WorkingSetRequestError('delta must be 0 or 1')


def parse_since(seq_raw: Any, revision_raw: Any) -> tuple[int, str] | None:
    """(seq, revision) the kiosk holds, or None. Half a base is no base."""
    seq_text = str(seq_raw or '').strip()
    revision = str(revision_raw or '').strip()
    if not seq_text or not revision:
        return None
    # seq is an INTEGER > 0 column: anything outside 1..2**31-1 is malformed (400, never a DB error).
    if (not seq_text.isascii() or not seq_text.isdigit() or len(seq_text) > 10
            or not 1 <= int(seq_text) <= 2**31 - 1 or len(revision) > 64 or not revision.isalnum()):
        raise WorkingSetRequestError('since_seq/since_revision are malformed')
    return int(seq_text), revision


# --- legacy label ambiguity (server parity) ---------------------------------

def _upper(value: Any) -> str:
    return str(value or '').upper()


def is_legacy_qr(qr: Any) -> bool:
    return _upper(qr).startswith('WF|OP|') and len(str(qr)) > 6


def projection_key(qr: Any) -> str | None:
    """Upper-cased printable-ASCII projection of a DAMAGED legacy QR, else None.

    Mirrors qr_identity: ``left(upper(o.qr),6)='WF|OP|' AND o.qr ~ '[^ -~]'``
    and ``upper(regexp_replace(o.qr,'[^ -~]','','g'))``.
    """
    text = str(qr or '')
    if not is_legacy_qr(text) or not _NON_PRINTABLE.search(text):
        return None
    return _NON_PRINTABLE.sub('', text).upper()


@dataclass
class AliasIndex:
    """Lookup universe = every Operation row (any status), like the server."""
    by_qr: dict[str, set[int]] = field(default_factory=dict)
    by_code: dict[str, set[int]] = field(default_factory=dict)
    by_projection: dict[str, set[int]] = field(default_factory=dict)

    @classmethod
    def build(cls, rows: Iterable[Mapping[str, Any]]) -> 'AliasIndex':
        index = cls()
        for row in rows:
            op_id = int(row['id'])
            if row.get('qr'):
                index.by_qr.setdefault(_upper(row['qr']), set()).add(op_id)
            if row.get('code'):
                index.by_code.setdefault(_upper(row['code']), set()).add(op_id)
            key = projection_key(row.get('qr'))
            if key:
                index.by_projection.setdefault(key, set()).add(op_id)
        return index

    def candidates(self, scanned: str) -> set[int]:
        """Rows the server's legacy resolver would match for ``scanned``."""
        up = _upper(scanned)
        found = set(self.by_qr.get(up, ()))
        if up.startswith('WF|OP|') and len(up) > 6:
            found |= self.by_code.get(up[6:], set())
            if str(scanned).isascii() and str(scanned).isprintable():
                found |= self.by_projection.get(up, set())
        return found

    def flags(self, row: Mapping[str, Any]) -> int:
        flags = 0
        for bit, text in scan_forms(row):
            if len(self.candidates(text)) > 1:
                flags |= bit
        return flags


# --- selection ---------------------------------------------------------------

def tier_of(row: Mapping[str, Any], *, active_ids: set[int], scanned_ids: set[int],
            recent_po_ids: set[int]) -> int:
    op_id = int(row['id'])
    if op_id in active_ids:
        return TIER_ACTIVE_SESSION
    if op_id in scanned_ids:
        return TIER_RECENT_SCAN
    if str(row.get('status') or '').upper() == 'IN_PROGRESS':
        return TIER_OP_IN_PROGRESS
    if row.get('po_id') is not None and int(row['po_id']) in recent_po_ids:
        return TIER_RECENT_PO
    return TIER_ELIGIBLE


def alias_query_forms(rows: Iterable[Mapping[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    """(qr forms, code forms, projection forms) -- upper-cased -- that decide
    the alias_flags of ``rows``. Only operations matching one of them can be a
    candidate, so the DB needs to return just those rows (not the table)."""
    qr_forms: set[str] = set()
    code_forms: set[str] = set()
    proj_forms: set[str] = set()
    for row in rows:
        for _bit, text in scan_forms(row):
            up = _upper(text)
            qr_forms.add(up)
            if up.startswith('WF|OP|') and len(up) > 6:
                code_forms.add(up[6:])
                if text.isascii() and text.isprintable():
                    proj_forms.add(up)
    return sorted(qr_forms), sorted(code_forms), sorted(proj_forms)


def select_working_set(eligible: Sequence[Mapping[str, Any]], capacity: int, *,
                       active_ids: Iterable[int] = (), scanned_at: Mapping[int, float] | None = None,
                       po_activity_at: Mapping[int, float] | None = None,
                       active_started_at: Mapping[int, float] | None = None) -> list[dict[str, Any]]:
    """Ordered, bounded working set. Deterministic for identical input.

    ``scanned_at``: op id -> epoch of this kiosk's latest scan (recent only).
    ``po_activity_at``: PO id -> epoch of the latest session activity (recent only).
    """
    active = {int(x) for x in active_ids}
    scanned_all = {int(k): float(v) for k, v in (scanned_at or {}).items()}
    eligible_ids = {int(r['id']) for r in eligible}
    newest = sorted((i for i in scanned_all if i in eligible_ids and i not in active),
                    key=lambda i: (-scanned_all[i], i))[:recent_scan_cap(capacity)]
    scanned = {i: scanned_all[i] for i in newest}
    po_activity = {int(k): float(v) for k, v in (po_activity_at or {}).items()}
    ranked = []
    for row in eligible:
        tier = tier_of(row, active_ids=active, scanned_ids=set(scanned), recent_po_ids=set(po_activity))
        op_id = int(row['id'])
        if tier == TIER_ACTIVE_SESSION:
            # More open work than slots cannot all fit (hard device bound);
            # keep the most recently started, report the rest (see repository).
            recency = float((active_started_at or {}).get(op_id, 0.0))
        elif tier == TIER_RECENT_SCAN:
            recency = scanned[op_id]
        elif row.get('po_id') is not None:
            recency = po_activity.get(int(row['po_id']), 0.0)
        else:
            recency = 0.0
        ranked.append(((tier, -recency, str(row.get('po') or ''), str(row.get('code') or ''), op_id), tier, row))
    ranked.sort(key=lambda item: item[0])
    selected = []
    for _key, tier, row in ranked[:capacity]:
        item = {k: row.get(k) for k in ROW_KEYS}
        item['id'] = int(row['id'])
        item['priority'] = TIER_NAMES[tier]
        selected.append(item)
    return selected


def row_hash(row: Mapping[str, Any]) -> str:
    # Everything the upsert carries, priority included, so any change to a
    # cached row (e.g. PLANNED -> IN_PROGRESS tier) yields a new hash/upsert.
    payload = json.dumps({k: row.get(k) for k in (*ROW_KEYS, 'alias_flags', 'priority')},
                         default=str, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def revision_of(entries: Sequence[tuple[int, str]], capacity: int) -> str:
    payload = json.dumps([WS_SCHEMA, capacity, list(entries)], separators=(',', ':'))
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


# --- versioned instructions -------------------------------------------------

@dataclass(frozen=True)
class Manifest:
    seq: int
    revision: str
    capacity: int
    entries: tuple[tuple[int, str], ...]  # ordered (op id, row hash)

    @property
    def hashes(self) -> dict[int, str]:
        return dict(self.entries)


def removal_reason(op_id: int, state: Mapping[int, Mapping[str, Any]], eligible_ids: set[int]) -> str:
    if op_id in eligible_ids:
        return REMOVE_EVICTED
    current = state.get(op_id)
    if current is None:
        return REMOVE_DELETED
    op_status = str(current.get('status') or '').upper()
    if op_status == 'COMPLETED':
        return REMOVE_COMPLETED
    if op_status == 'CANCELLED':
        return REMOVE_CANCELLED
    if str(current.get('po_status') or '').upper() != 'IN_PROGRESS':
        return REMOVE_PO_INACTIVE
    return REMOVE_NOT_STARTABLE


def plan(selected: Sequence[Mapping[str, Any]], capacity: int, *, base: Manifest | None,
         eligible_ids: set[int], state: Mapping[int, Mapping[str, Any]]) -> tuple[list[tuple[int, str]], str, dict[str, Any]]:
    """Return (entries, revision, instructions) for ``selected`` vs ``base``.

    ``base`` is the manifest the kiosk proved it holds, or None (=> REPLACE).
    A base issued for a different capacity is not a usable base either.
    """
    entries = [(int(row['id']), row_hash(row)) for row in selected]
    revision = revision_of(entries, capacity)
    rows_by_id = {int(row['id']): row for row in selected}
    if base is None or base.capacity != capacity:
        return entries, revision, {
            'mode': 'REPLACE',
            'removes': [],
            'upserts': [dict(rows_by_id[i]) for i, _ in entries],
        }
    old = base.hashes
    new_ids = {i for i, _ in entries}
    removes = [{'id': i, 'reason': removal_reason(i, state, eligible_ids)}
               for i, _ in base.entries if i not in new_ids]
    upserts = [dict(rows_by_id[i]) for i, h in entries if old.get(i) != h]
    mode = 'UNCHANGED' if base.revision == revision and not removes and not upserts else 'DELTA'
    return entries, revision, {'mode': mode, 'removes': removes, 'upserts': upserts}


def number_instructions(instructions: dict[str, Any]) -> dict[str, Any]:
    """Explicit apply order: every remove before any upsert, numbered 1..n."""
    n = 0
    for item in instructions['removes']:
        n += 1
        item['n'] = n
    for item in instructions['upserts']:
        n += 1
        item['n'] = n
    instructions['instruction_count'] = n
    return instructions


def scan_forms(row: Mapping[str, Any]) -> list[tuple[int, str]]:
    """(bit, text) for every form a kiosk may scan this operation as."""
    forms: list[tuple[int, str]] = []
    qr = str(row.get('qr') or '')
    if is_legacy_qr(qr):
        forms.append((1, qr))
    if row.get('code'):
        forms.append((2, 'WF|OP|' + str(row['code'])))
    key = projection_key(qr)
    if key:
        forms.append((4, key))
    return forms


def operation_alias_flags(row: Mapping[str, Any]) -> int:
    """alias_flags for ONE operation, judged by the production resolver.

    Used by /api/lookup so a row learned online carries the same evidence as
    a working-set row. Ambiguous => bit set; anything else unexpected is also
    treated as ambiguous (fail closed).
    """
    from mesflow.db.repositories.base import NotFoundError
    from mesflow.domain.qr_identity import AmbiguousOperationQR, resolve_operation_id
    flags = 0
    for bit, text in scan_forms(row):
        try:
            resolve_operation_id(text)
        except AmbiguousOperationQR:
            flags |= bit
        except NotFoundError:
            pass
    return flags
