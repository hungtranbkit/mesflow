# Trạng thái PO dùng ở file này bám theo mesflow.domain.policy.OPEN_PO_STATUSES
# (RELEASED / IN_PROGRESS / PAUSED). Trước 2026-09-09 chúng lọc theo
# ('IN_PROGRESS','ACTIVE','PAUSED'): 'ACTIVE' KHÔNG phải trạng thái PO hợp lệ,
# còn RELEASED -- trạng thái thật của một PO đã phát hành -- thì bị bỏ sót, nên
# PO vừa phát hành đơn giản là không xuất hiện trên dashboard mà không báo gì.
# test_po_status_policy_is_single_sourced.py khoá hai bên lại với nhau.
from __future__ import annotations
from mesflow.domain.policy import (SETUP_TYPE, production_only_sql, support_only_sql,
                                   type_in_sql, type_is_sql, type_value_sql)
import json
from datetime import date, datetime, timezone, timedelta
from typing import Any
from mesflow.db.connection import transaction, fetch_all, fetch_one
from .base import (NotFoundError, ConflictError, reportable_session_sql,
                   repair_pending_sql, scrap_total_sql)
from mesflow.core.working_calendar import get_working_calendar, get_work_shift, shift_bounds, resolve_shift_context, working_seconds_between,all_shift_working_seconds_between,working_intervals_between,get_work_shifts
from mesflow.core.time_policy import coerce_utc,utc_now,business_date,business_date_start_utc
from mesflow.db.repositories.scheduling import priority_for_operation,priority_sort_key
from mesflow.core.config import settings
from mesflow.domain.audit_presentation import ACTION_CATALOG,CATEGORY_LABELS,present as present_audit_row
from psycopg.types.json import Jsonb

# Bộ lọc loại Operation lấy từ mesflow.domain.policy -- KHÔNG chép lại chuỗi
# COALESCE(...) ở từng câu truy vấn. Trước 2026-09-10 mỗi module tự viết một
# bản, và mỗi lần quên một chỗ là một lần sản lượng của OP phụ lọt vào tiến độ
# PO, hoặc PO không bao giờ đạt COMPLETED.
PRODUCTION_ONLY_O = production_only_sql('o')
PRODUCTION_ONLY_BARE = production_only_sql('')
SUPPORT_ONLY_O = support_only_sql('o')
TYPE_VALUE_O = type_value_sql('o')


