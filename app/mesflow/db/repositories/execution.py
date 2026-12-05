from __future__ import annotations
import hashlib,hmac,re,secrets
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID
from psycopg.types.json import Jsonb
from typing import Any
from mesflow.domain.policy import (PRODUCTION_TYPE, REWORK_TYPE, SETUP_TYPE, is_support,
                                   type_is_sql, type_value_sql)
from mesflow.db.connection import transaction,fetch_all,fetch_one
from .base import NotFoundError,ConflictError,RepositoryError,SessionChangedError
from .production_state import lock_idempotency_key,lock_startable_operation,reconcile_operation_and_po,lock_production_order_for_operation_first
from .scheduling import dispatch_state_from_db
from mesflow.domain.audit import record_audit
from mesflow.domain.trace import record_event,record_quantities
from mesflow.core.time_policy import trusted_event_time

# Bộ lọc/biểu thức loại Operation lấy từ mesflow.domain.policy -- KHÔNG chép
# lại COALESCE(...) hay tên loại ở từng câu truy vấn.
TYPE_VALUE_O = type_value_sql('o')
IS_SETUP_BARE = type_is_sql(SETUP_TYPE, '')


def _parse_client_timestamp(value):
    """Best-effort parse of a timestamp a client echoed back to us, tolerant
    of either serialization this codebase's own JSON responses can produce
    for a bare datetime -- Flask's default provider emits RFC 822 ("Thu, 27
    Aug 2026 17:55:09 GMT") unless a route pre-converts via _json_safe
    (ISO 8601). SessionChangedError's own comparison must not care which
    one the caller happened to hold, only whether the two values mean the
    same instant. Returns None (never raises) on anything unparseable --
    the caller then falls back to a raw string compare, which still
    correctly flags "different" for a genuinely different value."""
    if not isinstance(value,str) or not value.strip(): return None
    try: return datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError: pass
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value)
    except (TypeError, ValueError): return None


