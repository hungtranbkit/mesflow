"""Durable local journal (SQLite, WAL, synchronous=FULL).

Invariants (ADR-002 §6):
* An event is ACKed to the kiosk only after its row is COMMITTED (fsync'd by
  SQLite with synchronous=FULL in WAL mode). No commit -> no ACK.
* `event_id` is the client-generated UUID and is UNIQUE: a resend with the
  same body returns the stored result; a different body is a conflict.
* Every event and audit row extends a SHA-256 hash chain. A broken chain, a
  failed integrity check, low disk or SQLITE_FULL puts the journal READ-ONLY
  (fail closed): nothing new is accepted, everything stored stays exportable.
* At most one non-CLOSED activation per station (partial UNIQUE index):
  single writer per station on this node.
* Activation lifecycle: ACTIVE -> DRAINING (no new START) -> FROZEN (no
  event at all; high-water mark = last seq + its row hash, set in the SAME
  transaction as the event that closed the last open session, so no event
  can slip in between) -> HANDBACK_REQUESTED -> CLOSED (only with Main's
  signed receipt). A rejected handback goes back to FROZEN. Nothing is ever
  deleted from the journal.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

SCHEMA_VERSION = 2
SQLITE_FULL = 13
SQLITE_IOERR_WRITE = 778      # EFBIG / ENOSPC / quota surface here, not as SQLITE_FULL
GENESIS = '0' * 64

DDL = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(
  version INTEGER PRIMARY KEY, received_at REAL NOT NULL, issued_at TEXT NOT NULL,
  key_id TEXT NOT NULL, sha256 TEXT NOT NULL, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshot_quarantine(
  id INTEGER PRIMARY KEY AUTOINCREMENT, received_at REAL NOT NULL, code TEXT NOT NULL,
  detail TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, station_code TEXT NOT NULL, node_id TEXT NOT NULL,
  epoch INTEGER NOT NULL, ownership TEXT NOT NULL, mode TEXT NOT NULL,
  activated_at REAL NOT NULL, activated_by TEXT NOT NULL, activator_role TEXT NOT NULL,
  reason TEXT NOT NULL, main_probe TEXT NOT NULL, snapshot_version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE', handback_id TEXT NOT NULL DEFAULT '',
  closed_at REAL);
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_open_activation_per_station
  ON activations(station_code) WHERE status <> 'CLOSED';
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, payload_hash TEXT NOT NULL,
  activation_id INTEGER NOT NULL REFERENCES activations(id), station_code TEXT NOT NULL,
  event_type TEXT NOT NULL, session_key TEXT NOT NULL DEFAULT '',
  employee_id INTEGER, operation_id INTEGER,
  good_qty INTEGER NOT NULL DEFAULT 0, defect_qty INTEGER NOT NULL DEFAULT 0, rework_qty INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL, client_time TEXT NOT NULL DEFAULT '', received_at REAL NOT NULL,
  status TEXT NOT NULL, reasons TEXT NOT NULL DEFAULT '[]', evidence TEXT NOT NULL DEFAULT '{}',
  prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL,
  sync_state TEXT NOT NULL DEFAULT 'PENDING', sync_result TEXT NOT NULL DEFAULT '{}', synced_at REAL);
CREATE INDEX IF NOT EXISTS ix_events_sync ON events(sync_state, seq);
CREATE INDEX IF NOT EXISTS ix_events_session ON events(station_code, session_key);
CREATE INDEX IF NOT EXISTS ix_events_session_key ON events(session_key, event_type);
-- Derived, rebuilt from `events` at every open: sessions STARTed and not yet
-- FINISHed. Kept in the same transaction as each event so a scan is O(open).
CREATE TABLE IF NOT EXISTS open_sessions(
  session_key TEXT PRIMARY KEY, station_code TEXT NOT NULL, start_seq INTEGER NOT NULL REFERENCES events(seq));
CREATE INDEX IF NOT EXISTS ix_open_sessions_station ON open_sessions(station_code);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  detail TEXT NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL);
"""


