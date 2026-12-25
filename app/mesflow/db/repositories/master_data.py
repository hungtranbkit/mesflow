from __future__ import annotations
from typing import Any
import uuid
from datetime import datetime
from mesflow.core.time_policy import parse_datetime_utc
from psycopg import sql
from mesflow.domain import expected_time
from mesflow.db.connection import transaction, fetch_all
from .base import BaseRepository, NotFoundError, ConflictError, RepositoryError, reportable_session_sql
from .production_state import reconcile_operation_and_po, lock_production_order_for_operation_first
from .dependency_graph import validate_operation_dependencies
from .setup_ops import SETUP_CODE_SUFFIX, display_key_sql
from mesflow.domain.policy import SETUP_TYPE
from mesflow.domain.qr_identity import new_operation_qr
from mesflow.domain.trace import record_event

class EmployeeRepository(BaseRepository):
    table='employees'; id_column='id'
    selectable_columns=(
        'id','employee_no','name','department','team','position','employment_status','active','qr',
        'birth_date','hometown','phone','identity_number','identity_issue_date','current_address',
        'start_date','end_date','contract_1','contract_2','created_at','updated_at'
    )
    writable_columns=(
        'employee_no','name','department','team','position','employment_status','active','qr',
        'birth_date','hometown','phone','identity_number','identity_issue_date','current_address',
        'start_date','end_date','contract_1','contract_2'
    )

    @staticmethod
    def _normalize(data):
        clean=dict(data or {})
        for key in ('employee_no','name','department','team','position','employment_status','qr','hometown','phone','identity_number','current_address','contract_1','contract_2'):
            if key in clean:
                clean[key]=str(clean[key] or '').strip()
        if 'employee_no' in clean:
            clean['employee_no']=clean['employee_no'].upper()
        if 'employment_status' in clean:
            clean['employment_status']=clean['employment_status'] or 'Đang làm'
            clean['active']=clean['employment_status']!='Đã nghỉ'
        for key in ('birth_date','identity_issue_date','start_date','end_date'):
            if key in clean and clean[key] in ('',None):
                clean[key]=None
        return clean

    def create(self,data):
        data=self._normalize(data)
        no=str(data.get('employee_no','')).strip().upper()
        name=str(data.get('name','')).strip()
        if not no: raise ValueError('Mã nhân viên không được để trống')
        if not name: raise ValueError('Họ tên không được để trống')
        data['employee_no']=no
        data.setdefault('qr',f'WF|EMP|{no}')
        return super().create(data)

    def update(self,entity_id,data):
        clean=self._normalize(data)
        if 'employee_no' in clean and not clean['employee_no']:
            raise ValueError('Mã nhân viên không được để trống')
        if 'name' in clean and not clean['name']:
            raise ValueError('Họ tên không được để trống')
        if clean.get('employee_no') and not clean.get('qr'):
            clean['qr']=f"WF|EMP|{clean['employee_no']}"
        return super().update(entity_id,clean)

    def list_with_stats(self,limit=1000,offset=0):
        # Employees master-data list KPI column -- must not count an
        # excluded_from_reports session's quantity/session_count.
        query=("SELECT e.*, COALESCE(s.session_count,0) AS session_count, "
               "COALESCE(s.total_good_qty,0) AS total_good_qty "
               "FROM employees e LEFT JOIN ("
               "SELECT employee_id, COUNT(*) AS session_count, "
               "COALESCE(SUM(good_qty),0) AS total_good_qty "
               f"FROM work_sessions WHERE {reportable_session_sql('')} GROUP BY employee_id"
               ") s ON s.employee_id=e.id "
               "ORDER BY e.employee_no,e.id LIMIT %s OFFSET %s")
        return fetch_all(query,(limit,offset))

class StationRepository(BaseRepository):
    table='stations'; id_column='id'
    selectable_columns=('id','code','name','workshop','production_line','active','created_at','updated_at')
    writable_columns=('code','name','workshop','production_line','active')

class EquipmentRepository(BaseRepository):
    table='equipment'; id_column='id'
    selectable_columns=('id','code','name','equipment_type','status','active','notes','created_at','updated_at')
    writable_columns=('code','name','equipment_type','status','active','notes')

class SalesOrderRepository(BaseRepository):
    table='sales_orders'; id_column='id'
    selectable_columns=('id','code','customer_name','contract_no','status','priority','delivery_deadline','notes','created_at','updated_at')
    writable_columns=('code','customer_name','contract_no','status','priority','delivery_deadline','notes')

class ProductionOrderRepository(BaseRepository):
    table='production_orders'; id_column='id'
    selectable_columns=('id','code','sales_order_id','source_template_id','source_template_code','source_template_version','product','planned_quantity','status','priority','due_date','planned_start_at','planned_end_at','notes','created_at','updated_at')
    writable_columns=('code','sales_order_id','product','planned_quantity','status','priority','due_date','planned_start_at','planned_end_at','notes')
    allowed_statuses={'DRAFT','PLANNED','RELEASED','IN_PROGRESS','PAUSED','COMPLETED','CANCELLED'}
    allowed_priorities={'LOW','NORMAL','HIGH','URGENT'}

    def list(self, limit:int=200, offset:int=0, order_by:str|None=None,
             scope_id:int|None=None):
        # The default PO list is newest-created first. NULLS LAST keeps any
        # legacy rows with a missing creation timestamp in a stable final group;
        # id DESC makes equal timestamps deterministic across offset pages.
        # Preserve the repository's explicit single-column sort contract.
        if order_by in self.selectable_columns:
            return super().list(limit=limit,offset=offset,order_by=order_by,scope_id=scope_id)
        query=sql.SQL('SELECT {} FROM {} ORDER BY created_at DESC NULLS LAST,id DESC LIMIT %s OFFSET %s').format(
            sql.SQL(',').join(map(sql.Identifier,self.selectable_columns)),
            sql.Identifier(self.table))
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(query,(limit,offset))
                return list(cur.fetchall())

    @classmethod
    def _normalize(cls,data,*,creating=False):
        clean=dict(data or {})
        if 'code' in clean:
            clean['code']=str(clean.get('code') or '').strip().upper()
            if not clean['code']:
                raise ValueError('Mã PO không được để trống')
        elif creating:
            raise ValueError('Mã PO không được để trống')
        if 'product' in clean:
            clean['product']=str(clean.get('product') or '').strip()
            if not clean['product']:
                raise ValueError('Sản phẩm không được để trống')
        elif creating:
            raise ValueError('Sản phẩm không được để trống')
        if 'planned_quantity' in clean:
            try:
                clean['planned_quantity']=int(clean.get('planned_quantity'))
            except (TypeError,ValueError):
                raise ValueError('Số lượng kế hoạch không hợp lệ')
            if clean['planned_quantity']<=0:
                raise ValueError('Số lượng kế hoạch phải lớn hơn 0')
        elif creating:
            raise ValueError('Số lượng kế hoạch phải lớn hơn 0')
        if 'status' in clean:
            clean['status']=str(clean.get('status') or 'PLANNED').strip().upper()
            if clean['status'] not in cls.allowed_statuses:
                raise ValueError('Trạng thái PO không hợp lệ')
        if 'priority' in clean:
            clean['priority']=str(clean.get('priority') or 'NORMAL').strip().upper()
            if clean['priority'] not in cls.allowed_priorities:
                raise ValueError('Mức ưu tiên PO không hợp lệ')
        for key in ('sales_order_id','due_date','planned_start_at','planned_end_at'):
            if key in clean and clean[key] in ('',None):
                clean[key]=None
        if clean.get('planned_start_at') and clean.get('planned_end_at'):
            try:
                start=parse_datetime_utc(clean['planned_start_at'])
                end=parse_datetime_utc(clean['planned_end_at'])
            except ValueError:
                raise ValueError('Thời gian dự kiến không hợp lệ')
            if end<=start:
                raise ValueError('Thời gian kết thúc dự kiến phải sau thời gian bắt đầu')
            clean['planned_start_at']=start
            clean['planned_end_at']=end
        return clean

    def create(self,data):
        raise ValueError('Production Order phải được tạo từ Template để sao chép Part và Operation')

    def update(self,entity_id,data):
        return super().update(entity_id,self._normalize(data,creating=False))

    def delete(self,entity_id):
        rows=fetch_all('''SELECT
            EXISTS(SELECT 1 FROM work_sessions s JOIN operations o ON o.id=s.operation_id WHERE o.production_order_id=%s) has_sessions,
            EXISTS(SELECT 1 FROM operation_input_consumptions c JOIN operations o ON o.id=c.source_operation_id OR o.id=c.target_operation_id WHERE o.production_order_id=%s) has_ledgers,
            EXISTS(SELECT 1 FROM operations o WHERE o.production_order_id=%s AND (COALESCE(o.done_qty,0)>0 OR COALESCE(o.defect_qty,0)>0 OR COALESCE(o.rework_qty,0)>0)) has_output,
            EXISTS(SELECT 1 FROM kiosk_events e JOIN operations o ON o.id=e.operation_id WHERE o.production_order_id=%s) has_events,
            EXISTS(SELECT 1 FROM operation_adjustments a JOIN operations o ON o.id=a.operation_id WHERE o.production_order_id=%s) has_adjustments,
            EXISTS(SELECT 1 FROM qc_inspections q JOIN operations o ON o.id=q.operation_id WHERE o.production_order_id=%s) has_qc''',(entity_id,entity_id,entity_id,entity_id,entity_id,entity_id))
        info=rows[0] if rows else {}
        found=[label for key,label in {'has_sessions':'Phiên làm việc','has_ledgers':'ledger','has_output':'sản lượng','has_events':'event','has_adjustments':'điều chỉnh','has_qc':'QC'}.items() if info.get(key)]
        if found:
            raise ConflictError('Không thể xóa Production Order vì đã có production history: '+', '.join(found)+'.')
        return super().delete(entity_id)

