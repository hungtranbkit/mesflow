import uuid,os
from flask import Blueprint,g,jsonify,request,session
from mesflow.web.auth import login_required,permission_required,production_client_required,roles_required
from mesflow.db.repositories.base import NotFoundError,ConflictError,RepositoryError
from mesflow.db.repositories.execution import KioskRepository,WorkSessionRepository,QCRepository,SupervisorRepository,_json_safe
from mesflow.db.repositories.rework import ReworkQueueRepository
from mesflow.db.repositories.setup_ops import SetupRepository
from mesflow.db.repositories.analytics import AuditRepository,KioskEventRepository
from mesflow.db.connection import transaction,fetch_one
from mesflow.db.repositories.production_state import reconcile_operation_and_po,reconcile_po_tree
from mesflow.db.repositories.offline_sync import OfflineSyncRepository
from mesflow.db.repositories.server_generation import ServerGenerationRepository
from mesflow.core import instance_identity
from mesflow.web.errors import api_error_response
from mesflow.services.session_service import SessionService,StartSessionCommand,FinishSessionCommand
bp=Blueprint('execution',__name__,url_prefix='/api')
_session_service=SessionService()

def _m910_usb_service_auth():
    """Authenticate a dedicated host principal; disabled unless explicitly configured."""
    from mesflow.services.kiosk_provisioner import validate_service_token
    configured=os.environ.get('MESFLOW_KIOSK_PROVISIONER_TOKEN_SHA256','')
    if not configured:
        return None,(jsonify(ok=False,code='PROVISIONER_SERVICE_DISABLED'),503)
    if not validate_service_token(request.headers.get('X-MESFlow-Provisioner',''),configured):
        return None,(jsonify(ok=False,code='PROVISIONER_AUTH_REQUIRED'),401)
    inst=instance_identity.current()
    if inst.get('state')!='VERIFIED':
        return None,(jsonify(ok=False,code='INSTANCE_NOT_VERIFIED'),403)
    return 'service:m910-usb-provisioner',None

def _m910_usb_uuid_allowed(device_uuid):
    from mesflow.services.kiosk_provisioner import provisioner_uuid_allowed
    return provisioner_uuid_allowed(device_uuid,os.environ.get('MESFLOW_KIOSK_PROVISIONER_DEVICE_UUIDS',''))

@bp.get('/kiosk-provisioner/usb/status')
def m910_usb_provisioner_status():
    actor,error=_m910_usb_service_auth()
    if error:return error
    try:
        device_uuid=str(request.args.get('device_uuid') or '').strip()
        if not device_uuid or len(device_uuid)>80:return jsonify(ok=False,code='INVALID_DEVICE_UUID'),400
        if not _m910_usb_uuid_allowed(device_uuid):return jsonify(ok=False,code='DEVICE_NOT_ALLOWLISTED'),403
        return jsonify(ok=True,**KioskRepository().usb_provision_status(device_uuid))
    except Exception as exc:return err(exc)

@bp.post('/kiosk-provisioner/usb/challenge')
def m910_usb_provisioner_challenge():
    actor,error=_m910_usb_service_auth()
    if error:return error
    try:
        body=request.get_json(silent=True) or {}; device_uuid=str(body.get('device_uuid') or '').strip()
        if not _m910_usb_uuid_allowed(device_uuid):return jsonify(ok=False,code='DEVICE_NOT_ALLOWLISTED'),403
        status=KioskRepository().usb_provision_status(device_uuid)
        if status.get('status')!='PENDING' or not status.get('provisionable'):
            return jsonify(ok=False,code='IDENTITY_NOT_PROVISIONABLE'),409
        result=KioskRepository().issue_usb_provision_challenge(int(status['identity_id']),actor)
        return jsonify(ok=True,**result)
    except Exception as exc:return err(exc)

@bp.post('/kiosk-provisioner/usb/complete')
def m910_usb_provisioner_complete():
    actor,error=_m910_usb_service_auth()
    if error:return error
    try:
        body=request.get_json(silent=True) or {}; device_uuid=str(body.get('device_uuid') or '').strip()
        if not _m910_usb_uuid_allowed(device_uuid):return jsonify(ok=False,code='DEVICE_NOT_ALLOWLISTED'),403
        status=KioskRepository().usb_provision_status(device_uuid)
        if status.get('status')!='PENDING':
            return jsonify(ok=False,code='IDENTITY_NOT_PENDING'),409
        result=KioskRepository().complete_usb_provision(int(status['identity_id']),body,actor)
        return jsonify(ok=True,**result)
    except Exception as exc:return err(exc)

class KioskRepositoryLookup:
    @staticmethod
    def employee(qr,key):
        """Thẻ quét được -> nhân viên, qua resolver chung.

        Bản cũ kết thúc bằng LIMIT 1. `employee_no` và `qr` unique riêng lẻ
        nhưng không unique chéo nhau, nên một chuỗi có thể khớp hai người --
        và khi đó LIMIT 1 ghi công của cả ca sang tên người khác. Resolver
        chung từ chối ca đó (xem domain/qr_identity.py).
        """
        from mesflow.db.connection import fetch_one
        from mesflow.domain.qr_identity import resolve_employee_id
        try:
            employee_id=resolve_employee_id(str(qr or '') or str(key or ''))
        except NotFoundError:
            return None
        return fetch_one("SELECT id,employee_no,name,qr FROM employees WHERE id=%s",(employee_id,))
    OPERATION_FIELDS=("o.id,o.code,o.name,o.qr,o.status,o.is_rework_op,o.operation_type,o.parent_operation_id,"
        "o.requires_setup,o.setup_completed_at,p.code part_code,po.code po_code,po.status po_status,"
        "CASE WHEN strpos(upper(o.code),upper(p.code))>0 THEN o.code "
        "ELSE p.code||'-'||o.code END display_key")

    @staticmethod
    def operation(qr,key):
        """Resolve a scanned Operation QR.

        Two payload shapes. `WF|OPID|<id>` addresses the immutable row id and
        is what new labels (SETUP included) carry -- Operation codes are only
        unique within a Part now, so a code can no longer be a durable
        identifier. `WF|OP|<code>` is the legacy shape still printed on labels
        in the workshop and keeps working; if such a code is ambiguous the
        scan is REFUSED rather than resolved to an arbitrary row, which is
        what the old `LIMIT 1` silently did.
        """
        from mesflow.db.connection import fetch_all,fetch_one
        fields=KioskRepositoryLookup.OPERATION_FIELDS
        base=(f"SELECT {fields} FROM operations o LEFT JOIN parts p ON p.id=o.part_id "
              "LEFT JOIN production_orders po ON po.id=o.production_order_id ")
        # Hành vi ở đây vốn đã đúng (từ chối ca mơ hồ). Chuyển sang resolver
        # chung không phải để sửa lỗi mà để ba đường quét không trôi ra xa nhau
        # lần nữa -- lần trước chúng đã trôi, và hai trong ba đường kết thúc
        # bằng LIMIT 1.
        from mesflow.domain.qr_identity import resolve_operation_id
        try:
            operation_id=resolve_operation_id(str(qr or '') or str(key or ''))
        except NotFoundError:
            return None
        return fetch_one(base+"WHERE o.id=%s",(operation_id,))
    @staticmethod
    def station(code):
        from mesflow.db.connection import fetch_one
        return fetch_one("SELECT id,code,name FROM stations WHERE upper(code)=upper(%s) LIMIT 1",(code,)) if code else None