class JournalReadOnly(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _chain(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + '|' + _canonical(body)).encode('utf-8')).hexdigest()


EVENT_CHAIN_FIELDS = ('seq', 'event_id', 'payload_hash', 'activation_id', 'station_code', 'event_type',
                      'session_key', 'employee_id', 'operation_id', 'good_qty', 'defect_qty', 'rework_qty',
                      'source', 'client_time', 'received_at', 'status', 'reasons', 'evidence')
AUDIT_CHAIN_FIELDS = ('id', 'at', 'actor', 'action', 'detail')


class Journal:
    def __init__(self, path: Path, *, min_free_mb: int = 200, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        self.min_free_mb = min_free_mb
        self.clock = clock
        self.lock = threading.RLock()
        self.read_only_reason = ''
        self.db = sqlite3.connect(str(self.path), isolation_level=None, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        for pragma in ('journal_mode=WAL', 'synchronous=FULL', 'foreign_keys=ON', 'busy_timeout=30000'):
            self.db.execute('PRAGMA ' + pragma)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        self.db.executescript(DDL)
        self._add_columns()
        if self.meta('schema_version') is None:
            self._write(lambda c: c.execute("INSERT INTO meta VALUES('schema_version',?)", (str(SCHEMA_VERSION),)),
                        check_space=False)
        problem = self.verify()
        if problem:
            self.read_only_reason = 'CHAIN_OR_INTEGRITY:' + problem
        else:
            self._rebuild_open_sessions()

    ACTIVATION_COLUMNS = (('drain_started_at', 'REAL'), ('drained_by', "TEXT NOT NULL DEFAULT ''"),
                          ('frozen_at', 'REAL'), ('frozen_by', "TEXT NOT NULL DEFAULT ''"),
                          ('hwm_seq', 'INTEGER'), ('hwm_hash', "TEXT NOT NULL DEFAULT ''"),
                          ('carried_over', "TEXT NOT NULL DEFAULT '[]'"))

    def _add_columns(self) -> None:
        """Additive schema v2 (drain/freeze); safe on an existing v1 journal."""
        have = {r['name'] for r in self.db.execute('PRAGMA table_info(activations)')}
        for name, decl in self.ACTIVATION_COLUMNS:
            if name not in have:
                self.db.execute(f'ALTER TABLE activations ADD COLUMN {name} {decl}')
        if self.meta('schema_version') not in (None, str(SCHEMA_VERSION)):
            self.db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),))

    def _rebuild_open_sessions(self) -> None:
        def fn(c):
            c.execute('DELETE FROM open_sessions')
            c.execute("""INSERT INTO open_sessions(session_key,station_code,start_seq)
                         SELECT s.session_key, s.station_code, s.seq FROM events s
                          WHERE s.event_type='START' AND s.session_key<>'' AND s.status IN ('CONFIRMED_LOCAL','PROVISIONAL')
                            AND NOT EXISTS(SELECT 1 FROM events f WHERE f.session_key=s.session_key AND f.event_type='FINISH'
                                           AND f.status IN ('CONFIRMED_LOCAL','PROVISIONAL'))""")
        self._write(fn, check_space=False)

    # ------------------------------------------------------------------ core
    def free_mb(self) -> float:
        return shutil.disk_usage(self.path.parent).free / (1024 * 1024)

    def _write(self, fn: Callable[[sqlite3.Cursor], Any], *, check_space: bool = True):
        with self.lock:
            if self.read_only_reason:
                raise JournalReadOnly(self.read_only_reason)
            if check_space and self.free_mb() < self.min_free_mb:
                self.read_only_reason = 'DISK_FULL_READONLY'
                raise JournalReadOnly(self.read_only_reason)
            cur = self.db.cursor()
            try:
                cur.execute('BEGIN IMMEDIATE')
                out = fn(cur)
                cur.execute('COMMIT')
                return out
            except sqlite3.OperationalError as exc:
                self._rollback(cur)
                text = str(exc).lower()
                if 'full' in text or 'disk i/o' in text or 'readonly' in text:
                    code = getattr(exc, 'sqlite_errorcode', None)
                    full = 'full' in text or code in (SQLITE_FULL, SQLITE_IOERR_WRITE)
                    self.read_only_reason = 'DISK_FULL_READONLY' if full else 'STORAGE_ERROR'
                    raise JournalReadOnly(self.read_only_reason) from exc
                raise
            except BaseException:
                self._rollback(cur)
                raise

    @staticmethod
    def _rollback(cur):
        try:
            cur.execute('ROLLBACK')
        except sqlite3.Error:
            pass

    def q(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def q1(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def meta(self, key: str) -> str | None:
        row = self.q1('SELECT value FROM meta WHERE key=?', (key,))
        return row['value'] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self._write(lambda c: c.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                        (key, value)), check_space=False)

    # ------------------------------------------------------------- integrity
    def verify(self) -> str:
        with self.lock:
            ok = self.db.execute('PRAGMA integrity_check').fetchone()[0]
            if ok != 'ok':
                return 'integrity_check=' + str(ok)
            prev = GENESIS
            for r in self.db.execute('SELECT * FROM events ORDER BY seq'):
                d = dict(r)
                if d['prev_hash'] != prev or _chain(prev, {k: d[k] for k in EVENT_CHAIN_FIELDS}) != d['row_hash']:
                    return f'event chain broken at seq {d["seq"]}'
                prev = d['row_hash']
            prev = GENESIS
            for r in self.db.execute('SELECT * FROM audit ORDER BY id'):
                d = dict(r)
                if d['prev_hash'] != prev or _chain(prev, {k: d[k] for k in AUDIT_CHAIN_FIELDS}) != d['row_hash']:
                    return f'audit chain broken at id {d["id"]}'
                prev = d['row_hash']
        return ''

    # ----------------------------------------------------------------- audit
    def _audit(self, cur, actor: str, action: str, detail: dict) -> None:
        last = cur.execute('SELECT id,row_hash FROM audit ORDER BY id DESC LIMIT 1').fetchone()
        prev = last['row_hash'] if last else GENESIS
        nid = (last['id'] if last else 0) + 1
        body = {'id': nid, 'at': self.clock(), 'actor': actor, 'action': action, 'detail': _canonical(detail)}
        cur.execute('INSERT INTO audit(id,at,actor,action,detail,prev_hash,row_hash) VALUES(?,?,?,?,?,?,?)',
                    (nid, body['at'], actor, action, body['detail'], prev, _chain(prev, body)))

    def audit(self, actor: str, action: str, detail: dict, *, check_space: bool = True) -> None:
        self._write(lambda c: self._audit(c, actor, action, detail), check_space=check_space)

    # -------------------------------------------------------------- snapshot
    def latest_snapshot(self) -> dict | None:
        return self.q1('SELECT * FROM snapshots ORDER BY version DESC LIMIT 1')

    def store_snapshot(self, doc: dict, raw_sha: str) -> None:
        def fn(c):
            c.execute('INSERT INTO snapshots(version,received_at,issued_at,key_id,sha256,doc) VALUES(?,?,?,?,?,?)',
                      (int(doc['version']), self.clock(), doc['issued_at'], doc['key_id'], raw_sha, _canonical(doc)))
            # keep the last 5 for audit/rollback; older ones carry no extra value
            c.execute('DELETE FROM snapshots WHERE version NOT IN (SELECT version FROM snapshots ORDER BY version DESC LIMIT 5)')
            self._audit(c, 'system', 'SNAPSHOT_ACCEPTED', {'version': int(doc['version']), 'sha256': raw_sha})
        self._write(fn, check_space=False)

    def quarantine_snapshot(self, code: str, detail: str, raw_sha: str) -> None:
        def fn(c):
            c.execute('INSERT INTO snapshot_quarantine(received_at,code,detail,sha256) VALUES(?,?,?,?)',
                      (self.clock(), code, detail[:500], raw_sha))
            self._audit(c, 'system', 'SNAPSHOT_QUARANTINED', {'code': code, 'sha256': raw_sha})
        self._write(fn, check_space=False)

    # ----------------------------------------------------------- activations
    def open_activation(self, station_code: str) -> dict | None:
        return self.q1("SELECT * FROM activations WHERE station_code=? AND status<>'CLOSED'", (station_code,))

    def activations(self) -> list[dict]:
        return self.q('SELECT * FROM activations ORDER BY id')

    def create_activation(self, row: dict, audit_detail: dict) -> int:
        def fn(c):
            c.execute("""INSERT INTO activations(station_code,node_id,epoch,ownership,mode,activated_at,activated_by,
                          activator_role,reason,main_probe,snapshot_version) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                      (row['station_code'], row['node_id'], row['epoch'], row['ownership'], row['mode'], self.clock(),
                       row['activated_by'], row['activator_role'], row['reason'], row['main_probe'], row['snapshot_version']))
            aid = c.lastrowid
            self._audit(c, row['activated_by'], 'EMERGENCY_ACTIVATED', {**audit_detail, 'activation_id': aid})
            return aid
        return self._write(fn)

    def set_activation_status(self, activation_id: int, status: str, actor: str, detail: dict,
                              handback_id: str = '') -> None:
        def fn(c):
            c.execute('UPDATE activations SET status=?, handback_id=CASE WHEN ?<>\'\' THEN ? WHEN ?=\'FROZEN\' THEN \'\' '
                      'ELSE handback_id END, closed_at=CASE WHEN ?=\'CLOSED\' THEN ? ELSE closed_at END WHERE id=?',
                      (status, handback_id, handback_id, status, status, self.clock(), activation_id))
            self._audit(c, actor, 'ACTIVATION_' + status, {**detail, 'activation_id': activation_id})
        self._write(fn, check_space=False)

    def _last(self, c) -> tuple[int, str]:
        last = c.execute('SELECT seq,row_hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        return (last['seq'], last['row_hash']) if last else (0, GENESIS)

    def _freeze(self, c, act: dict, actor: str, reason: str, carried: list[str]) -> dict:
        seq, h = self._last(c)
        c.execute("""UPDATE activations SET status='FROZEN', frozen_at=?, frozen_by=?, hwm_seq=?, hwm_hash=?,
                     carried_over=? WHERE id=?""", (self.clock(), actor, seq, h, _canonical(carried), act['id']))
        self._audit(c, actor, 'ACTIVATION_FROZEN', {'activation_id': act['id'], 'station_code': act['station_code'],
                                                    'hwm_seq': seq, 'hwm_hash': h, 'reason': reason,
                                                    'carried_over': carried})
        return {'status': 'FROZEN', 'hwm_seq': seq, 'hwm_hash': h, 'carried_over': carried}

    # Open = started under the station's CURRENT (not CLOSED) activation and not finished. A session that
    # an earlier emergency carried over to Main at its freeze belongs to Main from then on: it must not
    # block that worker's START, nor be finishable here, in a later emergency (2026-12-04 laptop run).
    _OPEN_SQL = """SELECT e.* FROM open_sessions o JOIN events e ON e.seq=o.start_seq
                     JOIN activations a ON a.id=e.activation_id
                    WHERE o.station_code=? AND a.status<>'CLOSED' ORDER BY o.start_seq"""

    def _open_keys(self, c, station_code: str) -> list[str]:
        return [r['session_key'] for r in c.execute(self._OPEN_SQL, (station_code,))]

    def begin_drain(self, station_code: str, actor: str, reason: str) -> dict:
        """ACTIVE -> DRAINING; straight to FROZEN when nothing is open."""
        def fn(c):
            act = c.execute("SELECT * FROM activations WHERE station_code=? AND status<>'CLOSED'", (station_code,)).fetchone()
            if not act or act['status'] != 'ACTIVE':
                return {'status': act['status'] if act else 'NORMAL', 'changed': False}
            c.execute("UPDATE activations SET status='DRAINING', drain_started_at=?, drained_by=? WHERE id=?",
                      (self.clock(), actor, act['id']))
            open_keys = self._open_keys(c, station_code)
            self._audit(c, actor, 'ACTIVATION_DRAINING', {'activation_id': act['id'], 'station_code': station_code,
                                                          'reason': reason, 'open_sessions': len(open_keys)})
            if not open_keys:
                return {**self._freeze(c, dict(act), actor, 'drained: no open session', []), 'changed': True}
            return {'status': 'DRAINING', 'open_sessions': open_keys, 'changed': True}
        return self._write(fn, check_space=False)

    def force_freeze(self, station_code: str, actor: str, reason: str) -> dict:
        """DRAINING -> FROZEN with sessions still open: they are carried over
        (finished on Main after their START is applied)."""
        def fn(c):
            act = c.execute("SELECT * FROM activations WHERE station_code=? AND status<>'CLOSED'", (station_code,)).fetchone()
            if not act or act['status'] != 'DRAINING':
                return {'status': act['status'] if act else 'NORMAL', 'changed': False}
            return {**self._freeze(c, dict(act), actor, reason, self._open_keys(c, station_code)), 'changed': True}
        return self._write(fn, check_space=False)

    def row_hash_at(self, seq: int) -> str:
        if int(seq) <= 0:
            return GENESIS
        row = self.q1('SELECT row_hash FROM events WHERE seq=?', (int(seq),))
        return row['row_hash'] if row else ''

    # ---------------------------------------------------------------- events
    def get_event(self, event_id: str) -> dict | None:
        return self.q1('SELECT * FROM events WHERE event_id=?', (event_id,))

    def append_event(self, row: dict, actor: str) -> dict:
        """Insert one event + audit row atomically; returns the stored row.

        Raises sqlite3.IntegrityError if event_id already exists (the caller
        checks first under the same lock, so this only fires on a real race).
        """
        def fn(c):
            last = c.execute('SELECT seq,row_hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
            prev = last['row_hash'] if last else GENESIS
            seq = (last['seq'] if last else 0) + 1
            body = {k: row.get(k) for k in EVENT_CHAIN_FIELDS}
            body.update(seq=seq, received_at=self.clock())
            body['reasons'] = _canonical(row.get('reasons') or [])
            body['evidence'] = _canonical(row.get('evidence') or {})
            for k in ('good_qty', 'defect_qty', 'rework_qty'):
                body[k] = int(body.get(k) or 0)
            body['session_key'] = body.get('session_key') or ''
            body['client_time'] = body.get('client_time') or ''
            h = _chain(prev, body)
            cols = list(EVENT_CHAIN_FIELDS) + ['prev_hash', 'row_hash']
            c.execute(f'INSERT INTO events({",".join(cols)}) VALUES({",".join("?" * len(cols))})',
                      tuple(body[k] for k in EVENT_CHAIN_FIELDS) + (prev, h))
            if body['status'] in ('CONFIRMED_LOCAL', 'PROVISIONAL') and body['session_key']:
                if body['event_type'] == 'START':
                    c.execute('INSERT INTO open_sessions(session_key,station_code,start_seq) VALUES(?,?,?)',
                              (body['session_key'], body['station_code'], seq))
                elif body['event_type'] == 'FINISH':
                    c.execute('DELETE FROM open_sessions WHERE session_key=?', (body['session_key'],))
            self._audit(c, actor, 'EVENT_' + str(row['status']), {'event_id': row['event_id'], 'seq': seq})
            act = c.execute('SELECT * FROM activations WHERE id=?', (row['activation_id'],)).fetchone()
            if act and act['status'] == 'DRAINING' and not self._open_keys(c, body['station_code']):
                self._freeze(c, dict(act), actor, 'drained: last open session finished', [])
            return seq
        with self.lock:
            seq = self._write(fn)
            return self.q1('SELECT * FROM events WHERE seq=?', (seq,))

    def open_local_sessions(self, station_code: str) -> dict[str, dict]:
        rows = self.q(self._OPEN_SQL, (station_code,))
        return {r['session_key']: r for r in rows}

    def pending_upload(self, limit: int = 25) -> list[dict]:
        return self.q("SELECT * FROM events WHERE sync_state IN ('PENDING','RETRY') ORDER BY seq LIMIT ?", (limit,))

    def mark_synced(self, results: list[tuple[str, str, dict]]) -> None:
        def fn(c):
            now = self.clock()
            for event_id, state, result in results:
                c.execute('UPDATE events SET sync_state=?, sync_result=?, synced_at=? WHERE event_id=?',
                          (state, _canonical(result), now, event_id))
        self._write(fn, check_space=False)

    def counts_upto(self, seq: int) -> dict:
        row = self.q1('SELECT count(*) n FROM events WHERE seq<=?', (int(seq),))
        return {'max_seq': int(seq), 'count': row['n'], 'row_hash': self.row_hash_at(seq)}

    def counts(self) -> dict:
        out = {'by_status': {}, 'by_sync_state': {}}
        for r in self.q('SELECT status, count(*) n FROM events GROUP BY status'):
            out['by_status'][r['status']] = r['n']
        for r in self.q('SELECT sync_state, count(*) n FROM events GROUP BY sync_state'):
            out['by_sync_state'][r['sync_state']] = r['n']
        last = self.q1('SELECT max(seq) m, count(*) n FROM events')
        out['max_seq'] = last['m'] or 0
        out['count'] = last['n']
        return out

    def digest(self) -> str:
        last = self.q1('SELECT row_hash FROM events ORDER BY seq DESC LIMIT 1')
        return last['row_hash'] if last else GENESIS

    # ---------------------------------------------------------------- backup
    def backup_to(self, target: Path) -> dict:
        """Consistent online copy via the SQLite backup API, then integrity-check it."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + '.tmp')
        if tmp.exists():
            tmp.unlink()
        with self.lock:
            dst = sqlite3.connect(str(tmp))
            try:
                self.db.backup(dst)
                ok = dst.execute('PRAGMA integrity_check').fetchone()[0]
            finally:
                dst.close()
        if ok != 'ok':
            tmp.unlink(missing_ok=True)
            raise RuntimeError('backup integrity_check failed: ' + str(ok))
        os.chmod(tmp, 0o600)
        with open(tmp, 'rb') as fh:
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        sha = hashlib.sha256(target.read_bytes()).hexdigest()
        return {'path': str(target), 'sha256': sha, 'events': self.counts()['count'], 'digest': self.digest()}

    def close(self) -> None:
        with self.lock:
            self.db.close()


def restore(backup: Path, db_path: Path) -> dict:
    """Replace the journal with a verified backup (service must be stopped).

    Refuses a backup that fails integrity/hash-chain verification, and keeps
    the replaced database next to it (never deletes evidence).
    """
    backup, db_path = Path(backup), Path(db_path)
    probe = Journal.__new__(Journal)
    probe.lock = threading.RLock()
    probe.db = sqlite3.connect(str(backup))
    probe.db.row_factory = sqlite3.Row
    try:
        problem = Journal.verify(probe)
    finally:
        probe.db.close()
    if problem:
        raise RuntimeError('backup refused: ' + problem)
    kept = ''
    if db_path.exists():
        kept = str(db_path) + f'.replaced-{int(time.time())}'
        os.replace(db_path, kept)
        for side in ('-wal', '-shm'):
            p = Path(str(db_path) + side)
            if p.exists():
                os.replace(p, kept + side)
    shutil.copy2(backup, db_path)
    os.chmod(db_path, 0o600)
    return {'restored_from': str(backup), 'previous_kept_as': kept}
