from flask import Blueprint,jsonify,request,session
from mesflow.web.auth import login_required,roles_required,permission_required
from mesflow.core.config import settings
from mesflow.db.repositories.base import NotFoundError,ConflictError,RepositoryError
from mesflow.db.repositories.analytics import AuditRepository,DashboardRepository,ReportRepository,KPIRepository,KioskEventRepository,NotificationRepository,WallboardConfigRepository
from mesflow.core.working_calendar import get_working_calendar, get_work_shifts
from mesflow.db.connection import transaction
from psycopg.types.json import Jsonb
from mesflow.web.errors import api_error_response

bp=Blueprint('analytics',__name__,url_prefix='/api')

def error(exc):
    return api_error_response(exc,logger_name=__name__)

def actor(): return str(session.get('username') or 'system')

@bp.get('/analytics/health')
def health():
    try:
        summary=DashboardRepository().summary()
        return jsonify(ok=True,backend='postgresql',phase='analytics-events',summary=summary,modules=['dashboard','reports','kpi','audit','kiosk-events','notifications'])
    except Exception as exc: return error(exc)



@bp.get('/settings/work-shifts')
@login_required
def list_work_shifts_setting():
    try: return jsonify(ok=True,items=get_work_shifts(active_only=False))
    except Exception as exc: return error(exc)

