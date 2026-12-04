"""Local Standby orchestration (ADR-002).

Modes per station:
  NORMAL     -- the kiosk works ONLINE against Main exactly as today. The
                standby only refreshes its signed snapshot (read-only GET) and
                accepts NO floor events (409 STANDBY_NOT_ACTIVE).
  EMERGENCY  -- entered only by a manual activation from a supervisor/manager/
                admin after this node itself probed Main as failed. Events are
                journalled here.
  DRAINING   -- a supervisor stopped new work: FINISH of open sessions only.
  FROZEN     -- no event at all; the high-water mark (seq + row hash) is what
                Main must reconcile before a handback.
  HANDBACK_REQUESTED -> NORMAL only with a handback a SECOND person approved
                on Main (signed receipt). There is no automatic failback.

Upload sends events to Main's STAGING: "staged" is not "official". Only a
second person's decision on Main applies them; the node learns the outcome
from Main's ledger (APPLIED / DISCARDED / still waiting).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from . import ed25519
from .config import Config
from .journal import Journal, JournalReadOnly
from .rules import decide
from .snapshot import Snapshot, SnapshotRejected, canonical, qr_hash, ts, verify

PIN_FAILURES_MAX = 5
PIN_FAILURE_WINDOW_S = 900
IMPORT_BATCH = 25
SOURCES = ('CAMERA', 'USB_HID', 'MANUAL', 'SCANNER')


# Main state (+ whether it still needs a person) -> what the node shows/keeps.
#   STAGED      on Main, clean, waiting for a second person to apply (NOT official)
#   QUARANTINED on Main, needs a person's review (flag, conflict, refused, retry)
#   APPLIED     in Main's official ledger
def map_main_state(state: str, review: list | None = None) -> str:
    state = str(state or '').upper()
    if state == 'STAGED':
        return 'QUARANTINED' if review else 'STAGED'
    return {'APPLIED': 'APPLIED', 'DISCARDED': 'DISCARDED', 'LOCAL_REJECTED': 'RECORDED',
            'REJECTED_ON_APPLY': 'QUARANTINED', 'RETRY': 'QUARANTINED', 'REFUSED': 'QUARANTINED'}.get(state, 'RETRY')


SYNC_LABELS = {'PENDING': 'Chỉ lưu trên máy (chưa gửi Main)', 'RETRY': 'Chưa gửi được, sẽ gửi lại',
               'STAGED': 'Đã gửi Main – chờ duyệt (CHƯA chính thức)',
               'QUARANTINED': 'Đã gửi Main – cần người xem xét (CHƯA chính thức)',
               'APPLIED': 'Đã áp dụng chính thức trên Main', 'DISCARDED': 'Main đã huỷ (có lý do)',
               'RECORDED': 'Bị từ chối tại máy, chỉ lưu vết'}


class StandbyError(Exception):
    def __init__(self, code: str, http: int = 409, detail: str = ''):
        super().__init__(detail or code)
        self.code, self.http, self.detail = code, http, detail


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


class HttpClient:
    """Tiny JSON client; replaced by a fake in tests."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def request(self, method: str, path: str, body: Any = None, *, auth: bool = True,
                timeout: float | None = None) -> tuple[int, Any]:
        if not self.cfg.main_base_url:
            raise StandbyError('MAIN_URL_NOT_CONFIGURED', 503)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.cfg.main_base_url.rstrip('/') + path, data=data, method=method)
        req.add_header('Accept', 'application/json')
        if data is not None:
            req.add_header('Content-Type', 'application/json')
        if auth:
            req.add_header('Authorization', 'Bearer ' + self.cfg.node_token())
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.cfg.main_probe_timeout_s) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw) if raw else {}
            except ValueError:
                return exc.code, {'raw': raw[:200].decode('utf-8', 'replace')}