class PartRepository(BaseRepository):
    table='parts'; id_column='id'
    scope_column='production_order_id'
    selectable_columns=('id','production_order_id','code','name','drawing_path','sort_order','active','created_at','updated_at')
    writable_columns=('production_order_id','code','name','drawing_path','sort_order','active')

    def delete(self,entity_id):
        rows=fetch_all('''SELECT COUNT(*) operation_count,
            COUNT(*) FILTER (WHERE EXISTS(SELECT 1 FROM work_sessions s WHERE s.operation_id=o.id)) session_ops,
            COUNT(*) FILTER (WHERE EXISTS(SELECT 1 FROM operation_input_consumptions c WHERE c.source_operation_id=o.id OR c.target_operation_id=o.id)) ledger_ops,
            COUNT(*) FILTER (WHERE COALESCE(o.done_qty,0)>0 OR COALESCE(o.defect_qty,0)>0 OR COALESCE(o.rework_qty,0)>0) output_ops,
            COUNT(*) FILTER (WHERE EXISTS(SELECT 1 FROM kiosk_events e WHERE e.operation_id=o.id)) event_ops,
            COUNT(*) FILTER (WHERE EXISTS(SELECT 1 FROM operation_adjustments a WHERE a.operation_id=o.id)) adjustment_ops,
            COUNT(*) FILTER (WHERE EXISTS(SELECT 1 FROM qc_inspections q WHERE q.operation_id=o.id)) qc_ops
            FROM operations o WHERE o.part_id=%s''',(entity_id,))
        info=rows[0] if rows else {}
        found=[label for key,label in {'session_ops':'Phiên làm việc','ledger_ops':'ledger','output_ops':'sản lượng','event_ops':'event','adjustment_ops':'điều chỉnh','qc_ops':'QC'}.items() if int(info.get(key) or 0)>0]
        if found:
            raise ConflictError('Không thể xóa Part vì đã có production history: '+', '.join(found)+'.')
        return super().delete(entity_id)

def _assert_legacy_qr_unambiguous(code, qr, *, operation_id=None):
    """Không cho một mã/tem mới làm cho một tem CŨ ngoài xưởng hoá mơ hồ.

    Tem cũ mang payload ``WF|OP|<mã>``, và resolver (domain/qr_identity.py)
    nhận nó khi payload khớp `operations.qr` HOẶC `operations.code`. Hai cột đó
    unique riêng lẻ nhưng không unique CHÉO NHAU, nên một mã có thể vừa là
    `code` của hàng này vừa nằm trong `qr` của hàng kia. Khi đó resolver thấy
    hai hàng và -- đúng như thiết kế -- TỪ CHỐI. Cả hai Operation cùng lúc
    không quét được, ngay giữa ca.

    Đường vào có thật, không phải giả định:

      * Đổi tên mã. `update()` ghi `code` nhưng không đụng `qr`, nên hàng A đổi
        CUT -> CUT-OLD vẫn giữ `qr='WF|OP|CUT'`. Sau đó đặt mã CUT cho hàng B
        là hợp lệ với operations_code_key -- và 'WF|OP|CUT' hoá mơ hồ.
      * Nhập Excel, nơi cột `qr` đi thẳng từ file vào bảng.

    Giữ `qr` cũ nguyên vẹn là CỐ Ý: tem đã in và đang dán ngoài xưởng phải tiếp
    tục quét được. Cái phải chặn là bước sau -- cấp lại mã vừa được giải phóng
    cho một Operation khác trong khi tem cũ vẫn đang đòi nó.
    """
    from mesflow.db.connection import fetch_all
    code=str(code or '').strip()
    qr=str(qr or '').strip()
    if code:
        rows=fetch_all(
            'SELECT id,code FROM operations WHERE upper(qr)=upper(%s) AND id<>COALESCE(%s,-1) LIMIT 1',
            (f'WF|OP|{code}',operation_id))
        if rows:
            raise ConflictError(
                f'Mã {code} vẫn đang được tem QR cũ của Operation {rows[0]["code"]} sử dụng. '
                'Nếu dùng lại mã này thì tem cũ sẽ trỏ tới hai Operation và không quét được nữa. '
                f'Hãy in lại tem cho {rows[0]["code"]} trước, hoặc chọn mã khác.')
    if qr.upper().startswith('WF|OP|') and not qr.upper().startswith('WF|OPID|'):
        claimed=qr[len('WF|OP|'):].strip()
        if claimed and claimed.upper()!=code.upper():
            rows=fetch_all(
                'SELECT id,code FROM operations WHERE upper(code)=upper(%s) AND id<>COALESCE(%s,-1) LIMIT 1',
                (claimed,operation_id))
            if rows:
                raise ConflictError(
                    f'Tem {qr} trùng với mã của Operation {rows[0]["code"]}, nên tem này sẽ trỏ tới '
                    'hai Operation và không quét được. Hãy dùng tem theo id (WF|OPID|<id>) hoặc sửa mã.')