@bp.put('/settings/work-shifts')
@roles_required('admin','manager')
def replace_work_shifts_setting():
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager'): return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền cấu hình ca'),403
        body=request.get_json(silent=True) or {}; items=body.get('items') or []
        if not items: raise ValueError('Phải có ít nhất một ca làm việc')
        normalized=[]; codes=set()
        for pos,item in enumerate(items):
            code=str(item.get('code') or '').strip().upper(); name=str(item.get('name') or '').strip()
            if not code or not name: raise ValueError('Mỗi ca phải có mã và tên')
            if code in codes: raise ValueError(f'Trùng mã ca {code}')
            codes.add(code); intervals=item.get('intervals') or []
            if not intervals: raise ValueError(f'Ca {code} chưa có khoảng thời gian')
            cleaned=[]; work_minutes=0; previous=-1
            for idx,iv in enumerate(sorted(intervals,key=lambda x:int(x.get('sort_order',0)))):
                typ=str(iv.get('interval_type') or '').upper(); a=int(iv.get('start_minute')); b=int(iv.get('end_minute'))
                if typ not in ('WORK','BREAK') or a<0 or b<=a or b>2880: raise ValueError(f'Khoảng thời gian không hợp lệ trong ca {code}')
                if a<previous: raise ValueError(f'Các khoảng của ca {code} bị chồng lấp')
                previous=b
                if typ=='WORK': work_minutes+=b-a
                cleaned.append({'interval_type':typ,'start_minute':a,'end_minute':b,'label':str(iv.get('label') or ''),'sort_order':idx*10+10})
            if work_minutes<=0: raise ValueError(f'Ca {code} phải có thời gian làm việc')
            normalized.append({'code':code,'name':name,'timezone':str(item.get('timezone') or settings.timezone_name),'anchor_start':str(item.get('anchor_start') or '08:00')[:5],
              'anchor_end':str(item.get('anchor_end') or '17:00')[:5],'cross_midnight':bool(item.get('cross_midnight')),
              'target_minutes':int(item.get('target_minutes') or work_minutes),'working_weekdays':[int(x) for x in item.get('working_weekdays',[0,1,2,3,4,5])],
              'sort_order':pos*10+10,'active':bool(item.get('active',True)),'intervals':cleaned})
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute('DELETE FROM work_shift_intervals')
                cur.execute('DELETE FROM work_shifts')
                for item in normalized:
                    cur.execute("""INSERT INTO work_shifts(code,name,timezone,anchor_start,anchor_end,cross_midnight,target_minutes,working_weekdays,sort_order,active)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",(item['code'],item['name'],item['timezone'],item['anchor_start'],item['anchor_end'],item['cross_midnight'],item['target_minutes'],item['working_weekdays'],item['sort_order'],item['active']))
                    shift_id=cur.fetchone()['id']
                    for iv in item['intervals']:
                        cur.execute("""INSERT INTO work_shift_intervals(shift_id,interval_type,start_minute,end_minute,label,sort_order)
                          VALUES(%s,%s,%s,%s,%s,%s)""",(shift_id,iv['interval_type'],iv['start_minute'],iv['end_minute'],iv['label'],iv['sort_order']))
        AuditRepository().log(actor(),'WORK_SHIFTS_REPLACE','work_shift','all',{'items':normalized})
        return jsonify(ok=True,items=get_work_shifts(active_only=False))
    except Exception as exc: return error(exc)

@bp.get('/settings/working-calendar')
@login_required
def get_working_calendar_setting():
    try: return jsonify(ok=True,item=get_working_calendar(),shifts=get_work_shifts())
    except Exception as exc: return error(exc)

@bp.patch('/settings/working-calendar')
@roles_required('admin','manager')
def update_working_calendar_setting():
    return jsonify(ok=False,error='MOVED',message='Lịch làm việc đã chuyển sang cấu hình nhiều ca tại /api/settings/work-shifts'),409

@bp.get('/dashboard/overview')
@login_required
def dashboard_overview():
    try: return jsonify(ok=True,**DashboardRepository().overview(int(request.args.get('limit',2000))))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/control-tower')
@login_required
def dashboard_control_tower():
    try: return jsonify(ok=True,**DashboardRepository().control_tower(int(request.args.get('limit',100))))
    except Exception as exc: return error(exc)


@bp.get('/production-schedule')
@login_required
def production_schedule():
    try: return jsonify(ok=True,items=DashboardRepository().production_schedule(int(request.args.get('limit',200))))
    except Exception as exc: return error(exc)

@bp.get('/production-control')
@login_required
def production_control():
    try: return jsonify(ok=True,**DashboardRepository().production_control(int(request.args.get('limit',2000))))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/summary')
@login_required
def dashboard_summary():
    try: return jsonify(ok=True,summary=DashboardRepository().summary())
    except Exception as exc: return error(exc)

@bp.get('/dashboard/production-orders')
@login_required
def dashboard_pos():
    try: return jsonify(ok=True,items=DashboardRepository().po_progress(int(request.args.get('limit',100))))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/active-sessions')
@login_required
def dashboard_sessions():
    try: return jsonify(ok=True,items=DashboardRepository().active_sessions(int(request.args.get('limit',100))))
    except Exception as exc: return error(exc)


@bp.get('/dashboard/daily-progress')
@login_required
def dashboard_daily_progress():
    try:
        shift_id=int(request.args.get('shift_id')) if request.args.get('shift_id','').strip() else None
        return jsonify(ok=True,items=DashboardRepository().daily_progress(request.args.get('shift_date') or request.args.get('date'),int(request.args.get('limit',500)),shift_id,request.args.get('shift')))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/daily-sessions')
@login_required
def dashboard_daily_sessions():
    try:
        shift_id=int(request.args.get('shift_id')) if request.args.get('shift_id','').strip() else None
        return jsonify(ok=True,items=DashboardRepository().daily_sessions(request.args.get('shift_date') or request.args.get('date'),int(request.args.get('limit',1000)),shift_id,request.args.get('shift')))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/shift')
@login_required
def dashboard_shift():
    try:
        shift_id=int(request.args.get('shift_id')) if request.args.get('shift_id','').strip() else None
        if shift_id is None: raise ValueError('Thiếu shift_id')
        return jsonify(ok=True,**DashboardRepository().shift_dashboard(request.args.get('shift_date'),shift_id,int(request.args.get('limit',1000))))
    except Exception as exc: return error(exc)

@bp.get('/dashboard/day')
@login_required
def dashboard_day():
    """Date dashboard: aggregate the complete local calendar day.

    This is intentionally separate from /dashboard/shift, whose shift filter
    remains available to shift reports and existing integrations.
    """
    try:
        # po_id tuỳ chọn: không truyền = "Tất cả PO" (hành vi cũ). Giá trị rác bị
        # TỪ CHỐI chứ không làm ngơ -- làm ngơ thì màn hình tưởng đã lọc theo PO
        # trong khi đang đọc cả xưởng, và người dùng không có cách nào biết.
        raw_po=request.args.get('po_id')
        po_id=None
        if raw_po not in (None,''):
            try: po_id=int(raw_po)
            except (TypeError,ValueError): raise ValueError('po_id phải là số nguyên') from None
        repo=DashboardRepository()
        date=request.args.get('date') or request.args.get('shift_date')
        limit=int(request.args.get('limit',1000))
        data=repo.daily_dashboard(date,limit,po_id=po_id)
        if request.args.get('include_support') == '1':
            from mesflow.domain.policy import SUPPORT_TYPES
            # Skip the extra rollup on production-only days. Session rows do
            # not expose operation_type, so unknown membership must fail open.
            production_ids={x['operation_id'] for x in data['items']}
            data['support_items']=repo.daily_progress(date,limit,calendar_day=True,
                po_id=po_id,operation_types=SUPPORT_TYPES) if any(
                    x['operation_id'] not in production_ids for x in data['sessions']
                ) else []
        return jsonify(ok=True,**data)
    except Exception as exc: return error(exc)

@bp.get('/dashboard/recent-activity')
@login_required
def dashboard_activity():
    try: return jsonify(ok=True,items=DashboardRepository().recent_activity(int(request.args.get('limit',100))))
    except Exception as exc: return error(exc)

@bp.get('/reports/production-orders/<int:po_id>')
@login_required
def po_report(po_id):
    try: return jsonify(ok=True,report=ReportRepository().production_order(po_id))
    except Exception as exc: return error(exc)

@bp.get('/reports/operations/<int:operation_id>')
@login_required
def operation_report(operation_id):
    try: return jsonify(ok=True,report=ReportRepository().operation(operation_id))
    except Exception as exc: return error(exc)



@bp.get('/session-management/operations')
@login_required
def session_management_operations():
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager','supervisor'):
            return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền quản lý phiên làm việc'),403
        value=lambda name: int(request.args[name]) if request.args.get(name,'').strip() else None
        report=ReportRepository().recent_session_operations(value('po_id'),value('part_id'),value('operation_id'),value('employee_id'),request.args.get('activity','recent'),int(request.args.get('limit',50)))
        return jsonify(ok=True,**report)
    except Exception as exc: return error(exc)

@bp.get('/session-management')
@login_required
def session_management():
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager','supervisor'):
            return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền quản lý phiên làm việc'),403
        value=lambda name: int(request.args[name]) if request.args.get(name,'').strip() else None
        report=ReportRepository().session_management(value('po_id'),value('part_id'),value('operation_id'),value('employee_id'),request.args.get('status'),request.args.get('from'),request.args.get('to'),int(request.args.get('limit',3000)))
        return jsonify(ok=True,**report)
    except Exception as exc: return error(exc)

@bp.get('/session-management/<int:session_id>')
@login_required
def session_detail(session_id):
    """Single-session detail (fields + current/history exceptions + kiosk
    activity timeline + full resolution history) -- shared by the Session
    Management accordion and the Session Exception detail drawer so both
    reuse the exact same backend shape."""
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager','supervisor'):
            return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền xem chi tiết phiên làm việc'),403
        return jsonify(ok=True,**ReportRepository().session_detail(session_id))
    except NotFoundError as exc: return jsonify(ok=False,error='NOT_FOUND',message=str(exc)),404
    except Exception as exc: return error(exc)

@bp.get('/session-exceptions')
@login_required
def session_exceptions():
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager','supervisor'):
            return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền xem phiên làm việc bất thường'),403
        employee_id=int(request.args['employee_id']) if request.args.get('employee_id','').strip() else None
        view=str(request.args.get('view') or 'inbox').lower()
        # Reconcile deterministic auto-ignore rules on every read (idempotent,
        # never touches a human-owned review -- see auto_ignore_session_
        # exceptions()) so trivial user mistakes never sit in the active
        # Inbox waiting for a manager to look at them.
        ReportRepository().auto_ignore_session_exceptions()
        return jsonify(ok=True,items=ReportRepository().session_exceptions(
            request.args.get('status'),employee_id,int(request.args.get('limit',1000)),request.args.get('workflow_status'),inbox_only=view not in ('history','all')),
            view=view)
    except Exception as exc: return error(exc)

@bp.patch('/session-exceptions/workflow')
@roles_required('admin','manager','supervisor')
def update_session_exception_workflow():
    try:
        role=str(session.get('role') or '').lower()
        if role not in ('admin','manager','supervisor'):
            return jsonify(ok=False,error='FORBIDDEN',message='Không có quyền xử lý phiên làm việc bất thường'),403
        body=request.get_json(silent=True) or {}
        target_status=str(body.get('workflow_status') or '').strip().upper()
        current_actor=actor()
        assigned_to=str(body.get('assigned_to') or '').strip()
        if target_status=='IN_PROGRESS' and not assigned_to:
            assigned_to=current_actor
        rows=ReportRepository().update_session_exception_reviews(
            body.get('items') or [],target_status,str(body.get('note') or '').strip(),
            current_actor,assigned_to,str(body.get('resolution') or '').strip())
        AuditRepository().log(actor(),'SESSION_EXCEPTION_WORKFLOW_UPDATE','session_exception','bulk',{
            'workflow_status':target_status,'note':str(body.get('note') or '').strip(),'assigned_to':assigned_to,
            'resolution':str(body.get('resolution') or '').strip(),'items':body.get('items') or []})
        return jsonify(ok=True,items=rows,updated_count=len(rows))
    except Exception as exc: return error(exc)

@bp.get('/reports/operation-sessions')
@login_required
def operation_sessions_report():
    try:
        op=request.args.get('operation_id','').strip()
        employee=request.args.get('employee_id','').strip()
        report=ReportRepository().operation_sessions(
            int(op) if op else None,request.args.get('from'),request.args.get('to'),
            int(employee) if employee else None,request.args.get('status'),int(request.args.get('limit',3000)))
        return jsonify(ok=True,report=report)
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-performance')
@login_required
def employee_performance_report():
    try:
        employee=request.args.get('employee_id','').strip()
        report=ReportRepository().employee_performance(
            int(employee) if employee else None,request.args.get('from'),request.args.get('to'),
            request.args.get('status'),int(request.args.get('limit',10000)))
        return jsonify(ok=True,report=report)
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-productivity')
@login_required
def employee_productivity_report():
    try:
        employee=request.args.get('employee_id','').strip()
        report=ReportRepository().employee_productivity(
            request.args.get('from'),request.args.get('to'),
            int(employee) if employee else None,
            request.args.get('department') or None,request.args.get('team') or None,
            int(request.args.get('limit',1000)))
        return jsonify(ok=True,**report)
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-productivity/export.xlsx')
@login_required
def employee_productivity_export_xlsx():
    # ONE workbook per click: "Tổng hợp" (the summary the screen shows) +
    # one detail sheet per employee in it. Filters are parsed and applied by
    # productivity_export exactly as for the print view below.
    try:
        from flask import send_file
        from mesflow.web.productivity_excel import build_employee_productivity_workbook
        from mesflow.web.productivity_export import parse_filters,load_export_data

        data=load_export_data(parse_filters(request.args),ReportRepository())
        output=build_employee_productivity_workbook(data,timezone_name=settings.timezone_name)
        filename=f"nang-suat-nhan-vien_{data['date_from'] or 'from'}_{data['date_to'] or 'to'}.xlsx"
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            max_age=0,
        )
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-productivity/print')
@login_required
def employee_productivity_print():
    """Printable HTML (browser print, A4 landscape) of the same data as the
    Excel export. No employee_id = "In toàn bộ" (summary + every employee,
    page break before each); employee_id = "In theo nhân viên" (that
    employee only; must be inside the current filters, else 404). Opened in
    its own tab by the screen, so printing never navigates the app away."""
    try:
        from flask import render_template
        from mesflow.core.time_policy import site_now
        from mesflow.web.productivity_excel import session_status_note
        from mesflow.web.productivity_export import parse_filters,load_export_data
        from zoneinfo import ZoneInfo

        filters=parse_filters(request.args)
        data=load_export_data(filters,ReportRepository())
        tz=ZoneInfo(settings.timezone_name)
        local=lambda v:v.astimezone(tz).strftime('%d/%m/%Y %H:%M') if v else '—'
        for group in data['groups']:
            for s in group['sessions']:
                s['started_local']=local(s.get('started_at')); s['ended_local']=local(s.get('ended_at'))
                s['status_note']=session_status_note(s)
        return render_template('employee_productivity_print.html',data=data,filters=filters,
            single=filters['employee_id'] is not None,
            autoprint=request.args.get('autoprint')=='1',
            printed_at=site_now().strftime('%d/%m/%Y %H:%M'),printed_by=actor())
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-productivity/<int:employee_id>')
@login_required
def employee_productivity_detail_report(employee_id):
    try:
        detail=ReportRepository().employee_productivity_detail(employee_id,request.args.get('from'),request.args.get('to'))
        return jsonify(ok=True,**detail)
    except Exception as exc: return error(exc)

@bp.get('/reports/employee-productivity/wallboard-config')
@login_required
def employee_productivity_wallboard_config_get():
    try: return jsonify(ok=True,config=WallboardConfigRepository().get())
    except Exception as exc: return error(exc)

@bp.post('/reports/employee-productivity/wallboard-config')
@roles_required('admin','manager')
def employee_productivity_wallboard_config_publish():
    # Publishing puts data on a TV in the building -- a meaningful, visible
    # admin action, so it stays behind roles_required like other publish-
    # style endpoints in this file (e.g. /kpi/snapshots below), not just
    # @login_required like the read-only report/detail routes above.
    try:
        body=request.get_json(silent=True) or {}
        config=WallboardConfigRepository().publish(body,actor())
        # Log the request body, not `config` -- config carries updated_at as
        # a live datetime object, which plain json.dumps() inside .log()
        # can't serialize.
        AuditRepository().log(actor(),'EMPLOYEE_PRODUCTIVITY_WALLBOARD_PUBLISH','app_setting',WallboardConfigRepository.KEY,body)
        return jsonify(ok=True,config=config)
    except Exception as exc: return error(exc)

# P1 fix (2026-08-28 business-logic audit): this route never existed at all
# -- static/wallboard-employee-productivity.js (the actual shop-floor TV
# display) has always called fetch('/api/wallboard/employee-productivity'),
# a 404 in every real deployment, while its config layer just above (get/
# publish) was fully built and tested. The wallboard was 100% non-
# functional in production. No new business logic here -- it is a thin,
# PUBLIC (no login: the TV has no one signed in, same precedent as /kiosk)
# read-only projection reusing exactly the two things that already existed
# and were already correct: WallboardConfigRepository (what to show) and
# ReportRepository.employee_productivity() (the actual numbers, same
# formula the authenticated Report page uses). Sorting is the one piece of
# real logic this route owns, since employee_productivity() itself has no
# `sort` parameter -- the four SORT_CHOICES values are exactly what
# WallboardConfigRepository.publish() already validates.
@bp.get('/wallboard/employee-productivity')
def employee_productivity_wallboard_data():
    try:
        config=WallboardConfigRepository().get()
        report=ReportRepository().employee_productivity(
            config.get('from'),config.get('to'),config.get('employee_id'),
            config.get('department'),config.get('team'),limit=5000)
        employees=report['employees']
        sort=config.get('sort') or 'productivity_desc'
        if sort=='name_asc':
            employees=sorted(employees,key=lambda x:(x['employee_name'] or ''))
        elif sort=='sessions_desc':
            employees=sorted(employees,key=lambda x:x['completed_sessions'],reverse=True)
        elif sort=='productivity_asc':
            employees=sorted(employees,key=lambda x:(x['productivity_percent'] is None,x['productivity_percent'] if x['productivity_percent'] is not None else 0))
        # 'productivity_desc' (the default) is already the SQL's own ORDER
        # BY -- no re-sort needed, and re-sorting here would have to
        # reimplement its NULLS-LAST tie-break for no benefit.
        return jsonify(ok=True,configured=config.get('configured',False),config=config,
            summary=report['summary'],employees=employees)
    except Exception as exc: return error(exc)

@bp.get('/kpi/employees')
@login_required
def employee_kpi():
    try: return jsonify(ok=True,items=KPIRepository().employees(request.args.get('from'),request.args.get('to'),int(request.args.get('limit',500))))
    except Exception as exc: return error(exc)

@bp.get('/kpi/operations')
@login_required
def operation_kpi():
    try: return jsonify(ok=True,items=KPIRepository().operations(int(request.args.get('limit',500))))
    except Exception as exc: return error(exc)

@bp.post('/kpi/snapshots')
@roles_required('admin','manager')
def snapshot_kpi():
    try:
        row=KPIRepository().snapshot()
        AuditRepository().log(actor(),'KPI_SNAPSHOT','kpi_snapshot',str(row['id']),{'snapshot_date':str(row['snapshot_date'])})
        return jsonify(ok=True,item=row),201
    except Exception as exc: return error(exc)

@bp.get('/audit-logs')
@permission_required('business_audit.view')
def audit_logs():
    # Nhật ký nghiệp vụ (Business Audit Trail) -- section 11. Never
    # populated with technical/system errors; those live in action_logs/
    # error_traces (MESFlow's own "Nhật ký ứng dụng" page, logs.view) or,
    # for infrastructure incidents, Deploy Agent's Operations Center.
    # Each item is returned enriched with `presentation` -- see
    # mesflow.domain.audit_presentation -- a human-readable summary/changes/
    # context built from the same unmodified raw evidence.
    try:
        employee_id=request.args.get('employee_id')
        return jsonify(ok=True,items=AuditRepository().list(
            limit=int(request.args.get('limit',200)),
            action=request.args.get('action',''),
            category=request.args.get('category',''),
            entity_type=request.args.get('entity_type',''),
            entity_id=request.args.get('entity_id',''),
            actor=request.args.get('actor',''),
            employee_id=int(employee_id) if employee_id else None,
            date_from=request.args.get('date_from',''),
            date_to=request.args.get('date_to',''),
            correlation_id=request.args.get('correlation_id',''),
        ))
    except Exception as exc: return error(exc)

@bp.post('/kiosk/events')
def kiosk_event_ingest():
    try: return jsonify(ok=True,event=KioskEventRepository().ingest(request.get_json(silent=True) or {})),201
    except Exception as exc: return error(exc)

@bp.get('/kiosk/events')
@login_required
def kiosk_events():
    try: return jsonify(ok=True,items=KioskEventRepository().list(int(request.args.get('limit',200)),request.args.get('status',''),request.args.get('severity',''),request.args.get('device_uuid',''),request.args.get('event_type','')))
    except Exception as exc: return error(exc)

@bp.post('/kiosk/events/<int:event_id>/resolve')
@roles_required('admin','manager','supervisor')
def resolve_kiosk_event(event_id):
    try:
        body=request.get_json(silent=True) or {}
        row=KioskEventRepository().resolve(event_id,int(session['user_id']),str(body.get('note','')))
        AuditRepository().log(actor(),'KIOSK_EVENT_RESOLVE','kiosk_event',str(event_id),{'note':body.get('note','')})
        return jsonify(ok=True,event=row)
    except Exception as exc: return error(exc)

@bp.get('/notifications')
@login_required
def notifications():
    try: return jsonify(ok=True,items=NotificationRepository().list(int(request.args.get('limit',200)),request.args.get('status',''),str(session.get('role',''))))
    except Exception as exc: return error(exc)

@bp.post('/notifications/<int:notification_id>/read')
@login_required
def notification_read(notification_id):
    try: return jsonify(ok=True,item=NotificationRepository().mark_read(notification_id,int(session['user_id'])))
    except Exception as exc: return error(exc)