def verify_pin(pin: str, kdf: dict) -> bool:
    if not kdf or kdf.get('alg') != 'pbkdf2_sha256':
        return False
    try:
        got = hashlib.pbkdf2_hmac('sha256', str(pin or '').encode('utf-8'), bytes.fromhex(kdf['salt']),
                                  int(kdf['iterations']))
        return hmac.compare_digest(got.hex(), str(kdf['hash']))
    except (KeyError, ValueError, TypeError):
        return False


class StandbyService:
    def __init__(self, cfg: Config, journal: Journal | None = None, *, http: HttpClient | None = None,
                 clock: Callable[[], float] = time.time):
        self.cfg = cfg
        self.clock = clock
        self.journal = journal or Journal(cfg.db_path, min_free_mb=cfg.min_free_mb, clock=clock)
        self.http = http or HttpClient(cfg)
        self._snapshot: Snapshot | None = None
        self.last_snapshot_error = ''
        self.last_backup: dict = {}

    # ---------------------------------------------------------------- snapshot
    def snapshot(self) -> Snapshot | None:
        row = self.journal.latest_snapshot()
        if not row:
            return None
        if self._snapshot is None or self._snapshot.version != row['version']:
            self._snapshot = Snapshot(json.loads(row['doc']), row['received_at'])
        return self._snapshot

    def accept_snapshot(self, doc: dict) -> dict:
        raw_sha = hashlib.sha256(canonical(doc)).hexdigest()
        current = self.snapshot()
        try:
            verify(doc, trusted_keys=self.cfg.trusted_keys, revoked_key_ids=self.cfg.revoked_key_ids,
                   site_id=self.cfg.site_id, node_id=self.cfg.node_id,
                   current_version=current.version if current else 0, now=self.clock())
        except SnapshotRejected as exc:
            if exc.code == 'VERSION_NOT_NEWER' and current and int(doc.get('version') or 0) == current.version:
                return {'accepted': False, 'code': 'UNCHANGED', 'version': current.version}
            self.journal.quarantine_snapshot(exc.code, str(exc), raw_sha)
            self.last_snapshot_error = exc.code
            return {'accepted': False, 'code': exc.code}
        self.journal.store_snapshot(doc, raw_sha)
        self.last_snapshot_error = ''
        return {'accepted': True, 'version': int(doc['version'])}

    def refresh_snapshot(self) -> dict:
        """NORMAL-mode cache refresh: one read-only GET; never writes to Main."""
        try:
            status, body = self.http.request('GET', '/api/standby/v1/snapshot', timeout=30)
        except (OSError, StandbyError) as exc:
            self.last_snapshot_error = 'FETCH_FAILED'
            return {'accepted': False, 'code': 'FETCH_FAILED', 'detail': str(exc)[:200]}
        if status != 200:
            self.last_snapshot_error = f'HTTP_{status}'
            return {'accepted': False, 'code': f'HTTP_{status}'}
        return self.accept_snapshot(body)

    def probe_main(self) -> dict:
        """Is Main able to take floor writes right now? Read-only."""
        try:
            status, body = self.http.request('GET', '/api/system/ready', auth=False)
        except (OSError, StandbyError) as exc:
            return {'reachable': False, 'ready': False, 'detail': type(exc).__name__}
        ready = status == 200 and str((body or {}).get('status') or '') == 'ready'
        return {'reachable': True, 'ready': ready, 'http': status, 'status': (body or {}).get('status')}

    # -------------------------------------------------------------- activation
    def _pin_failures(self, username: str) -> int:
        since = self.clock() - PIN_FAILURE_WINDOW_S
        rows = self.journal.q("SELECT detail FROM audit WHERE action='ACTIVATION_DENIED' AND at>=?", (since,))
        return sum(1 for r in rows if json.loads(r['detail']).get('username') == username
                   and json.loads(r['detail']).get('code') == 'PIN_INVALID')

    def _deny(self, username: str, code: str, http: int = 403):
        self.journal.audit(username or 'unknown', 'ACTIVATION_DENIED', {'username': username, 'code': code},
                           check_space=False)
        raise StandbyError(code, http)

    def _authorise(self, snap: Snapshot | None, username: str, pin: str) -> dict:
        """Supervisor/manager/admin + own PIN, from the signed snapshot; 5 failures lock 15 min."""
        if self._pin_failures(username) >= PIN_FAILURES_MAX:
            self._deny(username, 'ACTIVATOR_LOCKED', 429)
        act = snap.activators.get(username) if snap else None
        if not act or username in snap.revoked_activators or act.get('role') not in self.cfg.activator_roles:
            self._deny(username, 'ACTIVATOR_NOT_AUTHORISED')
        if not verify_pin(pin, act.get('pin_kdf') or {}):
            self._deny(username, 'PIN_INVALID')
        return act

    def drain(self, *, station_code: str, username: str, pin: str, reason: str) -> dict:
        """Stop NEW work on the station (FINISH of open sessions still allowed).
        The station freezes by itself when its last open session finishes."""
        username, station_code, reason = (str(x or '').strip() for x in (username, station_code, reason))
        username = username.lower()
        if not station_code or not username or len(reason) < 5:
            raise StandbyError('DRAIN_FIELDS_REQUIRED', 400, 'station_code, username, pin, reason (>=5 chars)')
        act = self.journal.open_activation(station_code)
        if not act:
            raise StandbyError('NOT_IN_EMERGENCY', 409)
        self._authorise(self.snapshot(), username, pin)
        if act['status'] != 'ACTIVE':
            raise StandbyError('NOT_ACTIVE', 409, f"station is {act['status']}")
        return {'station_code': station_code, **self.journal.begin_drain(station_code, username, reason)}

    def freeze(self, *, station_code: str, username: str, pin: str, reason: str) -> dict:
        """DRAINING with sessions nobody can finish here: freeze anyway. Those
        sessions are carried over (their START is applied, then finished on Main)."""
        username, station_code, reason = (str(x or '').strip() for x in (username, station_code, reason))
        username = username.lower()
        if not station_code or not username or len(reason) < 5:
            raise StandbyError('FREEZE_FIELDS_REQUIRED', 400, 'station_code, username, pin, reason (>=5 chars)')
        act = self.journal.open_activation(station_code)
        if not act or act['status'] != 'DRAINING':
            raise StandbyError('NOT_DRAINING', 409, 'drain the station first')
        self._authorise(self.snapshot(), username, pin)
        return {'station_code': station_code, **self.journal.force_freeze(station_code, username, reason)}

    SECOND_PATHS = ('PHONE_4G', 'OTHER_DEVICE', 'ADMIN_CONFIRMED')

    def activate(self, *, station_code: str, username: str, pin: str, reason: str,
                 partition_override: bool = False, second_path: str | None = None,
                 second_path_note: str = '') -> dict:
        username = str(username or '').strip().lower()
        station_code = str(station_code or '').strip()
        reason = str(reason or '').strip()
        if not station_code or not username or len(reason) < 5:
            raise StandbyError('ACTIVATION_FIELDS_REQUIRED', 400, 'station_code, username, pin, reason (>=5 chars)')
        second_path = str(second_path or '').strip().upper()
        second_path_note = str(second_path_note or '').strip()[:300]
        if self.cfg.require_second_path and (second_path not in self.SECOND_PATHS or len(second_path_note) < 3):
            # F5: this node's own probe is not proof (a local NIC/WAN fault looks the same). Fail closed.
            raise StandbyError('SECOND_PATH_UNVERIFIED', 409,
                               'record how Main was checked from a second path: second_path in '
                               f'{list(self.SECOND_PATHS)} + second_path_note (>=3 chars)')
        if self.journal.read_only_reason:
            raise StandbyError('JOURNAL_READ_ONLY', 503, self.journal.read_only_reason)
        snap = self.snapshot()
        if snap is None or snap.age_state(self.clock(), self.cfg.max_soft_age_s, self.cfg.max_hard_age_s) == 'EXPIRED':
            self._deny(username, 'SNAPSHOT_EXPIRED', 409)
        act = self._authorise(snap, username, pin)
        if self.journal.open_activation(station_code):
            raise StandbyError('ALREADY_ACTIVE', 409, 'one writer per station: this station is already in EMERGENCY')
        probe = self.probe_main()
        probe['second_path'] = ({'path': second_path, 'note': second_path_note} if second_path
                                else {'path': 'NOT_REQUIRED_BY_CONFIG'})
        mode = 'CONFIRMED'
        if probe.get('ready'):
            if not partition_override:
                self._deny(username, 'MAIN_REACHABLE', 409)
            if act.get('role') != 'admin':
                self._deny(username, 'OVERRIDE_REQUIRES_ADMIN')
            mode = 'PROVISIONAL_ONLY'         # Main looks alive: possible partition, nothing auto-counts
        grant = snap.grants.get(station_code)
        now = self.clock()
        ownership, epoch = 'UNVERIFIED', 0
        valid_until = ts(grant.get('valid_until')) if grant else None
        if (grant and str(grant.get('node_id')) == self.cfg.node_id and not grant.get('revoked')
                and valid_until is not None and valid_until > now):
            ownership, epoch = 'VERIFIED', int(grant['epoch'])
        row = {'station_code': station_code, 'node_id': self.cfg.node_id, 'epoch': epoch, 'ownership': ownership,
               'mode': mode, 'activated_by': username, 'activator_role': act.get('role'), 'reason': reason[:500],
               'main_probe': json.dumps(probe, sort_keys=True), 'snapshot_version': snap.version}
        try:
            aid = self.journal.create_activation(row, {'station_code': station_code, 'ownership': ownership,
                                                       'epoch': epoch, 'mode': mode, 'probe': probe})
        except JournalReadOnly as exc:
            raise StandbyError('JOURNAL_READ_ONLY', 503, exc.reason) from exc
        return {'activation_id': aid, **row, 'main_probe': probe}

    # ------------------------------------------------------------------ events
    @staticmethod
    def _payload_hash(body: dict) -> str:
        keys = ('event_id', 'event_type', 'station_code', 'employee_qr', 'operation_qr', 'local_session_key',
                'good_qty', 'defect_qty', 'rework_qty', 'source', 'client_time')
        doc = {k: body.get(k) for k in keys}
        if body.get('prior_unknown'):
            doc['prior_unknown'] = True          # only when set: older event hashes stay valid
        return hashlib.sha256(canonical(doc)).hexdigest()

    @staticmethod
    def _public(row: dict, duplicate: bool = False) -> dict:
        return {'event_id': row['event_id'], 'seq': row['seq'], 'status': row['status'],
                'reasons': json.loads(row['reasons']), 'session_key': row['session_key'],
                'employee_id': row['employee_id'], 'operation_id': row['operation_id'],
                'received_at': iso(row['received_at']), 'duplicate': duplicate, 'committed': True}

    def record_event(self, body: dict) -> dict:
        event_id = str(body.get('event_id') or '').strip()
        try:
            event_id = str(uuid.UUID(event_id))
        except ValueError:
            raise StandbyError('EVENT_ID_UUID_REQUIRED', 400) from None
        body = {**body, 'event_id': event_id, 'event_type': str(body.get('event_type') or '').upper(),
                'source': str(body.get('source') or 'MANUAL').upper()}
        if body['source'] not in SOURCES:
            raise StandbyError('SOURCE_INVALID', 400)
        payload_hash = self._payload_hash(body)
        with self.journal.lock:
            existing = self.journal.get_event(event_id)
            if existing:
                if existing['payload_hash'] != payload_hash:
                    raise StandbyError('IDEMPOTENCY_PAYLOAD_CONFLICT', 409)
                return self._public(existing, duplicate=True)    # lost-ACK resend: same answer
            station = str(body.get('station_code') or '').strip()
            activation = self.journal.open_activation(station)
            if not activation:
                raise StandbyError('STANDBY_NOT_ACTIVE', 409, 'normal mode: use the main kiosk; standby takes no writes')
            if activation['status'] == 'DRAINING' and body['event_type'] == 'START':
                raise StandbyError('DRAINING_NO_NEW_START', 409, 'station is draining: finish open work only')
            if activation['status'] not in ('ACTIVE', 'DRAINING'):
                raise StandbyError('STANDBY_NOT_ACTIVE', 409, f"station is {activation['status']}: no new events")
            if self.journal.read_only_reason:
                raise StandbyError('JOURNAL_READ_ONLY', 507, self.journal.read_only_reason)
            snap = self.snapshot()
            d = decide(body, snapshot=snap, activation=self._grant_view(activation, snap),
                       open_local=self.journal.open_local_sessions(station), now=self.clock(),
                       max_soft_age_s=self.cfg.max_soft_age_s, max_hard_age_s=self.cfg.max_hard_age_s,
                       unknown_prior_window_s=self.cfg.unknown_prior_window_s)
            evidence = {'employee_qr_sha256': qr_hash(body.get('employee_qr')) if body.get('employee_qr') else '',
                        'operation_qr_sha256': qr_hash(body.get('operation_qr')) if body.get('operation_qr') else '',
                        'snapshot_version': snap.version if snap else 0}
            row = {'event_id': event_id, 'payload_hash': payload_hash, 'activation_id': activation['id'],
                   'station_code': station, 'event_type': body['event_type'], 'session_key': d.session_key,
                   'employee_id': d.employee_id, 'operation_id': d.operation_id,
                   'good_qty': body.get('good_qty') if body['event_type'] == 'FINISH' else 0,
                   'defect_qty': body.get('defect_qty') if body['event_type'] == 'FINISH' else 0,
                   'rework_qty': body.get('rework_qty') if body['event_type'] == 'FINISH' else 0,
                   'source': body['source'], 'client_time': str(body.get('client_time') or '')[:40],
                   'status': d.status, 'reasons': d.reasons, 'evidence': evidence}
            if d.status == 'REJECTED':
                # A refusal is audited but stored as an event too, so the
                # kiosk's resend gets the same answer and Main sees it.
                row['good_qty'] = row['defect_qty'] = row['rework_qty'] = 0
            try:
                stored = self.journal.append_event(row, actor='kiosk:' + station)
            except JournalReadOnly as exc:
                raise StandbyError('JOURNAL_READ_ONLY', 507, exc.reason) from exc
            return self._public(stored)

    def _grant_view(self, activation: dict, snap: Snapshot | None) -> dict:
        """The station grant is checked again for EVERY event, not only at activation: Main fences an
        event received after the grant's valid_until (or after a revoke the node has since learned), so
        such an event can never be CONFIRMED_LOCAL here. A grant that runs out during a long outage
        therefore turns new events PROVISIONAL (GRANT_EXPIRED) instead of silently counting them."""
        if activation.get('ownership') != 'VERIFIED':
            return activation
        grant = snap.grants.get(str(activation.get('station_code'))) if snap else None
        valid_until = ts(grant.get('valid_until')) if grant else None
        if (grant and str(grant.get('node_id')) == self.cfg.node_id and not grant.get('revoked')
                and int(grant.get('epoch') or 0) == int(activation.get('epoch') or 0)
                and valid_until is not None and valid_until > self.clock()):
            return activation
        return {**activation, 'ownership': 'GRANT_EXPIRED'}

    # ------------------------------------------------------------ import/sync
    def _import_item(self, ev: dict) -> dict:
        act = self.journal.q1('SELECT * FROM activations WHERE id=?', (ev['activation_id'],))
        return {'event_id': ev['event_id'], 'seq': ev['seq'], 'payload_hash': ev['payload_hash'],
                'row_hash': ev['row_hash'], 'station_code': ev['station_code'], 'epoch': act['epoch'],
                'activation': {'id': act['id'], 'activated_by': act['activated_by'], 'role': act['activator_role'],
                               'activated_at': iso(act['activated_at']), 'ownership': act['ownership'],
                               'mode': act['mode'], 'snapshot_version': act['snapshot_version'],
                               'main_probe': json.loads(act['main_probe'])},
                'event_type': ev['event_type'], 'session_key': ev['session_key'],
                'employee_id': ev['employee_id'], 'operation_id': ev['operation_id'],
                'good_qty': ev['good_qty'], 'defect_qty': ev['defect_qty'], 'rework_qty': ev['rework_qty'],
                'source': ev['source'], 'received_at': iso(ev['received_at']), 'client_time': ev['client_time'],
                'local_status': ev['status'], 'reasons': json.loads(ev['reasons']),
                'evidence': json.loads(ev['evidence'])}

    def upload_once(self) -> dict:
        """Send the next batch to Main's idempotent import API.

        A timeout is NOT evidence the batch was not committed: rows stay
        PENDING/RETRY and the identical batch is resent; Main answers a replay
        with the original per-event result.
        """
        batch = self.journal.pending_upload(IMPORT_BATCH)
        if not batch:
            return {'sent': 0}
        items = [self._import_item(ev) for ev in batch]
        try:
            status, body = self.http.request('POST', '/api/standby/v1/import',
                                             {'node_id': self.cfg.node_id, 'events': items}, timeout=60)
        except (OSError, StandbyError) as exc:
            return {'sent': len(items), 'error': 'NO_RESPONSE', 'detail': type(exc).__name__}
        if status != 200:
            return {'sent': len(items), 'error': f'HTTP_{status}', 'body': body}
        results = []
        for r in body.get('results') or []:
            results.append((r['event_id'], map_main_state(r.get('state'), r.get('review')), r))
        self.journal.mark_synced(results)
        return {'sent': len(items), 'results': len(results)}

    def refresh_sync_states(self) -> dict:
        """Read Main's ledger (read-only GET) so the node shows what really
        happened: still staged, applied officially, or discarded."""
        after, changed = 0, 0
        while True:
            try:
                status, body = self.http.request('GET', f'/api/standby/v1/ledger?after_seq={after}&limit=500')
            except (OSError, StandbyError) as exc:
                return {'ok': False, 'error': 'NO_RESPONSE', 'detail': type(exc).__name__, 'changed': changed}
            if status != 200:
                return {'ok': False, 'error': f'HTTP_{status}', 'changed': changed}
            items = body.get('items') or []
            if not items:
                return {'ok': True, 'changed': changed}
            updates = []
            for it in items:
                local = self.journal.get_event(str(it['event_id']))
                new = map_main_state(it.get('state'), it.get('review_reasons'))
                # PENDING/RETRY are resent instead: the import reply is the authoritative answer.
                if local and local['sync_state'] != new and local['sync_state'] not in ('PENDING', 'RETRY'):
                    updates.append((local['event_id'], new, {**json.loads(local['sync_result'] or '{}'), 'main': it}))
            if updates:
                self.journal.mark_synced(updates)
                changed += len(updates)
            after = max(int(it['seq']) for it in items)

    def upload_all(self, max_rounds: int = 1000) -> dict:
        total = 0
        for _ in range(max_rounds):
            out = self.upload_once()
            if out.get('error'):
                return {**out, 'total_sent': total}
            if not out.get('sent'):
                return {**out, 'total_sent': total, 'ledger': self.refresh_sync_states()}
            total += out['sent']
            if all(e['sync_state'] == 'RETRY' for e in self.journal.pending_upload(IMPORT_BATCH)) and \
                    self.journal.pending_upload(IMPORT_BATCH):
                return {'total_sent': total, 'stopped': 'ONLY_RETRY_LEFT'}
        return {'total_sent': total}

    def reconcile(self, upto: int | None = None) -> dict:
        """Compare Main's ledger with the journal: the whole journal, or only up
        to a frozen high-water mark (other stations may still be writing)."""
        query = f'/api/standby/v1/reconcile?node_id={self.cfg.node_id}' + (f'&upto={int(upto)}' if upto is not None else '')
        try:
            status, body = self.http.request('GET', query)
        except (OSError, StandbyError) as exc:
            return {'ok': False, 'error': 'NO_RESPONSE', 'detail': type(exc).__name__}
        if upto is None:
            local = self.journal.counts()
            local_hash = self.journal.digest()
        else:
            local = self.journal.counts_upto(upto)
            local_hash = local['row_hash']
        if status != 200:
            return {'ok': False, 'http': status, 'local': local}
        match = (int(body.get('max_seq') or 0) == local['max_seq'] and int(body.get('count') or 0) == local['count']
                 and not body.get('missing_seqs') and body.get('last_row_hash') == local_hash)
        self.refresh_sync_states()
        return {'ok': match, 'main': body, 'local': local}

    def request_handback(self, station_code: str, actor: str) -> dict:
        act = self.journal.open_activation(station_code)
        if not act:
            raise StandbyError('NOT_IN_EMERGENCY', 409)
        if act['status'] in ('ACTIVE', 'DRAINING'):
            raise StandbyError('NOT_FROZEN', 409, 'drain the station (and let it freeze) before asking for handback')
        if act['status'] == 'HANDBACK_REQUESTED':
            return {'handback_id': act['handback_id'], 'state': 'PENDING', 'existing': True}
        hwm = int(act['hwm_seq'] or 0)
        rec = self.reconcile(upto=hwm)
        if not rec.get('ok'):
            raise StandbyError('RECONCILE_MISMATCH', 409, json.dumps(rec, default=str)[:500])
        status, body = self.http.request('POST', '/api/standby/v1/handback', {
            'node_id': self.cfg.node_id, 'station_code': station_code, 'activation_id': act['id'],
            'epoch': act['epoch'], 'frozen': True, 'max_seq': hwm, 'count': rec['local']['count'],
            'last_row_hash': act['hwm_hash'], 'activated_by': act['activated_by'], 'requested_by': actor})
        if status not in (200, 201):
            raise StandbyError('HANDBACK_REQUEST_FAILED', 502, json.dumps(body)[:300])
        # Writes stop now: the station is going back to Main, no new local events.
        self.journal.set_activation_status(act['id'], 'HANDBACK_REQUESTED', actor,
                                           {'handback_id': body.get('handback_id')}, handback_id=str(body.get('handback_id')))
        return body

    def poll_handback(self, station_code: str) -> dict:
        act = self.journal.open_activation(station_code)
        if not act or act['status'] != 'HANDBACK_REQUESTED':
            raise StandbyError('NO_HANDBACK_PENDING', 409)
        try:
            status, body = self.http.request('GET', f"/api/standby/v1/handback/{act['handback_id']}")
        except (OSError, StandbyError) as exc:
            return {'state': 'UNKNOWN', 'detail': type(exc).__name__}
        if status != 200:
            return {'state': 'UNKNOWN', 'http': status}
        if body.get('state') == 'REJECTED':
            # Back to FROZEN: decide what Main asks for, then request again. No failback.
            self.journal.set_activation_status(act['id'], 'FROZEN', 'main', {'handback_rejected': act['handback_id'],
                                                                            'note': str(body.get('note') or '')[:300]})
            return {'state': 'REJECTED', 'note': body.get('note') or '', 'mode': 'FROZEN'}
        if body.get('state') != 'APPROVED':
            return {'state': body.get('state')}
        receipt = body.get('receipt') or {}
        if not self._receipt_ok(receipt, act):
            return {'state': 'RECEIPT_INVALID'}
        self.journal.set_activation_status(act['id'], 'CLOSED', 'main:' + str(receipt.get('approved_by')),
                                           {'receipt_sha256': hashlib.sha256(canonical(receipt)).hexdigest()})
        return {'state': 'APPROVED', 'station_code': station_code, 'mode': 'NORMAL'}

    def _receipt_ok(self, receipt: dict, act: dict) -> bool:
        pub = self.cfg.trusted_keys.get(str(receipt.get('key_id') or ''))
        if not pub or receipt.get('schema') != 'mesflow.standby_handback_receipt/1':
            return False
        try:
            sig = base64.b64decode(str(receipt.get('sig') or ''), validate=True)
        except ValueError:
            return False
        body = {k: v for k, v in receipt.items() if k != 'sig'}
        return (ed25519.verify(bytes.fromhex(pub), canonical(body), sig)
                and receipt.get('node_id') == self.cfg.node_id and receipt.get('station_code') == act['station_code']
                and str(receipt.get('handback_id')) == str(act['handback_id'])
                and int(receipt.get('max_seq') or 0) == int(act['hwm_seq'] or 0)
                and receipt.get('last_row_hash') == act['hwm_hash'] == self.journal.row_hash_at(act['hwm_seq'] or 0))

    # ------------------------------------------------------------------ status
    def mode(self, station_code: str) -> str:
        act = self.journal.open_activation(station_code)
        return 'NORMAL' if not act else ('EMERGENCY' if act['status'] == 'ACTIVE' else act['status'])

    def status(self) -> dict:
        snap = self.snapshot()
        now = self.clock()
        acts = [a for a in self.journal.activations() if a['status'] != 'CLOSED']
        return {
            'node_id': self.cfg.node_id, 'now': iso(now),
            'journal': {'read_only_reason': self.journal.read_only_reason, 'free_mb': round(self.journal.free_mb(), 1),
                        'min_free_mb': self.cfg.min_free_mb, 'digest': self.journal.digest(), **self.journal.counts()},
            'snapshot': None if not snap else {
                'version': snap.version, 'issued_at': iso(snap.issued_at),
                'age_s': int(now - snap.issued_at),
                'state': snap.age_state(now, self.cfg.max_soft_age_s, self.cfg.max_hard_age_s),
                'employees': len(snap.employees), 'operations': len(snap.operations),
                'stations_granted': sorted(snap.grants)},
            'last_snapshot_error': self.last_snapshot_error,
            'stations': [{'station_code': a['station_code'], 'mode': 'EMERGENCY' if a['status'] == 'ACTIVE' else a['status'],
                          'ownership': a['ownership'], 'epoch': a['epoch'], 'activation_mode': a['mode'],
                          'activated_by': a['activated_by'], 'activated_at': iso(a['activated_at']),
                          'grant_valid_until': ((snap.grants.get(a['station_code']) or {}).get('valid_until') if snap else None),
                          'hwm_seq': a['hwm_seq'], 'carried_over': json.loads(a['carried_over'] or '[]'),
                          'open_sessions': len(self.journal.open_local_sessions(a['station_code']))} for a in acts],
            'sync': {state: {'count': n, 'label': SYNC_LABELS.get(state, state)}
                     for state, n in self.journal.counts()['by_sync_state'].items()},
            'official_note': 'Chỉ APPLIED là sản lượng chính thức trên Main; STAGED/QUARANTINED vẫn là dữ liệu tạm.',
            'last_backup': self.last_backup,
        }

    def open_sessions(self, station_code: str) -> list[dict]:
        snap = self.snapshot()
        out = []
        for key, r in self.journal.open_local_sessions(station_code).items():
            emp = (snap.employees.get(r['employee_id']) if snap and r['employee_id'] else None) or {}
            op = (snap.operations.get(r['operation_id']) if snap and r['operation_id'] else None) or {}
            out.append({'session_key': key, 'status': r['status'], 'employee_id': r['employee_id'],
                        'employee_name': emp.get('name', ''), 'employee_no': emp.get('employee_no', ''),
                        'operation_id': r['operation_id'], 'operation_code': op.get('code', ''),
                        'started_at': iso(r['received_at'])})
        return out

    def backup(self) -> dict:
        if not self.cfg.backup_dir:
            raise StandbyError('BACKUP_DIR_NOT_CONFIGURED', 400)
        target = self.cfg.backup_dir / f'standby-{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")}.sqlite3'
        self.last_backup = self.journal.backup_to(target)
        return self.last_backup
