"""Loopback HTTP server: local kiosk page + /standby/v1 API (stdlib only)."""
from __future__ import annotations

import json
import logging
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .service import StandbyError, StandbyService

WEB_ROOT = Path(__file__).resolve().parent.parent / 'web'
LOG = logging.getLogger('mesflow_standby')
MAX_BODY = 64 * 1024
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self'; "
       "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def make_handler(service: StandbyService, port: int):
    allowed_origins = {f'http://127.0.0.1:{port}', f'http://localhost:{port}', f'http://[::1]:{port}'}

    class Handler(BaseHTTPRequestHandler):
        server_version = 'mesflow-standby'
        sys_version = ''

        def log_message(self, fmt, *args):  # route to logging, never print bodies
            LOG.info('%s %s', self.address_string(), fmt % args)

        def _send(self, code: int, payload, ctype='application/json; charset=utf-8'):
            body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', CSP)
            self.send_header('Permissions-Policy', 'camera=(self), microphone=()')
            self.end_headers()
            self.wfile.write(body)

        def _err(self, exc: StandbyError):
            self._send(exc.http, {'ok': False, 'code': exc.code, 'detail': exc.detail})

        def _loopback(self) -> bool:
            return self.client_address[0] in ('127.0.0.1', '::1', '::ffff:127.0.0.1')

        def _write_guard(self) -> dict:
            """Writes: loopback + JSON + custom header + same origin (CSRF/DNS-rebinding guard)."""
            if not self._loopback():
                raise StandbyError('LOOPBACK_ONLY', 403)
            host = (self.headers.get('Host') or '').lower()
            if host not in {o.split('//', 1)[1] for o in allowed_origins}:
                raise StandbyError('HOST_NOT_ALLOWED', 403)
            origin = self.headers.get('Origin')
            if origin and origin not in allowed_origins:
                raise StandbyError('CROSS_ORIGIN', 403)
            if (self.headers.get('Sec-Fetch-Site') or 'same-origin') not in ('same-origin', 'none'):
                raise StandbyError('CROSS_SITE', 403)
            if self.headers.get('X-Standby-Client') != 'kiosk':
                raise StandbyError('CLIENT_HEADER_REQUIRED', 403)
            if not (self.headers.get('Content-Type') or '').startswith('application/json'):
                raise StandbyError('JSON_REQUIRED', 415)
            length = int(self.headers.get('Content-Length') or 0)
            if length > MAX_BODY:
                raise StandbyError('BODY_TOO_LARGE', 413)
            try:
                body = json.loads(self.rfile.read(length) or b'{}')
            except ValueError:
                raise StandbyError('JSON_INVALID', 400) from None
            if not isinstance(body, dict):
                raise StandbyError('JSON_OBJECT_REQUIRED', 400)
            return body

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if not self._loopback():
                    raise StandbyError('LOOPBACK_ONLY', 403)
                if url.path == '/standby/v1/health':
                    st = service.status()
                    ok = not st['journal']['read_only_reason']
                    return self._send(200 if ok else 503, {'ok': ok, 'read_only_reason': st['journal']['read_only_reason'],
                                                           'stations': st['stations'], 'snapshot': st['snapshot']})
                if url.path == '/standby/v1/status':
                    return self._send(200, service.status())
                if url.path == '/standby/v1/sessions':
                    return self._send(200, {'items': service.open_sessions(q.get('station_code', ''))})
                if url.path == '/standby/v1/mode':
                    return self._send(200, {'station_code': q.get('station_code', ''),
                                            'mode': service.mode(q.get('station_code', ''))})
                return self._static(url.path)
            except StandbyError as exc:
                return self._err(exc)

        def _static(self, path: str):
            rel = 'index.html' if path in ('/', '/kiosk', '/kiosk/') else path.lstrip('/')
            target = (WEB_ROOT / rel).resolve()
            if WEB_ROOT.resolve() not in target.parents or not target.is_file():
                return self._send(404, {'ok': False, 'code': 'NOT_FOUND'})
            ctype = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
            if ctype.startswith('text/') or ctype.endswith('javascript'):
                ctype += '; charset=utf-8'
            return self._send(200, target.read_bytes(), ctype)

        def do_POST(self):  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._write_guard()
                if path == '/standby/v1/events':
                    return self._send(200, {'ok': True, **service.record_event(body)})
                if path == '/standby/v1/emergency/activate':
                    return self._send(200, {'ok': True, **service.activate(
                        station_code=body.get('station_code'), username=body.get('username'), pin=body.get('pin'),
                        reason=body.get('reason'), partition_override=bool(body.get('partition_override')),
                        second_path=body.get('second_path'), second_path_note=body.get('second_path_note') or '')})
                if path in ('/standby/v1/emergency/drain', '/standby/v1/emergency/freeze'):
                    fn = service.drain if path.endswith('drain') else service.freeze
                    return self._send(200, {'ok': True, **fn(station_code=body.get('station_code'),
                                                             username=body.get('username'), pin=body.get('pin'),
                                                             reason=body.get('reason'))})
                if path == '/standby/v1/sync/ledger':
                    return self._send(200, service.refresh_sync_states())
                if path == '/standby/v1/snapshot/refresh':
                    return self._send(200, service.refresh_snapshot())
                if path == '/standby/v1/sync/upload':
                    return self._send(200, service.upload_all())
                if path == '/standby/v1/sync/reconcile':
                    return self._send(200, service.reconcile())
                if path == '/standby/v1/handback/request':
                    return self._send(200, service.request_handback(str(body.get('station_code') or ''),
                                                                    str(body.get('actor') or 'operator')))
                if path == '/standby/v1/handback/poll':
                    return self._send(200, service.poll_handback(str(body.get('station_code') or '')))
                if path == '/standby/v1/backup':
                    return self._send(200, service.backup())
                return self._send(404, {'ok': False, 'code': 'NOT_FOUND'})
            except StandbyError as exc:
                return self._err(exc)

    return Handler


class Background(threading.Thread):
    """Normal mode: read-only snapshot refresh. Emergency: periodic local backup."""

    def __init__(self, service: StandbyService):
        super().__init__(daemon=True, name='standby-background')
        self.service = service
        self.stop_event = threading.Event()

    def run(self):
        next_snap = next_backup = 0.0
        while not self.stop_event.is_set():
            now = time.time()
            try:
                if self.service.cfg.main_base_url and now >= next_snap:
                    self.service.refresh_snapshot()
                    next_snap = now + self.service.cfg.snapshot_poll_s
                emergency = any(s['mode'] != 'NORMAL' for s in self.service.status()['stations'])
                if emergency and self.service.cfg.backup_dir and now >= next_backup:
                    self.service.backup()
                    next_backup = now + self.service.cfg.backup_interval_s
            except Exception:  # noqa: BLE001 - keep the loop alive, log only
                LOG.exception('background task failed')
            self.stop_event.wait(5)


def serve(service: StandbyService, *, background: bool = True) -> ThreadingHTTPServer:
    cfg = service.cfg
    httpd = ThreadingHTTPServer((cfg.bind_host, cfg.port), make_handler(service, cfg.port))
    httpd.daemon_threads = True
    if background:
        Background(service).start()
    return httpd