class AuditRepository:
    def log(self,actor_username:str,action:str,entity_type:str='',entity_id:str='',details:dict[str,Any]|None=None):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO audit_logs(actor_username,action,entity_type,entity_id,details_json)
                VALUES(%s,%s,%s,%s,%s) RETURNING *""",(actor_username or '',action,entity_type,entity_id,json.dumps(details or {},ensure_ascii=False)))
                return cur.fetchone()
    def recent_login_failures(self,username:str,window_minutes:int,device:str='')->int:
        """LOGIN_FAILED rows for this username inside the window, in ONE bucket:
        the given login-device nonce, or (device='') every unknown client."""
        row=fetch_one("""SELECT count(*) n FROM audit_logs WHERE action='LOGIN_FAILED'
            AND lower(actor_username)=lower(%s) AND created_at>CURRENT_TIMESTAMP-make_interval(mins=>%s)
            AND COALESCE(details_json::jsonb->>'device','')=%s""",
            (username,int(window_minutes),str(device or '')))
        return int((row or {}).get('n') or 0)
    def recently_throttled(self,username:str,device:str='',seconds:int=60)->bool:
        """Bound audit growth: at most one LOGIN_THROTTLED row per bucket per minute."""
        row=fetch_one("""SELECT 1 FROM audit_logs WHERE action='LOGIN_THROTTLED'
            AND lower(actor_username)=lower(%s) AND created_at>CURRENT_TIMESTAMP-make_interval(secs=>%s)
            AND COALESCE(details_json::jsonb->>'device','')=%s LIMIT 1""",(username,int(seconds),str(device or '')))
        return bool(row)
    def list(self,limit:int=200,action:str='',entity_type:str='',entity_id:str='',actor:str='',
             employee_id:int|None=None,date_from:str='',date_to:str='',correlation_id:str='',category:str=''):
        # Business Audit Trail filters (Nhật ký nghiệp vụ) -- Time/User/
        # Employee/PO/Session/Operation are all reachable via
        # entity_type+entity_id (e.g. entity_type='work_session',
        # entity_id=<session id>) plus the V66-added employee_id/
        # correlation_id columns; kept as one flexible query rather than a
        # bespoke endpoint per entity kind. `category` is the friendly
        # filter group (section 13: Session/Sản lượng/PO/Công đoạn/Lịch làm
        # việc/Nhân viên/Xử lý bất thường/Quản trị) -- resolved here to the
        # underlying action codes so a manager never needs to know one.
        where=[]; params=[]
        if action: where.append('action=%s'); params.append(action)
        if category:
            actions=[code for code,meta in ACTION_CATALOG.items() if meta['category']==category]
            where.append('action=ANY(%s)'); params.append(actions or ['__none__'])
        if entity_type: where.append('entity_type=%s'); params.append(entity_type)
        if entity_id: where.append('entity_id=%s'); params.append(entity_id)
        if actor: where.append('actor_username ILIKE %s'); params.append(f'%{actor}%')
        if employee_id is not None: where.append('employee_id=%s'); params.append(employee_id)
        if correlation_id: where.append('correlation_id=%s'); params.append(correlation_id)
        if date_from: where.append('created_at>=%s'); params.append(date_from)
        if date_to: where.append('created_at<=%s'); params.append(date_to)
        clause=(' WHERE '+' AND '.join(where)) if where else ''
        params.append(min(max(limit,1),1000))
        rows=fetch_all(f'SELECT * FROM audit_logs{clause} ORDER BY id DESC LIMIT %s',params)
        return self._enrich(rows)

    def _enrich(self,rows:list[dict[str,Any]]):
        """Attach a human-readable `presentation` to each row (section 1-11),
        via batched lookups -- never one query per row (section 8). The raw
        columns (action/entity_type/entity_id/details_json/before_json/
        after_json/correlation_id/source) are returned unchanged alongside
        it, so the "Thông tin kỹ thuật" section always has complete,
        untouched evidence (section 10/14)."""
        if not rows: return rows
        session_ids:set[int]=set(); employee_ids:set[int]=set(); operation_ids:set[int]=set(); station_ids:set[int]=set()
        parsed:list[tuple[dict,dict,dict]]=[]
        for row in rows:
            details=_safe_json(row.get('details_json')); before=_safe_json(row.get('before_json')); after=_safe_json(row.get('after_json'))
            parsed.append((details,before,after))
            action=row.get('action') or ''
            if row.get('entity_type')=='work_session' and str(row.get('entity_id') or '').isdigit():
                session_ids.add(int(row['entity_id']))
            if action=='SESSION_EXCEPTION_WORKFLOW_UPDATE':
                for it in (details.get('items') or []):
                    sid=it.get('session_id')
                    if sid: session_ids.add(int(sid))
            if action in ('EXCEPTION_ACKNOWLEDGED','EXCEPTION_RESOLVED','EXCEPTION_IGNORED','EXCEPTION_AUTO_IGNORED'):
                sid=details.get('session_id') or after.get('session_id') or before.get('session_id')
                if sid: session_ids.add(int(sid))
            for snapshot in (details.get('old'),details.get('new'),before,after):
                if not snapshot: continue
                if snapshot.get('employee_id'): employee_ids.add(int(snapshot['employee_id']))
                if snapshot.get('operation_id'): operation_ids.add(int(snapshot['operation_id']))
                if snapshot.get('station_id'): station_ids.add(int(snapshot['station_id']))
        sessions:dict[int,dict]={}
        if session_ids:
            for r in fetch_all('SELECT id,employee_id,operation_id,station_id FROM work_sessions WHERE id=ANY(%s)',(list(session_ids),)):
                sessions[r['id']]=r
                if r.get('employee_id'): employee_ids.add(r['employee_id'])
                if r.get('operation_id'): operation_ids.add(r['operation_id'])
                if r.get('station_id'): station_ids.add(r['station_id'])
        employees={r['id']:r for r in fetch_all('SELECT id,employee_no,name FROM employees WHERE id=ANY(%s)',(list(employee_ids),))} if employee_ids else {}
        operations={r['id']:r for r in fetch_all('SELECT id,code,name FROM operations WHERE id=ANY(%s)',(list(operation_ids),))} if operation_ids else {}
        stations={r['id']:r for r in fetch_all('SELECT id,code,name FROM stations WHERE id=ANY(%s)',(list(station_ids),))} if station_ids else {}
        out=[]
        for row,(details,before,after) in zip(rows,parsed):
            enriched=dict(row)
            enriched['details_json']=details; enriched['before_json']=before; enriched['after_json']=after
            enriched['presentation']=present_audit_row(enriched,employees=employees,operations=operations,stations=stations,sessions=sessions)
            out.append(enriched)
        return out

def _safe_json(value):
    if isinstance(value,dict): return value
    if not value: return {}
    try:
        parsed=json.loads(value)
        return parsed if isinstance(parsed,dict) else {}
    except (TypeError,ValueError): return {}

def _worker_list(value):
    """Normalize a jsonb_agg(DISTINCT jsonb_build_object('employee_id',...,
    'name',...)) FILTER (...) aggregate into a sorted list of
    {employee_id,name}. Handles psycopg returning the column already
    decoded (native jsonb adapter), a raw JSON string, or NULL (no row
    matched the FILTER -- e.g. no one currently running the Operation)."""
    if not value: return []
    if isinstance(value,str):
        try: value=json.loads(value)
        except (TypeError,ValueError): return []
    if not isinstance(value,list): return []
    items=[x for x in value if isinstance(x,dict) and x.get('employee_id') is not None]
    return sorted(items,key=lambda x:str(x.get('name') or ''))

def _group_active_workers(sessions):
    """Group OPEN work_sessions rows into {operation_id: [worker,...]}.

    Production Overview hotfix (2026-09-26): each Operation row must name who
    is running it RIGHT NOW, so the source is OPEN sessions only -- never the
    day rollup. One entry per (operation, employee): several people on one
    Operation each get their own entry, and one person holding more than one
    OPEN session on the same Operation is folded into a single entry with
    session_count>1 instead of being listed twice. (uq_open_session_per_employee
    makes that last case impossible today; the grouping does not rely on it.)
    A SETUP session is reported on its parent production Operation with
    setup=True, since that is the row management is watching."""
    grouped:dict[int,dict[Any,dict[str,Any]]]={}
    for s in sessions or []:
        op_id=s.get('operation_id')
        if op_id is None: continue
        key=s.get('employee_id') if s.get('employee_id') is not None else f"session-{s.get('session_id')}"
        workers=grouped.setdefault(int(op_id),{})
        w=workers.get(key)
        started=s.get('started_at')
        if w is None:
            w=workers[key]={'employee_id':s.get('employee_id'),'employee_no':s.get('employee_no') or '',
              'name':s.get('employee_name') or '','started_at':started,'session_count':0,
              'session_ids':[],'station_codes':[],'setup':True}
        w['session_count']+=1
        if s.get('session_id') is not None: w['session_ids'].append(s.get('session_id'))
        code=s.get('station_code')
        if code and code not in w['station_codes']: w['station_codes'].append(code)
        w['setup']=w['setup'] and bool(s.get('is_setup'))
        if started is not None and (w['started_at'] is None or started<w['started_at']): w['started_at']=started
    far=datetime.max.replace(tzinfo=timezone.utc)
    return {op:sorted(ws.values(),key=lambda w:(coerce_utc(w['started_at']) if w['started_at'] else far,str(w['name'])))
            for op,ws in grouped.items()}

def _json_list(value):
    """jsonb_agg column -> list (psycopg may hand back decoded JSON, a raw
    string, or NULL when the aggregate matched nothing)."""
    if isinstance(value,str):
        try: value=json.loads(value)
        except (TypeError,ValueError): return []
    return value if isinstance(value,list) else []

def _attach_today(row,today):
    """Overview row fields for the "Hôm nay" block and today-history line.

    today_worker_list = closed-today workers only; anyone already in
    active_worker_list (OPEN, incl. a SETUP session folded onto this row) is
    dropped from it -- OPEN wins. today_state: RUNNING when someone is on it
    now, STOPPED when it was worked earlier today, IDLE otherwise."""
    t=dict(today.get(int(row['operation_id'])) or {})
    active_ids={w.get('employee_id') for w in row.get('active_worker_list') or [] if w.get('employee_id') is not None}
    history=[w for w in t.pop('worker_list',None) or [] if w.get('employee_id') not in active_ids]
    row['today']=t or None
    row['today_worker_list']=history
    row['today_worker_count']=len(history)
    row['today_last_ended_at']=t.get('last_ended_at')
    row['today_state']=('RUNNING' if row.get('active_worker_list') else
                        'STOPPED' if int(t.get('session_count') or 0)>0 else 'IDLE')

#: |thực tế - dự kiến| under this many seconds reads "Đúng dự kiến" -- the
#: page prints durations to the minute, so a 20 s gap is not "chậm".
TODAY_PACE_TOLERANCE_SECONDS=60

def _attach_today_pace(item):
    """Normalise one today_activity_by_operation() row in place.

    standard_configured=False (no định mức) leaves the comparison fields
    None so the page says "Chưa có định mức" instead of a fake 0 %/100 %.
    delta_seconds = thực tế - dự kiến over the weighted (CLOSED, scored)
    basis; weighted_productivity_percent = dự kiến ÷ thực tế × 100 on that
    same basis; pace SLOW/FAST/ON_TARGET reads the delta with
    TODAY_PACE_TOLERANCE_SECONDS. None while no CLOSED session has output."""
    std=float(item.get('standard_seconds_per_unit') or 0)
    item['standard_configured']=std>0
    item['actual_work_seconds']=int(item.get('work_seconds') or 0)
    item['expected_seconds']=int(round(float(item.get('expected_seconds') or 0)))
    work=int(round(float(item.get('scored_work_seconds') or 0)))
    expected=int(round(float(item.get('scored_expected_seconds') or 0)))
    item['scored_work_seconds'],item['scored_expected_seconds']=work,expected
    item['weighted_session_count']=int(item.get('weighted_session_count') or 0)
    item['employee_ids']=sorted({int(x) for x in item.get('employee_ids') or [] if x is not None})
    if not item['standard_configured'] or work<=0 or expected<=0:
        item['weighted_productivity_percent']=item['delta_seconds']=item['pace']=None
        return item
    delta=work-expected
    item['weighted_productivity_percent']=round(expected/work*100,1)
    item['delta_seconds']=delta
    item['pace']=('SLOW' if delta>=TODAY_PACE_TOLERANCE_SECONDS else
                  'FAST' if delta<=-TODAY_PACE_TOLERANCE_SECONDS else 'ON_TARGET')
    return item

class DashboardRepository:
    @staticmethod
    def _calendar_day_context(shift_date):
        """Return a full local calendar-day window for the day dashboard.

        Shift dashboards keep their existing shift-window semantics.  The
        date dashboard deliberately uses one 00:00-24:00 window so selecting
        a day never hides sessions from another configured shift.
        """
        ctx=resolve_shift_context(shift_date)
        ctx=dict(ctx)
        ctx['range_start']=ctx['day_start']
        ctx['range_end']=ctx['day_end']
        # The date window selects sessions; only configured WORK windows
        # count towards duration. A 24h WORK interval silently counted lunch.
        start,end=ctx['day_start'],ctx['day_end']
        intervals=[]
        cursor=start
        def append(kind,left,right):
            if right<=left:return
            intervals.append({'interval_type':kind,'start_at':left,'end_at':right,
              'start_minute':int((left-start).total_seconds()/60),
              'end_minute':int((right-start).total_seconds()/60),
              'sort_order':len(intervals),'label':'Nghỉ / ngoài ca' if kind=='BREAK' else 'Làm việc'})
        for left,right in working_intervals_between(start,end):
            append('BREAK',cursor,left)
            append('WORK',left,right)
            cursor=right
        append('BREAK',cursor,end)
        ctx['intervals']=intervals
        return ctx

    def summary(self):
        # active_sessions is a dashboard KPI card ("session dang mo") -- an
        # excluded-but-still-OPEN session (spec: "session mo nhung thuc te
        # khong lam") must not inflate it. total_good_qty/defect_qty/
        # rework_qty already come from operations.* (kept correct by
        # reconcile_operation()), not summed here.
        return fetch_one(f"""SELECT
          (SELECT COUNT(*) FROM production_orders) po_total,
          (SELECT COUNT(*) FROM production_orders WHERE status IN ('RELEASED','IN_PROGRESS','PAUSED')) po_active,
          (SELECT COUNT(*) FROM operations WHERE {PRODUCTION_ONLY_BARE}) operation_total,
          (SELECT COUNT(*) FROM operations WHERE status='COMPLETED' AND {PRODUCTION_ONLY_BARE}) operation_completed,
          (SELECT COALESCE(SUM(done_qty),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_good_qty,
          (SELECT COALESCE(SUM(defect_qty),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_defect_qty,
          (SELECT COALESCE(SUM(rework_qty),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_rework_qty,
          (SELECT COALESCE(SUM(repaired_qty),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_repaired_qty,
          (SELECT COALESCE(SUM({repair_pending_sql('')}),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_repair_pending_qty,
          (SELECT COALESCE(SUM({scrap_total_sql('')}),0) FROM operations WHERE {PRODUCTION_ONLY_BARE}) total_scrap_qty,
          (SELECT COUNT(*) FROM work_sessions WHERE status='OPEN' AND {reportable_session_sql('')}) active_sessions,
          -- spec section 5: "Dashboard phai co kha nang bao: Co N session
          -- chua xac nhan so lieu" -- quantity_confirmed=FALSE sessions are
          -- deliberately NOT excluded from the KPI sums above (good_qty=0
          -- there is real, counted data until a human corrects it); this is
          -- purely a visibility signal so nobody mistakes a quiet 0 for a
          -- confirmed zero.
          (SELECT COUNT(*) FROM work_sessions WHERE status='CLOSED' AND closed_by_system AND NOT quantity_confirmed AND {reportable_session_sql('')}) unconfirmed_quantity_sessions,
          (SELECT COUNT(*) FROM employees WHERE active=true) active_employees,
          (SELECT COUNT(*) FROM kiosk_status WHERE last_heartbeat_at >= CURRENT_TIMESTAMP-INTERVAL '2 minutes') online_kiosks,
          (SELECT COUNT(*) FROM kiosk_events WHERE status='OPEN' AND severity IN ('ERROR','CRITICAL')) open_critical_events,
          (SELECT COUNT(*) FROM notifications WHERE status='UNREAD') unread_notifications""")
    def po_progress(self,limit:int=100):
        # PO output must not sum sequential operations. For each Part we use
        # graph terminal operations; legacy Parts without dependency edges use
        # the final sort-order operation. Because the schema has one PO-level
        # plan (no Part-level quantity), multiple terminal Parts are weighted
        # equally and expressed as equivalent finished PO units.
        pending, scrap = repair_pending_sql(""), scrap_total_sql("")
        return fetch_all(f"""WITH ranked_operations AS (
          SELECT o.*,
            ROW_NUMBER() OVER (PARTITION BY o.part_id ORDER BY o.sort_order DESC,o.id DESC) reverse_rank,
            COUNT(*) FILTER (WHERE o.predecessor_operation_id IS NOT NULL) OVER (PARTITION BY o.part_id) edge_count,
            NOT EXISTS(SELECT 1 FROM operations successor WHERE successor.predecessor_operation_id=o.id) graph_terminal
          FROM operations o
          -- P0 (2026-09-09 rework audit): SỬA HÀNG (is_rework_op) is a
          -- workbench, not a routing step. It is created with no predecessor
          -- and sort_order=2147483647, so leaving it in this CTE made it win
          -- `reverse_rank=1` on legacy Parts (stealing the terminal slot from
          -- the real final operation) or add itself to the graph-terminal set
          -- on Parts that have edges. Either way, because it is never
          -- reconciled its done_qty stays 0 forever, so
          -- good_quantity=SUM(done_qty)/COUNT(*) collapsed to 0 (or halved)
          -- and progress_percent with it -- the whole PO read as zero the
          -- moment a single rework item was resolved. Reproduced live.
          WHERE {PRODUCTION_ONLY_O}
        ), terminal_operations AS (
          SELECT * FROM ranked_operations
          WHERE (edge_count>0 AND graph_terminal) OR (edge_count=0 AND reverse_rank=1)
        ), operation_rollup AS (
          -- Same exclusion reconcile_production_order() already applies to the
          -- completed/total rollup that drives PO.status -- without it the
          -- Overview's operation_count/completed_count disagreed with the very
          -- status shown next to them (a PO could be COMPLETED while this said
          -- 3/4, because the never-completed SỬA HÀNG row was being counted).
          SELECT production_order_id,COUNT(*) operation_count,
            COUNT(*) FILTER (WHERE status='COMPLETED') completed_count
          FROM operations WHERE {PRODUCTION_ONLY_BARE} GROUP BY production_order_id
        ), part_rollup AS (
          SELECT production_order_id,COUNT(*) part_count FROM parts GROUP BY production_order_id
        ), operation_progress AS (
          -- Production progress is the ratio of actual good output to the
          -- planned quantity of the same PO/Part operation. Intermediate
          -- operation output is deliberately not treated as PO finished goods.
          SELECT o.production_order_id,
            CASE WHEN COALESCE(p.planned_quantity,0)>0
              THEN GREATEST(COALESCE(o.done_qty,0),0)::numeric ELSE 0 END actual_good_qty,
            GREATEST(COALESCE(p.planned_quantity,0),0)::numeric planned_qty
          FROM operations o JOIN production_orders po ON po.id=o.production_order_id
            JOIN parts p ON p.id=o.part_id
          WHERE {PRODUCTION_ONLY_O}
        ), progress_rollup AS (
          SELECT production_order_id,
            CASE WHEN SUM(planned_qty)>0
              THEN LEAST(GREATEST(ROUND(SUM(actual_good_qty)/SUM(planned_qty)*100,1),0),100)
              ELSE NULL END progress_percent,
            SUM(actual_good_qty)::bigint progress_actual_good_qty,
            SUM(planned_qty)::bigint progress_planned_qty,
            COUNT(*) FILTER (WHERE planned_qty<=0) progress_missing_operation_count,
            CASE WHEN SUM(planned_qty)>0 THEN 'SUM_GOOD_OVER_SUM_PLANNED'
              ELSE 'NO_OPERATION_PLANNED_QUANTITY' END progress_basis
          FROM operation_progress GROUP BY production_order_id
        ), terminal_rollup AS (
          SELECT production_order_id,COUNT(*) terminal_operation_count,
            ROUND(COALESCE(SUM(done_qty),0)::numeric/NULLIF(COUNT(*),0))::bigint good_quantity,
            COALESCE(SUM(defect_qty),0)::bigint defect_quantity,
            -- 0051: rework_qty means "of these defects, how many were
            -- DECLARED REPAIRABLE" -- that is what the kiosk's own "Lỗi sửa
            -- được" input writes and what 0032's ledger calls REPAIRABLE.
            -- Pieces actually recovered at the SỬA HÀNG bench are
            -- repaired_qty; 0044's reading of rework_qty as "fixed" is what
            -- made the Overview print the scrap remainder under "Chờ sửa".
            COALESCE(SUM(rework_qty),0)::bigint repairable_declared_quantity,
            COALESCE(SUM(repaired_qty),0)::bigint repaired_quantity,
            COALESCE(SUM({scrap}),0)::bigint scrapped_quantity
          FROM terminal_operations GROUP BY production_order_id
        ), repair_rollup AS (
          -- P0 2026-09-12: "Chờ sửa" is the DECLARED-REPAIRABLE bucket minus
          -- what the SỬA HÀNG bench has since resolved -- repair_pending_sql(),
          -- shared with operation_overview() and the queue itself so the three
          -- can never drift apart again.
          --
          -- The 2026-09-09 audit corrected this line to defect-rework-scrap on
          -- the belief that rework_qty meant "already fixed". It does not, and
          -- never did on the write path: every input screen labels it "Lỗi sửa
          -- được" and 0032 books it as movement_type REPAIRABLE. So that
          -- correction printed defect-minus-repairable -- the SCRAP remainder --
          -- under "Chờ sửa". Declaring 3 NG of which 2 repairable showed 1;
          -- declaring 5 NG of which 0 repairable queued all 5 for repair.
          -- Reproduced end-to-end through the real finish path in
          -- tests/integration/test_repair_pending_semantics.py before changing
          -- this. See 0051_repair_pending_semantics.py for the full history.
          -- GREATEST(...,0) stays: operation rows are aggregates that can lag a
          -- source session correction (0044's own note on not adding a CHECK).
          SELECT production_order_id,
            COALESCE(SUM({pending}),0)::bigint repair_pending_quantity,
            COALESCE(SUM({pending}*repair_cycle_time_seconds_per_unit),0)::bigint estimated_repair_work_seconds,
            COUNT(*) FILTER (WHERE {pending}>0) repair_operation_count,
            COUNT(*) FILTER (WHERE {pending}>0 AND repair_cycle_time_seconds_per_unit<=0) repair_unconfigured_operation_count
          FROM operations WHERE {PRODUCTION_ONLY_BARE} GROUP BY production_order_id
        ) SELECT po.id,po.id po_id,po.code,po.code po_code,po.product,po.status,
          po.planned_quantity,po.due_date,po.planned_start_at,po.planned_end_at,
          COALESCE(pr.part_count,0) part_count,COALESCE(op.operation_count,0) operation_count,
          COALESCE(op.completed_count,0) completed_count,COALESCE(tr.terminal_operation_count,0) terminal_operation_count,
          COALESCE(tr.good_quantity,0) done_qty,COALESCE(tr.good_quantity,0) good_quantity,
          COALESCE(tr.defect_quantity,0) defect_qty,COALESCE(tr.defect_quantity,0) defect_quantity,
          -- rework_qty keeps carrying the DECLARED-REPAIRABLE total, which is
          -- what work_sessions.rework_qty has always physically held and what
          -- every "Lỗi sửa được" label on screen means. repairable_quantity is
          -- its explicit name; repaired_quantity is the separate, new count of
          -- pieces the bench actually recovered (0051).
          COALESCE(tr.repairable_declared_quantity,0) rework_qty,
          COALESCE(tr.repairable_declared_quantity,0) repairable_quantity,
          COALESCE(tr.repaired_quantity,0) repaired_quantity,
          COALESCE(rr.repair_pending_quantity,0) repair_pending_quantity,
          COALESCE(rr.estimated_repair_work_seconds,0) estimated_repair_work_seconds,
          COALESCE(rr.repair_operation_count,0) repair_operation_count,
          COALESCE(rr.repair_unconfigured_operation_count,0) repair_unconfigured_operation_count,
          -- Phế = written off at declaration (defect-repairable) PLUS written
          -- off at the bench after a failed repair (scrap_qty) -- scrap_total_sql().
          -- Reporting only the second term made a session that declared 5 NG,
          -- none of them repairable, show "Phế 0" while those same 5 pieces sat
          -- in the repair queue.
          COALESCE(tr.scrapped_quantity,0) scrap_quantity,
          GREATEST(COALESCE(po.planned_quantity,0)-COALESCE(tr.good_quantity,0),0) remaining_quantity,
          pg.progress_percent progress_percent,
          COALESCE(pg.progress_basis,'NO_OPERATION_PLANNED_QUANTITY') progress_basis,
          COALESCE(pg.progress_actual_good_qty,0) progress_actual_good_qty,
          COALESCE(pg.progress_planned_qty,0) progress_planned_qty,
          COALESCE(pg.progress_missing_operation_count,0) progress_missing_operation_count
        FROM production_orders po
        LEFT JOIN part_rollup pr ON pr.production_order_id=po.id
        LEFT JOIN operation_rollup op ON op.production_order_id=po.id
        LEFT JOIN terminal_rollup tr ON tr.production_order_id=po.id
        LEFT JOIN progress_rollup pg ON pg.production_order_id=po.id
        LEFT JOIN repair_rollup rr ON rr.production_order_id=po.id
        ORDER BY po.created_at DESC NULLS LAST,po.id DESC LIMIT %s""",(min(max(limit,1),500),))
    def operation_overview(self,limit:int=1000):
        pending, scrap = repair_pending_sql('o'), scrap_total_sql('o')
        rows=fetch_all(f"""SELECT po.id po_id,po.code po_code,po.product,po.status po_status,po.planned_quantity,po.due_date,
          p.id part_id,p.code part_code,p.name part_name,o.id operation_id,o.code operation_code,o.name operation_name,
          CASE WHEN strpos(upper(o.code),upper(p.code))>0 THEN o.code
               ELSE p.code||'-'||o.code END operation_display_key,
          o.status operation_status,COALESCE(o.done_qty,0) done_qty,COALESCE(o.defect_qty,0) defect_qty,
          -- rework_qty = declared repairable; repaired_qty = recovered at the
          -- bench; scrap_qty = written off AT the bench. See 0051.
          COALESCE(o.rework_qty,0) rework_qty,COALESCE(o.repaired_qty,0) repaired_qty,
          {scrap} scrap_qty,
          -- The Tổng quan "Chờ sửa" column the P0 was reported against. Shares
          -- repair_pending_sql() with po_progress() and the queue.
          {pending} repair_pending_quantity,
          COALESCE(o.repair_cycle_time_seconds_per_unit,0) repair_cycle_time_seconds_per_unit,
          ({pending}*COALESCE(o.repair_cycle_time_seconds_per_unit,0))::bigint estimated_repair_work_seconds,
          COUNT(ws.id) FILTER (WHERE ws.status='OPEN') open_session_count,
          STRING_AGG(DISTINCT e.name,', ' ORDER BY e.name) FILTER (WHERE ws.status='OPEN') active_workers,
          MAX(COALESCE(ws.ended_at,ws.updated_at,ws.started_at)) last_activity_at
        FROM operations o JOIN production_orders po ON po.id=o.production_order_id
        JOIN parts p ON p.id=o.part_id LEFT JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')}
        LEFT JOIN employees e ON e.id=ws.employee_id
        -- SỬA HÀNG has no target of its own, so progress_percent below would
        -- render it as a permanently zero row inside every PO's Operation list.
        -- It is a workbench: excluded here for the same reason it is excluded
        -- from every other production rollup.
        WHERE {PRODUCTION_ONLY_O}
        GROUP BY po.id,p.id,o.id
        ORDER BY CASE WHEN COUNT(ws.id) FILTER (WHERE ws.status='OPEN')>0 THEN 0
          WHEN o.status='IN_PROGRESS' THEN 1 WHEN o.status='PAUSED' THEN 2 WHEN o.status='COMPLETED' THEN 4 ELSE 3 END,
          po.updated_at DESC,p.sort_order,o.sort_order,o.id LIMIT %s""",(min(max(limit,1),5000),))
        active=self.active_workers_by_operation()
        today=self.today_activity_by_operation()
        for row in rows:
            workers=active.get(int(row['operation_id']),[])
            row['active_worker_list']=workers
            row['active_worker_count']=len(workers)
            _attach_today(row,today)
            plan=max(int(row.get('planned_quantity') or 0),0); done=max(int(row.get('done_qty') or 0),0)
            row['progress_percent']=round(min(done/plan*100,100),1) if plan else 0.0
            if int(row.get('open_session_count') or 0)>0: row['health']='RUNNING'
            elif str(row.get('operation_status') or '').upper()=='COMPLETED': row['health']='COMPLETED'
            elif str(row.get('operation_status') or '').upper()=='PAUSED': row['health']='PAUSED'
            elif done>0: row['health']='IN_PROGRESS'
            else: row['health']='NOT_STARTED'
        return rows

    def active_workers_by_operation(self):
        """Who is on each Operation right now, from OPEN sessions -- one query
        for the whole board (no per-row lookup). Same reportable filter as the
        active_sessions board below. See _group_active_workers."""
        rows=fetch_all(f"""SELECT ws.id session_id,ws.operation_id session_operation_id,
          CASE WHEN {type_is_sql(SETUP_TYPE,'so')} AND so.parent_operation_id IS NOT NULL
               THEN so.parent_operation_id ELSE ws.operation_id END operation_id,
          {type_is_sql(SETUP_TYPE,'so')} is_setup,
          ws.employee_id,e.employee_no,e.name employee_name,ws.started_at,st.code station_code
        FROM work_sessions ws JOIN operations so ON so.id=ws.operation_id
        LEFT JOIN employees e ON e.id=ws.employee_id LEFT JOIN stations st ON st.id=ws.station_id
        WHERE ws.status='OPEN' AND {reportable_session_sql('ws')}
        ORDER BY ws.started_at,ws.id""")
        return _group_active_workers(rows)

    def today_activity_by_operation(self,now:datetime|None=None):
        """"Hôm nay" block of every Overview row -- ONE grouped query for the
        whole board, never per row.

        Window = the factory's local CALENDAR day (settings.timezone_name,
        Asia/Ho_Chi_Minh), 00:00 -> 24:00 -- not the shift window -- through
        the same _calendar_day_context() Dashboard theo ngày uses, so a
        session closed (by hand or by the shift auto-close job) at 16:30 is
        still counted until 23:59:59 and drops out by itself at midnight.
        Membership, quantities and worked time mirror daily_progress(
        calendar_day=True) exactly: a session belongs to the day when it
        overlaps it, quantities count when report_at falls inside it, and
        work_seconds counts only configured WORK windows. productivity_percent
        is the report/Operation Detail "So định mức" score -- AVG over CLOSED
        sessions of định mức × (Đạt + Lỗi) ÷ thời gian thực tế × 100
        (_SESSION_COMPLETION_PERCENT_SQL).

        Mini-dashboard fields (2026-09-26, part 3) -- see _attach_today_pace:
        first_started_at (clamped to 00:00 local) / last_ended_at,
        employee_ids (exact distinct set, so the PO strip can union them
        client-side), actual_work_seconds (= work_seconds, break-aware),
        expected_seconds = định mức × (Đạt + Lỗi) reported today -- Sửa được
        is a subset of Lỗi and never added again -- and the weighted
        comparison basis scored_work_seconds / scored_expected_seconds over
        the same CLOSED sessions _SESSION_COMPLETION_PERCENT_SQL scores (plus
        work_seconds > 0), i.e. SUM(dự kiến) ÷ SUM(thực tế) like
        employee_performance()'s efficiency_percent, not an AVG of sessions.

        worker_list is the separate closed-today history (not OPEN): one entry
        per employee with no OPEN session on this Operation, most recent
        first. OPEN stays authoritative in active_worker_list; _attach_today
        removes anyone present there. Nothing here touches auto-close."""
        now=coerce_utc(now) if now is not None else utc_now()
        ctx=self._calendar_day_context(business_date(now))
        day_start,day_end=ctx['day_start'],ctx['day_end']
        parts=[];work_params=[]
        for iv in ctx['intervals']:
            if iv.get('interval_type')!='WORK':continue
            parts.append("GREATEST(EXTRACT(EPOCH FROM (LEAST(COALESCE(ws.ended_at,%s),%s)-GREATEST(ws.started_at,%s))),0)")
            work_params.extend([now,iv['end_at'],iv['start_at']])
        work_sql=' + '.join(parts) if parts else '0'
        rows=fetch_all(f"""WITH day_sessions AS (
          SELECT ws.id,ws.operation_id,ws.employee_id,ws.status,ws.started_at,ws.ended_at,
            ws.closed_by_system,ws.quantity_confirmed,
            COALESCE(ws.ended_at,ws.updated_at) report_at,
            COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,COALESCE(ws.rework_qty,0) rework_qty,
            ({work_sql}) work_seconds,
            GREATEST(ws.started_at,%s) day_started_at,
            GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,%s)-ws.started_at)),0) actual_seconds,
            COALESCE(o.standard_seconds_per_unit,0)*(COALESCE(ws.good_qty,0)+COALESCE(ws.defect_qty,0)) expected_seconds,
            COALESCE(o.standard_seconds_per_unit,0) standard_seconds_per_unit
          FROM work_sessions ws JOIN operations o ON o.id=ws.operation_id
          WHERE ws.started_at < %s AND COALESCE(ws.ended_at,%s) > %s AND {reportable_session_sql('ws')}
        ), scored AS (
          SELECT *,{ReportRepository._SESSION_COMPLETION_PERCENT_SQL} completion_percent,
            (report_at >= %s AND report_at < %s) reported_today FROM day_sessions
        ), weighted AS (
          SELECT *,(completion_percent IS NOT NULL AND reported_today AND work_seconds>0) in_weighted FROM scored
        ), closed_workers AS (
          SELECT pe.operation_id,
            jsonb_agg(jsonb_build_object('employee_id',pe.employee_id,'employee_no',COALESCE(e.employee_no,''),
              'name',COALESCE(e.name,''),'session_count',pe.session_count,'last_ended_at',pe.last_ended_at,
              'auto_closed',pe.auto_closed) ORDER BY pe.last_ended_at DESC NULLS LAST,e.name) worker_list
          FROM (SELECT operation_id,employee_id,COUNT(*) session_count,MAX(ended_at) last_ended_at,
                  BOOL_OR(closed_by_system) FILTER (WHERE ended_at IS NOT NULL) auto_closed
                FROM day_sessions WHERE employee_id IS NOT NULL GROUP BY operation_id,employee_id
                HAVING COUNT(*) FILTER (WHERE status='OPEN')=0) pe
          LEFT JOIN employees e ON e.id=pe.employee_id
          GROUP BY pe.operation_id
        )
        SELECT s.operation_id,
          COUNT(DISTINCT s.employee_id) employee_count,COUNT(*) session_count,
          COUNT(*) FILTER (WHERE s.status='OPEN') open_session_count,
          COALESCE(SUM(s.good_qty) FILTER (WHERE s.reported_today),0)::bigint good_qty,
          COALESCE(SUM(s.defect_qty) FILTER (WHERE s.reported_today),0)::bigint defect_qty,
          COALESCE(SUM(s.rework_qty) FILTER (WHERE s.reported_today),0)::bigint rework_qty,
          COUNT(*) FILTER (WHERE s.status='CLOSED' AND s.quantity_confirmed AND s.reported_today) recorded_session_count,
          COALESCE(SUM(s.work_seconds),0)::bigint work_seconds,
          ROUND(AVG(s.completion_percent)::numeric,1) productivity_percent,
          COUNT(s.completion_percent) scored_session_count,
          MAX(s.standard_seconds_per_unit) standard_seconds_per_unit,
          MAX(s.ended_at) last_ended_at,
          MIN(s.day_started_at) first_started_at,
          COALESCE(SUM(s.expected_seconds) FILTER (WHERE s.reported_today),0) expected_seconds,
          COALESCE(SUM(s.work_seconds) FILTER (WHERE s.in_weighted),0) scored_work_seconds,
          COALESCE(SUM(s.expected_seconds) FILTER (WHERE s.in_weighted),0) scored_expected_seconds,
          COUNT(*) FILTER (WHERE s.in_weighted) weighted_session_count,
          array_agg(DISTINCT s.employee_id) FILTER (WHERE s.employee_id IS NOT NULL) employee_ids,
          cw.worker_list
        FROM weighted s LEFT JOIN closed_workers cw ON cw.operation_id=s.operation_id
        GROUP BY s.operation_id,cw.worker_list""",
          [*work_params,day_start,now,day_end,now,day_start,day_start,day_end])
        out={}
        for row in rows:
            item=dict(row)
            item['date']=ctx['shift_date'].isoformat()
            pct=item.get('productivity_percent')
            item['productivity_percent']=float(pct) if pct is not None else None
            item['worker_list']=_json_list(item.get('worker_list'))
            _attach_today_pace(item)
            out[int(item.pop('operation_id'))]=item
        return out

    def overview(self,limit:int=1000):
        return {'summary':self.summary(),'production_orders':self.po_progress(min(limit,500)),
          'operations':self.operation_overview(limit),'active_sessions':self.active_sessions(200)}

    def active_sessions(self,limit:int=100):
        # Live "who is working right now" board -- an excluded-but-OPEN
        # session (spec: "not real work") must not populate it as if real
        # production were happening.
        rows=fetch_all(f"""SELECT ws.id,ws.started_at,ws.station_id,ws.device_uuid,
          e.employee_no,e.name employee_name,o.code operation_code,o.name operation_name,o.standard_seconds_per_unit,
          o.done_qty live_good_qty,COALESCE(po.planned_quantity,0) plan_qty,(COALESCE(po.planned_quantity,0)*o.standard_seconds_per_unit) planned_seconds,po.code po_code
        FROM work_sessions ws
        JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id
        WHERE ws.status='OPEN' AND {reportable_session_sql('ws')} ORDER BY ws.started_at LIMIT %s""",(min(max(limit,1),500),))
        cfg=get_working_calendar(); now=utc_now()
        for row in rows:
            elapsed=all_shift_working_seconds_between(row['started_at'],now)
            row['elapsed_seconds']=elapsed
            cycle=float(row.get('standard_seconds_per_unit') or 0)
            row['expected_qty']=int(elapsed//cycle) if cycle>0 else 0
        return rows
    def control_tower(self,limit:int=100):
        summary=dict(self.summary() or {})
        sessions=self.active_sessions(limit)
        cfg=get_working_calendar()
        now=utc_now()
        today=business_date(timezone_name=settings.timezone_name)

        # today_good_qty/today_defect_qty/sessions_started_today/
        # sessions_completed_today are direct KPI sums over work_sessions
        # (not routed through operations.done_qty) -- must honor exclusion.
        reportable=reportable_session_sql('')
        performance=dict(fetch_one(f"""WITH active_po AS (
          SELECT po.id,COALESCE(po.planned_quantity,0) planned_quantity,COUNT(o.id) operation_count,
            COALESCE(SUM(o.done_qty),0) done_qty,COALESCE(SUM(o.defect_qty),0) defect_qty
          FROM production_orders po LEFT JOIN operations o ON o.production_order_id=po.id
            AND {PRODUCTION_ONLY_O}
          WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED') GROUP BY po.id
        ), completed_due AS (
          SELECT COUNT(*) FILTER (WHERE (updated_at AT TIME ZONE %s)::date<=due_date) on_time_count,COUNT(*) total_count
          FROM production_orders
          WHERE status='COMPLETED' AND due_date IS NOT NULL AND updated_at>=%s::date-INTERVAL '30 days'
        ) SELECT
          (SELECT COALESCE(SUM(good_qty),0) FROM work_sessions WHERE (COALESCE(ended_at,updated_at) AT TIME ZONE %s)::date=%s AND {reportable}) today_good_qty,
          (SELECT COALESCE(SUM(defect_qty),0) FROM work_sessions WHERE (COALESCE(ended_at,updated_at) AT TIME ZONE %s)::date=%s AND {reportable}) today_defect_qty,
          (SELECT COUNT(*) FROM work_sessions WHERE (started_at AT TIME ZONE %s)::date=%s AND {reportable}) sessions_started_today,
          (SELECT COUNT(*) FROM work_sessions WHERE status<>'OPEN' AND (ended_at AT TIME ZONE %s)::date=%s AND {reportable}) sessions_completed_today,
          COALESCE((SELECT SUM(planned_quantity*operation_count) FROM active_po),0) active_plan_qty,
          COALESCE((SELECT SUM(done_qty) FROM active_po),0) active_done_qty,
          COALESCE((SELECT SUM(defect_qty) FROM active_po),0) active_defect_qty,
          COALESCE((SELECT ROUND(on_time_count::numeric/NULLIF(total_count,0)*100,1) FROM completed_due),0) on_time_rate_percent""",
          (settings.timezone_name,today,settings.timezone_name,today,settings.timezone_name,today,settings.timezone_name,today,settings.timezone_name,today)) or {})
        today_total=int(performance.get('today_good_qty') or 0)+int(performance.get('today_defect_qty') or 0)
        performance['today_yield_percent']=round(int(performance.get('today_good_qty') or 0)/today_total*100,1) if today_total else 100.0
        active_plan=float(performance.get('active_plan_qty') or 0)
        performance['active_progress_percent']=round(float(performance.get('active_done_qty') or 0)/active_plan*100,1) if active_plan else 0.0

        daily_output=fetch_all(f"""SELECT d::date work_date,COALESCE(SUM(ws.good_qty),0) good_qty,COALESCE(SUM(ws.defect_qty),0) defect_qty,COALESCE(SUM(ws.rework_qty),0) rework_qty,
          COUNT(ws.id) session_count
        FROM generate_series(%s::date-6,%s::date,INTERVAL '1 day') d
        LEFT JOIN work_sessions ws ON (COALESCE(ws.ended_at,ws.updated_at) AT TIME ZONE %s)::date=d::date AND {reportable}
        GROUP BY d ORDER BY d""",(today,today,settings.timezone_name))

        # Support Operations (SETUP, SỬA HÀNG) carry no target and can never
        # reach COMPLETED -- a SETUP session closes at good_qty=0 by
        # construction -- so counting one here leaves a denominator that never
        # fills: a finished PO reads as 75% and gets flagged CRITICAL "Quá
        # hạn" forever. Same failure that collapsed po_progress() to zero
        # (fixed 2026-09-09), found on four more surfaces by the architecture
        # audit. Their TIME is still real work and stays in the day view.
        po_health=fetch_all(f"""WITH op_rollup AS (
          SELECT o.production_order_id,COUNT(*) operation_count,
            COUNT(*) FILTER (WHERE o.status='COMPLETED') completed_operation_count,
            COALESCE(SUM(o.done_qty),0) done_qty,COALESCE(SUM(o.defect_qty),0) defect_qty,COALESCE(SUM(o.rework_qty),0) rework_qty,
            COUNT(*) FILTER (WHERE COALESCE(o.standard_seconds_per_unit,0)<=0) unconfigured_cycle_count,
            COUNT(*) FILTER (WHERE o.predecessor_operation_id IS NOT NULL AND COALESCE(pred.status,'')<>'COMPLETED') blocked_operation_count
          FROM operations o LEFT JOIN operations pred ON pred.id=o.predecessor_operation_id
          WHERE {PRODUCTION_ONLY_O}
          GROUP BY o.production_order_id
        ), active_rollup AS (
          SELECT o.production_order_id,COUNT(ws.id) active_sessions,
            STRING_AGG(DISTINCT e.name,', ' ORDER BY e.name) workers
          FROM work_sessions ws JOIN operations o ON o.id=ws.operation_id JOIN employees e ON e.id=ws.employee_id
          WHERE ws.status='OPEN' AND {reportable_session_sql('ws')} GROUP BY o.production_order_id
        ) SELECT po.id,po.code,po.product,po.status,po.priority,po.due_date,po.planned_start_at,po.planned_end_at,
          po.planned_quantity,COALESCE(r.operation_count,0) operation_count,
          COALESCE(r.completed_operation_count,0) completed_operation_count,COALESCE(r.done_qty,0) done_qty,
          COALESCE(r.defect_qty,0) defect_qty,COALESCE(r.unconfigured_cycle_count,0) unconfigured_cycle_count,
          COALESCE(r.blocked_operation_count,0) blocked_operation_count,COALESCE(a.active_sessions,0) active_sessions,
          COALESCE(a.workers,'') workers
        FROM production_orders po LEFT JOIN op_rollup r ON r.production_order_id=po.id
        LEFT JOIN active_rollup a ON a.production_order_id=po.id
        WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED')
        ORDER BY CASE po.priority WHEN 'URGENT' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'NORMAL' THEN 3 ELSE 4 END,
          po.due_date NULLS LAST,po.updated_at DESC LIMIT %s""",(min(max(limit,1),500),))
        for row in po_health:
            operation_count=int(row.get('operation_count') or 0)
            target=int(row.get('planned_quantity') or 0)*operation_count
            done=int(row.get('done_qty') or 0)
            defect=int(row.get('defect_qty') or 0)
            row['progress_percent']=round(done/target*100,1) if target else 0.0
            row['yield_percent']=round(done/(done+defect)*100,1) if done+defect else 100.0
            health='ON_TRACK'; label='Đúng kế hoạch'; reason='Chưa phát hiện rủi ro nổi bật'
            due=row.get('due_date')
            planned_end=row.get('planned_end_at')
            if due and due<today and row['progress_percent']<100:
                health='CRITICAL'; label='Quá hạn'; reason=f"Quá hạn {(today-due).days} ngày"
            elif planned_end and planned_end<now and row['progress_percent']<100:
                health='CRITICAL'; label='Trễ kế hoạch'; reason='Đã qua thời điểm kết thúc dự kiến'
            elif str(row.get('status'))=='PAUSED':
                health='WARNING'; label='Tạm dừng'; reason='PO đang tạm dừng'
            elif str(row.get('status')) in ('RELEASED','IN_PROGRESS','PAUSED') and int(row.get('active_sessions') or 0)==0:
                health='WARNING'; label='Không có người làm'; reason='PO đang chạy nhưng không có phiên làm việc mở'
            elif due and 0 <= (due-today).days <= 1 and row['progress_percent']<80:
                health='WARNING'; label='Nguy cơ trễ'; reason='Sắp đến hạn nhưng tiến độ dưới 80%'
            elif int(row.get('unconfigured_cycle_count') or 0)>0:
                health='CONFIG'; label='Thiếu định mức'; reason=f"{row['unconfigured_cycle_count']} Operation chưa có thời gian chuẩn"
            elif str(row.get('status')) in ('DRAFT','PLANNED'):
                health='PLANNING'; label='Đang chuẩn bị'; reason='PO chưa phát hành sản xuất'
            row['health']=health; row['health_label']=label; row['health_reason']=reason

        po_tree=fetch_all(f"""SELECT po.id po_id,po.code po_code,po.product,po.status po_status,po.priority,po.due_date,
          p.id part_id,p.code part_code,p.name part_name,p.sort_order part_sort,
          o.id operation_id,o.code operation_code,o.name operation_name,o.status operation_status,
          COALESCE(po.planned_quantity,0) plan_qty,o.done_qty,o.defect_qty,o.sort_order operation_sort,o.standard_seconds_per_unit,
          (COALESCE(po.planned_quantity,0)*o.standard_seconds_per_unit) planned_seconds,
          COUNT(ws.id) FILTER (WHERE ws.status='OPEN') active_session_count,
          STRING_AGG(DISTINCT e.name, ', ') FILTER (WHERE ws.status='OPEN') active_employees,
          MIN(ws.started_at) FILTER (WHERE ws.status='OPEN') active_since
        FROM production_orders po
        LEFT JOIN parts p ON p.production_order_id=po.id
        LEFT JOIN operations o ON o.part_id=p.id
        LEFT JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')}
        LEFT JOIN employees e ON e.id=ws.employee_id
        WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED')
        GROUP BY po.id,p.id,o.id
        ORDER BY po.due_date NULLS LAST,po.updated_at DESC,p.sort_order,p.id,o.sort_order,o.id""")
        for row in po_tree:
            if row.get('active_since'):
                row['active_elapsed_seconds']=working_seconds_between(row['active_since'],now,cfg)

        # Live risk alerts derived from OPEN sessions (kiosk offline while
        # running, session running unusually long): an excluded session
        # isn't real production, so it must not raise an operational alert
        # either.
        alerts=fetch_all(f"""WITH active AS (
          SELECT ws.id session_id,ws.started_at,ws.device_uuid,e.name employee_name,
            po.id po_id,po.code po_code,p.id part_id,p.code part_code,o.id operation_id,o.code operation_code,o.name operation_name,
            EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP-ws.started_at))::bigint elapsed_seconds,
            ks.last_heartbeat_at
          FROM work_sessions ws
          JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
          JOIN parts p ON p.id=o.part_id JOIN production_orders po ON po.id=o.production_order_id
          LEFT JOIN kiosk_status ks ON ks.device_uuid=ws.device_uuid WHERE ws.status='OPEN' AND {reportable_session_sql('ws')}
        ) SELECT * FROM (
          SELECT 'CRITICAL' severity,'KIOSK_OFFLINE' alert_type,po_id,part_id,operation_id,session_id,
            po_code||' · '||operation_code title,'Kiosk mất heartbeat khi phiên làm việc đang chạy: '||employee_name message,started_at occurred_at
          FROM active WHERE last_heartbeat_at IS NULL OR last_heartbeat_at<CURRENT_TIMESTAMP-INTERVAL '2 minutes'
          UNION ALL
          SELECT CASE WHEN po.due_date<CURRENT_DATE THEN 'CRITICAL' ELSE 'WARNING' END,'PO_RISK',po.id,NULL,NULL,NULL,
            po.code||' · '||po.product,
            CASE WHEN po.due_date<CURRENT_DATE THEN 'PO đã quá hạn' ELSE 'PO sắp đến hạn nhưng tiến độ dưới 80%' END,po.updated_at
          FROM production_orders po LEFT JOIN operations o ON o.production_order_id=po.id
          WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED') AND po.due_date IS NOT NULL GROUP BY po.id
          HAVING po.due_date<CURRENT_DATE OR (po.due_date<=CURRENT_DATE+1 AND COALESCE(SUM(o.done_qty),0)<COALESCE(NULLIF(COALESCE(po.planned_quantity,0)*COUNT(DISTINCT o.id),0),1)*0.8)
          UNION ALL
          SELECT CASE WHEN SUM(o.defect_qty)::numeric/NULLIF(SUM(o.done_qty+o.defect_qty),0)>=0.1 THEN 'CRITICAL' ELSE 'WARNING' END,
            'HIGH_DEFECT',po.id,NULL,NULL,NULL,po.code||' · '||po.product,
            'Tỷ lệ lỗi hiện tại '||ROUND(SUM(o.defect_qty)::numeric/NULLIF(SUM(o.done_qty+o.defect_qty),0)*100,1)||'%',MAX(o.updated_at)
          FROM production_orders po JOIN operations o ON o.production_order_id=po.id
          GROUP BY po.id HAVING SUM(o.done_qty+o.defect_qty)>0 AND SUM(o.defect_qty)::numeric/NULLIF(SUM(o.done_qty+o.defect_qty),0)>=0.05
        ) a ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 ELSE 2 END,occurred_at DESC LIMIT 100""")
        for session_row in sessions:
            elapsed=int(session_row.get('elapsed_seconds') or 0)
            if elapsed>=7200:
                alerts.append({'severity':'CRITICAL' if elapsed>=14400 else 'WARNING','alert_type':'SESSION_LONG',
                  'po_id':None,'part_id':None,'operation_id':None,'session_id':session_row['id'],
                  'title':f"{session_row.get('po_code','')} · {session_row.get('operation_code','')}",
                  'message':f"Phiên làm việc của {session_row.get('employee_name','')} đã làm thực tế {round(elapsed/3600,1)} giờ (đã trừ giờ nghỉ)",
                  'occurred_at':session_row.get('started_at')})
        for row in po_health:
            if row['health'] in ('CRITICAL','WARNING') and not any(a.get('po_id')==row['id'] and a.get('alert_type')=='PO_RISK' for a in alerts):
                alerts.append({'severity':'CRITICAL' if row['health']=='CRITICAL' else 'WARNING','alert_type':'PO_HEALTH',
                  'po_id':row['id'],'part_id':None,'operation_id':None,'session_id':None,
                  'title':f"{row['code']} · {row['product']}",'message':row['health_reason'],'occurred_at':row.get('planned_end_at') or row.get('due_date')})

        flow_bottlenecks=fetch_all("""SELECT po.id po_id,po.code po_code,p.code part_code,o.id operation_id,o.code operation_code,o.name operation_name,
          src.code source_operation_code,src.done_qty source_done_qty,src.repaired_qty source_repaired_qty,o.input_source_kind,
          GREATEST(CASE WHEN o.input_source_kind='REWORK' THEN src.repaired_qty ELSE src.done_qty END-
            COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=src.id AND c.source_qty_kind=o.input_source_kind),0),0) waiting_qty,
          po.planned_quantity
        FROM operations o JOIN operations src ON src.id=o.input_source_operation_id
        JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED')
          AND o.input_flow_enabled=true AND o.status<>'COMPLETED'
          AND GREATEST(CASE WHEN o.input_source_kind='REWORK' THEN src.repaired_qty ELSE src.done_qty END-
            COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=src.id AND c.source_qty_kind=o.input_source_kind),0),0)>=GREATEST(1,CASE WHEN o.input_source_kind='REWORK' THEN 1 ELSE CEIL(COALESCE(po.planned_quantity,0)*0.1) END)
        ORDER BY waiting_qty DESC LIMIT 6""")
        bottlenecks=[]
        for row in flow_bottlenecks:
            bottlenecks.append({'type':'WIP_QUEUE','severity':'WARNING','po_id':row['po_id'],'po_code':row['po_code'],
              'operation_id':row['operation_id'],'operation_code':row['operation_code'],'operation_name':row['operation_name'],
              'part_code':row['part_code'],'value':int(row.get('waiting_qty') or 0),'label':'SP đang chờ',
              'message':f"{row.get('source_operation_code','OP nguồn')} đã cấp dư {int(row.get('waiting_qty') or 0)} SP"})
        for row in sessions:
            elapsed=int(row.get('elapsed_seconds') or 0); planned=int(row.get('planned_seconds') or 0)
            ratio=(elapsed/planned*100) if planned else 0
            if ratio>=85 or elapsed>=7200:
                bottlenecks.append({'type':'ACTIVE_TIME','severity':'CRITICAL' if ratio>=110 or elapsed>=14400 else 'WARNING',
                  'po_id':None,'po_code':row.get('po_code'),'operation_id':None,'operation_code':row.get('operation_code'),
                  'operation_name':row.get('operation_name'),'part_code':'','value':round(ratio,1) if planned else elapsed,
                  'label':'% thời gian' if planned else 'giây','message':f"{row.get('employee_name','')} đang làm lâu hơn nhịp dự kiến"})
        bottlenecks=sorted(bottlenecks,key=lambda x:(0 if x['severity']=='CRITICAL' else 1,-float(x.get('value') or 0)))[:8]

        kiosk_rows=fetch_all("""SELECT ki.device_uuid,COALESCE(NULLIF(ki.device_name,''),ki.device_uuid) device_name,
          st.code station_code,COALESCE(ks.ui_state,'NEVER_SEEN') ui_state,
          COALESCE(ks.health_state,'UNKNOWN') health_state,COALESCE(ks.queue_size,0) queue_size,
          COALESCE(ks.last_error,'') last_error,ks.last_heartbeat_at,
          CASE WHEN ks.last_heartbeat_at IS NULL THEN NULL
               ELSE EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP-ks.last_heartbeat_at))::bigint END heartbeat_age_seconds,
          COALESCE(ks.last_heartbeat_at>=CURRENT_TIMESTAMP-INTERVAL '2 minutes',FALSE) online
        FROM kiosk_identities ki
        LEFT JOIN kiosk_status ks ON ks.device_uuid=ki.device_uuid
        LEFT JOIN stations st ON st.id=COALESCE(ks.station_id,ki.station_id)
        WHERE UPPER(COALESCE(ki.status,'')) IN ('ACTIVE','APPROVED')
        ORDER BY online DESC,ks.last_heartbeat_at DESC NULLS LAST,ki.device_uuid LIMIT 30""")
        kiosk_health={'total':len(kiosk_rows),'online':0,'offline':0,'warning':0,'queued':0,'items':kiosk_rows}
        for row in kiosk_rows:
            if row.get('online'): kiosk_health['online']+=1
            else: kiosk_health['offline']+=1
            if int(row.get('queue_size') or 0)>0: kiosk_health['queued']+=1
            if row.get('online') and (int(row.get('queue_size') or 0)>0 or bool(row.get('last_error')) or str(row.get('health_state') or '').upper() not in ('OK','HEALTHY','READY','')):
                kiosk_health['warning']+=1
        performance['online_rate_percent']=round(kiosk_health['online']/kiosk_health['total']*100,1) if kiosk_health['total'] else 0.0

        summary['risk_alerts']=len(alerts)
        po_status_counts=fetch_all("SELECT status,COUNT(*) count FROM production_orders GROUP BY status ORDER BY status")
        recent=self.recent_activity(12)
        upcoming=fetch_all("""SELECT id,code,product,status,planned_quantity,planned_start_at,planned_end_at,due_date,priority
          FROM production_orders WHERE status IN ('DRAFT','PLANNED','RELEASED')
          ORDER BY COALESCE(planned_start_at,due_date::timestamp,updated_at),id LIMIT 8""")
        return {'summary':summary,'performance':performance,'daily_output':daily_output,'po_health':po_health,
          'sessions':sessions,'po_tree':po_tree,'alerts':alerts,'bottlenecks':bottlenecks,'kiosk_health':kiosk_health,
          'working_calendar':cfg,'po_status_counts':po_status_counts,'recent_activity':recent,'upcoming_pos':upcoming,
          'generated_at':fetch_one('SELECT CURRENT_TIMESTAMP generated_at')['generated_at']}

    def production_schedule(self,limit:int=200):
        rows=fetch_all(f"""SELECT po.id po_id,po.code po_code,po.product,po.status po_status,po.planned_start_at po_start,po.planned_end_at po_end,po.planned_quantity,
          p.id part_id,p.code part_code,p.name part_name,p.sort_order part_sort,
          o.id operation_id,o.code operation_code,o.name operation_name,o.status operation_status,o.sort_order operation_sort,
          o.predecessor_operation_id,o.dependency_type,o.lag_minutes,o.standard_seconds_per_unit,o.done_qty,o.defect_qty,o.rework_qty,
          o.planned_start_at,o.planned_end_at,o.input_flow_enabled,o.input_source_operation_id,o.input_source_kind,o.defects_consume_input,
          src.code input_source_code,src.name input_source_name,
          CASE WHEN o.input_source_kind='REWORK' THEN src.repaired_qty ELSE src.done_qty END input_source_done_qty,
          GREATEST(COALESCE(CASE WHEN o.input_source_kind='REWORK' THEN src.repaired_qty ELSE src.done_qty END,0)-
            COALESCE((SELECT SUM(c.good_qty_consumed+c.defect_qty_consumed) FROM operation_input_consumptions c WHERE c.source_operation_id=src.id AND c.source_qty_kind=o.input_source_kind),0),0) input_available_qty,
          MIN(ws.started_at) actual_start_at,MAX(ws.ended_at) actual_end_at,COUNT(ws.id) FILTER (WHERE ws.status='OPEN') active_sessions
        FROM production_orders po JOIN parts p ON p.production_order_id=po.id
          JOIN operations o ON o.part_id=p.id AND {PRODUCTION_ONLY_O}
        LEFT JOIN operations src ON src.id=o.input_source_operation_id
        LEFT JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')}
        WHERE po.status IN ('RELEASED','IN_PROGRESS','PAUSED')
        GROUP BY po.id,p.id,o.id,src.id ORDER BY po.planned_start_at NULLS LAST,po.id,p.sort_order,p.id,o.sort_order,o.id LIMIT %s""",(min(max(limit,1),1000),))
        by_id={r['operation_id']:r for r in rows}
        for r in rows:
            pred=by_id.get(r.get('predecessor_operation_id'))
            r['predecessor_code']=pred.get('operation_code') if pred else None
            r['blocked']=bool(pred and pred.get('operation_status')!='COMPLETED')
            plan=max(int(r.get('planned_quantity') or 0),0)
            good=max(int(r.get('done_qty') or 0),0)
            defect=max(int(r.get('defect_qty') or 0),0)
            r['progress_percent']=round(min(good/plan*100,100),1) if plan else 0.0
            r['reported_qty']=good+defect
            r['input_consumed_qty']=good+(defect if r.get('defects_consume_input') else 0)
            if r.get('planned_start_at') is None and r.get('po_start'):
                # fallback timeline: sequence Operations in each Part using standard duration
                siblings=[x for x in rows if x['part_id']==r['part_id']]
                cursor=r['po_start']
                from datetime import timedelta
                for x in siblings:
                    seconds=float(x.get('standard_seconds_per_unit') or 0)*int(x.get('planned_quantity') or 0)
                    x['calculated_start_at']=cursor
                    x['calculated_end_at']=cursor+timedelta(seconds=seconds) if seconds>0 else cursor
                    cursor=x['calculated_end_at']+timedelta(minutes=int(x.get('lag_minutes') or 0))
            else:
                r['calculated_start_at']=r.get('planned_start_at')
                r['calculated_end_at']=r.get('planned_end_at')
        return rows


    def production_control(self,limit:int=2000,now:datetime|None=None):
        """Decision-oriented PO/Operation control board.

        Reuses the production-schedule dataset, then derives readiness, WIP,
        schedule gap and a deterministic priority score.  No schema change is
        required; the score is advisory and all component reasons are returned
        to the UI for transparency.
        """
        rows=self.production_schedule(min(max(limit,1),2000))
        now=now or utc_now()
        by_id={int(r['operation_id']):r for r in rows if r.get('operation_id') is not None}
        po_groups={}
        for r in rows:
            po_groups.setdefault(int(r['po_id']),[]).append(r)

        def aware(v):
            if v is None: return None
            if isinstance(v,(date,datetime)):
                return coerce_utc(v,date_time=datetime.max.time().replace(microsecond=0))
            return None

        for po_id,ops in po_groups.items():
            po_start=aware(ops[0].get('po_start'))
            po_end=aware(ops[0].get('po_end'))
            due=aware(ops[0].get('due_date'))
            # Expected PO completion at the current moment.  Prefer planned
            # start/end, otherwise due date only contributes urgency.
            expected_po=0.0
            if po_start and po_end and po_end>po_start:
                if now<=po_start: expected_po=0.0
                elif now>=po_end: expected_po=100.0
                else: expected_po=(now-po_start).total_seconds()/(po_end-po_start).total_seconds()*100.0
            po_actual=sum(float(x.get('progress_percent') or 0) for x in ops)/len(ops) if ops else 0.0
            for r in ops:
                plan=max(int(r.get('planned_quantity') or 0),0)
                good=max(int(r.get('done_qty') or 0),0)
                defect=max(int(r.get('defect_qty') or 0),0)
                rework=max(int(r.get('rework_qty') or 0),0)
                reported=good+defect
                active=int(r.get('active_sessions') or 0)
                pred=by_id.get(int(r['predecessor_operation_id'])) if r.get('predecessor_operation_id') else None

                # WIP ready for this operation.
                if r.get('input_flow_enabled') and r.get('input_source_operation_id'):
                    wip=max(int(r.get('input_available_qty') or 0),0)
                    wip_source='LEDGER'
                elif pred:
                    upstream=max(int(pred.get('done_qty') or 0),0)
                    # Already reported on this OP approximates consumed pieces.
                    wip=max(upstream-reported,0)
                    wip_source='PREDECESSOR'
                else:
                    wip=max(plan-reported,0) if plan else 0
                    wip_source='PO'

                remaining=max(plan-good,0) if plan else 0
                progress=float(r.get('progress_percent') or 0)
                gap=max(expected_po-progress,0.0)
                score=0.0; reasons=[]

                # Deadline urgency.
                days_to_due=None
                if due:
                    days_to_due=(due-now).total_seconds()/86400.0
                    if days_to_due<0:
                        score+=42; reasons.append('PO đã quá hạn')
                    elif days_to_due<=1:
                        score+=32; reasons.append('PO còn ≤ 1 ngày')
                    elif days_to_due<=3:
                        score+=22; reasons.append('PO còn ≤ 3 ngày')
                    elif days_to_due<=7:
                        score+=10; reasons.append('PO sắp đến hạn')

                # Progress lag against PO time plan.
                if gap>=35:
                    score+=30; reasons.append(f'Chậm {gap:.0f}% so với tiến độ thời gian')
                elif gap>=20:
                    score+=22; reasons.append(f'Chậm {gap:.0f}% so với tiến độ thời gian')
                elif gap>=10:
                    score+=12; reasons.append(f'Chậm {gap:.0f}% so với tiến độ thời gian')

                # Ready WIP without manpower is an actionable bottleneck.
                if wip>0 and active==0 and remaining>0:
                    ratio=(wip/plan*100) if plan else 0
                    score+=18 if ratio>=20 else 10
                    reasons.append(f'{wip} SP đang chờ nhưng chưa có người làm')
                elif wip>0 and active>0:
                    reasons.append(f'{wip} SP đầu vào sẵn sàng')

                # Rework inventory deserves attention, especially repair OPs.
                if str(r.get('input_source_kind') or 'GOOD').upper()=='REWORK' and wip>0:
                    score+=12; reasons.append(f'{wip} SP lỗi đang chờ sửa')
                elif rework>0:
                    score+=min(10,4+rework/5); reasons.append(f'Đang có {rework} SP lỗi sửa được')

                status=str(r.get('operation_status') or '').upper()
                completed=status=='COMPLETED' or (plan>0 and good>=plan)
                blocked=bool(r.get('blocked'))
                if completed:
                    control='DONE'; label='HOÀN THÀNH'; score=-1
                    action='Không cần điều phối'
                elif blocked and wip<=0:
                    control='WAITING'; label='CHỜ ĐẦU VÀO'; score=min(score,8)
                    reasons=['OP trước chưa đủ đầu vào']
                    action='Theo dõi OP nguồn trước khi điều người'
                elif wip<=0 and r.get('input_flow_enabled'):
                    control='WAITING'; label='CHỜ ĐẦU VÀO'; score=min(score,8)
                    reasons=['Chưa có sản phẩm đầu vào khả dụng']
                    action='Không tăng người; xử lý OP nguồn'
                elif score>=55:
                    control='CRITICAL'; label='LÀM NGAY'
                    action='Ưu tiên cấp người/máy cho Operation này'
                elif score>=28:
                    control='WARNING'; label='CẦN CHÚ Ý'
                    action='Theo dõi sát và cân nhắc tăng nguồn lực'
                else:
                    control='ON_TRACK'; label='ĐÚNG TIẾN ĐỘ'
                    action='Tiếp tục kế hoạch hiện tại'

                r['wip_qty']=wip
                r['wip_source']=wip_source
                r['remaining_qty']=remaining
                r['expected_po_percent']=round(expected_po,1)
                r['po_actual_percent']=round(po_actual,1)
                r['schedule_gap_percent']=round(gap,1)
                r['days_to_due']=round(days_to_due,1) if days_to_due is not None else None
                r['priority_score']=round(max(score,0),1)
                r['control_state']=control
                r['control_label']=label
                r['priority_reasons']=reasons[:4]
                r['recommended_action']=action

        # Canonical scheduling/readiness result. This deliberately overwrites the
        # legacy PO-percent heuristic above while keeping response compatibility.
        for ops in po_groups.values():
            local_by_id={int(x['operation_id']):x for x in ops}
            for r in ops:
                pred=local_by_id.get(int(r['predecessor_operation_id'])) if r.get('predecessor_operation_id') else None
                result=priority_for_operation(r,pred,now)
                r.update(result)
                status=str(r.get('operation_status') or '').upper()
                if status in {'COMPLETED','CANCELLED'}:
                    r['control_state']='DONE';r['control_label']='HOÀN THÀNH' if status=='COMPLETED' else 'ĐÃ HỦY';r['recommended_action']='Không điều phối'
                elif not r['actionable']:
                    r['control_state']='WAITING';r['control_label']='CHỜ ĐẦU VÀO';r['recommended_action']='Theo dõi dependency/WIP trước khi điều người'
                elif r['dispatch_priority_score']>=55:
                    r['control_state']='CRITICAL';r['control_label']='LÀM NGAY';r['recommended_action']='Ưu tiên cấp người/máy cho Operation này'
                elif r['dispatch_priority_score']>=28:
                    r['control_state']='WARNING';r['control_label']='CẦN CHÚ Ý';r['recommended_action']='Theo dõi sát và cân nhắc tăng nguồn lực'
                else:
                    r['control_state']='ON_TRACK';r['control_label']='ĐÚNG TIẾN ĐỘ';r['recommended_action']='Tiếp tục kế hoạch hiện tại'
                duration=max(((r.get('operation_target_end_at')-r.get('operation_target_start_at')).total_seconds() if r.get('operation_target_end_at') and r.get('operation_target_start_at') else 0),1)
                r['schedule_gap_percent']=round(min(r.get('schedule_lateness_seconds',0)/duration*100,999),1)
        flat=[r for ops in po_groups.values() for r in ops]
        flat.sort(key=priority_sort_key)

        pos=[]
        for po_id,ops in po_groups.items():
            actionable=[x for x in ops if x.get('control_state') not in ('DONE','WAITING')]
            top=max(actionable,key=lambda x:float(x.get('priority_score') or 0),default=None)
            states={x.get('control_state') for x in ops}
            po_state='CRITICAL' if 'CRITICAL' in states else 'WARNING' if 'WARNING' in states else 'ON_TRACK' if 'ON_TRACK' in states else 'WAITING'
            pos.append({
                'po_id':po_id,'po_code':ops[0].get('po_code'),'product':ops[0].get('product'),'po_status':ops[0].get('po_status'),
                'planned_quantity':ops[0].get('planned_quantity'),'due_date':ops[0].get('due_date'),
                'operation_count':len(ops),'completed_count':sum(1 for x in ops if x.get('control_state')=='DONE'),
                'progress_percent':round(sum(float(x.get('progress_percent') or 0) for x in ops)/len(ops),1) if ops else 0.0,
                'control_state':po_state,'top_operation_id':top.get('operation_id') if top else None,
                'top_operation_code':top.get('operation_code') if top else None,'top_operation_name':top.get('operation_name') if top else None,
                'top_priority_score':top.get('priority_score') if top else 0,'top_action':top.get('recommended_action') if top else 'Theo dõi kế hoạch',
                'total_wip_qty':sum(int(x.get('wip_qty') or 0) for x in ops),
            })
        pos.sort(key=lambda x:(0 if x['control_state']=='CRITICAL' else 1 if x['control_state']=='WARNING' else 2 if x['control_state']=='ON_TRACK' else 3,-float(x.get('top_priority_score') or 0)))
        summary={
            'po_count':len(pos),'operation_count':len(flat),
            'critical_ops':sum(1 for x in flat if x.get('control_state')=='CRITICAL'),
            'warning_ops':sum(1 for x in flat if x.get('control_state')=='WARNING'),
            'waiting_ops':sum(1 for x in flat if x.get('control_state')=='WAITING'),
            'active_sessions':sum(int(x.get('active_sessions') or 0) for x in flat),
        }
        return {'summary':summary,'production_orders':pos,'operations':flat,'generated_at':now}



    #: Mảnh WHERE thu hẹp một truy vấn theo Production Order.
    #:
    #: Phải nằm TRONG truy vấn, không phải lọc sau khi đã lấy về: cả ba truy vấn
    #: của "Dashboard theo ngày" đều cắt theo LIMIT, nên lọc ở trình duyệt sẽ lọc
    #: trên phần đã bị cắt và một PO ít hoạt động có thể ra rỗng dù thật sự có
    #: dữ liệu. Cùng một bài học với REQ-PO-005.
    @staticmethod
    def _po_scope(po_id):
        return (' AND po.id=%s', [int(po_id)]) if po_id else ('', [])

    #: Loại Operation mà daily_progress() liệt kê khi nơi gọi không nói gì.
    #:
    #: Mặc định là SẢN XUẤT: "Tiến độ theo Operation" là panel về các bước có
    #: chỉ tiêu sản lượng, nên OP phụ (SETUP/SỬA HÀNG -- ghi nhận CÔNG chứ không
    #: ghi nhận sản lượng) phải nằm ngoài, đúng như trước.
    def daily_progress(self,shift_date:str|None=None,limit:int=500,shift_id:int|None=None,
                       shift_code:str|None=None,calendar_day:bool=False,po_id:int|None=None,
                       operation_types:frozenset[str]|None=None):
        """`operation_types` MỞ RỘNG danh sách sang loại Operation khác sản xuất.

        None (mặc định) giữ nguyên hành vi cũ cho mọi nơi gọi sẵn có: chỉ OP
        SẢN XUẤT. Màn hình điều hành (kiosk_board) truyền STARTABLE_TYPES vì nó
        trả lời một câu hỏi KHÁC -- "ai đang làm gì trên PO này NGAY BÂY GIỜ" --
        chứ không phải "tiến độ so với chỉ tiêu".

        Vì sao cần (P0 2026-09-12): kiosk MỞ ĐƯỢC session trên cả SETUP
        (STARTABLE_TYPES = PRODUCTION + SETUP -- tem SETUP là cách DUY NHẤT ghi
        nhận việc chuẩn bị máy), nhưng màn hình lớn lọc cứng PRODUCTION. Một
        người quét tem SETUP thật, máy báo "Đã bắt đầu", DB có work_session
        OPEN thật -- và bảng task không hiện gì, còn open_session_count/
        active_worker_count đếm THIẾU đúng người đó. Đo được: DB 2 session OPEN,
        KPI báo 1. Đó là lỗi mà REQ-KIOSK-010 gọi tên: "task biến mất làm mất
        lòng tin vào số liệu".

        Sản lượng KHÔNG bị ảnh hưởng khi mở rộng: OP phụ không ghi nhận sản
        lượng (session SETUP kết thúc bằng 0/0, session SỬA HÀNG mang số 0 từ
        c57f20b), nên day_good_qty/day_defect_qty cộng thêm đúng 0.
        """
        ctx=self._calendar_day_context(shift_date) if calendar_day else resolve_shift_context(shift_date,shift_id,shift_code)
        shift_start,shift_end=ctx['range_start'],ctx['range_end']
        work_windows=[(x['start_at'],x['end_at']) for x in ctx['intervals'] if x.get('interval_type')=='WORK']
        duration_parts=[]; duration_params=[]
        for left,right in work_windows:
            duration_parts.append("GREATEST(EXTRACT(EPOCH FROM (LEAST(COALESCE(ds.ended_at,CURRENT_TIMESTAMP),%s)-GREATEST(ds.started_at,%s))),0)")
            duration_params.extend([right,left])
        duration_sql=' + '.join(duration_parts) if duration_parts else '0'
        # Four employee/day quantity windows (good, defect, rework, scrap)
        # plus the duration windows below.
        # 10 cặp (shift_start,shift_end): emp_rollup 4 tổng + emp_recorded_sessions,
        # rollup 4 tổng + recorded_session_count. Thứ tự tham số bám ĐÚNG thứ tự
        # xuất hiện trong SQL, nên hai bộ đếm mới phải nằm ngay sau 4 tổng của
        # chính CTE đó (và recorded_session_count đứng TRƯỚC duration_sql).
        po_clause,po_params=self._po_scope(po_id)
        # Hằng số của miền nghiệp vụ, không phải dữ liệu người dùng -- type_in_sql()
        # kiểm tên loại trước khi nhúng (xem domain/policy.py).
        type_clause=type_in_sql(operation_types,'o') if operation_types else PRODUCTION_ONLY_O
        params=[shift_end,shift_start]+[shift_start,shift_end]*10+[*duration_params,*po_params,min(max(limit,1),2000)]
        # shift_sessions feeds day_good_qty/day_defect_qty/day_rework_qty
        # (KPI) AND open_session_count/active_workers/day_state (health) --
        # filtering once here at the source covers both.
        rows=fetch_all(f"""WITH shift_sessions AS (
          SELECT ws.*,COALESCE(ws.ended_at,ws.updated_at) report_at
          FROM work_sessions ws
          WHERE ws.started_at < %s AND COALESCE(ws.ended_at,CURRENT_TIMESTAMP) > %s AND {reportable_session_sql('ws')}
        ), emp_rollup AS (
          -- Field report (2026-09-08): the "Trong ca" line only ever showed
          -- ONE combined Đạt/NG/Sửa total for the whole Operation, even when
          -- several people are on it at once -- no way to tell who did what.
          -- Pre-aggregated PER (operation, employee) here, same shift-window
          -- filter as rollup's own day_good/day_defect/day_rework below, so
          -- active_workers can carry each person's own numbers.
          SELECT ds.operation_id,ds.employee_id,
            COALESCE(SUM(ds.good_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) emp_good_qty,
            COALESCE(SUM(ds.defect_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) emp_defect_qty,
            COALESCE(SUM(ds.rework_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) emp_rework_qty,
            COALESCE(SUM(ds.scrap_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) emp_scrap_qty,
            -- Cùng lý do với output_recorded ở daily_sessions(): tổng 0 của
            -- một người chưa ai nhập gì KHÁC tổng 0 của người đã chốt số 0.
            -- Đếm riêng số session ĐÃ chốt trong đúng cửa sổ đang cộng.
            COUNT(ds.id) FILTER (WHERE ds.status='CLOSED' AND ds.quantity_confirmed
              AND ds.report_at >= %s AND ds.report_at < %s) emp_recorded_sessions
          FROM shift_sessions ds WHERE ds.employee_id IS NOT NULL GROUP BY ds.operation_id,ds.employee_id
        ), rollup AS (
          SELECT o.id operation_id,MIN(ds.started_at) first_started_at,MAX(ds.started_at) last_started_at,
            MAX(ds.report_at) last_report_at,COUNT(ds.id) session_count,
            COUNT(ds.id) FILTER (WHERE ds.status='OPEN') open_session_count,
            COALESCE(SUM(ds.good_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) day_good_qty,
            COALESCE(SUM(ds.defect_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) day_defect_qty,
            COALESCE(SUM(ds.rework_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) day_rework_qty,
            COALESCE(SUM(ds.scrap_qty) FILTER (WHERE ds.report_at >= %s AND ds.report_at < %s),0) day_scrap_qty,
            -- Số session ĐÃ chốt sản lượng trong cửa sổ đang cộng. Bằng 0 thì
            -- day_good_qty/day_defect_qty=0 là "chưa ai nhập", không phải
            -- "sản xuất được 0" -- UI phải hiện "—" chứ không phải "0".
            COUNT(ds.id) FILTER (WHERE ds.status='CLOSED' AND ds.quantity_confirmed
              AND ds.report_at >= %s AND ds.report_at < %s) recorded_session_count,
            COALESCE(SUM({duration_sql}),0)::bigint day_work_seconds,
            -- "Người làm" must reflect who is CURRENTLY running the Operation,
            -- not everyone who ever touched it in the window. status='OPEN' is
            -- the same source-of-truth predicate as open_session_count above.
            --
            -- DISTINCT trên cả object vẫn tương đương DISTINCT theo employee_id
            -- ở đây, nhưng LÝ DO đã đổi kể từ migration 0054. Trước 0054 là vì
            -- một người chỉ được một session OPEN trong toàn hệ thống. Nay họ
            -- được giữ nhiều session OPEN cùng lúc -- chỉ là không bao giờ hai
            -- session trên CÙNG một Operation
            -- (uq_open_session_per_employee_operation). CTE này GROUP BY
            -- operation_id, nên trong phạm vi một Operation mỗi người vẫn chỉ
            -- đóng góp đúng một dòng OPEN. Cùng một người xuất hiện ở NHIỀU
            -- Operation là đúng và phải giữ: đó chính là việc họ đang làm.
            jsonb_agg(DISTINCT jsonb_build_object('employee_id',ds.employee_id,'name',e.name))
              FILTER (WHERE ds.status='OPEN') active_workers,
            -- History only (who touched this Operation in the window, active
            -- or not) -- for an optional "Đã tham gia trước đó" detail; must
            -- never be the default rendered value.
            jsonb_agg(DISTINCT jsonb_build_object('employee_id',ds.employee_id,'name',e.name))
              FILTER (WHERE ds.employee_id IS NOT NULL) all_participants,
            -- Real bug found live (2026-09-08 field report): the FIRST cut of
            -- this per-person breakdown put Đạt/NG/Sửa on active_workers --
            -- looked like "0 0" garbage whenever the currently-open-session
            -- person hadn't reported anything yet THIS session, while someone
            -- ELSE who already closed out today's real numbers on this same
            -- Operation earlier isn't "active" any more and so never appeared
            -- by name anywhere. day_contributors is everyone with ANY session
            -- (open or closed) in today's shift window on this Operation --
            -- the actual source of day_good_qty/day_defect_qty/day_rework_qty
            -- above -- each with their own share via emp_rollup.
            jsonb_agg(DISTINCT jsonb_build_object('employee_id',ds.employee_id,'name',e.name,
              'good_qty',COALESCE(er.emp_good_qty,0),'defect_qty',COALESCE(er.emp_defect_qty,0),
              'rework_qty',COALESCE(er.emp_rework_qty,0),'scrap_qty',COALESCE(er.emp_scrap_qty,0),
              'recorded_sessions',COALESCE(er.emp_recorded_sessions,0)))
              FILTER (WHERE ds.employee_id IS NOT NULL) day_contributors,
            -- Production/Operation overview UI fix: NG (defect) quantity is
            -- normal production data, never a status condition by itself --
            -- day_state must never derive from day_defect_qty. The only
            -- real actionable exception this rollup can see directly is a
            -- session the shift auto-close job closed without a human ever
            -- confirming the final numbers (quantity_confirmed=FALSE,
            -- closed_by_system=TRUE -- the same two columns the Session
            -- Exceptions inbox already treats as AUTO_CLOSED_UNCONFIRMED /
            -- ACTION_REQUIRED, reused here rather than re-deriving a second
            -- exception rule).
            COUNT(ds.id) FILTER (WHERE ds.closed_by_system AND NOT ds.quantity_confirmed) unconfirmed_count
          FROM operations o LEFT JOIN shift_sessions ds ON ds.operation_id=o.id
          LEFT JOIN employees e ON e.id=ds.employee_id
          LEFT JOIN emp_rollup er ON er.operation_id=ds.operation_id AND er.employee_id=ds.employee_id
          GROUP BY o.id
        ) SELECT po.id po_id,po.code po_code,po.product,po.status po_status,
          p.id part_id,p.code part_code,p.name part_name,o.id operation_id,o.code operation_code,o.name operation_name,
          CASE WHEN strpos(upper(o.code),upper(p.code))>0 THEN o.code
               ELSE p.code||'-'||o.code END operation_display_key,
          {TYPE_VALUE_O} operation_type,
          o.status operation_status,o.done_qty total_good_qty,o.defect_qty total_defect_qty,COALESCE(o.rework_qty,0) total_rework_qty,COALESCE(o.scrap_qty,0) total_scrap_qty,po.planned_quantity,
          COALESCE(o.standard_seconds_per_unit,0) standard_seconds_per_unit,
          (COALESCE(po.planned_quantity,0)*COALESCE(o.standard_seconds_per_unit,0))::bigint planned_work_seconds,
          COALESCE(r.session_count,0) session_count,COALESCE(r.open_session_count,0) open_session_count,
          COALESCE(r.day_good_qty,0) day_good_qty,COALESCE(r.day_defect_qty,0) day_defect_qty,COALESCE(r.day_rework_qty,0) day_rework_qty,COALESCE(r.day_scrap_qty,0) day_scrap_qty,
          COALESCE(r.recorded_session_count,0) recorded_session_count,
          COALESCE(r.day_work_seconds,0) day_work_seconds,r.active_workers,r.all_participants,r.day_contributors,r.first_started_at,r.last_started_at,r.last_report_at,
          COALESCE(r.unconfirmed_count,0) unconfirmed_count,
          -- day_state describes OPERATIONAL/session state only (spec:
          -- "Status phai mo ta operational/session state only"). A real
          -- actionable exception (NEEDS_REVIEW) outranks even RUNNING so it
          -- is never silently hidden behind "someone happens to be working
          -- on it right now"; NG quantity plays no part in this at all.
          CASE WHEN COALESCE(r.unconfirmed_count,0)>0 THEN 'NEEDS_REVIEW'
            WHEN COALESCE(r.open_session_count,0)>0 THEN 'RUNNING'
            WHEN COALESCE(r.session_count,0)>0 THEN 'UPDATED' ELSE 'IDLE' END day_state
        FROM operations o JOIN parts p ON p.id=o.part_id JOIN production_orders po ON po.id=o.production_order_id
        LEFT JOIN rollup r ON r.operation_id=o.id
        WHERE COALESCE(r.session_count,0)>0 AND {type_clause}{po_clause}
        ORDER BY CASE WHEN COALESCE(r.unconfirmed_count,0)>0 THEN 0 WHEN COALESCE(r.open_session_count,0)>0 THEN 1 ELSE 2 END,
          r.last_report_at DESC NULLS LAST LIMIT %s""",params)
        for row in rows:
            row['active_workers']=_worker_list(row.get('active_workers'))
            row['all_participants']=_worker_list(row.get('all_participants'))
            row['day_contributors']=_worker_list(row.get('day_contributors'))
        return rows

    def daily_sessions(self,shift_date:str|None=None,limit:int=1000,shift_id:int|None=None,shift_code:str|None=None,calendar_day:bool=False,po_id:int|None=None):
        ctx=self._calendar_day_context(shift_date) if calendar_day else resolve_shift_context(shift_date,shift_id,shift_code)
        work_parts=[];work_params=[]
        for interval in ctx['intervals']:
            if interval.get('interval_type')!='WORK':continue
            work_parts.append("GREATEST(EXTRACT(EPOCH FROM (LEAST(COALESCE(ws.ended_at,CURRENT_TIMESTAMP),%s)-GREATEST(ws.started_at,%s))),0)")
            work_params.extend([interval['end_at'],interval['start_at']])
        work_sql=' + '.join(work_parts) if work_parts else '0'
        po_clause,po_params=self._po_scope(po_id)
        return fetch_all(f"""SELECT ws.id session_id,ws.status session_status,ws.started_at,ws.ended_at,
          COALESCE(ws.ended_at,CURRENT_TIMESTAMP) effective_end_at,
          GREATEST(EXTRACT(EPOCH FROM (LEAST(COALESCE(ws.ended_at,CURRENT_TIMESTAMP),%s)-GREATEST(ws.started_at,%s))),0)::bigint duration_seconds,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint total_duration_seconds,
          ({work_sql})::bigint work_duration_seconds,
          COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,COALESCE(ws.rework_qty,0) rework_qty,COALESCE(ws.scrap_qty,0) scrap_qty,
          ws.quantity_confirmed,ws.closed_by_system,
          -- output_recorded (2026-09-11, field BỔ SUNG): phân biệt "CHƯA nhập
          -- sản lượng" với "đã chốt bằng 0". good_qty/defect_qty là NOT NULL
          -- DEFAULT 0 (migration 0003) nên bản thân con số không nói được điều
          -- đó, và migration 0042 đã cố ý KHÔNG đổi chúng sang nullable.
          --
          -- Nguồn sự thật có sẵn, không cần cột mới:
          --   * CLOSED + quantity_confirmed  -> người thật đã đi qua bước nhập
          --     số lượng (luồng kiosk bắt nhập trước khi kết thúc), kể cả khi
          --     nhập đúng số 0. auto_close_for_shift_end() là chỗ DUY NHẤT đặt
          --     quantity_confirmed=FALSE, nên ca bị máy tự đóng không bị tính
          --     nhầm là đã xác nhận.
          --   * OPEN thì mặc định là CHƯA nhập -- kiosk chỉ hỏi số lượng lúc
          --     quét kết thúc. Trừ khi đã có số dương trên session (admin sửa
          --     giữa chừng), lúc đó số thật phải được hiện chứ không nuốt đi.
          -- quantity_confirmed một mình KHÔNG đủ: nó mặc định TRUE nên một
          -- session vừa mở, chưa ai nhập gì, vẫn TRUE.
          ((ws.status='CLOSED' AND ws.quantity_confirmed)
            OR COALESCE(ws.good_qty,0)>0 OR COALESCE(ws.defect_qty,0)>0
            OR COALESCE(ws.rework_qty,0)>0 OR COALESCE(ws.scrap_qty,0)>0) output_recorded,
          e.id employee_id,e.employee_no employee_code,e.name employee_name,
          po.id po_id,po.code po_code,p.id part_id,p.code part_code,p.name part_name,
          o.id operation_id,o.code operation_code,o.name operation_name
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id JOIN production_orders po ON po.id=o.production_order_id
        JOIN parts p ON p.id=o.part_id
        -- "Session theo ngày" lists by calendar date (day_start/day_end,
        -- the plain 00:00-24:00 window of shift_date) -- NOT by the
        -- requested shift's own anchor window (range_start/range_end,
        -- still used above for duration_seconds/work_duration_seconds).
        -- shift_id only selects which shift's WORK windows are used for
        -- the duration math; it must never exclude an otherwise same-day
        -- session from the list.
        -- Rework sessions ARE listed here, unlike in daily_progress() above.
        -- This feeds "Ngày công theo nhân viên", which is about a person's
        -- working time: someone who spent two hours on the SỬA HÀNG bench did
        -- real work, and excluding it left a hole in their day. Safe only
        -- since c57f20b made the rework session carry zero quantities -- the
        -- KPIs above sum good_qty/defect_qty straight off this list, so before
        -- that change including these rows would have double-counted the
        -- repaired pieces. "Tiến độ theo Operation" still excludes the
        -- workbench: that panel is about routing steps with a target.
        WHERE ws.started_at < %s AND COALESCE(ws.ended_at,CURRENT_TIMESTAMP) > %s
          AND {reportable_session_sql('ws')}{po_clause}
        ORDER BY ws.started_at,ws.id LIMIT %s""",(ctx['range_end'],ctx['range_start'],*work_params,ctx['day_end'],ctx['day_start'],*po_params,min(max(limit,1),3000)))

    def shift_activity(self,shift_date:str|None=None,limit:int=100,shift_id:int|None=None,shift_code:str|None=None,calendar_day:bool=False,po_id:int|None=None):
        ctx=self._calendar_day_context(shift_date) if calendar_day else resolve_shift_context(shift_date,shift_id,shift_code)
        po_clause,po_params=self._po_scope(po_id)
        return fetch_all(f"""SELECT * FROM (
          -- operation_name là field BỔ SUNG (2026-09-11), không thay `subject`:
          -- "Diễn biến trong ngày" trên Dashboard phải đọc được TÊN công đoạn
          -- chứ không chỉ mã, mà `subject` là tên chung chung của dòng sự kiện
          -- (consumer cũ vẫn dùng nguyên nghĩa cũ). Thêm tên đúng-ngữ-nghĩa
          -- cạnh operation_code để UI không phải suy đoán từ `subject`.
          SELECT 'SESSION_STARTED' item_type,ws.id::text item_id,ws.started_at activity_at,
            e.name actor,o.name subject,'STARTED' status,po.code po_code,o.code operation_code,
            o.name operation_name,
            0::integer good_qty,0::integer defect_qty
          FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
          JOIN production_orders po ON po.id=o.production_order_id
          WHERE ws.started_at >= %s AND ws.started_at < %s AND {reportable_session_sql('ws')} AND {PRODUCTION_ONLY_O}{po_clause}
          UNION ALL
          SELECT 'QUANTITY_REPORTED',ws.id::text,COALESCE(ws.ended_at,ws.updated_at),e.name,o.name,
            CASE WHEN ws.status='OPEN' THEN 'QUANTITY_UPDATED' ELSE 'FINISHED' END,po.code,o.code,
            o.name,
            COALESCE(ws.good_qty,0),COALESCE(ws.defect_qty,0)
          FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
          JOIN production_orders po ON po.id=o.production_order_id
          WHERE COALESCE(ws.ended_at,ws.updated_at) >= %s AND COALESCE(ws.ended_at,ws.updated_at) < %s
            AND {reportable_session_sql('ws')} AND {PRODUCTION_ONLY_O}{po_clause}
        ) activity ORDER BY activity_at DESC LIMIT %s""",(ctx['range_start'],ctx['range_end'],*po_params,ctx['range_start'],ctx['range_end'],*po_params,min(max(limit,1),500)))

    def shift_dashboard(self,shift_date:str|None=None,shift_id:int|None=None,limit:int=1000):
        ctx=resolve_shift_context(shift_date,shift_id)
        shift=dict(ctx['shift'])
        serial_intervals=[]
        for iv in ctx['intervals']:
            item={k:v for k,v in iv.items() if k not in ('start_at','end_at')}
            item['start_at']=iv['start_at'].isoformat();item['end_at']=iv['end_at'].isoformat();serial_intervals.append(item)
        return {'context':{'shift_date':ctx['shift_date'].isoformat(),'shift_id':shift.get('id'),'shift_code':shift.get('code'),
          'shift_name':shift.get('name'),'timezone':shift.get('timezone'),'range_start':ctx['range_start'].isoformat(),
          'range_end':ctx['range_end'].isoformat(),'cross_midnight':bool(shift.get('cross_midnight')),
          'target_minutes':int(shift.get('target_minutes') or 0),'intervals':serial_intervals},
          'items':self.daily_progress(shift_date,limit,shift_id),'sessions':self.daily_sessions(shift_date,min(limit*2,3000),shift_id),
          'activity':self.shift_activity(shift_date,100,shift_id)}

    def daily_dashboard(self,shift_date:str|None=None,limit:int=1000,po_id:int|None=None,
                        operation_types:frozenset[str]|None=None):
        """Toàn bộ một ngày lịch, tuỳ chọn thu hẹp về MỘT Production Order.

        po_id=None nghĩa là "Tất cả PO" -- hành vi cũ, không đổi gì cho nơi gọi
        sẵn có. Khi có po_id, phạm vi được đẩy xuống tận WHERE của cả ba truy
        vấn (xem _po_scope) để LIMIT cắt SAU khi đã lọc.

        `operation_types` chỉ đi tới `items` (daily_progress): `sessions` VỐN ĐÃ
        liệt kê cả session của OP phụ, nên nó không cần -- và chính chỗ lệch
        nhau đó là bug: cùng một màn hình, biểu đồ giờ đếm người làm SETUP còn
        bảng task thì không.
        """
        ctx=self._calendar_day_context(shift_date)
        return {'context':{'date':ctx['shift_date'].isoformat(),'timezone':ctx['shift']['timezone'],
          'day_start':ctx['day_start'].isoformat(),'day_end':ctx['day_end'].isoformat(),
          'target_minutes':int(ctx['shift'].get('target_minutes') or 0),
          'intervals':[{**iv,'start_at':iv['start_at'].isoformat(),'end_at':iv['end_at'].isoformat()} for iv in ctx['intervals']],
          'po_id':int(po_id) if po_id else None},
          'items':self.daily_progress(shift_date,limit,calendar_day=True,po_id=po_id,
                                      operation_types=operation_types),
          'sessions':self.daily_sessions(shift_date,min(limit*2,3000),calendar_day=True,po_id=po_id),
          'activity':self.shift_activity(shift_date,100,calendar_day=True,po_id=po_id)}

    def recent_activity(self,limit:int=100):
        return fetch_all(f"""SELECT 'SESSION_STARTED' item_type,ws.id::text item_id,ws.started_at activity_at,
          e.name actor,o.name subject,'STARTED' status,po.code po_code,o.code operation_code,
          0::integer good_qty,0::integer defect_qty
        FROM work_sessions ws
        JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id
        WHERE ws.started_at IS NOT NULL AND {reportable_session_sql('ws')}
        UNION ALL
        SELECT 'QUANTITY_REPORTED',ws.id::text,COALESCE(ws.ended_at,ws.updated_at),
          e.name,o.name,CASE WHEN ws.status='OPEN' THEN 'QUANTITY_UPDATED' ELSE 'FINISHED' END,
          po.code,o.code,COALESCE(ws.good_qty,0),COALESCE(ws.defect_qty,0)
        FROM work_sessions ws
        JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id
        WHERE (ws.ended_at IS NOT NULL OR COALESCE(ws.good_qty,0)>0 OR COALESCE(ws.defect_qty,0)>0)
          AND {reportable_session_sql('ws')}
        UNION ALL
        SELECT 'QC',q.id::text,q.updated_at,COALESCE(u.display_name,''),o.name,q.status,
          po.code,o.code,COALESCE(q.good_qty,0),COALESCE(q.defect_qty,0)
        FROM qc_inspections q
        LEFT JOIN users u ON u.id=q.inspector_user_id
        JOIN operations o ON o.id=q.operation_id
        JOIN production_orders po ON po.id=o.production_order_id
        UNION ALL
        SELECT 'KIOSK_EVENT',k.id::text,k.received_at,k.device_uuid,k.event_type,k.status,
          NULL::text,NULL::text,0::integer,0::integer FROM kiosk_events k
        ORDER BY activity_at DESC LIMIT %s""",(min(max(limit,1),500),))

class ReportRepository:
    def production_order(self,po_id:int):
        po=fetch_one('SELECT * FROM production_orders WHERE id=%s',(po_id,))
        if not po: raise NotFoundError('production order not found')
        parts=fetch_all('SELECT * FROM parts WHERE production_order_id=%s ORDER BY sort_order,id',(po_id,))
        # PO Report detail: session_good_qty/session_defect_qty/work_seconds
        # are a KPI rollup shown next to o.done_qty/o.defect_qty (already
        # reconcile_operation()-correct) -- an unfiltered raw sum here would
        # silently diverge from the operation's own authoritative numbers
        # the moment a session is excluded.
        operations=fetch_all(f"""SELECT o.*,e.code equipment_code,e.name equipment_name,
          COUNT(ws.id) session_count,COALESCE(SUM(ws.good_qty),0) session_good_qty,
          COALESCE(SUM(ws.defect_qty),0) session_defect_qty,
          COALESCE(SUM(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at))),0)::bigint work_seconds
        FROM operations o LEFT JOIN equipment e ON e.id=o.equipment_id
        LEFT JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')}
        WHERE o.production_order_id=%s GROUP BY o.id,e.code,e.name ORDER BY o.sort_order,o.id""",(po_id,))
        qc=fetch_all("""SELECT q.*,o.code operation_code,o.name operation_name,u.display_name inspector_name
        FROM qc_inspections q JOIN operations o ON o.id=q.operation_id LEFT JOIN users u ON u.id=q.inspector_user_id
        WHERE o.production_order_id=%s ORDER BY q.id DESC""",(po_id,))
        adjustments=fetch_all("""SELECT a.*,o.code operation_code,u.display_name adjusted_by_name
        FROM operation_adjustments a JOIN operations o ON o.id=a.operation_id LEFT JOIN users u ON u.id=a.adjusted_by
        WHERE o.production_order_id=%s ORDER BY a.id DESC""",(po_id,))
        return {'production_order':po,'parts':parts,'operations':operations,'qc_inspections':qc,'adjustments':adjustments}
    def operation(self,operation_id:int):
        operation=fetch_one("""SELECT o.*,po.code po_code,p.code part_code,p.name part_name
        FROM operations o JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        WHERE o.id=%s""",(operation_id,))
        if not operation: raise NotFoundError('operation not found')
        sessions=fetch_all("""SELECT ws.*,e.employee_no,e.name employee_name,s.code station_code
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id LEFT JOIN stations s ON s.id=ws.station_id
        WHERE ws.operation_id=%s ORDER BY ws.id DESC""",(operation_id,))
        return {'operation':operation,'sessions':sessions}

    def operation_sessions(self,operation_id:int|None=None,date_from:str|None=None,date_to:str|None=None,
                           employee_id:int|None=None,status:str|None=None,limit:int=3000):
        conditions=['1=1']; params=[]
        if operation_id:
            conditions.append('ws.operation_id=%s'); params.append(operation_id)
        if date_from:
            conditions.append('ws.started_at >= %s::date'); params.append(date_from)
        if date_to:
            conditions.append("ws.started_at < (%s::date + INTERVAL '1 day')"); params.append(date_to)
        if employee_id:
            conditions.append('ws.employee_id=%s'); params.append(employee_id)
        status=(status or '').strip().upper()
        if status:
            conditions.append('ws.status=%s'); params.append(status)
        params.append(min(max(limit,1),10000))
        # The raw per-session list is a drill-down/history surface (like
        # Session Management's own list) -- keep every session visible, but
        # expose excluded_from_reports/exclusion_reason so the UI can badge
        # it, matching spec section 7 ("session vẫn phải tồn tại... UI phải
        # có badge"). The `users` rollup right below is an unambiguous KPI
        # aggregate and DOES filter.
        sessions=fetch_all(f"""SELECT ws.id session_id,ws.status,ws.started_at,ws.ended_at,
          COALESCE(ws.ended_at,CURRENT_TIMESTAMP) effective_end_at,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds,
          COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,COALESCE(ws.rework_qty,0) rework_qty,COALESCE(ws.scrap_qty,0) scrap_qty,
          ws.device_uuid,ws.station_id,s.code station_code,s.name station_name,
          ws.excluded_from_reports,ws.exclusion_reason,ws.closed_by_system,ws.quantity_confirmed,ws.close_reason,
          COALESCE((SELECT COUNT(*) FROM operation_adjustments oa WHERE oa.session_id=ws.id),0) adjustment_count,
          (SELECT MAX(oa.created_at) FROM operation_adjustments oa WHERE oa.session_id=ws.id) last_adjusted_at,
          (SELECT oa.reason FROM operation_adjustments oa WHERE oa.session_id=ws.id ORDER BY oa.created_at DESC,oa.id DESC LIMIT 1) last_adjustment_reason,
          e.id employee_id,e.employee_no employee_code,e.name employee_name,e.department,e.team,e.position,
          o.id operation_id,o.code operation_code,o.name operation_name,o.status operation_status,
          po.id po_id,po.code po_code,po.product,p.id part_id,p.code part_code,p.name part_name
        FROM work_sessions ws
        JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id
        JOIN parts p ON p.id=o.part_id
        LEFT JOIN stations s ON s.id=ws.station_id
        WHERE {' AND '.join(conditions)}
        ORDER BY ws.started_at DESC,ws.id DESC LIMIT %s""",params)
        reportable_conditions=conditions+[reportable_session_sql('ws')]
        users=fetch_all(f"""SELECT e.id employee_id,e.employee_no employee_code,e.name employee_name,
          e.department,e.team,e.position,COUNT(ws.id) session_count,
          COUNT(*) FILTER (WHERE ws.status='OPEN') open_session_count,
          COALESCE(SUM(ws.good_qty),0) good_qty,COALESCE(SUM(ws.defect_qty),0) defect_qty,COALESCE(SUM(ws.rework_qty),0) rework_qty,COALESCE(SUM(ws.scrap_qty),0) scrap_qty,
          COALESCE(SUM(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at))),0)::bigint work_seconds,
          MIN(ws.started_at) first_started_at,MAX(COALESCE(ws.ended_at,ws.updated_at,ws.started_at)) last_activity_at
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id
        WHERE {' AND '.join(reportable_conditions)} GROUP BY e.id ORDER BY work_seconds DESC,e.employee_no""",params[:-1])
        operations=fetch_all("""SELECT o.id operation_id,o.code operation_code,o.name operation_name,
          po.code po_code,po.product,p.code part_code,p.name part_name
        FROM operations o JOIN production_orders po ON po.id=o.production_order_id
        JOIN parts p ON p.id=o.part_id
        WHERE EXISTS(SELECT 1 FROM work_sessions ws WHERE ws.operation_id=o.id)
        ORDER BY po.code,p.sort_order,o.sort_order,o.id LIMIT 5000""")
        return {'sessions':sessions,'users':users,'operations':operations}

    def session_exceptions(self,status:str|None=None,employee_id:int|None=None,limit:int=1000,workflow_status:str|None=None,inbox_only:bool=True,session_id:int|None=None):
        conditions=[];params=[]
        if employee_id:
            conditions.append('ws.employee_id=%s');params.append(employee_id)
        if session_id:
            conditions.append('ws.id=%s');params.append(int(session_id))
            # A single-session lookup (the Session Detail drawer) always wants
            # the full picture -- current exception plus resolved/ignored
            # history for that exact session -- never just the Inbox subset.
            inbox_only=False
        status=(status or '').strip().upper()
        if status=='OPEN': conditions.append("ws.status='OPEN'")
        elif status=='CLOSED': conditions.append("ws.status='CLOSED'")
        workflow_status=(workflow_status or '').strip().upper()
        if workflow_status in ('NEW','IN_PROGRESS','RESOLVED','IGNORED'):
            if workflow_status=='NEW': conditions.append("COALESCE(r.workflow_status,'NEW')='NEW'")
            else: conditions.append('r.workflow_status=%s');params.append(workflow_status)
            # An explicit workflow_status filter is a targeted status lookup
            # (e.g. "show me exactly what's IN_PROGRESS/RESOLVED"), not the
            # manager's default Inbox judgement -- never apply the inbox
            # visibility lens on top of an explicit status request.
            inbox_only=False
        where=('WHERE '+' AND '.join(conditions)) if conditions else ''
        params.append(min(max(limit,1),5000))
        rows=fetch_all(f"""WITH overlap_flags AS (
          SELECT a.id session_id,b.id conflict_session_id,'OVERLAP' exception_code,'CRITICAL' severity,
            'Chồng thời gian với phiên làm việc #'||b.id exception_message,
            (
              (COALESCE(a.good_qty,0)+COALESCE(a.defect_qty,0)+COALESCE(a.rework_qty,0)=0
                AND EXTRACT(EPOCH FROM (COALESCE(a.ended_at,CURRENT_TIMESTAMP)-a.started_at))<300)
              OR
              (COALESCE(b.good_qty,0)+COALESCE(b.defect_qty,0)+COALESCE(b.rework_qty,0)=0
                AND EXTRACT(EPOCH FROM (COALESCE(b.ended_at,CURRENT_TIMESTAMP)-b.started_at))<300)
            ) secondary_evidence
          FROM work_sessions a JOIN work_sessions b ON b.employee_id=a.employee_id AND b.id<a.id
           -- CÙNG Operation mới là xung đột (migration 0054).
           --
           -- Trước 0054 một người chỉ được giữ một session mở, nên mọi lần
           -- chồng giờ đều bất khả thi và luật này không cần lọc theo
           -- Operation. Từ 0054 một người được giữ nhiều session trên các
           -- Operation KHÁC nhau -- người trông hai ba máy cùng lúc -- và bản
           -- sao luật ở db/repositories/exceptions.py đã được cập nhật đúng,
           -- còn bản sao này thì không. Đo trên TEST ngày 2026-09-15: session
           -- #74 (Operation 2418) và #72 (Operation 2416) của cùng một nhân
           -- viên chồng giờ hợp lệ, bản sao kia im lặng đúng, bản sao này vẫn
           -- kêu OVERLAP/CRITICAL -- và đó chính là con số "1 session cần xử
           -- lý" dẫn người dùng tới một Inbox trống.
           --
           -- Chồng giờ trên CÙNG một Operation thì vẫn luôn sai: không ai chạy
           -- được một công đoạn hai lần cùng lúc.
           AND b.operation_id=a.operation_id
           -- GREATEST(...,started_at) guard: same fix as
           -- db/repositories/exceptions.py's reconcile() query (2026-08-27)
           -- -- tstzrange() raises "range lower bound must be less than or
           -- equal to range upper bound" for any session whose
           -- ended_at < started_at, which used to take down this entire
           -- query rather than leave that one malformed session to its own
           -- INVALID_TIME/INVALID_DURATION check. Found live 2026-09-03 --
           -- this copy of the pattern hadn't been fixed when the other one was.
           AND tstzrange(a.started_at,GREATEST(COALESCE(a.ended_at,'infinity'::timestamptz),a.started_at),'[)')
               && tstzrange(b.started_at,GREATEST(COALESCE(b.ended_at,'infinity'::timestamptz),b.started_at),'[)')
        ), flags AS (
          -- secondary_evidence for OPEN_TOO_LONG: the employee has since started
          -- other work, i.e. they moved on and likely just forgot to close this
          -- one (ambiguous-forgotten-finish -> CONFIRMATION), vs a genuine orphan
          -- with no later activity at all (-> ACTION_REQUIRED). See classify().
          SELECT ws.id session_id,NULL::bigint conflict_session_id,'OPEN_TOO_LONG' exception_code,'ERROR' severity,
            'Phiên làm việc đang mở quá 12 giờ' exception_message,
            EXISTS(
              SELECT 1 FROM work_sessions later
              WHERE later.employee_id=ws.employee_id AND later.id<>ws.id AND later.started_at>ws.started_at
            ) secondary_evidence
          FROM work_sessions ws
            WHERE ws.status='OPEN' AND ws.started_at<CURRENT_TIMESTAMP-INTERVAL '12 hours'
          UNION ALL
          SELECT ws.id,NULL,'ZERO_QTY_LONG','WARNING','Phiên làm việc kéo dài hơn 4 giờ, đã kết thúc nhưng sản lượng bằng 0',false
            FROM work_sessions ws WHERE ws.status='CLOSED' AND COALESCE(ws.good_qty,0)+COALESCE(ws.defect_qty,0)=0
              AND ws.ended_at-ws.started_at>INTERVAL '4 hours'
          UNION ALL
          SELECT ws.id,NULL,'MISSING_STATION','WARNING','Phiên làm việc không có trạm/kiosk',false
            FROM work_sessions ws WHERE ws.station_id IS NULL AND COALESCE(ws.device_uuid,'')=''
          UNION ALL
          SELECT ws.id,NULL,'INVALID_TIME','CRITICAL','Giờ kết thúc trước giờ bắt đầu',false
            FROM work_sessions ws WHERE ws.ended_at IS NOT NULL AND ws.ended_at<ws.started_at
          UNION ALL
          -- Session Management upgrade (spec section 2/4): a session the
          -- shift-auto-close job closed (close_reason='AUTO_SHIFT_END')
          -- without any human ever confirming the final numbers
          -- (quantity_confirmed=FALSE, set only by auto_close_for_shift_end()
          -- and cleared back TRUE the moment an admin/supervisor corrects it
          -- via adjust()/edit_session()). Distinct from ZERO_QTY_LONG above --
          -- that one only fires past a flat 4h duration regardless of WHY it
          -- closed; this fires for ANY auto-closed session still unconfirmed,
          -- including a short shift where the operator genuinely forgot to
          -- press finish.
          SELECT ws.id,NULL,'AUTO_CLOSED_UNCONFIRMED','ERROR',
            'Phiên làm việc đã được hệ thống đóng khi hết giờ ca nhưng chưa có ai xác nhận số liệu',false
            FROM work_sessions ws WHERE ws.status='CLOSED' AND ws.closed_by_system
              AND NOT ws.quantity_confirmed
        ), kiosk_reconcile_flags AS (
          -- DR reconciliation conflict (audit reports/KIOSK_OFFLINE_DR_SYNC_AUDIT.md
          -- section 7/11): a kiosk replayed an event it believed was already
          -- ACKed by a prior server generation, and THIS server rejected it as
          -- a payload conflict (same client_event_id, different bytes) rather
          -- than silently accepting/dropping it -- exactly the "never silently
          -- convert conflict into success" rule. source='RECONCILE_REPLAY' is
          -- set only by the reconciliation replay path (see offline_sync.py
          -- _record()), so this never fires for ordinary day-to-day duplicate
          -- races, only genuine post-failover conflicts. Only surfaced when a
          -- real session is resolvable (via the matching accepted START event,
          -- or a pendingTx-handoff 'SERVER:<id>' local_session_id) -- an
          -- unresolvable one still shows in Kiosk Management's per-device
          -- event list, just not duplicated into this session-scoped inbox.
          SELECT COALESCE(
                   start_evt.server_session_id,
                   CASE WHEN ce.local_session_id ~ '^SERVER:[0-9]+$'
                        THEN split_part(ce.local_session_id,':',2)::bigint END
                 ) session_id,
                 NULL::bigint conflict_session_id,'KIOSK_SYNC_CONFLICT' exception_code,'CRITICAL' severity,
                 'Xung đột đồng bộ kiosk sau khi chuyển server ('||ce.reason_code||', event '||ce.client_event_id||')' exception_message,
                 false secondary_evidence
          FROM kiosk_client_events ce
          LEFT JOIN kiosk_client_events start_evt
            ON start_evt.kiosk_id=ce.kiosk_id AND start_evt.local_session_id=ce.local_session_id
           AND start_evt.event_type='START' AND start_evt.status='accepted'
          WHERE ce.source='RECONCILE_REPLAY' AND ce.status='rejected'
        ), all_flags AS (
          SELECT * FROM overlap_flags UNION ALL SELECT * FROM flags UNION ALL SELECT * FROM kiosk_reconcile_flags
        ), base_detected AS (
          SELECT f.*,f.exception_code||':'||COALESCE(f.conflict_session_id,0)::text base_fingerprint,
            ws0.updated_at session_updated_at
          FROM all_flags f JOIN work_sessions ws0 ON ws0.id=f.session_id
        ), detected AS (
          -- Fingerprint bump policy: only mint a brand-new (unreviewed) occurrence
          -- fingerprint when the session row was genuinely touched again AFTER the
          -- prior review was completed (ws.updated_at > completed_review.resolved_at
          -- -- real evidence something changed). If the session has not been
          -- touched since, the condition never actually changed/went away; reuse
          -- the completed review's own fingerprint so it keeps resolving to its
          -- true RESOLVED/IGNORED status instead of reappearing as NEW on every
          -- read (this was the reappearance bug).
          SELECT f.session_id,f.conflict_session_id,f.exception_code,f.severity,f.exception_message,
            f.secondary_evidence,
            COALESCE(
              active_review.exception_fingerprint,
              CASE
                WHEN completed_review.id IS NULL THEN f.base_fingerprint
                WHEN f.session_updated_at IS NOT NULL AND completed_review.resolved_at IS NOT NULL
                     AND f.session_updated_at>completed_review.resolved_at
                  THEN f.base_fingerprint||'#occurrence:'||(completed_review.id+1)::text
                ELSE completed_review.exception_fingerprint
              END
            ) exception_fingerprint,true is_active
          FROM base_detected f
          LEFT JOIN LATERAL (
            SELECT r.exception_fingerprint
            FROM session_exception_reviews r
            WHERE r.session_id=f.session_id AND r.exception_code=f.exception_code
              AND (r.exception_fingerprint=f.base_fingerprint
                OR LEFT(r.exception_fingerprint,LENGTH(f.base_fingerprint)+12)=f.base_fingerprint||'#occurrence:')
              AND r.workflow_status IN ('NEW','IN_PROGRESS')
            ORDER BY r.id DESC LIMIT 1
          ) active_review ON true
          LEFT JOIN LATERAL (
            SELECT r.id,r.exception_fingerprint,r.resolved_at
            FROM session_exception_reviews r
            WHERE r.session_id=f.session_id AND r.exception_code=f.exception_code
              AND (r.exception_fingerprint=f.base_fingerprint
                OR LEFT(r.exception_fingerprint,LENGTH(f.base_fingerprint)+12)=f.base_fingerprint||'#occurrence:')
              AND r.workflow_status IN ('RESOLVED','IGNORED')
            ORDER BY r.id DESC LIMIT 1
          ) completed_review ON true
        ), review_only AS (
          SELECT r.session_id,NULL::bigint conflict_session_id,r.exception_code,
            'INFO'::text severity,
            'Bất thường không còn được phát hiện sau khi dữ liệu phiên làm việc thay đổi'::text exception_message,
            false secondary_evidence,
            r.exception_fingerprint,false is_active
          FROM session_exception_reviews r
          JOIN work_sessions ws0 ON ws0.id=r.session_id
          WHERE NOT EXISTS(
            SELECT 1 FROM detected d
            WHERE d.session_id=r.session_id AND d.exception_fingerprint=r.exception_fingerprint
          )
        ), exception_rows AS (
          SELECT * FROM detected
          UNION ALL
          SELECT * FROM review_only
        )
        SELECT f.exception_code,f.exception_fingerprint,f.severity,f.exception_message,f.conflict_session_id,
          f.is_active,f.secondary_evidence,
          ws.id session_id,ws.status session_status,ws.started_at,ws.ended_at,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds,
          ws.good_qty,ws.defect_qty,COALESCE(ws.rework_qty,0) rework_qty,ws.station_id,ws.device_uuid,
          ws.note session_note,ws.start_request_id,ws.finish_request_id,
          ws.close_reason,ws.closed_by_system,ws.quantity_confirmed,ws.excluded_from_reports,ws.exclusion_reason,
          CASE
            WHEN COALESCE(ws.start_request_id,'') LIKE 'QA-REAL-START-%%'
              OR COALESCE(ws.start_request_id,'') LIKE 'QA-RUN-%%' THEN 'QA_TEST'
            WHEN COALESCE(ws.start_request_id,'') LIKE 'TUT%%' OR COALESCE(ws.note,'') LIKE 'TUT%%'
              OR e.employee_no LIKE 'TUT-%%' OR po.code LIKE 'TUT-%%' THEN 'TUTORIAL_DEMO'
            ELSE 'UNKNOWN'
          END data_source,
          COALESCE(NULLIF(ws.start_request_id,''),NULLIF(ws.finish_request_id,''),'') source_trace_id,
          e.id employee_id,e.employee_no employee_code,e.name employee_name,
          o.id operation_id,o.code operation_code,o.name operation_name,
          po.code po_code,p.code part_code,
          COALESCE(r.workflow_status,'NEW') workflow_status,COALESCE(r.resolution,'') resolution,
          COALESCE(r.note,'') review_note,COALESCE(r.assigned_to,'') assigned_to,
          r.started_at review_started_at,COALESCE(r.started_by,'') started_by,
          r.created_at review_created_at,r.resolved_at,COALESCE(r.resolved_by,'') resolved_by,r.updated_at review_updated_at
        FROM exception_rows f JOIN work_sessions ws ON ws.id=f.session_id
        JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        LEFT JOIN session_exception_reviews r ON r.session_id=f.session_id AND r.exception_fingerprint=f.exception_fingerprint
        {where}
        ORDER BY
          CASE WHEN f.is_active THEN 0 ELSE 1 END,
          CASE COALESCE(r.workflow_status,'NEW') WHEN 'NEW' THEN 0 WHEN 'IN_PROGRESS' THEN 1 WHEN 'RESOLVED' THEN 2 ELSE 3 END,
          CASE f.severity WHEN 'CRITICAL' THEN 0 WHEN 'ERROR' THEN 1 WHEN 'WARNING' THEN 2 ELSE 3 END,
          ws.started_at DESC
        LIMIT %s""",params)
        # The detector remains authoritative; Inbox visibility is a separate,
        # deterministic classification layer. QA/tutorial fixtures are retained
        # in history but never presented as manager work. A row already
        # RESOLVED/IGNORED (including AUTO_IGNORED, see auto_ignore_session_
        # exceptions()) is always HISTORY_ONLY even while the underlying
        # condition is still technically detected (is_active=true) -- that is
        # exactly the reappearance-prevention case: nothing genuinely changed
        # since the review, so it must not resurface as new manager work.
        def classify(row):
            source=str(row.get('data_source') or 'UNKNOWN').upper()
            active=bool(row.get('is_active'))
            code=str(row.get('exception_code') or '').upper()
            wf=str(row.get('workflow_status') or 'NEW').upper()
            secondary=bool(row.get('secondary_evidence'))
            if wf in ('RESOLVED','IGNORED'):
                return 'HISTORY_ONLY'
            if row.get('excluded_from_reports'):
                # A human already decided this session's data doesn't count
                # (spec section 7) -- that decision itself IS the review
                # outcome, so it must never sit in the default Inbox waiting
                # for a second look, regardless of what workflow_status the
                # underlying exception_review row happens to carry.
                return 'EXCLUDED'
            # QA/Tutorial fixtures never surface as manager work, full stop --
            # including when their seeded/demo data happens to carry an
            # IN_PROGRESS workflow_status (real bug caught live: a Tutorial
            # session claimed as part of the tutorial's own demo flow was
            # leaking into the default Inbox because the "keep claimed work
            # visible" rule below was checked first). Source filtering must
            # win over every other rule except an actual human RESOLVED/
            # IGNORED, which is handled above and is source-agnostic on
            # purpose (History shows everything, with source as a column).
            if source=='QA_TEST':
                return 'QA_TEST'
            if source=='TUTORIAL_DEMO':
                return 'TUTORIAL'
            if wf=='IN_PROGRESS':
                # Already claimed by a human -- keep it actionable in the
                # default Inbox until they finish, even if the underlying
                # condition self-corrects (is_active flips false) in the
                # meantime. Disappearing mid-review would strand the reviewer.
                return 'ACTION_REQUIRED'
            if not active:
                # The condition stopped matching on its own -- nobody (human or
                # auto-ignore) has reviewed it yet, the data simply self-corrected
                # (e.g. the session was edited for an unrelated reason, or a
                # later valid action superseded the mistake). Distinct from
                # HISTORY_ONLY, which means someone/something already closed it.
                return 'AUTO_RECOVERED'
            if code=='OVERLAP':
                # Trivial mistake: one side has zero production impact and lasted
                # under 5 minutes -- e.g. an accidental double scan immediately
                # corrected. No working-time/KPI consequence -> USER_MISTAKE
                # (auto-ignored). A genuine overlap affecting real work stays
                # ACTION_REQUIRED. Matches the task's own example concept:
                # wrong_scan AND no production mutation AND subsequent valid
                # action -> AUTO_IGNORED.
                return 'USER_MISTAKE' if secondary else 'ACTION_REQUIRED'
            if code in ('INVALID_TIME','MISSING_STATION'):
                return 'ACTION_REQUIRED'
            if code=='OPEN_TOO_LONG':
                # secondary_evidence = employee has later activity, i.e. they
                # moved on to other work -- strong evidence of "forgot to close"
                # but unsafe to auto-resolve (don't know true finish time or
                # quantities) -> CONFIRMATION. No later activity at all -> a
                # genuinely orphaned session -> ACTION_REQUIRED.
                return 'CONFIRMATION' if secondary else 'ACTION_REQUIRED'
            if code=='ZERO_QTY_LONG':
                return 'CONFIRMATION'
            if code=='AUTO_CLOSED_UNCONFIRMED':
                # Unlike ZERO_QTY_LONG (CONFIRMATION -- data exists, just looks
                # suspicious), here NO human has ever entered a number for this
                # close at all -- always real work for someone, never a soft
                # "just double check" prompt.
                return 'ACTION_REQUIRED'
            return 'UNKNOWN'
        for row in rows:
            if str(row.get('data_source') or '').upper()=='UNKNOWN' and row.get('source_trace_id'):
                row['data_source']='REAL_USER'
            row['classification']=classify(row)
            row['data_source']='TUTORIAL' if row.get('data_source')=='TUTORIAL_DEMO' else row.get('data_source')
            row['data_impact']={
                'OVERLAP':'working_time/kpi', 'OPEN_TOO_LONG':'working_time/employee_state',
                'ZERO_QTY_LONG':'quantity/kpi/po_progress', 'MISSING_STATION':'kpi/po_progress',
                'INVALID_TIME':'working_time/kpi', 'AUTO_CLOSED_UNCONFIRMED':'quantity/kpi/po_progress'
            }.get(str(row.get('exception_code') or '').upper(),'unknown')
            row['human_decision_required']=row['classification'] in ('ACTION_REQUIRED','CONFIRMATION')
        if inbox_only:
            rows=[row for row in rows if row['classification'] in ('ACTION_REQUIRED','CONFIRMATION')]
        return rows

    def auto_ignore_session_exceptions(self)->int:
        """Deterministically auto-ignore trivial user-mistake exceptions that
        left no operational data impact (see AUTO_IGNORE rules in
        reports/SESSION_EXCEPTION_SIMPLIFICATION.md). Idempotent and safe to
        call on every Inbox read: it only INSERTs a review row where none
        exists yet for that exact fingerprint (ON CONFLICT DO NOTHING), so it
        can never overwrite a human decision -- including one already
        IN_PROGRESS. The original detection evidence is preserved; this only
        adds a review record, nothing is deleted."""
        rows=self.session_exceptions(inbox_only=False,limit=5000)
        candidates=[row for row in rows if row.get('classification')=='USER_MISTAKE'
                    and str(row.get('workflow_status') or 'NEW').upper()=='NEW']
        if not candidates: return 0
        ignored=0
        with transaction() as conn:
            with conn.cursor() as cur:
                for row in candidates:
                    note=f"Tự động bỏ qua: {row.get('exception_message') or ''} - không ảnh hưởng dữ liệu vận hành (thời lượng ngắn, không có sản lượng)."
                    cur.execute("""INSERT INTO session_exception_reviews(
                      session_id,exception_code,exception_fingerprint,workflow_status,resolution,note,
                      resolved_by,resolved_at,updated_at)
                      VALUES(%s,%s,%s,'IGNORED','AUTO_IGNORED',%s,'system:auto_ignore',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
                      ON CONFLICT(session_id,exception_fingerprint) DO NOTHING""",
                      (row['session_id'],row['exception_code'],row['exception_fingerprint'],note))
                    ignored+=cur.rowcount
        return ignored

    def update_session_exception_reviews(self,items:list[dict[str,Any]],workflow_status:str,note:str,actor_username:str,assigned_to:str='',resolution:str=''):
        target=(workflow_status or '').strip().upper()
        if target not in ('NEW','IN_PROGRESS','RESOLVED','IGNORED'):
            raise ValueError('Trạng thái xử lý không hợp lệ')
        if target=='NEW':
            raise ValueError('Không thể mở lại lịch sử; bất thường tái phát sẽ tạo một lần xử lý mới')
        if target in ('RESOLVED','IGNORED') and not (note or '').strip():
            raise ValueError('Phải nhập ghi chú khi kết thúc xử lý')
        if not items: raise ValueError('Chưa chọn phiên làm việc bất thường cần xử lý')
        result=[]
        with transaction() as conn:
            with conn.cursor() as cur:
                for item in items[:500]:
                    session_id=int(item.get('session_id'))
                    code=str(item.get('exception_code') or '').strip().upper()
                    fingerprint=str(item.get('exception_fingerprint') or '').strip()
                    if not code or not fingerprint: raise ValueError('Thiếu định danh của trường hợp bất thường')
                    cur.execute('SELECT id FROM work_sessions WHERE id=%s',(session_id,))
                    if not cur.fetchone(): raise NotFoundError(f'Không tìm thấy phiên làm việc #{session_id}')
                    if target in ('RESOLVED','IGNORED'):
                        cur.execute('SELECT workflow_status FROM session_exception_reviews WHERE session_id=%s AND exception_fingerprint=%s FOR UPDATE',(session_id,fingerprint))
                        review=cur.fetchone()
                        if not review or review['workflow_status']!='IN_PROGRESS':
                            raise ValueError('Phải nhận xử lý trước khi hoàn tất hoặc bỏ qua')
                    started_by=actor_username if target=='IN_PROGRESS' else ''
                    resolved_by=actor_username if target in ('RESOLVED','IGNORED') else ''
                    cur.execute("""INSERT INTO session_exception_reviews(
                      session_id,exception_code,exception_fingerprint,workflow_status,resolution,note,assigned_to,
                      started_by,started_at,resolved_by,resolved_at,updated_at)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,
                        CASE WHEN %s='IN_PROGRESS' THEN CURRENT_TIMESTAMP ELSE NULL END,%s,
                        CASE WHEN %s IN ('RESOLVED','IGNORED') THEN CURRENT_TIMESTAMP ELSE NULL END,CURRENT_TIMESTAMP)
                      ON CONFLICT(session_id,exception_fingerprint) DO UPDATE SET
                        workflow_status=EXCLUDED.workflow_status,resolution=EXCLUDED.resolution,note=EXCLUDED.note,
                        assigned_to=EXCLUDED.assigned_to,
                        started_by=CASE WHEN EXCLUDED.workflow_status='IN_PROGRESS' THEN EXCLUDED.started_by ELSE session_exception_reviews.started_by END,
                        started_at=CASE WHEN EXCLUDED.workflow_status='IN_PROGRESS' THEN COALESCE(session_exception_reviews.started_at,CURRENT_TIMESTAMP) ELSE session_exception_reviews.started_at END,
                        resolved_by=CASE WHEN EXCLUDED.workflow_status IN ('RESOLVED','IGNORED') THEN EXCLUDED.resolved_by ELSE '' END,
                        resolved_at=CASE WHEN EXCLUDED.workflow_status IN ('RESOLVED','IGNORED') THEN CURRENT_TIMESTAMP ELSE NULL END,
                        updated_at=CURRENT_TIMESTAMP RETURNING *""",
                      (session_id,code,fingerprint,target,resolution or '',note or '',assigned_to or '',started_by,target,resolved_by,target))
                    result.append(cur.fetchone())
        return result

    def employee_performance(self,employee_id:int|None=None,date_from:str|None=None,date_to:str|None=None,
                             status:str|None=None,limit:int=10000):
        employees=fetch_all("""SELECT e.id employee_id,e.employee_no employee_code,e.name employee_name,
          e.department,e.team,e.position,e.employment_status
        FROM employees e ORDER BY e.employee_no,e.name LIMIT 5000""")
        # Session Management upgrade (spec section 7): a session marked
        # excluded_from_reports must never count toward an employee's
        # working time/quantity/KPI here -- it stays visible everywhere else
        # (history, audit), just not in this report.
        conditions=[reportable_session_sql('ws')]; params=[]
        if employee_id:
            conditions.append('ws.employee_id=%s'); params.append(employee_id)
        if date_from:
            conditions.append('ws.started_at >= %s::date'); params.append(date_from)
        if date_to:
            conditions.append("ws.started_at < (%s::date + INTERVAL '1 day')"); params.append(date_to)
        status=(status or '').strip().upper()
        if status:
            conditions.append('ws.status=%s'); params.append(status)
        params.append(min(max(limit,1),20000))
        sessions=fetch_all(f"""SELECT ws.id session_id,ws.status,ws.started_at,ws.ended_at,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds,
          COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,COALESCE(ws.rework_qty,0) rework_qty,
          ws.device_uuid,s.code station_code,e.id employee_id,e.employee_no employee_code,e.name employee_name,
          e.department,e.team,e.position,o.id operation_id,o.code operation_code,o.name operation_name,
          COALESCE(o.standard_seconds_per_unit,0) standard_seconds_per_unit,
          po.code po_code,p.code part_code,p.name part_name
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id
        JOIN operations o ON o.id=ws.operation_id JOIN production_orders po ON po.id=o.production_order_id
        JOIN parts p ON p.id=o.part_id LEFT JOIN stations s ON s.id=ws.station_id
        WHERE {' AND '.join(conditions)} ORDER BY ws.started_at DESC,ws.id DESC LIMIT %s""",params)
        by_operation={}
        total_seconds=good=defect=expected_seconds=completed=open_count=reported=0
        for row in sessions:
            sec=int(row.get('duration_seconds') or 0); g=int(row.get('good_qty') or 0); d=int(row.get('defect_qty') or 0)
            std=float(row.get('standard_seconds_per_unit') or 0); qty=g+d
            total_seconds+=sec; good+=g; defect+=d; expected_seconds+=std*qty
            completed += 1 if row.get('status')!='OPEN' else 0; open_count += 1 if row.get('status')=='OPEN' else 0
            reported += 1 if qty>0 else 0
            key=row['operation_id']; item=by_operation.setdefault(key,{'operation_id':key,'operation_code':row['operation_code'],
              'operation_name':row['operation_name'],'po_code':row['po_code'],'part_code':row['part_code'],
              'session_count':0,'work_seconds':0,'good_qty':0,'defect_qty':0,'expected_seconds':0})
            item['session_count']+=1; item['work_seconds']+=sec; item['good_qty']+=g; item['defect_qty']+=d
            item['expected_seconds']+=std*qty
        op_rows=[]
        for item in by_operation.values():
            total=item['good_qty']+item['defect_qty']; actual=item['work_seconds']; expected=item['expected_seconds']
            item['yield_percent']=round(item['good_qty']/total*100,2) if total else 0
            item['units_per_hour']=round(item['good_qty']/(actual/3600),2) if actual else 0
            item['efficiency_percent']=round(expected/actual*100,2) if actual and expected else None
            op_rows.append(item)
        op_rows.sort(key=lambda x:(-x['work_seconds'],x['operation_code']))
        total_qty=good+defect; yield_percent=round(good/total_qty*100,2) if total_qty else 0
        efficiency=round(expected_seconds/total_seconds*100,2) if total_seconds and expected_seconds else None
        enough_data=completed>=5 and reported>=3 and total_qty>=20
        summary={'session_count':len(sessions),'completed_session_count':completed,'open_session_count':open_count,
          'reported_session_count':reported,'work_seconds':total_seconds,'good_qty':good,'defect_qty':defect,
          'yield_percent':yield_percent,'defect_percent':round(defect/total_qty*100,2) if total_qty else 0,
          'units_per_hour':round(good/(total_seconds/3600),2) if total_seconds else 0,
          'expected_seconds':round(expected_seconds),'efficiency_percent':efficiency,'operation_count':len(op_rows),
          'enough_data':enough_data,'data_note':'' if enough_data else 'Chưa đủ dữ liệu để xếp loại; cần ít nhất 5 phiên làm việc hoàn tất, 3 phiên làm việc có sản lượng và 20 sản phẩm.'}
        return {'employees':employees,'sessions':sessions,'operations':op_rows,'summary':summary}

    # "Session completion %" source-of-truth: reused verbatim from
    # employee_performance() above (and from KPIRepository.operations()'s
    # completion_percent concept), just applied per-session instead of
    # summed first -- expected_seconds = standard_seconds_per_unit *
    # (good_qty+defect_qty) is exactly how this codebase already expresses
    # "how long this output should have taken at the Operation's standard
    # rate"; actual_seconds is the session's own real duration (same
    # GREATEST(EXTRACT(EPOCH FROM ...)),0) pattern used everywhere else in
    # this file, e.g. daily_progress()/daily_sessions()). No new percentage
    # definition invented. NULL (not 0) whenever standard_seconds_per_unit
    # is unconfigured (expected_seconds=0) or actual_seconds<=0 -- shows as
    # "Không đủ dữ liệu" rather than silently scoring 0%. Only CLOSED
    # sessions get a value at all; OPEN sessions are intentionally NULL
    # here (their duration/output is still moving) and reported separately
    # as running_sessions.
    # References the plain column names as produced by the "scored" CTE both
    # call sites build (status/actual_seconds/expected_seconds), not a table
    # alias -- this expression is always applied one SELECT layer above the
    # raw work_sessions/operations join.
    _SESSION_COMPLETION_PERCENT_SQL = (
        "CASE WHEN status='CLOSED' AND actual_seconds>0 AND expected_seconds>0 "
        "THEN expected_seconds/actual_seconds*100 END"
    )

    def _productivity_date_bounds(self,date_from:str|None,date_to:str|None):
        # Business-day boundaries in Asia/Ho_Chi_Minh (settings.timezone_name),
        # converted to UTC instants -- reuses time_policy's existing helper
        # rather than a naive ::date cast, so a session that closes near
        # midnight local time is never pushed into the wrong calendar day
        # (the exact class of bug flagged for this report; see also
        # employee_performance() above, which still uses the naive cast and
        # was deliberately left alone -- out of scope for this feature).
        today=business_date()
        start_date=date.fromisoformat(date_from) if date_from else today.replace(day=1)
        end_date=date.fromisoformat(date_to) if date_to else today
        from_utc=business_date_start_utc(start_date)
        to_utc=business_date_start_utc(end_date+timedelta(days=1))
        return from_utc,to_utc,start_date,end_date

    def _productivity_scope(self,date_from,date_to,employee_id=None,department=None,team=None):
        # ONE definition of "which sessions count" for the productivity
        # report, shared by the per-employee aggregate below and the
        # per-session detail export (employee_productivity_sessions), so the
        # detail rows of an employee are exactly the sessions behind that
        # employee's summary numbers.
        from_utc,to_utc,start_date,end_date=self._productivity_date_bounds(date_from,date_to)
        conditions=["ws.status='CLOSED'",'ws.ended_at>=%s','ws.ended_at<%s',reportable_session_sql('ws')]; params=[from_utc,to_utc]
        if employee_id: conditions.append('e.id=%s'); params.append(employee_id)
        if department: conditions.append('e.department=%s'); params.append(department)
        if team: conditions.append('e.team=%s'); params.append(team)
        return ' AND '.join(conditions),params,start_date,end_date

    def employee_productivity(self,date_from:str|None=None,date_to:str|None=None,
                               employee_id:int|None=None,department:str|None=None,
                               team:str|None=None,limit:int=1000):
        # P1 fix (2026-08-28 business-logic audit): this method used to (a)
        # date-filter on ws.started_at instead of ws.ended_at -- directly
        # contradicting its own documented business rule ("Date filter is on
        # ended_at ... a session that starts one day and ends the next files
        # under the day it ENDED") and misfiling any session crossing
        # midnight under the wrong business day; (b) never filter
        # status='CLOSED' in SQL, so an employee whose ONLY session was OPEN
        # still produced a GROUP BY row (present with a null score, when the
        # spec requires them to not appear at all) and OPEN sessions leaked
        # into aggregate sums; (c) compute and return `running_sessions`,
        # which the report's own docstring explicitly forbids ("does not
        # care about running sessions ... running_sessions, active_workers,
        # or any realtime state") -- confirmed live-consumed nowhere except
        # by tests asserting its ABSENCE; (d) never expose a per-employee
        # `completed_sessions` total (only the split valid/invalid halves),
        # while both the Employee Productivity page and the public wallboard
        # (static/pages/employee-productivity.js,
        # static/wallboard-employee-productivity.js) already read
        # `x.completed_sessions` directly -- every employee row rendered
        # the literal text "undefined session" in production before this fix.
        where,params,start_date,end_date=self._productivity_scope(date_from,date_to,employee_id,department,team)
        rows=fetch_all(f"""WITH scored AS (
          SELECT ws.id session_id,e.id employee_id,e.employee_no employee_code,e.name employee_name,
            e.department,e.team,ws.status,
            GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0) actual_seconds,
            COALESCE(o.standard_seconds_per_unit,0)*(COALESCE(ws.good_qty,0)+COALESCE(ws.defect_qty,0)) expected_seconds,
            COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,
            {SUPPORT_ONLY_O} is_repair,
            {TYPE_VALUE_O} operation_type
          FROM work_sessions ws
          JOIN employees e ON e.id=ws.employee_id
          JOIN operations o ON o.id=ws.operation_id
          WHERE {where}
        ), pct AS (
          SELECT *,{self._SESSION_COMPLETION_PERCENT_SQL} completion_percent FROM scored
        )
        SELECT employee_id,employee_code,employee_name,department,team,
          COUNT(*) completed_sessions,
          COUNT(*) FILTER (WHERE completion_percent IS NOT NULL) completed_valid_sessions,
          -- "Thiếu định mức" must stay ACTIONABLE: it means a production
          -- session that should have been scored but could not be, because
          -- its Operation has no standard time (or it reported nothing) --
          -- something a manager can go and fix. A repair session on the SỬA
          -- HÀNG workbench structurally has no production standard and never
          -- will, so counting it here sent people looking for a config gap
          -- that does not exist. Broken out below instead of dropped: the
          -- time was really worked, and worked_seconds still includes it.
          COUNT(*) FILTER (WHERE completion_percent IS NULL AND NOT is_repair) completed_invalid_sessions,
          COUNT(*) FILTER (WHERE is_repair) repair_sessions,
          AVG(completion_percent) productivity_percent,
          COALESCE(SUM(good_qty),0) good_qty,COALESCE(SUM(defect_qty),0) defect_qty,
          COALESCE(SUM(actual_seconds),0)::bigint worked_seconds
        FROM pct GROUP BY employee_id,employee_code,employee_name,department,team
        ORDER BY productivity_percent DESC NULLS LAST,employee_code
        LIMIT %s""",[*params,min(max(limit,1),5000)])
        employees=[]
        for row in rows:
            item=dict(row)
            item['productivity_percent']=round(float(item['productivity_percent']),2) if item['productivity_percent'] is not None else None
            employees.append(item)
        with_score=[x['productivity_percent'] for x in employees if x['productivity_percent'] is not None]
        top=max((x for x in employees if x['productivity_percent'] is not None),key=lambda x:x['productivity_percent'],default=None)
        summary={
            'from':str(start_date),'to':str(end_date),
            'employee_count':len(employees),
            'completed_sessions':sum(x['completed_sessions'] for x in employees),
            'completed_valid_sessions':sum(x['completed_valid_sessions'] for x in employees),
            'completed_invalid_sessions':sum(x['completed_invalid_sessions'] for x in employees),
            'repair_sessions':sum(x['repair_sessions'] for x in employees),
            # AVG of employee productivity_percent values (one number per
            # employee who has at least one valid closed session) -- NOT
            # AVG over every session factory-wide. An employee with more
            # sessions is not weighted any heavier than one with few, same
            # as each employee's own score already averages their sessions
            # equally (section 2's "mỗi Session có trọng số bằng nhau" is
            # about sessions within one employee; across employees this
            # summary card is explicitly an average of employees).
            'avg_employee_productivity_percent':round(sum(with_score)/len(with_score),2) if with_score else None,
            # Bug fix (2026-09-04, reported live on mesflow.net's "Tổng sản
            # lượng đạt" KPI card always showing 0): the frontend
            # (static/pages/employee-productivity.js) reads
            # summary.total_good_qty/total_defect_qty, but this dict never
            # computed either field -- always `undefined||0`, unconditionally,
            # regardless of data. Not a rare edge case; every render hit it.
            'total_good_qty':sum(x['good_qty'] for x in employees),
            'total_defect_qty':sum(x['defect_qty'] for x in employees),
            'top_employee':{'employee_id':top['employee_id'],'employee_code':top['employee_code'],
                'employee_name':top['employee_name'],'productivity_percent':top['productivity_percent'],
                'completed_valid_sessions':top['completed_valid_sessions']} if top else None,
        }
        return {'summary':summary,'employees':employees}

    def employee_productivity_sessions(self,date_from:str|None=None,date_to:str|None=None,
                                       employee_id:int|None=None,department:str|None=None,
                                       team:str|None=None,limit:int=50000,*,raw_scores:bool=False):
        """Every session behind employee_productivity() for the same filters,
        one row per session, in ONE query (Excel "Chi tiết từng nhân viên").

        Same scope (_productivity_scope) and the same per-session score
        (_SESSION_COMPLETION_PERCENT_SQL) as the aggregate: an employee's
        productivity_percent there is AVG(completion_percent) over exactly
        these rows. Returns {'sessions': [...], 'truncated': bool}."""
        where,params,start_date,end_date=self._productivity_scope(date_from,date_to,employee_id,department,team)
        cap=min(max(int(limit),1),50000)
        rows=fetch_all(f"""WITH scored AS (
          SELECT ws.id session_id,e.id employee_id,e.employee_no employee_code,e.name employee_name,
            e.department,e.team,ws.status,ws.started_at,ws.ended_at,
            (ws.ended_at AT TIME ZONE %s)::date work_date,
            GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0) actual_seconds,
            COALESCE(o.standard_seconds_per_unit,0) standard_seconds_per_unit,
            COALESCE(o.standard_seconds_per_unit,0)*(COALESCE(ws.good_qty,0)+COALESCE(ws.defect_qty,0)) expected_seconds,
            COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,
            po.code po_code,p.code part_code,p.name part_name,o.code operation_code,o.name operation_name,
            s.code station_code,ws.closed_by_system,ws.quantity_confirmed,ws.close_reason,ws.note,
            {SUPPORT_ONLY_O} is_repair,
            {TYPE_VALUE_O} operation_type
          FROM work_sessions ws
          JOIN employees e ON e.id=ws.employee_id
          JOIN operations o ON o.id=ws.operation_id
          JOIN production_orders po ON po.id=o.production_order_id
          JOIN parts p ON p.id=o.part_id
          LEFT JOIN stations s ON s.id=ws.station_id
          WHERE {where}
        )
        SELECT *,{self._SESSION_COMPLETION_PERCENT_SQL} completion_percent FROM scored
        ORDER BY employee_code,employee_id,started_at,session_id
        LIMIT %s""",[settings.timezone_name,*params,cap+1])
        sessions=[]
        for row in rows[:cap]:
            item=dict(row)
            pct=item.get('completion_percent')
            # Snapshot aggregation needs the database precision before final rounding.
            item['completion_percent']=(pct if raw_scores else round(float(pct),2)) if pct is not None else None
            if raw_scores:
                sessions.append(item)
                continue
            item['actual_seconds']=float(item.get('actual_seconds') or 0)
            item['expected_seconds']=float(item.get('expected_seconds') or 0)
            item['standard_seconds_per_unit']=float(item.get('standard_seconds_per_unit') or 0)
            sessions.append(item)
        return {'from':str(start_date),'to':str(end_date),'sessions':sessions,'truncated':len(rows)>cap}

    def employee_productivity_detail(self,employee_id:int,date_from:str|None=None,date_to:str|None=None):
        employee=fetch_one("SELECT id employee_id,employee_no employee_code,name employee_name,department,team,position FROM employees WHERE id=%s",(employee_id,))
        if not employee: raise NotFoundError('employee not found')
        from_utc,to_utc,start_date,end_date=self._productivity_date_bounds(date_from,date_to)
        rows=fetch_all(f"""WITH scored AS (
          SELECT ws.id session_id,ws.status,ws.started_at,ws.ended_at,
            GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds,
            GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0) actual_seconds,
            COALESCE(o.standard_seconds_per_unit,0)*(COALESCE(ws.good_qty,0)+COALESCE(ws.defect_qty,0)) expected_seconds,
            COALESCE(ws.good_qty,0) good_qty,COALESCE(ws.defect_qty,0) defect_qty,
            o.code operation_code,o.name operation_name,po.code po_code,p.code part_code,
            {SUPPORT_ONLY_O} is_repair,
            {TYPE_VALUE_O} operation_type,
            ws.excluded_from_reports,ws.exclusion_reason
          FROM work_sessions ws
          JOIN operations o ON o.id=ws.operation_id
          JOIN production_orders po ON po.id=o.production_order_id
          JOIN parts p ON p.id=o.part_id
          -- P1 fix (2026-08-28): same two bugs as employee_productivity()'s
          -- own summary query -- date-filtered on started_at (contradicts
          -- the documented "files under its ended_at date" rule) and never
          -- excluded OPEN sessions (the detail view must show exactly the
          -- same completed-sessions-only set the summary counts, per
          -- test_task_case_employee_a_50_70_running_120_excluded_entirely's
          -- "the running session never appears in the session list either").
          WHERE ws.employee_id=%s AND ws.status='CLOSED' AND ws.ended_at>=%s AND ws.ended_at<%s
        )
        SELECT *,{self._SESSION_COMPLETION_PERCENT_SQL} completion_percent FROM scored
        ORDER BY started_at DESC""",(employee_id,from_utc,to_utc))
        sessions=[]
        valid_scores=[]
        for row in rows:
            item=dict(row)
            pct=item.get('completion_percent')
            item['completion_percent']=round(float(pct),2) if pct is not None else None
            # Row stays visible (history) even when excluded_from_reports --
            # it just never pulls the personal productivity_percent average,
            # same rule as employee_productivity()'s own aggregate.
            if item['status']=='CLOSED' and item['completion_percent'] is not None and not item.get('excluded_from_reports'):
                valid_scores.append(item['completion_percent'])
            sessions.append(item)
        productivity=round(sum(valid_scores)/len(valid_scores),2) if valid_scores else None
        return {
            'employee':dict(employee),'from':str(start_date),'to':str(end_date),
            'productivity_percent':productivity,'valid_session_count':len(valid_scores),
            'sessions':sessions,
        }

    @staticmethod
    def _attach_work_durations(rows):
        if not rows:return
        shifts=get_work_shifts()
        now=utc_now()
        for row in rows:
            row['work_duration_seconds']=int(sum((right-left).total_seconds()
              for left,right in working_intervals_between(row['started_at'],row.get('ended_at') or now,shifts)))

    def session_management(self,po_id=None,part_id=None,operation_id=None,employee_id=None,status=None,date_from=None,date_to=None,limit=3000):
        conditions=['1=1']; params=[]
        if po_id: conditions.append('po.id=%s'); params.append(int(po_id))
        if part_id: conditions.append('p.id=%s'); params.append(int(part_id))
        if operation_id: conditions.append('o.id=%s'); params.append(int(operation_id))
        if employee_id: conditions.append('e.id=%s'); params.append(int(employee_id))
        if status: conditions.append('ws.status=%s'); params.append(str(status).upper())
        if date_from: conditions.append('(ws.started_at AT TIME ZONE %s)::date >= %s::date'); params.extend((settings.timezone_name,date_from))
        if date_to: conditions.append("(ws.started_at AT TIME ZONE %s)::date <= %s::date"); params.extend((settings.timezone_name,date_to))
        params.append(min(max(int(limit or 3000),1),10000))
        items=fetch_all(f"""SELECT ws.id session_id,ws.employee_id,ws.operation_id,ws.station_id,ws.device_uuid,ws.status,
          ws.started_at,ws.ended_at,ws.good_qty,ws.defect_qty,COALESCE(ws.rework_qty,0) rework_qty,ws.note,ws.created_at,ws.updated_at,
          ws.close_reason,ws.closed_by_system,ws.quantity_confirmed,
          ws.excluded_from_reports,ws.exclusion_reason,ws.excluded_by,ws.excluded_at,
          e.employee_no employee_code,e.name employee_name,po.id po_id,po.code po_code,
          p.id part_id,p.code part_code,p.name part_name,o.code operation_code,o.name operation_name,
          s.code station_code,s.name station_name,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        LEFT JOIN stations s ON s.id=ws.station_id WHERE {' AND '.join(conditions)}
        ORDER BY ws.started_at DESC,ws.id DESC LIMIT %s""",params)
        filters={
          'production_orders':fetch_all("SELECT id,code,product FROM production_orders ORDER BY code"),
          'parts':fetch_all("SELECT id,production_order_id,code,name FROM parts ORDER BY production_order_id,sort_order,id"),
          'operations':fetch_all("SELECT id,production_order_id,part_id,code,name FROM operations ORDER BY production_order_id,part_id,sort_order,id"),
          'employees':fetch_all("SELECT id,employee_no,name FROM employees WHERE active=TRUE ORDER BY employee_no"),
          'stations':fetch_all("SELECT id,code,name FROM stations WHERE active=TRUE ORDER BY code")
        }
        self._attach_work_durations(items)
        return {'items':items,'filters':filters}

    def session_detail(self,session_id:int):
        """Full single-session picture for the Session Detail drawer/modal --
        shared by Session Management and Session Exceptions so both reuse the
        exact same fields instead of maintaining two renderers. Returns the
        session itself, its current/history exceptions, its kiosk activity
        timeline, and its full resolution history (every
        session_exception_reviews row ever recorded for this session, not
        just the latest per fingerprint)."""
        session_id=int(session_id)
        row=fetch_one("""SELECT ws.id session_id,ws.employee_id,ws.operation_id,ws.station_id,ws.device_uuid,ws.status,
          ws.started_at,ws.ended_at,ws.good_qty,ws.defect_qty,COALESCE(ws.rework_qty,0) rework_qty,ws.note,
          ws.created_at,ws.updated_at,ws.start_request_id,ws.finish_request_id,
          ws.close_reason,ws.closed_by_system,ws.quantity_confirmed,
          ws.excluded_from_reports,ws.exclusion_reason,ws.excluded_by,ws.excluded_at,
          e.employee_no employee_code,e.name employee_name,
          po.id po_id,po.code po_code,
          p.id part_id,p.code part_code,p.name part_name,
          o.id operation_id_ref,o.code operation_code,o.name operation_name,
          s.code station_code,s.name station_name,
          GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)::bigint duration_seconds,
          CASE
            WHEN COALESCE(ws.start_request_id,'') LIKE 'QA-REAL-START-%%' OR COALESCE(ws.start_request_id,'') LIKE 'QA-RUN-%%' THEN 'QA_TEST'
            WHEN COALESCE(ws.start_request_id,'') LIKE 'TUT%%' OR COALESCE(ws.note,'') LIKE 'TUT%%'
              OR e.employee_no LIKE 'TUT-%%' OR po.code LIKE 'TUT-%%' THEN 'TUTORIAL_DEMO'
            ELSE 'UNKNOWN'
          END data_source
        FROM work_sessions ws JOIN employees e ON e.id=ws.employee_id JOIN operations o ON o.id=ws.operation_id
        JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        LEFT JOIN stations s ON s.id=ws.station_id WHERE ws.id=%s""",(session_id,))
        if not row: raise NotFoundError(f'Không tìm thấy phiên làm việc #{session_id}')
        self._attach_work_durations([row])
        if str(row.get('data_source') or '').upper()=='UNKNOWN' and (row.get('start_request_id') or row.get('finish_request_id')):
            row['data_source']='REAL_USER'
        row['data_source']='TUTORIAL' if row.get('data_source')=='TUTORIAL_DEMO' else row.get('data_source')
        exceptions=self.session_exceptions(limit=200,session_id=session_id)
        activity=fetch_all("""SELECT id,event_type,severity,status,message,occurred_at,received_at,
          resolved_at,resolved_by,resolution_note
          FROM kiosk_events WHERE session_id=%s ORDER BY occurred_at DESC,id DESC LIMIT 200""",(session_id,))
        reviews=fetch_all("""SELECT id,exception_code,exception_fingerprint,workflow_status,resolution,note,
          assigned_to,started_by,started_at,resolved_by,resolved_at,created_at,updated_at
          FROM session_exception_reviews WHERE session_id=%s ORDER BY created_at DESC,id DESC LIMIT 200""",(session_id,))
        return {'session':row,'exceptions':exceptions,'activity':activity,'reviews':reviews}

    def recent_session_operations(self,po_id=None,part_id=None,operation_id=None,employee_id=None,activity='recent',limit=50):
        conditions=['EXISTS (SELECT 1 FROM work_sessions wx WHERE wx.operation_id=o.id)']; params=[]
        if po_id: conditions.append('po.id=%s'); params.append(int(po_id))
        if part_id: conditions.append('p.id=%s'); params.append(int(part_id))
        if operation_id: conditions.append('o.id=%s'); params.append(int(operation_id))
        if employee_id:
            conditions.append('EXISTS (SELECT 1 FROM work_sessions we WHERE we.operation_id=o.id AND we.employee_id=%s)')
            params.append(int(employee_id))
        if str(activity or '').lower()=='running':
            conditions.append("EXISTS (SELECT 1 FROM work_sessions wo WHERE wo.operation_id=o.id AND wo.status='OPEN')")
        params.append(min(max(int(limit or 50),1),200))
        items=fetch_all(f"""SELECT o.id operation_id,o.code operation_code,o.name operation_name,o.status operation_status,
          po.id po_id,po.code po_code,p.id part_id,p.code part_code,p.name part_name,
          COUNT(ws.id) session_count,COUNT(ws.id) FILTER (WHERE ws.status='OPEN') open_session_count,
          COALESCE(SUM(ws.good_qty),0) good_qty,COALESCE(SUM(ws.defect_qty),0) defect_qty,COALESCE(SUM(ws.rework_qty),0) rework_qty,
          MIN(ws.started_at) first_started_at,MAX(ws.started_at) last_started_at,
          MAX(COALESCE(ws.updated_at,ws.ended_at,ws.started_at)) last_activity_at,
          COALESCE(SUM(GREATEST(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at)),0)),0)::bigint work_seconds,
          STRING_AGG(DISTINCT e.employee_no || ' · ' || e.name, ', ' ORDER BY e.employee_no || ' · ' || e.name) workers
        FROM operations o JOIN production_orders po ON po.id=o.production_order_id JOIN parts p ON p.id=o.part_id
        JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')} JOIN employees e ON e.id=ws.employee_id
        WHERE {' AND '.join(conditions)} GROUP BY o.id,po.id,p.id
        ORDER BY (COUNT(ws.id) FILTER (WHERE ws.status='OPEN')>0) DESC,MAX(COALESCE(ws.updated_at,ws.ended_at,ws.started_at)) DESC,o.id DESC LIMIT %s""",params)
        part_filter_sql=' WHERE production_order_id=%s' if po_id else ''
        part_filter_params=(int(po_id),) if po_id else ()
        operation_filter_conditions=[]; operation_filter_params=[]
        if po_id: operation_filter_conditions.append('production_order_id=%s'); operation_filter_params.append(int(po_id))
        if part_id: operation_filter_conditions.append('part_id=%s'); operation_filter_params.append(int(part_id))
        operation_filter_sql=' WHERE '+' AND '.join(operation_filter_conditions) if operation_filter_conditions else ''
        filters={
          'production_orders':fetch_all("SELECT id,code,product FROM production_orders ORDER BY code"),
          'parts':fetch_all(f"SELECT id,production_order_id,code,name FROM parts{part_filter_sql} ORDER BY production_order_id,sort_order,id",part_filter_params),
          'operations':fetch_all(f"SELECT id,production_order_id,part_id,code,name FROM operations{operation_filter_sql} ORDER BY production_order_id,part_id,sort_order,id",operation_filter_params),
          'employees':fetch_all("SELECT id,employee_no,name FROM employees WHERE active=TRUE ORDER BY employee_no")
        }
        return {'items':items,'filters':filters}

class KPIRepository:
    def employees(self,date_from:str|None=None,date_to:str|None=None,limit:int=500):
        conditions=[reportable_session_sql('ws')]; params=[]
        if date_from: conditions.append('ws.started_at >= %s::date'); params.append(date_from)
        if date_to: conditions.append("ws.started_at < (%s::date + INTERVAL '1 day')"); params.append(date_to)
        params.append(min(max(limit,1),1000))
        return fetch_all(f"""SELECT e.id,e.employee_no,e.name,e.department,e.position,
          COUNT(ws.id) session_count,
          COALESCE(SUM(ws.good_qty),0) good_qty,COALESCE(SUM(ws.defect_qty),0) defect_qty,COALESCE(SUM(ws.rework_qty),0) rework_qty,
          CASE WHEN COALESCE(SUM(ws.good_qty+ws.defect_qty),0)>0 THEN
            ROUND(SUM(ws.good_qty)::numeric/NULLIF(SUM(ws.good_qty+ws.defect_qty),0)*100,2) ELSE 0 END yield_percent,
          COALESCE(SUM(EXTRACT(EPOCH FROM (COALESCE(ws.ended_at,CURRENT_TIMESTAMP)-ws.started_at))),0)::bigint work_seconds,
          COALESCE((SELECT SUM(pt.points) FROM penalty_tickets pt WHERE pt.employee_id=e.id AND pt.status='OPEN'),0) penalty_points
        FROM employees e LEFT JOIN work_sessions ws ON ws.employee_id=e.id AND {' AND '.join(conditions)}
        GROUP BY e.id ORDER BY good_qty DESC,e.employee_no LIMIT %s""",params)
    def operations(self,limit:int=500):
        return fetch_all(f"""SELECT o.id,o.code,o.name,po.code po_code,po.planned_quantity plan_qty,o.done_qty,o.defect_qty,o.status,
          CASE WHEN po.planned_quantity>0 THEN ROUND(o.done_qty::numeric/po.planned_quantity*100,2) ELSE 0 END completion_percent,
          CASE WHEN o.done_qty+o.defect_qty>0 THEN ROUND(o.done_qty::numeric/(o.done_qty+o.defect_qty)*100,2) ELSE 0 END yield_percent,
          COUNT(ws.id) session_count
        FROM operations o JOIN production_orders po ON po.id=o.production_order_id
        LEFT JOIN work_sessions ws ON ws.operation_id=o.id AND {reportable_session_sql('ws')}
        WHERE {PRODUCTION_ONLY_O} GROUP BY o.id,po.id
        ORDER BY o.updated_at DESC LIMIT %s""",(min(max(limit,1),1000),))
    def snapshot(self,snapshot_date:date|None=None):
        snapshot_date=snapshot_date or business_date(timezone_name=settings.timezone_name)
        summary=DashboardRepository().summary()
        metrics=dict(summary or {})
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO kpi_snapshots(snapshot_date,scope_type,scope_id,metrics_json)
                VALUES(%s,'SYSTEM','ALL',%s) ON CONFLICT(snapshot_date,scope_type,scope_id)
                DO UPDATE SET metrics_json=EXCLUDED.metrics_json,created_at=CURRENT_TIMESTAMP RETURNING *""",(snapshot_date,metrics))
                return cur.fetchone()

