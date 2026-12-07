from contextlib import contextmanager
from typing import Any, Iterable
import threading
import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row
from flask import g, has_request_context
from mesflow.core.config import settings

# Request-scoped connection reuse (audit 2026-12-07: one /api/lookup opened 7
# connections, ~15 ms each, i.e. most of its server time). Inside ONE Flask
# request, sequential transaction() blocks reuse one idle connection; each block
# still has its own BEGIN/COMMIT/ROLLBACK exactly as before. Never shared:
# - a nested block (the request's connection is busy) opens its own connection;
# - the slot is keyed by thread, so nothing crosses threads or requests;
# - outside a request the old open-per-call behaviour is unchanged;
# - a connection is reused only after a clean COMMIT/ROLLBACK (status IDLE) and
#   a successful liveness ping, else it is closed and a fresh one is opened;
# - release_request_connections() (teardown_request) closes it at request end.
_SLOT_ATTR = '_mesflow_db_request_connections'


def _connect():
    conn = psycopg.connect(settings.database_url, row_factory=dict_row, autocommit=False)
    try:
        # Store/return all database timestamps in UTC; UI converts to Asia/Ho_Chi_Minh.
        conn.execute("SET TIME ZONE 'UTC'")
        # Commit it on its own: a SET inside the first block would be undone by that
        # block's ROLLBACK, and a reused connection would then serve the next block
        # in the server default zone (test_rollback_leaves_a_clean_connection...).
        conn.commit()
    except BaseException:
        # The caller never gets this connection, so close it here; a failing
        # close() must not replace the original error.
        _close_quietly(conn)
        raise
    return conn


def _request_slot():
    if not has_request_context():
        return None
    slots = g.get(_SLOT_ATTR)
    if slots is None:
        slots = {}
        setattr(g, _SLOT_ATTR, slots)
    return slots.setdefault(threading.get_ident(), {'conn': None, 'busy': False})


def _close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def _usable(conn) -> bool:
    """Idle, unbroken and answering: same check psycopg_pool uses, one round trip."""
    if conn is None or conn.closed or conn.broken:
        return False
    if conn.info.transaction_status != TransactionStatus.IDLE:
        return False
    try:
        conn.autocommit = True
        conn.execute('')
        conn.autocommit = False
        return True
    except Exception:
        return False


@contextmanager
def transaction():
    slot = _request_slot()
    owner = slot is not None and not slot['busy']
    conn = None
    if owner:
        cached, slot['conn'] = slot['conn'], None
        if cached is not None:
            if _usable(cached):
                conn = cached
            else:
                _close_quietly(cached)
    if conn is None:
        conn = _connect()
    if owner:
        slot['busy'] = True
    clean = False
    try:
        yield conn
        conn.commit()
        clean = True
    except Exception:
        conn.rollback()
        clean = True
        raise
    finally:
        if owner:
            slot['busy'] = False
            if clean and not conn.closed and conn.info.transaction_status == TransactionStatus.IDLE:
                slot['conn'] = conn
            else:
                _close_quietly(conn)
        else:
            conn.close()


def release_request_connections(_exc=None):
    """teardown_request hook: close every connection this request kept."""
    slots = g.pop(_SLOT_ATTR, None) if has_request_context() else None
    for slot in (slots or {}).values():
        if slot.get('conn') is not None:
            _close_quietly(slot['conn'])
            slot['conn'] = None

def _execute_cursor(cur, sql: str, params: Iterable[Any] | None = None):
    """Execute SQL without forcing psycopg placeholder parsing for no-param queries."""
    if params is None:
        return cur.execute(sql)
    values = tuple(params)
    return cur.execute(sql, values) if values else cur.execute(sql)


def fetch_one(sql: str, params: Iterable[Any] | None = None):
    with transaction() as conn:
        with conn.cursor() as cur:
            _execute_cursor(cur, sql, params)
            return cur.fetchone()


def fetch_all(sql: str, params: Iterable[Any] | None = None):
    with transaction() as conn:
        with conn.cursor() as cur:
            _execute_cursor(cur, sql, params)
            return list(cur.fetchall())


def execute(sql: str, params: Iterable[Any] | None = None):
    with transaction() as conn:
        with conn.cursor() as cur:
            _execute_cursor(cur, sql, params)
            return cur.rowcount