class OperationRepository(BaseRepository):
    table='operations'; id_column='id'
    scope_column='production_order_id'
    selectable_columns=('id','production_order_id','part_id','code','name','done_qty','defect_qty','rework_qty','repaired_qty','scrap_qty','is_rework_op','operation_type','parent_operation_id','requires_setup','expected_setup_minutes','setup_completed_at','status','sort_order','qr','equipment_id','standard_seconds_per_unit','repair_cycle_time_seconds_per_unit','predecessor_operation_id','dependency_type','lag_minutes','planned_start_at','planned_end_at','input_flow_enabled','input_source_operation_id','input_source_kind','defects_consume_input','created_at','updated_at')
    writable_columns=('production_order_id','part_id','code','name','done_qty','defect_qty','rework_qty','status','sort_order','qr','equipment_id','standard_seconds_per_unit','repair_cycle_time_seconds_per_unit','predecessor_operation_id','dependency_type','lag_minutes','planned_start_at','planned_end_at','input_flow_enabled','input_source_operation_id','input_source_kind','defects_consume_input')

    def list(self,*,limit=200,offset=0,scope_id=None):
        # display_key: the Part-qualified name of the Operation. Codes are only
        # unique WITHIN a Part now, so every screen and printed label has to
        # show this instead of the bare code -- identity itself stays o.id.
        #
        # scope_id thu hep ve mot PO TRUOC khi cat theo limit. Khong co no,
        # ORDER BY o.id DESC + tran 1000 dong lam Operation cua PO cu bien mat
        # khoi man chi tiet cua chinh PO do -- xem BaseRepository.scope_column.
        where='WHERE o.production_order_id=%s ' if scope_id is not None else ''
        params=(scope_id,limit,offset) if scope_id is not None else (limit,offset)
        return fetch_all(f"""SELECT o.*,{display_key_sql('o','pt')} display_key,COALESCE(po.planned_quantity,0) AS plan_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.target_operation_id=o.id),0) input_consumed_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id),0) input_allocated_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id AND c.source_qty_kind='GOOD'),0) good_allocated_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id AND c.source_qty_kind='REWORK'),0) rework_allocated_qty
            FROM operations o JOIN production_orders po ON po.id=o.production_order_id
              LEFT JOIN parts pt ON pt.id=o.part_id
            {where}ORDER BY o.id DESC LIMIT %s OFFSET %s""",params)

    def get(self,entity_id):
        row=fetch_all(f"""SELECT o.*,{display_key_sql('o','pt')} display_key,COALESCE(po.planned_quantity,0) AS plan_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.target_operation_id=o.id),0) input_consumed_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id),0) input_allocated_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id AND c.source_qty_kind='GOOD'),0) good_allocated_qty,
              COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=o.id AND c.source_qty_kind='REWORK'),0) rework_allocated_qty
            FROM operations o JOIN production_orders po ON po.id=o.production_order_id
              LEFT JOIN parts pt ON pt.id=o.part_id
            WHERE o.id=%s LIMIT 1""",(entity_id,))
        if not row: raise NotFoundError('operations not found')
        return row[0]

    @staticmethod
    def _validate_flow(data, *, existing_id=None):
        source_id=data.get('input_source_operation_id')
        enabled=bool(data.get('input_flow_enabled'))
        source_kind=str(data.get('input_source_kind') or 'GOOD').upper()
        if source_kind not in ('GOOD','REWORK'):
            raise ValueError('Loại nguồn đầu vào phải là GOOD hoặc REWORK')
        data['input_source_kind']=source_kind
        if not enabled or not source_id:
            data['input_source_operation_id']=None
            return data
        source_id=int(source_id)
        if existing_id and source_id==int(existing_id):
            raise ValueError('Operation không thể lấy đầu vào từ chính nó')
        po_id=data.get('production_order_id')
        if existing_id and not po_id:
            rows=fetch_all('SELECT production_order_id FROM operations WHERE id=%s',(existing_id,))
            po_id=rows[0]['production_order_id'] if rows else None
        rows=fetch_all('SELECT production_order_id FROM operations WHERE id=%s',(source_id,))
        if not rows or int(rows[0]['production_order_id'])!=int(po_id or 0):
            raise ValueError('OP nguồn phải thuộc cùng Production Order')
        data['input_source_operation_id']=source_id
        return data

    def create(self,data):
        data=dict(data)
        data.pop('plan_qty',None)
        for field in ('done_qty','defect_qty','rework_qty','status'):
            if field in data and data.get(field) not in (None,0,'0','PLANNED'):
                raise ConflictError('Aggregate và trạng thái Operation được tính từ production records, không thể nhập trực tiếp.')
        data['done_qty']=0; data['defect_qty']=0; data['rework_qty']=0; data['status']='PLANNED'
        data=self._validate_flow(data)
        validate_operation_dependencies(None,int(data.get('production_order_id') or 0),data.get('predecessor_operation_id'),data.get('input_source_operation_id') if data.get('input_flow_enabled') else None)
        code=str(data.get('code','')).strip().upper()
        explicit_qr=str(data.get('qr') or '').strip()
        if explicit_qr:
            # Caller supplied a label identity (e.g. importing an already
            # printed label): keep it, but it must not make a legacy label
            # ambiguous.
            data['qr']=explicit_qr
            _assert_legacy_qr_unambiguous(code,explicit_qr)
            return super().create(data)
        # New Operation, system-generated label: WF|OPID|<id>. The id only
        # exists after INSERT and qr is NOT NULL UNIQUE, so insert with a
        # one-off pending token and bind the OPID payload in the SAME
        # transaction -- no reader ever sees the pending value. The legacy
        # guard still runs on the code: reusing a code an old printed label
        # claims would make that label ambiguous.
        _assert_legacy_qr_unambiguous(code,'')
        data['qr']=f'PENDING-OP-{uuid.uuid4().hex}'
        clean={k:v for k,v in data.items() if k in self.writable_columns}
        columns=list(clean)
        query=sql.SQL('INSERT INTO {} ({}) VALUES ({}) RETURNING {}').format(
            sql.Identifier(self.table),
            sql.SQL(',').join(map(sql.Identifier,columns)),
            sql.SQL(',').join(sql.Placeholder()*len(columns)),
            sql.Identifier(self.id_column))
        try:
            with transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute(query,tuple(clean[c] for c in columns))
                    new_id=cur.fetchone()[self.id_column]
                    cur.execute('UPDATE operations SET qr=%s WHERE id=%s',
                                (new_operation_qr(new_id),new_id))
                    return new_id
        except Exception as exc:
            if getattr(exc,'sqlstate',None)=='23505': raise ConflictError(str(exc)) from exc
            raise

    def update(self,entity_id,data):
        clean=dict(data or {})
        clean.pop('plan_qty',None)
        current=self.get(entity_id)
        history_rows=fetch_all('SELECT COUNT(*) n FROM work_sessions WHERE operation_id=%s',(entity_id,))
        has_history=bool(history_rows and int(history_rows[0].get('n') or 0)>0)
        if any(key in clean for key in ('done_qty','defect_qty','rework_qty')):
            requested=(int(clean.get('done_qty',current.get('done_qty') or 0) or 0),
                       int(clean.get('defect_qty',current.get('defect_qty') or 0) or 0),
                       int(clean.get('rework_qty',current.get('rework_qty') or 0) or 0))
            actual=(int(current.get('done_qty') or 0),int(current.get('defect_qty') or 0),int(current.get('rework_qty') or 0))
            if requested!=actual:
                raise ConflictError('Không thể sửa trực tiếp aggregate của Operation đã có production history. Hãy điều chỉnh phiên làm việc với lý do để giữ audit.')
        if 'status' in clean:
            requested_status=str(clean.get('status') or '').upper()
            if requested_status != str(current.get('status') or '').upper():
                raise ConflictError('Trạng thái Operation được tính từ production records; hãy dùng transition endpoint phù hợp.')
        merged=dict(current); merged.update(clean)
        merged=self._validate_flow(merged,existing_id=entity_id)
        validate_operation_dependencies(int(entity_id),int(merged.get('production_order_id') or 0),merged.get('predecessor_operation_id'),merged.get('input_source_operation_id') if merged.get('input_flow_enabled') else None)
        old_source=current.get('input_source_operation_id') if current.get('input_flow_enabled') else None
        new_source=merged.get('input_source_operation_id') if merged.get('input_flow_enabled') else None
        ledger_target=int(current.get('input_consumed_qty') or 0)
        allocated=int(current.get('input_allocated_qty') or 0)
        good_allocated=int(current.get('good_allocated_qty') or 0)
        rework_allocated=int(current.get('rework_allocated_qty') or 0)
        old_kind=str(current.get('input_source_kind') or 'GOOD')
        new_kind=str(merged.get('input_source_kind') or 'GOOD')
        if (old_source != new_source or old_kind != new_kind) and ledger_target>0:
            raise ConflictError(f'Không thể đổi OP nguồn vì Operation đã tiêu thụ {ledger_target} sản phẩm. Hãy hoàn tác/điều chỉnh các phiên làm việc liên quan trước.')
        if 'done_qty' in clean and int(clean.get('done_qty') or 0)<good_allocated:
            raise ConflictError(f'Không thể giảm sản lượng đạt xuống dưới {good_allocated} vì số lượng này đã được phân bổ cho các OP đích.')
        if 'rework_qty' in clean:
            rework=int(clean.get('rework_qty') or 0); defect=int(merged.get('defect_qty') or 0)
            if rework<0 or rework>defect:
                raise ValueError('Lỗi sửa được phải từ 0 đến tổng số lỗi')
            if rework<rework_allocated:
                raise ConflictError(f'Không thể giảm lỗi sửa được xuống dưới {rework_allocated} vì số lượng này đã được phân bổ cho OP sửa chữa.')
        if 'defect_qty' in clean and int(clean.get('defect_qty') or 0)<int(merged.get('rework_qty') or 0):
            raise ValueError('Tổng số lỗi không thể nhỏ hơn số lỗi sửa được')
        # Preserve fields omitted by PATCH; only validate the merged flow state.
        clean['input_flow_enabled']=bool(merged.get('input_flow_enabled'))
        clean['input_source_operation_id']=merged.get('input_source_operation_id')
        clean['input_source_kind']=merged.get('input_source_kind') or 'GOOD'
        if 'code' in clean or 'qr' in clean:
            _assert_legacy_qr_unambiguous(merged.get('code'),merged.get('qr'),operation_id=int(entity_id))
        writable={k:v for k,v in clean.items() if k in self.writable_columns}
        if not writable:return self.get(entity_id)
        with transaction() as conn:
            with conn.cursor() as cur:
                # Khoá DÒNG production_orders trước, không phải advisory lock.
                # Advisory key ở đây là id của PO nhưng không trùng key nào mà
                # start()/finish() dùng, nên nó không tuần tự hoá được với
                # chúng: khoá dòng THẬT đầu tiên transaction này lấy lại là
                # dòng operations (ở UPDATE bên dưới), rồi mới tới PO trong
                # reconcile -- ngược chiều với đường ghi session. Sửa cấu hình
                # một OP trong khi công nhân kết thúc session trên chính OP đó
                # là đủ để deadlock, và has_history đúng bằng lúc OP đang bận.
                lock_production_order_for_operation_first(cur,int(entity_id))
                cur.execute('SELECT pg_advisory_xact_lock(%s)',(int(merged.get('production_order_id') or 0),))
                validate_operation_dependencies(int(entity_id),int(merged.get('production_order_id') or 0),merged.get('predecessor_operation_id'),merged.get('input_source_operation_id') if merged.get('input_flow_enabled') else None,cur=cur)
                assignments=sql.SQL(',').join(sql.SQL('{}={}').format(sql.Identifier(k),sql.Placeholder()) for k in writable)
                query=sql.SQL('UPDATE operations SET {},updated_at=CURRENT_TIMESTAMP WHERE id=%s RETURNING {}').format(assignments,sql.SQL(',').join(map(sql.Identifier,self.selectable_columns)))
                cur.execute(query,tuple(writable.values())+(entity_id,));updated=cur.fetchone()
                if not updated:raise NotFoundError('operations not found')
                if has_history:reconcile_operation_and_po(cur,int(entity_id))
        return self.get(entity_id) if has_history else updated

    def delete(self,entity_id):
        current=self.get(entity_id)
        if any(int(current.get(key) or 0)>0 for key in ('done_qty','defect_qty','rework_qty')):
            raise ConflictError('Không thể xóa Operation vì đã có sản lượng production.')
        if int(current.get('input_consumed_qty') or 0)>0 or int(current.get('input_allocated_qty') or 0)>0:
            raise ConflictError('Không thể xóa Operation vì đã phát sinh Ledger dòng vật tư.')
        rows=fetch_all('SELECT COUNT(*) n FROM work_sessions WHERE operation_id=%s',(entity_id,))
        history=fetch_all('''SELECT
            EXISTS(SELECT 1 FROM kiosk_events WHERE operation_id=%s) has_events,
            EXISTS(SELECT 1 FROM operation_adjustments WHERE operation_id=%s) has_adjustments,
            EXISTS(SELECT 1 FROM qc_inspections WHERE operation_id=%s) has_qc''',(entity_id,entity_id,entity_id))
        if history and any(history[0].get(key) for key in ('has_events','has_adjustments','has_qc')):
            raise ConflictError('Không thể xóa Operation vì đã có event/audit thực thi.')
        if rows and int(rows[0].get('n') or 0)>0:
            raise ConflictError('Không thể xóa Operation vì đã phát sinh phiên làm việc.')
        refs=fetch_all('SELECT code FROM operations WHERE input_source_operation_id=%s LIMIT 5',(entity_id,))
        if refs:
            raise ConflictError('Không thể xóa Operation vì đang là nguồn đầu vào của: '+', '.join(str(x.get('code')) for x in refs))
        return super().delete(entity_id)

