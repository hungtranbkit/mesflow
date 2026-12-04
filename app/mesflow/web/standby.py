"""/api/standby/v1/* -- Local Standby (ADR-002). 404 unless MESFLOW_STANDBY_ENABLED=1.

Node routes authenticate with the node's bearer token (issued once by an
admin, stored as SHA-256). Admin routes need an admin session plus the
same-origin JSON guard used by kiosk management. Nothing here changes the
normal online kiosk path.
"""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, request, session

from mesflow.db.repositories.base import ConflictError, NotFoundError
from mesflow.db.repositories.standby import FourEyesError, StandbyRepository, enabled
from mesflow.web.auth import roles_required

bp = Blueprint('standby', __name__, url_prefix='/api/standby/v1')


@bp.before_request
def _flag():
    if not enabled():
        abort(404)


def _node() -> dict:
    auth = str(request.headers.get('Authorization') or '')
    token = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
    node = StandbyRepository().node_for_token(token)
    if not node:
        abort(401)
    return node


def _guard():
    from mesflow.web.execution import _require_same_origin_json
    _require_same_origin_json()


def _fail(exc: Exception):
    code = (404 if isinstance(exc, NotFoundError) else 409 if isinstance(exc, ConflictError)
            else 403 if isinstance(exc, FourEyesError) else 400)
    return jsonify(ok=False, error=type(exc).__name__, message=str(exc)), code


def _actor() -> str:
    return str(session.get('username') or 'unknown')


def _role() -> str:
    return str(session.get('role') or '').strip().lower()


DECISION_ERRORS = (ValueError, ConflictError, NotFoundError, FourEyesError)


# ----------------------------------------------------------------- node API
@bp.get('/snapshot')
def snapshot():
    node = _node()
    return jsonify(StandbyRepository().snapshot(node['node_id']))


@bp.post('/import')
def import_events():
    node = _node()
    body = request.get_json(silent=True) or {}
    if str(body.get('node_id') or '') != node['node_id']:
        return jsonify(ok=False, error='NODE_MISMATCH'), 403
    try:
        return jsonify(ok=True, results=StandbyRepository().import_events(node['node_id'], list(body.get('events') or [])))
    except (ValueError, ConflictError, NotFoundError) as exc:
        return _fail(exc)


@bp.get('/reconcile')
def reconcile():
    node = _node()
    upto = request.args.get('upto', type=int)
    return jsonify(StandbyRepository().reconcile(node['node_id'], upto=upto))


@bp.get('/ledger')
def ledger():
    """The node learns what Main did with its events (STAGED/APPLIED/...)."""
    node = _node()
    return jsonify(ok=True, items=StandbyRepository().ledger(node['node_id'], request.args.get('after_seq', 0, type=int),
                                                             request.args.get('limit', 500, type=int)))


@bp.post('/handback')
def request_handback():
    node = _node()
    body = request.get_json(silent=True) or {}
    try:
        out = StandbyRepository().request_handback(node['node_id'], body)
    except ConflictError as exc:
        return _fail(exc)
    return jsonify(out), 200 if out.get('existing') else 201


@bp.get('/handback/<handback_id>')
def handback_status(handback_id):
    node = _node()
    try:
        return jsonify(StandbyRepository().handback(handback_id, node['node_id']))
    except NotFoundError as exc:
        return _fail(exc)


# ---------------------------------------------------------------- admin API
@bp.post('/admin/nodes')
@roles_required('admin')
def create_node():
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        out = StandbyRepository().create_node(str(body.get('node_id') or ''), str(body.get('name') or ''), _actor())
    except Exception as exc:  # noqa: BLE001 - bad id / duplicate -> 400 with reason
        return jsonify(ok=False, error=type(exc).__name__, message=str(exc)[:200]), 400
    return jsonify(ok=True, node=out), 201


@bp.post('/admin/nodes/<node_id>/revoke')
@roles_required('admin')
def revoke_node(node_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, **StandbyRepository().revoke_node(node_id, _actor(), str(body.get('reason') or '')))
    except NotFoundError as exc:
        return _fail(exc)


@bp.post('/admin/grants')
@roles_required('admin')
def grant():
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        g = StandbyRepository().grant_station(str(body.get('node_id') or ''), int(body.get('station_id') or 0),
                                              _actor(), int(body.get('days') or 30))
    except (ValueError, ConflictError, NotFoundError) as exc:
        return _fail(exc)
    return jsonify(ok=True, grant=g), 201


@bp.post('/admin/grants/<int:station_id>/revoke')
@roles_required('admin')
def revoke(station_id):
    _guard()
    body = request.get_json(silent=True) or {}
    g = StandbyRepository().revoke_grant(station_id, _actor(), str(body.get('reason') or 'admin revoke'))
    return jsonify(ok=bool(g), grant=g), 200 if g else 404