def err(exc):
    return api_error_response(exc,logger_name=__name__)
@bp.get('/execution/health')
def health(): return jsonify(ok=True,backend='postgresql',phase='execution',modules=['kiosk','work-sessions','quantity','qc','supervisor'])
@bp.post('/kiosk/register')
def register():
    try: return jsonify(ok=True,identity=KioskRepository().register(request.get_json(silent=True) or {})),201
    except Exception as exc: return err(exc)
@bp.post('/kiosk-identities/<int:identity_id>/approve')
@roles_required('admin','manager')
def approve(identity_id):
    try:
        _require_same_origin_json()
        row,token=KioskRepository().approve(identity_id,int((request.get_json(silent=True) or {})['station_id']))
        AuditRepository().log(str(session.get('username','')),'KIOSK_APPROVE','kiosk_identity',str(identity_id),{'station_id':int((request.get_json(silent=True) or {})['station_id'])})
        return jsonify(ok=True,identity=row,token=token)
    except Exception as exc: return err(exc)
@bp.post('/kiosk/heartbeat')
def heartbeat():
    body=request.get_json(silent=True) or {}
    try:
        identity=KioskRepository().verify_token(str(body.get('device_uuid','')),str(request.headers.get('X-Kiosk-Token','')))
        status=KioskRepository().heartbeat(str(body['device_uuid']),body,details=_heartbeat_details(body,str(identity['device_uuid'])))
        display_number=status.pop('display_number',None)
        return jsonify(ok=True,status=status,device_name=identity.get('device_name') or '',display_number=display_number,details_verified=True)
    except Exception as exc: return err(exc)
@bp.get('/work-sessions')
@login_required
def list_sessions(): return jsonify(ok=True,items=WorkSessionRepository().list())

@bp.get('/rework/queue')
# Was @login_required (any signed-in user) while the queue had no UI at all.
# Now that Hàng chờ sửa is a real page behind PAGE_PERMISSION['rework-queue'],
# gate the data the same way the page is gated, so the menu entry and the API
# agree instead of the API being quietly wider than the screen.
@permission_required('rework.view')
def rework_queue():
    try:
        return jsonify(ok=True, items=ReworkQueueRepository().queue(int(request.args.get('limit', 1000))))
    except Exception as exc:
        return err(exc)

@bp.post('/rework/queue/<int:source_session_id>/resolve')
@roles_required('admin','manager','supervisor')
def resolve_rework(source_session_id):
    try:
        body = request.get_json(silent=True) or {}
        result = ReworkQueueRepository().resolve(source_session_id, body,
            actor_user_id=session.get('user_id'), actor_username=str(session.get('username') or ''),
            correlation_id=str(getattr(g, 'trace_id', '') or ''))
        return jsonify(**result)
    except Exception as exc:
        return err(exc)
@bp.post('/work-sessions/start')
@production_client_required
def start_session():
    # V66 flagship migration: Route -> Typed Command -> Service -> Domain
    # validation -> Repository -> single transaction -> Audit -> Domain
    # Event. Response shape is unchanged: {"ok":true,"session":{...},
    # "idempotent_replay":bool}, HTTP 201, same as before this migration.
    body=request.get_json(silent=True) or {}
    try:
        command=StartSessionCommand(
            employee_id=int(body.get('employee_id') or 0),operation_id=int(body.get('operation_id') or 0),
            request_id=str(body.get('request_id','')),station_id=int(body['station_id']) if body.get('station_id') else None,
            device_uuid=str(body.get('device_uuid','')),actor_username=str(session.get('username','')),
            actor_user_id=session.get('user_id'),correlation_id=str(getattr(g,'trace_id','') or ''))
        result=_session_service.start_session(command)
        return jsonify(ok=True,session=result.session,idempotent_replay=result.idempotent_replay),201
    except Exception as exc: return err(exc)
@bp.post('/work-sessions/<int:session_id>/finish')
@production_client_required
def finish_session(session_id):
    # V66 flagship migration (see start_session above). Response shape
    # unchanged: {"ok":true,"session":{...},"idempotent_replay":bool}, HTTP
    # 200, same as before this migration. The Kiosk-facing
    # /api/kiosk-web/finish/<id> route (mesflow.web.kiosk) is intentionally
    # left calling WorkSessionRepository directly -- device protocol is out
    # of scope for this migration.
    body=request.get_json(silent=True) or {}
    try:
        command=FinishSessionCommand(
            session_id=session_id,request_id=str(body.get('request_id','')),
            good_qty=max(int(body.get('good_qty',0) or 0),0),defect_qty=max(int(body.get('defect_qty',0) or 0),0),
            rework_qty=max(int(body.get('rework_qty',0) or 0),0),note=str(body.get('note','')),
            actor_username=str(session.get('username','')),actor_user_id=session.get('user_id'),
            correlation_id=str(getattr(g,'trace_id','') or ''))
        result=_session_service.finish_session(command)
        return jsonify(ok=True,session=result.session,idempotent_replay=result.idempotent_replay)
    except Exception as exc: return err(exc)
@bp.post('/production-state/reconcile')
@roles_required('admin','manager')
def reconcile_production_state():
    body=request.get_json(silent=True) or {}
    try:
        with transaction() as conn:
            with conn.cursor() as cur:
                if body.get('operation_id'):
                    result=reconcile_operation_and_po(cur,int(body['operation_id']))
                elif body.get('po_id'):
                    result=reconcile_po_tree(cur,int(body['po_id']))
                else:
                    raise ValueError('operation_id or po_id required')
        AuditRepository().log(str(session.get('username','')),'PRODUCTION_STATE_RECONCILE',
                              'operation' if body.get('operation_id') else 'production_order',
                              str(body.get('operation_id') or body.get('po_id')),{'result':result})
        return jsonify(ok=True,**result)
    except Exception as exc: return err(exc)
@bp.get('/qc/inspections')
@login_required
def list_qc(): return jsonify(ok=True,items=QCRepository().list())
@bp.post('/qc/inspections')
@roles_required('admin','manager','supervisor')
def start_qc():
    try:
        item=QCRepository().start(request.get_json(silent=True) or {},session.get('user_id'))
        AuditRepository().log(str(session.get('username','')),'QC_START','qc_inspection',str(item['id']))
        return jsonify(ok=True,item=item),201
    except Exception as exc: return err(exc)
@bp.post('/qc/inspections/<int:inspection_id>/complete')
@roles_required('admin','manager','supervisor')
def complete_qc(inspection_id):
    try:
        item=QCRepository().complete(inspection_id,request.get_json(silent=True) or {})
        AuditRepository().log(str(session.get('username','')),'QC_COMPLETE','qc_inspection',str(inspection_id))
        return jsonify(ok=True,item=item)
    except Exception as exc: return err(exc)
@bp.post('/supervisor/sessions/<int:session_id>/adjust')
@roles_required('admin','manager','supervisor')
def adjust(session_id):
    try:
        item=SupervisorRepository().adjust(session_id,request.get_json(silent=True) or {},session.get('user_id'))
        AuditRepository().log(str(session.get('username','')),'SESSION_ADJUST','work_session',str(session_id),request.get_json(silent=True) or {})
        return jsonify(ok=True,item=item)
    except Exception as exc: return err(exc)