class TemplateRepository(BaseRepository):
    table='templates'; id_column='id'
    selectable_columns=('id','code','name','product','version','active','source_workbook','created_at','updated_at')
    writable_columns=('code','name','product','version','active','source_workbook')

    def list(self, limit:int=200, offset:int=0, order_by:str|None=None):
        """Include the structure counts the Template list actually renders.

        The list panel prints "<n> Part · <n> Operation" straight off
        part_count/operation_count, but the generic BaseRepository.list()
        only ever returns the templates table's own columns -- so those
        fields were always undefined and every row read "0 Part · 0
        Operation", including templates whose Parts and Operations were
        visible in the editor right next to the list (reported on TEST
        2026-09-09). Same aggregate the /templates/available-for-po endpoint
        already uses, kept here so every consumer of /api/templates sees a
        truthful count rather than each screen growing its own query.
        """
        order='t.code,t.id' if order_by not in self.selectable_columns else f't.{order_by}'
        return fetch_all(f"""SELECT t.id,t.code,t.name,t.product,t.version,t.active,t.source_workbook,
                t.created_at,t.updated_at,
                COUNT(DISTINCT tp.id) AS part_count,
                COUNT(DISTINCT tpo.id) AS operation_count
            FROM templates t
            LEFT JOIN template_parts tp ON tp.template_id=t.id
            LEFT JOIN template_operations tpo ON tpo.template_id=t.id
            GROUP BY t.id
            ORDER BY {order} LIMIT %s OFFSET %s""",(limit,offset))

    @staticmethod
    def _normalize(data):
        clean=dict(data or {})
        if 'code' in clean:
            clean['code']=str(clean['code'] or '').strip().upper()
            if not clean['code']:
                raise ValueError('template code required')
        if 'name' in clean:
            clean['name']=str(clean['name'] or '').strip()
            if not clean['name']:
                raise ValueError('template name required')
        for key in ('product','version','source_workbook'):
            if key in clean:
                clean[key]=str(clean[key] or '').strip()
        if 'version' in clean and not clean['version']:
            clean['version']='1.0'
        return clean

    def create(self,data):
        clean=self._normalize(data)
        if not clean.get('code') or not clean.get('name'):
            raise ValueError('template code and name required')
        return super().create(clean)

    def update(self,entity_id,data):
        return super().update(entity_id,self._normalize(data))