@bp.post('/activator-pin')
@roles_required('admin', 'manager', 'supervisor')
def activator_pin():
    """Self-service: a supervisor/manager/admin sets their OWN offline PIN."""
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        StandbyRepository().set_activator_pin(int(session['user_id']), str(body.get('pin') or ''))
    except ValueError as exc:
        return _fail(exc)
    return jsonify(ok=True)


@bp.get('/admin/quarantine')
@roles_required('admin', 'manager')
def quarantine():
    """Everything still waiting for a person: STAGED / RETRY / REJECTED_ON_APPLY."""
    return jsonify(ok=True, items=StandbyRepository().quarantined(request.args.get('node_id') or None))


@bp.get('/admin/incidents')
@roles_required('admin', 'manager')
def incidents():
    return jsonify(ok=True, items=StandbyRepository().incidents())


@bp.get('/admin/preview')
@roles_required('admin', 'manager')
def preview():
    ids = [x for x in str(request.args.get('event_ids') or '').split(',') if x.strip()]
    try:
        return jsonify(ok=True, **StandbyRepository().preview(str(request.args.get('node_id') or ''),
                                                             str(request.args.get('station_code') or ''),
                                                             str(request.args.get('action') or 'apply'), ids or None))
    except DECISION_ERRORS as exc:
        return _fail(exc)


@bp.post('/admin/decisions')
@roles_required('admin', 'manager')
def decisions():
    """Four-eyes batch decision on a previewed manifest (apply / retry / discard)."""
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, **StandbyRepository().decide(
            decision_id=str(body.get('decision_id') or ''), node_id=str(body.get('node_id') or ''),
            station_code=str(body.get('station_code') or ''), action=str(body.get('action') or ''),
            event_ids=list(body.get('event_ids') or []), manifest_sha256=str(body.get('manifest_sha256') or ''),
            note=str(body.get('note') or ''), actor=_actor(), actor_role=_role()))
    except DECISION_ERRORS as exc:
        return _fail(exc)


@bp.post('/admin/events/<event_id>/resolve')
@roles_required('admin', 'manager')
def resolve(event_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, item=StandbyRepository().resolve(
            event_id, str(body.get('action') or ''), _actor(), str(body.get('note') or ''), actor_role=_role(),
            decision_id=body.get('decision_id') or None, manifest_sha256=body.get('manifest_sha256') or None))
    except DECISION_ERRORS as exc:
        return _fail(exc)


@bp.get('/admin/handbacks')
@roles_required('admin', 'manager')
def handbacks():
    return jsonify(ok=True, items=StandbyRepository().list_handbacks())


@bp.get('/admin/reconcile/<node_id>')
@roles_required('admin', 'manager')
def admin_reconcile(node_id):
    return jsonify(ok=True, **StandbyRepository().reconcile(node_id, upto=request.args.get('upto', type=int)))


@bp.post('/admin/handbacks/<handback_id>/approve')
@roles_required('admin', 'manager')
def approve(handback_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, **StandbyRepository().approve_handback(handback_id, _actor(), str(body.get('note') or ''),
                                                                      actor_role=_role()))
    except DECISION_ERRORS as exc:
        return _fail(exc)


@bp.post('/admin/handbacks/<handback_id>/reject')
@roles_required('admin', 'manager')
def reject(handback_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, **StandbyRepository().reject_handback(handback_id, _actor(), str(body.get('note') or ''),
                                                                     actor_role=_role()))
    except DECISION_ERRORS as exc:
        return _fail(exc)


@bp.get('/admin/audit')
@roles_required('admin', 'manager')
def audit():
    return jsonify(ok=True, items=StandbyRepository().audit_log(request.args.get('limit', 200, type=int)))


CONSOLE = Path(__file__).resolve().parent / 'standby_console'   # not under /static: served only while the flag is ON


@bp.get('/admin/console')
@roles_required('admin', 'manager')
def console():
    """Minimal incident/staging/handback console. Exists only while the flag is ON."""
    return _static('console.html', 'text/html; charset=utf-8')


@bp.get('/admin/console/<name>')
@roles_required('admin', 'manager')
def console_asset(name):
    types = {'console.js': 'text/javascript; charset=utf-8', 'console.css': 'text/css; charset=utf-8'}
    if name not in types:
        abort(404)
    return _static(name, types[name])


def _static(name: str, ctype: str) -> Response:
    resp = Response((CONSOLE / name).read_bytes(), mimetype=ctype.split(';')[0])
    resp.headers['Content-Type'] = ctype
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['X-Frame-Options'] = 'DENY'
    resp.headers['Content-Security-Policy'] = ("default-src 'none'; script-src 'self'; style-src 'self'; "
                                               "connect-src 'self'; img-src 'self'; base-uri 'none'; "
                                               "form-action 'none'; frame-ancestors 'none'")
    return resp