@bp.post('/supervisor/sessions/manual')
@roles_required('admin','manager','supervisor')
def create_manual_session():
    # Bổ sung phiên from Operation Detail. Under /api/supervisor/sessions so
    # it takes the same session.edit permission as adjust/edit; the
    # SESSION_MANUAL_CREATE audit row is written inside the repository's own
    # transaction, so no second AuditRepository().log() here.
    try:
        result=SupervisorRepository().create_manual_session(request.get_json(silent=True) or {},session.get('user_id'),
            actor_username=str(session.get('username') or ''))
        return jsonify(result),(200 if result.get('idempotent_replay') else 201)
    except Exception as exc: return err(exc)

@bp.patch('/supervisor/sessions/<int:session_id>')
@roles_required('admin','manager','supervisor')
def edit_session_full(session_id):
    try:
        body=request.get_json(silent=True) or {}
        result=SupervisorRepository().edit_session(session_id,body,session.get('user_id'))
        AuditRepository().log(str(session.get('username','')),'SESSION_EDIT','work_session',str(session_id),_json_safe({'reason':body.get('reason'),'old':result['old'],'new':result['item']}))
        return jsonify(ok=True,item=result['item'])
    except Exception as exc: return err(exc)

@bp.post('/supervisor/sessions/<int:session_id>/transfer-operation')
@roles_required('admin','manager','supervisor')
def transfer_session_operation(session_id):
    try:
        body=request.get_json(silent=True) or {}
        actor_role=str(session.get('role') or '')
        result=SupervisorRepository().transfer_operation(session_id,body,session.get('user_id'),actor_role=actor_role)
        AuditRepository().log(str(session.get('username','')),'SESSION_OPERATION_TRANSFER','work_session',str(session_id),
            _json_safe({'reason':body.get('reason'),'from_operation':result['from_operation'],'to_operation':result['to_operation']}))
        return jsonify(ok=True,item=result['item'])
    except Exception as exc: return err(exc)

@bp.post('/supervisor/sessions/<int:session_id>/exclude')
@roles_required('admin','manager','supervisor')
def exclude_session(session_id):
    try:
        body=request.get_json(silent=True) or {}
        actor_username=str(session.get('username') or '')
        result=SupervisorRepository().exclude_session(session_id,body,session.get('user_id'),actor_username=actor_username)
        AuditRepository().log(actor_username,'SESSION_EXCLUDE','work_session',str(session_id),_json_safe({'reason':body.get('reason')}))
        return jsonify(ok=True,item=result['item'])
    except Exception as exc: return err(exc)

@bp.post('/supervisor/sessions/<int:session_id>/restore')
@roles_required('admin','manager','supervisor')
def restore_session(session_id):
    try:
        body=request.get_json(silent=True) or {}
        actor_username=str(session.get('username') or '')
        result=SupervisorRepository().restore_session(session_id,body,session.get('user_id'),actor_username=actor_username)
        AuditRepository().log(actor_username,'SESSION_RESTORE','work_session',str(session_id),_json_safe({'reason':body.get('reason')}))
        return jsonify(ok=True,item=result['item'])
    except Exception as exc: return err(exc)

@bp.post('/supervisor/penalties')
@roles_required('admin','manager','supervisor')
def penalty():
    try: return jsonify(ok=True,item=SupervisorRepository().penalty(request.get_json(silent=True) or {},session.get('user_id'))),201
    except Exception as exc: return err(exc)



def _legacy_kiosk_identity(body=None):
    """Compatibility identity resolver for hardware kiosks.

    Kiosk tokens are still NOT required for legacy/ESP32 execution APIs
    (unchanged -- that's a separate, larger compatibility decision than
    this fix). Business validation (employee/operation/station/session)
    remains enforced by the endpoints, same as before.

    SECURITY BUG this used to have, found live: for an
    EXISTING identity, it silently flipped DISABLED/PENDING back to ACTIVE
    on every single request (an admin disabling a compromised/decommissioned
    kiosk via /kiosk-management/<id>/status did nothing -- the device's own
    next heartbeat undid it before the admin's next page load). Fixed: an
    existing DISABLED identity now REJECTS execution (403); PENDING also
    rejects (still awaiting an admin's explicit /approve). Only a
    genuinely-ACTIVE identity is allowed through, same as
    /kiosk-management's own status is meant to actually mean.

    Auto-bind-on-first-contact (an UNKNOWN device_uuid silently becoming a
    new ACTIVE identity, no admin approval) is now gated behind
    MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND, default OFF/production-safe. When
    OFF, an unrecognized device gets a clear 403 pointing at
    /kiosk-management (register+approve explicitly) instead of a silent
    auto-bind. When ON (an environment still relying on the old
    zero-touch-provisioning fleet behavior, opting in explicitly), the
    original auto-bind-as-ACTIVE behavior is unchanged -- this is a
    deliberate compatibility mode, not removed, so an existing ESP32 fleet
    is never silently broken by this change.
    """
    from mesflow.core.config import settings
    from mesflow.domain.errors import PermissionDeniedError
    body = body or {}
    candidates = [
        body.get('device_uuid'),
        request.headers.get('X-Device-UUID'),
        body.get('device_id'),
        request.headers.get('X-Device-ID'),
    ]
    device = next((str(x).strip() for x in candidates if str(x or '').strip()), '')
    if not device:
        device = 'LEGACY-' + str(request.remote_addr or 'UNKNOWN').replace(':','-')

    from mesflow.db.connection import fetch_one
    row = fetch_one("SELECT * FROM kiosk_identities WHERE device_uuid=%s LIMIT 1", (device,))
    if row:
        status = str(row.get('status') or '').upper()
        if status != 'ACTIVE':
            raise PermissionDeniedError(
                f"Kiosk '{device}' đang ở trạng thái {status} -- liên hệ quản trị viên để kích hoạt lại qua /kiosk-management."
            )
        return row

    if not settings.allow_legacy_kiosk_autobind:
        raise PermissionDeniedError(
            f"Kiosk '{device}' chưa được đăng ký. Đăng ký và duyệt qua /kiosk-management trước khi sử dụng."
        )

    import logging
    logging.getLogger(__name__).warning(
        'MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=1: auto-binding unknown device_uuid=%s as ACTIVE with no admin approval', device)
    bind_body = dict(body)
    bind_body['device_uuid'] = device
    bind_body.setdefault('device_id', device)
    if not bind_body.get('station_code'):
        bind_body['station_code'] = str(body.get('station_id') or request.headers.get('X-Station-ID') or '')
    row, _token = KioskRepository().bind_legacy(bind_body, request.remote_addr or '')
    return row

def _token_verified_kiosk_uuid():
    """Canonical device_uuid of an ACTIVE kiosk whose X-Kiosk-Token verifies,
    else None. Read-only: never registers or binds (unlike the legacy resolver)."""
    token=str(request.headers.get('X-Kiosk-Token') or '').strip()
    if not token: return None
    from mesflow.db.connection import fetch_one
    for header in ('X-Device-UUID','X-Device-ID'):
        cand=str(request.headers.get(header) or '').strip()
        if not cand: continue
        row=fetch_one("SELECT device_uuid,status,token_hash FROM kiosk_identities WHERE device_uuid=%s LIMIT 1",(cand,))
        if row:
            ok=str(row.get('status') or '').upper()=='ACTIVE' and KioskRepository.token_matches(row.get('token_hash'),token)
            return str(row['device_uuid']) if ok else None
    return None