def _json_safe(value: Any):
    """Convert database values to objects safe for JSON/JSONB serialization."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value




def _find_employee_session_overlap(cur, employee_id:int, started_at, ended_at=None, exclude_session_id:int|None=None, operation_id:int|None=None):
    """Return one conflicting session using PostgreSQL half-open time ranges [start, end).

    `operation_id` THU HẸP phép so về đúng một Operation, và mọi nơi CHẶN đều
    truyền nó vào.

    Vì sao: từ migration 0054 một nhân viên được giữ nhiều session OPEN, miễn là
    trên các Operation KHÁC nhau -- người trông 2-3 máy cùng lúc là chuyện bình
    thường ngoài xưởng. Kể từ đó "hai session của cùng một người chồng giờ nhau"
    KHÔNG còn là lỗi: đó chính là thứ tính năng này tồn tại để ghi lại. Giữ
    nguyên phép so trên mọi Operation thì kết thúc OP1 trong lúc OP2 còn mở sẽ
    bị chính hàm này từ chối -- tính năng tự chặn mình.

    Thứ VẪN là lỗi, và là lý do hàm này còn sống: chồng giờ trên CÙNG một
    Operation. Một người không thể chạy cùng một công đoạn hai lần cùng lúc, nên
    đó luôn là dữ liệu sai (sửa tay nhầm giờ, hoặc đồng hồ thiết bị nhảy).

    Gọi KHÔNG kèm `operation_id` giữ nguyên nghĩa cũ -- so với mọi Operation --
    dành cho nơi muốn LIỆT KÊ chồng lấn để soi, không phải để chặn.
    """
    params=[employee_id]
    exclude_sql=''
    if exclude_session_id is not None:
        exclude_sql=' AND ws.id<>%s'
        params.append(exclude_session_id)
    if operation_id is not None:
        exclude_sql+=' AND ws.operation_id=%s'
        params.append(operation_id)
    params.extend([started_at,ended_at])
    # GREATEST(...,lower_bound) guard on both sides: same fix as
    # db/repositories/exceptions.py's reconcile() query (2026-08-27) --
    # tstzrange() raises "range lower bound must be less than or equal to
    # range upper bound" for any (started_at, ended_at) pair where
    # ended_at < started_at. On the DB side that's a pre-existing malformed
    # session (its own dedicated INVALID_TIME check flags it -- this query
    # shouldn't crash on it while looking for overlaps of a *different*
    # session). On the caller side (started_at/ended_at params), an admin
    # correcting a session with an accidentally-swapped start/end would
    # otherwise get a raw DB exception here instead of a clean conflict
    # check. Found live 2026-09-03 -- this copy of the pattern hadn't been
    # fixed when the other one was.
    cur.execute(f"""SELECT ws.id,ws.status,ws.started_at,ws.ended_at,o.code operation_code,o.name operation_name
        FROM work_sessions ws LEFT JOIN operations o ON o.id=ws.operation_id
        WHERE ws.employee_id=%s {exclude_sql}
          AND tstzrange(ws.started_at,GREATEST(COALESCE(ws.ended_at,'infinity'::timestamptz),ws.started_at),'[)')
              && tstzrange(%s::timestamptz,GREATEST(COALESCE(%s::timestamptz,'infinity'::timestamptz),%s::timestamptz),'[)')
        ORDER BY ws.started_at LIMIT 1""",params+[started_at])
    return cur.fetchone()

def _raise_overlap(conflict):
    if conflict:
        label=conflict.get('operation_code') or conflict.get('operation_name') or conflict.get('id')
        raise ConflictError(f"Khoảng thời gian này trùng với phiên làm việc #{conflict['id']} ({label}). Hãy điều chỉnh giờ bắt đầu hoặc giờ kết thúc.")



def _operation_flow(cur, operation_id:int):
    cur.execute("""SELECT o.id,o.code,o.production_order_id,o.input_flow_enabled,o.input_source_operation_id,
                          o.input_source_kind,o.defects_consume_input,COALESCE(o.done_qty,0) done_qty,
                          COALESCE(o.defect_qty,0) defect_qty,COALESCE(o.rework_qty,0) rework_qty
                   FROM operations o WHERE o.id=%s FOR UPDATE""",(operation_id,))
    return cur.fetchone()

def _validate_and_upsert_input_consumption(cur, *, session_id:int, target_operation_id:int, good_qty:int, defect_qty:int, origin:str='RUNTIME'):
    """Validate shared upstream stock and upsert the session ledger row atomically."""
    target=_operation_flow(cur,target_operation_id)
    if not target:
        raise NotFoundError('operation not found')
    source_id=target.get('input_source_operation_id') if target.get('input_flow_enabled') else None
    if not source_id:
        cur.execute('DELETE FROM operation_input_consumptions WHERE session_id=%s',(session_id,))
        return None
    cur.execute("SELECT id,code,production_order_id,COALESCE(done_qty,0) done_qty,COALESCE(repaired_qty,0) repaired_qty FROM operations WHERE id=%s FOR UPDATE",(source_id,))
    source=cur.fetchone()
    if not source or source['production_order_id']!=target['production_order_id']:
        raise ConflictError('OP nguồn đầu vào không hợp lệ')
    consume_good=max(int(good_qty or 0),0)
    consume_defect=max(int(defect_qty or 0),0) if target.get('defects_consume_input') else 0
    requested=consume_good+consume_defect
    source_kind=str(target.get('input_source_kind') or 'GOOD').upper()
    if source_kind not in ('GOOD','REWORK'):
        source_kind='GOOD'
    # Repaired pieces belong to BOTH numbers on the source operation: a repair
    # credits done_qty and repaired_qty with the same physical pieces
    # (rework.py, migration 0044). Budgeting the two kinds independently --
    # which is what filtering this sum by source_qty_kind alone did --
    # therefore handed the same pieces to a GOOD-fed successor and a REWORK-fed
    # one. Proven at 104 pieces drawn from an operation that produced 98
    # (tests/integration/test_rework_input_flow_supply.py).
    #
    # done_qty is the physical ceiling for every kind, because a repaired piece
    # is a good piece; repaired_qty only ADDITIONALLY caps how many of those
    # may be claimed specifically as REWORK. A pure-GOOD graph (no REWORK-fed
    # successor anywhere) is unaffected: consumed_total then equals the GOOD
    # total this used to compute.
    #
    # repaired_qty, not rework_qty, since 0051 split the column: the REWORK
    # pool is the pieces the bench actually RECOVERED and handed back as good
    # output. rework_qty is now only the declaration of how many were repairable,
    # and feeding a successor off that would let it consume pieces still sitting
    # in the repair queue -- unrepaired, and not part of done_qty.
    cur.execute("""SELECT COALESCE(SUM(good_qty_consumed+defect_qty_consumed),0) consumed_total,
                     COALESCE(SUM(good_qty_consumed+defect_qty_consumed)
                              FILTER (WHERE source_qty_kind=%s),0) consumed_kind
                   FROM operation_input_consumptions
                   WHERE source_operation_id=%s AND session_id<>%s""",(source_kind,source_id,session_id))
    totals=cur.fetchone() or {}
    consumed=int(totals.get('consumed_kind') or 0)
    consumed_total=int(totals.get('consumed_total') or 0)
    produced=int(source.get('done_qty') or 0)
    supplied=int(source.get('repaired_qty') or 0) if source_kind=='REWORK' else produced
    available=max(produced-consumed_total,0)
    if source_kind=='REWORK':
        available=min(available,max(supplied-consumed,0))
    if requested>available:
        if supplied<=0:
            label='lỗi sửa được' if source_kind=='REWORK' else 'sản lượng đạt'
            raise ConflictError(
                f"OP nguồn {source.get('code') or source_id} chưa có {label} để cấp. "
                "Hãy kết thúc ít nhất một session OP nguồn và nhập số lượng trước."
            )
        label='rework' if source_kind=='REWORK' else 'đạt'
        raise ConflictError(
            f"Đầu vào {label} khả dụng chỉ còn {available} sản phẩm từ OP nguồn {source.get('code') or source_id}. "
            f"Tổng đã phân bổ cho các OP đích khác: {consumed_total}."
        )
    cur.execute("""INSERT INTO operation_input_consumptions(
                       source_operation_id,target_operation_id,session_id,good_qty_consumed,defect_qty_consumed,source_qty_kind,origin,updated_at
                   ) VALUES(%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)
                   ON CONFLICT(session_id) DO UPDATE SET
                       source_operation_id=EXCLUDED.source_operation_id,
                       target_operation_id=EXCLUDED.target_operation_id,
                       good_qty_consumed=EXCLUDED.good_qty_consumed,
                       defect_qty_consumed=EXCLUDED.defect_qty_consumed,
                       source_qty_kind=EXCLUDED.source_qty_kind,
                       origin=EXCLUDED.origin,updated_at=CURRENT_TIMESTAMP
                   RETURNING *""",(source_id,target_operation_id,session_id,consume_good,consume_defect,source_kind,origin))
    return cur.fetchone()


class KioskRepository:
    @staticmethod
    def validate_device_name(value):
        if not isinstance(value, str):
            raise ValueError('Tên kiosk phải là chuỗi.')
        name=value.strip()
        if not name:
            raise ValueError('Tên kiosk không được để trống.')
        if len(name.encode('utf-8'))>63:
            raise ValueError('Tên kiosk quá dài, hãy dùng tên ngắn hơn.')
        if any(ord(char)<32 or ord(char)==127 for char in name):
            raise ValueError('Tên kiosk không được chứa ký tự điều khiển.')
        return name

    @staticmethod
    def _ensure_display_number(cur,row,*,approved=False):
        """Allocate once in the caller's transaction, never from device input."""
        if (row.get('display_number') is not None or
                str(row['device_uuid']).upper().startswith('WEB-') or
                (not approved and row.get('status')!='ACTIVE')):
            return row
        # A separate transaction here could deadlock against the caller's
        # upsert/update. Lock and re-read with this same cursor instead.
        cur.execute('SELECT display_number FROM kiosk_identities WHERE id=%s FOR UPDATE',(row['id'],))
        current=cur.fetchone()
        if not current: raise NotFoundError('kiosk identity not found')
        if current['display_number'] is None:
            cur.execute("""UPDATE kiosk_identities
                SET display_number=nextval('kiosk_display_number_seq')
                WHERE id=%s RETURNING display_number""",(row['id'],))
            current=cur.fetchone()
        row['display_number']=current['display_number']
        return row

    def rename(self,identity_id:int,name):
        name=self.validate_device_name(name)
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id,device_uuid,device_name FROM kiosk_identities WHERE id=%s FOR UPDATE",(identity_id,))
                row=cur.fetchone()
                if not row: raise NotFoundError('kiosk identity not found')
                previous=row['device_name']
                if previous==name:
                    return row,False,previous
                cur.execute("""UPDATE kiosk_identities SET device_name=%s,updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s RETURNING id,device_uuid,device_name""",(name,identity_id))
                return cur.fetchone(),True,previous

    def register(self,data:dict[str,Any]):
        device_uuid=str(data.get('device_uuid','')).strip()
        if not device_uuid: raise ValueError('device_uuid required')
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO kiosk_identities(device_uuid,device_name,firmware_version,last_ip,last_seen_at)
                VALUES(%s,%s,%s,%s,CURRENT_TIMESTAMP)
                ON CONFLICT(device_uuid) DO UPDATE SET device_name=CASE WHEN btrim(kiosk_identities.device_name)<>'' THEN kiosk_identities.device_name ELSE EXCLUDED.device_name END,
                firmware_version=EXCLUDED.firmware_version,last_ip=EXCLUDED.last_ip,last_seen_at=CURRENT_TIMESTAMP
                RETURNING *""",(device_uuid,str(data.get('device_name','')),str(data.get('firmware_version','')),str(data.get('last_ip',''))))
                return self._ensure_display_number(cur,cur.fetchone())
    def approve(self,identity_id:int,station_id:int):
        token=secrets.token_urlsafe(32); token_hash=hashlib.sha256(token.encode()).hexdigest()
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE kiosk_identities SET station_id=%s,status='ACTIVE',token_hash=%s,credential_revoked_at=NULL,updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *",(station_id,token_hash,identity_id))
                row=cur.fetchone()
                if not row: raise NotFoundError('kiosk identity not found')
                return self._ensure_display_number(cur,row),token
    def verify_token(self,device_uuid:str,token:str):
        row=fetch_one("SELECT * FROM kiosk_identities WHERE device_uuid=%s AND status='ACTIVE'",(device_uuid,))
        if not row or not self.token_matches(row.get('token_hash'),token):
            raise RepositoryError('invalid kiosk token')
        return row
    def verify_token_any(self,token:str):
        token=str(token or '').strip()
        if not token:
            raise RepositoryError('missing kiosk token')
        token_hash=hashlib.sha256(token.encode()).hexdigest()
        row=fetch_one("SELECT * FROM kiosk_identities WHERE token_hash=%s AND status='ACTIVE' ORDER BY updated_at DESC,id DESC LIMIT 1",(token_hash,))
        if not row:
            raise RepositoryError('invalid kiosk token')
        return row
    # Identity columns an authenticated heartbeat refreshes, and the device
    # details (migration 0063) it reports. Unauthenticated heartbeats touch
    # none of them -- see record_unverified_heartbeat().
    _HB_IDENTITY_FIELDS=('firmware_version','firmware_build','hardware_model','hardware_profile','firmware_artifact_id',
                         'ota_capable','boot_id','uptime_seconds','boot_reason')
    _HB_DETAIL_FIELDS=('details_schema_version','wifi_ssid','reported_mac','reported_local_ip','reported_server_origin',
                       'observed_server_origin','boot_count','reset_reason','abnormal_boot_streak')

    _HB_VOLATILE_FIELDS=frozenset({'uptime_seconds'})

    @staticmethod
    def token_matches(token_hash:Any,token:Any)->bool:
        """Constant-time check of a presented kiosk token against the stored
        sha256. An identity without a stored hash never matches."""
        token=str(token or '').strip();stored=str(token_hash or '')
        if not token or not stored: return False
        return hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(),stored)

    def heartbeat(self,device_uuid:str,data:dict[str,Any],details:dict[str,Any]|None=None):
        """Record a heartbeat that ALREADY proved the kiosk token (callers:
        /kiosk/heartbeat, /station/heartbeat and /kiosk/v2/heartbeat after
        token_matches). `details` is mesflow.domain.kiosk_details output.

        The kiosk_status row is refreshed every time (it is the liveness
        signal). The identity row is written only when a value changed or the
        verified timestamp is older than a minute, so a steady kiosk costs one
        identity write per minute, not one per heartbeat, and no audit row."""
        from mesflow.domain import kiosk_details as kd
        with transaction() as conn:
            with conn.cursor() as cur:
                cols=','.join(self._HB_IDENTITY_FIELDS+self._HB_DETAIL_FIELDS)
                cur.execute(f"""SELECT id,device_uuid,status,station_id,display_number,{cols},
                    boot_seen_at>CURRENT_TIMESTAMP-INTERVAL '15 minutes' boot_recent,
                    (details_verified_at IS NULL OR details_verified_at<CURRENT_TIMESTAMP-INTERVAL '60 seconds') verified_due
                    FROM kiosk_identities WHERE device_uuid=%s AND status='ACTIVE' FOR UPDATE""",(device_uuid,))
                current=cur.fetchone()
                if not current: raise NotFoundError('active kiosk identity not found')
                uptime=kd.bounded_int(data.get('uptime_seconds'),0,kd.MAX_UPTIME_SECONDS) or 0
                new={'firmware_version':str(data.get('firmware_version') or data.get('app_version') or '')[:80],
                     'firmware_build':str(data.get('firmware_build') or '')[:80],
                     'hardware_model':str(data.get('hardware_model') or '')[:80],
                     'hardware_profile':str(data.get('hardware_profile') or '')[:80],
                     'firmware_artifact_id':str(data.get('firmware_artifact_id') or '')[:64],
                     'ota_capable':bool(data.get('ota_capable',False)),
                     'boot_id':str(data.get('boot_id') or '')[:120],
                     'uptime_seconds':uptime,
                     'boot_reason':str(data.get('boot_reason') or '')[:120]}
                if details is not None:
                    new.update({k:details.get(k) for k in self._HB_DETAIL_FIELDS})
                new_boot=new['boot_id']
                boot_loop=bool(new_boot and current.get('boot_id') and new_boot!=current.get('boot_id') and current.get('boot_recent') and uptime<300)
                identity={k:current[k] for k in ('id','device_uuid','status','station_id','display_number')}
                # uptime_seconds moves on every heartbeat (firmware sends
                # millis()/1000), so it never counts as a change by itself; it
                # is refreshed with the once-a-minute verified write instead.
                changed=[k for k,v in new.items() if k not in self._HB_VOLATILE_FIELDS and v!=current.get(k)]
                if changed or current.get('verified_due'):
                    assignments=','.join(f'{k}=%s' for k in new)
                    cur.execute(f"""UPDATE kiosk_identities SET {assignments},
                                   boot_seen_at=CASE WHEN boot_id<>%s AND %s<>'' THEN CURRENT_TIMESTAMP ELSE boot_seen_at END,
                                   details_verified_at=CURRENT_TIMESTAMP,
                                   last_seen_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                                   WHERE id=%s
                                   RETURNING id,device_uuid,status,station_id,display_number""",
                                (*new.values(),new_boot,new_boot,current['id']))
                    identity=cur.fetchone()
                identity=self._ensure_display_number(cur,identity)
                cur.execute("""INSERT INTO kiosk_status(device_uuid,station_id,ui_state,health_state,queue_size,wifi_rssi,free_heap,last_error,last_heartbeat_at,updated_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
                ON CONFLICT(device_uuid) DO UPDATE SET station_id=EXCLUDED.station_id,ui_state=EXCLUDED.ui_state,
                health_state=EXCLUDED.health_state,queue_size=EXCLUDED.queue_size,wifi_rssi=EXCLUDED.wifi_rssi,
                free_heap=EXCLUDED.free_heap,last_error=EXCLUDED.last_error,last_heartbeat_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                RETURNING *""",(device_uuid,identity['station_id'],str(data.get('ui_state') or 'UNKNOWN')[:40],str(data.get('health_state') or 'OK')[:40],
                                 kd.bounded_int(data.get('queue_size'),0,1_000_000) or 0,kd.bounded_int(data.get('wifi_rssi'),-127,0),
                                 kd.bounded_int(data.get('free_heap'),0,2**31-1),'OTA_BOOT_LOOP_SUSPECTED' if boot_loop else str(data.get('last_error') or '')[:500]))
                status=cur.fetchone()
                status['display_number']=identity.get('display_number')
                return status

    def record_unverified_heartbeat(self,device_uuid:str)->None:
        """A heartbeat for an ACTIVE identity that did not prove its token.
        Only the "seen unverified" marker moves, at most once a minute; the
        identity, its network details, kiosk_status and the online state are
        left exactly as the last authenticated heartbeat set them."""
        from mesflow.db.connection import execute
        execute("""UPDATE kiosk_identities SET last_unverified_heartbeat_at=CURRENT_TIMESTAMP
                   WHERE device_uuid=%s AND status='ACTIVE'
                   AND (last_unverified_heartbeat_at IS NULL OR last_unverified_heartbeat_at<CURRENT_TIMESTAMP-INTERVAL '60 seconds')""",
                (device_uuid,))

    # "Cần duyệt lại" hint (migration 0066). The refusal is UNAUTHENTICATED,
    # so it is only a hint: bounded to known ACTIVE identities, written at
    # most once a minute, counted per 24 h window, and it never changes
    # status/token/approval. The overview shows it only when the refusal is
    # newer than the last verified heartbeat AND that heartbeat is >2 min old:
    # a kiosk still proving its token every minute can never be flagged by a
    # forged refusal (deliberate; a genuine case waits at most ~2 min).
    REFUSED_BIND_HINT_HOURS=24
    REFUSED_BIND_RATE_SECONDS=60

    def record_refused_bind(self,device_uuid:str)->None:
        from mesflow.db.connection import execute
        execute("""UPDATE kiosk_identities SET
                     refused_bind_count=CASE WHEN last_refused_bind_at IS NULL
                         OR last_refused_bind_at<CURRENT_TIMESTAMP-make_interval(hours=>%s) THEN 1
                         ELSE LEAST(refused_bind_count,1000000)+1 END,
                     last_refused_bind_at=CURRENT_TIMESTAMP
                   WHERE device_uuid=%s AND status='ACTIVE'
                   AND (last_refused_bind_at IS NULL OR last_refused_bind_at<CURRENT_TIMESTAMP-make_interval(secs=>%s))""",
                (self.REFUSED_BIND_HINT_HOURS,device_uuid,self.REFUSED_BIND_RATE_SECONDS))

    def heartbeat_web_demo(self,device_uuid:str,data:dict[str,Any]):
        """Heartbeat for the browser demo kiosk.

        Only WEB-* identities are accepted. This keeps the demo path separate
        from hardware kiosks, which still require an approved token.
        """
        device_uuid=str(device_uuid or '').strip()
        if not device_uuid.upper().startswith('WEB-'):
            raise ValueError('web kiosk device_uuid must start with WEB-')
        device_name=str(data.get('device_name') or 'Web Kiosk Demo').strip()[:120]
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM kiosk_identities WHERE device_uuid=%s FOR UPDATE",(device_uuid,))
                existing=cur.fetchone()
                if existing and str(existing.get('status') or '').upper()!='ACTIVE':
                    from mesflow.domain.errors import PermissionDeniedError
                    raise PermissionDeniedError(
                        f"Kiosk '{device_uuid}' đang ở trạng thái {existing.get('status')} -- chỉ quản trị viên mới có thể kích hoạt lại."
                    )
                cur.execute("""INSERT INTO kiosk_identities(device_uuid,device_name,firmware_version,last_ip,last_seen_at,status,updated_at)
                    VALUES(%s,%s,%s,%s,CURRENT_TIMESTAMP,'ACTIVE',CURRENT_TIMESTAMP)
                    ON CONFLICT(device_uuid) DO UPDATE SET device_name=CASE WHEN btrim(kiosk_identities.device_name)<>'' THEN kiosk_identities.device_name ELSE EXCLUDED.device_name END,
                    firmware_version=EXCLUDED.firmware_version,last_ip=EXCLUDED.last_ip,last_seen_at=CURRENT_TIMESTAMP,
                    status='ACTIVE',updated_at=CURRENT_TIMESTAMP
                    RETURNING station_id""",
                    (device_uuid,device_name,str(data.get('firmware_version') or 'WEB-DEMO'),str(data.get('last_ip') or '')))
                identity=cur.fetchone() or {}
                cur.execute("""INSERT INTO kiosk_status(device_uuid,station_id,ui_state,health_state,queue_size,wifi_rssi,free_heap,last_error,last_heartbeat_at,updated_at)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
                    ON CONFLICT(device_uuid) DO UPDATE SET station_id=EXCLUDED.station_id,ui_state=EXCLUDED.ui_state,
                    health_state=EXCLUDED.health_state,queue_size=EXCLUDED.queue_size,wifi_rssi=EXCLUDED.wifi_rssi,
                    free_heap=EXCLUDED.free_heap,last_error=EXCLUDED.last_error,last_heartbeat_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                    RETURNING *""",
                    (device_uuid,identity.get('station_id'),str(data.get('ui_state') or 'READY'),
                     str(data.get('health_state') or 'OK'),int(data.get('queue_size',0) or 0),
                     data.get('wifi_rssi'),data.get('free_heap'),str(data.get('last_error') or '')))
                return cur.fetchone()

    def management_overview(self):
        generation=fetch_one("SELECT cluster_id,generation_id,bumped_at,bumped_by,reason FROM server_generation WHERE id=1") or {}
        summary=fetch_one("""SELECT
          COUNT(*) identity_count,
          COUNT(*) FILTER (WHERE ki.status='PENDING') pending_count,
          COUNT(*) FILTER (WHERE ki.status='ACTIVE') active_count,
          COUNT(*) FILTER (WHERE ks.last_heartbeat_at>=CURRENT_TIMESTAMP-INTERVAL '2 minutes') online_count,
          COUNT(*) FILTER (WHERE ks.last_error<>'' OR ks.health_state IN ('ERROR','DEGRADED')) error_count,
          (SELECT COUNT(*) FROM kiosk_client_events WHERE status='rejected') offline_conflict_count,
          COUNT(*) FILTER (WHERE ki.status='ACTIVE' AND ki.last_generation_id<>'' AND ki.last_generation_id<>(SELECT generation_id FROM server_generation WHERE id=1)) reconciling_count,
          COUNT(*) FILTER (WHERE (ki.status='ACTIVE' AND ki.last_refused_bind_at>CURRENT_TIMESTAMP-INTERVAL '24 hours'
            AND ki.last_refused_bind_at>COALESCE(ks.last_heartbeat_at,'-infinity'::timestamptz)
            AND COALESCE(ks.last_heartbeat_at,'-infinity'::timestamptz)<CURRENT_TIMESTAMP-INTERVAL '2 minutes')) reapproval_count
        FROM kiosk_identities ki LEFT JOIN kiosk_status ks ON ks.device_uuid=ki.device_uuid""") or {}
        kiosks=fetch_all("""SELECT ki.id,ki.device_uuid,ki.device_id,ki.device_name,ki.display_number,ki.station_id,ki.status,ki.firmware_version,ki.last_ip,ki.last_seen_at,ki.created_at,
          ki.hardware_profile,CASE WHEN ki.status='PENDING' THEN upper(left(ki.enroll_secret_hash,6)) ELSE '' END enrollment_code,ki.enroll_station_code,ki.enroll_approved_until,
          COALESCE(ki.status='PENDING' AND ki.enroll_approved_until>CURRENT_TIMESTAMP,FALSE) enrollment_window_open,
          ki.last_sequence_received,ki.duplicate_replay_count,ki.last_generation_id,
          ki.firmware_build,ki.uptime_seconds,ki.boot_reason,ki.details_schema_version,ki.wifi_ssid,ki.reported_mac,ki.reported_local_ip,
          ki.reported_server_origin,ki.observed_server_origin,ki.boot_count,ki.reset_reason,ki.abnormal_boot_streak,
          ki.details_verified_at,ki.last_unverified_heartbeat_at,NULLIF(ki.usb_provision_mac,'') usb_provision_mac,
          ki.last_refused_bind_at,ki.refused_bind_count,COALESCE((ki.status='ACTIVE' AND ki.last_refused_bind_at>CURRENT_TIMESTAMP-INTERVAL '24 hours'
            AND ki.last_refused_bind_at>COALESCE(ks.last_heartbeat_at,'-infinity'::timestamptz)
            AND COALESCE(ks.last_heartbeat_at,'-infinity'::timestamptz)<CURRENT_TIMESTAMP-INTERVAL '2 minutes'),FALSE) reapproval_hint,
          CURRENT_TIMESTAMP server_now,
          s.code station_code,s.name station_name,s.workshop,s.production_line,
          ks.ui_state,ks.health_state,ks.queue_size,ks.wifi_rssi,ks.free_heap,ks.last_error,ks.last_heartbeat_at,
          CASE WHEN ks.last_heartbeat_at>=CURRENT_TIMESTAMP-INTERVAL '2 minutes' THEN TRUE ELSE FALSE END online,
          CASE WHEN ki.status='ACTIVE' AND ki.last_generation_id<>'' AND ki.last_generation_id<>%s THEN TRUE ELSE FALSE END generation_stale,
          (SELECT COUNT(*) FROM kiosk_events ke WHERE ke.device_uuid=ki.device_uuid AND ke.status='OPEN' AND ke.severity IN ('ERROR','CRITICAL')) open_error_count,
          (SELECT MAX(ke.occurred_at) FROM kiosk_events ke WHERE ke.device_uuid=ki.device_uuid) last_event_at,
          (SELECT COUNT(*) FROM kiosk_client_events ce WHERE ce.kiosk_id=ki.device_uuid AND ce.status='accepted') offline_synced_count,
          (SELECT COUNT(*) FROM kiosk_client_events ce WHERE ce.kiosk_id=ki.device_uuid AND ce.status='rejected') offline_conflict_count,
          (SELECT COUNT(*) FROM kiosk_client_events ce WHERE ce.kiosk_id=ki.device_uuid AND ce.source='RECONCILE_REPLAY') reconcile_replay_count,
          (SELECT MAX(ce.processed_at) FROM kiosk_client_events ce WHERE ce.kiosk_id=ki.device_uuid) last_offline_sync_at
        FROM kiosk_identities ki LEFT JOIN stations s ON s.id=ki.station_id LEFT JOIN kiosk_status ks ON ks.device_uuid=ki.device_uuid
        ORDER BY reapproval_hint DESC,online DESC,open_error_count DESC,ki.status,ki.device_name,ki.device_uuid""",(generation.get('generation_id',''),))
        from mesflow.domain import kiosk_details as kd
        rows=[]
        for x in kiosks:
            row=dict(x)
            # Labels, not facts: the device's claim and what this server saw
            # are classified separately and never merged into one value.
            row['reported_server_env']=kd.classify_origin(row.get('reported_server_origin'))
            row['observed_server_env']=kd.classify_origin(row.get('observed_server_origin'))
            rows.append(row)
        return {'summary':dict(summary),'kiosks':rows,'generation':dict(generation)}

    # ---- Admin-approved hardware enrollment (migration 0056) -------------
    # One device at a time: the device proves possession of its own 256-bit
    # device_secret, an admin approves THAT identity for a short window on
    # /kiosk-management, and the device claims its token exactly once.
    ENROLL_PENDING_CAP=200
    USB_PROVISION_CHALLENGE_TTL_SECONDS=120

    def usb_provision_status(self,device_uuid:str)->dict[str,Any]:
        """Return the minimum non-secret state needed by the trusted USB host."""
        from mesflow.db.connection import fetch_one
        device_uuid=str(device_uuid or '').strip()
        row=fetch_one("""SELECT ki.id,ki.device_uuid,ki.status,ki.device_id,ki.token_hash,
            ki.station_id,ki.enroll_secret_hash,ki.enroll_station_code,ki.enroll_approved_until,
            ki.usb_provision_mac,ki.usb_provision_station_id,
            (ki.enroll_approved_until>CURRENT_TIMESTAMP) enrollment_window_open,
            s.code active_station_code,es.code approved_station_code
            FROM kiosk_identities ki LEFT JOIN stations s ON s.id=ki.station_id
            LEFT JOIN stations es ON es.id=ki.usb_provision_station_id WHERE ki.device_uuid=%s""",(device_uuid,))
        if not row:
            return {'status':'NOT_FOUND','provisionable':False,'enrollment_window_open':False}
        status=str(row.get('status') or '').upper()
        fresh=(status=='PENDING' and not row.get('token_hash') and not row.get('station_id') and
               bool(re.fullmatch(r'[0-9a-fA-F]{64}',str(row.get('enroll_secret_hash') or '')))
               and bool(str(row.get('enroll_station_code') or '').strip()))
        return {'status':status,'provisionable':fresh,'identity_id':int(row['id']),'device_uuid':str(row['device_uuid']),
                'device_id':str(row.get('device_id') or ''),'mac_address':str(row.get('usb_provision_mac') or ''),
                'station_code':str(row.get('active_station_code') or row.get('approved_station_code') or row.get('enroll_station_code') or ''),
                'enrollment_window_open':bool(row.get('enrollment_window_open'))}

    @staticmethod
    def usb_provision_message(device_uuid:str,challenge:str,mac_address:str,device_id:str,
                              station_code:str,firmware_version:str)->bytes:
        return ("MESFLOW-KIOSK-USB-ENROLLMENT-V1\n"
                f"{device_uuid}\n{challenge}\n{mac_address}\n{device_id}\n"
                f"{station_code}\n{firmware_version}").encode("utf-8")

    def issue_usb_provision_challenge(self,identity_id:int,actor:str)->dict[str,Any]:
        """Issue a short-lived nonce only for one secret-backed PENDING kiosk."""
        challenge=secrets.token_hex(32)
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM kiosk_identities WHERE id=%s FOR UPDATE",(int(identity_id),))
                row=cur.fetchone()
                if not row: raise NotFoundError('kiosk identity not found')
                if str(row.get('status') or '').upper()!='PENDING':
                    raise ConflictError('USB provisioning chỉ áp dụng cho kiosk PENDING; thiết bị hiện tại không bị thay đổi.')
                if row.get('token_hash') or row.get('station_id'):
                    raise ConflictError('USB provisioning chỉ áp dụng cho identity chưa từng bind; không tái kích hoạt kiosk cũ.')
                secret_hash=str(row.get('enroll_secret_hash') or '')
                if not re.fullmatch(r'[0-9a-fA-F]{64}',secret_hash):
                    raise ConflictError('Kiosk chưa có khóa enrollment hợp lệ.')
                if row.get('enroll_approved_until'):
                    cur.execute("SELECT enroll_approved_until>CURRENT_TIMESTAMP live FROM kiosk_identities WHERE id=%s",(int(identity_id),))
                    if bool((cur.fetchone() or {}).get('live')):
                        raise ConflictError('Kiosk đã có cửa sổ claim đang mở; không tạo cửa sổ thứ hai.')
                station_code=str(row.get('enroll_station_code') or '').strip()
                if not station_code:
                    raise ConflictError('Kiosk chưa khai báo station; giữ nguyên trạng thái PENDING.')
                cur.execute("SELECT id,code FROM stations WHERE upper(code)=upper(%s) LIMIT 1",(station_code,))
                station=cur.fetchone()
                if not station:
                    raise ConflictError('Station kiosk yêu cầu không tồn tại; giữ nguyên cấu hình station.')
                cur.execute("""UPDATE kiosk_identities SET usb_provision_challenge_hash=%s,
                    usb_provision_challenge_until=CURRENT_TIMESTAMP+(%s * INTERVAL '1 second'),
                    usb_provision_station_id=%s,usb_provision_challenge_by=%s,
                    usb_provision_challenge_used=FALSE,updated_at=CURRENT_TIMESTAMP WHERE id=%s""",
                    (hashlib.sha256(challenge.encode()).hexdigest(),self.USB_PROVISION_CHALLENGE_TTL_SECONDS,
                     int(station['id']),str(actor or '')[:80],int(identity_id)))
                record_audit(cur,action='KIOSK_USB_PROVISION_CHALLENGE',entity_type='kiosk_identity',
                    entity_id=str(identity_id),actor_username=str(actor or '')[:80],
                    metadata={'device_uuid':str(row['device_uuid']),'station_code':str(station['code']),
                              'expires_in_seconds':self.USB_PROVISION_CHALLENGE_TTL_SECONDS},source='kiosk-usb-provisioner')
                return {'challenge':challenge,'expires_in_seconds':self.USB_PROVISION_CHALLENGE_TTL_SECONDS,
                        'device_uuid':str(row['device_uuid']),'station_code':str(station['code'])}

    def complete_usb_provision(self,identity_id:int,attestation:dict[str,Any],actor:str,
                               approval_ttl_minutes:int=15)->dict[str,Any]:
        """Verify the connected ESP's one-time HMAC proof, then open its claim window.

        The device secret is never returned. A successfully provisioned ESP
        remains PENDING until its normal HTTPS /kiosk/connect retry claims the
        token. Existing ACTIVE/DISABLED identities cannot be reactivated here.
        """
        from mesflow.domain.errors import PermissionDeniedError,ValidationError
        device_uuid=str(attestation.get('device_uuid') or '').strip()
        challenge=str(attestation.get('challenge') or '').strip().lower()
        proof=str(attestation.get('proof') or '').strip().lower()
        mac=str(attestation.get('mac_address') or '').strip().upper().replace('-',':')
        device_id=str(attestation.get('device_id') or '').strip()
        station_code=str(attestation.get('station_code') or '').strip()
        firmware_version=str(attestation.get('firmware_version') or '').strip()
        if (not device_uuid or len(device_uuid)>80 or not re.fullmatch(r'[0-9a-f]{64}',challenge)
                or not re.fullmatch(r'[0-9a-f]{64}',proof)
                or not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',mac)
                or not firmware_version or len(firmware_version)>40):
            raise ValidationError('USB enrollment proof is incomplete or malformed.')
        expected_device_id='ESP32-KIOSK-'+mac.replace(':','')[-4:]
        if device_id!=expected_device_id:
            raise PermissionDeniedError('USB kiosk identity does not match the unique device ID derived from its MAC.')
        challenge_hash=hashlib.sha256(challenge.encode()).hexdigest()
        with transaction() as conn:
            with conn.cursor() as cur:
                # Serialize simultaneous claims for the same ID even when no
                # row currently carries it; row locks alone cannot lock absence.
                for lock_key in sorted((device_id,mac)):
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(lock_key,))
                cur.execute("SELECT * FROM kiosk_identities WHERE id=%s FOR UPDATE",(int(identity_id),))
                row=cur.fetchone()
                if not row: raise NotFoundError('kiosk identity not found')
                if str(row.get('device_uuid') or '')!=device_uuid:
                    raise PermissionDeniedError('USB device UUID does not match this pending kiosk.')
                if str(row.get('status') or '').upper()!='PENDING':
                    raise ConflictError('USB provisioning cannot activate or re-enroll a non-PENDING kiosk.')
                if row.get('token_hash') or row.get('station_id'):
                    raise ConflictError('USB provisioning cannot reactivate an identity with a prior token or station binding.')
                existing_device_id=str(row.get('device_id') or '').strip()
                if existing_device_id not in ('', 'ESP32-KIOSK-001', device_id):
                    raise ConflictError('USB provisioning cannot replace an existing device ID on a pending kiosk.')
                existing_mac=str(row.get('usb_provision_mac') or '').strip().upper().replace('-', ':')
                if existing_mac and existing_mac!=mac:
                    raise ConflictError('USB provisioning cannot replace a MAC already recorded on this kiosk.')
                secret_hash=str(row.get('enroll_secret_hash') or '')
                if not re.fullmatch(r'[0-9a-fA-F]{64}',secret_hash):
                    raise ConflictError('Kiosk has no valid enrollment secret proof.')
                if station_code.strip().upper()!=str(row.get('enroll_station_code') or '').strip().upper():
                    raise PermissionDeniedError('USB kiosk station does not match its original enrollment request.')
                if str(row.get('usb_provision_challenge_hash') or '')!=challenge_hash:
                    raise PermissionDeniedError('USB enrollment challenge is invalid or has already been replaced.')
                expected=hmac.new(bytes.fromhex(secret_hash),
                    self.usb_provision_message(device_uuid,challenge,mac,device_id,station_code,firmware_version),
                    hashlib.sha256).hexdigest()
                if not hmac.compare_digest(expected,proof):
                    raise PermissionDeniedError('USB device-secret proof did not match this pending kiosk.')
                cur.execute("SELECT id FROM kiosk_identities WHERE device_id=%s AND id<>%s LIMIT 1 FOR UPDATE",
                            (device_id,int(identity_id)))
                if cur.fetchone(): raise ConflictError('Unique kiosk device ID is already assigned to another pending or active device.')
                cur.execute("SELECT id FROM kiosk_identities WHERE usb_provision_mac=%s AND id<>%s LIMIT 1 FOR UPDATE",
                            (mac,int(identity_id)))
                if cur.fetchone(): raise ConflictError('USB MAC address is already assigned to another kiosk identity.')
                if bool(row.get('usb_provision_challenge_used')):
                    cur.execute("SELECT enroll_approved_until>CURRENT_TIMESTAMP live FROM kiosk_identities WHERE id=%s",(int(identity_id),))
                    if bool((cur.fetchone() or {}).get('live')) and int(row.get('usb_provision_station_id') or 0)>0:
                        return {'approved':True,'idempotent':True,'device_uuid':device_uuid,
                                'device_id':device_id,'station_id':int(row['usb_provision_station_id']),
                                'approved_until':row.get('enroll_approved_until')}
                    raise ConflictError('USB proof was already consumed; request a fresh proof while the kiosk remains PENDING.')
                cur.execute("SELECT usb_provision_challenge_until>CURRENT_TIMESTAMP live FROM kiosk_identities WHERE id=%s",(int(identity_id),))
                live=bool((cur.fetchone() or {}).get('live'))
                if not live: raise PermissionDeniedError('USB enrollment challenge expired; request a fresh physical proof.')
                if row.get('enroll_approved_until'):
                    cur.execute("SELECT enroll_approved_until>CURRENT_TIMESTAMP live FROM kiosk_identities WHERE id=%s",(int(identity_id),))
                    if bool((cur.fetchone() or {}).get('live')):
                        raise ConflictError('Kiosk already has an approval window from another flow; do not replace it.')
                station_id=int(row.get('usb_provision_station_id') or 0)
                if not station_id: raise ConflictError('USB provisioning challenge has no bound station.')
                cur.execute("""UPDATE kiosk_identities SET device_id=%s,usb_provision_mac=%s,enroll_station_id=%s,
                    enroll_approved_until=CURRENT_TIMESTAMP+(%s * INTERVAL '1 minute'),enroll_approved_by=%s,
                    usb_provision_challenge_used=TRUE,updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING enroll_approved_until""",
                    (device_id,mac,station_id,max(1,min(15,int(approval_ttl_minutes or 15))),str(actor or '')[:80],int(identity_id)))
                result=cur.fetchone() or {}
                record_audit(cur,action='KIOSK_USB_PROVISION_APPROVE',entity_type='kiosk_identity',
                    entity_id=str(identity_id),actor_username=str(actor or '')[:80],
                    metadata={'device_uuid':device_uuid,'device_id':device_id,'station_id':station_id,
                              'mac_address':mac,'approved_until':str(result.get('enroll_approved_until'))},
                    source='kiosk-usb-provisioner')
                return {'approved':True,'idempotent':False,'device_uuid':device_uuid,'device_id':device_id,
                        'station_id':station_id,'approved_until':result.get('enroll_approved_until')}

    @staticmethod
    def enrollment_code(secret_hash:str)->str:
        """6-char code shown on the kiosk screen and on /kiosk-management so the
        admin approves the physical device in front of them (the firmware
        computes the same value locally from its own secret)."""
        return str(secret_hash or '')[:6].upper()

    def enrollment_contact(self,data:dict[str,Any],last_ip:str=''):
        """Unknown or PENDING device presenting device_secret.
        Returns ('PENDING', row, None) or ('ACTIVATED', row, token).
        Raises PermissionDeniedError when the secret does not match the one
        first recorded for this device_uuid (no overwrite, no takeover)."""
        from mesflow.domain.errors import PermissionDeniedError
        device_uuid=str(data.get('device_uuid') or '').strip()
        secret=str(data.get('device_secret') or '').strip()
        if not device_uuid or len(device_uuid)>80: raise ValueError('device_uuid required (<=80 chars)')
        if not (32<=len(secret)<=128): raise ValueError('device_secret must be 32..128 chars')
        secret_hash=hashlib.sha256(secret.encode()).hexdigest()
        requested=str(data.get('station_code') or '').strip()[:40]
        meta=(str(data.get('device_name') or device_uuid)[:120],str(data.get('firmware_version') or '')[:40],
              str(data.get('firmware_build') or '')[:80],str(data.get('hardware_model') or '')[:40],
              str(data.get('hardware_profile') or '')[:80],bool(data.get('ota_capable',False)),str(last_ip or '')[:64])
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM kiosk_identities WHERE device_uuid=%s FOR UPDATE",(device_uuid,))
                row=cur.fetchone()
                if row is None:
                    cur.execute("SELECT COUNT(*) n FROM kiosk_identities WHERE status='PENDING'")
                    if int((cur.fetchone() or {}).get('n') or 0)>=self.ENROLL_PENDING_CAP:
                        raise PermissionDeniedError('Quá nhiều kiosk đang chờ duyệt; quản trị viên cần xử lý danh sách chờ trước.')
                    cur.execute("""INSERT INTO kiosk_identities(device_uuid,device_id,device_name,status,firmware_version,firmware_build,
                        hardware_model,hardware_profile,ota_capable,last_ip,last_seen_at,enroll_secret_hash,enroll_station_code)
                        VALUES(%s,%s,%s,'PENDING',%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP,%s,%s) RETURNING *""",
                        (device_uuid,str(data.get('device_id') or '')[:80],*meta,secret_hash,requested))
                    return 'PENDING',cur.fetchone(),None
                if str(row.get('status') or '').upper()!='PENDING':
                    raise PermissionDeniedError(f"Kiosk '{device_uuid}' không ở trạng thái chờ đăng ký.")
                stored=str(row.get('enroll_secret_hash') or '')
                if stored and not secrets.compare_digest(stored,secret_hash):
                    raise PermissionDeniedError(
                        f"Kiosk '{device_uuid}' đã yêu cầu đăng ký bằng khóa thiết bị khác; quản trị viên phải xóa yêu cầu cũ.")
                cur.execute("SELECT enroll_approved_until IS NOT NULL AND enroll_approved_until>CURRENT_TIMESTAMP AS live FROM kiosk_identities WHERE id=%s",(row['id'],))
                live=bool((cur.fetchone() or {}).get('live'))
                if stored and live and row.get('enroll_station_id'):
                    approved_device_id=str(row.get('device_id') or '')
                    presented_device_id=str(data.get('device_id') or '').strip()
                    if approved_device_id and presented_device_id!=approved_device_id:
                        raise PermissionDeniedError('Kiosk device_id does not match the ID approved from its physical USB proof.')
                    token=secrets.token_urlsafe(32); token_hash=hashlib.sha256(token.encode()).hexdigest()
                    cur.execute("""UPDATE kiosk_identities SET status='ACTIVE',station_id=enroll_station_id,token_hash=%s,credential_revoked_at=NULL,
                        device_name=CASE WHEN btrim(device_name)<>'' THEN device_name ELSE %s END,firmware_version=%s,firmware_build=%s,hardware_model=%s,hardware_profile=%s,ota_capable=%s,last_ip=%s,
                        enroll_approved_until=NULL,enroll_station_id=NULL,last_seen_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                        WHERE id=%s RETURNING *""",(token_hash,*meta,row['id']))
                    return 'ACTIVATED',self._ensure_display_number(cur,cur.fetchone()),token
                cur.execute("""UPDATE kiosk_identities SET device_id=CASE WHEN %s<>'' THEN %s ELSE device_id END,
                    enroll_secret_hash=CASE WHEN enroll_secret_hash='' THEN %s ELSE enroll_secret_hash END,
                    enroll_station_code=CASE WHEN %s<>'' THEN %s ELSE enroll_station_code END,
                    firmware_version=%s,firmware_build=%s,hardware_model=%s,hardware_profile=%s,ota_capable=%s,last_ip=%s,
                    last_seen_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *""",
                    (str(data.get('device_id') or '')[:80],str(data.get('device_id') or '')[:80],secret_hash,requested,requested,*meta[1:],row['id']))
                return 'PENDING',cur.fetchone(),None

    def approve_enrollment(self,identity_id:int,station_id:int,actor:str,ttl_minutes:int=15):
        """Admin approval for ONE pending identity, valid ttl_minutes (1..60).
        The token is never shown to the admin: only the device that holds the
        recorded secret can claim it, once, before the window closes."""
        from mesflow.domain.errors import PermissionDeniedError
        ttl=max(1,min(60,int(ttl_minutes or 15)))
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM stations WHERE id=%s",(int(station_id),))
                if not cur.fetchone(): raise NotFoundError('station not found')
                cur.execute("SELECT * FROM kiosk_identities WHERE id=%s FOR UPDATE",(int(identity_id),))
                row=cur.fetchone()
                if not row: raise NotFoundError('kiosk identity not found')
                if str(row.get('status') or '').upper()!='PENDING':
                    raise ConflictError('Chỉ duyệt được kiosk đang chờ đăng ký (PENDING).')
                if not row.get('enroll_secret_hash'):
                    raise ConflictError('Kiosk chưa gửi khóa thiết bị; cần firmware hỗ trợ đăng ký (ESP 5.6.6+).')
                cur.execute("""UPDATE kiosk_identities SET enroll_station_id=%s,enroll_approved_by=%s,
                    enroll_approved_until=CURRENT_TIMESTAMP+make_interval(mins=>%s),updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s RETURNING *""",(int(station_id),str(actor or '')[:80],ttl,int(identity_id)))
                return self._ensure_display_number(cur,cur.fetchone(),approved=True)

    def bind_legacy(self,data:dict[str,Any],last_ip:str=''):
        device_uuid=str(data.get('device_uuid') or data.get('device_id') or '').strip()
        station_code=str(data.get('station_code') or '').strip()
        if not device_uuid: raise ValueError('device_id required')
        with transaction() as conn:
            with conn.cursor() as cur:
                station_id=None
                if station_code:
                    cur.execute('SELECT id FROM stations WHERE upper(code)=upper(%s) LIMIT 1',(station_code,)); st=cur.fetchone(); station_id=st['id'] if st else None
                token=secrets.token_urlsafe(32); token_hash=hashlib.sha256(token.encode()).hexdigest()
                cur.execute("""INSERT INTO kiosk_identities(device_uuid,device_id,device_name,station_id,status,token_hash,firmware_version,firmware_build,hardware_model,ota_capable,last_ip,last_seen_at)
                  VALUES(%s,%s,%s,%s,'ACTIVE',%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)
                  ON CONFLICT(device_uuid) DO UPDATE SET device_id=EXCLUDED.device_id,device_name=CASE WHEN btrim(kiosk_identities.device_name)<>'' THEN kiosk_identities.device_name ELSE EXCLUDED.device_name END,
                    station_id=COALESCE(EXCLUDED.station_id,kiosk_identities.station_id),status='ACTIVE',
                    token_hash=EXCLUDED.token_hash,credential_revoked_at=NULL,
                    firmware_version=EXCLUDED.firmware_version,firmware_build=EXCLUDED.firmware_build,
                    hardware_model=EXCLUDED.hardware_model,ota_capable=EXCLUDED.ota_capable,
                    last_ip=EXCLUDED.last_ip,last_seen_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                  RETURNING *, CASE WHEN token_hash=%s THEN TRUE ELSE FALSE END token_replaced""",
                  (device_uuid,str(data.get('device_id') or device_uuid)[:80],str(data.get('device_name') or device_uuid),station_id,token_hash,
                   str(data.get('app_version') or data.get('firmware_version') or ''),str(data.get('firmware_build') or ''),
                   str(data.get('hardware_model') or ''),bool(data.get('ota_capable',False)),last_ip,token_hash))
                row=cur.fetchone()
                # Old firmware needs a token. Reuse is impossible because only hash is stored, so bind rotates token safely.
                return self._ensure_display_number(cur,row),token

    def set_status(self,identity_id:int,status:str,station_id=None):
        """Admin status change. Leaving ACTIVE REVOKES the credential durably:
        token_hash is cleared in the same statement, and ONLY an ACTIVE->ACTIVE
        update keeps a hash: a hash left on a non-ACTIVE row (legacy data,
        hand-written SQL) is dropped when the row is re-activated, so no status
        change can revive an old or leaked token (2026-12-03 audit B8). An
        ACTIVE row without a hash is refused on every token-gated route
        (_require_device_token), bridge and observe mode included. Any open enrollment approval window is closed
        too. A new credential exists only through an explicit issue path:
        approve-enrollment + the device's own claim, USB provisioning, or
        "Cấp token". Returns the row plus previous_status / token_revoked."""
        status=str(status or '').upper()
        if status not in {'PENDING','ACTIVE','DISABLED'}: raise ValueError('invalid kiosk status')
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status,token_hash<>'' had_token,last_refused_bind_at,refused_bind_count FROM kiosk_identities WHERE id=%s FOR UPDATE",(identity_id,))
                before=cur.fetchone()
                if not before: raise NotFoundError('kiosk identity not found')
                cur.execute("""UPDATE kiosk_identities SET status=%s,station_id=COALESCE(%s,station_id),
                    token_hash=CASE WHEN %s='ACTIVE' AND status='ACTIVE' THEN token_hash ELSE '' END,
                    credential_revoked_at=CASE WHEN token_hash<>'' AND NOT (%s='ACTIVE' AND status='ACTIVE') THEN CURRENT_TIMESTAMP ELSE credential_revoked_at END,
                    enroll_approved_until=CASE WHEN %s=status THEN enroll_approved_until ELSE NULL END,
                    enroll_station_id=CASE WHEN %s=status THEN enroll_station_id ELSE NULL END,
                    last_refused_bind_at=CASE WHEN %s=status THEN last_refused_bind_at ELSE NULL END,
                    refused_bind_count=CASE WHEN %s=status THEN refused_bind_count ELSE 0 END,
                    updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *""",(status,station_id,status,status,status,status,status,status,identity_id))
                row=self._ensure_display_number(cur,cur.fetchone())
                row['previous_status']=before['status']
                row['token_revoked']=bool(before['had_token'] and not (status=='ACTIVE' and before['status']=='ACTIVE'))
                row['previous_refused_bind_at']=before['last_refused_bind_at']
                row['previous_refused_bind_count']=before['refused_bind_count']
                return row

    def events_for_device(self,device_uuid:str,limit:int=300):
        regular=fetch_all("""SELECT k.*,s.code station_code,e.employee_no,e.name employee_name,o.code operation_code,o.name operation_name
          FROM kiosk_events k LEFT JOIN stations s ON s.id=k.station_id LEFT JOIN employees e ON e.id=k.employee_id LEFT JOIN operations o ON o.id=k.operation_id
          WHERE k.device_uuid=%s ORDER BY k.occurred_at DESC,k.id DESC LIMIT %s""",(device_uuid,min(max(limit,1),1000)))
        offline=fetch_all("""SELECT -id id,client_event_id event_uuid,kiosk_id device_uuid,NULL::bigint station_id,
          'OFFLINE_'||event_type event_type,CASE WHEN status='rejected' THEN 'WARNING' ELSE 'INFO' END severity,
          status,CASE WHEN status='rejected' THEN reason ELSE 'Đồng bộ production event offline' END message,
          payload_json,server_session_id session_id,NULL::bigint operation_id,NULL::bigint employee_id,
          COALESCE(event_time,processed_at,received_at) occurred_at,received_at,processed_at resolved_at,
          NULL::bigint resolved_by,'' resolution_note,'' station_code,'' employee_no,'' employee_name,
          '' operation_code,'' operation_name
          FROM kiosk_client_events WHERE kiosk_id=%s ORDER BY local_sequence DESC LIMIT %s""",
          (device_uuid,min(max(limit,1),1000)))
        rows=[dict(x) for x in regular]+[dict(x) for x in offline]
        rows.sort(key=lambda x:(x.get('occurred_at') is not None,x.get('occurred_at')),reverse=True)
        return rows[:min(max(limit,1),1000)]

def _rework_ledger_floor(cur,session_id):
    """Bao nhiêu sản phẩm của session này ĐÃ được xử lý qua Hàng chờ sửa.

    rework_ledger là bản ghi bất biến của từng lần resolve; work_sessions chỉ
    là tổng cộng dồn. Một lệnh sửa số liệu ghi đè tuyệt đối lên rework_qty /
    scrap_qty có thể xoá mất phần credit đó khỏi dòng session trong khi ledger
    vẫn giữ -- và ReworkQueueRepository.resolve() tính "còn chờ sửa" thuần từ
    dòng session, nên đúng những sản phẩm đã sửa sẽ quay lại hàng chờ và được
    credit lần hai. Hai bên phải cùng đọc con số này.
    """
    cur.execute("""SELECT COALESCE(SUM(qty_reworked),0) reworked,COALESCE(SUM(qty_scrapped),0) scrapped
        FROM rework_ledger WHERE source_session_id=%s""",(session_id,))
    row=cur.fetchone() or {}
    return int(row.get('reworked') or 0),int(row.get('scrapped') or 0)


def _guard_quantity_shape(*,good,defect,rework,repaired,scrap):
    """Chặn trước những tổ hợp mà CSDL sẽ từ chối, để lỗi ra đúng nghĩa.

    Hai CHECK của work_sessions sau 0051_repair_pending_semantics:
      rework_qty <= defect_qty                      (khai sửa được <= tổng NG)
      repaired_qty + scrap_qty <= rework_qty        (đã xử lý <= nhóm sửa được)

    adjust() và edit_session() trước đây chỉ kiểm rework > defect. Một session
    đã qua Hàng chờ sửa mà bị hạ số liệu xuống dưới phần đã xử lý sẽ vi phạm
    CHECK: người dùng nhận HTTP 500 kèm thông báo của PostgreSQL thay vì một
    câu tiếng Việt nói rõ vì sao không được.

    repaired_qty/scrap_qty cố ý KHÔNG nhận từ đầu vào của hai đường sửa này:
    chúng chỉ sinh ra qua Hàng chờ sửa và được ghi vào rework_ledger, nên là số
    cộng dồn có nguồn gốc, không phải ô cho người dùng gõ đè.
    """
    if good < 0 or defect < 0 or rework < 0 or repaired < 0 or scrap < 0:
        raise ValueError('Số lượng không được âm')
    if rework > defect:
        raise ValueError('rework_qty cannot exceed defect_qty')
    # Cố ý KHÔNG kiểm repaired+scrap<=rework ở đây. Đó không phải lỗi hình dạng
    # của con số người dùng vừa gõ, mà là xung đột với công việc ĐÃ GHI SỔ ở
    # Hàng chờ sửa -- _guard_rework_ledger() sở hữu nó và trả 409 Conflict kèm
    # số liệu ledger (nguồn sự thật), thay vì 400 Invalid request từ đây.


def _guard_rework_ledger(cur,session_id,*,rework,repaired,scrap):
    """Chặn một lệnh sửa số liệu làm rơi tổng xuống dưới những gì đã ghi sổ.

    Từ 0051 phần ĐÃ SỬA nằm ở repaired_qty (rework_qty chỉ còn là khai báo của
    công nhân), nên đối chiếu ledger với repaired_qty; và nhóm sửa được phải
    còn đủ chỗ cho mọi thứ ledger đã ghi.
    """
    reworked,scrapped=_rework_ledger_floor(cur,session_id)
    if repaired<reworked:
        raise ConflictError(
            f'Phiên làm việc này đã ghi nhận {reworked} sản phẩm sửa được qua Hàng chờ sửa. '
            f'Không thể đặt số đã sửa xuống {repaired}.')
    if rework<reworked+scrapped:
        raise ConflictError(
            f'Phiên làm việc này đã xử lý {reworked+scrapped} sản phẩm qua Hàng chờ sửa '
            f'({reworked} sửa được, {scrapped} phế). Số "Lỗi sửa được" không thể '
            f'thấp hơn tổng đó -- đang đặt {rework}.')
    if scrap<scrapped:
        raise ConflictError(
            f'Phiên làm việc này đã ghi nhận {scrapped} sản phẩm phế qua Hàng chờ sửa. '
            f'Không thể đặt số phế xuống {scrap}.')


def _guard_support_operation_quantity(cur, operation_id, *, good=0, defect=0, rework=0, scrap=0,
                                      operation_type=None, operation_code=None):
    """Session mang sản lượng KHÔNG được nằm trên OP phụ.

    SETUP và SỬA HÀNG cố ý bị loại khỏi mọi rollup sản xuất, nên một session có
    good/NG/rework/phế nằm trên OP phụ làm số đó BIẾN MẤT khỏi tiến độ PO mà
    không để lại dấu vết: OP nguồn mất sản lượng, OP đích không nhận, tổng
    không cân. Đối soát sẽ báo nó về sau dưới dạng "OP phụ có sản lượng"
    (integrity_audit_service._support_operation_with_production_quantity), tức
    là sau khi số đã sai rồi.

    Luật này TRƯỚC ĐÂY chỉ có ở transfer_operation(). edit_session() cũng đổi
    được operation_id VÀ số lượng trong cùng một lệnh, adjust() cũng ghi được
    số lượng lên bất kỳ OP nào -- cả hai đi vòng qua guard. Hai đường ghi cùng
    một hệ quả nghiệp vụ mà hai luật khác nhau chính là thứ B2 tồn tại để đóng,
    nên luật nằm ở đây và ba đường ghi cùng gọi nó.

    ``operation_type``/``operation_code`` truyền vào khi nơi gọi đã đọc sẵn
    dòng đó (khỏi truy vấn thừa); không thì tự đọc.
    """
    if operation_type is None:
        cur.execute(f'SELECT code,{TYPE_VALUE_O} operation_type FROM operations o WHERE o.id=%s',
                    (int(operation_id),))
        row = cur.fetchone() or {}
        operation_type = row.get('operation_type')
        operation_code = operation_code or row.get('code')
    operation_type = str(operation_type or PRODUCTION_TYPE).upper()
    if not is_support(operation_type):
        return
    carried = sum(max(int(x or 0), 0) for x in (good, defect, rework, scrap))
    if carried <= 0:
        return
    label = 'bàn SỬA HÀNG' if operation_type == REWORK_TYPE else 'OP setup'
    raise ConflictError(
        f'Phiên làm việc này có {carried} sản phẩm đã ghi nhận, không thể gắn vào '
        f'{label} {operation_code or operation_id} ({operation_type}): '
        'OP phụ không tính vào sản lượng nên số này sẽ biến mất khỏi tiến độ PO. '
        'Hãy dùng một Operation sản xuất, hoặc chỉnh số lượng về 0 trước.')


def _setup_parent_operation(cur,operation_id):
    """The production Operation a SETUP row prepares, or None for anything else."""
    cur.execute(f'SELECT parent_operation_id FROM operations WHERE id=%s AND {IS_SETUP_BARE}',(operation_id,))
    row=cur.fetchone()
    return row['parent_operation_id'] if row and row['parent_operation_id'] else None


class WorkSessionRepository:
    def list_open_for_employee(self,employee_id:int):
        rows=fetch_all("""SELECT ws.id,ws.operation_id,ws.started_at start_time,o.name operation_name,o.qr operation_qr,po.code po,p.code part,''::text session_group_id FROM work_sessions ws JOIN operations o ON o.id=ws.operation_id LEFT JOIN production_orders po ON po.id=o.production_order_id LEFT JOIN parts p ON p.id=o.part_id WHERE ws.employee_id=%s AND ws.status='OPEN' ORDER BY ws.id DESC""",(employee_id,))
        return [dict(x) for x in rows]
    def _replay(self,conn,request_id,action):
        with conn.cursor() as cur:
            cur.execute('SELECT action,response_json FROM kiosk_idempotency WHERE request_id=%s',(request_id,)); row=cur.fetchone()
            if row and str(row.get('action') or '').upper()!=str(action).upper():
                raise ConflictError(f'idempotency key đã được dùng cho action {row.get("action")}')
            return row['response_json'] if row else None
    def start(self,data,audit_actor_username='',audit_actor_user_id=None,audit_correlation_id=''):
        request_id=str(data.get('request_id','')).strip()
        if not request_id: raise ValueError('request_id required')
        # Reliability Validation Round 2, FIX 2: opt-in stage timing
        # (MESFLOW_TIMING_DEBUG=1) to profile the write-path concurrency
        # ceiling Gate 13 found -- see core/timing_debug.py's own docstring.
        # No-op, near-zero overhead when disabled (the default).
        from mesflow.core.timing_debug import StageTimer
        timer=StageTimer('session_start')
        with transaction() as conn:
            with timer.stage('idempotency_lock_and_replay'):
                with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
                replay=self._replay(conn,request_id,'START')
            if replay is not None:
                timer.emit(request_id=request_id,idempotent_replay=True)
                return {**replay,'idempotent_replay':True}
            employee_id=int(data['employee_id']); operation_id=int(data['operation_id'])
            with conn.cursor() as cur:
                with timer.stage('lock_po_first'):
                    # MUST be the very first row lock this transaction takes --
                    # see lock_production_order_for_operation_first()'s own
                    # docstring for the confirmed-live deadlock this prevents.
                    lock_production_order_for_operation_first(cur,operation_id)
                with timer.stage('employee_check'):
                    cur.execute('SELECT id,active FROM employees WHERE id=%s FOR SHARE',(employee_id,)); emp=cur.fetchone()
                    if not emp or not emp['active']: raise RepositoryError('employee inactive or missing')
                with timer.stage('lock_operation_and_po'):
                    # This is the PO-row-serialization hot spot: reconcile_operation_and_po()
                    # (called from lock_startable_operation -> reconcile_operation ->
                    # reconcile_production_order) takes FOR UPDATE on the SHARED parent
                    # production_orders row -- every concurrent start()/finish() for ANY
                    # operation under the same PO serializes here, one at a time.
                    operation=lock_startable_operation(cur,operation_id)
                if not operation: raise NotFoundError('operation not found')
                if str(operation.get('po_status') or '').upper()!='IN_PROGRESS':
                    raise ConflictError(f"PO {operation.get('po_code') or ''} chưa Start hoặc đang tạm dừng")
                # Quantity dependency also implies a session dependency.  A downstream
                # operation may not start before the source operation has actually been
                # started by at least one worker.  This prevents the operator from only
                # discovering missing upstream data when finishing the downstream session.
                input_source_id = operation.get('input_source_operation_id') if operation.get('input_flow_enabled') else None
                if input_source_id:
                    cur.execute('''SELECT o.id,o.code,o.name,o.production_order_id,
                                          EXISTS(SELECT 1 FROM work_sessions ws WHERE ws.operation_id=o.id) session_started,
                                          EXISTS(SELECT 1 FROM work_sessions ws WHERE ws.operation_id=o.id AND ws.status='CLOSED') session_reported,
                                          COALESCE(o.done_qty,0) done_qty
                                   FROM operations o WHERE o.id=%s FOR SHARE''',(input_source_id,))
                    source=cur.fetchone()
                    if not source or source['production_order_id']!=operation['production_order_id']:
                        raise ConflictError('OP nguồn đầu vào không hợp lệ')
                    if not source.get('session_started'):
                        raise ConflictError(
                            f"OP nguồn {source.get('code') or input_source_id} chưa bắt đầu session. "
                            f"Phải start session OP nguồn trước khi start {operation.get('code') or operation_id}."
                        )

                # A pure time/order predecessor still requires completion.  When the same
                # operation is also the quantity source, the quantity rule above is used:
                # source session must have started, but the source OP need not be completed.
                predecessor_id=operation.get('predecessor_operation_id')
                if predecessor_id and predecessor_id!=input_source_id:
                    cur.execute('SELECT status,code FROM operations WHERE id=%s',(predecessor_id,)); pred=cur.fetchone()
                    if not pred:raise ConflictError('Operation dependency không tồn tại')
                with timer.stage('readiness_check'):
                    readiness=dispatch_state_from_db(cur,operation_id)
                    if not readiness.get('actionable'):
                        reason=readiness.get('readiness_reason') or 'NOT_READY'
                        raise ConflictError(f"Operation chưa sẵn sàng để Start: {reason}; WIP={readiness.get('wip_qty',0)}")
                cur.execute("SELECT CURRENT_TIMESTAMP now_at")
                now_at=cur.fetchone()['now_at']
                # `occurred_at`, when present, is a Python
                # datetime already produced by a trusted source (currently
                # only OfflineSyncRepository, via time_policy.trusted_event_time()
                # against the device's own time_quality=='synced' clock) --
                # never a raw HTTP body field (no route passes user input
                # through this key; see web/kiosk.py's/execution.py's explicit
                # payload whitelists). Re-validated here anyway, defensively,
                # so a future caller can't accidentally create an impossible
                # started_at by passing something unvetted.
                started_at=trusted_event_time(data.get('occurred_at'),'synced',server_now=now_at) if data.get('occurred_at') is not None else None
                started_at_trusted=started_at is not None
                if started_at is None: started_at=now_at
                with timer.stage('employee_overlap_query'):
                    # CHỈ so với chính Operation này. Một người đang mở OP2/OP3
                    # vẫn được bắt đầu OP1 -- đó là toàn bộ điểm của 0054. Thứ
                    # bị chặn là mở LẠI đúng OP đang mở: tem QR khi đó không còn
                    # định danh được session nào, và màn hình kiosk buộc phải
                    # bắt người đứng máy chọn tay.
                    _raise_overlap(_find_employee_session_overlap(cur,employee_id,started_at,None,operation_id=operation_id))
                with timer.stage('session_insert'):
                    try:
                        cur.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,start_request_id,started_at,started_at_trusted)
                        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",(employee_id,operation_id,data.get('station_id'),str(data.get('device_uuid','')),request_id,started_at,started_at_trusted))
                    except Exception as exc:
                        # 23505 = uq_open_session_per_employee_operation (0054).
                        # Đây là lưới cuối cho ĐUA: hai máy quét cùng bấm start
                        # đúng một (nhân viên, Operation) trong cùng mili-giây
                        # thì cả hai qua được vòng kiểm ở trên, và chỉ một dòng
                        # INSERT được. Lời nhắn phải nói ra việc CẦN LÀM, vì
                        # người đọc nó đang đứng ở máy: quét lại để kết thúc.
                        if getattr(exc,'sqlstate',None)=='23505': raise ConflictError('Nhân viên đang mở Operation này rồi. Quét lại tem Operation để nhập sản lượng và kết thúc.') from exc
                        raise
                    row=cur.fetchone()
                with timer.stage('reconcile_operation_and_po'):
                    reconcile_operation_and_po(cur,operation_id)
                response=_json_safe({'ok':True,'session':dict(row),'idempotent_replay':False})
                with timer.stage('idempotency_insert'):
                    cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'START',Jsonb(response)))
                # V66: transactionally-consistent audit row -- same cursor/commit as the
                # INSERT above, so a session can never exist without a matching audit
                # entry (or vice versa). audit_actor_* defaults keep kiosk/device callers
                # (which have no web user session) working unchanged.
                with timer.stage('audit_and_event'):
                    record_audit(cur,action='SESSION_STARTED',entity_type='work_session',entity_id=str(row['id']),
                        actor_username=audit_actor_username,actor_user_id=audit_actor_user_id,employee_id=employee_id,
                        correlation_id=audit_correlation_id or request_id,after=response['session'],source='mesflow.web')
                    record_event(cur,event_type='SESSION_STARTED',category='SESSION',title='Bắt đầu phiên làm việc',operation_id=operation_id,
                        session_id=row['id'],actor_id=audit_actor_user_id,actor_name=audit_actor_username,correlation_id=audit_correlation_id or request_id,
                        metadata={'employee_id':employee_id,'request_id':request_id})
                timer.emit(request_id=request_id,session_id=row['id'],operation_id=operation_id,idempotent_replay=False)
                return response
    def _finish_within(self,conn,session_id,data,audit_actor_username='',audit_actor_user_id=None,audit_correlation_id=''):
        """The real body of finish(), operating on an ALREADY-OPEN
        connection/transaction -- factored out so
        finish_many() can drive several sessions' worth of this under ONE
        shared transaction (true atomicity: all-or-nothing across the whole
        batch) instead of each finish() call committing independently,
        which is exactly the "OP1 committed, OP2 failed, API tổng thể trả
        error" partial-write bug this avoids. finish() below is
        now a one-line wrapper: open a transaction, call this once, done --
        every existing single-item caller is unaffected."""
        request_id=str(data.get('request_id','')).strip()
        if not request_id: raise ValueError('request_id required')
        good=max(int(data.get('good_qty',0) or 0),0); defect=max(int(data.get('defect_qty',0) or 0),0); rework=max(int(data.get('rework_qty',0) or 0),0)
        if rework>defect: raise ValueError('rework_qty cannot exceed defect_qty')
        # Reliability Validation Round 2, FIX 2: same opt-in timing as
        # start() above -- see core/timing_debug.py. For finish_many()'s
        # batch case, this timer's "total_ms" only covers ITS OWN item
        # (the shared connection/transaction was already open before this
        # call), so it excludes connection-acquisition time for every item
        # after the first in a batch -- noted rather than papered over.
        from mesflow.core.timing_debug import StageTimer
        timer=StageTimer('session_finish')
        with timer.stage('idempotency_lock_and_replay'):
            with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
            replay=self._replay(conn,request_id,'FINISH')
        if replay is not None:
            timer.emit(request_id=request_id,session_id=session_id,idempotent_replay=True)
            return {**replay,'idempotent_replay':True}
        with conn.cursor() as cur:
            with timer.stage('lock_po_first'):
                # MUST be the very first row lock this transaction takes --
                # see lock_production_order_for_operation_first()'s own
                # docstring for the confirmed-live deadlock this prevents.
                # A plain, unlocked lookup first (session_id doesn't tell us
                # operation_id yet) -- if the session doesn't exist this
                # returns None and the FOR UPDATE lookup right below raises
                # the real NotFoundError, same as before.
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if pre: lock_production_order_for_operation_first(cur,pre['operation_id'])
            with timer.stage('lock_session_and_input_consumption'):
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); row=cur.fetchone()
                if not row: raise NotFoundError('Không tìm thấy phiên làm việc')
                if row['status']!='OPEN': raise ConflictError('Phiên làm việc đã kết thúc')
                # SETUP (chuẩn bị máy) rides on the ordinary session flow so the
                # ESP terminal needs no new screen: the worker scans the SETUP
                # label, scans their card again, and submits on the SAME
                # quantity screen every operation uses. A setup produces
                # nothing, so whatever the keypad sent is discarded here rather
                # than rejected -- refusing a number on a fixed terminal with no
                # way to explain itself would just strand the worker -- and
                # closing the session is what unlocks the parent Operation.
                setup_parent_id=_setup_parent_operation(cur,row['operation_id'])
                if setup_parent_id is not None:
                    good=defect=rework=0
                else:
                    _validate_and_upsert_input_consumption(cur,session_id=session_id,target_operation_id=row['operation_id'],good_qty=good,defect_qty=defect)
            cur.execute("SELECT CURRENT_TIMESTAMP now_at")
            server_now=cur.fetchone()['now_at']
            # Same trusted-timestamp handling as start()
            # above. A trusted ended_at that would land at/before started_at
            # (e.g. a device's own start/finish events raced or its clock
            # jumped between the two) is NOT used -- falls back to server
            # time rather than writing an impossible-duration session.
            finish_at=trusted_event_time(data.get('occurred_at'),'synced',server_now=server_now) if data.get('occurred_at') is not None else None
            ended_at_trusted=finish_at is not None and finish_at>row['started_at']
            if not ended_at_trusted: finish_at=server_now
            with timer.stage('employee_overlap_query'):
                # operation_id: kết thúc OP1 trong lúc OP2/OP3 của cùng người
                # còn mở là hợp lệ từ 0054. Không thu hẹp phạm vi ở đây thì
                # session còn mở kia sẽ chồng giờ và chặn mất lần kết thúc này.
                _raise_overlap(_find_employee_session_overlap(cur,row['employee_id'],row['started_at'],finish_at,session_id,operation_id=row['operation_id']))
            with timer.stage('record_quantities_and_session_update'):
                movements=record_quantities(cur,session=row,good=good,defect=defect,rework=rework,actor_id=audit_actor_user_id,
                    actor_name=audit_actor_username,source='SESSION_FINISH',reason=str(data.get('note','')),correlation_id=audit_correlation_id or request_id)
                cur.execute("UPDATE work_sessions SET status='CLOSED',ended_at=%s,ended_at_trusted=%s,good_qty=%s,defect_qty=%s,rework_qty=%s,note=%s,finish_request_id=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *",(finish_at,ended_at_trusted,good,defect,rework,str(data.get('note','')),request_id,session_id)); closed=cur.fetchone()
            if setup_parent_id is not None:
                cur.execute("""UPDATE operations SET setup_completed_at=%s,setup_completed_session_id=%s,
                    updated_at=CURRENT_TIMESTAMP WHERE id=%s""",(finish_at,session_id,setup_parent_id))
                record_event(cur,event_type='SETUP_COMPLETED',category='OPERATION',title='Hoàn tất setup máy',
                    operation_id=setup_parent_id,session_id=session_id,actor_id=audit_actor_user_id,
                    actor_name=audit_actor_username,correlation_id=audit_correlation_id or request_id,
                    occurred_at=finish_at,metadata={'setup_operation_id':row['operation_id']})
            with timer.stage('reconcile_operation_and_po'):
                # Same PO-row-serialization hot spot as start() -- see its
                # comment above lock_startable_operation().
                reconcile_operation_and_po(cur,row['operation_id'])
            response=_json_safe({'ok':True,'session':dict(closed),'idempotent_replay':False})
            with timer.stage('idempotency_insert'):
                cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'FINISH',Jsonb(response)))
            # V66: transactionally-consistent audit row, same cursor/commit as the
            # UPDATE above -- see start() for the same rationale. before=the OPEN
            # session snapshot captured under FOR UPDATE at the top of this method.
            with timer.stage('audit_and_events'):
                record_audit(cur,action='SESSION_FINISHED',entity_type='work_session',entity_id=str(session_id),
                    actor_username=audit_actor_username,actor_user_id=audit_actor_user_id,employee_id=row['employee_id'],
                    correlation_id=audit_correlation_id or request_id,before=_json_safe(dict(row)),after=response['session'],source='mesflow.web')
                for movement in movements:
                    record_event(cur,event_type={'GOOD':'GOOD_QUANTITY_RECORDED','DEFECT':'DEFECT_QUANTITY_RECORDED','REPAIRABLE':'REPAIRABLE_DEFECT_RECORDED'}[movement['movement_type']],
                      category={'GOOD':'QUANTITY','DEFECT':'DEFECT','REPAIRABLE':'REWORK'}[movement['movement_type']],title={'GOOD':'Ghi nhận sản lượng đạt','DEFECT':'Ghi nhận sản lượng lỗi','REPAIRABLE':'Ghi nhận lỗi sửa được'}[movement['movement_type']],
                      operation_id=row['operation_id'],session_id=session_id,actor_id=audit_actor_user_id,actor_name=audit_actor_username,quantity_delta=movement['delta'],correlation_id=audit_correlation_id or request_id,metadata={'movement_id':movement['id']})
                record_event(cur,event_type='SESSION_FINISHED',category='SESSION',title='Kết thúc phiên làm việc',operation_id=row['operation_id'],session_id=session_id,
                    actor_id=audit_actor_user_id,actor_name=audit_actor_username,correlation_id=audit_correlation_id or request_id,occurred_at=finish_at,
                    metadata={'good':good,'defect':defect,'repairable':rework,'request_id':request_id})
            timer.emit(request_id=request_id,session_id=session_id,operation_id=row['operation_id'],idempotent_replay=False)
            return response

    def finish(self,session_id,data,audit_actor_username='',audit_actor_user_id=None,audit_correlation_id=''):
        with transaction() as conn:
            return self._finish_within(conn,session_id,data,audit_actor_username,audit_actor_user_id,audit_correlation_id)

    def finish_many(self,items,audit_actor_username='',audit_actor_user_id=None,audit_correlation_id=''):
        """Atomic batch finish for /session/group/finish --
        ALL items succeed or the WHOLE transaction rolls back (a single
        `with transaction()` shared across every item, via _finish_within()),
        never a partial commit with some sessions closed and others not.
        `items`: list of (session_id, data) tuples, data shaped like
        finish()'s own `data` param (request_id/good_qty/defect_qty/
        rework_qty/note per item). Returns the list of per-item responses in
        the SAME order as `items` -- raises (and rolls back everything) on
        the first item that fails: a true atomic batch, not a
        partial-result/recovery-semantics design."""
        with transaction() as conn:
            return [self._finish_within(conn,session_id,data,audit_actor_username,audit_actor_user_id,audit_correlation_id)
                    for session_id,data in items]
    def list(self,limit=200):
        return fetch_all("""SELECT s.*,e.employee_no,e.name employee_name,o.code operation_code,o.name operation_name
        FROM work_sessions s JOIN employees e ON e.id=s.employee_id JOIN operations o ON o.id=s.operation_id
        ORDER BY s.id DESC LIMIT %s""",(limit,))

    def auto_close_for_shift_end(self,session_id:int,shift_end_at,correlation_id:str='',close_reason:str='AUTO_SHIFT_END'):
        """A DEDICATED auto-close
        lifecycle -- deliberately NOT a thin wrapper around
        `finish(good_qty=0,...)`, since finish() conflates quantity entry/input-consumption
        validation/reconciliation/audit/domain-events for a REAL operator
        action with what an unattended system boundary-crossing needs).

        Keeps whatever good/defect/rework the session already had (never
        invents a number -- `record_quantities()` records zero movements
        when nothing changed, so this never fabricates a quantity_movements
        row either), reconciles Operation/PO from the resulting CLOSED
        fact, and marks close_reason/closed_by_system/shift_boundary_used_at
        (migration 0040) so an auto-closed session is queryable/auditable
        as distinct from a real operator finish -- SESSION_AUTO_CLOSED is a
        separate domain event type from SESSION_FINISHED, never disguised
        as a manual finish.

        Idempotent + concurrency-safe (Phase 3): an advisory xact lock
        keyed per session_id serializes two reconciliation runs racing on
        the SAME session (the same pattern lock_idempotency_key() uses for
        START/FINISH's request_id); if the session is no longer OPEN by the
        time the lock is acquired (already manually finished, or already
        auto-closed by a run that got there first), this is a no-op
        returning None -- callers (ShiftSessionReconciliationService) must
        treat None as "nothing to do", never as an error.
        """
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,1))',(f'auto-close-session-{session_id}',))
                # Same PO-lock-first requirement as start()/finish() -- see
                # lock_production_order_for_operation_first()'s docstring.
                # The reconciliation service can run several sessions
                # concurrently (Phase 3 concurrency-safety), so this is not
                # theoretical here either.
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if pre: lock_production_order_for_operation_first(cur,pre['operation_id'])
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,))
                row=cur.fetchone()
                if not row:
                    return None
                if row['status']!='OPEN':
                    return None
                if shift_end_at<=row['started_at']:
                    raise ValueError(f'shift_end_at {shift_end_at} is not after session #{session_id} started_at {row["started_at"]}')
                good=int(row.get('good_qty') or 0);defect=int(row.get('defect_qty') or 0);rework=int(row.get('rework_qty') or 0)
                # Same overlap guard finish() applies -- auto-close must not
                # silently create a time-range conflict finish() itself
                # would have refused. Cùng phạm vi như finish(): chỉ so với
                # chính Operation này, nếu không thì một người còn N session mở
                # lúc hết ca sẽ tự chặn nhau và không cái nào đóng được.
                _raise_overlap(_find_employee_session_overlap(cur,row['employee_id'],row['started_at'],shift_end_at,session_id,operation_id=row['operation_id']))
                # Mirrors finish()'s own input-consumption upsert (kept
                # consistent even though quantities aren't changing here) so
                # an auto-closed session's ledger row is never silently
                # stale/missing relative to a manually-finished one.
                _validate_and_upsert_input_consumption(cur,session_id=session_id,target_operation_id=row['operation_id'],good_qty=good,defect_qty=defect,origin='AUTO_SHIFT_CLOSE')
                reason_text = ('Tự động đóng phiên ngoài ca vào cuối ngày'
                               if close_reason == 'AUTO_CALENDAR_DAY_END'
                               else 'Tự động đóng ca vào cuối giờ làm việc')
                record_quantities(cur,session=row,good=good,defect=defect,rework=rework,actor_id=None,actor_name='SYSTEM',
                    source='AUTO_SHIFT_CLOSE',reason=reason_text,correlation_id=correlation_id)
                # quantity_confirmed=FALSE: a human never confirmed the final
                # numbers for THIS close (see migration 0042) -- even if
                # good/defect already carry some real value from earlier in
                # the shift, nobody has looked at and confirmed them as the
                # session's true final result. ReportRepository.session_
                # exceptions() surfaces this as AUTO_CLOSED_UNCONFIRMED until
                # an admin/supervisor correction (adjust()/edit_session())
                # flips it back TRUE.
                cur.execute("""UPDATE work_sessions SET status='CLOSED',ended_at=%s,good_qty=%s,defect_qty=%s,rework_qty=%s,
                    close_reason=%s,closed_by_system=TRUE,shift_boundary_used_at=%s,
                    quantity_confirmed=FALSE,updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s RETURNING *""",(shift_end_at,good,defect,rework,close_reason,shift_end_at,session_id))
                closed=cur.fetchone()
                reconcile_operation_and_po(cur,row['operation_id'])
                response=_json_safe({'ok':True,'session':dict(closed),'auto_closed':True})
                record_audit(cur,action='SESSION_AUTO_CLOSED',entity_type='work_session',entity_id=str(session_id),
                    actor_username='SYSTEM',actor_user_id=None,employee_id=row['employee_id'],correlation_id=correlation_id,
                    before=_json_safe(dict(row)),after=response['session'],source='shift-reconciliation',
                    metadata={'shift_end_at':shift_end_at.isoformat() if hasattr(shift_end_at,'isoformat') else str(shift_end_at),
                              'close_reason':close_reason})
                event_title = ('Phiên làm việc ngoài ca đã được hệ thống đóng cuối ngày'
                               if close_reason == 'AUTO_CALENDAR_DAY_END'
                               else 'Phiên làm việc đã được hệ thống đóng khi hết ca')
                record_event(cur,event_type='SESSION_AUTO_CLOSED',category='SESSION',title=event_title,
                    operation_id=row['operation_id'],session_id=session_id,actor_name='SYSTEM',correlation_id=correlation_id,
                    occurred_at=shift_end_at,metadata={'close_reason':close_reason,'good':good,'defect':defect,'rework':rework})
                return response

class QCRepository:
    def start(self,data,user_id):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT id,operation_id FROM work_sessions WHERE id=%s FOR SHARE',(int(data['session_id']),)); session=cur.fetchone()
                if not session: raise NotFoundError('Không tìm thấy phiên làm việc')
                cur.execute('INSERT INTO qc_inspections(session_id,operation_id,inspector_user_id) VALUES(%s,%s,%s) RETURNING *',(session['id'],session['operation_id'],user_id)); return cur.fetchone()
    def complete(self,inspection_id,data):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE qc_inspections SET status='COMPLETED',good_qty=%s,defect_qty=%s,defect_reason=%s,completed_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE id=%s AND status='OPEN' RETURNING *",(max(int(data.get('good_qty',0) or 0),0),max(int(data.get('defect_qty',0) or 0),0),str(data.get('defect_reason','')),inspection_id)); row=cur.fetchone()
                if not row: raise ConflictError('inspection missing or completed')
                return row
    def list(self,limit=200): return fetch_all('SELECT * FROM qc_inspections ORDER BY id DESC LIMIT %s',(limit,))

class SupervisorRepository:
    def adjust(self,session_id,data,user_id):
        good=max(int(data.get('good_qty',0) or 0),0); defect=max(int(data.get('defect_qty',0) or 0),0); rework=max(int(data.get('rework_qty',0) or 0),0); reason=str(data.get('reason','')).strip()
        if rework>defect: raise ValueError('rework_qty cannot exceed defect_qty')
        if not reason: raise ValueError('reason required')
        request_id=str(data.get('request_id') or '').strip()
        with transaction() as conn:
            if request_id:
                with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
                replay=WorkSessionRepository()._replay(conn,request_id,'SESSION_ADJUST')
                if replay is not None:return replay
            with conn.cursor() as cur:
                # Same PO-lock-first requirement as WorkSessionRepository's
                # start()/finish() -- see
                # lock_production_order_for_operation_first()'s docstring.
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if pre: lock_production_order_for_operation_first(cur,pre['operation_id'])
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); row=cur.fetchone()
                if not row: raise NotFoundError('Không tìm thấy phiên làm việc')
                _guard_quantity_shape(good=good,defect=defect,rework=rework,repaired=int(row.get('repaired_qty') or 0),scrap=int(row.get('scrap_qty') or 0))
                # Một session cũ có thể đã nằm sẵn trên OP phụ (dữ liệu có
                # trước guard này). Điều chỉnh số lượng lên đó là ghi thêm sản
                # lượng vào chỗ không ai cộng -- chặn ở đây, cùng luật với
                # edit_session()/transfer_operation(). Chỉ soi phần lệnh này
                # ĐANG ĐẶT: scrap là số cũ mang theo chứ không phải thứ adjust()
                # ghi, tính cả nó thì một session phụ lỡ có scrap>0 sẽ không sửa
                # được gì nữa -- khoá luôn cả đường sửa sai.
                _guard_support_operation_quantity(cur,row['operation_id'],
                    good=good,defect=defect,rework=rework)
                if row['status']=='CLOSED':
                    _validate_and_upsert_input_consumption(cur,session_id=session_id,target_operation_id=row['operation_id'],good_qty=good,defect_qty=defect,origin='ADMIN_EDIT')
                _guard_rework_ledger(cur,session_id,rework=rework,repaired=int(row.get('repaired_qty') or 0),scrap=int(row.get('scrap_qty') or 0))
                cur.execute('SELECT username FROM users WHERE id=%s',(user_id,));actor_row=cur.fetchone();actor_name=(actor_row or {}).get('username','')
                movements=record_quantities(cur,session=row,good=good,defect=defect,rework=rework,actor_id=user_id,actor_name=actor_name,source='CORRECTION',reason=reason,correlation_id=request_id)
                # An explicit admin/supervisor correction IS the human
                # confirmation this session was missing (spec section 2/4) --
                # always flips quantity_confirmed back TRUE, whatever it was
                # before (see migration 0042).
                cur.execute('UPDATE work_sessions SET good_qty=%s,defect_qty=%s,rework_qty=%s,quantity_confirmed=TRUE,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(good,defect,rework,session_id))
                reconcile_operation_and_po(cur,row['operation_id'])
                cur.execute("""INSERT INTO operation_adjustments(session_id,operation_id,old_good_qty,new_good_qty,old_defect_qty,new_defect_qty,old_rework_qty,new_rework_qty,reason,adjusted_by)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",(session_id,row['operation_id'],row['good_qty'],good,row['defect_qty'],defect,int(row.get('rework_qty') or 0),rework,reason,user_id)); result=_json_safe(dict(cur.fetchone()))
                record_event(cur,event_type='VALUE_CHANGED',category='CHANGE',title='Điều chỉnh sản lượng phiên làm việc',description=reason,operation_id=row['operation_id'],session_id=session_id,actor_id=user_id,actor_name=actor_name,correlation_id=request_id,metadata={'adjustment_id':result['id'],'movements':[x['id'] for x in movements]})
                if request_id:cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'SESSION_ADJUST',Jsonb(result)))
                return result
    def edit_session(self,session_id,data,user_id,expected_updated_at=None):
        reason=str(data.get('reason') or '').strip()
        if not reason: raise ValueError('Phải nhập lý do chỉnh sửa phiên làm việc')
        request_id=str(data.get('request_id') or '').strip()
        with transaction() as conn:
            if request_id:
                with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
                replay=WorkSessionRepository()._replay(conn,request_id,'SESSION_EDIT')
                if replay is not None:return replay
            with conn.cursor() as cur:
                # P1 fix (2026-08-28 business-logic audit): lock the
                # owning PO(s) FIRST, before the session row -- the same
                # "PO must be the very first lock any session-mutating
                # transaction takes, period" invariant every OTHER
                # session-mutating method here (start/finish/adjust/
                # exclude/restore/transfer_operation) already follows; see
                # lock_production_order_for_operation_first()'s own
                # docstring for the confirmed, previously-fixed deadlock
                # this ordering exists to prevent. edit_session() was the
                # one remaining method that locked the session row first,
                # which is a real deadlock opportunity against a
                # concurrent finish() on the SAME session: finish() always
                # locks PO-then-session; a supervisor's edit_session() on
                # that same session used to lock session-then-PO (via
                # reconcile_operation_and_po() further down) -- a classic
                # AB/BA cycle that PostgreSQL's deadlock detector would
                # abort one side of, failing either a live kiosk FINISH or
                # a supervisor's correction outright under ordinary
                # concurrent load. Locks BOTH the current and (if the edit
                # also reassigns operation_id) the target Operation's PO,
                # in ascending PO-id order, matching transfer_operation()'s
                # own established pattern for the same two-PO case.
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if not pre: raise NotFoundError('Không tìm thấy phiên làm việc')
                op_ids=sorted({int(pre['operation_id']),int(data.get('operation_id') or pre['operation_id'])})
                cur.execute('SELECT DISTINCT production_order_id FROM operations WHERE id=ANY(%s) ORDER BY production_order_id',(op_ids,))
                for po_row in cur.fetchall():
                    cur.execute('SELECT id FROM production_orders WHERE id=%s FOR UPDATE',(po_row['production_order_id'],))

                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); old=cur.fetchone()
                if not old: raise NotFoundError('Không tìm thấy phiên làm việc')
                # §11 of the 2026-08-28 Session Exception Resolution modal
                # task: optional, opt-in concurrency guard -- expected_
                # updated_at is None for every pre-existing caller (Session
                # Management's own full editor), so this changes nothing for
                # them. The inline exception-resolution modal is the one
                # caller that loads a Session, may sit open for a while, and
                # needs to know if ANOTHER supervisor changed it meanwhile --
                # checked here, inside the SAME row lock the rest of this
                # method already takes, so there is no separate check-then-
                # update race window.
                #
                # Parse-then-compare, never a raw string match: a real
                # caller got expected_updated_at from a PRIOR API response,
                # and this codebase's own JSON responses are NOT consistent
                # about how a bare datetime serializes (Flask's default
                # provider emits RFC 822; a route that pre-converts via
                # _json_safe emits ISO 8601) -- str(old['updated_at']) vs a
                # client-held string of either format made EVERY correction
                # spuriously 409 as SESSION_CHANGED even when nothing had
                # changed. Caught live by qa-center's
                # session_exception_resolution_modal.py scenario (mocked
                # unit/integration tests never exercised the real
                # read-then-send-back-unchanged path with a real datetime).
                # _parse_client_timestamp() understands both formats; a
                # timestamp that fails to parse at all still correctly
                # falls back to a raw compare, so a genuinely bogus/altered
                # value is still caught as a change, not silently accepted.
                if expected_updated_at is not None:
                    parsed=_parse_client_timestamp(str(expected_updated_at))
                    mismatch=(old['updated_at']!=parsed) if parsed is not None else (_json_safe(old['updated_at'])!=str(expected_updated_at))
                else:
                    mismatch=False
                if mismatch:
                    raise SessionChangedError(
                        'Phiên làm việc đã được người khác thay đổi. Vui lòng xem lại dữ liệu mới nhất.',
                        current=_json_safe(dict(old)))
                employee_id=int(data.get('employee_id') or old['employee_id'])
                operation_id=int(data.get('operation_id') or old['operation_id'])
                station_id=data.get('station_id',old['station_id']); station_id=int(station_id) if station_id not in (None,'') else None
                status=str(data.get('status') or old['status']).upper()
                if status not in ('OPEN','CLOSED'): raise ValueError('Trạng thái phiên làm việc không hợp lệ')
                started_at=data.get('started_at') or old['started_at']
                ended_at=data.get('ended_at')
                if status=='OPEN': ended_at=None
                elif not ended_at: ended_at=old['ended_at'] or started_at
                good=max(int(data.get('good_qty',old['good_qty']) or 0),0); defect=max(int(data.get('defect_qty',old['defect_qty']) or 0),0); rework=max(int(data.get('rework_qty',old.get('rework_qty',0)) or 0),0)
                if rework>defect: raise ValueError('rework_qty cannot exceed defect_qty')
                note=str(data.get('note',old.get('note') or ''))
                cur.execute('SELECT 1 FROM employees WHERE id=%s AND active=TRUE',(employee_id,))
                if not cur.fetchone(): raise ValueError('Nhân viên không tồn tại hoặc đã khóa')
                cur.execute(f'SELECT o.status,o.code,{TYPE_VALUE_O} operation_type FROM operations o WHERE o.id=%s FOR UPDATE',(operation_id,)); target_operation=cur.fetchone()
                if not target_operation: raise ValueError('Operation không tồn tại')
                if status=='OPEN' and target_operation and str(target_operation.get('status') or '').upper()=='CANCELLED':
                    raise ConflictError(f"Operation {target_operation.get('code') or operation_id} đã CANCELLED, không thể mở lại phiên làm việc")
                # Cùng luật với transfer_operation(): edit_session() cũng đổi
                # được operation_id VÀ số lượng trong một lệnh, nên nó phải qua
                # đúng guard đó chứ không phải một luật riêng (hoặc không có
                # luật nào, như trước 71.0.0.277).
                _guard_support_operation_quantity(
                    cur,operation_id,operation_type=target_operation.get('operation_type'),
                    operation_code=target_operation.get('code'),
                    good=good,defect=defect,rework=rework)
                cur.execute('SELECT %s::timestamptz st,%s::timestamptz en',(started_at,ended_at)); times=cur.fetchone()
                if times['en'] is not None and times['en'] < times['st']: raise ValueError('Giờ kết thúc phải sau giờ bắt đầu')
                # Cùng phạm vi như start()/finish(): chỉ chồng giờ trên CHÍNH
                # Operation này mới là lỗi. Quản trị viên sửa giờ một session
                # của người đang trông nhiều máy không được bị chặn chỉ vì
                # session ở máy khác cũng chạy trong khoảng đó.
                _raise_overlap(_find_employee_session_overlap(cur,employee_id,times['st'],times['en'],session_id,operation_id=operation_id))
                if status=='CLOSED':
                    _validate_and_upsert_input_consumption(cur,session_id=session_id,target_operation_id=operation_id,good_qty=good,defect_qty=defect,origin='ADMIN_EDIT')
                else:
                    cur.execute('DELETE FROM operation_input_consumptions WHERE session_id=%s',(session_id,))
                _guard_quantity_shape(good=good,defect=defect,rework=rework,repaired=int(old.get('repaired_qty') or 0),scrap=int(old.get('scrap_qty') or 0))
                _guard_rework_ledger(cur,session_id,rework=rework,repaired=int(old.get('repaired_qty') or 0),scrap=int(old.get('scrap_qty') or 0))
                cur.execute('SELECT username FROM users WHERE id=%s',(user_id,));actor_row=cur.fetchone();actor_name=(actor_row or {}).get('username','')
                movements=record_quantities(cur,session=old,good=good,defect=defect,rework=rework,actor_id=user_id,actor_name=actor_name,source='CORRECTION',reason=reason,correlation_id=request_id)
                # Same confirmation rule as adjust() above.
                cur.execute("""UPDATE work_sessions SET employee_id=%s,operation_id=%s,station_id=%s,status=%s,started_at=%s::timestamptz,ended_at=%s::timestamptz,good_qty=%s,defect_qty=%s,rework_qty=%s,note=%s,quantity_confirmed=TRUE,updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *""",(employee_id,operation_id,station_id,status,started_at,ended_at,good,defect,rework,note,session_id)); new=cur.fetchone()
                cur.execute("""INSERT INTO operation_adjustments(session_id,operation_id,old_good_qty,new_good_qty,old_defect_qty,new_defect_qty,old_rework_qty,new_rework_qty,reason,adjusted_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(session_id,operation_id,old['good_qty'],good,old['defect_qty'],defect,int(old.get('rework_qty') or 0),rework,reason,user_id))
                reconcile_operation_and_po(cur,old['operation_id'])
                if int(old['operation_id'])!=operation_id:
                    reconcile_operation_and_po(cur,operation_id)
                result=_json_safe({'old':dict(old),'item':dict(new),'reason':reason})
                record_event(cur,event_type='VALUE_CHANGED',category='CHANGE',title='Chỉnh sửa phiên làm việc',description=reason,operation_id=operation_id,session_id=session_id,actor_id=user_id,actor_name=actor_name,correlation_id=request_id,metadata={'before':_json_safe(dict(old)),'after':_json_safe(dict(new)),'movement_ids':[x['id'] for x in movements]})
                if request_id:cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'SESSION_EDIT',Jsonb(result)))
                return result

    def transfer_operation(self,session_id,data,user_id,actor_role=''):
        """Chuyen Operation (spec section 6): a DEDICATED action, deliberately
        separate from edit_session()'s generic field-by-field form. Operation
        is the one field where a wrong click has outsized consequences --
        the session's quantities silently start counting toward a different
        Part/PO's progress -- so it gets its own confirm step and its own
        validation instead of riding along inside an ordinary time/quantity
        correction.

        Rules (spec section 6): new Operation must exist and not be
        CANCELLED; same-Part transfers are always allowed; a cross-Part
        transfer (still same PO) requires the caller to have explicitly
        confirmed (confirm_cross_part=true) -- never silently allowed; a
        cross-PO transfer is blocked unless the actor is 'admin' (this
        RBAC's highest role -- there is no separate finer-grained permission
        for it, see AGENTS.md's real role list).
        """
        new_operation_id=int(data.get('operation_id') or 0)
        if not new_operation_id: raise ValueError('Chưa chọn Operation mới')
        reason=str(data.get('reason') or '').strip()
        if not reason: raise ValueError('Phải nhập lý do chuyển Operation')
        confirm_cross_part=bool(data.get('confirm_cross_part'))
        request_id=str(data.get('request_id') or '').strip()
        with transaction() as conn:
            if request_id:
                with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
                replay=WorkSessionRepository()._replay(conn,request_id,'SESSION_OPERATION_TRANSFER')
                if replay is not None:return replay
            with conn.cursor() as cur:
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if not pre: raise NotFoundError('Không tìm thấy phiên làm việc')
                cur.execute('SELECT production_order_id FROM operations WHERE id=%s',(pre['operation_id'],)); src_ref=cur.fetchone()
                if not src_ref: raise NotFoundError('Không tìm thấy phiên làm việc')
                cur.execute('SELECT production_order_id FROM operations WHERE id=%s',(new_operation_id,)); tgt_ref=cur.fetchone()
                if not tgt_ref: raise ValueError('Operation không tồn tại')
                # Lock every PO involved, in a FIXED (ascending id) order --
                # same deadlock-avoidance reasoning as
                # lock_production_order_for_operation_first()'s own docstring,
                # generalized to the (rare, admin-only) two-different-PO case
                # a reverse concurrent transfer could otherwise deadlock on.
                for po_id in sorted({src_ref['production_order_id'],tgt_ref['production_order_id']}):
                    cur.execute('SELECT id FROM production_orders WHERE id=%s FOR UPDATE',(po_id,))
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); old=cur.fetchone()
                if not old: raise NotFoundError('Không tìm thấy phiên làm việc')
                if int(old['operation_id'])==new_operation_id: raise ValueError('Operation mới trùng Operation hiện tại')
                cur.execute("""SELECT o.id,o.code,o.name,o.status,o.part_id,o.production_order_id,p.code part_code,
                    po.code po_code FROM operations o JOIN parts p ON p.id=o.part_id
                    JOIN production_orders po ON po.id=o.production_order_id WHERE o.id=%s FOR UPDATE OF o""",(old['operation_id'],))
                source_op=cur.fetchone()
                cur.execute(f"""SELECT o.id,o.code,o.name,o.status,o.part_id,o.production_order_id,
                    {TYPE_VALUE_O} operation_type,p.code part_code,
                    po.code po_code FROM operations o JOIN parts p ON p.id=o.part_id
                    JOIN production_orders po ON po.id=o.production_order_id WHERE o.id=%s FOR UPDATE OF o""",(new_operation_id,))
                target_op=cur.fetchone()
                if not target_op: raise ValueError('Operation không tồn tại')
                if str(target_op.get('status') or '').upper()=='CANCELLED':
                    raise ConflictError(f"Operation {target_op.get('code') or new_operation_id} đã CANCELLED, không thể chuyển vào")
                # A2: session mang sản lượng KHÔNG được chuyển sang OP phụ.
                # SETUP và SỬA HÀNG cố ý bị loại khỏi mọi rollup sản xuất (xem
                # reportable_session_sql / reconcile_operation), nên chuyển một
                # session có good/NG/rework/phế vào đó làm số lượng đó BIẾN MẤT
                # khỏi tiến độ PO mà không có dấu vết nào -- OP nguồn mất sản
                # lượng, OP đích không nhận, tổng không cân. Chặn ở tầng
                # service chứ không phải ở giao diện: kiosk, API và Excel đều
                # đi qua đây.
                _guard_support_operation_quantity(
                    cur,new_operation_id,operation_type=target_op.get('operation_type'),
                    operation_code=target_op.get('code'),
                    good=old.get('good_qty'),defect=old.get('defect_qty'),
                    rework=old.get('rework_qty'),scrap=old.get('scrap_qty'))
                if int(target_op['production_order_id'])!=int(source_op['production_order_id']):
                    if str(actor_role or '').lower()!='admin':
                        raise ConflictError(f"Operation mới thuộc PO khác ({target_op.get('po_code')} khác {source_op.get('po_code')}); chỉ admin mới được chuyển khác PO")
                elif int(target_op['part_id'])!=int(source_op['part_id']) and not confirm_cross_part:
                    raise ConflictError(f"Operation mới thuộc Part khác ({target_op.get('part_code')} khác {source_op.get('part_code')}); cần xác nhận rõ trước khi chuyển")
                cur.execute('SELECT username FROM users WHERE id=%s',(user_id,));actor_row=cur.fetchone();actor_name=(actor_row or {}).get('username','')
                # Time and good/reject quantities stay exactly as they were --
                # only the Operation assignment (and, transitively, which
                # PO/Part's progress+KPI count them) changes.
                cur.execute('UPDATE work_sessions SET operation_id=%s,quantity_confirmed=TRUE,updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING *',(new_operation_id,session_id)); new=cur.fetchone()
                # Dòng vật tư phải theo session sang Operation MỚI. Trước đây
                # transfer_operation() không đụng operation_input_consumptions
                # -- edit_session() thì có -- nên sau khi chuyển, dòng ledger
                # vẫn ghi target_operation_id là OP CŨ và rút từ nguồn của OP
                # cũ. Sản lượng đếm cho OP mới, còn nguyên liệu vẫn trừ của OP
                # cũ: hai bên sổ nói hai chuyện khác nhau.
                #
                # Chỉ áp cho session đã CLOSED (session OPEN chưa có số lượng
                # nên chưa giữ đầu vào). Helper tự xoá dòng nếu OP mới không
                # bật giới hạn đầu vào, và ném ConflictError nếu OP nguồn của
                # OP mới không đủ hàng -- lúc đó cả transaction quay lui và
                # người dùng nhận đúng lý do, thay vì chuyển xong mới phát
                # hiện sổ vật tư sai.
                if str(old.get('status') or '').upper()=='CLOSED':
                    _validate_and_upsert_input_consumption(
                        cur,session_id=session_id,target_operation_id=new_operation_id,
                        good_qty=int(old.get('good_qty') or 0),defect_qty=int(old.get('defect_qty') or 0),
                        origin='TRANSFER')
                reconcile_operation_and_po(cur,int(source_op['id']))
                reconcile_operation_and_po(cur,int(target_op['id']))
                result=_json_safe({'old':dict(old),'item':dict(new),'reason':reason,
                    'from_operation':{'id':source_op['id'],'code':source_op['code'],'name':source_op['name']},
                    'to_operation':{'id':target_op['id'],'code':target_op['code'],'name':target_op['name']}})
                record_event(cur,event_type='OPERATION_TRANSFERRED',category='CHANGE',
                    title='Chuyển Operation cho phiên làm việc',description=reason,
                    operation_id=new_operation_id,session_id=session_id,actor_id=user_id,actor_name=actor_name,
                    correlation_id=request_id,
                    metadata={'from_operation_id':source_op['id'],'from_operation_code':source_op['code'],
                              'to_operation_id':target_op['id'],'to_operation_code':target_op['code'],'reason':reason})
                if request_id:cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'SESSION_OPERATION_TRANSFER',Jsonb(result)))
                return result

    def exclude_session(self,session_id,data,user_id,actor_username=''):
        """Loai khoi bao cao (spec section 7): never deletes -- the session
        stays in history/audit forever, only its contribution to time/
        quantity/KPI/progress reporting stops (reconcile_operation() filters
        excluded_from_reports=TRUE out at the source, see migration 0042)."""
        reason=str(data.get('reason') or '').strip()
        if not reason: raise ValueError('Phải chọn lý do khi loại phiên làm việc khỏi báo cáo')
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if not pre: raise NotFoundError('Không tìm thấy phiên làm việc')
                lock_production_order_for_operation_first(cur,pre['operation_id'])
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); old=cur.fetchone()
                if not old: raise NotFoundError('Không tìm thấy phiên làm việc')
                if old['excluded_from_reports']: raise ConflictError('Phiên làm việc đã được loại khỏi báo cáo')
                cur.execute("""UPDATE work_sessions SET excluded_from_reports=TRUE,exclusion_reason=%s,
                    excluded_by=%s,excluded_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s RETURNING *""",(reason,actor_username,session_id)); new=cur.fetchone()
                # Loại khỏi báo cáo thì phải NHẢ luôn phần đầu vào session này
                # đang giữ. operation_input_consumptions không nối sang
                # work_sessions khi cộng tổng đã phân bổ (xem
                # _validate_and_upsert_input_consumption), nên một session bị
                # loại vẫn tiếp tục chiếm sản lượng của OP nguồn: nó không còn
                # đóng góp gì cho báo cáo nhưng vẫn chặn OP đích khác lấy đúng
                # số hàng đó. restore_session() cấp lại, và cấp lại có thể
                # thất bại nếu trong lúc đó người khác đã lấy -- đó là câu trả
                # lời ĐÚNG, hơn là âm thầm phân bổ vượt.
                cur.execute('DELETE FROM operation_input_consumptions WHERE session_id=%s',(session_id,))
                reconcile_operation_and_po(cur,int(old['operation_id']))
                result=_json_safe({'old':dict(old),'item':dict(new),'reason':reason})
                record_event(cur,event_type='SESSION_EXCLUDED',category='CHANGE',title='Loại phiên làm việc khỏi báo cáo',
                    description=reason,operation_id=old['operation_id'],session_id=session_id,actor_id=user_id,
                    actor_name=actor_username,metadata={'reason':reason})
                return result

    def restore_session(self,session_id,data,user_id,actor_username=''):
        """Undo exclude_session() -- report/KPI/progress count this session
        again from the next reconcile onward. Requires a reason for the same
        auditability reason exclude itself does."""
        reason=str(data.get('reason') or '').strip()
        if not reason: raise ValueError('Phải nhập lý do khôi phục phiên làm việc vào báo cáo')
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT operation_id FROM work_sessions WHERE id=%s',(session_id,)); pre=cur.fetchone()
                if not pre: raise NotFoundError('Không tìm thấy phiên làm việc')
                lock_production_order_for_operation_first(cur,pre['operation_id'])
                cur.execute('SELECT * FROM work_sessions WHERE id=%s FOR UPDATE',(session_id,)); old=cur.fetchone()
                if not old: raise NotFoundError('Không tìm thấy phiên làm việc')
                if not old['excluded_from_reports']: raise ConflictError('Phiên làm việc hiện không bị loại khỏi báo cáo')
                cur.execute("""UPDATE work_sessions SET excluded_from_reports=FALSE,exclusion_reason='',
                    excluded_by='',excluded_at=NULL,updated_at=CURRENT_TIMESTAMP
                    WHERE id=%s RETURNING *""",(session_id,)); new=cur.fetchone()
                # Cấp lại đúng phần đầu vào đã nhả khi loại. Nếu OP nguồn không
                # còn đủ (người khác đã lấy trong lúc session này bị loại) thì
                # ConflictError làm cả transaction quay lui: session ở nguyên
                # trạng thái bị loại và người dùng biết vì sao, thay vì được
                # khôi phục trên một lượng hàng không tồn tại.
                if str(old.get('status') or '').upper()=='CLOSED':
                    _validate_and_upsert_input_consumption(
                        cur,session_id=session_id,target_operation_id=old['operation_id'],
                        good_qty=int(old.get('good_qty') or 0),defect_qty=int(old.get('defect_qty') or 0),
                        origin='RESTORE')
                reconcile_operation_and_po(cur,int(old['operation_id']))
                result=_json_safe({'old':dict(old),'item':dict(new),'reason':reason})
                record_event(cur,event_type='SESSION_RESTORED',category='CHANGE',title='Khôi phục phiên làm việc vào báo cáo',
                    description=reason,operation_id=old['operation_id'],session_id=session_id,actor_id=user_id,
                    actor_name=actor_username,metadata={'reason':reason,'previous_exclusion_reason':old.get('exclusion_reason')})
                return result

    def create_manual_session(self,data,user_id,actor_username=''):
        """Bổ sung phiên (Operation Detail): a worker forgot to scan
        start/finish on a past day, so a manager records the work after the
        fact as a REAL historical CLOSED work_sessions row -- never a patch
        on the aggregate totals. Overview, Operation Detail, reports and PO
        progress all read work_sessions, so they pick it up through the same
        reconcile_operation_and_po() every other write path uses.

        Always CLOSED: it can never show up in active_worker_list (OPEN
        only). Same integrity rules as edit_session(): active employee,
        support-OP quantity guard, input-flow ledger, and overlap blocked
        only on the SAME Operation (0054 multi-session stays allowed).
        Audit is written on this transaction's own cursor so the session
        and its SESSION_MANUAL_CREATE row commit or roll back together;
        operation_adjustments gets the 0 -> entered row so the quantity
        history of the session starts from an explicit, attributed entry.
        """
        from zoneinfo import ZoneInfo
        from mesflow.core.config import settings
        def as_int(key,label,required=True):
            raw=data.get(key)
            if raw is None or str(raw).strip()=='':
                if required: raise ValueError(f'Thiếu {label}')
                return 0
            if isinstance(raw,bool): raise ValueError(f'{label} không hợp lệ')
            try:
                value=int(str(raw).strip())
            except (TypeError,ValueError):
                raise ValueError(f'{label} phải là số nguyên') from None
            if isinstance(raw,float) and raw!=value: raise ValueError(f'{label} phải là số nguyên')
            return value
        def as_time(key,label):
            raw=str(data.get(key) or '').strip()
            if not raw: raise ValueError(f'Phải nhập {label}')
            try: value=datetime.fromisoformat(raw.replace('Z','+00:00'))
            except ValueError: raise ValueError(f'{label} không hợp lệ') from None
            # datetime-local from the browser carries no offset: read it in the
            # factory's own timezone, never the browser's or the DB session's.
            return value if value.tzinfo else value.replace(tzinfo=ZoneInfo(settings.timezone_name))
        employee_id=as_int('employee_id','nhân viên'); operation_id=as_int('operation_id','Operation')
        started_at=as_time('started_at','giờ bắt đầu'); ended_at=as_time('ended_at','giờ kết thúc')
        if ended_at<=started_at: raise ValueError('Giờ kết thúc phải sau giờ bắt đầu')
        good=as_int('good_qty','Số đạt',False); defect=as_int('defect_qty','Số lỗi',False); rework=as_int('rework_qty','Lỗi sửa được',False)
        _guard_quantity_shape(good=good,defect=defect,rework=rework,repaired=0,scrap=0)
        reason=str(data.get('reason') or '').strip()
        if not reason: raise ValueError('Phải nhập lý do bổ sung phiên làm việc')
        if len(reason)>500: raise ValueError('Lý do tối đa 500 ký tự')
        note=str(data.get('note') or '').strip()[:500]
        request_id=str(data.get('request_id') or '').strip() or f'MANUAL-{secrets.token_hex(12)}'
        with transaction() as conn:
            with conn.cursor() as cur: lock_idempotency_key(cur,request_id)
            replay=WorkSessionRepository()._replay(conn,request_id,'SESSION_MANUAL_CREATE')
            if replay is not None: return {**replay,'idempotent_replay':True}
            with conn.cursor() as cur:
                # PO first, like every other session-mutating transaction.
                lock_production_order_for_operation_first(cur,operation_id)
                cur.execute(f'SELECT o.id,o.code,o.name,{TYPE_VALUE_O} operation_type FROM operations o WHERE o.id=%s FOR UPDATE',(operation_id,))
                operation=cur.fetchone()
                if not operation: raise NotFoundError('Operation không tồn tại')
                if str(operation.get('operation_type') or '').upper()==SETUP_TYPE:
                    # Closing a SETUP session is what unlocks its parent
                    # Operation; that live gate cannot be back-filled.
                    raise ConflictError('Không bổ sung phiên cho OP setup. Hãy bổ sung trên Operation sản xuất.')
                cur.execute('SELECT id,employee_no,name FROM employees WHERE id=%s AND active=TRUE FOR SHARE',(employee_id,))
                employee=cur.fetchone()
                if not employee: raise NotFoundError('Nhân viên không tồn tại hoặc đã khóa')
                _guard_support_operation_quantity(cur,operation_id,operation_type=operation.get('operation_type'),
                    operation_code=operation.get('code'),good=good,defect=defect,rework=rework)
                cur.execute('SELECT CURRENT_TIMESTAMP now_at'); now_at=cur.fetchone()['now_at']
                if ended_at>now_at: raise ValueError('Giờ kết thúc không được ở tương lai')
                _raise_overlap(_find_employee_session_overlap(cur,employee_id,started_at,ended_at,None,operation_id=operation_id))
                cur.execute("""INSERT INTO work_sessions(employee_id,operation_id,station_id,device_uuid,status,started_at,ended_at,
                    good_qty,defect_qty,rework_qty,note,start_request_id,finish_request_id,close_reason,closed_by_system,quantity_confirmed)
                    VALUES(%s,%s,NULL,'','CLOSED',%s,%s,0,0,0,%s,%s,%s,'MANUAL_SUPPLEMENT',FALSE,TRUE) RETURNING *""",
                    (employee_id,operation_id,started_at,ended_at,note,request_id,request_id))
                blank=cur.fetchone(); session_id=blank['id']
                _validate_and_upsert_input_consumption(cur,session_id=session_id,target_operation_id=operation_id,good_qty=good,defect_qty=defect,origin='ADMIN_EDIT')
                actor_name=actor_username
                if not actor_name and user_id is not None:
                    cur.execute('SELECT username FROM users WHERE id=%s',(user_id,)); actor_name=(cur.fetchone() or {}).get('username','')
                movements=record_quantities(cur,session=blank,good=good,defect=defect,rework=rework,actor_id=user_id,actor_name=actor_name,
                    source='MANUAL_SUPPLEMENT',reason=reason,correlation_id=request_id)
                cur.execute('UPDATE work_sessions SET good_qty=%s,defect_qty=%s,rework_qty=%s WHERE id=%s RETURNING *',(good,defect,rework,session_id))
                row=cur.fetchone()
                cur.execute("""INSERT INTO operation_adjustments(session_id,operation_id,old_good_qty,new_good_qty,old_defect_qty,new_defect_qty,old_rework_qty,new_rework_qty,reason,adjusted_by)
                    VALUES(%s,%s,0,%s,0,%s,0,%s,%s,%s) RETURNING id""",(session_id,operation_id,good,defect,rework,reason,user_id))
                adjustment_id=cur.fetchone()['id']
                reconcile_operation_and_po(cur,operation_id)
                session_json=_json_safe(dict(row))
                details={'actor':actor_name,'actor_user_id':user_id,'reason':reason,'session_id':session_id,'operation_id':operation_id,
                    'operation_code':operation.get('code'),'employee_id':employee_id,'employee_no':employee.get('employee_no'),
                    'started_at':session_json['started_at'],'ended_at':session_json['ended_at'],
                    'good_qty':good,'defect_qty':defect,'rework_qty':rework,'note':note,'adjustment_id':adjustment_id,'request_id':request_id}
                record_audit(cur,action='SESSION_MANUAL_CREATE',entity_type='work_session',entity_id=str(session_id),
                    actor_username=actor_name,actor_user_id=user_id,employee_id=employee_id,correlation_id=request_id,
                    after=session_json,metadata=details,source='mesflow.web')
                for movement in movements:
                    record_event(cur,event_type={'GOOD':'GOOD_QUANTITY_RECORDED','DEFECT':'DEFECT_QUANTITY_RECORDED','REPAIRABLE':'REPAIRABLE_DEFECT_RECORDED'}[movement['movement_type']],
                        category={'GOOD':'QUANTITY','DEFECT':'DEFECT','REPAIRABLE':'REWORK'}[movement['movement_type']],
                        title={'GOOD':'Ghi nhận sản lượng đạt','DEFECT':'Ghi nhận sản lượng lỗi','REPAIRABLE':'Ghi nhận lỗi sửa được'}[movement['movement_type']],
                        operation_id=operation_id,session_id=session_id,actor_id=user_id,actor_name=actor_name,quantity_delta=movement['delta'],
                        correlation_id=request_id,occurred_at=ended_at,metadata={'movement_id':movement['id'],'manual_supplement':True})
                record_event(cur,event_type='SESSION_MANUAL_CREATED',category='SESSION',title='Bổ sung phiên làm việc',description=reason,
                    operation_id=operation_id,session_id=session_id,actor_id=user_id,actor_name=actor_name,correlation_id=request_id,
                    occurred_at=ended_at,metadata=details)
                response={'ok':True,'session':session_json,'adjustment_id':adjustment_id,'idempotent_replay':False}
                cur.execute('INSERT INTO kiosk_idempotency(request_id,action,response_json) VALUES(%s,%s,%s)',(request_id,'SESSION_MANUAL_CREATE',Jsonb(response)))
                return response

    def penalty(self,data,user_id):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO penalty_tickets(employee_id,operation_id,session_id,points,reason,issued_by)
                VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",(int(data['employee_id']),data.get('operation_id'),data.get('session_id'),int(data.get('points',0) or 0),str(data.get('reason','')),user_id)); return cur.fetchone()