class TemplateValidationError(RepositoryError):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def _normalize_part_code(value):
    return str(value or '').strip().upper()


def _validate_template_part_codes(parts, *, template=None):
    normalized=[]
    empty_indexes=[]
    for idx, part in enumerate(parts):
        code=_normalize_part_code(part.get('code'))
        if not code:
            empty_indexes.append(idx)
        normalized.append(code)
    if empty_indexes:
        details={'part_indexes':empty_indexes}
        if template:
            details.update({'template_id':template.get('id'),'template_code':template.get('code')})
        raise TemplateValidationError('EMPTY_PART_CODE','Template contains a part without a code.',details)
    counts={}
    for code in normalized:
        counts[code]=counts.get(code,0)+1
    duplicates=sorted(code for code,count in counts.items() if count>1)
    if duplicates:
        details={'duplicate_codes':duplicates}
        if template:
            details.update({'template_id':template.get('id'),'template_code':template.get('code')})
        raise TemplateValidationError('DUPLICATE_PART_CODE_IN_TEMPLATE','Template contains duplicate part codes.',details)
    return normalized


def operation_code_suffix(part_code, op_code):
    """The part-scoped tail of a real Operation code, minus the PO prefix.

    An Operation code only has to be unique WITHIN its Part -- two Parts may
    each have their own OP01. But operations.code (and operations.qr, which is
    derived from it) is globally unique, so the generated code has to carry
    the Part when the Operation code does not already identify it.

    Most existing templates name Operations after the Part they belong to
    (KM-3172005-08-OP02 under Part KM-3172005-08), and those keep the exact
    code they have today. A template using short codes (OP01 in every Part)
    gets the Part folded in, which is what makes those codes safe to repeat.
    Pure function of the two codes -- never of the sibling rows -- so the same
    pair always yields the same result.
    """
    part=_normalize_part_code(part_code)
    code=_normalize_part_code(op_code)
    if not code:
        return ''
    if part and code.startswith(part):
        return code
    return f'{part}-{code}' if part else code


def _validate_template_operation_codes(pairs, *, template=None):
    """Reject anything that would produce two identical Operation codes.

    `pairs` is (part_code, op_code). Checking the GENERATED code rather than
    the raw pair matters: within one Part, `OP01` and `<part>-OP01` are two
    different rows that collapse to the same generated code, and a template
    mixing the two conventions in one Part would otherwise pass validation and
    fail later against operations_code_key -- the exact failure this whole
    guard exists to prevent (TPL-6126, 2026-09-09).

    Duplicates are reported, never auto-renamed: the code is the customer's
    own routing identifier, and minting a different one would put Operations
    into production under a code that appears nowhere in their template.
    """
    counts={}
    for part_code,op_code in pairs:
        suffix=operation_code_suffix(part_code,op_code)
        if not suffix:
            continue
        counts[suffix]=counts.get(suffix,0)+1
    duplicates=sorted(code for code,count in counts.items() if count>1)
    if duplicates:
        details={'duplicate_codes':duplicates}
        if template:
            details.update({'template_id':template.get('id'),'template_code':template.get('code')})
        raise TemplateValidationError(
            'DUPLICATE_OPERATION_CODE_IN_TEMPLATE',
            'Template contains duplicate operation codes.',details)
    return duplicates


def _part_key_of(row):
    """Which Part a Template Operation row belongs to.

    The same rows arrive under two shapes: the Template editor's payload keys
    Parts by `part_key` (a client-side handle, no row exists yet), while
    instantiate() reads template_operations straight from the database and
    keys them by `part_id`. Both are only ever compared against siblings from
    the same call, so either handle works as long as one call uses one shape.
    """
    if 'part_key' in row:
        return str(row.get('part_key'))
    return row.get('part_id')


def _source_index(rows):
    """Two ways to look up a Template Operation: by (Part, mã) and by mã alone.

    The second one is the compatibility path, and it is the one that has to be
    able to say "more than one" -- see resolve_template_source().
    """
    by_part_code={}
    by_code={}
    for row in rows:
        code=str(row.get('code') or '').strip().upper()
        if not code:
            continue
        part=_part_key_of(row)
        by_part_code.setdefault((part,code),row)
        by_code.setdefault(code,[]).append((part,row))
    return by_part_code,by_code


def resolve_template_source(source_code,part_key,by_part_code,by_code,*,part_label=None):
    """Mã OP nguồn của một Operation -> ĐÚNG MỘT hàng Operation, hoặc lỗi.

    `input_source_code` trong Template là một mã trần, mà mã Operation chỉ
    unique trong phạm vi Part. Vậy một mã nguồn có thể ứng với nhiều hàng, và
    câu hỏi "hàng nào" phải có một câu trả lời duy nhất ở MỌI nơi đọc nó --
    nếu chỗ kiểm tra và chỗ tạo PO trả lời khác nhau thì cái được kiểm không
    phải cái được tạo.

    Thứ tự:

      1. Trong Part của chính nó. Đây là nghĩa thường gặp và không bao giờ mơ hồ.
      2. Cả Template, khi đúng một Part có mã đó. Giữ nguyên cho các Template
         cũ vốn trỏ chéo Part (Part sau lấy đầu vào từ Part trước).
      3. Không có -> lỗi "không tìm thấy".
      4. NHIỀU Part có mã đó, và không Part nào là của chính nó -> lỗi MƠ HỒ.

    Ca 4 trước đây lặng lẽ lấy Part ĐẦU TIÊN theo thứ tự sort. Không có lỗi,
    không có cảnh báo: PO được tạo ra trông bình thường, và mọi session kết
    thúc trên OP đích ghi operation_input_consumptions vào OP nguồn của Part
    khác. Đến khi ai đó phát hiện thì chính guard phân bổ lại
    ("Không thể đổi OP nguồn vì Operation đã tiêu thụ N sản phẩm") chặn không
    cho sửa. Thà không tạo được PO còn hơn tạo ra một PO đã sai từ đầu.
    """
    code=str(source_code or '').strip().upper()
    if not code:
        return None
    own=by_part_code.get((part_key,code))
    if own is not None:
        return own
    candidates=by_code.get(code) or []
    if not candidates:
        raise ConflictError(f'Không tìm thấy OP nguồn {code}')
    if len(candidates)>1:
        label=part_label or (lambda part:str(part))
        where=', '.join(sorted({str(label(part)) for part,_ in candidates}))
        raise ConflictError(
            f'OP nguồn {code} có ở nhiều Part ({where}), không xác định được nên lấy đầu vào '
            'từ Part nào. Hãy đặt OP nguồn cùng Part với OP đích, hoặc đổi mã cho khác nhau.')
    return candidates[0][1]