def _kiosk_token_state(identity):
    """'ok' | 'missing' | 'mismatch' for THIS identity's X-Kiosk-Token."""
    import hashlib,hmac
    presented=str(request.headers.get('X-Kiosk-Token') or '').strip()
    expected=str(identity.get('token_hash') or '')
    if not presented: return 'missing'
    if expected and hmac.compare_digest(hashlib.sha256(presented.encode()).hexdigest(),expected): return 'ok'
    return 'mismatch'


def _observe_kiosk_token(identity,state,outcome):
    """Best-effort per-device/route/reason/outcome counter (kiosk_token_observations).
    Evidence for the observe -> enforce switch; never breaks the request."""
    try:
        from mesflow.db.connection import transaction
        route=str(getattr(request.url_rule,'rule','') or request.path)[:120]
        with transaction() as conn:
            with conn.cursor() as cur:
                # Outcome is part of the key (a refusal is never overwritten by a
                # later allow). Heartbeat telemetry is sampled: at most one write
                # per key per minute; every non-telemetry outcome is counted.
                cur.execute("""INSERT INTO kiosk_token_observations(device_uuid,route,reason,outcome,hits,first_seen_at,last_seen_at)
                    VALUES(%s,%s,%s,%s,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
                    ON CONFLICT(device_uuid,route,reason,outcome) DO UPDATE SET hits=kiosk_token_observations.hits+1,
                    last_seen_at=CURRENT_TIMESTAMP
                    WHERE EXCLUDED.outcome<>'telemetry' OR kiosk_token_observations.last_seen_at<CURRENT_TIMESTAMP-INTERVAL '60 seconds'""",
                    (str(identity.get('device_uuid') or '')[:80],route,state,outcome))
    except Exception:
        import logging
        logging.getLogger(__name__).exception('kiosk token observation failed')


def _require_device_token(identity):
    """Data/mutation routes: the caller must hold THIS identity's current
    kiosk token, not merely know its public device_uuid. A token issued to a
    different kiosk (or by a different server) is rejected the same way.

    MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe lets a failing request through
    and only records it: ESP firmware treats a 403 on START/FINISH as a final
    business rejection and DROPS the transaction, so a fleet must first run
    in observe mode until kiosk_token_observations shows no would-be refusal
    for any ACTIVE kiosk. Every failure is counted in both modes."""
    import logging
    from mesflow.core.config import settings
    from mesflow.domain.errors import PermissionDeniedError
    state=_kiosk_token_state(identity)
    if state=='ok':
        return identity
    # A credential REVOKED by an admin (status left ACTIVE, B8) and not
    # re-issued since is refused in every mode: neither the bridge nor observe
    # may turn a revoked kiosk back into a uuid-only one after someone sets it
    # ACTIVE via /status. Legacy kiosks that never held a token are unaffected.
    if identity.get('credential_revoked_at'):
        _observe_kiosk_token(identity,state,'refused')
        raise PermissionDeniedError(
            'KIOSK_REENROLL_REQUIRED: kiosk chưa có token sau khi bị thu hồi -- đăng ký lại qua /kiosk-management.')
    if settings.allow_legacy_tokenless_kiosk and state=='missing':
        _observe_kiosk_token(identity,state,'allowed_bridge')
        logging.getLogger(__name__).warning(
            'MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1: tokenless request for device_uuid=%s path=%s',
            identity.get('device_uuid'),request.path)
        return identity
    if settings.kiosk_token_enforcement=='observe':
        _observe_kiosk_token(identity,state,'allowed_observe')
        logging.getLogger(__name__).warning(
            'MESFLOW_KIOSK_TOKEN_ENFORCEMENT=observe: would refuse (%s) device_uuid=%s path=%s',
            state,identity.get('device_uuid'),request.path)
        return identity
    _observe_kiosk_token(identity,state,'refused')
    raise PermissionDeniedError(
        'KIOSK_TOKEN_REQUIRED: kiosk token không hợp lệ cho thiết bị này -- cần liên kết lại qua /kiosk-management.')

