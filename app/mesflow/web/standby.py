"""/api/standby/v1/* -- Local Standby (ADR-002). 404 unless MESFLOW_STANDBY_ENABLED=1.

Node routes authenticate with the node's bearer token (issued once by an
admin, stored as SHA-256). Admin routes need an admin session plus the
same-origin JSON guard used by kiosk management. Nothing here changes the
normal online kiosk path.
"""
from __future__ import annotations

from flask import Blueprint, abort, jsonify, request, session

from mesflow.db.repositories.base import ConflictError, NotFoundError
from mesflow.db.repositories.standby import StandbyRepository, enabled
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
    code = 404 if isinstance(exc, NotFoundError) else 409 if isinstance(exc, ConflictError) else 400
    return jsonify(ok=False, error=type(exc).__name__, message=str(exc)), code


def _actor() -> str:
    return str(session.get('username') or 'unknown')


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
    return jsonify(StandbyRepository().reconcile(node['node_id']))


@bp.post('/handback')
def request_handback():
    node = _node()
    body = request.get_json(silent=True) or {}
    out = StandbyRepository().request_handback(node['node_id'], body)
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
    return jsonify(ok=True, items=StandbyRepository().quarantined(request.args.get('node_id') or None))


@bp.post('/admin/events/<event_id>/resolve')
@roles_required('admin')
def resolve(event_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, item=StandbyRepository().resolve(event_id, str(body.get('action') or ''), _actor(),
                                                                 str(body.get('note') or '')))
    except (ValueError, ConflictError, NotFoundError) as exc:
        return _fail(exc)


@bp.get('/admin/handbacks')
@roles_required('admin', 'manager')
def handbacks():
    return jsonify(ok=True, items=StandbyRepository().list_handbacks())


@bp.get('/admin/reconcile/<node_id>')
@roles_required('admin', 'manager')
def admin_reconcile(node_id):
    return jsonify(ok=True, **StandbyRepository().reconcile(node_id))


@bp.post('/admin/handbacks/<handback_id>/approve')
@roles_required('admin')
def approve(handback_id):
    _guard()
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, **StandbyRepository().approve_handback(handback_id, _actor(), str(body.get('note') or '')))
    except (ConflictError, NotFoundError) as exc:
        return _fail(exc)