class TemplateTreeRepository:
    @staticmethod
    def _validate_dependency_graph(operations,*,part_label=None):
        """Đồ thị dòng vật tư của Template không được có chu trình.

        Nút là (Part, mã), KHÔNG phải mã trần. Bản cũ khoá theo mã trần, nên
        hai Part cùng dùng OP01 thu về một nút: Part chèn sau ghi đè Part
        trước, cạnh của cả hai bị gộp làm một, và một Template hoàn toàn hợp lệ
        bị báo chu trình không có thật. Ví dụ nhỏ nhất, đã dựng lại được:

            PartA: OP01 (không nguồn), OP02 (nguồn OP01)
            PartB: OP01 (nguồn OP02)

        Ba hàng riêng biệt, không có chu trình nào. Bản cũ trả về
        "Dependency cycle: OP01 -> OP02 -> OP01" và chặn cả việc lưu Template
        lẫn việc tạo PO -- tức là chặn đúng thứ mà việc scope mã theo Part
        sinh ra để cho phép.
        """
        by_part_code,by_code=_source_index(operations)
        state={};stack=[]
        def node_of(row):
            return (_part_key_of(row),str(row.get('code') or '').strip().upper())
        def visit(row):
            node=node_of(row)
            if state.get(node)==1:
                cycle=stack[stack.index(node):]+[node]
                raise ConflictError('Dependency cycle: '+' -> '.join(code for _,code in cycle))
            if state.get(node)==2:return
            state[node]=1;stack.append(node)
            if row.get('input_flow_enabled'):
                source=resolve_template_source(row.get('input_source_code'),_part_key_of(row),
                                               by_part_code,by_code,part_label=part_label)
                if source is not None:visit(source)
            stack.pop();state[node]=2
        for row in operations:
            if str(row.get('code') or '').strip():visit(row)

    def get(self,template_id:int):
        with transaction() as conn:
            template=conn.execute('SELECT * FROM templates WHERE id=%s',(template_id,)).fetchone()
            if not template: raise NotFoundError('template not found')
            parts=conn.execute('SELECT * FROM template_parts WHERE template_id=%s ORDER BY sort_order,id',(template_id,)).fetchall()
            operations=conn.execute('SELECT * FROM template_operations WHERE template_id=%s ORDER BY part_id,sort_order,id',(template_id,)).fetchall()
            equipment=conn.execute('SELECT * FROM template_equipment WHERE template_id=%s ORDER BY id',(template_id,)).fetchall()
            parts,operations=list(parts),list(operations)
            # Tổng thời gian gia công dự kiến. Số NGUỒN (ô tổng của file khách)
            # đã nằm sẵn trong template_operations.expected_total_seconds từ lúc
            # import; trước bản vá này không có chỗ nào đọc nó ra. Tính ở tầng
            # đọc chứ không lưu thêm cột: nó là hàm thuần của các cột đã có, nên
            # lưu thêm là tạo ra một nguồn sự thật thứ hai có thể lệch.
            return {'template':template,'parts':parts,'operations':operations,
                    'equipment':list(equipment),
                    'expected_time':expected_time.summarize(parts,operations)}

    def replace_tree(self,template_id:int,payload:dict[str,Any]):
        parts=list(payload.get('parts') or [])
        operations=list(payload.get('operations') or [])
        equipment=list(payload.get('equipment') or [])
        part_keys=[str(p.get('key',idx)) for idx,p in enumerate(parts)]
        if len(set(part_keys)) != len(part_keys):
            raise ValueError('duplicate part key')
        _validate_template_part_codes(parts)
        if any(not str(p.get('name') or '').strip() for p in parts):
            raise ValueError('part name required')
        if any(str(op.get('part_key')) not in set(part_keys) for op in operations):
            raise ValueError('operation references invalid part')
        if any(not str(op.get('name') or '').strip() for op in operations):
            raise ValueError('operation name required')
        if any(float(op.get('standard_seconds_per_unit') or 0) < 0 for op in operations):
            raise ValueError('standard_seconds_per_unit must be >= 0')
        if any(float(op.get('repair_cycle_time_seconds_per_unit') or 0) < 0 for op in operations):
            raise ValueError('repair_cycle_time_seconds_per_unit must be >= 0')
        # Set() below would silently swallow a duplicate, so check first.
        # Scoped per Part: the same Operation code in two different Parts is
        # allowed, and is what operation_code_suffix() keeps unambiguous.
        part_code_by_key={str(p.get('key',idx)):p.get('code') for idx,p in enumerate(parts)}
        _validate_template_operation_codes(
            [(part_code_by_key.get(str(op.get('part_key'))),op.get('code')) for op in operations])
        op_codes={str(op.get('code') or '').strip().upper() for op in operations if str(op.get('code') or '').strip()}
        for item in operations:
            source=str(item.get('input_source_code') or '').strip().upper()
            code=str(item.get('code') or '').strip().upper()
            if source and source==code: raise ValueError('Operation không thể lấy đầu vào từ chính nó')
            if source and source not in op_codes: raise ValueError(f'Không tìm thấy OP nguồn {source}')
        self._validate_dependency_graph(
            operations,part_label=lambda key:part_code_by_key.get(key) or key)
        equipment_ids=[int(item.get('equipment_id') or 0) for item in equipment]
        if any(x <= 0 for x in equipment_ids):
            raise ValueError('equipment_id required')
        if len(set(equipment_ids)) != len(equipment_ids):
            raise ValueError('duplicate template equipment')
        if any(int(item.get('quantity') or 0) < 1 for item in equipment):
            raise ValueError('equipment quantity must be >= 1')
        with transaction() as conn:
            if not conn.execute('SELECT 1 FROM templates WHERE id=%s',(template_id,)).fetchone():
                raise NotFoundError('template not found')
            conn.execute('DELETE FROM template_equipment WHERE template_id=%s',(template_id,))
            conn.execute('DELETE FROM template_operations WHERE template_id=%s',(template_id,))
            conn.execute('DELETE FROM template_parts WHERE template_id=%s',(template_id,))
            part_ids={}
            for idx,part in enumerate(parts):
                row=conn.execute('INSERT INTO template_parts(template_id,code,name,drawing_path,sort_order) VALUES(%s,%s,%s,%s,%s) RETURNING id',
                    (template_id,part.get('code',''),part.get('name',''),str(part.get('drawing_path') or ''),part.get('sort_order',idx))).fetchone()
                part_ids[str(part.get('key',idx))]=row['id']
            for idx,op in enumerate(operations):
                part_id=part_ids.get(str(op.get('part_key')))
                row=conn.execute('INSERT INTO template_operations(template_id,part_id,code,name,sort_order,equipment_code,standard_seconds_per_unit,repair_cycle_time_seconds_per_unit,input_flow_enabled,input_source_code,input_source_kind,defects_consume_input,requires_setup,expected_setup_minutes,setup_note) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',
                    (template_id,part_id,op.get('code',''),op.get('name',''),op.get('sort_order',idx),op.get('equipment_code',''),float(op.get('standard_seconds_per_unit') or 0),float(op.get('repair_cycle_time_seconds_per_unit') or 0),bool(op.get('input_flow_enabled')),str(op.get('input_source_code') or '').strip().upper() or None,str(op.get('input_source_kind') or 'GOOD').upper(),bool(op.get('defects_consume_input',True)),bool(op.get('requires_setup')),(int(op['expected_setup_minutes']) if str(op.get('expected_setup_minutes') or '').strip() not in ('','None') else None),str(op.get('setup_note') or ''))).fetchone()

            for item in equipment:
                conn.execute('INSERT INTO template_equipment(template_id,equipment_id,quantity) VALUES(%s,%s,%s)',
                    (template_id,item.get('equipment_id'),int(item.get('quantity',1))))
        return self.get(template_id)


    def validate(self,template_id:int):
        with transaction() as conn:
            template=conn.execute('SELECT * FROM templates WHERE id=%s',(template_id,)).fetchone()
            if not template:
                raise NotFoundError('template not found')
            parts=list(conn.execute('SELECT * FROM template_parts WHERE template_id=%s ORDER BY sort_order,id',(template_id,)).fetchall())
            operations=list(conn.execute('SELECT * FROM template_operations WHERE template_id=%s ORDER BY part_id,sort_order,id',(template_id,)).fetchall())
        errors=[]
        try:
            _validate_template_part_codes(parts,template=template)
        except TemplateValidationError as exc:
            errors.append({'code':exc.code.replace('_IN_TEMPLATE',''),'field':'parts.code','values':exc.details.get('duplicate_codes',[]),'details':exc.details})
        try:
            part_code_by_id={p['id']:p.get('code') for p in parts}
            _validate_template_operation_codes(
                [(part_code_by_id.get(op.get('part_id')),op.get('code')) for op in operations],
                template=template)
        except TemplateValidationError as exc:
            errors.append({'code':exc.code.replace('_IN_TEMPLATE',''),'field':'operations.code',
                           'values':exc.details.get('duplicate_codes',[]),'details':exc.details})
        if not parts:
            errors.append({'code':'NO_PARTS','field':'parts','values':[]})
        if not operations:
            errors.append({'code':'NO_OPERATIONS','field':'operations','values':[]})
        # AMBIGUOUS_SOURCE và DEPENDENCY_CYCLE về cùng một chỗ vì màn hình
        # Template hiển thị chúng như nhau: một câu nói rõ phải sửa gì. Phân
        # biệt bằng message, không bằng hai nhánh xử lý.
        try:self._validate_dependency_graph(
            operations,part_label=lambda part_id:part_code_by_id.get(part_id) or part_id)
        except ConflictError as exc:errors.append({'code':'DEPENDENCY_CYCLE','field':'operations.input_source_code','values':[],'message':str(exc)})
        return {'valid':not errors,'template_id':template_id,'template_code':template.get('code'),'part_count':len(parts),'operation_count':len(operations),'errors':errors}


    def instantiate(self,template_id:int,*,code:str,planned_quantity:int=0,sales_order_id=None,due_date=None,planned_start_at=None,planned_end_at=None,priority='NORMAL',notes=''):
        code=str(code or '').strip().upper()
        if not code:
            raise ValueError('Mã Production Order không được để trống')
        if planned_quantity <= 0:
            raise ValueError('Số lượng kế hoạch phải lớn hơn 0')
        priority=str(priority or 'NORMAL').strip().upper()
        if priority not in ProductionOrderRepository.allowed_priorities:
            raise ValueError('Mức ưu tiên PO không hợp lệ')
        with transaction() as conn:
            template=conn.execute('SELECT * FROM templates WHERE id=%s AND active=true',(template_id,)).fetchone()
            if not template:
                raise NotFoundError('Template không tồn tại hoặc đã bị vô hiệu hóa')
            template_parts=conn.execute('SELECT * FROM template_parts WHERE template_id=%s ORDER BY sort_order,id',(template_id,)).fetchall()
            template_ops=conn.execute('SELECT * FROM template_operations WHERE template_id=%s ORDER BY part_id,sort_order,id',(template_id,)).fetchall()
            if not template_parts:
                raise ConflictError('Template chưa có Part. Hãy hoàn thiện Template trước khi tạo PO.')
            if not template_ops:
                raise ConflictError('Template chưa có Operation. Hãy hoàn thiện Template trước khi tạo PO.')
            # Một chỉ mục, dùng cho cả việc kiểm đồ thị lẫn việc nối OP nguồn
            # bên dưới -- part_label chỉ để câu lỗi gọi tên Part chứ không phải
            # mã Part, vì người đọc lỗi đang nhìn Template, không nhìn part_id.
            template_part_name={p['id']:(p.get('code') or p.get('name') or p['id']) for p in template_parts}
            part_label=lambda part_id:template_part_name.get(part_id,part_id)
            by_part_code,by_code=_source_index(template_ops)
            self._validate_dependency_graph(template_ops,part_label=part_label)
            _validate_template_part_codes(list(template_parts), template=template)
            # Checked BEFORE the first INSERT: the transaction would roll the
            # partial clone back anyway, but the user must get a message that
            # says what to fix instead of a raw unique-constraint violation.
            try:
                template_part_code={p['id']:p.get('code') for p in template_parts}
                _validate_template_operation_codes(
                    [(template_part_code.get(op.get('part_id')),op.get('code')) for op in template_ops],
                    template=template)
            except TemplateValidationError as exc:
                duplicates=', '.join(exc.details.get('duplicate_codes') or [])
                raise ConflictError(
                    f"Template {template['code']} có Operation trùng mã trong cùng một Part: {duplicates}. "
                    "Mã Operation được phép trùng giữa các Part khác nhau, nhưng trong cùng một Part "
                    "thì phải khác nhau. Hãy sửa Template rồi tạo lại PO.") from exc
            try:
                po=conn.execute(
                    "INSERT INTO production_orders(code,sales_order_id,source_template_id,source_template_code,source_template_version,product,planned_quantity,status,priority,due_date,planned_start_at,planned_end_at,notes,order_type) VALUES(%s,%s,%s,%s,%s,%s,%s,'PLANNED',%s,%s,%s,%s,%s,%s) RETURNING id",
                    # Loại đơn hàng đi theo từ Template (đọc từ ô LOẠI ĐƠN HÀNG của tờ router).
                    (code,sales_order_id,template['id'],template['code'],template['version'],template['product'] or template['name'],planned_quantity,priority,due_date,planned_start_at,planned_end_at,notes,template.get('order_type')),
                ).fetchone()
            except Exception as exc:
                if 'unique' in str(exc).lower() or 'duplicate' in str(exc).lower():
                    raise ConflictError('Mã Production Order đã tồn tại') from exc
                raise
            part_map={}
            for part in template_parts:
                created=conn.execute(
                    'INSERT INTO parts(production_order_id,code,name,drawing_path,sort_order,active,planned_quantity) VALUES(%s,%s,%s,%s,%s,true,%s) RETURNING id',
                    # Số lượng riêng của Part đi theo Part, KHÔNG lấy theo số
                    # lượng của PO: một Part có thể phải làm gấp 2x/4x số thành
                    # phẩm (bội số BOM). Gộp về QTY của PO là xoá mất định mức.
                    (po['id'],part['code'],part['name'],part.get('drawing_path') or '',
                     part['sort_order'],part.get('planned_quantity')),
                ).fetchone()
                part_map[part['id']]=created['id']
            operation_ids=[]
            template_to_actual={}
            pending_sources=[]
            for idx,op in enumerate(template_ops):
                part_id=part_map.get(op['part_id'])
                if not part_id: continue
                suffix=operation_code_suffix(template_part_code.get(op.get('part_id')),
                                             op['code'] or str(idx+1).zfill(2))
                op_code=f"{code}-{suffix}"
                equipment_id=None
                if op['equipment_code']:
                    eq=conn.execute('SELECT id FROM equipment WHERE UPPER(code)=UPPER(%s)',(op['equipment_code'],)).fetchone()
                    equipment_id=eq['id'] if eq else None
                created=conn.execute(
                    "INSERT INTO operations(production_order_id,part_id,equipment_id,code,name,done_qty,defect_qty,status,sort_order,qr,standard_seconds_per_unit,repair_cycle_time_seconds_per_unit,predecessor_operation_id,dependency_type,lag_minutes,source_op_no,source_title,expected_total_seconds,setup_source_raw) VALUES(%s,%s,%s,%s,%s,0,0,'PLANNED',%s,%s,%s,%s,%s,'FS',0,%s,%s,%s,%s) RETURNING id",
                    # Danh tính nguồn đi theo sang PO: số OP và tiêu đề ĐÚNG NHƯ
                    # TRÊN GIẤY là thứ thợ đứng máy đọc, còn `code` chỉ là mã nội
                    # bộ. Tổng thời gian dự kiến là số liệu NGUỒN, không suy lại.
                    (po['id'],part_id,equipment_id,op_code,op['name'],op['sort_order'],f'PENDING-OP-{uuid.uuid4().hex}',float(op.get('standard_seconds_per_unit') or 0),float(op.get('repair_cycle_time_seconds_per_unit') or 0),None,
                     op.get('source_op_no'),op.get('source_title'),
                     op.get('expected_total_seconds'),op.get('setup_source_raw')),
                ).fetchone()
                # New label payload is the immutable row id (WF|OPID|<id>),
                # bound in the same transaction as the clone.
                conn.execute('UPDATE operations SET qr=%s WHERE id=%s',
                             (new_operation_qr(created['id']),created['id']))
                operation_ids.append(created['id'])
                # A Template that asks for setup arrives ready to run: the
                # linked SETUP support Operation and its printed instruction
                # are cloned here, mapped to the NEW operation ids, inside the
                # same transaction as the rest of the PO. Nobody creates SETUP
                # rows by hand. The suffix comes from setup_ops so a cloned PO
                # and one configured by hand cannot drift apart.
                # template_operations.requires_setup now reads as "this
                # Operation HAS setup work", not "requires setup first". The
                # linked row, its note and its own QR are still cloned; what
                # was dropped is any suggestion that production waits for it.
                if op.get('requires_setup'):
                    conn.execute('UPDATE operations SET requires_setup=TRUE WHERE id=%s',(created['id'],))
                    setup_code=f"{op_code}{SETUP_CODE_SUFFIX}"
                    setup=conn.execute(
                        """INSERT INTO operations(production_order_id,part_id,code,name,done_qty,defect_qty,
                            rework_qty,repaired_qty,scrap_qty,status,sort_order,qr,operation_type,parent_operation_id,
                            expected_setup_minutes)
                           VALUES(%s,%s,%s,%s,0,0,0,0,0,'PLANNED',%s,%s,%s,%s,%s) RETURNING id""",
                        (po['id'],part_id,setup_code,f"Setup {op['name']}",2147483646,
                         f'PENDING-{created["id"]}',SETUP_TYPE,created['id'],op.get('expected_setup_minutes')),
                    ).fetchone()
                    # The printed instruction travels with the Template, so a
                    # cloned PO arrives with the sheet ready to print.
                    conn.execute('UPDATE operations SET setup_note=%s WHERE id=%s',
                                 (str(op.get('setup_note') or ''),setup['id']))
                    # QR addresses the immutable row id, like every new label:
                    # a code can be renamed, an id cannot.
                    conn.execute('UPDATE operations SET qr=%s WHERE id=%s',
                                 (f"WF|OPID|{setup['id']}",setup['id']))
                # Khoá theo (Part, mã) chứ không phải mã trần. Một Template
                # được phép dùng lại một mã OP ở nhiều Part -- đó chính là mục
                # đích của việc scope mã theo Part -- nên map khoá bằng mã trần
                # sẽ để Part insert sau ghi đè Part trước, và OP nguồn của
                # KM-08 âm thầm trỏ sang OP cùng mã của KM-09. Mọi session sau
                # đó ghi operation_input_consumptions vào OP nguồn sai; không
                # có lỗi nào bật ra, và chính guard phân bổ lại chặn không cho
                # sửa.
                op_key=str(op.get('code') or '').strip().upper()
                template_to_actual[(op['part_id'],op_key)]=created['id']
                pending_sources.append((created['id'], op['part_id'], bool(op.get('input_flow_enabled')), str(op.get('input_source_code') or '').strip().upper(), str(op.get('input_source_kind') or 'GOOD').upper(), bool(op.get('defects_consume_input',True))))
            for actual_id,src_part_id,enabled,source_code,source_kind,consume_defects in pending_sources:
                # Cùng một resolver mà _validate_dependency_graph() vừa dùng,
                # nên thứ được kiểm ở trên đúng bằng thứ được tạo ở đây. Bản cũ
                # có hai luật khác nhau: chỗ kiểm nhìn mã trần toàn Template,
                # chỗ tạo lấy Part khớp trước rồi setdefault() lấy Part ĐẦU
                # TIÊN khi mã có ở nhiều Part -- một phép đoán im lặng, đúng
                # thứ resolver này từ chối.
                source_row=resolve_template_source(source_code,src_part_id,by_part_code,by_code,
                                                   part_label=part_label) if source_code else None
                source_id=template_to_actual.get(
                    (source_row['part_id'],str(source_row.get('code') or '').strip().upper())) if source_row else None
                source_kind=source_kind if source_kind in ('GOOD','REWORK') else 'GOOD'
                conn.execute('UPDATE operations SET input_flow_enabled=%s,input_source_operation_id=%s,input_source_kind=%s,defects_consume_input=%s WHERE id=%s',(enabled and bool(source_id),source_id,source_kind,consume_defects,actual_id))
            with conn.cursor() as cur:record_event(cur,event_type='PO_CREATED',category='PO',title='Production Order được tạo',po_id=po['id'],source='NATIVE',metadata={'template_id':template['id'],'template_code':template['code'],'planned_quantity':planned_quantity})
            return {'production_order_id':po['id'],'production_order_code':code,'template_id':template['id'],'template_code':template['code'],'template_version':template['version'],'parts_created':len(part_map),'operations_created':len(operation_ids)}