def _require_same_origin_json(require_json=True):
    """CSRF guard for session-authenticated kiosk credential routes.
    Browsers mark every fetch with Sec-Fetch-Site; a request initiated by
    another site -- including a sibling subdomain, which SameSite=Lax cookies
    do NOT stop -- is refused. Requiring an application/json body also forces
    a CORS preflight that this app never answers, so a plain HTML form or
    text/plain beacon cannot reach the handler even from old browsers."""
    from mesflow.domain.errors import PermissionDeniedError
    site=str(request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    if site in ('cross-site','same-site'):
        raise PermissionDeniedError('CROSS_SITE_REQUEST_REFUSED: thao tác quản trị kiosk phải gửi từ chính trang MESFlow.')
    origin=str(request.headers.get('Origin') or '').strip()
    if origin:
        from urllib.parse import urlsplit
        from mesflow.core.config import settings
        host=(urlsplit(origin).netloc if origin.lower()!='null' else '').lower()
        allowed={str(request.host or '').lower()}|{x.strip().lower() for x in settings.trusted_admin_origins.split(',') if x.strip()}
        if not host or host not in allowed:
            raise PermissionDeniedError('CROSS_SITE_REQUEST_REFUSED: Origin không khớp với MESFlow.')
    if require_json and not request.is_json:
        raise PermissionDeniedError('JSON_REQUIRED: thao tác quản trị kiosk chỉ nhận application/json.')


def _kiosk_enrollment_response(body):
    state,row,token=KioskRepository().enrollment_contact(body,request.remote_addr or '')
    if state=='ACTIVATED':
        station=fetch_one("SELECT code FROM stations WHERE id=%s",(row.get('station_id'),)) if row.get('station_id') else None
        generation=ServerGenerationRepository().current()
        AuditRepository().log('kiosk:'+str(row['device_uuid'])[:60],'KIOSK_ENROLLMENT_CLAIMED','kiosk_identity',str(row['id']),
                              {'station_id':row.get('station_id'),'approved_by':row.get('enroll_approved_by') or ''})
        return jsonify(ok=True,enrolled=True,kiosk_token=token,device_uuid=row['device_uuid'],device_id=str(body.get('device_id') or row['device_uuid']),
                       device_name=row.get('device_name'),display_number=row.get('display_number'),station_id=row.get('station_id'),station_code=(station or {}).get('code') or '',
                       enabled=True,config_version=1,cluster_id=generation['cluster_id'],generation_id=generation['generation_id'])
    code=KioskRepository.enrollment_code(row.get('enroll_secret_hash'))
    return jsonify(ok=False,error='KIOSK_ENROLLMENT_PENDING',enrollment_code=code,display_number=row.get('display_number'),
                   message=f"Kiosk chờ duyệt. Mã xác nhận {code}: quản trị viên duyệt đúng mã này tại /kiosk-management."),403

@bp.post('/kiosk/bind')
@bp.post('/kiosk/connect')
def legacy_kiosk_bind():
    body=request.get_json(silent=True) or {}
    try:
        import hashlib,logging
        from mesflow.core.config import settings
        from mesflow.domain.errors import PermissionDeniedError
        device=str(body.get('device_uuid') or body.get('device_id') or '').strip()
        if not device:
            raise ValueError('device_id required')
        existing=fetch_one("SELECT status,token_hash FROM kiosk_identities WHERE device_uuid=%s LIMIT 1",(device,))
        # Hardware enrollment (0056): an unknown or PENDING device that proves
        # possession of its own device_secret is recorded as PENDING (visible
        # with its 6-char code on /kiosk-management) and gets its token only
        # after an admin approves that one identity, within the approval
        # window. Takes precedence over legacy autobind only for PENDING rows;
        # an unknown device with autobind ON keeps the legacy behavior.
        status_now=str((existing or {}).get('status') or '').upper()
        has_secret=bool(str(body.get('device_secret') or '').strip())
        if has_secret and body.get('device_uuid') and (status_now=='PENDING' or (not existing and not settings.allow_legacy_kiosk_autobind)):
            return _kiosk_enrollment_response(body)
        if existing and str(existing.get('status') or '').upper()!='ACTIVE':
            raise PermissionDeniedError(
                f"Kiosk '{device}' đang ở trạng thái {existing.get('status')} -- chỉ quản trị viên mới có thể kích hoạt lại."
            )
        if not existing and not settings.allow_legacy_kiosk_autobind:
            raise PermissionDeniedError(
                f"Kiosk '{device}' chưa được đăng ký. Đăng ký và duyệt qua /kiosk-management trước khi sử dụng."
            )
        if existing:
            # An identity that is already ACTIVE must prove possession of
            # its CURRENT token before bind_legacy() is allowed to rotate a
            # new one -- otherwise anyone who merely knows/guesses a real
            # device_uuid (a public identifier, sent in the clear on every
            # request) could hijack a live kiosk's credentials. Token can
            # arrive either the normal way (X-Kiosk-Token header) or in the
            # body (`kiosk_token`) for firmware that only knows how to POST
            # JSON on this specific legacy endpoint.
            presented=str(request.headers.get('X-Kiosk-Token') or body.get('kiosk_token') or '').strip()
            token_ok=bool(presented) and hashlib.sha256(presented.encode()).hexdigest()==existing.get('token_hash')
            if not token_ok:
                if settings.allow_legacy_unauthenticated_rebind:
                    logging.getLogger(__name__).warning(
                        'MESFLOW_ALLOW_LEGACY_UNAUTHENTICATED_REBIND=1: rebinding ACTIVE device_uuid=%s with no proof of its current token', device)
                else:
                    # Explicit code for firmware (ESP #81); the message text is
                    # unchanged so older firmware that matches on it still works.
                    # The refusal is unauthenticated: record only a rate-limited
                    # hint for admins, never a state change.
                    try:KioskRepository().record_refused_bind(device)
                    except Exception:logging.getLogger(__name__).warning('could not record refused bind hint for %s',device,exc_info=True)
                    return jsonify(ok=False,error='KIOSK_REAPPROVAL_REQUIRED',
                                   message=f"Kiosk '{device}' đã kích hoạt -- cần đúng kiosk token hiện tại để rebind/đổi trạm. "
                                           "Nếu mất token, quản trị viên phải cấp lại qua /kiosk-management."),403
        row,token=KioskRepository().bind_legacy(body,request.remote_addr or '')
        station = KioskRepositoryLookup.station(str(body.get('station_code') or '')) if body.get('station_code') else None
        generation=ServerGenerationRepository().current()
        return jsonify(ok=True,kiosk_token=token,device_uuid=row['device_uuid'],device_id=str(body.get('device_id') or row['device_uuid']),device_name=row.get('device_name'),display_number=row.get('display_number'),station_id=row.get('station_id'),station_code=(station or {}).get('code') if station else body.get('station_code'),enabled=row['status']=='ACTIVE',config_version=1,cluster_id=generation['cluster_id'],generation_id=generation['generation_id'])
    except Exception as exc: return err(exc)

def _heartbeat_details(body,identity_uuid):
    """Validated device details (ESP #64 flat contract v1) plus the origin
    this server observed the request on -- kept apart from the device's own
    claim of its configured server. Only called after the kiosk token was
    proven for `identity_uuid`; a body naming another device_uuid gets no
    device details stored."""
    import logging
    from mesflow.core.config import settings
    from mesflow.domain import kiosk_details
    details=kiosk_details.from_heartbeat(body,identity_uuid)
    if details.pop('uuid_mismatch',False):
        logging.getLogger(__name__).warning('heartbeat device_uuid does not match the authenticated kiosk %s; details ignored',identity_uuid)
    details['observed_server_origin']=kiosk_details.observed_origin(
        request.scheme,request.host or '',request.headers.get('X-Forwarded-Proto',''),settings.trusted_proxy_count>0)
    return details

@bp.post('/station/heartbeat')
def legacy_station_heartbeat():
    body=request.get_json(silent=True) or {}
    try:
        identity=_legacy_kiosk_identity(body)
        # Telemetry only (never refuses): which token this kiosk presents.
        _observe_kiosk_token(identity,_kiosk_token_state(identity),'telemetry')
        device=str(identity['device_uuid'])
        mapped={
          'ui_state':body.get('ui_state','UNKNOWN'),'health_state':'ERROR' if body.get('last_error') else 'OK',
          'queue_size':body.get('queue_size') or body.get('pending_events') or 0,'wifi_rssi':body.get('wifi_rssi'),
          'free_heap':body.get('free_heap'),'last_error':body.get('last_error') or '',
          'firmware_version':body.get('firmware_version') or body.get('app_version') or '',
          'firmware_build':body.get('firmware_build') or '', 'hardware_model':body.get('hardware_model') or '',
          'hardware_profile':body.get('hardware_profile') or '', 'firmware_artifact_id':body.get('firmware_artifact_id') or '',
          'ota_capable':bool(body.get('ota_capable',False)),
          'boot_id':body.get('boot_id') or '',
          'uptime_seconds':body.get('uptime_seconds') or 0,
          'boot_reason':body.get('boot_reason') or ''}
        # Only a heartbeat carrying THIS identity's current token may refresh
        # the identity, its network details or its online state. Old firmware
        # (or anyone who knows the public device_uuid) without the token still
        # gets the same 200 response shape -- so no fielded kiosk is pushed
        # into a rebind loop -- but only the "unverified heartbeat seen"
        # marker moves; the dashboard shows that kiosk as unverified/offline.
        verified=KioskRepository.token_matches(identity.get('token_hash'),request.headers.get('X-Kiosk-Token'))
        if verified:
            status=KioskRepository().heartbeat(device,mapped,details=_heartbeat_details(body,device))
        else:
            KioskRepository().record_unverified_heartbeat(device)
            status={'device_uuid':device,'details_verified':False,'display_number':identity.get('display_number')}
        # DR reconciliation trigger (audit section 6/8): every heartbeat carries
        # the CURRENT cluster/generation. The kiosk compares generation_id to
        # what it stored at last bind/reconcile; a mismatch means it is now
        # talking to a server that was restored/failed-over since its last
        # successful sync, and it must enter RECONCILING before trusting its
        # "everything up to my last ACK is durable" assumption again.
        generation=ServerGenerationRepository().current()
        # Instance-scoped OTA endpoint, delivered over this already-authenticated
        # kiosk channel: the ESP adopts it instead of any compiled default.
        ota=instance_identity.current()
        display_number=status.pop('display_number',None)
        return jsonify(ok=True,enabled=True,config_version=1,status=status,details_verified=verified,device_name=identity.get('device_name') or '',display_number=display_number,cluster_id=generation['cluster_id'],generation_id=generation['generation_id'],
                       instance_id=ota['instance_id'],ota_agent_url=ota['ota_agent_url'] if ota['state']=='VERIFIED' else '')
    except Exception as exc: return err(exc)

@bp.post('/kiosk/reconcile')
def kiosk_reconcile():
    """DR reconciliation manifest compare -- audit section 7. Called by the
    kiosk only when it detects generation_id changed (see heartbeat/bind
    above). Body: {device_uuid|device_id, sequence_min, sequence_max,
    recent_event_ids:[...]}. Never mutates any business data -- read-only
    comparison, plus updating the calling kiosk's own last_generation_id
    bookkeeping (OfflineSyncRepository.reconcile). Actual replay of missing
    events goes back through the existing /api/station/events/sync, so all
    of that endpoint's idempotency guarantees still apply unchanged."""
    body=request.get_json(silent=True) or {}
    try:
        identity=_require_device_token(_legacy_kiosk_identity(body))
        device=str(identity['device_uuid'])
        result=OfflineSyncRepository().reconcile(
            device,
            int(body.get('sequence_min') or 0),
            int(body.get('sequence_max') or 0),
            list(body.get('recent_event_ids') or []),
        )
        generation=ServerGenerationRepository().current()
        return jsonify(ok=True,cluster_id=generation['cluster_id'],generation_id=generation['generation_id'],**result)
    except Exception as exc: return err(exc)

@bp.post('/station/events/sync')
@bp.post('/kiosk/offline-sync')
def legacy_station_events_sync():
    body=request.get_json(silent=True) or {}
    try:
        identity=_require_device_token(_legacy_kiosk_identity(body))
        device=str(identity['device_uuid'])
        items=body.get('events') or []
        if not isinstance(items,list) or len(items)>25: raise ValueError('events must be an array with at most 25 items')
        items=sorted(items,key=lambda item:int((item or {}).get('local_sequence') or (item or {}).get('device_sequence') or 0))
        repo=OfflineSyncRepository()
        results=[]
        for item in items:
            result=repo.process_event(device,identity.get('station_id'),dict(item or {}))
            # Keep event_id during the firmware compatibility window.
            result['event_id']=result.get('client_event_id') or str((item or {}).get('event_id') or '')
            results.append(result)
        return jsonify(ok=True,results=results)
    except Exception as exc: return err(exc)

@bp.get('/kiosk/offline-snapshot')
def kiosk_offline_snapshot():
    try:
        body={'device_id':request.headers.get('X-Device-ID','')}
        identity=_require_device_token(_legacy_kiosk_identity(body))
        station=fetch_one("SELECT code FROM stations WHERE id=%s",(identity.get('station_id'),)) if identity.get('station_id') else None
        station_code=str((station or {}).get('code') or '')
        ws_flag=str(request.args.get('working_set') or '')
        if ws_flag not in ('','0','1'):
            return jsonify(ok=False,error='working_set must be 1 (or absent/0 for the legacy snapshot)',code='BAD_WORKING_SET_REQUEST'),400
        if ws_flag=='1':
            # Opt-in server-owned working set (kiosk_working_set). Legacy
            # callers never send the flag and get the unchanged snapshot.
            from mesflow.domain.kiosk_working_set import WorkingSetRequestError,parse_capacity,parse_delta,parse_since
            try:
                capacity=parse_capacity(request.args.get('capacity'))
                delta=parse_delta(request.args.get('delta'))
                since=parse_since(request.args.get('since_seq'),request.args.get('since_revision'))
                if since and not delta: raise WorkingSetRequestError('since_* requires delta=1')
            except WorkingSetRequestError as exc:
                return jsonify(ok=False,error=str(exc),code='BAD_WORKING_SET_REQUEST'),400
            full=OfflineSyncRepository().snapshot(str(identity['device_uuid']),station_code,include_operations=False)
            full.pop('operations',None)  # operations live only in working_set
            full['working_set']=OfflineSyncRepository().working_set(
                str(identity['device_uuid']),station_code,capacity,since,delta=delta)
            # One revision label for the whole payload (employees + working
            # set); devices echo it on offline events for audit only.
            import hashlib as _hashlib
            full['revision']=_hashlib.sha256(f"{full['revision']}:{full['working_set']['revision']}".encode()).hexdigest()[:20]
            return jsonify(ok=True,**full)
        return jsonify(ok=True,**OfflineSyncRepository().snapshot(str(identity['device_uuid']),station_code))
    except Exception as exc:return err(exc)

@bp.get('/kiosk-management/overview')
@roles_required('admin','manager')
def kiosk_management_overview():
    try:
        from mesflow.core.config import settings
        # This server's own configured label, so the UI can compare a kiosk's
        # claimed server against where it is actually being managed.
        server={'environment':str(settings.environment or '')[:40],'role':str(settings.server_role or '')[:40]}
        return jsonify(ok=True,server=server,**KioskRepository().management_overview())
    except Exception as exc:return err(exc)

@bp.get('/kiosk-management/<path:device_uuid>/events')
@roles_required('admin','manager')
def kiosk_management_events(device_uuid):
    try:return jsonify(ok=True,items=KioskRepository().events_for_device(device_uuid,int(request.args.get('limit',300))))
    except Exception as exc:return err(exc)

@bp.patch('/kiosk-management/<int:identity_id>/name')
@roles_required('admin','manager')
def kiosk_management_rename(identity_id):
    try:
        _require_same_origin_json(False)
        body=request.get_json(silent=True)
        if not isinstance(body,dict) or set(body)!={'device_name'}:
            raise ValueError('Chỉ gửi tên kiosk trong trường device_name.')
        row,changed,previous=KioskRepository().rename(identity_id,body['device_name'])
        if changed:
            AuditRepository().log(str(session.get('username','')),'KIOSK_RENAME','kiosk_identity',str(identity_id),
                                  {'previous_name':previous,'device_name':row['device_name']})
        return jsonify(ok=True,item=dict(row),changed=changed)
    except Exception as exc:return err(exc)


@bp.post('/kiosk-management/<int:identity_id>/status')
@roles_required('admin','manager')
def kiosk_management_status(identity_id):
    try:
        _require_same_origin_json()
        body=request.get_json(silent=True) or {}
        # Optional, audit-only: why the admin acted ("Cần duyệt lại" hint).
        reason=str(body.get('reason') or '').strip().upper()
        if reason not in ('','REAPPROVAL_REQUIRED'):
            raise ValueError('reason không hợp lệ')
        row=KioskRepository().set_status(identity_id,body.get('status'),body.get('station_id'))
        detail={'status':row.get('status'),'previous_status':row.get('previous_status'),'station_id':body.get('station_id'),
                'token_revoked':row.get('token_revoked'),'device_uuid':row.get('device_uuid')}
        if reason:
            detail.update(reason=reason,refused_bind_at=str(row.get('previous_refused_bind_at') or ''),
                          refused_bind_count=row.get('previous_refused_bind_count') or 0)
        AuditRepository().log(str(session.get('username','')),'KIOSK_STATUS_CHANGE','kiosk_identity',str(identity_id),detail)
        row.pop('token_hash',None); row.pop('enroll_secret_hash',None)
        return jsonify(ok=True,item=row)
    except Exception as exc:return err(exc)

@bp.post('/kiosk-management/<int:identity_id>/approve-enrollment')
@roles_required('admin','manager')
def kiosk_management_approve_enrollment(identity_id):
    """Approve ONE pending hardware kiosk for a short window (default 15 min).
    No token is returned here; the device claims it with its own secret.
    Refused unless this instance identity is VERIFIED (a cloned DB must not
    hand out credentials for another install's devices)."""
    try:
        from mesflow.core import instance_identity
        from mesflow.domain.errors import PermissionDeniedError
        _require_same_origin_json()
        body=request.get_json(silent=True) or {}
        inst=instance_identity.current()
        if inst.get('state')!='VERIFIED':
            raise PermissionDeniedError(f"Instance MESFlow chưa VERIFIED ({inst.get('state')}); không duyệt đăng ký kiosk.")
        actor=str(session.get('username',''))
        row=KioskRepository().approve_enrollment(identity_id,int(body.get('station_id') or 0),actor,int(body.get('ttl_minutes') or 15))
        AuditRepository().log(actor,'KIOSK_ENROLLMENT_APPROVE','kiosk_identity',str(identity_id),
                              {'station_id':row.get('enroll_station_id'),'until':str(row.get('enroll_approved_until')),'instance_id':inst.get('instance_id')})
        return jsonify(ok=True,identity_id=row['id'],device_uuid=row['device_uuid'],display_number=row.get('display_number'),station_id=row.get('enroll_station_id'),
                       approved_until=row.get('enroll_approved_until'),enrollment_code=KioskRepository.enrollment_code(row.get('enroll_secret_hash')))
    except Exception as exc:return err(exc)

@bp.post('/kiosk-management/<int:identity_id>/usb-enrollment/challenge')
@roles_required('admin')
def kiosk_management_usb_enrollment_challenge(identity_id):
    """Start a short challenge for the ESP physically attached over USB."""
    try:
        _require_same_origin_json(False)
        from mesflow.domain.errors import PermissionDeniedError
        inst=instance_identity.current()
        if inst.get('state')!='VERIFIED':
            raise PermissionDeniedError(f"Instance MESFlow chưa VERIFIED ({inst.get('state')}); không provision kiosk.")
        actor=str(session.get('username',''))
        result=KioskRepository().issue_usb_provision_challenge(identity_id,actor)
        return jsonify(ok=True,**result)
    except Exception as exc:return err(exc)

@bp.post('/kiosk-management/<int:identity_id>/usb-enrollment/complete')
@roles_required('admin')
def kiosk_management_usb_enrollment_complete(identity_id):
    """Verify the connected ESP's one-time proof and open its claim window."""
    try:
        _require_same_origin_json(False)
        from mesflow.domain.errors import PermissionDeniedError
        inst=instance_identity.current()
        if inst.get('state')!='VERIFIED':
            raise PermissionDeniedError(f"Instance MESFlow chưa VERIFIED ({inst.get('state')}); không provision kiosk.")
        body=request.get_json(silent=True) or {}
        actor=str(session.get('username',''))
        result=KioskRepository().complete_usb_provision(identity_id,body,actor)
        # The token is deliberately not returned to the browser. The device
        # claims it once through its normal HTTPS /api/kiosk/connect retry.
        return jsonify(ok=True,**result)
    except Exception as exc:return err(exc)

@bp.get('/kiosk-management/generation')
@roles_required('admin','manager')
def kiosk_management_generation():
    try:return jsonify(ok=True,generation=ServerGenerationRepository().current())
    except Exception as exc:return err(exc)

@bp.post('/kiosk-management/generation/bump')
@roles_required('admin')
def kiosk_management_generation_bump():
    """Explicit DR marker -- audit section 6. Call this exactly once after
    a real failover/DB-restore event, never automatically/heuristically.
    Every bound kiosk's next heartbeat/bind will see the new generation_id
    and enter RECONCILING (see esp-kiosk/esp/mesflow_app.cpp). admin-only
    (tighter than the other kiosk-management routes' admin+manager) because
    this is a cluster-wide DR signal, not routine kiosk administration."""
    try:
        body=request.get_json(silent=True) or {}
        reason=str(body.get('reason') or '').strip()
        if not reason: raise ValueError('reason required -- record why this generation was bumped')
        generation=ServerGenerationRepository().bump(reason,str(session.get('username','')))
        AuditRepository().log(str(session.get('username','')),'SERVER_GENERATION_BUMP','server_generation','1',{'reason':reason,'generation_id':generation['generation_id']})
        return jsonify(ok=True,generation=generation)
    except Exception as exc:return err(exc)


@bp.get('/lookup')
def legacy_lookup():
    qr=str(request.args.get('qr') or '').strip(); device=str(request.headers.get('X-Device-ID') or '')
    try:
        if not qr: raise ValueError('qr required')
        if qr.upper().startswith('WF|EMP|'):
            key=qr.split('|')[-1]
            row=KioskRepositoryLookup.employee(qr,key)
            if not row: raise NotFoundError('employee not found')
            active=WorkSessionRepository().list_open_for_employee(row['id'])
            if device: KioskEventRepository().ingest({'event_uuid':f'{device}-SCAN-EMP-{uuid.uuid4()}','device_uuid':device,'event_type':'SCAN_EMPLOYEE','severity':'INFO','message':f"Quét nhân viên {row['employee_no']}",'employee_id':row['id'],'payload':{'qr':qr}})
            # Không trả lại 'qr': cùng lý do như /api/kiosk-web/scan -- chuỗi
            # thẻ là thông tin xác thực, còn endpoint này thì ẩn danh HOÀN TOÀN
            # (không cần cả device) và nginx còn phục vụ nó trên cổng 80 không
            # mã hoá. Thiết bị vừa tự quét ra chuỗi đó nên không cần nhận lại.
            return jsonify(ok=True,type='worker',worker={'id':row['id'],'code':row['employee_no'],'employee_code':row['employee_no'],'name':row['name']},active_sessions=active)
        # Both Operation payload shapes, because this is the endpoint the
        # LEGACY ESP firmware calls to validate a scan before letting the
        # worker proceed. 'WF|OPID|4243'.startswith('WF|OP|') is False -- the
        # fifth character is 'I', not '|' -- so an id-based label (every SETUP
        # label carries one) used to fall through to 'unsupported qr' and came
        # back as a 400 the device rendered as an invalid QR. The same payload
        # already worked on every other path (legacy_group_start, offline
        # sync, kiosk v2, /api/kiosk-web/scan); only this pre-scan check was
        # missed, which is what made the gap invisible.
        if qr.upper().startswith('WF|OP|') or qr.upper().startswith('WF|OPID|'):
            key=qr.split('|')[-1]
            row=KioskRepositoryLookup.operation(qr,key)
            if not row: raise NotFoundError('operation not found')
            if device:
                payload={'qr':qr}
                # Only a kiosk that PROVES its identity (token) may steer its
                # own cache recency; the raw header of this anonymous endpoint
                # never can (it is still logged as before).
                verified=_token_verified_kiosk_uuid()
                if verified: payload['kiosk_uuid']=verified
                KioskEventRepository().ingest({'event_uuid':f'{device}-SCAN-OP-{uuid.uuid4()}','device_uuid':device,'event_type':'SCAN_OPERATION','severity':'INFO','message':f"Quét OP {row['code']}",'operation_id':row['id'],'payload':payload})
            # BUG (found 2026-08-22): this is the endpoint the ESP32 kiosk actually
            # calls to validate an OP QR (/api/kiosk-web/scan's po_status check
            # never runs here). Without this, scanning an Operation whose PO has
            # already COMPLETED/CANCELLED or was never Started returned ok=True --
            # the kiosk let the worker proceed to enter quantity, and the real
            # rejection only surfaced (or didn't -- see esp.ino's offline-sync
            # "rejected" handling) once WorkSessionRepository.start() ran, deep in
            # the async offline-sync path, long after the worker had moved on.
            if str(row.get('po_status') or '').upper()!='IN_PROGRESS':
                raise ConflictError(f"PO {row.get('po_code') or ''} chưa Start hoặc đang tạm dừng")
            # Additive (old firmware filters them out): the op's own status so a
            # kiosk never caches a terminal op it learned online, and the same
            # ambiguity evidence the working set carries, judged by the real
            # resolver over every operation.
            from mesflow.domain.kiosk_working_set import operation_alias_flags
            return jsonify(ok=True,type='operation',operation={'id':row['id'],'code':row['code'],'name':row['name'],'qr':row['qr'],'po':row['po_code'],'part':row['part_code'],
                'status':row.get('status'),'po_status':row.get('po_status'),'alias_flags':operation_alias_flags(row),
                'cacheable':OfflineSyncRepository().cacheable(int(row['id']))})
        raise ValueError('unsupported qr')
    except Exception as exc:return err(exc)

@bp.post('/session/group/start')
def legacy_group_start():
    body=request.get_json(silent=True) or {}
    try:
        # work_sessions.uq_open_session_per_employee (one
        # partial unique index, WHERE status='OPEN') means a SECOND start()
        # for the same employee within one "group" was ALWAYS guaranteed to
        # ConflictError -- start() commits its own transaction per call, so
        # this reliably left OP1 committed/OPEN and the whole API response
        # an error: a real partial-write bug.
        # Rather than build atomic multi-session START semantics the real
        # business rule doesn't actually support (an employee can only ever
        # have ONE open session -- confirmed at the schema level, not a
        # guess), reject a multi-operation group BEFORE creating anything.
        operation_qrs=list(body.get('operation_qrs') or [])
        if len(operation_qrs)>1:
            raise ConflictError(
                'Một nhân viên chỉ có thể có một phiên làm việc đang mở -- không thể Start nhiều Operation cùng lúc cho một nhân viên. '
                'Hãy Start từng Operation một lượt.'
            )
        identity=_require_device_token(_legacy_kiosk_identity(body))
        device=str(identity['device_uuid'])
        emp=KioskRepositoryLookup.employee(str(body.get('worker_qr') or ''),str(body.get('worker_qr') or '').split('|')[-1])
        if not emp: raise NotFoundError('employee not found')
        station=KioskRepositoryLookup.station(str(body.get('station_id') or request.headers.get('X-Station-ID') or ''))
        ids=[]; group=str(body.get('batch_token') or f'GROUP-{uuid.uuid4()}')
        for idx,oqr in enumerate(operation_qrs):
            op=KioskRepositoryLookup.operation(str(oqr),str(oqr).split('|')[-1])
            if not op: raise NotFoundError('operation not found')
            out=WorkSessionRepository().start({'request_id':group if idx==0 else f'{group}-{idx}','employee_id':emp['id'],'operation_id':op['id'],'station_id':station['id'] if station else None,'device_uuid':device})
            ids.append(out['session']['id'])
            KioskEventRepository().ingest({'event_uuid':f'{group}-{idx}-START','device_uuid':device or 'LEGACY','station_id':station['id'] if station else None,'event_type':'SESSION_START','severity':'INFO','message':f"Bắt đầu phiên làm việc cho OP {op['code']}",'session_id':out['session']['id'],'operation_id':op['id'],'employee_id':emp['id'],'payload':body})
        return jsonify(ok=True,group_id=group,session_ids=ids)
    except Exception as exc:return err(exc)

@bp.post('/session/group/finish')
def legacy_group_finish():
    body=request.get_json(silent=True) or {}
    try:
        identity=_require_device_token(_legacy_kiosk_identity(body))
        device=str(identity['device_uuid'])
        station=KioskRepositoryLookup.station(str(body.get('station_id') or request.headers.get('X-Station-ID') or ''))
        results=list(body.get('results') or [])
        token=str(body.get('finish_token') or f'FINISH-{uuid.uuid4()}')
        # Atomic: finish_many() drives every item under
        # ONE shared transaction (execution.py), so this either fully
        # succeeds or fully rolls back, never a partial batch.
        items=[(int(item['session_id']),{'request_id':token if idx==0 else f'{token}-{idx}','good_qty':item.get('good_qty',0),'defect_qty':item.get('defect_qty',0),'rework_qty':item.get('rework_qty',0),'note':item.get('note','')})
               for idx,item in enumerate(results)]
        outs=WorkSessionRepository().finish_many(items)
        finished=[]
        for idx,(item,out) in enumerate(zip(results,outs)):
            sess=out['session']
            sid=int(item['session_id']); finished.append(sid)
            KioskEventRepository().ingest({'event_uuid':f'{token}-{idx}-FINISH','device_uuid':device or 'LEGACY','station_id':station['id'] if station else sess.get('station_id'),'event_type':'QUANTITY_REPORTED','severity':'ERROR' if int(item.get('defect_qty') or 0)>0 else 'INFO','message':f"Nhập SL đạt {item.get('good_qty',0)}, lỗi {item.get('defect_qty',0)}, sửa được {item.get('rework_qty',0)}",'session_id':sid,'operation_id':sess.get('operation_id'),'employee_id':sess.get('employee_id'),'payload':body})
        return jsonify(ok=True,group_id=body.get('session_group_id'),finished_session_ids=finished)
    except Exception as exc:return err(exc)


# ---------------------------------------------------------------- setup (chuẩn bị máy)
@bp.get('/operations/<int:operation_id>/setup')
@login_required
def get_operation_setup(operation_id:int):
    try:
        return jsonify(ok=True,**SetupRepository().get_for_operation(operation_id))
    except Exception as exc:
        return err(exc)


@bp.put('/operations/<int:operation_id>/setup')
@roles_required('admin','manager','supervisor')
def configure_operation_setup(operation_id:int):
    try:
        return jsonify(**SetupRepository().configure(operation_id,request.get_json(silent=True) or {}))
    except Exception as exc:
        return err(exc)


@bp.post('/setup-sessions/<int:session_id>/complete')
@login_required
def complete_setup_session(session_id:int):
    """Close a setup session from the browser kiosk. Records history; it
    unlocks nothing -- production was never blocked by setup state."""
    try:
        return jsonify(**SetupRepository().complete(session_id,
            actor_username=str(session.get('username') or '')))
    except Exception as exc:
        return err(exc)