class WallboardConfigRepository:
    """Persist the employee-productivity wallboard display configuration."""
    KEY = 'employee_productivity_wallboard'
    DEFAULTS = {'date_mode':'dynamic_mtd','from':None,'to':None,'department':None,
        'team':None,'employee_id':None,'sort':'productivity_desc','page_size':10,
        'refresh_interval_seconds':20,'display_mode':'grid','employees_per_page':20,
        'columns':'auto','auto_page_flip':True,'auto_page_flip_seconds':10}
    SORT_CHOICES = ('productivity_desc','productivity_asc','name_asc','sessions_desc')
    EMPLOYEES_PER_PAGE_CHOICES = (10,12,16,20,24,30)
    COLUMNS_CHOICES = ('auto','1','2','3')
    AUTO_PAGE_FLIP_SECONDS_CHOICES = (5,10,15,30)

    def get(self):
        row = fetch_one('SELECT value_json,updated_at FROM app_settings WHERE key=%s',(self.KEY,))
        if not row: return {**self.DEFAULTS,'configured':False,'updated_at':None,'updated_by':None}
        return {**self.DEFAULTS,**(row.get('value_json') or {}),'configured':True,'updated_at':row.get('updated_at')}

    def publish(self, config:dict[str,Any], actor:str):
        cfg = {**self.DEFAULTS, **(config or {})}
        if cfg['date_mode'] not in ('dynamic_mtd','fixed'): raise ValueError('invalid date_mode')
        # P1 fix (2026-08-28 business-logic audit): neither of these was
        # ever validated -- a fixed-mode config with no dates, or an
        # inverted from>to range, was silently accepted and published
        # straight to the public wallboard (a TV on the shop floor), where
        # ReportRepository.employee_productivity()'s own date-bounds
        # resolution would then either fall back to month-to-date (silently
        # NOT the "fixed" range the admin thought they'd locked in) or
        # return an empty/nonsensical result for the inverted range -- with
        # no error ever surfaced to the admin who published it.
        if cfg['date_mode']=='fixed' and (not cfg.get('from') or not cfg.get('to')):
            raise ValueError('fixed date_mode requires both from and to')
        if cfg.get('from') and cfg.get('to') and str(cfg['from'])>str(cfg['to']):
            raise ValueError('from must not be after to')
        if cfg['sort'] not in self.SORT_CHOICES: raise ValueError('invalid sort')
        cfg['page_size'] = int(cfg['page_size']); cfg['refresh_interval_seconds'] = int(cfg['refresh_interval_seconds'])
        cfg['employees_per_page'] = int(cfg['employees_per_page']); cfg['auto_page_flip_seconds'] = int(cfg['auto_page_flip_seconds'])
        if not 1 <= cfg['page_size'] <= 50 or not 5 <= cfg['refresh_interval_seconds'] <= 300: raise ValueError('invalid wallboard bounds')
        if cfg['employees_per_page'] not in self.EMPLOYEES_PER_PAGE_CHOICES or cfg['columns'] not in self.COLUMNS_CHOICES: raise ValueError('invalid display settings')
        if cfg['auto_page_flip_seconds'] not in self.AUTO_PAGE_FLIP_SECONDS_CHOICES: raise ValueError('invalid page flip interval')
        cfg['employee_id'] = int(cfg['employee_id']) if cfg.get('employee_id') else None
        cfg['updated_by'] = str(actor or '')
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO app_settings(key,value_json,updated_at) VALUES(%s,%s,CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET value_json=EXCLUDED.value_json,updated_at=CURRENT_TIMESTAMP
                    RETURNING value_json,updated_at""",(self.KEY,Jsonb(cfg)))
                row = cur.fetchone()
        return {**self.DEFAULTS,**row['value_json'],'configured':True,'updated_at':row['updated_at']}

class KioskEventRepository:
    def ingest(self,data:dict[str,Any]):
        # Accept both the canonical API contract and legacy/current ESP telemetry.
        # ESP firmware <= 5.1.7 sends client_event_id + device_id while the newer
        # analytics API originally required event_uuid + device_uuid. Normalizing
        # here keeps the device protocol backward compatible and avoids forcing a
        # fleet reflash just to record telemetry.
        event_uuid=str(data.get('event_uuid') or data.get('client_event_id') or '').strip()
        device_uuid=str(data.get('device_uuid') or data.get('device_id') or '').strip()
        event_type=str(data.get('event_type','')).strip().upper()
        severity=str(data.get('severity','INFO')).strip().upper()
        if not event_uuid or not device_uuid or not event_type: raise ValueError('event_uuid/client_event_id, device_uuid/device_id and event_type required')
        payload=data.get('payload')
        if not isinstance(payload,dict):
            # Preserve useful firmware fields (session_trace_id, ui_state, result,
            # worker/operation codes, HTTP status...) even when there is no nested
            # payload object in the legacy telemetry envelope.
            payload={k:v for k,v in data.items() if k not in {'payload','event_uuid','client_event_id','device_uuid','device_id','event_type','severity','message','station_id','session_id','operation_id','employee_id','occurred_at'}}
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO kiosk_events(event_uuid,device_uuid,station_id,event_type,severity,message,payload_json,session_id,operation_id,employee_id,occurred_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s,CURRENT_TIMESTAMP))
                ON CONFLICT(event_uuid) DO UPDATE SET received_at=CURRENT_TIMESTAMP RETURNING *, (xmax=0) inserted""",
                (event_uuid,device_uuid,data.get('station_id'),event_type,severity,str(data.get('message','')),json.dumps(payload,ensure_ascii=False,default=str),data.get('session_id') or None,data.get('operation_id') or None,data.get('employee_id') or None,data.get('occurred_at')))
                event=cur.fetchone()
                if severity in {'ERROR','CRITICAL'}:
                    cur.execute("""INSERT INTO notifications(source_type,source_id,severity,title,message,target_role)
                    VALUES('KIOSK_EVENT',%s,%s,%s,%s,'admin') ON CONFLICT(source_type,source_id) DO NOTHING""",
                    (str(event['id']),severity,f'Kiosk {device_uuid}: {event_type}',str(data.get('message',''))))
                return event
    def list(self,limit:int=200,status:str='',severity:str='',device_uuid:str='',event_type:str=''):
        where=[]; params=[]
        if status: where.append('k.status=%s'); params.append(status)
        if severity: where.append('k.severity=%s'); params.append(severity)
        if device_uuid: where.append('k.device_uuid=%s'); params.append(device_uuid)
        if event_type: where.append('k.event_type=%s'); params.append(event_type)
        clause=(' WHERE '+' AND '.join(where)) if where else ''
        params.append(min(max(limit,1),1000))
        return fetch_all(f"""SELECT k.*,s.code station_code FROM kiosk_events k LEFT JOIN stations s ON s.id=k.station_id
        {clause} ORDER BY k.id DESC LIMIT %s""",params)
    def resolve(self,event_id:int,user_id:int,note:str=''):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("""UPDATE kiosk_events SET status='RESOLVED',resolved_at=CURRENT_TIMESTAMP,resolved_by=%s,resolution_note=%s
                WHERE id=%s AND status<>'RESOLVED' RETURNING *""",(user_id,note,event_id))
                row=cur.fetchone()
                if not row: raise ConflictError('event missing or already resolved')
                return row

class NotificationRepository:
    def list(self,limit:int=200,status:str='',role:str=''):
        where=[]; params=[]
        if status: where.append('status=%s'); params.append(status)
        if role: where.append("(target_role='' OR target_role=%s)"); params.append(role)
        clause=(' WHERE '+' AND '.join(where)) if where else ''
        params.append(min(max(limit,1),1000))
        return fetch_all(f'SELECT * FROM notifications{clause} ORDER BY id DESC LIMIT %s',params)
    def mark_read(self,notification_id:int,user_id:int):
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE notifications SET status='READ',read_at=CURRENT_TIMESTAMP,read_by=%s WHERE id=%s RETURNING *",(user_id,notification_id))
                row=cur.fetchone()
                if not row: raise NotFoundError('notification not found')
                return row
