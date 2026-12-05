const resources={
 employees:{title:'Nhân viên',fields:['employee_no','name','department','team','position','employment_status','active','qr']},
 stations:{title:'Trạm kiosk',fields:['code','name','workshop','production_line','active']},
 equipment:{title:'Thiết bị',fields:['code','name','equipment_type','status','active']},
 'sales-orders':{title:'Sales Order',fields:['order_no','customer_name','status','priority','delivery_deadline']},
 'production-orders':{title:'Production Order',fields:['code','product','status','planned_quantity','sales_order_id']},
 parts:{title:'Part',fields:['production_order_id','code','name','sort_order']},
 operations:{title:'Operation',fields:['production_order_id','part_id','code','name','status','sort_order']},
 templates:{title:'Template',fields:['code','name','product','version','active']}
};
const PAGE_PERMISSION={overview:'overview.view',dashboard:'dashboard.view','production-orders':'po.view',templates:'template.view','session-management':'session.view','session-exceptions':'exceptions.view','rework-queue':'rework.view','production-trace':'session.view','business-audit':'business_audit.view','production-schedule':'material_flow.view','kiosk-management':'kiosk.view','system-logs':'logs.view',employees:'employees.view','qr-print':'qr.view',equipment:'equipment.view',users:'users.view','working-calendar':'calendar.view','employee-productivity':'session.view','daily-dashboard-kiosk':'dashboard.view'};
const hasPermission=(code)=>{const r=String(window.MESFLOW_USER?.role||'').toLowerCase();return r==='admin'||r==='super_admin'||(window.MESFLOW_USER?.permissions||[]).includes(code)};
// SUPER_ADMIN / IT System Console pages (task spec section 3/5/20): deliberately
// NOT driven by PAGE_PERMISSION/hasPermission() -- that helper gives 'admin' a
// blanket pass, which must never apply to this group. isSuperAdmin() checks the
// literal role only, matching the server-side super_admin_required() gate this
// mirrors (client-side hiding is defense in depth; the API 403s regardless).
const isSuperAdmin=()=>String(window.MESFLOW_USER?.role||'').toLowerCase()==='super_admin';
const SUPER_ADMIN_PAGES=new Set(['system-overview','system-errors','system-logs-it','system-services','system-diagnostics','system-audit']);
const canOpenPage=(page)=>SUPER_ADMIN_PAGES.has(page)?isSuperAdmin():(!PAGE_PERMISSION[page]||hasPermission(PAGE_PERMISSION[page]));
const menu=[
  {label:'Tổng quan sản xuất',page:'overview'},
  {label:'Dashboard theo ngày',page:'dashboard'},
  {label:'Kế hoạch',items:[
    {page:'production-orders',label:'Production Order',hint:'Tạo và quản lý lệnh sản xuất'},
    {page:'templates',label:'Template',hint:'Quy trình, Part và Operation mẫu'}
  ]},
  {label:'Điều hành',items:[
    {page:'session-management',label:'Quản lý phiên làm việc',hint:'50 OP gần nhất, xem phiên làm việc, lọc và chỉnh sửa'},
    {page:'session-exceptions',label:'Phiên làm việc bất thường',hint:'Danh sách cần kiểm tra, xác nhận và theo dõi kết quả xử lý'},
    {page:'rework-queue',label:'Hàng chờ sửa',hint:'Sản phẩm lỗi chờ sửa hoặc loại, gom theo Part'},
    {page:'production-schedule',label:'Gantt & Material Flow',hint:'Kế hoạch chi tiết và dòng vật liệu'},
    {page:'kiosk-management',label:'Trạm kiosk',hint:'Đăng ký, sức khỏe, action log và lỗi theo trạm'},
    {page:'employee-productivity',label:'Báo cáo năng suất nhân viên',hint:'Trung bình % hoàn thành phiên làm việc theo từng nhân viên'}
  ]},
  {label:'Danh mục',items:[
    {page:'employees',label:'Nhân viên',hint:'Hồ sơ và mã QR nhân viên'},
    {page:'qr-print',label:'Danh sách QR Code',hint:'Lọc, chọn và in tem QR hàng loạt'},
    {page:'equipment',label:'Thiết bị',hint:'Máy và thiết bị sản xuất'}
  ]},
  {label:'Quản trị',items:[
    {page:'users',label:'Người dùng',hint:'Tài khoản, vai trò và mật khẩu'},
    {page:'working-calendar',label:'Lịch làm việc',hint:'Ca làm và thời gian nghỉ'},
    // Theo dõi & Nhật ký -- các màn tra cứu/đối soát, tách khỏi menu vận hành
    // hằng ngày. QUYỀN KHÔNG ĐỔI: mỗi mục vẫn do đúng permission cũ trong
    // PAGE_PERMISSION quyết định; chuyển nhóm không cấp thêm quyền cho ai.
    {subheading:'Theo dõi & Nhật ký'},
    {page:'production-trace',label:'Truy vết sản xuất',hint:'Production Trace — dòng thời gian PO, phiên làm việc, sản lượng và thay đổi'},
    {page:'business-audit',label:'Nhật ký nghiệp vụ',hint:'Ai đã thay đổi gì, khi nào, lý do — PO/phiên làm việc/số lượng/ngoại lệ'},
    {page:'system-logs',label:'Nhật ký ứng dụng',hint:'Action người dùng, API lỗi, trace và xử lý sự cố'}
  ]},
  // SUPER_ADMIN / IT only (task spec section 5) -- canOpenPage() above hides
  // every item (so this whole group never renders, per the sidebar-group
  // loop's `if(!panel.children.length)continue`) unless isSuperAdmin().
  {label:'Hệ thống',items:[
    {page:'system-overview',label:'Tổng quan hệ thống',hint:'Sức khỏe ứng dụng, DB, QA Center, Deploy Agent'},
    {page:'system-errors',label:'Lỗi hệ thống',hint:'HTTP 500, lỗi DB hoặc dịch vụ — không phải NG sản phẩm hay phiên làm việc bất thường'},
    {page:'system-logs-it',label:'Nhật ký',hint:'Log MESFlow/DB/QA Center/Deploy Agent — có giới hạn dòng'},
    {page:'system-services',label:'Dịch vụ',hint:'Sức khỏe và khởi động lại dịch vụ theo allowlist'},
    {page:'system-diagnostics',label:'Chẩn đoán',hint:'Kiểm tra DB, migration, QA Center, Deploy Agent'},
    {page:'system-audit',label:'Nhật ký quản trị',hint:'Ai đã cấp Super Admin, khởi động lại dịch vụ, khi nào'}
  ]},
  {label:'Hướng dẫn',page:'tutorials'}
];
const nav=document.getElementById('nav'),content=document.getElementById('content'),title=document.getElementById('pageTitle'),subtitle=document.getElementById('pageSubtitle');
const appLayout=document.getElementById('appLayout'),sidebar=document.getElementById('appSidebar'),sidebarToggle=document.getElementById('sidebarToggle'),mobileMenuToggle=document.getElementById('mobileMenuToggle'),sidebarOverlay=document.getElementById('sidebarOverlay');
const navIcon=(name)=>{const paths={overview:'M4 18V9m5 9V5m5 13v-7m5 7V7',dashboard:'M4 5h7v6H4zm9 0h7v10h-7zM4 13h7v6H4zm9 4h7v2h-7z','Kế hoạch':'M6 3v3m12-3v3M4 9h16M5 5h14a1 1 0 0 1 1 1v14H4V6a1 1 0 0 1 1-1Z','Điều hành':'M4 7h10m-4-3 4 3-4 3m10 7H10m4-3-4 3 4 3','Danh mục':'M4 5h7v6H4zm9 0h7v6h-7zM4 13h7v6H4zm9 0h7v6h-7z','Hệ thống':'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm0-5v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4','production-orders':'M5 4h11l3 3v13H5zM16 4v4h4M8 12h8m-8 4h8',templates:'M4 6h16v13H4zM8 3v6m8-6v6','production-schedule':'M4 6h16M7 3v6m10-6v6M5 10h14v10H5zM8 14h3m2 3h3','session-management':'M7 4h10v16H7zM4 8h3m10 0h3M4 14h3m10 0h3','session-exceptions':'M12 4 3 20h18L12 4Zm0 6v4m0 3h.01','rework-queue':'M4 7h9M4 12h6m-6 5h9m5-11v10m0 0-3-3m3 3 3-3','kiosk-management':'M5 4h14v11H5zM9 20h6m-3-5v5','system-logs':'M5 4h14v16H5zM8 8h8m-8 4h8m-8 4h5','business-audit':'M6 2h9l3 3v17H6zM9 8h6m-6 4h6m-6 4h4','production-trace':'M4 17h3l3-9 4 14 3-9h3','employee-productivity':'M4 20V10m6 10V4m6 16v-7m6 7V8',employees:'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm7 9c0-4-3-7-7-7s-7 3-7 7m14-8a3 3 0 1 0 0-6m5 14c0-3-2-5-5-5','qr-print':'M4 4h6v6H4zm10 0h6v6h-6zM4 14h6v6H4zm11 0h2v2h-2zm3 0h2v6h-2zm-3 4h2v2h-2','equipment':'M4 18h16M6 18v-7l6-5 6 5v7M9 18v-4h6v4',users:'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm7 9c0-4-3-7-7-7s-7 3-7 7m8-11h5m-2.5-2.5v5','working-calendar':'M4 6h16v14H4zM8 3v6m8-6v6M4 10h16m-12 4h3m2 0h3',tutorials:'M4 5h6a4 4 0 0 1 4 4V20H8a4 4 0 0 0-4 0Zm16 0h-6a4 4 0 0 0-4 4V20h6a4 4 0 0 1 4 0Z','Quản trị':'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm7 9c0-4-3-7-7-7s-7 3-7 7m14-8a3 3 0 1 0 0-6m5 14c0-3-2-5-5-5','system-overview':'M4 18V9m5 9V5m5 13v-7m5 7V7','system-errors':'M12 4 3 20h18L12 4Zm0 6v4m0 3h.01','system-logs-it':'M5 4h14v16H5zM8 8h8m-8 4h8m-8 4h5','system-services':'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm0-5v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4','system-diagnostics':'M9 3v4H5l4 4-4 4h4v4h6v-4h4l-4-4 4-4h-4V3H9Z','system-audit':'M6 2h9l3 3v17H6zM9 8h6m-6 4h6m-6 4h4'};return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]||paths.overview}"/></svg>`};
function applySidebarState(collapsed){appLayout.classList.toggle('sidebar-collapsed',collapsed);sidebarToggle.setAttribute('aria-label',collapsed?'Mở rộng menu':'Thu gọn menu');sidebarToggle.title=collapsed?'Mở rộng menu':'Thu gọn menu';try{localStorage.setItem('mesflow_sidebar_collapsed',collapsed?'1':'0')}catch(_){}}
function closeMobileSidebar(){document.body.classList.remove('sidebar-mobile-open')}
applySidebarState((()=>{try{return localStorage.getItem('mesflow_sidebar_collapsed')==='1'}catch(_){return false}})());
sidebarToggle.onclick=()=>applySidebarState(!appLayout.classList.contains('sidebar-collapsed'));
mobileMenuToggle.onclick=()=>document.body.classList.toggle('sidebar-mobile-open');
sidebarOverlay.onclick=closeMobileSidebar;
// Nhóm sidebar là một disclosure: class .open vẽ nó, aria-expanded NÓI nó ra.
// Hai thứ phải đi cùng nhau nên chỉ đổi qua setGroupOpen(); trước đây không có
// aria-expanded nào, người đọc màn hình chỉ nghe thấy một cái nút không trạng thái.
function setGroupOpen(group,open){group.classList.toggle('open',open);group.querySelector('.sidebar-group-trigger')?.setAttribute('aria-expanded',String(open))}
function closeNavMenus(except=null){document.querySelectorAll('.sidebar-group.open').forEach(x=>{if(x!==except)setGroupOpen(x,false)})}
// UI consolidation P1: opt-in canonical 11-screen sidebar (?ui_refactor=1, see
// core/canonical-nav.js). Flag off = the legacy loop below, byte-for-byte.
const canonicalNav=window.MFCanonicalNav?.enabled?window.MFCanonicalNav:null;
if(canonicalNav)canonicalNav.mount({nav,canOpenPage,openPage,navIcon,closeMobileSidebar});
else for(const group of menu){
  if(group.page){
    if(!canOpenPage(group.page))continue;
    const b=document.createElement('button');b.className='sidebar-item nav-item';b.dataset.page=group.page;b.type='button';b.innerHTML=`<span class="sidebar-item-icon">${navIcon(group.page)}</span><span class="sidebar-item-label">${group.label}</span>`;b.title=group.label;b.onclick=()=>{closeNavMenus();closeMobileSidebar();AppNav.reset();AppNav.clearReturnContext();openPage(group.page,b)};nav.appendChild(b);continue;
  }
  const wrap=document.createElement('section');wrap.className='sidebar-group';
  const trigger=document.createElement('button');trigger.className='sidebar-group-trigger';trigger.type='button';trigger.innerHTML=`<span class="sidebar-item-icon">${navIcon(group.label)}</span><span class="sidebar-item-label">${group.label}</span><i aria-hidden="true">⌄</i>`;trigger.title=group.label;
  const panel=document.createElement('div');panel.className='sidebar-group-panel';
  // pendingHeading: một sub-heading chỉ được vẽ khi phía sau nó có ít nhất một
  // mục người dùng thực sự mở được. Role không có quyền nào trong nhóm con thì
  // heading biến mất cùng các mục -- không để lại tiêu đề trống.
  let pendingHeading=null;
  for(const item of group.items){
    if(item.subheading){pendingHeading=item.subheading;continue}
    if(item.page&&!canOpenPage(item.page))continue;
    if(pendingHeading){const h=document.createElement('p');h.className='sidebar-sub-heading';h.textContent=pendingHeading;panel.appendChild(h);pendingHeading=null}
    const b=document.createElement('button');b.className='sidebar-sub-item';b.type='button';if(item.page)b.dataset.page=item.page;
    b.innerHTML=`<span class="sidebar-item-icon">${navIcon(item.page)}</span><span class="sidebar-sub-copy"><b>${item.label}</b><small>${item.hint||''}</small></span>`;b.title=item.label;
    b.onclick=()=>{if(item.href){location.href=item.href}else{AppNav.reset();AppNav.clearReturnContext();openPage(item.page,b)}closeMobileSidebar()};panel.appendChild(b);
  }
  if(!panel.querySelector('.sidebar-sub-item'))continue;   // headings alone never make a group visible
  trigger.setAttribute('aria-expanded','false');
  trigger.onclick=()=>{if(appLayout.classList.contains('sidebar-collapsed')){applySidebarState(false);setGroupOpen(wrap,true);return}setGroupOpen(wrap,!wrap.classList.contains('open'))};
  wrap.append(trigger,panel);nav.appendChild(wrap);
}

// Execution aggregates are read-only projections of production records.
const operationAggregateGuard=new MutationObserver(()=>{
  const form=document.getElementById('poOpForm');
  if(!form)return;
  for(const name of ['done_qty','defect_qty','rework_qty','status']){
    const control=form.elements.namedItem(name);
    if(control){control.disabled=true;control.title='Tự động tổng hợp từ phiên làm việc và đối soát dữ liệu';}
  }
});
operationAggregateGuard.observe(document.body,{childList:true,subtree:true});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMobileSidebar()});
// ?noauto=1: a deliberate logout must land on the real login form, not
// bounce straight back in via auto-login (AUTOLOGIN task, 2026-09-04).
document.getElementById('logout').onclick=async()=>{await fetch('/api/auth/logout',{method:'POST'});location.href='/login?noauto=1'};
// Page renderers contributed by pages/*.js. Registered before use because
// app.js is loaded ahead of every pages/*.js script (see app.html).
const PAGE_RENDERERS={};
window.registerPage=(id,render)=>{PAGE_RENDERERS[id]=render};
function setActive(btn){document.body.dataset.page=btn?.dataset?.page||'';document.querySelectorAll('.nav-item,.sidebar-sub-item,.sidebar-group-trigger').forEach(x=>x.classList.remove('active'));document.querySelectorAll('.sidebar-group').forEach(x=>x.classList.remove('has-active'));if(btn){btn.classList.add('active');const group=btn.closest('.sidebar-group');if(group){group.classList.add('has-active');setGroupOpen(group,true);group.querySelector('.sidebar-group-trigger')?.classList.add('active')}}}
async function openPage(id,btn,{historyMode='push'}={}){if(canonicalNav)id=canonicalNav.renderTarget(id,canOpenPage);if(!canOpenPage(id)){content.innerHTML='<div class="empty danger"><b>Không có quyền truy cập</b><span>Liên hệ Admin để được cấp quyền cho màn hình này.</span></div>';return}if(document.body.dataset.page==='templates'&&id!=='templates'&&templateUi?.dirty&&!confirm('Template có thay đổi chưa lưu. Rời màn hình và bỏ thay đổi?'))return;
  // Every top-level page gets a stable `?page=` URL from this single place
  // (was previously only set ad hoc by a few sidebar sub-items), so Back/
  // Forward and refresh/deep-link work the same for every screen. `historyMode`
  // lets callers opt out: 'none' from the popstate handler below (the URL
  // already changed -- don't push again), 'replace' for boot/normalize. A
  // re-open of the page already named in the URL (CRUD save/delete calling
  // openPage(sameId) to refresh in place, clicking a nav item you're already
  // on) auto-downgrades to replaceState so Back never has to click through a
  // pile of identical entries.
  // BƯỚC VÀO Dashboard = xem HÔM NAY. setPageUrl() chỉ ghi đè `page=`, nên
  // `date=` của lần xem trước sống sót qua mọi màn khác và quay lại y nguyên:
  // chọn 01/09 -> sang Template -> bấm Dashboard, URL vẫn còn date=2026-09-01
  // và người dùng nhìn số liệu ngày cũ tưởng hệ thống hỏng. Bỏ nó đi ngay
  // trước khi đẩy URL mới, để renderDashboard() rơi về todayHcm().
  //
  // CHỈ với 'push' -- tức người dùng thực sự bấm vào Dashboard. 'replace' là
  // lúc khởi động/chuẩn hoá URL (F5 và link dán tay đi đường này), 'none' là
  // Back/Forward: cả hai phải giữ nguyên ngày trong URL, nếu không thì deep
  // link và nút Back mất tác dụng. Đang ở trong Dashboard mà tự đổi ngày cũng
  // không đụng tới: chỗ đó chỉ replaceState rồi load() lại, không gọi
  // openPage. Chỉ `date` bị xoá -- `tab` và `po_id` không phụ thuộc ngày nên
  // giữ nguyên hành vi cũ.
  if(historyMode==='push'&&id==='dashboard')AppNav.setQuery({date:null});
  if(historyMode!=='none'){const samePage=new URLSearchParams(location.search).get('page')===id;AppNav.setPageUrl(id,{replace:historyMode==='replace'||samePage});if(canonicalNav)canonicalNav.syncUrl(id)}
  // Rời màn = mọi request ĐỌC của màn cũ trở nên vô nghĩa. Bỏ chúng NGAY,
  // trước khi màn mới bắt đầu vẽ: một phản hồi về muộn chỉ còn hai khả năng,
  // vẽ đè lên màn mới hoặc dựng khối lỗi cho màn người dùng đã rời khỏi --
  // và cái thứ hai đúng là "thỉnh thoảng hiện lỗi ngẫu nhiên ở màn không
  // liên quan". api() gắn nhóm huỷ = body.dataset.page, nên chỗ này biết
  // chính xác phải bỏ những gì mà không màn nào phải tự khai báo.
  const leavingPage=document.body.dataset.page;
  if(leavingPage&&leavingPage!==id)MFNet.abortGroup(leavingPage);
  // Các callback "online trở lại thì tự nạp lại" thuộc về màn cũ.
  MFNet.clearReconnect();
  if(canonicalNav){setActive(canonicalNav.activeButton(id));canonicalNav.afterActive(id)}
  else setActive(btn||document.querySelector(`[data-page="${id}"]`));
  // Pages that live in their own pages/*.js file register here instead of
  // monkey-patching openPage. Two of them used to do exactly that
  // (`const prev=openPage; openPage=(id,btn)=>...`), which silently dropped
  // this function's third argument and skipped the `?page=` sync above --
  // so Production Trace and Báo cáo năng suất had no URL of their own at
  // all, the very gap the rest of this function exists to close.
  if(PAGE_RENDERERS[id])return PAGE_RENDERERS[id]();
  if(id==='overview')return renderOverview();if(id==='dashboard')return renderDashboard();if(id==='production-schedule')return renderProductionSchedule();if(id==='session-management')return renderSessionManagement();if(id==='session-exceptions')return renderSessionExceptions();if(id==='templates')return renderTemplates();if(id==='production-orders')return renderProductionOrders();if(id==='employees')return renderEmployees();if(id==='qr-print')return renderQrPrintCenter();if(id==='equipment')return renderEquipment();if(resources[id])return renderResource(id);if(id==='sessions')return renderSimple('Phiên làm việc','/api/work-sessions');if(id==='qc')return renderSimple('QC Inspections','/api/qc/inspections');if(id==='kiosk-events')return renderSimple('Kiosk Events','/api/kiosk-events');if(id==='notifications')return renderSimple('Thông báo','/api/notifications');if(id==='audit')return renderSimple('Audit Logs','/api/audit-logs');if(id==='kpi-employees')return renderSimple('KPI nhân viên','/api/kpi/employees');if(id==='users')return renderUsers();if(id==='working-calendar')return renderWorkingCalendar();if(id==='monitoring')return renderMonitoring();if(id==='kiosk-management')return renderKioskManagement();if(id==='system-logs')return renderSystemLogs();if(id==='business-audit')return renderBusinessAudit();if(id==='tutorials')return renderTutorials();if(id==='system-overview')return renderSystemOverview();if(id==='system-errors')return renderSystemErrors();if(id==='system-logs-it')return renderSystemLogsIT();if(id==='system-services')return renderSystemServices();if(id==='system-diagnostics')return renderSystemDiagnostics();if(id==='system-audit')return renderSystemAudit();
  // Không nhánh nào khớp. Trước đây hàm này rơi ra ngoài mà không vẽ gì --
  // màn hình trắng trơn, không thông báo, không lỗi. Đó là thứ đường
  // ?page=esp-ota để lại sau khi gỡ nhánh chết của nó: đổi một
  // ReferenceError thành một khoảng trống im lặng, chưa khá hơn là bao.
  //
  // Một route không tồn tại phải NÓI RA điều đó. Người gõ nhầm URL, hay bấm
  // một link cũ trong bookmark, cần biết mình đang ở đâu và đi tiếp thế nào.
  title.textContent='Không tìm thấy trang';
  subtitle.textContent='';
  content.innerHTML=`<div class="page-shell"><div class="empty">`
    +`<b>Không có màn hình "${esc(id)}"</b>`
    +`<span>Đường dẫn này có thể đã đổi hoặc tính năng đã được gỡ. `
    +`Chọn một mục ở menu bên trái để tiếp tục.</span></div></div>`;
  document.body.dataset.page=id}
// Browser Back/Forward across top-level pages: openPage() is the only place
// that pushes a `page=` history entry, so a popstate here just means the URL
// now names a different screen -- render it without pushing yet another
// entry (historyMode:'none'). A same-page pop (an overlay's own
// session=/kiosk=/exception= param closing via ui.js's own popstate handler,
// or a same-page filter/tab tweak that only ever used replaceState) is left
// alone: re-running openPage for the page you're already on would blow away
// whatever's on screen for no reason.
window.addEventListener('popstate',()=>{
  const params=new URLSearchParams(location.search);
  const id=canonicalNav?canonicalNav.resolveLocation(params,canOpenPage).page:(params.get('page')||'overview');
  if(id===document.body.dataset.page){
    // Cùng trang, nhưng một màn con có thể vừa mở ra hoặc vừa đóng lại. Không
    // xử lý ở đây thì Back từ chi tiết PO chẳng làm gì cả (URL đổi, màn hình
    // đứng yên) -- hoặc tệ hơn, nhảy thẳng qua trang khác.
    if(id==='production-orders'){
      const po=params.get('po_id'),showing=window.poDetail&&window.poDetail.po&&window.poDetail.po.id;
      if(po&&Number(po)!==Number(showing))return void openProductionOrder(Number(po),{pushNav:false,pushUrl:false});
      if(!po&&showing)return void renderProductionOrders();
    }
    if(id==='users'&&!params.get('roles')&&document.getElementById('rbacBack'))return void renderUsers();
    return;
  }
  AppNav.reset();AppNav.clearReturnContext();
  openPage(id,document.querySelector(`[data-page="${id}"]`),{historyMode:'none'});
});
const BA_CATEGORIES=[['','Tất cả'],['session','Phiên làm việc'],['quantity','Sản lượng'],['po','PO'],['operation','Công đoạn'],
  ['calendar','Lịch làm việc'],['employee','Nhân viên'],['exception','Xử lý bất thường'],['admin','Quản trị']];
const baState={category:'',itemsById:{}};
function baChangeRowHtml(c){
  if(c.type==='complex')return `<div class="ba-change-row"><b>${esc(c.label)}</b><span>(xem trong Thông tin kỹ thuật)</span></div>`;
  const old=c.type==='datetime'?fmt(c.old):(c.old===''||c.old==null?'—':c.old);
  const now=c.type==='datetime'?fmt(c.new):(c.new===''||c.new==null?'—':c.new);
  return `<div class="ba-change-row"><b>${esc(c.label)}</b><span>${esc(String(old))}</span><span class="ba-arrow">→</span><span>${esc(String(now))}</span></div>`;
}
function baContextHtml(ctx){
  if(!ctx)return '';
  const parts=[];
  if(ctx.employee)parts.push(`${esc(ctx.employee.name)}${ctx.employee.employee_no?` (${esc(ctx.employee.employee_no)})`:''}`);
  if(ctx.operation)parts.push(esc(ctx.operation.name||ctx.operation.code));
  if(ctx.station)parts.push(esc(ctx.station.name||ctx.station.code));
  return parts.length?`<p class="ba-context">${parts.map(p=>`<span>${p}</span>`).join('')}</p>`:'';
}
function auditCardHtml(x){
  const p=x.presentation||{};
  const changes=p.changes||[],extra=p.extra||[];
  const preview=changes.slice(0,3).map(baChangeRowHtml).join('');
  const more=Math.max(changes.length-3,0);
  const affected=(p.affected_sessions||[]).length>1?`<p class="ba-affected">${p.affected_sessions.length} phiên làm việc: ${p.affected_sessions.slice(0,6).map(s=>`#${esc(s.session_id)}`).join(', ')}${p.affected_sessions.length>6?'…':''}</p>`:'';
  return `<article class="ba-card" data-audit-id="${x.id}">
    <div class="ba-card-head"><time>${fmt(x.created_at)}</time><span class="ba-action-badge cat-${esc(p.category||'admin')}">${esc(p.title||x.action)}</span></div>
    <p class="ba-summary">${esc(p.summary||x.action)}</p>
    ${baContextHtml(p.context)}
    ${changes.length?`<div class="ba-changes-preview">${preview}${more?`<span class="ba-more">+${more} thay đổi khác</span>`:''}</div>`:''}
    ${extra.length?`<div class="ba-extra">${extra.map(e=>`<span><b>${esc(e.label)}:</b> ${esc(String(e.value??'—'))}</span>`).join('')}</div>`:''}
    ${affected}
    ${p.reason?`<p class="ba-reason">Lý do: ${esc(p.reason)}</p>`:''}
    <div class="ba-card-actions">${p.session_id?`<button class="btn mini" data-open-session="${p.session_id}">Xem phiên làm việc</button>`:''}<button class="btn mini" data-open-audit="${x.id}">Chi tiết thay đổi</button></div>
  </article>`;
}
function baTechnicalHtml(x){
  const rows=[
    {label:'action',value:esc(x.action)},
    {label:'entity_type',value:esc(x.entity_type||'—')},
    {label:'entity_id',value:esc(x.entity_id||'—')},
    {label:'correlation_id',value:esc(x.correlation_id||'—')},
    {label:'source',value:esc(x.source||'—')},
    {label:'created_at (raw)',value:esc(x.created_at)},
  ];
  for(const key of ['details_json','before_json','after_json']){
    const val=x[key];
    if(val&&Object.keys(val).length)rows.push({label:key,value:`<pre class="ba-raw">${esc(JSON.stringify(val,null,2))}</pre>`,wide:true});
  }
  return `<div class="drawer-tech"><details><summary>Thông tin kỹ thuật</summary>${kvGrid(rows)}</details></div>`;
}
function openAuditDrawer(id){
  const x=baState.itemsById[id];if(!x)return;
  const p=x.presentation||{};
  const generalRows=[
    {label:'Người thực hiện',value:esc(x.actor_username||'Hệ thống')},
    {label:'Thời gian',value:esc(fmt(x.created_at))},
  ];
  if(p.context?.employee)generalRows.push({label:'Nhân viên',value:esc(`${p.context.employee.name}${p.context.employee.employee_no?' · '+p.context.employee.employee_no:''}`)});
  if(p.context?.operation)generalRows.push({label:'Công đoạn',value:esc(`${p.context.operation.code?p.context.operation.code+' · ':''}${p.context.operation.name}`)});
  if(p.context?.station)generalRows.push({label:'Trạm',value:esc(p.context.station.name||p.context.station.code)});
  const changesSection=(p.changes||[]).length
    ?`<section class="drawer-section"><h3>Thay đổi</h3>${kvGrid(p.changes.map(c=>{
        const old=c.type==='datetime'?fmt(c.old):(c.old===''||c.old==null?'—':c.old);
        const now=c.type==='datetime'?fmt(c.new):(c.new===''||c.new==null?'—':c.new);
        return {label:c.label,value:c.type==='complex'?'<em>(xem Thông tin kỹ thuật)</em>':`${esc(String(old))} <span class="ba-arrow">→</span> ${esc(String(now))}`};
      }))}</section>`
    :(p.no_change_note?`<section class="drawer-section"><h3>Thay đổi</h3><p class="drawer-empty">${esc(p.no_change_note)}</p></section>`:'');
  const extraSection=(p.extra||[]).length?`<section class="drawer-section"><h3>Chi tiết</h3>${kvGrid(p.extra.map(e=>({label:e.label,value:esc(String(e.value??'—'))})))}</section>`:'';
  const shiftsSection=p.shifts?`<section class="drawer-section"><h3>Ca làm việc</h3>${kvGrid(p.shifts.map(s=>({label:s.name||s.code,value:esc(s.span||'—')+(s.active===false?' · Ngừng áp dụng':'')})))}</section>`:'';
  const affectedSection=(p.affected_sessions||[]).length>1?`<section class="drawer-section"><h3>Phiên làm việc bị ảnh hưởng (${p.affected_sessions.length})</h3>${kvGrid(p.affected_sessions.map(s=>({label:`Phiên làm việc #${s.session_id}`,value:esc([s.employee?.name,s.operation?.name].filter(Boolean).join(' · ')||'—')})))}</section>`:'';
  const reasonSection=p.reason?`<section class="drawer-section"><h3>Lý do</h3><p>${esc(p.reason)}</p></section>`:'';
  const drawer=MFUI.openDrawer({id:'auditDetail',size:'LG',title:p.title||x.action,subtitle:fmt(x.created_at),
    content:`<section class="drawer-section"><h3>Thông tin chung</h3>${kvGrid(generalRows)}</section>
      ${changesSection}${extraSection}${shiftsSection}${affectedSection}${reasonSection}
      <section class="drawer-section"><h3>Nguồn</h3>${kvGrid([{label:'Nguồn ghi nhận',value:esc(x.source||'mesflow.web')}])}</section>
      <section class="drawer-section">${baTechnicalHtml(x)}</section>`,
    footer:p.session_id?'<button class="btn primary" id="baDrawerOpenSession">Xem phiên làm việc</button>':'',
  });
  drawer.footer?.querySelector('#baDrawerOpenSession')?.addEventListener('click',()=>window.SessionDetailDrawer?.open(p.session_id));
}
async function renderBusinessAudit(){
  title.textContent='Nhật ký nghiệp vụ';subtitle.textContent='Ai đã làm gì, với đối tượng nào, khi nào, thay đổi gì và tại sao';
  baState.category='';
  content.innerHTML=`<div class="page-shell">
   ${MFUI.filterBar({content:`<div class="ba-categories" role="group" aria-label="Loại nghiệp vụ">${BA_CATEGORIES.map(([v,l],i)=>`<button type="button" class="ba-chip${i===0?' active':''}" data-cat="${v}">${esc(l)}</button>`).join('')}</div><label><span>Từ ngày</span><input type="date" id="baFrom"></label><label><span>Đến ngày</span><input type="date" id="baTo"></label><label><span>Người thực hiện</span><input id="baActor" placeholder="username"></label><details class="ba-advanced"><summary>Bộ lọc nâng cao</summary><div class="ba-advanced-fields"><label><span>Loại đối tượng</span><input id="baEntityType" placeholder="work_session, operation..."></label><label><span>ID đối tượng</span><input id="baEntityId"></label><label><span>Mã hành động</span><input id="baAction" placeholder="SESSION_EDIT..."></label></div></details>`,actions:'<button class="btn primary" id="baSearch">Lọc</button>'})}
   <section class="content-panel"><div class="content-panel-head"><div><h3>Nhật ký theo bộ lọc</h3><p id="baCount" aria-live="polite">Đang tải…</p></div></div><div class="content-panel-body ba-list" id="baList"></div></section>
  </div>`;
  const load=async()=>{
    const params=new URLSearchParams();
    if(baState.category)params.set('category',baState.category);
    if(baFrom.value)params.set('date_from',baFrom.value);
    if(baTo.value)params.set('date_to',baTo.value+' 23:59:59');
    if(baActor.value.trim())params.set('actor',baActor.value.trim());
    if(baEntityType.value.trim())params.set('entity_type',baEntityType.value.trim());
    if(baEntityId.value.trim())params.set('entity_id',baEntityId.value.trim());
    if(baAction.value.trim())params.set('action',baAction.value.trim());
    const d=await api(`/api/audit-logs?${params.toString()}`);
    baState.itemsById={};
    for(const x of (d.items||[]))baState.itemsById[x.id]=x;
    baList.innerHTML=(d.items||[]).map(auditCardHtml).join('')||'<div class="empty">Không có bản ghi phù hợp.</div>';
    document.getElementById('baCount').textContent=`${(d.items||[]).length} bản ghi phù hợp`;
    baList.querySelectorAll('[data-open-audit]').forEach(b=>b.onclick=()=>openAuditDrawer(Number(b.dataset.openAudit)));
    baList.querySelectorAll('[data-open-session]').forEach(b=>b.onclick=()=>window.SessionDetailDrawer?.open(Number(b.dataset.openSession)));
  };
  content.querySelectorAll('.ba-chip').forEach(chip=>chip.onclick=()=>{
    content.querySelectorAll('.ba-chip').forEach(c=>c.classList.remove('active'));
    chip.classList.add('active');baState.category=chip.dataset.cat;load();
  });
  baSearch.onclick=load;
  await load();
}
let dashboardTimer=null;
// Khối nhận dạng của MỘT thẻ Operation, ba dòng có nhãn:
//
//     HÀN ROBOT
//     Operation: 6126-KM-349170-204-OP01
//     Part: KM-349170-204 · PO: 6126
//
// Vì sao có nhãn: một PO nhiều Part, và cùng một công đoạn trên các Part khác
// nhau mang ĐÚNG một cái tên. Hai thẻ "HÀN ROBOT" cạnh nhau đọc như dữ liệu bị
// nhân đôi. Đo được trên TEST: op 2416 (part KM-349170-204) và op 2418 (part
// KM-367170-204), cùng tên, cùng PO 6126, KHÔNG trùng lặp -- đã đối chiếu
// bằng truy vấn: 0 mã Operation trùng, 0 Part trùng trong PO, 0 bản sao.
//
// Mã và Part vốn đã hiện sẵn nhưng không có nhãn, nên người mới không đọc ra
// dòng thứ hai là cái gì. Thêm nhãn, KHÔNG đổi dữ liệu và không đổi grouping
// (Dashboard gom theo o.id -- xem analytics.py, `GROUP BY o.id`).
//
// Tên Part không nằm trên mặt thẻ theo đúng format đã chốt, nhưng được giữ ở
// title= để vẫn tra được ("Cung nhỏ" / "Cung lớn" là thứ phân biệt nhanh nhất
// với người trong xưởng).
const opMetaHtml=x=>`<span class="op-identity-key">Part:</span> ${esc(x.part_code||'—')}`
  +` · <span class="op-identity-key">PO:</span> ${esc(x.po_code||'—')}`;
const opTooltip=x=>[MFUI.opIdentityText({name:x.operation_name,code:x.operation_code}),
  x.part_code?`Part: ${x.part_code}${x.part_name?` — ${x.part_name}`:''}`:'',
  x.po_code?`PO: ${x.po_code}`:''].filter(Boolean).join(' · ');
// Mở/đóng danh sách phiên, khoá theo (nhân viên, Operation).
//
// Ở MODULE chứ không trong hàm vẽ: Dashboard tự vẽ lại mỗi 10 giây, và một
// trạng thái nằm trong hàm vẽ sẽ bị đặt lại mỗi nhịp -- người đang đọc chi
// tiết một Operation thấy nó tự đóng sập lại. Đây cũng là lý do nút dùng uỷ
// quyền sự kiện thay vì gán onclick sau mỗi lần vẽ.
const dailyOpExpanded=new Set();
document.addEventListener('click',ev=>{
  const btn=ev.target.closest?.('[data-op-toggle]');
  if(!btn)return;
  const key=btn.dataset.opToggle;
  const open=!dailyOpExpanded.has(key);
  if(open)dailyOpExpanded.add(key);else dailyOpExpanded.delete(key);
  btn.setAttribute('aria-expanded',open?'true':'false');
  const item=btn.closest('.emp-op-item');
  if(item){
    item.classList.toggle('open',open);
    const kids=item.querySelector('.emp-op-sessions');
    if(kids)kids.hidden=!open;
  }
});
const opCardIdentity=x=>MFUI.opIdentity({
  name:x.operation_name, code:x.operation_code, codeLabel:'Operation',
  tooltip:opTooltip(x), metaHtml:opMetaHtml(x),
});
const siteToday=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
async function renderDashboard(){
  if(dashboardTimer){clearInterval(dashboardTimer);dashboardTimer=null}
  if(timelineScaleObserver){timelineScaleObserver.disconnect();timelineScaleObserver=null}
  title.textContent='Dashboard theo ngày';subtitle.textContent='Theo dõi toàn bộ sản lượng, nhân lực và tình trạng sản xuất trong ngày làm việc.';
  const todayHcm=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  const shiftResponse=await api('/api/settings/work-shifts');
  const workShifts=(shiftResponse.items||[]).filter(x=>x.active!==false);
  if(!workShifts.length)throw new Error('Chưa cấu hình ca làm việc');
  const selectedShift=id=>workShifts.find(x=>Number(x.id)===Number(id))||workShifts[0];
  const hcmNowParts=()=>{const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(new Date());const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));return {date:`${p.year}-${p.month}-${p.day}`,minute:Number(p.hour)%24*60+Number(p.minute)}};
  const clockMinute=v=>{const [h,m]=String(v||'00:00').split(':').map(Number);return h*60+m};
  const previousDate=date=>{const d=new Date(`${date}T12:00:00+07:00`);d.setDate(d.getDate()-1);return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(d)};
  const currentShiftContext=()=>{const now=hcmNowParts();for(const shift of workShifts){const start=clockMinute(shift.anchor_start),end=clockMinute(shift.anchor_end);if(shift.cross_midnight||end<=start){if(now.minute>=start)return {shift,date:now.date,active:true};if(now.minute<end)return {shift,date:previousDate(now.date),active:true};}else if(now.minute>=start&&now.minute<end)return {shift,date:now.date,active:true};}return {shift:workShifts[0],date:now.date,active:false};};
  // Deep link / refresh / Back-Forward state: date=YYYY-MM-DD and
  // tab=overview|people|output live in the URL (same query-param convention
  // Session Management already uses), read once at render start. No shift/ca
  // param -- this dashboard only ever filters by date now.
  const dashQuery=new URLSearchParams(location.search);
  const dashboardTabIds=['overview','people','output'];
  const initialDashboardTab=dashboardTabIds.includes(dashQuery.get('tab'))?dashQuery.get('tab'):'overview';
  const initialDashboardDate=/^\d{4}-\d{2}-\d{2}$/.test(dashQuery.get('date')||'')?dashQuery.get('date'):todayHcm();
  // "" = Tất cả PO. Dashboard là màn phân tích tổng hợp nên mặc định vẫn là tất
  // cả; Kiosk thì ngược lại, luôn phải có đúng một PO (REQ-KIOSK-010).
  const initialDashboardPo=/^\d+$/.test(dashQuery.get('po_id')||'')?dashQuery.get('po_id'):'';
  const dashTabActive=t=>t===initialDashboardTab;
  const currentCtx={date:initialDashboardDate};
  const shiftReference=workShifts.map(x=>`${esc(x.name)} · ${esc(x.anchor_start)}–${esc(x.anchor_end)}`).join(' &nbsp;·&nbsp; ');
  const dayView={id:'CALENDAR_DAY',target_minutes:480,intervals:[]};
  content.innerHTML=`<div class="page-shell">
  ${MFUI.filterBar({content:`<label class="daily-date-picker"><span>Ngày làm việc</span><input type="date" id="dailyDate" value="${currentCtx.date}"></label><label class="daily-po-picker"><span>Production Order</span><select id="dailyPo"><option value="">Tất cả PO</option></select><small class="daily-po-note" id="dailyPoNote"></small></label><span class="daily-shift-reference"><b>Phạm vi dữ liệu</b><span>Toàn bộ ngày đã chọn · không lọc theo ca</span><small>${shiftReference||'Ca ngày · 07:30–17:00 · Ca tối · 18:00–00:00'}</small></span>`,actions:'<button class="btn daily-kiosk-button" id="dailyOpenKiosk" type="button">Mở màn hình lớn</button><button class="btn daily-list-button" id="dailyOpenAll">Danh sách Operation</button><button class="btn primary daily-refresh" id="dailyRefresh"><i aria-hidden="true"></i>Làm mới dữ liệu</button>'})}
  <section class="daily-kpis" id="dailyKpis" aria-live="polite"></section>
  <nav class="dashboard-tabs mf-tabs" role="tablist" aria-label="Nội dung Dashboard theo ngày"><button class="dashboard-tab mf-tab ${dashTabActive('overview')?'active':''}" type="button" role="tab" aria-selected="${dashTabActive('overview')}" data-dashboard-tab="overview">A · Tổng quan Operation</button><button class="dashboard-tab mf-tab ${dashTabActive('people')?'active':''}" type="button" role="tab" aria-selected="${dashTabActive('people')}" data-dashboard-tab="people">B · Nhân viên / phiên làm việc</button><button class="dashboard-tab mf-tab ${dashTabActive('output')?'active':''}" type="button" role="tab" aria-selected="${dashTabActive('output')}" data-dashboard-tab="output">C · Sản lượng &amp; Lỗi / chờ sửa</button></nav>
  <div class="dashboard-tab-pane ${dashTabActive('overview')?'active':''}" data-dashboard-pane="overview" role="tabpanel" ${dashTabActive('overview')?'':'hidden'}><section class="content-panel op-time-panel daily-section"><div class="content-panel-head"><div><h3>Tiến độ theo Operation</h3><p>Đối chiếu thời gian thực tế với định mức và sản lượng kế hoạch.</p></div><div class="content-panel-actions"><button class="btn" id="opTimeOpenAll">Xem danh sách Operation</button></div></div><div class="content-panel-body" id="opTimeProgress"></div></section></div>
  <div class="dashboard-tab-pane ${dashTabActive('people')?'active':''}" data-dashboard-pane="people" role="tabpanel" ${dashTabActive('people')?'':'hidden'}><section class="content-panel session-timeline-panel daily-section"><div class="content-panel-head"><div><h3>Ngày công theo nhân viên</h3><p>Xem thời gian làm và các phiên làm việc trong toàn bộ ngày đã chọn.</p></div><div class="content-panel-actions employee-timeline-actions"><label>Sắp xếp<select id="dailyEmployeeSort"><option value="start">Người bắt đầu sớm</option><option value="name">Tên nhân viên A → Z</option></select></label><span class="daily-live"><i></i>Đang cập nhật</span></div></div><div class="content-panel-body" id="sessionTimeline"></div></section><section class="content-panel daily-feed-panel daily-section"><div class="content-panel-head"><div><h3>Diễn biến trong ngày</h3><p>Các lần bắt đầu phiên làm việc và ghi nhận sản lượng, mới nhất trước.</p></div></div><div class="content-panel-body" id="dailyFeed"></div></section></div>
  <div class="dashboard-tab-pane ${dashTabActive('output')?'active':''}" data-dashboard-pane="output" role="tabpanel" ${dashTabActive('output')?'':'hidden'}><section class="content-panel daily-section"><div class="content-panel-head"><div><h3>Operation cần chú ý</h3><p>Ưu tiên Operation cần xử lý ngoại lệ, đang chạy hoặc vừa cập nhật trong ngày.</p></div><div class="content-panel-actions"><button class="btn" id="dailyOpenOperations">Xem tất cả Operation trong ngày</button></div></div><div class="content-panel-body" id="dailyAttention"></div></section></div>
</div>`;
  // Tab/date -> URL: replaceState (not push) so switching tabs or changing
  // the date keeps refresh/deep-link/Back-Forward correct without piling a
  // history entry onto every click -- the same replace-by-default convention
  // Session Management's syncSessionUrl() already uses for its own filters.
  // po_id đi cùng tab+date trong URL: refresh / Back-Forward / gửi link cho
  // người khác đều phải ra đúng một màn hình, không phải "đúng ngày nhưng nhầm PO".
  const syncDashboardUrl=()=>AppNav.setQuery({tab:content.querySelector('[data-dashboard-tab].active')?.dataset.dashboardTab||'overview',date:document.getElementById('dailyDate').value,po_id:document.getElementById('dailyPo').value||null});
  content.querySelectorAll('[data-dashboard-tab]').forEach(tab=>tab.onclick=()=>{content.querySelectorAll('[data-dashboard-tab]').forEach(x=>{const active=x===tab;x.classList.toggle('active',active);x.setAttribute('aria-selected',active?'true':'false')});content.querySelectorAll('[data-dashboard-pane]').forEach(p=>{const active=p.dataset.dashboardPane===tab.dataset.dashboardTab;p.classList.toggle('active',active);p.hidden=!active});syncDashboardUrl()});
  document.querySelector('.employee-timeline-actions')?.insertAdjacentHTML('beforeend','<span class="employee-session-status" id="dailySessionStatus" aria-live="polite"></span>');
  // Production/Operation overview UI fix: day_state now describes
  // operational/session state ONLY (RUNNING/NEEDS_REVIEW/UPDATED/IDLE) --
  // NG (defect) quantity is normal production data and must never surface
  // as a derived "Có lỗi" warning by itself (see analytics.py's
  // daily_progress()). NEEDS_REVIEW is a real actionable exception (an
  // auto-closed session nobody has confirmed the numbers for yet).
  const stateLabel=x=>({RUNNING:'Đang chạy',NEEDS_REVIEW:'Cần xử lý',UPDATED:'Đã cập nhật',IDLE:'Không có người đang làm'}[x]||x);
  // Mỗi Operation là một THẺ độc lập, không phải một hàng của bảng dài: tên là
  // chữ chính, mã/PO/Part là chữ phụ, trạng thái + session/thời gian nằm bên
  // phải, phần còn lại là các dữ kiện trong thân thẻ. Xem ui.css (.op-card) để
  // biết vì sao đổi khỏi bảng.
  const row=x=>{const state=String(x.day_state||'').toLowerCase();return `<article class="op-card${state?` is-${state}`:''}"><header class="op-card-head"><span class="op-card-identity">${opCardIdentity(x)}</span><span class="op-card-aside"><em class="daily-state ${state}">${esc(stateLabel(x.day_state))}</em><small>${x.session_count} phiên làm việc · ${x.open_session_count} đang mở</small><small>${fmt(x.last_report_at||x.last_started_at)}</small></span></header><div class="op-card-body"><div class="op-card-fact"><small>Nhân viên</small><b title="${esc(activeWorkersTitle(x))}">${activeWorkersLabel(x)}</b></div><div class="op-card-fact"><small>Sản lượng ngày</small><b>${MFUI.qtyLine({good:x.day_good_qty,defect:x.day_defect_qty,recorded:opOutputRecorded(x)})}</b><small>${opOutputRecorded(x)?'Đã chốt số':'Chưa có phiên làm việc nào chốt số'}</small></div></div></article>`};
  const hm=v=>new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(v));
  // Field report (2026-09-08): "3 giờ 20 phút" ate too much of a session
  // chip's fixed width, crowding out the qty info next to it -- "3g 20p"
  // says the same thing in about half the characters.
  const duration=sec=>{sec=Math.max(0,Number(sec||0));const h=Math.floor(sec/3600),m=Math.floor((sec%3600)/60);return h?`${h}g ${m}p`:`${m}p`};
  const timeline=(sessions,date,view=dayView)=>{
    if(!sessions.length)return '<div class="control-clear-state"><b>Chưa có dữ liệu ngày công</b><span>Khi nhân viên bắt đầu phiên làm việc, ngày công sẽ xuất hiện tại đây.</span></div>';
    const baseStart=new Date(`${date}T00:00:00+07:00`).getTime();
    const cfg=view,target=Number(cfg.target_minutes||480)*60;
    const atMinute=m=>baseStart+Number(m)*60000;
    const intervals=(cfg.intervals||[]).slice().sort((a,b)=>Number(a.sort_order||0)-Number(b.sort_order||0));
    const workWindows=intervals.filter(x=>x.interval_type==='WORK').map(x=>[atMinute(x.start_minute),atMinute(x.end_minute)]);
    if(!intervals.length)return '<div class="empty danger">Chưa tải được lịch làm việc.</div>';
    const breaks=intervals.filter(x=>x.interval_type==='BREAK').map(x=>[atMinute(x.start_minute),atMinute(x.end_minute),x.label||'Nghỉ giữa ca']);
    const viewStart=atMinute(Math.max(0,Math.min(...intervals.map(x=>Number(x.start_minute)))-60));
    const viewEnd=atMinute(Math.max(...intervals.map(x=>Number(x.end_minute)))+60);
    const shiftEnd=workWindows.length?workWindows[workWindows.length-1][1]:atMinute(1440);
    const isLiveShift=date===todayHcm();
    const now=isLiveShift?Date.now():shiftEnd;
    const pct=t=>Math.max(0,Math.min(100,(t-viewStart)/(viewEnd-viewStart)*100));
    const splitWork=(x)=>{
      const rawStart=Math.max(new Date(x.started_at).getTime(),viewStart);
      let rawEnd=x.session_status==='OPEN'?now:new Date(x.ended_at||x.effective_end_at||now).getTime();
      rawEnd=Math.min(rawEnd,shiftEnd,viewEnd);
      const pieces=[];
      for(const [a,b] of workWindows){const left=Math.max(rawStart,a),right=Math.min(rawEnd,b);if(right>left)pieces.push([left,right]);}
      return pieces;
    };
    const groups=new Map();
    for(const x of sessions){
      const key=String(x.employee_id||x.employee_code||x.employee_name);
      if(!groups.has(key))groups.set(key,{employee_id:x.employee_id,employee_code:x.employee_code,employee_name:x.employee_name,sessions:[],seconds:0,good:0,bad:0,open:0,recorded:0});
      const g=groups.get(key);g.sessions.push(x);g.good+=Number(x.good_qty||0);g.bad+=Number(x.defect_qty||0);if(mfOutputRecorded(x))g.recorded++;if(x.session_status==='OPEN')g.open++;
      g.seconds+=splitWork(x).reduce((n,[a,b])=>n+(b-a)/1000,0);
    }
    const sortMode=document.getElementById('dailyEmployeeSort')?.value||'start';
    const firstStart=g=>Math.min(...g.sessions.map(x=>new Date(x.started_at).getTime()).filter(Number.isFinite));
    const workers=[...groups.values()].sort((a,b)=>sortMode==='name'
      ? String(a.employee_name||'').localeCompare(String(b.employee_name||''),'vi',{sensitivity:'base'})||firstStart(a)-firstStart(b)
      : firstStart(a)-firstStart(b)||String(a.employee_name||'').localeCompare(String(b.employee_name||''),'vi',{sensitivity:'base'}));
    const palette=['p1','p2','p3','p4','p5','p6'];
    // PHÂN TẦNG khi hai việc chạy chồng giờ.
    //
    // Từ migration 0054 một người giữ được nhiều session OPEN trên các Operation
    // KHÁC nhau, nên hai đoạn của cùng một hàng có thể phủ lên nhau. Trước đây
    // điều đó bất khả thi nên mọi đoạn dùng chung một top/height, và đoạn vẽ sau
    // che mất đoạn vẽ trước -- người xem thấy ÍT việc hơn thực tế, đúng kiểu sai
    // mà không ai phát hiện ra.
    //
    // Xếp tham lam: mỗi việc rơi vào tầng trống đầu tiên. Không chồng thì tất cả
    // nằm tầng 0 và hàng trông y hệt trước -- ca làm bình thường không đổi một
    // pixel. THỜI LƯỢNG KHÔNG BỊ ĐỘNG TỚI: đây thuần là chuyện chỗ vẽ, mỗi
    // session vẫn giữ nguyên giờ của nó (không hợp, không trừ phần chồng lấn).
    const assignLanes=(ordered)=>{
      const laneEnds=[],lanes=[];
      for(const x of ordered){
        const start=new Date(x.started_at).getTime();
        const end=x.session_status==='OPEN'?Math.min(now,shiftEnd):new Date(x.ended_at||x.effective_end_at||start).getTime();
        let lane=laneEnds.findIndex(e=>e<=start);
        if(lane<0){lane=laneEnds.length;laneEnds.push(end)}else laneEnds[lane]=Math.max(laneEnds[lane],end);
        lanes.push(lane);
      }
      return lanes;
    };
    const gapBlocks=(ordered)=>{
      const blocks=[];
      for(let i=1;i<ordered.length;i++){
        const prev=ordered[i-1],cur=ordered[i];
        const prevEnd=prev.session_status==='OPEN'?Math.min(now,shiftEnd):new Date(prev.ended_at||prev.effective_end_at||prev.started_at).getTime();
        const curStart=new Date(cur.started_at).getTime();
        let gapStart=prevEnd,gapEnd=curStart;
        if(gapEnd<=gapStart)continue;
        for(const [a,b] of workWindows){const left=Math.max(gapStart,a),right=Math.min(gapEnd,b);if(right-left>=15*60000)blocks.push([left,right,right-left>=45*60000]);}
      }
      return blocks;
    };
    // --- Thang giờ của timeline ------------------------------------------
    //
    // Bản cũ chỉ lấy mốc từ BIÊN các khoảng ca. Với Dashboard theo ngày
    // (dayView = một khoảng WORK 0..1440) ra đúng ba mốc [0, 1440, 1500], rồi
    // dán nhãn bằng `minute%1440`: mốc 1440 in ra "00:00" y hệt mốc 0, nằm ở
    // 96%, còn 1500 ("01:00") ở 100%. Hai nhãn chồng lên nhau ở mép phải và
    // một trong hai còn là nhãn sai -- đúng lỗi người dùng báo, và nó không
    // phụ thuộc dữ liệu nên xuất hiện ở MỌI ngày.
    //
    // Nay dựng mốc theo GIỜ TRÒN trong khoảng nhìn, cộng biên các khoảng ca
    // (vào/ra/nghỉ là ranh giới nghiệp vụ, không rơi đúng giờ tròn). Hiện bao
    // nhiêu nhãn là việc của layoutTimelineScale(), quyết định SAU khi đo bề
    // rộng thật -- không hardcode lề riêng cho 00:00/01:00.
    const viewStartMinute=Math.round((viewStart-baseStart)/60000);
    const viewEndMinute=Math.round((viewEnd-baseStart)/60000);
    const hourMarks=[];
    for(let m=Math.ceil(viewStartMinute/60)*60;m<=viewEndMinute;m+=60)hourMarks.push(m);
    const markMinutes=[...new Set([viewStartMinute,...hourMarks,
      ...intervals.flatMap(x=>[Number(x.start_minute),Number(x.end_minute)]),viewEndMinute])]
      .filter(m=>m>=viewStartMinute&&m<=viewEndMinute).sort((a,b)=>a-b);
    // Giờ KHÔNG quay vòng về 00:00 sau nửa đêm: ca kéo sang hôm sau đọc là
    // 24:00 / 25:00. Quay vòng thì hai mốc cách nhau 24 tiếng mang cùng một
    // nhãn trên cùng một thang -- chính là thứ vừa gây ra lỗi này.
    const scaleLabel=minute=>`${String(Math.floor(minute/60)).padStart(2,'0')}:${String(minute%60).padStart(2,'0')}`;
    const scaleMarks=markMinutes.map(minute=>({minute,label:scaleLabel(minute),left:pct(atMinute(minute))}));
    const scaleHtml=scaleMarks.map(m=>`<span class="shift-scale-mark" data-minute="${m.minute}" style="left:${m.left}%">${m.label}</span>`).join('');
    const gridHtml=scaleMarks.map(m=>`<i class="shift-grid-line" data-minute="${m.minute}" style="left:${m.left}%"></i>`).join('');
    // Field report (2026-09-08): each session chip only ever showed
    // time/duration/operation -- no product quantity, so cross-checking
    // "did this specific session's kiosk input actually land?" meant
    // digging into a different screen entirely. good_qty/defect_qty/
    // rework_qty are already returned per-session by daily_sessions() (see
    // analytics.py) -- just never rendered here. An OPEN session with no
    // report yet correctly shows "Đạt 0", not blank -- that IS real
    // information (nothing reported on it yet), not a missing value.
    // Field report (2026-09-08): a long real OP code (e.g.
    // "111-THAN-THUNG-R-04") could eat most of a chip's fixed width,
    // pushing the qty info that was JUST added to the far edge -- shown
    // in full is still available on hover (title=), the on-chip text just
    // needs to fit next to the number that matters more day to day.
    //
    // 2026-09-11: chỗ này mới là gốc của vấn đề, không phải độ dài mã. Chip
    // trước đây đọc ra "08:22 – Đang chạy · 5p · 111-THAN-THUNG… · Đạt —":
    // thứ chiếm chỗ ở giữa là MÃ, còn TÊN công đoạn -- thứ người trực xưởng
    // thực sự dùng để biết đang làm việc gì -- không có mặt trên chip, chỉ
    // nằm trong title=. Cắt ngắn mã chỉ làm nó bớt to chứ vẫn là chữ vô
    // nghĩa đứng giữa một dòng chật.
    //
    // Chip nay là một .op-identity compact hai dòng: TÊN ở trên, còn dòng
    // dưới giữ đúng phần metadata của timeline (giờ · trạng thái · thời
    // lượng · sản lượng). Mã KHÔNG lặp lại ở đây -- nó đã đứng ngay trên
    // cùng khối tổng hợp của nhân viên, và title= vẫn mang bản đầy đủ gồm
    // cả mã cho ai cần đối chiếu.
    // Nhãn IN TRÊN thanh gantt: chỗ ở đây tính bằng phần trăm bề rộng track,
    // có khi chỉ vài chục pixel. Vẫn ưu tiên TÊN (cắt còn đủ để nhận ra công
    // đoạn) chứ không phải mã; title= của thanh mang bản đầy đủ cả tên lẫn mã.
    const shortLabel=(s,max=18)=>{s=String(s||'');return s.length>max?s.slice(0,max-1)+'…':s};
    // MỘT ITEM = MỘT OPERATION, không phải một session.
    //
    // Bản trước liệt kê Operation ở trên rồi lại liệt kê từng session thành
    // chip ở dưới, nên một người làm 2 Operation x 1 session hiện ra BỐN dòng
    // cho đúng hai việc -- lớp trên và lớp dưới nói cùng một chuyện. Nay gom
    // theo Operation: mặc định số dòng đúng bằng số việc, session chỉ hiện khi
    // người dùng mở ra.
    //
    // Khoá gom là operation_id (fallback operation_code) chứ KHÔNG phải tên:
    // hai Part của cùng một PO dùng chung tên công đoạn ("HÀN ROBOT"), gom
    // theo tên là nhập hai việc khác nhau làm một -- đúng thứ cả hotfix nhãn
    // trước đó tồn tại để tránh.
    const opGroupList=(sessions,g)=>{
      const groups=new Map();
      for(const x of sessions){
        const key=String(x.operation_id??x.operation_code??x.operation_name??'?');
        if(!groups.has(key))groups.set(key,{key,head:x,items:[],good:0,bad:0,recorded:0,seconds:0,open:0});
        const gr=groups.get(key);
        gr.items.push(x);
        gr.good+=Number(x.good_qty||0); gr.bad+=Number(x.defect_qty||0);
        if(mfOutputRecorded(x))gr.recorded++;
        if(x.session_status==='OPEN')gr.open++;
        // Cộng đúng như trước: tổng thời lượng từng session, KHÔNG hợp khoảng.
        gr.seconds+=splitWork(x).reduce((n,[a,b])=>n+(b-a)/1000,0);
      }
      const list=[...groups.values()];
      if(!list.length)return '';
      return `<div class="emp-op-list">${list.map(gr=>{
        const x=gr.head, n=gr.items.length, multi=n>1;
        const stateKey=`${g.employee_id||g.employee_code||''}::${gr.key}`;
        const expanded=multi&&dailyOpExpanded.has(stateKey);
        const qty=MFUI.qtyLine({good:gr.good,defect:gr.bad,recorded:gr.recorded>0});
        const when=`${duration(gr.seconds)}${gr.open?' · đang chạy':''}`;
        // Nhận dạng dùng lại đúng helper đã deploy -- tên / Operation: / Part·PO.
        const ident=MFUI.opIdentity({
          name:x.operation_name,code:x.operation_code,codeLabel:'Operation',compact:true,
          tooltip:opTooltip(x),metaHtml:opMetaHtml(x),
        });
        // Chỉ Operation có từ HAI phiên mới có nút mở. Một phiên thì item chính
        // đã là toàn bộ thông tin -- thêm chevron ở đó là thêm một thứ để bấm
        // mà bấm xong không có gì mới.
        const toggle=multi
          ? `<button type="button" class="emp-op-toggle" data-op-toggle="${esc(stateKey)}" aria-expanded="${expanded?'true':'false'}"><span class="emp-op-count">${n} phiên</span><i aria-hidden="true"></i></button>`
          : '';
        const kids=multi?`<div class="emp-op-sessions"${expanded?'':' hidden'}>${gr.items.map(si=>{
            const open=si.session_status==='OPEN';
            const secs=splitWork(si).reduce((n2,[a,b])=>n2+(b-a)/1000,0);
            // Child KHÔNG lặp lại Operation/Part/PO -- parent ngay trên đã có.
            return `<div class="emp-op-session${open?' open':''}"><span class="emp-op-when">${hm(si.started_at)} – ${open?'Đang chạy':hm(si.ended_at||si.effective_end_at)}</span><span class="emp-op-dur">${duration(secs)}</span><span class="emp-op-qty">${MFUI.qtyLine({good:si.good_qty,defect:si.defect_qty,recorded:mfOutputRecorded(si)})}</span></div>`;
          }).join('')}</div>`:'';
        return `<div class="emp-op-item${gr.open?' running':''}${expanded?' open':''}"><div class="emp-op-head">${ident}<span class="emp-op-facts"><b>${when}</b><small>${qty}</small></span>${toggle}</div>${kids}</div>`;
      }).join('')}</div>`;
    };
    return `<div class="employee-day-legend"><span><i class="legend-session"></i>Phiên làm việc</span><span><i class="legend-gap"></i>Khoảng hở ≥15 phút</span><span><i class="legend-lunch"></i>${breaks.map(x=>x[2]).join(' · ')||'Không có giờ nghỉ'}</span><span><i class="legend-off"></i>Ngoài ca</span></div><div class="employee-day-head"><span>Nhân viên / ngày công</span><div class="employee-day-scale shift-scale">${scaleHtml}</div><span>Phiên làm việc / sản lượng</span></div><div class="employee-day-list">${workers.map(g=>{
      const ordered=g.sessions.slice().sort((a,b)=>new Date(a.started_at)-new Date(b.started_at));
      const percent=Math.min(100,Math.round(g.seconds/target*100)),remaining=Math.max(0,target-g.seconds),over=Math.max(0,g.seconds-target),ops=[...new Map(g.sessions.map(x=>[x.operation_id||x.operation_code,x])).values()];
      const staleOpen=g.sessions.some(x=>x.session_status==='OPEN'&&now>=shiftEnd);
      return `<article class="employee-day-row ${g.open?'open':''} ${g.seconds>=target?'complete':''} ${staleOpen?'stale-open':''}"><div class="employee-day-person"><b>${esc(g.employee_name||'—')}</b><small>${esc(g.employee_code||'')} · ${g.sessions.length} phiên làm việc${g.open?` · ${g.open} chưa đóng`:''}</small><div class="employee-day-progress"><i style="width:${percent}%"></i></div><strong>${duration(g.seconds)} / ${duration(target)}</strong><em>${over?`Vượt ${duration(over)}`:`Còn ${duration(remaining)}`}</em>${staleOpen?'<mark>Phiên làm việc mở quá cuối ca</mark>':''}</div><div class="employee-day-track-scroll" tabindex="0" role="region" aria-label="Timeline phiên làm việc trong ngày"><div class="employee-day-track shift-track"><div class="session-grid-lines">${gridHtml}</div><i class="shift-off before" style="left:${pct(viewStart)}%;width:${pct(workWindows.length?workWindows[0][0]:viewStart)-pct(viewStart)}%"></i>${breaks.map(([a,b,label])=>`<i class="shift-lunch" style="left:${pct(a)}%;width:${pct(b)-pct(a)}%"><span>${esc(label)}</span></i>`).join('')}<i class="shift-off after" style="left:${pct(shiftEnd)}%;width:${pct(viewEnd)-pct(shiftEnd)}%"><span>Hết ca</span></i>${gapBlocks(ordered).map(([a,b,long])=>`<i class="employee-gap ${long?'long':''}" style="left:${pct(a)}%;width:${Math.max(.5,pct(b)-pct(a))}%" title="Khoảng hở ${duration((b-a)/1000)}"></i>`).join('')}${(()=>{const lanes=assignLanes(ordered),laneCount=Math.max(1,...lanes.map(n=>n+1));
      // Một tầng: giữ nguyên top/height của CSS (không đặt inline) để hàng
      // không chồng trông y hệt bản trước. Nhiều tầng thì chia đều chiều cao
      // sẵn có, chừa 2px giữa các tầng.
      const H=24,G=2,h=laneCount>1?Math.max(6,Math.floor((H-(laneCount-1)*G)/laneCount)):0;
      return ordered.map((x,i)=>splitWork(x).map(([a,b],j)=>{const left=pct(a),width=Math.max(.35,pct(b)-pct(a)),tip=`${MFUI.opIdentityText({name:x.operation_name,code:x.operation_code})} · ${hm(new Date(a).toISOString())} – ${hm(new Date(b).toISOString())} · ${duration((b-a)/1000)}${x.session_status==='OPEN'?' · phiên làm việc chưa đóng':''}`,pos=laneCount>1?`;top:${9+lanes[i]*(h+G)}px;height:${h}px`:'';return `<i class="employee-session-segment ${palette[i%palette.length]} ${x.session_status==='OPEN'?'open':''}" style="left:${left}%;width:${width}%${pos}" title="${esc(tip)}"><span>${width>6&&(h===0||h>=12)?esc(shortLabel(x.operation_name||x.operation_code)):''}</span></i>`}).join('')).join('')})()}${isLiveShift&&now>=viewStart&&now<=viewEnd?`<i class="shift-now" style="left:${pct(now)}%"></i>`:''}</div></div><div class="employee-day-summary">${opGroupList(ordered,g)}</div></article>`;
    }).join('')}</div>`;
  };
  // Nhịp tự làm mới 10s ở cuối hàm này từng là nguồn "Failed to fetch" thấy
  // rõ nhất: một nhịp hỏng ghi đè cả timeline session đang đọc. Giờ chỉ lần
  // tải ĐẦU mới được vẽ lỗi -- xem MFUI.refreshError.
  let dailyLoaded=false;
  const load=async()=>{try{const date=document.getElementById('dailyDate').value,shiftId=dayView;const poId=document.getElementById('dailyPo').value;
    // Phạm vi PO đi xuống SERVER, không lọc lại ở đây: ba truy vấn của ngày đều
    // có LIMIT nên lọc phía trình duyệt là lọc trên phần đã bị cắt (REQ-DASH-006).
    // slot: đổi ngày hoặc đổi PO hai lần liên tiếp thì kết quả của lần đầu
    // đã vô nghĩa. Không huỷ nó thì nó vẫn về, vẫn vẽ, và vẽ ĐÈ lên kết quả
    // của bộ lọc mới -- người dùng thấy số của ngày vừa bỏ chọn. Một slot =
    // một chỗ: request mới vào slot tự đẩy request cũ ra và request cũ chết
    // im lặng, không dựng khối lỗi nào.
    const data=await api(`/api/dashboard/day?date=${encodeURIComponent(date)}&limit=1000${poId?`&po_id=${encodeURIComponent(poId)}`:''}`,{slot:'dashboard-day'});
    // Use the same calendar windows as backend totals, including lunch.
    shiftId.intervals=data.context?.intervals||[];
    shiftId.target_minutes=Number(data.context?.target_minutes||480);
    // Stale-render guard (live bug, reproduced via Playwright against
    // mesflow.net 2026-09-09): this fetch can resolve after the user has
    // already navigated to a different page -- Back/Forward and rapid nav
    // across pages is now a real, working path (see the URL-state work
    // above), not just a theoretical race. Bail out instead of writing into
    // elements innerHTML no longer has, once Dashboard's own DOM is gone.
    if(!document.getElementById('dailyKpis'))return;
    const items=data.items||[],sessions=data.sessions||[],activity=data.activity||[],runningSessions=sessions.filter(x=>x.session_status==='OPEN'),
    // NG (defect) quantity is normal production data, tracked here purely
    // as an informational KPI count -- it must never drive "cần chú ý"
    // priority (see needsReview below, the real actionable exception).
    ngOps=items.filter(x=>Number(x.day_defect_qty)>0),needsReview=items.filter(x=>x.day_state==='NEEDS_REVIEW'),
    good=sessions.reduce((n,x)=>n+Number(x.good_qty||0),0),bad=sessions.reduce((n,x)=>n+Number(x.defect_qty||0),0),people=new Set(sessions.map(x=>x.employee_id)).size,
    // Hai KPI sản lượng là TỔNG của các session, nên chúng thừa hưởng đúng
    // câu hỏi "đã chốt hay chưa": chưa session nào chốt thì tổng 0 là "chưa
    // có số", không phải "làm ra 0 sản phẩm". Hai KPI đầu (đếm người/đếm
    // session) thì 0 luôn là 0 thật -- đếm được, không phụ thuộc ai nhập gì.
    recordedSessionCount=sessions.filter(x=>mfOutputRecorded(x)).length;document.getElementById('dailyKpis').innerHTML=[['Nhân viên có hoạt động',people.toLocaleString('vi-VN'),sessions.length+' phiên làm việc'],['Đang làm việc',new Set(runningSessions.map(x=>x.employee_id)).size.toLocaleString('vi-VN'),runningSessions.length+' phiên làm việc đang mở'],['Sản lượng đạt',MFUI.qtyValue(good,recordedSessionCount>0),recordedSessionCount?`${recordedSessionCount} phiên làm việc đã chốt số`:'Chưa có phiên làm việc nào chốt số'],['Sản lượng NG',MFUI.qtyValue(bad,recordedSessionCount>0),ngOps.length+' OP có NG']].map((x,i)=>`<article class="daily-kpi k${i}"><small>${x[0]}</small><strong>${x[1]}</strong><span>${x[2]}</span></article>`).join('');document.getElementById('sessionTimeline').innerHTML=timeline(sessions,date,shiftId);layoutTimelineScale(document.getElementById('sessionTimeline'));const sessionStatus=document.getElementById('dailySessionStatus');if(sessionStatus)sessionStatus.textContent=`${runningSessions.length} phiên làm việc đang chạy · Cập nhật ${hm(new Date())}`;const opTimeRows=[...items].sort((a,b)=>Number(b.day_work_seconds||0)-Number(a.day_work_seconds||0));document.getElementById('opTimeProgress').innerHTML=opTimeRows.length?`<div class="op-card-list">${opTimeRows.slice(0,20).map(x=>{const actual=Number(x.day_work_seconds||0),planned=Number(x.planned_work_seconds||0),timeRatio=planned>0?actual/planned*100:0,variance=planned>0?actual-planned:0,plannedQty=Number(x.planned_quantity||0),goodTotal=Number(x.total_good_qty||0),productRatio=plannedQty>0?goodTotal/plannedQty*100:0,state=planned<=0?'unconfigured':timeRatio>110?'slow':timeRatio>=80?'near':'fast';return `<article class="op-card is-${state}"><header class="op-card-head"><span class="op-card-identity">${opCardIdentity(x)}</span><span class="op-card-aside"><b>${fmtDuration(actual)}</b><small>${x.session_count} phiên làm việc · ${x.open_session_count} đang chạy</small></span></header><div class="op-card-body"><span class="op-dual-progress"><div class="op-progress-line time"><div class="op-progress-title"><span class="op-progress-kind time"><i aria-hidden="true">◷</i><b>Tiến độ thời gian</b></span><strong>${planned>0?`${Math.round(timeRatio)}%`:'—'}</strong></div><div class="op-time-timeline ${state}"><span class="time-start">0%</span><div class="op-time-meter"><i style="width:${Math.min(Math.max(timeRatio,0),100)}%"></i><em style="left:${Math.min(Math.max(timeRatio,0),100)}%" aria-label="Thời điểm hiện tại"></em></div><span class="time-end">100%</span></div><small>${planned>0?expectedTimingHtml(expectedTiming({perUnitSeconds:x.standard_seconds_per_unit,quantity:x.planned_quantity,elapsedSeconds:actual,totalSecondsOverride:planned}),{showPerUnit:false}):`Chưa cấu hình thời gian dự kiến · ${Number(x.standard_seconds_per_unit||0)} giây/SP`}</small></div><div class="op-progress-line product"><div class="op-progress-title"><span class="op-progress-kind product"><i aria-hidden="true">▦</i><b>Tiến độ sản phẩm</b></span><strong>${plannedQty>0?`${Math.round(productRatio)}%`:'—'}</strong></div><div class="op-product-meter"><i style="width:${Math.min(Math.max(productRatio,0),100)}%"></i></div><small><b>${goodTotal.toLocaleString('vi-VN')}</b> / ${plannedQty>0?plannedQty.toLocaleString('vi-VN'):'—'} sản phẩm đạt</small></div></span><div class="op-card-fact"><small>Người làm</small><b title="${esc(activeWorkersTitle(x))}">${activeWorkersLabel(x)}</b><small>Trong ca: ${MFUI.qtyLine({good:x.day_good_qty,defect:x.day_defect_qty,rework:x.day_rework_qty,recorded:opOutputRecorded(x)})}</small>${activeWorkersBreakdown(x)}</div></div></article>`}).join('')}</div>`:'<div class="control-clear-state"><b>Chưa có thời gian làm việc theo OP</b><span>Dữ liệu xuất hiện khi nhân viên bắt đầu phiên làm việc.</span></div>';const day=activity;document.getElementById('dailyFeed').innerHTML=day.length?`<div class="control-activity-list">${day.slice(0,25).map(x=>`<div class="control-activity ${x.item_type==='SESSION_STARTED'?'started':'reported'}"><i>${x.item_type==='SESSION_STARTED'?'▶':'SL'}</i><span><b>${x.item_type==='SESSION_STARTED'?'Bắt đầu phiên làm việc':'Nhập sản lượng'}</b><small title="${esc(MFUI.opIdentityText({name:x.operation_name||x.subject,code:x.operation_code}))}">${esc(x.actor||'')} · ${esc(x.po_code||'')} · ${esc(String(x.operation_name||x.subject||x.operation_code||'').trim()||'—')} ${x.item_type==='QUANTITY_REPORTED'?`· Đạt ${x.good_qty||0} · NG ${x.defect_qty||0}`:''}</small></span><time>${fmt(x.activity_at)}</time></div>`).join('')}</div>`:'<div class="control-clear-state"><b>Chưa có hoạt động trong ngày</b><span>Chọn ngày khác hoặc bắt đầu phiên làm việc từ Kiosk.</span></div>';const runningOps=items.filter(x=>Number(x.open_session_count)>0),attention=[...needsReview,...runningOps.filter(x=>!needsReview.includes(x)),...items.filter(x=>!needsReview.includes(x)&&!runningOps.includes(x))];document.getElementById('dailyAttention').innerHTML=attention.length?`<div class="op-card-list">${attention.slice(0,20).map(row).join('')}</div>`:'<div class="control-clear-state"><b>Chưa có OP phát sinh</b><span>Dashboard theo ngày không tải toàn bộ hàng trăm OP để tránh rối.</span></div>';dailyLoaded=true}catch(e){MFUI.refreshError({loaded:dailyLoaded,host:document.getElementById('sessionTimeline'),error:e,retry:load,screen:'Dashboard theo ngày'})}};
  // --- nạp danh sách PO cho bộ chọn (dùng chung thứ tự ưu tiên với Kiosk) ---
  const poSelect=document.getElementById('dailyPo');
  let poOptions=[];
  let poTruncated=false,poTotal=0;
  const loadPoOptions=async(q='')=>{
    try{
      // include_id giữ PO đang chọn luôn có trong danh sách, kể cả khi nó xếp
      // ngoài cửa sổ -- nếu không <select> sẽ không có option nào khớp.
      const params=new URLSearchParams();
      if(q)params.set('q',q);
      if(initialDashboardPo)params.set('include_id',initialDashboardPo);
      const data=await api(`/api/kiosk-board/po-options${params.toString()?`?${params}`:''}`);
      poOptions=data.items||[];
      poTruncated=!!data.truncated;poTotal=Number(data.total||poOptions.length);
      poSelect.innerHTML='<option value="">Tất cả PO</option>'+poOptions.map(o=>{
        const note=Number(o.open_sessions||0)>0?` — ${o.open_sessions} đang làm`:'';
        return `<option value="${o.id}" ${String(o.id)===String(initialDashboardPo)?'selected':''}>${esc(o.code)}${o.product?` · ${esc(o.product)}`:''}${esc(note)}</option>`;
      }).join('');
      poSelect.value=initialDashboardPo||'';
      // Nói thật khi mới hiện một phần: im lặng là cách bộ chọn giấu mất PO.
      const note=document.getElementById('dailyPoNote');
      if(note)note.textContent=poTruncated?`Đang hiện ${poOptions.length}/${poTotal} PO đang mở — dùng ô tìm để chọn PO khác`:'';
    }catch(_e){/* bộ chọn hỏng không được chặn cả dashboard */}
  };

  /** Mở Kiosk cho MỘT PO cụ thể, mang theo cả date. */
  const openKioskFor=poId=>{
    const url=new URL(location.href);
    url.searchParams.set('page','daily-dashboard-kiosk');
    url.searchParams.set('date',document.getElementById('dailyDate').value);
    url.searchParams.set('po_id',String(poId));
    history.pushState({...history.state,mfPage:'daily-dashboard-kiosk'},'',url);
    openPage('daily-dashboard-kiosk',null,{historyMode:'none'});
  };

  /** Đang "Tất cả PO" thì HỎI, không đoán.
   *
   * Kiosk v1 chỉ có nghĩa khi biết đang xem PO nào; tự chọn giùm một PO nào đó
   * là đẩy lên màn hình lớn một đơn hàng người dùng không hề chọn, và họ không
   * có cách nào biết đó không phải PO mình muốn.
   */
  const askKioskPo=()=>{
    const box=document.createElement('div');box.className='modal-backdrop';
    const list=poOptions.length
      ?poOptions.map(o=>`<button class="btn kiosk-pick-row" type="button" data-pick="${o.id}"><b>${esc(o.code)}</b><span>${esc(o.product||'')}</span>${Number(o.open_sessions||0)>0?`<em>${o.open_sessions} đang làm</em>`:''}</button>`).join('')
      :'<p class="modal-note">Chưa có Production Order nào đang chạy.</p>';
    box.innerHTML=`<div class="modal kiosk-pick-modal" role="dialog" aria-modal="true" aria-labelledby="kioskPickTitle">
      <h2 id="kioskPickTitle">Chọn Production Order để mở màn hình lớn</h2>
      <p class="modal-note">Màn hình lớn hiển thị chi tiết <b>một</b> PO tại một thời điểm, nên cần chọn PO trước. PO đang có người làm được xếp lên đầu.</p>
      <label class="kiosk-pick-search"><span class="sr-only">Tìm Production Order</span>
        <input type="search" id="kioskPickSearch" placeholder="Tìm theo mã PO hoặc tên sản phẩm" autocomplete="off"></label>
      <p class="kiosk-pick-note" id="kioskPickNote"></p>
      <div class="kiosk-pick-list" id="kioskPickList">${list}</div>
      <div class="modal-actions"><button type="button" class="btn" data-close-pick>Hủy</button></div></div>`;
    document.body.appendChild(box);
    const close=()=>box.remove();
    box.querySelector('[data-close-pick]').onclick=close;
    box.onclick=e=>{if(e.target===box)close()};
    const bindRows=()=>box.querySelectorAll('[data-pick]').forEach(b=>b.onclick=()=>{close();openKioskFor(Number(b.dataset.pick))});
    const renderRows=(items,truncated,total)=>{
      box.querySelector('#kioskPickList').innerHTML=items.length
        ?items.map(o=>`<button class="btn kiosk-pick-row" type="button" data-pick="${o.id}"><b>${esc(o.code)}</b><span>${esc(o.product||'')}</span>${Number(o.open_sessions||0)>0?`<em>${o.open_sessions} đang làm</em>`:''}</button>`).join('')
        :'<p class="modal-note">Không có PO nào khớp.</p>';
      // Danh sách bị cắt thì PHẢI nói ra, kèm cách với tới phần còn lại.
      box.querySelector('#kioskPickNote').textContent=truncated
        ?`Đang hiện ${items.length}/${total} PO đang mở — gõ để tìm PO khác.`:'';
      bindRows();
    };
    renderRows(poOptions,poTruncated,poTotal);
    let findTimer=null;
    box.querySelector('#kioskPickSearch').oninput=e=>{
      const q=e.target.value.trim();
      clearTimeout(findTimer);
      findTimer=setTimeout(async()=>{
        try{
          const data=await api(`/api/kiosk-board/po-options${q?`?q=${encodeURIComponent(q)}`:''}`);
          renderRows(data.items||[],!!data.truncated,Number(data.total||0));
        }catch(_e){/* tìm hỏng thì giữ nguyên danh sách đang hiện */}
      },220);
    };
  };

  document.getElementById('dailyOpenKiosk').onclick=()=>{
    const chosen=poSelect.value;
    if(chosen)openKioskFor(Number(chosen));
    else askKioskPo();
  };
  poSelect.onchange=()=>{syncDashboardUrl();load()};
  document.getElementById('dailyDate').onchange=()=>{syncDashboardUrl();load()};document.getElementById('dailyEmployeeSort').onchange=load;document.getElementById('dailyRefresh').onclick=()=>load();document.getElementById('dailyOpenAll').onclick=document.getElementById('dailyOpenOperations').onclick=document.getElementById('opTimeOpenAll').onclick=()=>openPage('production-orders',document.querySelector('[data-page="production-orders"]'));syncDashboardUrl();await loadPoOptions();await load();watchTimelineScale(document.getElementById('sessionTimeline'));dashboardTimer=setInterval(()=>{if(document.getElementById('sessionTimeline'))load()},10000)
}

async function renderDailyOperations(){
  if(dashboardTimer){clearInterval(dashboardTimer);dashboardTimer=null}
  title.textContent='Theo dõi Operation theo ngày';subtitle.textContent='Danh sách riêng cho số lượng lớn Operation, có lọc theo ngày, PO, trạng thái và từ khóa';
  const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  content.innerHTML=`<div class="panel"><div class="panel-head"><div><h2>Danh sách OP phát sinh</h2><p>Chỉ tải những OP có phiên làm việc hoặc cập nhật trong ngày.</p></div><button class="btn" id="dopReload">Làm mới</button></div><div class="toolbar daily-toolbar"><input type="date" id="dopDate" value="${today}"><input id="dopSearch" placeholder="Tìm PO, Part, OP, nhân viên..."><select id="dopState"><option value="">Tất cả trạng thái</option><option value="RUNNING">Đang chạy</option><option value="NEEDS_REVIEW">Cần xử lý ngoại lệ</option><option value="UPDATED">Đã cập nhật</option><option value="IDLE">Không có người đang làm</option></select></div><div id="dopList">Đang tải...</div></div>`;let items=[];const label=x=>({RUNNING:'Đang chạy',NEEDS_REVIEW:'Cần xử lý ngoại lệ',UPDATED:'Đã cập nhật',IDLE:'Không có người đang làm'}[x]||x);const draw=()=>{const q=document.getElementById('dopSearch').value.toLowerCase(),st=document.getElementById('dopState').value;const rows=items.filter(x=>(!st||x.day_state===st)&&(!q||JSON.stringify(x).toLowerCase().includes(q)));document.getElementById('dopList').innerHTML=rows.length?`<div class="op-card-list">${rows.map(x=>{const st=String(x.day_state).toLowerCase();return `<article class="op-card${st?` is-${st}`:''}"><header class="op-card-head"><span class="op-card-identity">${opCardIdentity(x)}</span><span class="op-card-aside"><em class="daily-state ${st}">${esc(label(x.day_state))}</em><small>${x.session_count} phiên làm việc · ${x.open_session_count} đang mở</small><small>${fmt(x.last_report_at||x.last_started_at)}</small></span></header><div class="op-card-body"><div class="op-card-fact"><small>Nhân viên</small><b title="${esc(activeWorkersTitle(x))}">${activeWorkersLabel(x)}</b></div><div class="op-card-fact"><small>Sản lượng ngày</small><b>${(r=>`${MFUI.qtyValue(x.day_good_qty,r)} đạt / ${MFUI.qtyValue(x.day_defect_qty,r)} NG / ${MFUI.qtyValue(x.day_rework_qty,r)} sửa được / ${MFUI.qtyValue(Math.max(Number(x.day_defect_qty||0)-Number(x.day_rework_qty||0),0),r)} phế`)(opOutputRecorded(x))}</b><small>Tổng: ${x.total_good_qty} đạt / ${x.total_defect_qty} NG / ${x.total_rework_qty||0} sửa được / ${Math.max(Number(x.total_defect_qty||0)-Number(x.total_rework_qty||0),0)} phế</small></div></div></article>`}).join('')}</div>`:'<div class="empty">Không có Operation phù hợp.</div>'};const load=async()=>{try{const d=await api(`/api/dashboard/daily-progress?date=${encodeURIComponent(document.getElementById('dopDate').value)}&limit=2000`);items=d.items||[];draw()}catch(e){document.getElementById('dopList').innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}};document.getElementById('dopReload').onclick=load;document.getElementById('dopDate').onchange=load;document.getElementById('dopSearch').oninput=draw;document.getElementById('dopState').onchange=draw;await load()
}


async function renderEmployeePerformance(){
  title.textContent='Báo cáo năng lực nhân viên';subtitle.textContent='Theo dõi phiên làm việc, thời gian, sản lượng, chất lượng và hiệu suất theo định mức';
  content.innerHTML=`<section class="panel"><div class="panel-head"><div><h2>Bộ lọc nhân viên</h2><p>Chỉ số đánh giá dựa trên dữ liệu phiên làm việc trong phạm vi đã chọn.</p></div><div class="panel-actions"><button class="btn" id="epExport">Xuất CSV</button><button class="btn" id="epReload">Làm mới</button></div></div><div class="employee-performance-filter"><select id="epEmployee"><option value="">Chọn nhân viên</option></select><input type="date" id="epFrom"><input type="date" id="epTo"><select id="epStatus"><option value="">Tất cả phiên làm việc</option><option value="OPEN">Đang chạy</option><option value="COMPLETED">Đã kết thúc</option></select></div></section><section id="epProfile"></section><section class="employee-performance-kpis" id="epKpis"></section><section class="panel"><div class="panel-head"><div><h2>Đánh giá tham khảo</h2><p>Tách riêng hiệu suất, chất lượng và độ tin cậy của dữ liệu.</p></div></div><div id="epAssessment"></div></section><section class="panel"><div class="panel-head"><div><h2>Năng lực theo Operation</h2><p>So sánh thời gian thực tế với định mức trên từng OP.</p></div></div><div id="epOperations"></div></section><section class="panel"><div class="panel-head"><div><h2>Chi tiết phiên làm việc</h2><p>Lịch sử công việc của nhân viên trong phạm vi lọc.</p></div></div><div id="epSessions"></div></section>`;
  let report={employees:[],sessions:[],operations:[],summary:{}};
  const dur=v=>{v=Math.max(0,Number(v||0));const h=Math.floor(v/3600),m=Math.floor((v%3600)/60);return h?`${h} giờ ${String(m).padStart(2,'0')} phút`:`${m} phút`};
  const band=(value,kind)=>{if(value==null)return ['Chưa có định mức','neutral'];if(kind==='quality')return value>=98?['Rất tốt','good']:value>=95?['Tốt','good']:value>=90?['Cần theo dõi','warn']:['Cần cải thiện','bad'];return value>=110?['Vượt định mức','good']:value>=90?['Đạt định mức','good']:value>=75?['Gần đạt','warn']:['Cần xem xét','bad']};
  const draw=()=>{
    const s=report.summary||{};
    const emp=(report.employees||[]).find(x=>String(x.employee_id)===String(document.getElementById('epEmployee').value));
    document.getElementById('epProfile').innerHTML=emp?`<div class="employee-performance-profile"><div><b>${esc(emp.employee_code)} · ${esc(emp.employee_name)}</b><span>${esc(emp.department||'—')} · ${esc(emp.team||'—')} · ${esc(emp.position||'—')}</span></div><em>${esc(emp.employment_status||'')}</em></div>`:'<div class="empty">Chọn một nhân viên để xem báo cáo.</div>';
    if(!emp){['epKpis','epAssessment','epOperations','epSessions'].forEach(id=>document.getElementById(id).innerHTML='');return}
    const efficiencyText=s.efficiency_percent==null?'Chưa tính':Number(s.efficiency_percent).toLocaleString('vi-VN')+'%';
    const standardText=s.expected_seconds?'Chuẩn '+dur(s.expected_seconds):'OP chưa có thời gian chuẩn';
    const values=[['Phiên làm việc',s.session_count||0,(s.completed_session_count||0)+' hoàn tất · '+(s.open_session_count||0)+' đang chạy'],['Thời gian',dur(s.work_seconds),(s.operation_count||0)+' Operation'],['Sản lượng đạt',Number(s.good_qty||0).toLocaleString('vi-VN'),Number(s.units_per_hour||0).toLocaleString('vi-VN')+' SP/giờ'],['Tỷ lệ đạt',Number(s.yield_percent||0).toLocaleString('vi-VN')+'%','NG '+Number(s.defect_qty||0).toLocaleString('vi-VN')+' · '+Number(s.defect_percent||0).toLocaleString('vi-VN')+'%'],['Hiệu suất định mức',efficiencyText,standardText]];
    document.getElementById('epKpis').innerHTML=values.map(x=>`<article><small>${x[0]}</small><b>${x[1]}</b><span>${x[2]}</span></article>`).join('');
    const eff=band(s.efficiency_percent,'eff'),quality=band(Number(s.yield_percent||0),'quality');
    const effDetail=s.efficiency_percent==null?'Chưa có đủ OP cấu hình định mức':Number(s.efficiency_percent).toLocaleString('vi-VN')+'% so với thời gian chuẩn';
    document.getElementById('epAssessment').innerHTML=`<div class="performance-assessment"><article class="${eff[1]}"><small>Hiệu suất</small><b>${eff[0]}</b><span>${effDetail}</span></article><article class="${quality[1]}"><small>Chất lượng</small><b>${quality[0]}</b><span>Tỷ lệ đạt ${Number(s.yield_percent||0).toLocaleString('vi-VN')}%</span></article><article class="${s.enough_data?'good':'warn'}"><small>Độ tin cậy dữ liệu</small><b>${s.enough_data?'Đủ để tham khảo':'Chưa đủ dữ liệu'}</b><span>${esc(s.data_note||'Đánh giá dựa trên dữ liệu hiện có, cần kết hợp quan sát thực tế.')}</span></article></div>`;
    const ops=report.operations||[];
    document.getElementById('epOperations').innerHTML=ops.length?`<div class="table-wrap"><table><thead><tr><th>Operation</th><th>Phiên làm việc</th><th>Thời gian</th><th>Sản lượng</th><th>Tỷ lệ đạt</th><th>SP/giờ</th><th>Hiệu suất</th></tr></thead><tbody>${ops.map(x=>{const opEff=x.efficiency_percent==null?'Chưa có định mức':Number(x.efficiency_percent).toLocaleString('vi-VN')+'%';return `<tr><td><b>${esc(x.po_code)} · ${esc(x.operation_code)}</b><br><small>${esc(x.operation_name)} · ${esc(x.part_code)}</small></td><td>${x.session_count}</td><td>${dur(x.work_seconds)}</td><td>Đạt ${Number(x.good_qty||0).toLocaleString('vi-VN')}<br><small>NG ${Number(x.defect_qty||0).toLocaleString('vi-VN')}</small></td><td>${Number(x.yield_percent||0).toLocaleString('vi-VN')}%</td><td>${Number(x.units_per_hour||0).toLocaleString('vi-VN')}</td><td>${opEff}</td></tr>`}).join('')}</tbody></table></div>`:'<div class="empty">Nhân viên chưa có Operation trong phạm vi lọc.</div>';
    const rows=report.sessions||[];
    document.getElementById('epSessions').innerHTML=rows.length?`<div class="table-wrap"><table><thead><tr><th>Phiên làm việc</th><th>Operation</th><th>Bắt đầu</th><th>Kết thúc</th><th>Thời gian</th><th>Sản lượng</th><th>Trạm</th><th>Trạng thái</th></tr></thead><tbody>${rows.map(x=>`<tr><td>#${x.session_id}</td><td><b>${esc(x.po_code)} · ${esc(x.operation_code)}</b><br><small>${esc(x.operation_name)} · ${esc(x.part_code)}</small></td><td>${fmt(x.started_at)}</td><td>${x.ended_at?fmt(x.ended_at):'—'}</td><td>${dur(x.duration_seconds)}</td><td>${MFUI.qtyLine({good:x.good_qty,defect:x.defect_qty,recorded:mfOutputRecorded(x)})}</td><td>${esc(x.station_code||x.device_uuid||'—')}</td><td><span class="badge ${x.status==='OPEN'?'warn':'ok'}">${x.status==='OPEN'?'Đang chạy':'Đã kết thúc'}</span></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">Không có phiên làm việc trong phạm vi lọc.</div>';
  };
  const load=async()=>{try{const employee=document.getElementById('epEmployee').value,from=document.getElementById('epFrom').value,to=document.getElementById('epTo').value,status=document.getElementById('epStatus').value;const d=await api(`/api/reports/employee-performance?employee_id=${encodeURIComponent(employee)}&from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}&status=${encodeURIComponent(status)}&limit=20000`);report=d.report||{};const sel=document.getElementById('epEmployee'),current=sel.value;sel.innerHTML='<option value="">Chọn nhân viên</option>'+(report.employees||[]).map(x=>`<option value="${x.employee_id}" ${String(x.employee_id)===String(current)?'selected':''}>${esc(x.employee_code)} · ${esc(x.employee_name)}</option>`).join('');draw()}catch(e){document.getElementById('epSessions').innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}};
  document.getElementById('epReload').onclick=load;document.getElementById('epEmployee').onchange=load;document.getElementById('epFrom').onchange=load;document.getElementById('epTo').onchange=load;document.getElementById('epStatus').onchange=load;document.getElementById('epExport').onclick=()=>{const rows=report.sessions||[];if(!rows.length)return alert('Không có dữ liệu để xuất');const cols=['session_id','employee_code','employee_name','po_code','part_code','operation_code','operation_name','started_at','ended_at','duration_seconds','good_qty','defect_qty','standard_seconds_per_unit','station_code','status'],csv=[cols.join(','),...rows.map(r=>cols.map(c=>`"${String(r[c]??'').replaceAll('"','""')}"`).join(','))].join('\n'),a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));a.download=`mesflow-nang-luc-nhan-vien-${new Date().toISOString().slice(0,10)}.csv`;a.click();URL.revokeObjectURL(a.href)};await load();
}

async function renderResource(name){const cfg=resources[name];title.textContent=cfg.title;subtitle.textContent='Thêm, sửa, xóa và tra cứu dữ liệu';const excel=name==='operations'?`<button class="btn" id="exportExcel">Xuất Excel</button><button class="btn" id="importExcel">Nhập Excel</button>`:'';content.innerHTML=`<div class="panel"><div class="panel-head"><div><h2>${cfg.title}</h2><p>Quản lý danh sách ${cfg.title.toLowerCase()}.</p></div><div class="panel-actions">${excel}<button class="btn primary" id="add">+ Thêm mới</button></div></div><div class="toolbar"><input id="search" placeholder="Tìm trong danh sách..."><button class="btn" id="reload">Làm mới</button></div><div id="list">Đang tải...</div></div>`;const load=async()=>{try{const d=await api(`/api/${name}?limit=500`);window.currentItems=d.items||[];document.getElementById('list').innerHTML=table(window.currentItems,true,name)}catch(e){MFUI.refreshError({host:document.getElementById('list'),error:e,retry:load,screen:cfg.title})}};document.getElementById('add').onclick=()=>editModal(name,null,cfg);document.getElementById('reload').onclick=load;document.getElementById('search').oninput=e=>{const q=e.target.value.toLowerCase();document.getElementById('list').innerHTML=table((window.currentItems||[]).filter(x=>JSON.stringify(x).toLowerCase().includes(q)),true,name)};if(name==='operations'){document.getElementById('exportExcel').onclick=()=>{window.location.href='/api/operations/export.xlsx'};document.getElementById('importExcel').onclick=()=>operationExcelImportModal(load)}await load()}

let equipmentUi={items:[]};
const equipmentStatusText=value=>({READY:'Sẵn sàng',RUNNING:'Đang vận hành',MAINTENANCE:'Bảo trì',BROKEN:'Hỏng',IDLE:'Đang rảnh'}[String(value||'').toUpperCase()]||value||'Chưa xác định');
const equipmentStatusClass=value=>String(value||'').toLowerCase().replaceAll('_','-');
async function renderEquipment(){
  title.textContent='Thiết bị sản xuất';subtitle.textContent='Quản lý máy, tình trạng sử dụng và khả năng sẵn sàng trong xưởng';
  content.innerHTML=`<div class="page-shell">
  <div class="page-header"><div class="page-header-actions"><button class="btn primary" id="equipmentAdd">+ Thêm thiết bị</button></div></div>
  <div class="catalog-summary" id="equipmentSummary"></div>
  ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="equipmentSearch" placeholder="Mã, tên hoặc loại thiết bị"></label><label><span>Trạng thái</span><select id="equipmentStatus"><option value="">Tất cả trạng thái</option></select></label><label><span>Phạm vi</span><select id="equipmentActive"><option value="">Tất cả thiết bị</option><option value="active">Đang sử dụng</option><option value="inactive">Đã ngừng sử dụng</option></select></label>',actions:'<button class="btn" id="equipmentReload">Làm mới</button>'})}
  <section class="content-panel"><div class="content-panel-head"><div><h3>Thiết bị theo bộ lọc</h3></div></div><div class="content-panel-body" id="equipmentList">Đang tải...</div></section>
</div>`;
  document.getElementById('equipmentAdd').onclick=()=>equipmentModal();document.getElementById('equipmentReload').onclick=loadEquipment;document.getElementById('equipmentSearch').oninput=drawEquipment;document.getElementById('equipmentStatus').onchange=drawEquipment;document.getElementById('equipmentActive').onchange=drawEquipment;await loadEquipment();
}
async function loadEquipment(){const host=document.getElementById('equipmentList');if(!host)return;host.innerHTML='<div class="empty">Đang tải danh sách thiết bị…</div>';try{const d=await api('/api/equipment?limit=1000');equipmentUi.items=d.items||[];const status=document.getElementById('equipmentStatus'),current=status.value,values=[...new Set(equipmentUi.items.map(x=>x.status).filter(Boolean))].sort();status.innerHTML='<option value="">Tất cả trạng thái</option>'+values.map(x=>`<option value="${esc(x)}">${esc(equipmentStatusText(x))}</option>`).join('');status.value=current;drawEquipment()}catch(e){host.innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}}
function drawEquipment(){const q=(document.getElementById('equipmentSearch')?.value||'').trim().toLowerCase(),status=document.getElementById('equipmentStatus')?.value||'',active=document.getElementById('equipmentActive')?.value||'',all=equipmentUi.items,rows=all.filter(x=>(!q||`${x.code||''} ${x.name||''} ${x.equipment_type||''}`.toLowerCase().includes(q))&&(!status||x.status===status)&&(!active||(active==='active')===(x.active!==false)));const usable=all.filter(x=>x.active!==false).length,maintenance=all.filter(x=>String(x.status).toUpperCase()==='MAINTENANCE').length,types=new Set(all.map(x=>x.equipment_type).filter(Boolean)).size;document.getElementById('equipmentSummary').innerHTML=[['Tổng thiết bị',all.length],['Đang sử dụng',usable],['Đang bảo trì',maintenance],['Nhóm thiết bị',types]].map(x=>`<article><span>${x[0]}</span><b>${x[1]}</b></article>`).join('');document.getElementById('equipmentList').innerHTML=rows.length?`<div class="equipment-result-count">Hiển thị <b>${rows.length}</b> / ${all.length} thiết bị</div><div class="table-wrap"><table class="equipment-table"><thead><tr><th>Thiết bị</th><th>Loại</th><th>Tình trạng vận hành</th><th>Phạm vi sử dụng</th><th>Ghi chú</th><th>Thao tác</th></tr></thead><tbody>${rows.map(x=>`<tr><td><b>${esc(x.code)}</b><small>${esc(x.name||'Chưa đặt tên')}</small></td><td>${esc(x.equipment_type||'Chưa phân loại')}</td><td><span class="equipment-state ${equipmentStatusClass(x.status)}"><i></i>${esc(equipmentStatusText(x.status))}</span></td><td><span class="badge ${x.active!==false?'success':'muted'}">${x.active!==false?'Đang sử dụng':'Đã ngừng'}</span></td><td class="equipment-notes">${esc(x.notes||'Không có ghi chú')}</td><td><div class="equipment-actions"><button class="btn" data-equipment-edit="${x.id}">Sửa</button><button class="btn danger" data-equipment-delete="${x.id}">Xóa</button></div></td></tr>`).join('')}</tbody></table></div>`:'<div class="catalog-empty"><b>Không có thiết bị phù hợp</b><span>Thử thay đổi bộ lọc hoặc thêm thiết bị mới.</span></div>';document.querySelectorAll('[data-equipment-edit]').forEach(b=>b.onclick=()=>equipmentModal(all.find(x=>Number(x.id)===Number(b.dataset.equipmentEdit))));document.querySelectorAll('[data-equipment-delete]').forEach(b=>b.onclick=()=>deleteEquipment(Number(b.dataset.equipmentDelete)))}
function equipmentModal(item=null){const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal equipment-modal"><div class="catalog-modal-head"><div><h2>${item?'Chỉnh sửa thiết bị':'Thêm thiết bị'}</h2><p>${item?'Cập nhật thông tin nhận diện và tình trạng vận hành.':'Khai báo máy hoặc thiết bị mới trong xưởng.'}</p></div><button type="button" class="btn" data-equipment-close>Đóng</button></div><form id="equipmentForm"><div class="equipment-form"><label>Mã thiết bị<input name="code" value="${esc(item?.code||'')}" required placeholder="Ví dụ: CNC-01"></label><label>Tên thiết bị<input name="name" value="${esc(item?.name||'')}" required placeholder="Ví dụ: Máy phay CNC số 1"></label><label>Loại thiết bị<input name="equipment_type" value="${esc(item?.equipment_type||'')}" placeholder="CNC, máy tiện, đo kiểm…"></label><label>Trạng thái<select name="status">${[['READY','Sẵn sàng'],['RUNNING','Đang vận hành'],['IDLE','Đang rảnh'],['MAINTENANCE','Bảo trì'],['BROKEN','Hỏng']].map(([v,l])=>`<option value="${v}" ${String(item?.status||'READY').toUpperCase()===v?'selected':''}>${l}</option>`).join('')}</select></label><label class="equipment-active"><input type="checkbox" name="active" ${item?.active!==false?'checked':''}> Đang sử dụng trong xưởng</label><label class="wide">Ghi chú<textarea name="notes" rows="4" placeholder="Vị trí, lịch bảo trì hoặc lưu ý vận hành">${esc(item?.notes||'')}</textarea></label></div><div class="modal-actions"><button type="button" class="btn" data-equipment-close>Hủy</button><button class="btn primary" type="submit">${item?'Lưu thay đổi':'Thêm thiết bị'}</button></div></form></div>`;document.body.appendChild(box);box.querySelectorAll('[data-equipment-close]').forEach(b=>b.onclick=()=>box.remove());box.querySelector('#equipmentForm').onsubmit=async e=>{e.preventDefault();const f=e.target,p={code:f.code.value.trim().toUpperCase(),name:f.name.value.trim(),equipment_type:f.equipment_type.value.trim(),status:f.status.value,active:f.active.checked,notes:f.notes.value.trim()};if(!p.code||!p.name)return alert('Mã và tên thiết bị không được để trống.');try{await api(item?`/api/equipment/${item.id}`:'/api/equipment',{method:item?'PATCH':'POST',body:JSON.stringify(p)});box.remove();toast(item?'Đã cập nhật thiết bị':'Đã thêm thiết bị');await loadEquipment()}catch(err){alert(err.message)}}}
async function deleteEquipment(id){const item=equipmentUi.items.find(x=>Number(x.id)===Number(id));if(!item||!confirm(`Xóa thiết bị ${item.code} · ${item.name}?`))return;try{await api(`/api/equipment/${id}`,{method:'DELETE'});toast('Đã xóa thiết bị');await loadEquipment()}catch(e){alert(e.message)}}

let employeeUi={items:[]};
async function renderEmployees(){
  title.textContent='Quản lý nhân viên';subtitle.textContent='Danh mục nhân viên, thông tin làm việc và mã QR';
  content.innerHTML=`<div class="page-shell">
  <div class="page-header"><div class="page-header-actions"><button class="btn primary" id="employeeAdd">+ Thêm nhân viên</button></div></div>
  <div class="employee-summary" id="employeeSummary"></div>
  ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="employeeSearch" placeholder="Tìm tên, mã, CCCD, điện thoại, chức vụ..."></label><label><span>Bộ phận</span><select id="employeeDepartment"><option value="">Tất cả bộ phận</option></select></label><label><span>Trạng thái</span><select id="employeeStatus"><option value="">Tất cả trạng thái</option><option>Đang làm</option><option>Thử việc</option><option>Đã nghỉ</option></select></label>',actions:'<button class="btn" id="employeeReload">Làm mới</button>'})}
  <section class="content-panel"><div class="content-panel-head"><div><h3>Nhân viên theo bộ lọc</h3></div></div><div class="content-panel-body" id="employeeList">Đang tải...</div></section>
</div>`;
  document.getElementById('employeeAdd').onclick=()=>employeeModal();
  document.getElementById('employeeReload').onclick=loadEmployees;
  document.getElementById('employeeSearch').oninput=drawEmployees;
  document.getElementById('employeeDepartment').onchange=drawEmployees;
  document.getElementById('employeeStatus').onchange=drawEmployees;
  await loadEmployees();
}
async function loadEmployees(){
  const list=document.getElementById('employeeList');if(!list)return;
  list.innerHTML='Đang tải...';
  try{const d=await api('/api/employees?limit=1000');employeeUi.items=d.items||[];const sel=document.getElementById('employeeDepartment'),current=sel.value;const deps=[...new Set(employeeUi.items.map(x=>x.department).filter(Boolean))].sort();sel.innerHTML='<option value="">Tất cả bộ phận</option>'+deps.map(x=>`<option value="${esc(x)}" ${x===current?'selected':''}>${esc(x)}</option>`).join('');drawEmployees()}catch(e){list.innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}
}
function employeeStatusClass(v){return v==='Đang làm'?'active':v==='Thử việc'?'trial':'left'}
function catalogDate(value){if(!value)return '—';const raw=String(value),iso=raw.match(/^(\d{4})-(\d{2})-(\d{2})/);if(iso)return `${iso[3]}/${iso[2]}/${iso[1]}`;const date=new Date(raw);return Number.isNaN(date.getTime())?'—':new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit',year:'numeric'}).format(date)}
function drawEmployees(){
  const q=String(document.getElementById('employeeSearch')?.value||'').toLowerCase(),dep=document.getElementById('employeeDepartment')?.value||'',status=document.getElementById('employeeStatus')?.value||'';
  const rows=employeeUi.items.filter(x=>(!dep||x.department===dep)&&(!status||x.employment_status===status)&&JSON.stringify(x).toLowerCase().includes(q));
  const total=employeeUi.items.length,working=employeeUi.items.filter(x=>x.employment_status==='Đang làm').length,trial=employeeUi.items.filter(x=>x.employment_status==='Thử việc').length,deps=new Set(employeeUi.items.map(x=>x.department).filter(Boolean)).size;
  document.getElementById('employeeSummary').innerHTML=[['Tổng nhân viên',total],['Đang làm',working],['Thử việc',trial],['Bộ phận',deps]].map(x=>`<article><span>${x[0]}</span><b>${x[1]}</b></article>`).join('');
  document.getElementById('employeeList').innerHTML=`<div class="employee-result-count">Hiển thị <b>${rows.length}</b> / ${total} nhân viên</div><div class="table-wrap employee-table-wrap"><table class="employee-table employee-table-focused"><thead><tr><th>Nhân viên</th><th>Đơn vị công tác</th><th>Trạng thái</th><th>Liên hệ</th><th>Thời gian làm việc</th><th>Phiên làm việc</th><th>SP đạt</th><th>Thao tác</th></tr></thead><tbody>${rows.length?rows.map(employeeRow).join(''):'<tr><td colspan="8"><div class="empty">Không có nhân viên phù hợp bộ lọc.</div></td></tr>'}</tbody></table></div>`;
}
function employeeRow(x){return `<tr><td class="employee-identity"><b>${esc(x.employee_no||'')}</b><strong>${esc(x.name||'')}</strong><small>${esc(x.position||'Chưa khai báo chức vụ')}</small></td><td><b>${esc(x.department||'Chưa phân bộ phận')}</b><small>${esc(x.team||'Chưa phân tổ/nhóm')}</small></td><td><span class="employee-status ${employeeStatusClass(x.employment_status)}">${esc(x.employment_status||'')}</span></td><td><b>${esc(x.phone||'Chưa có SĐT')}</b><small>CCCD ${esc(x.identity_number||'chưa khai báo')}</small></td><td><b>Vào làm ${catalogDate(x.start_date)}</b><small>${x.end_date?`Nghỉ ${catalogDate(x.end_date)}`:`Sinh ${catalogDate(x.birth_date)}`}</small></td><td class="employee-number">${Number(x.session_count||0).toLocaleString('vi-VN')}</td><td class="employee-number">${Number(x.total_good_qty||0).toLocaleString('vi-VN')}</td><td><div class="employee-row-actions"><button class="btn primary" onclick="employeeReportModal(${Number(x.id)})">Báo cáo</button><button class="btn" onclick="employeeModalById(${Number(x.id)})">Sửa</button><button class="btn danger" onclick="deleteEmployee(${Number(x.id)})">Xóa</button></div></td></tr>`}
window.employeeModalById=id=>employeeModal(employeeUi.items.find(x=>Number(x.id)===Number(id))||null);
window.employeeReportModal=async id=>{
  const employee=employeeUi.items.find(x=>Number(x.id)===Number(id));if(!employee)return alert('Không tìm thấy nhân viên.');
  const box=document.createElement('div');box.className='modal-backdrop employee-report-backdrop';
  const end=new Date(),start=new Date();start.setDate(end.getDate()-29);const iso=d=>d.toISOString().slice(0,10);
  box.innerHTML=`<div class="modal employee-report-modal"><div class="employee-report-title"><div><h2>Báo cáo nhân viên</h2><p><b>${esc(employee.employee_no||'')}</b> · ${esc(employee.name||'')}</p></div><button class="btn" id="employeeReportClose">Đóng</button></div><div class="employee-report-toolbar"><div class="employee-report-presets"><button class="btn" data-days="7">7 ngày</button><button class="btn primary" data-days="30">30 ngày</button><button class="btn" data-days="90">90 ngày</button></div><label>Từ ngày<input type="date" id="employeeReportFrom" value="${iso(start)}"></label><label>Đến ngày<input type="date" id="employeeReportTo" value="${iso(end)}"></label><select id="employeeReportStatus"><option value="">Tất cả phiên làm việc</option><option value="OPEN">Đang chạy</option><option value="COMPLETED">Đã kết thúc</option></select><button class="btn" id="employeeReportExport">Xuất CSV</button><button class="btn primary" id="employeeReportReload">Xem báo cáo</button></div><div id="employeeReportBody" class="employee-report-body">Đang tải...</div></div>`;
  document.body.appendChild(box);document.body.classList.add('modal-open');
  const close=()=>{box.remove();document.body.classList.remove('modal-open')};
  box.querySelector('#employeeReportClose').onclick=close;box.onclick=e=>{if(e.target===box)close()};
  const key=e=>{if(e.key==='Escape'){document.removeEventListener('keydown',key);close()}};document.addEventListener('keydown',key);
  let currentReport={sessions:[]};
  const draw=d=>{const r=d.report||{};currentReport=r;const emp=r.employee||employee,s=r.summary||{},ops=r.operations||[],sessions=r.sessions||[];const eff=s.efficiency_percent==null?'Chưa có định mức':`${Number(s.efficiency_percent).toLocaleString('vi-VN')}%`;box.querySelector('#employeeReportBody').innerHTML=`<div class="employee-performance-profile"><div><b>${esc(emp.employee_code||employee.employee_no)} · ${esc(emp.employee_name||employee.name)}</b><span>${esc(emp.department||employee.department||'—')} · ${esc(emp.team||employee.team||'—')} · ${esc(emp.position||employee.position||'—')}</span></div><em>${esc(emp.employment_status||employee.employment_status||'')}</em></div><div class="employee-performance-kpis"><article><small>Phiên làm việc</small><b>${Number(s.session_count||0).toLocaleString('vi-VN')}</b><span>${Number(s.open_session_count||0)} đang mở</span></article><article><small>Thời gian làm</small><b>${fmtDuration(Number(s.work_seconds||0))}</b><span>${Number(s.work_days||0)} ngày có hoạt động</span></article><article><small>Sản lượng đạt</small><b>${Number(s.good_qty||0).toLocaleString('vi-VN')}</b><span>NG ${Number(s.defect_qty||0).toLocaleString('vi-VN')}</span></article><article><small>Tỷ lệ đạt</small><b>${Number(s.yield_percent||0).toLocaleString('vi-VN')}%</b><span>Hiệu suất ${eff}</span></article></div><section class="panel employee-report-section"><div class="panel-head"><div><h3>Năng lực theo Operation</h3><p>Thời gian, sản lượng và hiệu suất theo từng công đoạn.</p></div></div>${ops.length?`<div class="table-wrap"><table><thead><tr><th>Operation</th><th>Phiên làm việc</th><th>Thời gian</th><th>Sản lượng</th><th>Tỷ lệ đạt</th><th>Hiệu suất</th></tr></thead><tbody>${ops.map(x=>`<tr><td><b>${esc(x.po_code||'')} · ${esc(x.operation_code||'')}</b><br><small>${esc(x.operation_name||'')} · ${esc(x.part_code||'')}</small></td><td>${Number(x.session_count||0)}</td><td>${fmtDuration(Number(x.work_seconds||0))}</td><td>Đạt ${Number(x.good_qty||0).toLocaleString('vi-VN')}<br><small>NG ${Number(x.defect_qty||0).toLocaleString('vi-VN')}</small></td><td>${Number(x.yield_percent||0).toLocaleString('vi-VN')}%</td><td>${x.efficiency_percent==null?'Chưa có định mức':Number(x.efficiency_percent).toLocaleString('vi-VN')+'%'}</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">Chưa có Operation trong phạm vi này.</div>'}</section><section class="panel employee-report-section"><div class="panel-head"><div><h3>Phiên làm việc gần đây</h3><p>Chi tiết các phiên làm việc trong khoảng đã chọn.</p></div></div>${sessions.length?`<div class="table-wrap"><table><thead><tr><th>Phiên làm việc</th><th>Operation</th><th>Bắt đầu</th><th>Kết thúc</th><th>Thời gian</th><th>Sản lượng</th><th></th></tr></thead><tbody>${sessions.slice(0,200).map(x=>`<tr><td><b>#${x.session_id||x.id}</b><br><small>${esc(x.status||x.session_status||'')}</small></td><td><b>${esc(x.operation_code||'')}</b><br><small>${esc(x.po_code||'')} · ${esc(x.part_code||'')}</small></td><td>${fmt(x.started_at)}</td><td>${x.ended_at?fmt(x.ended_at):'Đang chạy'}</td><td>${fmtDuration(Number(x.duration_seconds||0))}</td><td>${MFUI.qtyLine({good:x.good_qty,defect:x.defect_qty,recorded:mfOutputRecorded(x)})}</td><td><button class="btn mini" data-open-session="${x.session_id||x.id}" data-started-at="${esc(x.started_at||'')}">Xem phiên làm việc</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">Chưa có phiên làm việc trong phạm vi này.</div>'}</section>`;
    // Related-session drill-down: leaves Employees (and this modal) behind,
    // recording how to get back so "← Quay lại Nhân viên" inside Session
    // Management restores the Employees list filters/scroll rather than
    // dropping the supervisor back on a blank/home screen.
    box.querySelectorAll('[data-open-session]').forEach(btn=>btn.onclick=()=>{
      AppNav.push(()=>openPage('employees',document.querySelector('[data-page="employees"]')));
      window.MESFLOW_EMPLOYEE_SESSION_CONTEXT={sessionId:Number(btn.dataset.openSession),startedAt:btn.dataset.startedAt,employeeLabel:`${employee.employee_no||''} · ${employee.name||''}`};
      close();
      openPage('session-management',document.querySelector('[data-page="session-management"]'));
    });
  };
  const load=async()=>{const body=box.querySelector('#employeeReportBody');body.innerHTML='Đang tải báo cáo...';try{const from=box.querySelector('#employeeReportFrom').value,to=box.querySelector('#employeeReportTo').value,status=box.querySelector('#employeeReportStatus').value;const d=await api(`/api/reports/employee-performance?employee_id=${encodeURIComponent(id)}&from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}&status=${encodeURIComponent(status)}&limit=20000`);draw(d)}catch(e){body.innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}};
  box.querySelectorAll('[data-days]').forEach(b=>b.onclick=()=>{box.querySelectorAll('[data-days]').forEach(x=>x.classList.remove('primary'));b.classList.add('primary');const to=new Date(),from=new Date();from.setDate(to.getDate()-Number(b.dataset.days)+1);box.querySelector('#employeeReportFrom').value=iso(from);box.querySelector('#employeeReportTo').value=iso(to);load()});
  box.querySelector('#employeeReportReload').onclick=load;box.querySelector('#employeeReportStatus').onchange=load;
  box.querySelector('#employeeReportExport').onclick=()=>{const rows=currentReport.sessions||[];if(!rows.length)return alert('Không có dữ liệu để xuất');const cols=['session_id','employee_code','employee_name','po_code','part_code','operation_code','operation_name','started_at','ended_at','duration_seconds','good_qty','defect_qty','standard_seconds_per_unit','station_code','status'],csv=[cols.join(','),...rows.map(r=>cols.map(c=>`"${String(r[c]??'').replaceAll('\"','\"\"')}"`).join(','))].join('\n'),a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));a.download=`mesflow-bao-cao-${employee.employee_no||id}-${box.querySelector('#employeeReportFrom').value}-${box.querySelector('#employeeReportTo').value}.csv`;a.click();URL.revokeObjectURL(a.href)};
  await load();
};
window.deleteEmployee=async id=>{if(!confirm('Xóa nhân viên này?'))return;try{await api(`/api/employees/${id}`,{method:'DELETE'});toast('Đã xóa nhân viên');await loadEmployees()}catch(e){alert(e.message)}};
function empInput(label,name,value='',type='text',cls=''){return `<label class="${cls}">${label}<input name="${name}" type="${type}" value="${esc(value??'')}"></label>`}
function employeeModal(item=null){
  const box=document.createElement('div');box.className='modal-backdrop';
  box.innerHTML=`<div class="modal employee-modal"><h2>${item?'Sửa thông tin nhân viên':'Thêm nhân viên'}</h2><form id="employeeForm"><div class="employee-form">${empInput('Mã nhân viên','employee_no',item?.employee_no||'')}${empInput('Họ và tên','name',item?.name||'')}${empInput('Bộ phận','department',item?.department||'')}${empInput('Tổ / Nhóm','team',item?.team||item?.department||'')}${empInput('Chức vụ','position',item?.position||'')}<label>Trạng thái<select name="employment_status">${['Đang làm','Thử việc','Đã nghỉ'].map(v=>`<option ${v===(item?.employment_status||'Đang làm')?'selected':''}>${v}</option>`).join('')}</select></label>${empInput('Ngày sinh','birth_date',item?.birth_date||'','date')}${empInput('Quê quán','hometown',item?.hometown||'')}${empInput('Điện thoại','phone',item?.phone||'')}${empInput('CCCD','identity_number',item?.identity_number||'')}${empInput('Ngày cấp CCCD','identity_issue_date',item?.identity_issue_date||'','date')}${empInput('Ngày vào làm','start_date',item?.start_date||'','date')}${empInput('Ngày nghỉ','end_date',item?.end_date||'','date')}<label class="employee-span2">Hợp đồng lần 1<textarea name="contract_1">${esc(item?.contract_1||'')}</textarea></label><label class="employee-span2">Hợp đồng lần 2<textarea name="contract_2">${esc(item?.contract_2||'')}</textarea></label><label class="employee-span3">Chỗ ở hiện tại<textarea name="current_address">${esc(item?.current_address||'')}</textarea></label></div><div class="modal-actions"><button type="button" class="btn" id="employeeCancel">Hủy</button><button class="btn primary" type="submit">Lưu nhân viên</button></div></form></div>`;
  document.body.appendChild(box);box.querySelector('#employeeCancel').onclick=()=>box.remove();
  box.querySelector('#employeeForm').onsubmit=async e=>{e.preventDefault();const f=e.target,p={};f.querySelectorAll('input,select,textarea').forEach(el=>p[el.name]=el.value);p.active=p.employment_status!=='Đã nghỉ';if(!p.employee_no.trim()||!p.name.trim())return alert('Mã nhân viên và họ tên không được để trống.');try{await api(item?`/api/employees/${item.id}`:'/api/employees',{method:item?'PATCH':'POST',body:JSON.stringify(p)});box.remove();toast(item?'Đã cập nhật nhân viên':'Đã thêm nhân viên');await loadEmployees()}catch(err){alert(err.message)}};
}

function operationExcelImportModal(reload){
  const box=document.createElement('div');box.className='modal-backdrop';
  box.innerHTML=`<div class="modal"><h2>Nhập Operation từ Excel</h2><p class="muted">Hỗ trợ file Operations do KIMEX xuất và file quy trình nhiều sheet của bản SQLite.</p><form id="excelImportForm"><label>File Excel<input id="excelFile" type="file" accept=".xlsx" required></label><div class="excel-mode"><label><input type="radio" name="excelMode" value="merge" checked> <b>Gộp</b> — thêm mới hoặc cập nhật theo operation_id</label><label><input type="radio" name="excelMode" value="replace"> <b>Thay toàn bộ</b> — xóa Operation hiện tại trước khi nhập</label></div><div id="excelResult"></div><div class="modal-actions"><button type="button" class="btn" id="excelCancel">Hủy</button><button class="btn primary" type="submit">Nhập Excel</button></div></form></div>`;
  document.body.appendChild(box);box.querySelector('#excelCancel').onclick=()=>box.remove();
  box.querySelector('#excelImportForm').onsubmit=async e=>{e.preventDefault();const file=box.querySelector('#excelFile').files[0];if(!file)return;const mode=box.querySelector('input[name="excelMode"]:checked').value;if(mode==='replace'&&!confirm('Chế độ Thay toàn bộ sẽ xóa phiên làm việc, Operation và Part hiện tại. Tiếp tục?'))return;const submit=e.submitter;submit.disabled=true;submit.textContent='Đang nhập...';const data=new FormData();data.append('file',file);data.append('mode',mode);try{const r=await fetch('/api/operations/import',{method:'POST',body:data});const d=await r.json().catch(()=>({}));if(!r.ok||d.ok===false){const detail=(d.errors||[]).join('\n')||d.detail||d.message||`HTTP ${r.status}`;throw new Error(detail)}box.querySelector('#excelResult').innerHTML=`<div class="excel-success"><b>${esc(d.message)}</b><div>Đã xử lý ${d.processed}, thêm ${d.inserted}, cập nhật ${d.updated}, tạo ${d.production_orders_created||0} PO và ${d.parts_created||0} Part.</div></div>`;toast('Đã nhập Excel');await reload()}catch(err){box.querySelector('#excelResult').innerHTML=`<div class="excel-error">${esc(err.message)}</div>`}finally{submit.disabled=false;submit.textContent='Nhập Excel'}};
}

function table(items,actions=false,res=''){if(!items.length)return '<div class="empty">Chưa có dữ liệu</div>';const keys=Object.keys(items[0]).filter(k=>!['password_hash'].includes(k)).slice(0,9);return `<div class="table-wrap"><table><thead><tr>${keys.map(k=>`<th>${pretty(k)}</th>`).join('')}${actions?'<th>Thao tác</th>':''}</tr></thead><tbody>${items.map(row=>`<tr>${keys.map(k=>`<td>${format(row[k])}</td>`).join('')}${actions?`<td><button class="btn" onclick='editById(${JSON.stringify(res)},${JSON.stringify(String(row.id))})'>Sửa</button> <button class="btn danger" onclick='removeById(${JSON.stringify(res)},${JSON.stringify(String(row.id))})'>Xóa</button></td>`:''}</tr>`).join('')}</tbody></table></div>`}
function format(v){if(v===null||v===undefined)return '';if(typeof v==='boolean')return `<span class="badge">${v?'Có':'Không'}</span>`;if(typeof v==='object')return esc(JSON.stringify(v));return esc(String(v))}
const MESFLOW_TIMEZONE='Asia/Ho_Chi_Minh';
const HCM_DATE_TIME=new Intl.DateTimeFormat('vi-VN',{timeZone:MESFLOW_TIMEZONE,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
function fmt(d){if(!d)return '—';const value=new Date(d);return Number.isNaN(value.getTime())?'—':HCM_DATE_TIME.format(value)}
// ---------------------------------------------------------------------------
// Thời gian DỰ KIẾN — một nguồn tính duy nhất cho Template detail và PO detail.
//
// Vì sao tách hàm riêng: cả hai màn cùng cần "dự kiến cho 1 sản phẩm", "tổng
// dự kiến" và "vượt dự kiến". Nếu mỗi màn tự nhân standard_seconds_per_unit
// với một quantity riêng thì hai màn sẽ lệch nhau ngay lần đầu ai đó sửa một
// bên. Công thức total = standard_seconds_per_unit × quantity là đúng RULE
// ĐANG CÓ của hệ thống (analytics.py: expected_seconds += std * qty) — không
// chia theo số người/máy, vì code hiện tại không chia.
//
// Quy ước an toàn: thiếu dữ liệu thì trả null và hiển thị "—", KHÔNG bao giờ
// tự giả định quantity=1 rồi gọi đó là "tổng". Mọi input đều đi qua
// Number.isFinite nên null/undefined/''/NaN/Infinity không bao giờ lọt ra UI.
const EXPECTED_EMPTY='—';
function expectedTiming({perUnitSeconds,quantity,elapsedSeconds,totalSecondsOverride}={}){
  const num=v=>{const n=Number(v);return Number.isFinite(n)?n:null};
  const perUnit=num(perUnitSeconds),qty=num(quantity),elapsed=num(elapsedSeconds),
        canonical=num(totalSecondsOverride);
  const hasPerUnit=perUnit!==null&&perUnit>0;
  const hasQty=qty!==null&&qty>0;
  const hasElapsed=elapsed!==null&&elapsed>0;
  // Ưu tiên tổng canonical nếu hệ thống đã có sẵn; nếu không thì mới nhân.
  const total=canonical!==null&&canonical>0?canonical:(hasPerUnit&&hasQty?perUnit*qty:null);
  const overrun=total!==null&&hasElapsed&&elapsed>total?elapsed-total:0;
  return {hasPerUnit,hasQty,hasElapsed,
          perUnitSeconds:hasPerUnit?perUnit:null,quantity:hasQty?qty:null,
          totalSeconds:total,elapsedSeconds:hasElapsed?elapsed:null,
          overrunSeconds:overrun,isOverrun:overrun>0};
}
function expectedPerUnitText(t){return t.hasPerUnit?fmtDuration(t.perUnitSeconds):EXPECTED_EMPTY}
function expectedTotalText(t){return t.totalSeconds!==null?fmtDuration(t.totalSeconds):EXPECTED_EMPTY}
// Nhãn nói rõ "cho 1 sản phẩm" — con số trần khiến người dùng tưởng là tổng.
function expectedPerUnitHtml(t){
  return `<span class="time-metric expected"><small>Dự kiến / 1 sản phẩm</small><b>${expectedPerUnitText(t)}</b></span>`;
}
function expectedTotalHtml(t){
  return `<span class="time-metric expected total"><small>Tổng thời gian dự kiến</small><b>${expectedTotalText(t)}</b></span>`;
}
// Ba trạng thái phải phân biệt được bằng CHỮ, không chỉ bằng màu.
function expectedTimingHtml(t,{showTotal=true,showPerUnit=true}={}){
  const parts=[];
  if(t.hasElapsed)parts.push(`<span class="time-metric actual"><small>Đã làm</small><b>${fmtDuration(t.elapsedSeconds)}</b></span>`);
  if(showPerUnit)parts.push(expectedPerUnitHtml(t));
  if(showTotal)parts.push(expectedTotalHtml(t));
  if(t.isOverrun)parts.push(`<span class="time-metric overrun"><small>Chậm hơn dự kiến</small><b>${fmtDuration(t.overrunSeconds)}</b></span>`);
  return `<span class="time-metrics">${parts.join('')}</span>`;
}
function fmtDuration(value){const seconds=Math.max(0,Number(value||0));const hours=Math.floor(seconds/3600),minutes=Math.floor((seconds%3600)/60),secs=Math.floor(seconds%60);if(hours)return `${hours}g ${String(minutes).padStart(2,'0')}p`;if(minutes)return `${minutes} phút`;return `${secs} giây`}
// "Người làm" cho Operation: chỉ người có session đang chạy (active_workers,
// nguồn xác thực là work_sessions.status='OPEN'), KHÔNG suy ra từ việc từng
// xuất hiện trong Operation. running_sessions=0 -> không hiện tên lịch sử.
// Field report (2026-09-08, same-day follow-up): this used to read
// active_workers (currently-OPEN-session people only) -- the exact same
// mismatch the day_contributors fix below already fixed for the
// breakdown lines, just one level up: the BOLD NAME here could show two
// people who just started (0 output yet) while the REAL contributor for
// today's Đạt/NG/Sửa right underneath was someone else entirely, not
// even named in this title. Now reads day_contributors (everyone with
// today's activity on this Operation, open or closed), same sort as
// activeWorkersBreakdown() -- the name at the top and the numbers right
// below it are now about the same people.
function activeWorkersLabel(x){const workers=(Array.isArray(x.day_contributors)?x.day_contributors:[]).slice().sort((a,b)=>Number(b.good_qty||0)-Number(a.good_qty||0));return workers.length?esc(workers.map(w=>w.name).join(', ')):'Không có người đang làm'}
// Field report (2026-09-08): "Trong ca: Đạt/NG/Sửa" only ever showed the
// Operation's combined total, even with several people on it at once --
// no way to tell who contributed what. One small line per person with ANY
// session (open or closed) in today's shift window, each with their own
// Đạt/NG/Sửa (analytics.py's emp_rollup) -- in ADDITION to the existing
// combined "Trong ca" line, not replacing it.
//
// Real bug found live (2026-09-08, same-day follow-up report): the first
// cut read x.active_workers (currently-OPEN-session people only) instead
// of x.day_contributors (everyone who actually has a session counted in
// today's total) -- looked exactly like "0 0" garbage next to two real
// names whenever both of today's currently-active people just started
// and hadn't reported anything yet THIS session, while a third person who
// already closed out the real numbers earlier isn't "active" any more and
// so never appeared. Sorted by good_qty desc -- whoever actually produced
// the numbers shows first, which is the whole point of this breakdown.
// Field report (2026-09-08): "Đạt 0 · NG 0" next to a real person's name
// reads as "confirmed zero output", not "hasn't reported anything yet" --
// exactly the ambiguity that triggered a same-day bug report on this same
// screen.
//
// Bản vá 2026-09-08 đoán trạng thái từ chính con số: cả ba đều 0 thì coi là
// chưa nhập. Đoán như thế sai ở ca ngược lại -- một session người thật đã
// chốt đúng 0 đạt / 0 NG bị giấu thành "—", tức là mất đúng cái thông tin
// đắt nhất ("đã kiểm, không ra được sản phẩm nào"). Và nó vẫn không cứu
// được những chỗ khác trên cùng màn này in thẳng `Đạt ${x.day_good_qty}`.
//
// Nay trạng thái "đã chốt hay chưa" đi kèm dữ liệu (output_recorded /
// recorded_session_count, xem daily_sessions()/daily_progress()), và MỘT
// hàm dựng duy nhất -- MFUI.qtyLine() -- lo phần hiển thị cho mọi màn.
// --- Mật độ nhãn thang giờ --------------------------------------------
//
// Đo rồi mới quyết, không dùng bảng breakpoint. Bảng cứng sai ngay khi cột
// tên trái / cột tổng hợp phải đổi bề rộng (chúng đổi ở 1150px), và sai cả
// khi khoảng nhìn dài ngắn khác nhau (ca 8 tiếng so với cả ngày 25 tiếng ra
// số mốc khác hẳn). Đo bề rộng thật của thang VÀ của chính cái nhãn rồi giữ
// lại nhiều nhãn nhất mà vẫn đủ khoảng cách -- đúng ở mọi bề rộng, kể cả bề
// rộng chưa ai nghĩ tới.
//
// Chỉ ẨN NHÃN, không dời vị trí. Vạch lưới đi theo đúng tập nhãn còn lại để
// lưới, nhãn và thanh session luôn nằm trên cùng một mốc -- thang giờ lệch
// thì nó nói dối, tệ hơn nhiều so với hiện ít mốc.
// SCALE_LABEL_GAP là khoảng hở MÉP-TỚI-MÉP giữa hai nhãn, tính bằng pixel.
const SCALE_LABEL_GAP=10;
function layoutTimelineScale(root=document){
  const scale=root&&root.querySelector&&root.querySelector('.employee-day-scale');
  if(!scale)return;
  const marks=[...scale.querySelectorAll('.shift-scale-mark')];
  if(!marks.length)return;
  marks.forEach(m=>{m.hidden=false;m.classList.remove('first','last')});
  const width=scale.clientWidth;
  // Thang đang bị ẩn (<=1150px thì .employee-day-head là display:none) thì
  // không đo được gì -- để nguyên, lần resize sau rộng ra sẽ tính lại.
  if(!width)return;
  const lastIndex=marks.length-1;
  // Nhãn đầu canh TRÁI và nhãn cuối canh PHẢI (hai luật transform riêng trong
  // ui.css), còn các nhãn giữa canh GIỮA. Hộp của chúng vì thế lệch nhau nửa
  // bề rộng chữ. Tính hộp thật theo từng vai trò thay vì coi mọi nhãn đều
  // canh giữa: giả định đó làm nhãn đầu ăn lấn sang nhãn kế tiếp đúng w/2
  // pixel -- đủ để "00:00" và "01:00" chạm nhau ở 1920px dù công thức tưởng
  // như đã chừa 10px.
  const boxOf=(mark,index)=>{
    const center=parseFloat(mark.style.left)/100*width,w=mark.offsetWidth;
    if(index===0)return [center,center+w];
    if(index===lastIndex)return [center-w,center];
    return [center-w/2,center+w/2];
  };
  const boxes=marks.map(boxOf);
  const kept=[0];
  for(let i=1;i<lastIndex;i++){
    if(boxes[i][0]-boxes[kept[kept.length-1]][1]>=SCALE_LABEL_GAP)kept.push(i);
  }
  // Mốc cuối là biên khoảng nhìn -- luôn phải đọc được. Bị chen thì bỏ mốc
  // TRƯỚC nó, không bỏ nó.
  if(lastIndex>0){
    while(kept.length>1&&boxes[lastIndex][0]-boxes[kept[kept.length-1]][1]<SCALE_LABEL_GAP)kept.pop();
    kept.push(lastIndex);
  }
  const visible=new Set(kept.map(i=>marks[i].dataset.minute));
  marks.forEach(m=>{m.hidden=!visible.has(m.dataset.minute)});
  marks[0].classList.add('first');
  if(kept.length>1)marks[lastIndex].classList.add('last');
  root.querySelectorAll('.shift-grid-line[data-minute]').forEach(line=>{
    line.hidden=!visible.has(line.dataset.minute);
  });
}
// Đổi bề rộng thì phải tính lại mật độ, mà không cần tải lại dữ liệu. Một
// observer duy nhất cho cả trang, gỡ ở đầu mỗi lần dựng Dashboard để không
// tích lại qua các lần điều hướng.
let timelineScaleObserver=null;
function watchTimelineScale(host){
  if(timelineScaleObserver){timelineScaleObserver.disconnect();timelineScaleObserver=null}
  if(!host||typeof ResizeObserver==='undefined')return;
  timelineScaleObserver=new ResizeObserver(()=>layoutTimelineScale(host));
  timelineScaleObserver.observe(host);
}
// "Bản ghi này đã chốt sản lượng chưa?" -- luật nghiệp vụ, nên nằm ở đây chứ
// không ở core/ui.js: tầng nền cố ý không biết tên cột nào của MESFlow (xem
// tests/test_v71_ui_foundation.py).
//
// Đọc từ nguồn sự thật của API (daily_sessions().output_recorded), KHÔNG suy
// ra từ chính con số. Nhánh dự phòng chỉ dành cho payload cũ chưa có field:
// giữ nguyên luật của backend (CLOSED + đã xác nhận, hoặc đã có số dương)
// thay vì âm thầm coi mọi thứ là đã chốt -- một Kiosk/agent chưa nâng cấp
// không được phép làm màn hình nói sai. Nhận cả session_status lẫn status vì
// hai endpoint đặt tên khác nhau cho cùng một cột.
function mfOutputRecorded(x){
  x=x||{};
  if(typeof x.output_recorded==='boolean')return x.output_recorded;
  const num=v=>Number(v||0);
  const positive=num(x.good_qty)>0||num(x.defect_qty)>0||num(x.rework_qty)>0||num(x.scrap_qty)>0;
  const closed=String(x.session_status||x.status||'').toUpperCase()==='CLOSED';
  const confirmed=x.quantity_confirmed===undefined?true:!!x.quantity_confirmed;
  return positive||(closed&&confirmed);
}
// Cùng câu hỏi ở mức Operation/ngày: tổng của ngày có nghĩa "đã chốt" hay
// chỉ là tổng rỗng của những session chưa ai nhập gì?
// recorded_session_count do daily_progress() đếm trên ĐÚNG cửa sổ thời gian
// đang cộng day_good_qty/day_defect_qty, nên hai con số luôn nói cùng một
// chuyện. Không có field (payload cũ) thì lùi về chính con số -- tổng dương
// thì chắc chắn đã có người nhập.
function opOutputRecorded(x){
  if(x.recorded_session_count!==undefined)return Number(x.recorded_session_count||0)>0;
  return Number(x.day_good_qty||0)>0||Number(x.day_defect_qty||0)>0||Number(x.day_rework_qty||0)>0||Number(x.day_scrap_qty||0)>0;
}
function activeWorkersBreakdown(x){const workers=(Array.isArray(x.day_contributors)?x.day_contributors:[]).slice().sort((a,b)=>Number(b.good_qty||0)-Number(a.good_qty||0));return workers.map(w=>`<small class="op-worker-line">${esc(w.name)}: ${MFUI.qtyLine({good:w.good_qty,defect:w.defect_qty,rework:w.rework_qty,recorded:Number(w.recorded_sessions||0)>0})}</small>`).join('')}
// "Previously participated" now excludes whoever activeWorkersLabel() above
// already names (day_contributors, not just active_workers) -- otherwise a
// closed-session contributor already shown by name in the title AND in the
// breakdown would ALSO get listed here as if they were somehow separate.
function activeWorkersTitle(x){const shownIds=new Set((Array.isArray(x.day_contributors)?x.day_contributors:[]).map(w=>w.employee_id)),previous=(Array.isArray(x.all_participants)?x.all_participants:[]).filter(w=>!shownIds.has(w.employee_id));return previous.length?`Đã tham gia trước đó: ${previous.map(w=>w.name).join(', ')}`:''}
function toLocalInput(value){
  if(!value)return '';
  const d=new Date(value); if(Number.isNaN(d.getTime()))return '';
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:MESFLOW_TIMEZONE,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(d).filter(x=>x.type!=='literal').map(x=>[x.type,x.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}
function toLocalDateInput(value){return toLocalInput(value).slice(0,10)}
function localInputToIso(value,endOfDay=false){
  if(!value)return null;
  const text=String(value),normalized=text.length===10?`${text}T${endOfDay?'23:59:59':'00:00:00'}+07:00`:text.length===16?`${text}:00+07:00`:`${text}+07:00`;
  const d=new Date(normalized);
  return Number.isNaN(d.getTime())?null:d.toISOString();
}
function poPlannedDateField(label,name,value=''){
  return `<label>${label}<input name="${name}" type="date" value="${esc(value)}"></label>`;
}
function canStartProductionOrder(status){return ['DRAFT','PLANNED','RELEASED','PAUSED'].includes(String(status||'').trim().toUpperCase())}
window.startProductionOrder=async function(id,code,returnTo='list'){
  try{
    let po=window.poDetail?.po?.id===id?window.poDetail.po:(window.poItems||[]).find(x=>Number(x.id)===Number(id));
    let partCount=window.poDetail?.po?.id===id?window.poDetail.parts.length:null,opCount=window.poDetail?.po?.id===id?window.poDetail.ops.length:null;
    // Hoi dung PO nay, khong nap ca danh muc roi loc: danh sach tong quat cat
    // theo limit truoc khi tra ve, nen voi bang operations lon thi Part/OP cua
    // PO cu bi day ra ngoai cua so va so dem o day ra 0.
    if(!po||partCount===null){const [pd,parts,ops]=await Promise.all([api(`/api/production-orders/${id}`),api(`/api/parts?production_order_id=${id}&limit=1000`),api(`/api/operations?production_order_id=${id}&limit=1000`)]);po=pd.item;partCount=(parts.items||[]).length;opCount=(ops.items||[]).length}
    const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal po-start-modal" role="dialog" aria-modal="true" aria-labelledby="poStartTitle"><div class="modal-workflow-head"><div><h2 id="poStartTitle">Bắt đầu sản xuất</h2><p>Kiểm tra nhanh trước khi đưa PO vào xưởng.</p></div><button class="btn" type="button" data-close-start>Đóng</button></div><div class="po-start-summary"><span><small>Production Order</small><b>${esc(po.code)} · ${esc(po.product||'')}</b></span><span><small>Số lượng kế hoạch</small><b>${format(po.planned_quantity||0)}</b></span><span><small>Cấu trúc</small><b>${partCount} Part · ${opCount} Operation</b></span><span><small>Thời gian dự kiến</small><b>${po.planned_start_at?fmt(po.planned_start_at):'Chưa đặt'} → ${po.planned_end_at?fmt(po.planned_end_at):(po.due_date||'Chưa đặt')}</b></span></div><div class="modal-inline-error hidden" id="poStartError" role="alert"></div><div class="modal-actions"><button class="btn" type="button" data-close-start>Hủy</button><button class="btn primary" type="button" id="poStartConfirm">Bắt đầu sản xuất</button></div></div>`;document.body.appendChild(box);
    const close=()=>box.remove();box.querySelectorAll('[data-close-start]').forEach(x=>x.onclick=close);box.onclick=e=>{if(e.target===box)close()};
    box.querySelector('#poStartConfirm').onclick=async e=>{const button=e.currentTarget,error=box.querySelector('#poStartError');button.disabled=true;button.textContent='Đang bắt đầu…';error.classList.add('hidden');try{const d=await api(`/api/production-orders/${id}/start`,{method:'POST',body:'{}'});close();toast(d.already_started?`${code} đang chạy`:`Đã bắt đầu ${code} · ${Number(d.operation_count||0)} Operation sẵn sàng`);if(returnTo==='dashboard')await renderDashboard();else if(returnTo==='detail')await openProductionOrder(id,{pushNav:false});else await renderProductionOrders()}catch(err){error.textContent=err.message||'Không thể bắt đầu PO. Thử lại.';error.classList.remove('hidden');button.disabled=false;button.textContent='Bắt đầu sản xuất'}};
    box.querySelector('#poStartConfirm').focus();return true;
  }catch(e){toast(`Không mở được xác nhận Start PO: ${e.message}`);return false}
};
function pretty(k){return k.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase())}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
window.editById=async(res,id)=>{const d=await api(`/api/${res}/${id}`);editModal(res,d.item,resources[res])};window.removeById=async(res,id)=>{if(!confirm('Xóa bản ghi này?'))return;try{await api(`/api/${res}/${id}`,{method:'DELETE'});toast('Đã xóa');openPage(res)}catch(e){alert(e.message)}};
function editModal(res,item,cfg){const fields=cfg.fields;const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal"><h2>${item?'Sửa':'Thêm'} ${cfg.title}</h2><form id="entityForm"><div class="form-grid">${fields.map(f=>fieldHtml(f,item?.[f])).join('')}</div><div class="modal-actions"><button type="button" class="btn" id="cancel">Hủy</button><button class="btn primary" type="submit">Lưu</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('#entityForm').onsubmit=async e=>{e.preventDefault();const data={};for(const f of fields){const el=e.target.elements[f];let v=el.type==='checkbox'?el.checked:el.value;if(el.dataset.type==='number'&&v!=='')v=Number(v);if(v!=='')data[f]=v}try{await api(item?`/api/${res}/${item.id}`:`/api/${res}`,{method:item?'PATCH':'POST',body:JSON.stringify(data)});box.remove();toast('Đã lưu');openPage(res)}catch(err){alert(err.message)}}}
function fieldHtml(f,v){const bool=['active'].includes(f);const num=/(_id|quantity|sort_order)$/.test(f)||['planned_quantity','plan_quantity'].includes(f);if(bool)return `<label>${pretty(f)}<input name="${f}" type="checkbox" ${v!==false?'checked':''}></label>`;return `<label>${pretty(f)}<input name="${f}" value="${esc(v??'')}" ${num?'type="number" data-type="number"':'type="text"'}></label>`}

async function renderWorkingCalendar(){
  if(dashboardTimer){clearInterval(dashboardTimer);dashboardTimer=null}
  title.textContent='Ca làm việc';subtitle.textContent='Cấu hình ca dùng chung cho Dashboard, phiên làm việc, ngày công và cảnh báo cuối ca';
  content.innerHTML=`<div class="page-shell">
  <div class="page-header"><div class="page-header-actions"><button class="btn primary" id="addShift">+ Thêm ca</button></div></div>
  <section class="content-panel"><div class="content-panel-head"><div><h3>Ca đang áp dụng</h3></div></div><div class="content-panel-body" id="shiftList">Đang tải...</div></section>
</div><div id="shiftEditor" class="shift-edit-backdrop hidden" role="dialog" aria-modal="true"><div class="panel shift-edit-card"><div class="shift-edit-head"><div><h2 id="shiftEditorTitle">Chỉnh sửa ca</h2><p id="shiftEditorHint"></p></div><button type="button" class="btn" id="closeShiftEditor">Đóng</button></div><form id="shiftEditorForm"><div id="shiftEditorBody"></div><div class="panel-actions shift-edit-actions"><button type="button" class="btn" id="cancelShiftEditor">Hủy</button><button type="submit" class="btn primary">Lưu ca làm việc</button></div></form></div></div>`;
  const data=await api('/api/settings/work-shifts');let shifts=(data.items||[]).map(x=>JSON.parse(JSON.stringify(x)));let editIndex=-1,editSnapshot=null,editorNew=false;
  const hm=m=>Number(m)===1440?'24:00':`${String(Math.floor((Number(m)%1440)/60)).padStart(2,'0')}:${String(Number(m)%60).padStart(2,'0')}${Number(m)>1440?' ngày hôm sau':''}`;
  const clockOnly=m=>`${String(Math.floor((Number(m)%1440)/60)).padStart(2,'0')}:${String(Number(m)%60).padStart(2,'0')}`;
  const minuteFromClock=value=>{const [h,m]=String(value||'00:00').split(':').map(Number);return (Number(h)||0)*60+(Number(m)||0)};
  const isEndOfDay=end=>String(end||'').slice(0,5)==='00:00';
  const isCrossMidnight=(start,end)=>!isEndOfDay(end)&&minuteFromClock(end)<minuteFromClock(start);
  const shiftMinute=(clock,anchorStart,cross,isEnd=false)=>{let minute=minuteFromClock(clock),anchor=minuteFromClock(anchorStart);if(isEnd&&minute===0&&anchor>0)return 1440;if(cross&&minute<anchor)minute+=1440;return minute};
  const weekdays=a=>['T2','T3','T4','T5','T6','T7','CN'].filter((_,i)=>(a||[]).includes(i)).join(', ')||'Chưa chọn';
  const workSummary=s=>(s.intervals||[]).filter(x=>x.interval_type==='WORK').map(x=>`${hm(x.start_minute)}–${hm(x.end_minute)}`).join(' · ')||'Chưa có giờ làm';
  const breakSummary=s=>(s.intervals||[]).filter(x=>x.interval_type==='BREAK').map(x=>`${hm(x.start_minute)}–${hm(x.end_minute)}`).join(' · ')||'Không có';
  const saveShifts=async()=>{const saved=await api('/api/settings/work-shifts',{method:'PUT',body:JSON.stringify({items:shifts})});shifts=(saved.items||[]).map(x=>JSON.parse(JSON.stringify(x)));drawList();return saved};
  const drawList=()=>{const el=document.getElementById('shiftList');if(!shifts.length){el.innerHTML='<div class="empty">Chưa có ca làm việc.</div>';return}el.innerHTML=`<div class="table-wrap"><table><thead><tr><th>Ca</th><th>Khung giờ</th><th>Khoảng nghỉ</th><th>Ngày áp dụng</th><th>Giờ công</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>${shifts.map((s,i)=>`<tr><td><strong>${esc(s.name)}</strong><small class="cell-sub">${esc(s.code)}${s.cross_midnight?' · Qua nửa đêm':''}</small></td><td>${esc(workSummary(s))}</td><td>${esc(breakSummary(s))}</td><td>${esc(weekdays(s.working_weekdays))}</td><td>${Math.round(Number(s.target_minutes||0)/6)/10} giờ</td><td><span class="badge ${s.active!==false?'success':'muted'}">${s.active!==false?'Đang dùng':'Tạm tắt'}</span></td><td><div class="shift-list-actions"><button class="btn" data-edit-shift="${i}">Sửa</button><button class="btn danger" data-delete-shift="${i}" ${shifts.length===1?'disabled title="Phải giữ ít nhất một ca"':''}>Xóa</button></div></td></tr>`).join('')}</tbody></table></div>`;document.querySelectorAll('[data-edit-shift]').forEach(b=>b.onclick=()=>openEditor(Number(b.dataset.editShift)));document.querySelectorAll('[data-delete-shift]').forEach(b=>b.onclick=async()=>{const i=Number(b.dataset.deleteShift),item=shifts[i];if(!item||shifts.length===1||!confirm(`Xóa ${item.name}? Thao tác này cập nhật lịch dùng chung.`))return;const previous=shifts.slice();shifts.splice(i,1);try{await saveShifts();toast('Đã xóa ca làm việc')}catch(err){shifts=previous;drawList();alert(err.message)}})};
  const intervalRow=(iv,ii,total)=>`<div class="shift-interval shift-interval-friendly" data-interval="${ii}"><span class="shift-row-number" aria-hidden="true">${ii+1}</span><label>Từ giờ<input type="text" class="time-24h-input" inputmode="numeric" pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]" maxlength="5" placeholder="HH:mm" autocomplete="off" name="start_time" value="${clockOnly(iv.start_minute)}" required></label><label>Đến giờ<input type="text" class="time-24h-input" inputmode="numeric" pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]" maxlength="5" placeholder="HH:mm" autocomplete="off" name="end_time" value="${clockOnly(iv.end_minute)}" required></label><label>Loại khoảng thời gian<select name="interval_type"><option value="WORK" ${iv.interval_type==='WORK'?'selected':''}>Làm việc</option><option value="BREAK" ${iv.interval_type==='BREAK'?'selected':''}>Nghỉ</option></select></label><label>Nhãn <small>(không bắt buộc)</small><input name="label" value="${esc(iv.label||'')}" placeholder="Ví dụ: Nghỉ trưa"></label><div class="shift-row-actions"><button type="button" class="btn shift-move" data-move-interval="${ii}" data-direction="-1" ${ii===0?'disabled':''} title="Đưa lên" aria-label="Đưa khoảng ${ii+1} lên">↑</button><button type="button" class="btn shift-move" data-move-interval="${ii}" data-direction="1" ${ii===total-1?'disabled':''} title="Đưa xuống" aria-label="Đưa khoảng ${ii+1} xuống">↓</button><button type="button" class="btn danger shift-remove" data-remove-interval="${ii}" title="Xóa khoảng thời gian" aria-label="Xóa khoảng ${ii+1}">Xóa</button></div></div>`;
  const updateShiftHint=()=>{const f=document.getElementById('shiftEditorForm');if(!f)return;const start=f.elements.anchor_start?.value||'08:00',end=f.elements.anchor_end?.value||'17:00',cross=isCrossMidnight(start,end),endOfDay=isEndOfDay(end);const hint=document.getElementById('shiftAutoHint');if(hint)hint.innerHTML=cross?`<strong>Ca qua nửa đêm:</strong> ${esc(start)} → ${esc(end)} ngày hôm sau`:endOfDay?`<strong>Khung ca:</strong> ${esc(start)} → 24:00 (kết thúc trong ngày)`:`<strong>Khung ca:</strong> ${esc(start)} → ${esc(end)}`};
  const syncWorkEdges=()=>{const f=document.getElementById('shiftEditorForm');if(!f)return;const workRows=[...f.querySelectorAll('.shift-interval')].filter(r=>r.querySelector('[name="interval_type"]')?.value==='WORK');if(workRows.length){workRows[0].querySelector('[name="start_time"]').value=f.elements.anchor_start.value;workRows[workRows.length-1].querySelector('[name="end_time"]').value=f.elements.anchor_end.value}updateShiftHint()};
  const analyzeIntervals=()=>{const f=document.getElementById('shiftEditorForm');if(!f)return {errors:[],warnings:[],items:[]};const anchorStart=f.elements.anchor_start?.value||'08:00',anchorEnd=f.elements.anchor_end?.value||'17:00',cross=isCrossMidnight(anchorStart,anchorEnd),endOfDay=isEndOfDay(anchorEnd);const rows=[...f.querySelectorAll('.shift-interval')];const items=rows.map((row,index)=>{let start=shiftMinute(row.querySelector('[name="start_time"]').value,anchorStart,cross,false),end=shiftMinute(row.querySelector('[name="end_time"]').value,anchorStart,cross,endOfDay&&index===rows.length-1);if(cross&&end<=start)end+=1440;return {index,start,end,type:row.querySelector('[name="interval_type"]').value,label:row.querySelector('[name="label"]').value.trim()}});const errors=[],warnings=[];items.forEach((item,index)=>{if(item.end<=item.start)errors.push(`Dòng ${index+1}: giờ kết thúc phải sau giờ bắt đầu.`);if(index){const previous=items[index-1];if(item.start<previous.end)errors.push(`Dòng ${index} và ${index+1} đang bị trùng thời gian.`);else if(item.start>previous.end)warnings.push(`Có khoảng trống ${hm(previous.end)}–${hm(item.start)} giữa dòng ${index} và ${index+1}.`)}});return {errors,warnings,items}};
  const drawSchedulePreview=()=>{const result=analyzeIntervals(),status=document.getElementById('shiftValidation'),preview=document.getElementById('shiftPreview');if(status){const messages=[...result.errors,...result.warnings];status.className=`shift-validation ${result.errors.length?'has-error':result.warnings.length?'has-warning':'is-valid'}`;status.innerHTML=messages.length?messages.map(x=>`<p>${esc(x)}</p>`).join(''):'<p>Lịch liên tục, không trùng và sẵn sàng lưu.</p>'}if(preview){preview.innerHTML=result.items.length?result.items.map(item=>`<div class="shift-preview-row ${item.type==='BREAK'?'is-break':'is-work'}"><time>${hm(item.start)}–${hm(item.end)}</time><strong>${item.type==='BREAK'?'Nghỉ':'Làm việc'}</strong><span>${esc(item.label||'Không có nhãn')}</span></div>`).join(''):'<div class="empty compact">Chưa có khoảng thời gian để xem trước.</div>'}return result};
  const bindShiftEditorLive=()=>{const f=document.getElementById('shiftEditorForm');if(!f)return;f.elements.anchor_start?.addEventListener('change',syncWorkEdges);f.elements.anchor_end?.addEventListener('change',syncWorkEdges);f.querySelectorAll('.shift-interval input,.shift-interval select').forEach(control=>{control.addEventListener('input',drawSchedulePreview);control.addEventListener('change',drawSchedulePreview)});updateShiftHint();drawSchedulePreview()};
  const drawEditor=()=>{const s=shifts[editIndex],intervals=s.intervals||[];document.getElementById('shiftEditorTitle').textContent=s.id?`Chỉnh sửa ${s.name}`:'Thêm ca làm việc';document.getElementById('shiftEditorHint').textContent='Giờ dùng hệ 24h HH:mm (ví dụ 07:30, 13:00, 22:15). Không dùng AM/PM. Các thay đổi được kiểm tra trước khi lưu.';document.getElementById('shiftEditorBody').innerHTML=`<section class="shift-editor-section"><div class="shift-edit-grid shift-edit-grid-friendly"><label>Mã ca<input name="code" value="${esc(s.code)}" ${s.id?'readonly':''} required></label><label>Tên ca<input name="name" value="${esc(s.name)}" required></label><label>Bắt đầu ca<input type="text" class="time-24h-input" inputmode="numeric" pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]" maxlength="5" placeholder="HH:mm" autocomplete="off" name="anchor_start" value="${esc(s.anchor_start)}" required></label><label>Kết thúc ca<input type="text" class="time-24h-input" inputmode="numeric" pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]" maxlength="5" placeholder="HH:mm" autocomplete="off" name="anchor_end" value="${esc(s.anchor_end)}" required></label><label>Giờ công mục tiêu<input type="number" name="target_hours" min="0.25" max="24" step="0.25" value="${Math.round(Number(s.target_minutes||480)/6)/10}" required><small>Ví dụ: 8 giờ</small></label><label class="check"><input type="checkbox" name="active" ${s.active!==false?'checked':''}> Đang sử dụng</label></div><div id="shiftAutoHint" class="shift-auto-hint"></div><fieldset class="shift-weekdays"><legend>Ngày làm việc</legend>${['T2','T3','T4','T5','T6','T7','CN'].map((x,i)=>`<label><input type="checkbox" name="weekday" value="${i}" ${(s.working_weekdays||[]).includes(i)?'checked':''}>${x}</label>`).join('')}</fieldset></section><section class="shift-editor-section"><div class="shift-section-head"><div><h3>Các khoảng thời gian</h3><p>Mỗi dòng là một khoảng liên tiếp trong ca. Dùng mũi tên để thay đổi thứ tự.</p></div><button type="button" class="btn" id="addShiftInterval">+ Thêm khoảng thời gian</button></div><div class="shift-interval-list">${intervals.map((iv,ii)=>intervalRow(iv,ii,intervals.length)).join('')}</div><div id="shiftValidation" class="shift-validation" aria-live="polite"></div></section><section class="shift-editor-section shift-preview-section"><div class="shift-section-head"><div><h3>Xem trước lịch trong ngày</h3><p>Kiểm tra nhanh toàn bộ lịch theo đúng thứ tự sẽ áp dụng.</p></div></div><div id="shiftPreview" class="shift-preview"></div></section>`;document.getElementById('addShiftInterval').onclick=()=>{shifts[editIndex]=collectEditor();const current=shifts[editIndex];current.intervals=current.intervals||[];const last=current.intervals[current.intervals.length-1],start=last?Number(last.end_minute):minuteFromClock(current.anchor_start);current.intervals.push({interval_type:'WORK',start_minute:start,end_minute:start+60,label:'',sort_order:999});drawEditor()};document.querySelectorAll('[data-remove-interval]').forEach(b=>b.onclick=()=>{shifts[editIndex]=collectEditor();shifts[editIndex].intervals.splice(Number(b.dataset.removeInterval),1);drawEditor()});document.querySelectorAll('[data-move-interval]').forEach(b=>b.onclick=()=>{shifts[editIndex]=collectEditor();const from=Number(b.dataset.moveInterval),to=from+Number(b.dataset.direction),items=shifts[editIndex].intervals;if(to<0||to>=items.length)return;[items[from],items[to]]=[items[to],items[from]];drawEditor()});bindShiftEditorLive()};
  const openEditor=(i,isNew=false)=>{editIndex=i;editorNew=isNew;editSnapshot=JSON.parse(JSON.stringify(shifts[i]));document.getElementById('shiftEditor').classList.remove('hidden');drawEditor()};
  const closeEditor=keep=>{if(editIndex>=0&&!keep){if(editorNew)shifts.splice(editIndex,1);else shifts[editIndex]=editSnapshot}editIndex=-1;editSnapshot=null;editorNew=false;document.getElementById('shiftEditor').classList.add('hidden')};
  const collectEditor=()=>{const f=document.getElementById('shiftEditorForm'),s=shifts[editIndex],anchorStart=f.elements.anchor_start.value,anchorEnd=f.elements.anchor_end.value,cross=isCrossMidnight(anchorStart,anchorEnd),endOfDay=isEndOfDay(anchorEnd),rows=[...f.querySelectorAll('.shift-interval')];const intervals=rows.map((row,ii)=>{let a=shiftMinute(row.querySelector('[name="start_time"]').value,anchorStart,cross,false),b=shiftMinute(row.querySelector('[name="end_time"]').value,anchorStart,cross,endOfDay&&ii===rows.length-1);if(cross&&b<=a)b+=1440;return {interval_type:row.querySelector('[name="interval_type"]').value,start_minute:a,end_minute:b,label:row.querySelector('[name="label"]').value.trim(),sort_order:ii*10+10}});return {...s,code:f.elements.code.value.trim().toUpperCase(),name:f.elements.name.value.trim(),anchor_start:anchorStart,anchor_end:anchorEnd,cross_midnight:cross,target_minutes:Math.round(Number(f.elements.target_hours.value)*60),active:f.elements.active.checked,working_weekdays:[...f.querySelectorAll('[name="weekday"]:checked')].map(x=>Number(x.value)),intervals}};
  document.getElementById('addShift').onclick=()=>{shifts.push({code:`SHIFT${shifts.length+1}`,name:'Ca mới',anchor_start:'08:00',anchor_end:'17:00',cross_midnight:false,target_minutes:480,active:true,working_weekdays:[0,1,2,3,4,5],intervals:[{interval_type:'WORK',start_minute:480,end_minute:720,label:'Ca sáng',sort_order:10},{interval_type:'BREAK',start_minute:720,end_minute:780,label:'Nghỉ trưa',sort_order:20},{interval_type:'WORK',start_minute:780,end_minute:1020,label:'Ca chiều',sort_order:30}]});openEditor(shifts.length-1,true)};
  document.getElementById('closeShiftEditor').onclick=()=>closeEditor(false);document.getElementById('cancelShiftEditor').onclick=()=>closeEditor(false);document.getElementById('shiftEditor').onclick=e=>{if(e.target.id==='shiftEditor')closeEditor(false)};
  window.onkeydown=e=>{if(e.key==='Escape'&&!document.getElementById('shiftEditor').classList.contains('hidden'))closeEditor(false)};
  document.getElementById('shiftEditorForm').onsubmit=async e=>{e.preventDefault();const validation=drawSchedulePreview();if(validation.errors.length){document.getElementById('shiftValidation')?.scrollIntoView({behavior:'smooth',block:'center'});return}try{shifts[editIndex]=collectEditor();await saveShifts();closeEditor(true);toast('Đã lưu ca làm việc')}catch(err){alert(err.message)}};
  drawList();
}

async function renderProductionOrders(){
  title.textContent='Production Order';
  subtitle.textContent='Tạo lệnh từ Template, lên lịch và theo dõi trạng thái sản xuất';
  content.innerHTML=`<div class="page-shell">
    <div class="page-header"><div class="stats-row" id="poSummary" aria-live="polite"></div><div class="page-header-actions"><button class="btn primary" id="addPO">+ Tạo PO từ Template</button></div></div>
    ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="poSearch" placeholder="Mã PO hoặc tên sản phẩm"></label><label><span>Trạng thái</span><select id="poStatus"><option value="">Tất cả trạng thái</option><option value="DRAFT">Bản nháp</option><option value="PLANNED">Đang lập kế hoạch</option><option value="RELEASED">Sẵn sàng sản xuất</option><option value="IN_PROGRESS">Đang sản xuất</option><option value="PAUSED">Tạm dừng</option><option value="COMPLETED">Đã hoàn thành</option><option value="CANCELLED">Đã hủy</option></select></label>',actions:'<button class="btn" id="poImportRouter">Nhập Excel Router</button><input id="poImportRouterFile" type="file" accept=".xlsx" hidden><button class="btn po-reload" id="reloadPO"><i aria-hidden="true"></i>Làm mới</button>'})}
    <section class="content-panel"><div class="content-panel-head"><div><h3>Danh sách Production Order</h3></div></div><div class="content-panel-body" id="poList">Đang tải...</div></section>
  </div>`;
  const statusText=value=>({DRAFT:'Bản nháp',PLANNED:'Đang lập kế hoạch',RELEASED:'Sẵn sàng sản xuất',IN_PROGRESS:'Đang sản xuất',PAUSED:'Tạm dừng',COMPLETED:'Đã hoàn thành',CANCELLED:'Đã hủy'}[String(value||'').toUpperCase()]||value||'Chưa xác định');
  const priorityText=value=>({LOW:'Thấp',NORMAL:'Bình thường',HIGH:'Cao',URGENT:'Khẩn cấp'}[String(value||'').toUpperCase()]||value||'Bình thường');
  const draw=items=>{
    // Deep-link ?po_id= mở thẳng chi tiết PO, thay luôn khung danh sách. load()
    // vẫn chạy song song và về sau danh sách, lúc đó #poList/#poSummary đã
    // không còn -- trước bản vá này nó ném TypeError, rồi handler catch của
    // load() ném TIẾP vì cũng ghi vào #poList, che mất lỗi gốc.
    if(!document.getElementById('poList')||!document.getElementById('poSummary'))return;
    const active=items.filter(x=>['RELEASED','IN_PROGRESS','PAUSED'].includes(String(x.status||'').toUpperCase())).length,planned=items.filter(x=>['DRAFT','PLANNED'].includes(String(x.status||'').toUpperCase())).length,done=items.filter(x=>String(x.status||'').toUpperCase()==='COMPLETED').length;
    document.getElementById('poSummary').innerHTML=`<span><b>${items.length}</b> lệnh đang hiển thị</span><span><b>${planned}</b> đang lập kế hoạch</span><span><b>${active}</b> đang điều hành</span><span><b>${done}</b> đã hoàn thành</span>`;
    if(!items.length){document.getElementById('poList').innerHTML='<div class="po-empty"><strong>Chưa có Production Order phù hợp</strong><span>Tạo PO từ Template để sao chép sẵn Part và Operation, hoặc thay đổi bộ lọc hiện tại.</span><button class="btn primary" type="button" id="poEmptyCreate">Tạo Production Order đầu tiên</button></div>';document.getElementById('poEmptyCreate').onclick=()=>document.getElementById('addPO').click();return}
    // Mỗi PO là một THẺ riêng, không phải một dòng bảng. Bảng cũ dính liền
    // nhau bằng border-bottom xuyên suốt và ở 390px thì đẩy trạng thái/hạn/
    // thao tác ra ngoài vùng nhìn (phải kéo ngang mới thấy). Thẻ cho mỗi PO
    // một nền + viền + bo góc canonical riêng, cách nhau bằng gap DỌC thật,
    // và xuống một cột ở mobile -- cùng ngôn ngữ với .overview-po-list và
    // #scheduleBody. Hợp đồng: REQ-UI-022.
    document.getElementById('poList').innerHTML=`<div class="po-card-list">${items.map(x=>{
      const state=String(x.status||'planned').toLowerCase();
      const template=x.source_template_code
        ?`<b>${esc(x.source_template_code)}</b><small class="cell-sub">v${esc(x.source_template_version||'1.0')}</small>`
        :'<span class="badge warning">PO cũ</span>';
      const start=esc(x.planned_start_at?fmt(x.planned_start_at):'Chưa đặt');
      const end=esc(x.planned_end_at?fmt(x.planned_end_at):(x.due_date||'Chưa đặt'));
      return `<article class="po-card" tabindex="0" role="link" aria-label="Mở ${esc(x.code)}" data-po-row="${x.id}" data-po-code="${esc(x.code)}">
      <div class="po-card-head">
        <div class="po-card-identity"><strong>${esc(x.code)}</strong><span class="po-card-product">${esc(x.product||'Chưa đặt sản phẩm')}</span></div>
        <span class="badge po-status ${state}">${esc(statusText(x.status))}</span>
      </div>
      <dl class="po-card-meta">
        <div><dt>Kế hoạch</dt><dd class="num">${format(x.planned_quantity||0)}</dd></div>
        <div><dt>Template nguồn</dt><dd>${template}</dd></div>
        <div><dt>Ưu tiên</dt><dd>${esc(priorityText(x.priority))}</dd></div>
        <div><dt>Bắt đầu dự kiến</dt><dd>${start}</dd></div>
        <div><dt>Kết thúc dự kiến</dt><dd>${end}</dd></div>
      </dl>
      <div class="po-actions">${canStartProductionOrder(x.status)?`<button class="btn primary po-start-btn" data-po-start="${x.id}" data-po-code="${esc(x.code)}">${String(x.status).toUpperCase()==='PAUSED'?'Tiếp tục sản xuất':'Bắt đầu sản xuất'}</button>`:''}<button class="btn po-action-more" type="button" data-po-menu="${x.id}" data-po-code="${esc(x.code)}" aria-haspopup="menu" aria-expanded="false" aria-label="Thao tác khác với ${esc(x.code)}">…</button></div>
    </article>`}).join('')}</div>`;
    document.querySelectorAll('[data-po-start]').forEach(b=>b.onclick=()=>startProductionOrder(Number(b.dataset.poStart),b.dataset.poCode,'list'));
    document.querySelectorAll('[data-po-open]').forEach(b=>b.onclick=()=>openProductionOrder(Number(b.dataset.poOpen)));
    document.querySelectorAll('[data-po-edit]').forEach(b=>b.onclick=()=>editProductionOrder(Number(b.dataset.poEdit)));
    document.querySelectorAll('[data-po-delete]').forEach(b=>b.onclick=()=>removeProductionOrder(Number(b.dataset.poDelete)));
    document.querySelectorAll('[data-po-force-delete]').forEach(b=>b.onclick=()=>forceDeleteProductionOrder(Number(b.dataset.poForceDelete),b.dataset.poCode));
    document.querySelectorAll('[data-po-row]').forEach(card=>{
      const open=()=>openProductionOrder(Number(card.dataset.poRow));
      card.onclick=e=>{if(e.target.closest('button'))return;open()};
      card.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();open()}};
    });
    // Không còn nút "Mở PO"/"Xem PO": bấm cả thẻ đã mở PO rồi, để thêm một
    // nút làm đúng việc đó là thừa. Chỉ trạng thái chạy được mới có primary
    // ("Bắt đầu/Tiếp tục sản xuất"), còn lại chỉ có menu thao tác phụ.
    document.querySelectorAll('[data-po-menu]').forEach(b=>b.onclick=()=>MFUI.rowMenu(b,[
      {label:'Sửa thông tin',onSelect:()=>editProductionOrder(Number(b.dataset.poMenu))},
      {label:'Xóa PO',danger:true,onSelect:()=>removeProductionOrder(Number(b.dataset.poMenu))},
      {label:'Force Delete · Test/Admin',danger:true,onSelect:()=>forceDeleteProductionOrder(Number(b.dataset.poMenu),b.dataset.poCode)},
    ]));
  };
  const load=async()=>{try{const d=await api('/api/production-orders?limit=500');window.poItems=d.items||[];draw(window.poItems)}catch(e){const host=document.getElementById('poList');if(host)MFUI.refreshError({host,error:e,retry:load,screen:'Production Order'});else console.error('Lỗi tải danh sách PO (không có chỗ hiển thị -- đang mở chi tiết PO):',e)}};
  document.getElementById('addPO').onclick=()=>productionOrderModal(null).catch(e=>alert(`Không mở được form thêm PO: ${e.message}`));
  // Nhập Router ngay từ màn PO. Dùng CHUNG parser/preview với màn Template --
  // hai đường nhập riêng là hai bộ ngữ nghĩa sẽ trôi khỏi nhau.
  const poImport=document.getElementById('poImportRouter');
  const poImportFile=document.getElementById('poImportRouterFile');
  if(poImport&&poImportFile){
    poImport.onclick=()=>poImportFile.click();
    poImportFile.onchange=()=>importRouterWorkbook(poImportFile,poImport,
      {onDone:()=>renderProductionOrders()});
  }
  document.getElementById('reloadPO').onclick=load;
  const applyFilters=()=>{const q=document.getElementById('poSearch').value.trim().toLowerCase(),status=document.getElementById('poStatus').value;draw((window.poItems||[]).filter(x=>(!status||String(x.status||'').toUpperCase()===status)&&(!q||`${x.code||''} ${x.product||''}`.toLowerCase().includes(q))))};
  document.getElementById('poSearch').oninput=applyFilters;document.getElementById('poStatus').onchange=applyFilters;
  await load();
}

// Tải file Excel router của một PO. Đi qua fetch (không phải location.href) để
// lỗi nghiệp vụ -- PO chưa có Operation nào, hết quyền -- hiện ra thành câu
// tiếng Việt thay vì một tab trắng hoặc file .xlsx hỏng.
async function exportProductionOrderRouter(poId,poCode,button){
  const label=button?button.textContent:'';
  if(button){button.disabled=true;button.textContent='Đang tạo file...'}
  try{
    const r=await fetch(`/api/production-orders/${poId}/router.xlsx`);
    if(!r.ok){
      const d=await r.json().catch(()=>({}));
      // 409 = chưa có file Excel gốc đủ tin cậy để đóng tem lên. Câu trả về đã
      // nói rõ phải nhập lại Template nguồn, nên hiện nguyên văn thay vì gói
      // lại thành "không xuất được file".
      if(r.status===409)throw new Error(d.message||'Chưa có file Excel gốc cho PO này.');
      throw new Error(d.message||d.detail||`HTTP ${r.status}`);
    }
    const blob=await r.blob();
    const url=URL.createObjectURL(blob);
    const link=document.createElement('a');
    link.href=url;
    // Cùng quy ước tên với server (_router_filename): Router_<POCODE>_QR.xlsx.
    link.download=`Router_${String(poCode||'PO').replace(/[^A-Za-z0-9._-]+/g,'-')}_QR.xlsx`;
    document.body.appendChild(link);link.click();link.remove();
    URL.revokeObjectURL(url);
    const labels=r.headers.get('X-MESFlow-Router-Labels');
    toast(labels?`Đã xuất file kèm ${labels} tem QR`:'Đã xuất file Excel');
  }catch(e){alert(`Không xuất được file Excel: ${e.message}`)}
  finally{if(button){button.disabled=false;button.textContent=label}}
}

window.openProductionOrder=async function(id,{pushNav=true,pushUrl=true}={}){
  // pushNav=true records how to get back to whatever page the user drilled
  // in from (PO list, Overview, Gantt/Material Flow, Templates...) so the
  // "← Danh sách PO" button can return there with filters/scroll intact
  // instead of always landing on the PO list. Callers that just refresh the
  // detail already showing (after editing a Part/Operation, starting the
  // PO, etc.) pass pushNav:false so that refresh never becomes its own
  // extra Back step.
  if(pushNav)AppNav.push(()=>openPage(document.body.dataset.page||'production-orders'));
  // Chi tiết PO là một màn thật, nên nó phải có URL thật. Trước đây nó chỉ
  // thay nội dung mà không đụng history: nhấn Back sẽ nhảy về entry TRƯỚC cả
  // danh sách PO (ví dụ Dashboard), bỏ qua đúng màn người dùng vừa rời. F5
  // cũng rơi về danh sách. pushUrl=false dành cho popstate và cho những lần
  // vẽ lại chính màn đang mở.
  if(pushUrl)AppNav.setQuery({po_id:id},{replace:false});
  title.textContent='Mở Production Order';subtitle.textContent='Đang tải không gian quản lý PO';
  content.innerHTML='<div class="panel">Đang tải chi tiết PO...</div>';
  try{
    const [poData,partData,opData,equipData,controlData]=await Promise.all([
      api(`/api/production-orders/${id}`),api(`/api/parts?production_order_id=${id}&limit=1000`),api(`/api/operations?production_order_id=${id}&limit=1000`),api('/api/equipment?limit=1000'),api('/api/production-control?limit=2000').catch(()=>({operations:[]}))
    ]);
    const controlById=new Map((controlData.operations||[]).map(x=>[Number(x.operation_id),x]));
    // Server da loc theo PO roi; khong loc lai o day nua (loc lai chi che mat
    // viec da hoi dung du lieu, va la buoc da tung lam Operation bien mat).
    const po=poData.item,parts=(partData.items||[]).slice().sort((a,b)=>(a.sort_order||0)-(b.sort_order||0)),ops=(opData.items||[]).map(x=>({...x,...(controlById.get(Number(x.id))||{})})),equipment=equipData.items||[];
    window.poDetail={po,parts,ops,equipment};
    title.textContent=`${po.code} · ${po.product||'Production Order'}`;
    subtitle.textContent='Quản lý thông tin, Part, Operation và dữ liệu vận hành của PO';
    drawProductionOrderDetail();
  }catch(e){content.innerHTML=`<div class="panel danger">Không tải được chi tiết PO: ${esc(e.message)}</div>`}
};
// Tổng thời gian dự kiến của PO = cộng tổng dự kiến của từng Operation, tính
// bằng đúng helper mà từng dòng đang dùng, nên header không bao giờ lệch với
// các dòng bên dưới. Operation nào chưa cấu hình thời gian thì không được coi
// là 0 — nó bị loại khỏi tổng và được đếm riêng để nói rõ tổng còn thiếu.
function poExpectedTotalHtml(d){
  const ops=(d&&d.ops)||[];
  let total=0,counted=0,missing=0;
  for(const o of ops){
    const t=expectedTiming({perUnitSeconds:o.standard_seconds_per_unit,
      quantity:(o.planned_quantity??d?.po?.planned_quantity)});
    if(t.totalSeconds!==null){total+=t.totalSeconds;counted++}else{missing++}
  }
  if(!counted)return `<p class="po-expected-total"><span class="time-metric expected total"><small>Tổng thời gian dự kiến</small><b>${EXPECTED_EMPTY}</b></span></p>`;
  const note=missing?`<small class="po-expected-missing">${missing} OP chưa có thời gian dự kiến</small>`:'';
  return `<p class="po-expected-total"><span class="time-metric expected total"><small>Tổng thời gian dự kiến</small><b>${fmtDuration(total)}</b></span>${note}</p>`;
}
function drawProductionOrderDetail(){
  const d=window.poDetail,po=d.po;
  // Header stats count PRODUCTION Operations only, the same set the list
  // below shows. A support Operation has no target and can never reach
  // COMPLETED (a SETUP phiên làm việc closes at good_qty=0), so counting one leaves
  // a denominator that never fills: the header read "0/29" while the list
  // showed 26 rows. Verified live on 2026-09-09 -- creating a single SETUP
  // row moved PO 111's header from 0/28 to 0/29.
  const prodOps=d.ops.filter(x=>OpPolicy.isProduction(x));
  // Quy mô PO. Đếm ở client vì openProductionOrder đã nạp sẵn parts và ops
  // (kèm operation_type) -- không cần thêm endpoint tổng hợp nào. "OP phụ" gom
  // MỌI loại không phải PRODUCTION (SETUP, SỬA HÀNG, và bất cứ loại hỗ trợ nào
  // thêm sau này), đúng nguyên tắc: OP phụ không bao giờ làm tăng số OP sản
  // xuất.
  const supportOps=d.ops.filter(x=>OpPolicy.isSupport(x));
  const done=prodOps.reduce((n,x)=>n+Number(x.done_qty||0),0),defect=prodOps.reduce((n,x)=>n+Number(x.defect_qty||0),0),rework=prodOps.reduce((n,x)=>n+Number(x.rework_qty||0),0),repaired=prodOps.reduce((n,x)=>n+Number(x.repaired_qty||0),0),repairScrap=prodOps.reduce((n,x)=>n+Number(x.scrap_qty||0),0),completed=prodOps.filter(x=>String(x.status).toUpperCase()==='COMPLETED').length,progress=prodOps.length?Math.round(completed/prodOps.length*100):0,issues=prodOps.filter(x=>['CRITICAL','WARNING','WAITING'].includes(String(x.control_state||'')));
  content.innerHTML=`<div class="po-detail-toolbar sticky-context">${AppNav.backButtonHtml('Danh sách PO','poBack')}<div class="po-detail-actions">${canStartProductionOrder(po.status)?`<button class="btn primary" id="poStart">${String(po.status).toUpperCase()==='PAUSED'?'Tiếp tục sản xuất':'Bắt đầu sản xuất'}</button>`:''}<button class="btn" id="poExportRouter">Xuất Excel + QR</button><button class="btn" id="poEdit">Sửa thông tin PO</button><button class="btn" id="poAddPart">+ Thêm Part</button></div></div>
  <section class="panel po-workspace-head"><div class="po-workspace-title"><div><span class="badge po-status ${String(po.status||'').toLowerCase()}">${esc(po.status||'')}</span><h2>${esc(po.code)} · ${esc(po.product||'Production Order')}</h2><p>${format(po.planned_quantity||0)} sản phẩm · hạn ${esc(po.planned_end_at?fmt(po.planned_end_at):(po.due_date||'chưa đặt'))}</p>${poExpectedTotalHtml(d)}</div><strong>${progress}%<small>${completed}/${d.ops.length} OP hoàn thành</small></strong></div><div class="po-workspace-progress"><i style="width:${progress}%"></i></div><div class="po-workspace-metrics"><span class="po-scale"><small>Part</small><b>${format(d.parts.length)}</b></span><span class="po-scale"><small>OP sản xuất</small><b>${format(prodOps.length)}</b></span>${supportOps.length?`<span class="po-scale"><small>OP phụ</small><b>${format(supportOps.length)}</b></span>`:''}<span><small>Đạt</small><b>${format(done)}</b></span><span><small>NG</small><b>${format(defect)}</b></span><span><small>Sửa được</small><b>${format(rework)}</b></span><span><small>Chờ sửa</small><b>${format(Math.max(rework-repaired-repairScrap,0))}</b></span><span><small>Phế</small><b>${format(Math.max(defect-rework,0)+repairScrap)}</b></span><span><small>Template</small><b>${esc(po.source_template_code||'PO cũ')}</b></span></div></section>${issues.length?`<section class="po-attention"><b>${issues.length} Operation cần chú ý</b><span>${issues.slice(0,3).map(x=>`${esc(x.operation_code)}: ${esc(x.recommended_action||x.readiness_reason||'Kiểm tra tiến độ')}`).join(' · ')}</span></section>`:'<section class="po-attention clear"><b>Chưa có cảnh báo cần xử lý</b><span>Tiếp tục theo dõi tiến độ và phiên làm việc đang chạy.</span></section>'}
  ${d.ops.some(x=>OpPolicy.isSupport(x))?`<label class="po-support-toggle"><input type="checkbox" id="poSupportOps" ${window.poShowSupportOps?'checked':''}><span>Hiện Setup / sửa hàng đi kèm Operation</span></label>`:''}
  <section class="po-tree">${d.parts.length?d.parts.map((p,i)=>poPartCard(p,i)).join(''):'<div class="panel empty">PO này chưa có Part. Bấm “+ Thêm Part” để bắt đầu.</div>'}</section>`;
  const supportToggle=document.getElementById('poSupportOps');
  if(supportToggle)supportToggle.onchange=()=>{window.poShowSupportOps=supportToggle.checked;drawProductionOrderDetail()};
  document.getElementById('poBack').onclick=()=>{AppNav.setQuery({po_id:null});AppNav.back(()=>renderProductionOrders())};const startButton=document.getElementById('poStart');if(startButton)startButton.onclick=()=>startProductionOrder(po.id,po.code,'detail');document.getElementById('poEdit').onclick=()=>productionOrderModal(po).catch(e=>alert(`Không mở được form sửa PO: ${e.message}`));document.getElementById('poAddPart').onclick=()=>poPartModal(null);
  // Xuất tờ Lộ trình sản xuất của ĐÚNG PO đang mở kèm tem QR cho mọi Operation
  // (và tem QR Setup của những OP có setup). Id lấy từ `po` đang render chứ
  // không từ bộ lọc hay dòng đang chọn ở danh sách -- màn này mở được từ nhiều
  // đường (danh sách PO, Overview, Gantt), nên bám vào state chung là đúng cách
  // xuất nhầm PO khác.
  const exportButton=document.getElementById('poExportRouter');
  if(exportButton)exportButton.onclick=()=>exportProductionOrderRouter(po.id,po.code,exportButton);
}
// Support Operations (SETUP) are deliberately NOT peers of the routing steps:
// they have no target and would muddle both the list and the eye's sense of
// progress. They live in the main Operation's own detail card instead, and an
// admin can still reveal them here for auditing.
// "Hiện OP phụ (setup, sửa hàng) để đối chiếu": MẶC ĐỊNH BẬT. Chỉ dùng giá trị
// đã lưu khi user đã CHỦ ĐỘNG đổi (ghi localStorage lúc đổi); null/thiếu -> true.
(function(){
  let _showSupport;
  try{const s=localStorage.getItem('mesflow.poShowSupportOps');_showSupport=(s===null||s===undefined)?true:(s==='true');}
  catch(e){_showSupport=true;}
  Object.defineProperty(window,'poShowSupportOps',{
    configurable:true,
    get(){return _showSupport;},
    set(v){_showSupport=!!v;try{localStorage.setItem('mesflow.poShowSupportOps',_showSupport?'true':'false');}catch(e){}}
  });
})();
function poOperationDisplayRows(ops){
 const sorted=[...ops].sort((a,b)=>(Number(a.sort_order||0)-Number(b.sort_order||0))||(Number(a.id||0)-Number(b.id||0)));
 const ids=new Set(sorted.map(o=>Number(o.id))),byParent=new Map(),roots=[],orphans=[];
 sorted.forEach(o=>{if(OpPolicy.isSetup(o)){const pid=Number(o.parent_operation_id||0);if(pid&&ids.has(pid)){if(!byParent.has(pid))byParent.set(pid,[]);byParent.get(pid).push(o)}else orphans.push(o)}else roots.push(o)});
 let n=0,html='';
 roots.forEach(o=>{html+=poOperationRow(o,n++);(byParent.get(Number(o.id))||[]).forEach(x=>html+=poOperationRow(x,Math.max(n-1,0)))});
 if(orphans.length){html+=`<div class="po-setup-orphan-divider"><span>Setup chưa gắn Operation</span><small>Cần kiểm tra cấu hình liên kết</small></div>`;orphans.forEach(x=>html+=poOperationRow(x,n))}
 return html
}
function poPartCard(p,index){
 const ops=window.poDetail.ops.filter(x=>Number(x.part_id)===Number(p.id)).filter(x=>window.poShowSupportOps||OpPolicy.isProduction(x));
 const setups=ops.filter(OpPolicy.isSetup).length,mains=ops.length-setups,count=`${mains} Operation${setups?` · ${setups} Setup đi kèm`:''}`;
 return `<article class="part-block po-part-card"><div class="part-block-head po-part-head"><div><span class="part-block-badge po-part-index">Part ${index+1}</span><h2>${esc(p.code)} · ${esc(p.name)}</h2><small>${count}</small>${p.drawing_path?`<a class="template-drawing-link" href="/uploads/${esc(p.drawing_path)}" target="_blank">📎 Xem bản vẽ</a>`:''}</div><div class="panel-actions"><button class="btn" onclick="poPartModal(${p.id})">Sửa Part</button><button class="btn part-block-destructive" onclick="removePoPart(${p.id})">Xóa Part</button></div></div><div class="op-list po-op-list">${ops.length?`<div class="op-list-head po-op-header"><span>STT</span><span>Công đoạn</span><span>Kế hoạch</span><span>Đạt</span><span>NG / sửa</span><span>Trạng thái</span><span>QR</span><span>Thao tác</span></div>${poOperationDisplayRows(ops)}`:'<div class="empty-hint">Part này chưa có Operation.</div>'}</div><footer class="part-block-foot"><button class="btn part-block-add" onclick="poOperationModal(null,${p.id})">+ Thêm Operation</button></footer></article>`}

function poOperationRow(o,index){const src=window.poDetail?.ops?.find(x=>Number(x.id)===Number(o.input_source_operation_id)),kind=String(o.input_source_kind||'GOOD'),sourcePool=src?(kind==='REWORK'?Number(src.rework_qty||0):Number(src.done_qty||0)):0,allocated=src?(kind==='REWORK'?Number(src.rework_allocated_qty||0):Number(src.good_allocated_qty||0)):0,available=src?Math.max(sourcePool-allocated,0):Number(o.wip_qty||0),flow=(o.input_flow_enabled&&src)||Number(o.wip_qty||0)>0?`<small class="po-flow-note">WIP ${format(available)} · ${src?`từ ${esc(src.code)}`:esc(o.wip_source==='PLANNED_QUANTITY_FALLBACK'?'nguồn kế hoạch':'nguồn sản xuất')}</small>`:'',warning=['CRITICAL','WARNING','WAITING'].includes(String(o.control_state||''))?`<small class="po-op-warning">${esc(o.recommended_action||o.readiness_reason||'Cần kiểm tra')}</small>`:'';// SETUP là dòng con của OP chính: đánh dấu rõ, không lẫn vào routing sản xuất.
  const isSetup=OpPolicy.isSetup(o);
  const setupParent=isSetup?window.poDetail?.ops?.find(x=>Number(x.id)===Number(o.parent_operation_id)):null;
  const setupBadge=isSetup?`<span class="op-setup-badge">Setup đi kèm</span>${setupParent?`<small class="op-setup-parent">cho: ${esc(setupParent.name||setupParent.code||'Operation cha')}</small>`:'<small class="op-setup-orphan-note">Chưa gắn Operation cha</small>'}`:(o.requires_setup?'<span class="op-setup-badge">Có Setup đi kèm</span>':'');
  const displayKey=o.display_key||o.code||'';
  // Tên công đoạn là thứ người ở xưởng đọc; mã chỉ để đối chiếu với tem. Hai
  // cột "Mã OP" + "Tên Operation" cũ đặt mã lên trước và cùng cỡ chữ, nên mắt
  // phải quét mã mới tìm ra việc.
  return `<div class="po-op-row ${String(o.control_state||'').toLowerCase()} ${isSetup?(setupParent?'is-setup is-linked-setup':'is-setup is-orphan-setup'):''}"><span>${isSetup?'↳':index+1}</span><div class="po-op-identity"><b class="po-op-name" title="${esc(o.name||'')}">${esc(o.name||'')||'—'}</b>${setupBadge}<code class="po-op-code" title="${esc(displayKey)}">${esc(displayKey)}</code>${flow}${warning}${expectedTimingHtml(expectedTiming({perUnitSeconds:o.standard_seconds_per_unit,quantity:(o.planned_quantity??window.poDetail?.po?.planned_quantity),elapsedSeconds:(o.work_seconds??o.total_seconds)}))}</div><span>${format(window.poDetail?.po?.planned_quantity||0)}</span><span>${format(o.done_qty||0)}</span><span>${format(o.defect_qty||0)}${Number(o.rework_qty||0)>0?` <small>· ${format(o.rework_qty)} sửa</small>`:''}</span><span><span class="badge po-status ${String(o.status||'').toLowerCase()}">${esc(o.status||'PLANNED')}</span>${Number(o.active_sessions||0)>0?`<small>${o.active_sessions} người đang làm</small>`:''}</span><code class="po-row-qr" title="${esc(o.qr||'')}">${esc(o.qr||'')}</code><span class="po-row-actions"><button class="btn" onclick="openMaterialFlowTrace(${o.id})">Dòng vật tư</button><button class="btn" onclick="poOperationModal(${o.id},${o.part_id})">Sửa cấu hình</button><button class="btn danger" onclick="removePoOperation(${o.id})">Xóa</button></span></div>`}
window.poPartModal=function(id=null){const d=window.poDetail,item=id?d.parts.find(x=>Number(x.id)===Number(id)):null,box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal"><h2>${item?'Sửa':'Thêm'} Part trong ${esc(d.po.code)}</h2><form id="poPartForm"><label>Mã Part<input name="code" value="${esc(item?.code||'')}" required></label><label>Tên Part<input name="name" value="${esc(item?.name||'')}" required></label><label>Thứ tự<input name="sort_order" type="number" min="0" value="${Number(item?.sort_order??d.parts.length)}"></label><div class="modal-actions"><button type="button" class="btn" id="cancel">Hủy</button><button class="btn primary">Lưu Part</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target,p={production_order_id:d.po.id,code:f.code.value.trim().toUpperCase(),name:f.name.value.trim(),sort_order:Number(f.sort_order.value||0),active:true};try{await api(item?`/api/parts/${item.id}`:'/api/parts',{method:item?'PATCH':'POST',body:JSON.stringify(p)});box.remove();toast('Đã lưu Part');openProductionOrder(d.po.id,{pushNav:false,pushUrl:false})}catch(err){alert(err.message)}}}
window.poOperationModal=function(id=null,partId){const d=window.poDetail,item=id?d.ops.find(x=>Number(x.id)===Number(id)):null,part=d.parts.find(x=>Number(x.id)===Number(partId)),cycle=cycleTimeDisplay(item||{}),box=document.createElement('div');box.className='modal-backdrop';const sourceOptions=d.ops.filter(x=>Number(x.id)!==Number(item?.id)).map(x=>`<option value="${x.id}" ${String(item?.input_source_operation_id||'')===String(x.id)?'selected':''}>${esc(d.parts.find(p=>Number(p.id)===Number(x.part_id))?.code||'')} → ${esc(x.code)} · ${esc(x.name)}</option>`).join('');box.innerHTML=`<div class="modal po-op-modal"><h2>${item?'Sửa':'Thêm'} Operation</h2><p class="modal-note">PO ${esc(d.po.code)} → Part ${esc(part?.code||'')}</p><form id="poOpForm"><div class="form-grid"><label>Mã OP<input name="code" value="${esc(item?.code||'')}" required></label><label>Tên Operation<input name="name" value="${esc(item?.name||'')}" required></label><label>Thời gian / sản phẩm<span class="cycle-time-input"><input name="cycle_value" type="number" min="0" step="0.01" value="${cycle.value}"><select name="cycle_unit"><option value="second" ${cycle.unit==='second'?'selected':''}>giây/SP</option><option value="minute" ${cycle.unit==='minute'?'selected':''}>phút/SP</option></select></span></label><label>Đã đạt<input name="done_qty" type="number" min="0" value="${Number(item?.done_qty||0)}"></label><label>Số NG<input name="defect_qty" type="number" min="0" value="${Number(item?.defect_qty||0)}"></label><label>Lỗi sửa được<input name="rework_qty" type="number" min="0" value="${Number(item?.rework_qty||0)}"></label><label>Trạng thái<select name="status">${['PLANNED','READY','IN_PROGRESS','COMPLETED','CANCELLED'].map(v=>`<option ${String(item?.status||'PLANNED')===v?'selected':''}>${v}</option>`).join('')}</select></label><label>Thiết bị<select name="equipment_id"><option value="">Không gắn</option>${d.equipment.map(x=>`<option value="${x.id}" ${String(item?.equipment_id||'')===String(x.id)?'selected':''}>${esc(x.code)} · ${esc(x.name||'')}</option>`).join('')}</select></label><label>OP trước theo thời gian<select name="predecessor_operation_id"><option value="">Không phụ thuộc</option>${d.ops.filter(x=>Number(x.id)!==Number(item?.id)).map(x=>`<option value="${x.id}" ${String(item?.predecessor_operation_id||'')===String(x.id)?'selected':''}>${esc(d.parts.find(p=>Number(p.id)===Number(x.part_id))?.code||'')} → ${esc(x.code)} · ${esc(x.name)}</option>`).join('')}</select></label><label>Trễ sau OP trước (phút)<input name="lag_minutes" type="number" min="0" value="${Number(item?.lag_minutes||0)}"></label><label class="full-row form-check"><input class="form-check-input" name="input_flow_enabled" type="checkbox" ${item?.input_flow_enabled?'checked':''}><span class="form-check-label">Giới hạn đầu vào theo OP nguồn</span></label><label>OP nguồn cấp sản lượng<select name="input_source_operation_id"><option value="">Không giới hạn</option>${sourceOptions}</select></label><label>Loại sản lượng nguồn<select name="input_source_kind"><option value="GOOD" ${String(item?.input_source_kind||'GOOD')==='GOOD'?'selected':''}>Đạt</option><option value="REWORK" ${String(item?.input_source_kind||'GOOD')==='REWORK'?'selected':''}>Lỗi sửa được</option></select></label></div>${item?`<section class="op-setup-section" id="opSetupSection"><h3>Setup máy</h3><label class="form-check"><input class="form-check-input" type="checkbox" id="opSetupRequired"><span class="form-check-label">Có OP setup liên quan</span></label><div id="opSetupBody" hidden><div class="op-setup-status" id="opSetupState">Đang tải trạng thái setup...</div><div class="op-setup-facts" id="opSetupFacts"></div><label class="op-setup-minutes">Thời gian setup chuẩn<span><input type="number" min="0" id="opSetupMinutes" placeholder="—"> phút</span></label><label class="op-setup-note-label">Hướng dẫn setup (in ra giấy, để tại máy)<textarea id="opSetupNote" rows="10" placeholder="Ví dụ:&#10;1. Lắp khuôn số 3, siết đủ lực&#10;2. Căn tâm theo dưỡng, sai lệch tối đa 0.05mm&#10;3. Chạy thử 2 sản phẩm, đo kiểm trước khi chạy loạt"></textarea></label><div class="op-setup-actions"><button type="button" class="btn" id="opSetupPrint">In hướng dẫn + tem QR</button></div></div><p class="op-setup-hint">Lưu để hệ thống tạo OP setup và tem QR riêng cho Operation này. Công nhân quét tem SETUP như một Operation bình thường; người điều phối quyết định khi nào cần chạy setup. Nội dung hướng dẫn chỉ nằm trên tờ in tại máy.</p></section>`:'<p class="modal-note">Lưu Operation trước, sau đó mở lại để cấu hình phần chuẩn bị máy.</p>'}<div class="modal-actions"><button type="button" class="btn" id="cancel">Hủy</button><button class="btn primary">Lưu Operation</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target,p={production_order_id:d.po.id,part_id:Number(partId),code:f.code.value.trim().toUpperCase(),name:f.name.value.trim(),standard_seconds_per_unit:Number(f.cycle_value.value||0)*(f.cycle_unit.value==='minute'?60:1),done_qty:Number(f.done_qty.value||0),defect_qty:Number(f.defect_qty.value||0),rework_qty:Number(f.rework_qty.value||0),status:f.status.value,sort_order:Number(item?.sort_order??d.ops.filter(x=>Number(x.part_id)===Number(partId)).length),equipment_id:f.equipment_id.value?Number(f.equipment_id.value):null,predecessor_operation_id:f.predecessor_operation_id.value?Number(f.predecessor_operation_id.value):null,dependency_type:'FS',lag_minutes:Number(f.lag_minutes.value||0),input_flow_enabled:f.input_flow_enabled.checked,input_source_operation_id:f.input_flow_enabled.checked&&f.input_source_operation_id.value?Number(f.input_source_operation_id.value):null,input_source_kind:f.input_source_kind.value,defects_consume_input:true};try{const saved=await api(item?`/api/operations/${item.id}`:'/api/operations',{method:item?'PATCH':'POST',body:JSON.stringify(p)});
    // Setup config travels with the same Save: the user never creates a SETUP
    // operation by hand, ticking the box is the whole interaction.
    if(item){const opId=item.id;await api(`/api/operations/${opId}/setup`,{method:'PUT',body:JSON.stringify({
      requires_setup:box.querySelector('#opSetupRequired').checked,
      expected_setup_minutes:box.querySelector('#opSetupMinutes').value||null,
      setup_note:box.querySelector('#opSetupNote').value})})}
    box.remove();toast('Đã lưu Operation');openProductionOrder(d.po.id,{pushNav:false,pushUrl:false})}catch(err){alert(err.message)}};
  if(item)initOperationSetupSection(box,item.id);}

// Setup config for the linked SETUP operation: one long instruction field,
// printed on A4 and kept at the machine. No step builder -- the ESP kiosk has
// a small fixed screen and never renders this text.
async function initOperationSetupSection(box,operationId){
  const note=box.querySelector('#opSetupNote'),req=box.querySelector('#opSetupRequired'),
        mins=box.querySelector('#opSetupMinutes'),state=box.querySelector('#opSetupState'),
        facts=box.querySelector('#opSetupFacts'),body=box.querySelector('#opSetupBody');
  if(!note)return;
  // Chỉ là lịch sử để tham khảo — không có trạng thái nào nghĩa là "đang chờ"
  // hay "đang chặn": sản xuất chạy được bất kể setup đã làm hay chưa.
  const STATE_LABEL={NONE:'Không có OP setup liên quan',NEVER:'Chưa từng thực hiện',
    RUNNING:'Đang thực hiện',DONE:'Đã từng hoàn tất'};
  const STATE_HINT={NONE:'',NEVER:'Chưa ghi nhận phiên setup nào cho Operation này.',
    RUNNING:'Một phiên setup đang mở tại máy.',DONE:'Thời điểm gần nhất xem ở dưới.'};
  const minutes=seconds=>{const m=Math.round(Number(seconds||0)/60);return m>=1?`${m} phút`:`${Math.max(Math.round(Number(seconds||0)),0)} giây`};
  const row=(label,value)=>value?`<div><b>${esc(label)}</b><span>${esc(value)}</span></div>`:'';
  const paint=d=>{
    req.checked=!!d.operation.requires_setup;
    body.hidden=!req.checked;
    mins.value=d.setup&&d.setup.expected_setup_minutes!=null?d.setup.expected_setup_minutes:'';
    note.value=(d.setup&&d.setup.setup_note)||'';
    state.textContent=STATE_LABEL[d.state]||'';
    state.title=STATE_HINT[d.state]||'';
    state.className='op-setup-status '+String(d.state||'').toLowerCase();
    const s=d.setup,last=d.last_session;
    // The QR is the whole point of the card: setup is done by scanning this
    // label like any other Operation, so the admin has to be able to see and
    // print it from here.
    facts.innerHTML=s?`${row('Mã setup',s.display_key||s.code)}
      ${row('Người setup',last&&last.employee_name?`${last.employee_no||''} · ${last.employee_name}`:'')}
      ${row('Bắt đầu',last&&last.started_at?fmt(last.started_at):'')}
      ${row('Hoàn tất',last&&last.ended_at?fmt(last.ended_at):'')}
      ${row('Thời gian thực tế',last&&last.duration_seconds?minutes(last.duration_seconds):'')}
      ${row('Thời gian chuẩn',s.expected_setup_minutes!=null?`${s.expected_setup_minutes} phút`:'')}
      <div class="op-setup-qr"><img src="/api/qr-image?data=${encodeURIComponent(s.qr||'')}" alt="QR setup ${esc(s.display_key||s.code||'')}"><code>${esc(s.qr||'')}</code></div>`
      :'<div class="op-setup-empty">Lưu để hệ thống tạo OP setup và tem QR riêng cho Operation này.</div>';
  };
  // Mặc định OFF: tick vào ô là thứ tạo ra OP setup, nên một Operation không
  // ai cấu hình thì đơn giản là không có OP setup liên quan.
  req.onchange=()=>{body.hidden=!req.checked};
  box.querySelector('#opSetupPrint').onclick=()=>window.open(`/print/setup/${operationId}`,'_blank','noopener');
  try{paint(await api(`/api/operations/${operationId}/setup`))}
  catch(e){state.textContent='';body.hidden=!req.checked}
}


// Tương thích với liên kết cũ; toàn bộ giao diện mới dùng một luồng Mở PO.
window.openProductionOrderDetail=window.openProductionOrder;
window.editProductionOrder=async id=>{try{const d=await api(`/api/production-orders/${id}`);await productionOrderModal(d.item)}catch(e){alert(e.message)}};
window.removeProductionOrder=async id=>{if(!confirm('Xóa Production Order này? Part và Operation thuộc PO cũng sẽ bị xóa.'))return;try{await api(`/api/production-orders/${id}`,{method:'DELETE'});toast('Đã xóa PO');renderProductionOrders()}catch(e){alert(e.message)}};
window.forceDeleteProductionOrder=async (id,code)=>{const typed=prompt(`FORCE DELETE chỉ dùng khi test.\n\nSẽ xóa PO ${code} cùng toàn bộ phiên làm việc, QC, điều chỉnh, sự kiện kiosk và dữ liệu thực thi liên quan.\nKhông thể hoàn tác.\n\nNhập chính xác mã PO để xác nhận:`,'');if(typed===null)return;if(String(typed).trim().toUpperCase()!==String(code).trim().toUpperCase())return alert('Mã PO không khớp. Không xóa dữ liệu.');if(!confirm(`XÁC NHẬN LẦN CUỐI: Force Delete ${code}?`))return;try{const d=await api(`/api/production-orders/${id}/force`,{method:'DELETE',body:JSON.stringify({confirm_code:typed})});toast(`Đã Force Delete ${code} · ${d.counts?.deleted_sessions||0} phiên làm việc`);renderProductionOrders()}catch(e){alert(e.message)}};

async function loadAvailablePoTemplates(){
  try{
    const data=await api('/api/templates/available-for-po');
    return (data.items||[]).map(x=>({...x,part_count:Number(x.part_count||0),operation_count:Number(x.operation_count||0),counts_known:true}));
  }catch(primaryError){
    try{
      const data=await api('/api/templates?limit=500');
      return (data.items||[]).filter(x=>x.active!==false).map(x=>({...x,part_count:null,operation_count:null,counts_known:false}));
    }catch(_){
      throw new Error(`Không tải được danh sách Template: ${primaryError.message}`);
    }
  }
}

async function productionOrderModal(item){
  let sales=[];try{sales=(await api('/api/sales-orders?limit=500')).items||[]}catch(_){sales=[]}

  if(!item){
    let templates=[];try{templates=await loadAvailablePoTemplates()}catch(e){throw new Error(`Không tải được Template: ${e.message}`)}
    if(!templates.length){
      alert('Chưa có Template đang hoạt động. Hãy tạo hoặc nạp Template trước khi tạo Production Order.');
      return renderTemplates();
    }
    const box=document.createElement('div');box.className='modal-backdrop';
    box.innerHTML=`<div class="modal po-modal"><h2>Tạo Production Order từ Template</h2>
      <p class="modal-note">Part, Operation, thời gian chuẩn và một số giới hạn số lượng sẽ được sao chép từ Template. Không tự tạo chuỗi phụ thuộc thời gian giữa mọi OP.</p>
      <form id="poForm"><div class="form-grid">
        <label class="wide-field">Template nguồn<select name="template_id" required><option value="">— Chọn Template —</option>${templates.map(t=>{const known=t.counts_known!==false,opCount=known?Number(t.operation_count||0):null;return `<option value="${t.id}" ${known&&opCount<=0?'disabled':''}>${esc(t.code)} · ${esc(t.name)} · v${esc(t.version||'1.0')}${known?` · ${Number(t.part_count||0)} Part · ${opCount} OP${opCount<=0?' · Chưa hoàn thiện':''}`:' · Chọn để kiểm tra'}</option>`}).join('')}</select></label>
        <div class="wide-field template-po-preview" id="poTemplatePreview">Chọn Template để xem sản phẩm và số lượng Part/Operation.</div>
        <label>Mã PO<input name="code" required></label>
        <label>Số lượng kế hoạch<input name="planned_quantity" type="number" min="1" value="1" required></label>
        <label>Sales Order<select name="sales_order_id"><option value="">Không liên kết</option>${sales.map(s=>`<option value="${s.id}">${esc(s.code||s.order_no||String(s.id))} · ${esc(s.customer_name||'')}</option>`).join('')}</select></label>
        <label>Ưu tiên<select name="priority">${['LOW','NORMAL','HIGH','URGENT'].map(v=>`<option value="${v}" ${v==='NORMAL'?'selected':''}>${v}</option>`).join('')}</select></label>
        <label>Hạn giao<input name="due_date" type="date"></label>
        ${poPlannedDateField('Bắt đầu dự kiến','planned_start_at')}
        ${poPlannedDateField('Kết thúc dự kiến','planned_end_at')}
        <label class="wide-field">Ghi chú<textarea name="notes" rows="3"></textarea></label>
      </div><div class="modal-actions"><button type="button" class="btn" id="cancelPO">Hủy</button><button class="btn primary" id="savePO" type="submit">Tạo PO và sao chép OP</button></div></form></div>`;
    document.body.appendChild(box);box.querySelector('#cancelPO').onclick=()=>box.remove();
    const form=box.querySelector('#poForm'),select=form.elements.template_id,preview=box.querySelector('#poTemplatePreview'),save=box.querySelector('#savePO');
    const loadPreview=async()=>{
      const templateId=Number(select.value||0);if(!templateId){preview.textContent='Chọn Template để xem sản phẩm và số lượng Part/Operation.';return}
      const t=templates.find(x=>Number(x.id)===templateId);preview.innerHTML=`<b>${esc(t?.product||t?.name||'')}</b><span>Đang đọc cấu trúc Template...</span>`;
      try{const d=await api(`/api/templates/${templateId}/tree`),parts=d.parts||[],ops=d.operations||[];preview.innerHTML=`<b>${esc(t?.product||t?.name||'')}</b><span>${parts.length} Part · ${ops.length} Operation · Template ${esc(t?.code||'')} v${esc(t?.version||'1.0')}</span>`;save.disabled=ops.length===0;if(ops.length===0)preview.innerHTML+='<em>Template chưa có Operation nên chưa thể tạo PO.</em>'}catch(e){preview.innerHTML=`<span class="danger">Không đọc được cấu trúc Template: ${esc(e.message)}</span>`;save.disabled=true}
    };
    select.onchange=loadPreview;
    const firstReady=templates.find(t=>t.counts_known===false||Number(t.operation_count||0)>0)||templates[0];
    if(firstReady){select.value=String(firstReady.id);await loadPreview()}
    form.onsubmit=async e=>{e.preventDefault();const f=e.target,templateId=Number(f.template_id.value||0),payload={
      code:f.code.value.trim().toUpperCase(),planned_quantity:Number(f.planned_quantity.value||0),priority:f.priority.value,
      due_date:f.due_date.value||null,planned_start_at:localInputToIso(f.planned_start_at.value),planned_end_at:localInputToIso(f.planned_end_at.value,true),notes:f.notes.value.trim(),
      sales_order_id:f.sales_order_id.value?Number(f.sales_order_id.value):null
    };if(!templateId)return alert('Hãy chọn Template nguồn.');if(!payload.code)return alert('Mã PO không được để trống.');if(!Number.isFinite(payload.planned_quantity)||payload.planned_quantity<=0)return alert('Số lượng kế hoạch phải lớn hơn 0.');if(payload.planned_start_at&&payload.planned_end_at&&new Date(payload.planned_end_at)<=new Date(payload.planned_start_at))return alert('Ngày kết thúc dự kiến không được trước ngày bắt đầu.');save.disabled=true;save.textContent='Đang sao chép Template...';try{const result=await api(`/api/templates/${templateId}/instantiate`,{method:'POST',body:JSON.stringify(payload)});box.remove();toast(`Đã tạo ${result.production_order_code}: ${result.parts_created} Part · ${result.operations_created} OP`);await openProductionOrder(Number(result.production_order_id))}catch(err){alert(err.message);save.disabled=false;save.textContent='Tạo PO và sao chép OP'}};
    return;
  }

  const box=document.createElement('div');box.className='modal-backdrop';
  box.innerHTML=`<div class="modal po-modal"><h2>Sửa Production Order</h2>
    <p class="modal-note">Template nguồn: <b>${esc(item.source_template_code||'PO cũ chưa có liên kết')}</b>${item.source_template_version?` · v${esc(item.source_template_version)}`:''}. Việc sửa PO không thay đổi Template.</p>
    <form id="poForm"><div class="form-grid">
      <label>Mã PO<input name="code" value="${esc(item.code||'')}" required></label>
      <label>Sản phẩm<input name="product" value="${esc(item.product||'')}" required></label>
      <label>Số lượng kế hoạch<input name="planned_quantity" type="number" min="1" value="${Number(item.planned_quantity||1)}" required></label>
      <label>Sales Order<select name="sales_order_id"><option value="">Không liên kết</option>${sales.map(s=>`<option value="${s.id}" ${String(item.sales_order_id||'')===String(s.id)?'selected':''}>${esc(s.code||s.order_no||String(s.id))} · ${esc(s.customer_name||'')}</option>`).join('')}</select></label>
      <label>Trạng thái<select name="status">${['DRAFT','PLANNED','RELEASED','IN_PROGRESS','PAUSED','COMPLETED','CANCELLED'].map(v=>`<option value="${v}" ${(item.status||'PLANNED')===v?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Ưu tiên<select name="priority">${['LOW','NORMAL','HIGH','URGENT'].map(v=>`<option value="${v}" ${(item.priority||'NORMAL')===v?'selected':''}>${v}</option>`).join('')}</select></label>
      <label>Hạn giao<input name="due_date" type="date" value="${esc(item.due_date||'')}"></label>${poPlannedDateField('Bắt đầu dự kiến','planned_start_at',toLocalDateInput(item.planned_start_at))}${poPlannedDateField('Kết thúc dự kiến','planned_end_at',toLocalDateInput(item.planned_end_at))}
      <label class="wide-field">Ghi chú<textarea name="notes" rows="3">${esc(item.notes||'')}</textarea></label>
    </div><div class="modal-actions"><button type="button" class="btn" id="cancelPO">Hủy</button><button class="btn primary" type="submit">Lưu PO</button></div></form></div>`;
  document.body.appendChild(box);box.querySelector('#cancelPO').onclick=()=>box.remove();
  box.querySelector('#poForm').onsubmit=async e=>{e.preventDefault();const f=e.target,payload={
    code:f.code.value.trim().toUpperCase(),product:f.product.value.trim(),planned_quantity:Number(f.planned_quantity.value||0),status:f.status.value,priority:f.priority.value,
    due_date:f.due_date.value||null,planned_start_at:localInputToIso(f.planned_start_at.value),planned_end_at:localInputToIso(f.planned_end_at.value,true),notes:f.notes.value.trim(),sales_order_id:f.sales_order_id.value?Number(f.sales_order_id.value):null
  };if(!payload.code)return alert('Mã PO không được để trống.');if(!payload.product)return alert('Sản phẩm không được để trống.');if(!Number.isFinite(payload.planned_quantity)||payload.planned_quantity<=0)return alert('Số lượng kế hoạch phải lớn hơn 0.');if(payload.planned_start_at&&payload.planned_end_at&&new Date(payload.planned_end_at)<=new Date(payload.planned_start_at))return alert('Ngày kết thúc dự kiến không được trước ngày bắt đầu.');try{await api(`/api/production-orders/${item.id}`,{method:'PATCH',body:JSON.stringify(payload)});box.remove();toast('Đã cập nhật Production Order');if(Number(window.poDetail?.po?.id)===Number(item.id))await openProductionOrder(item.id,{pushNav:false});else await renderProductionOrders()}catch(err){alert(err.message)}};
}

async function renderProductionSchedule(){
  if(dashboardTimer){clearInterval(dashboardTimer);dashboardTimer=null}
  title.textContent='Tiến trình sản xuất';subtitle.textContent='Theo dõi kế hoạch, thực tế, tiến độ và dòng vật liệu giữa các Operation theo Production Order.';
  content.innerHTML=`<div class="page-shell">
    <section class="schedule-control-panel" id="schedulePanel">
    <div class="schedule-sticky-toolbar" id="scheduleStickyToolbar">
      <div class="schedule-compact-bar">
        <button class="btn schedule-filter-trigger" id="scheduleFilterTrigger" type="button" data-filter-sheet-trigger aria-expanded="false" aria-controls="scheduleFilterSheet"><span>Bộ lọc</span><b id="scheduleFilterCount" hidden></b></button>
        <p class="schedule-compact-status" id="scheduleCompactStatus" aria-live="polite">Đang tải…</p>
        <button class="btn schedule-compact-reload" id="scheduleReloadCompact" type="button" aria-label="Cập nhật số liệu">↻</button>
      </div>
      <button class="schedule-sheet-backdrop" id="scheduleSheetBackdrop" type="button" tabindex="-1" aria-label="Đóng bộ lọc"></button>
      <div class="schedule-toolbar-detail" id="scheduleFilterSheet">
        <div class="schedule-sheet-head"><b>Bộ lọc &amp; tóm tắt</b><button class="btn" id="scheduleFilterClose" type="button">Đóng</button></div>
        <div class="schedule-sheet-body">${MFUI.filterBar({content:'<label for="schedulePoFilter"><span>Production Order</span><select id="schedulePoFilter"><option value="">Tất cả PO</option></select></label><label for="scheduleSearch"><span>Tìm nhanh</span><input type="search" id="scheduleSearch" placeholder="Mã PO, Part, Operation..." autocomplete="off"></label><label for="scheduleStatus"><span>Trạng thái OP</span><select id="scheduleStatus"><option value="">Tất cả</option><option value="running">Đang chạy</option><option value="done">Hoàn thành</option><option value="planned">Kế hoạch</option><option value="blocked">Đang chờ</option></select></label>',actions:'<button class="btn" id="scheduleExpandAll" type="button">Mở tất cả</button><button class="btn" id="scheduleCollapseAll" type="button">Thu gọn</button><button class="btn" id="scheduleReload">↻ Cập nhật</button>'})}
          <div class="schedule-summary" id="scheduleSummary" aria-live="polite"></div>
          <div class="schedule-legend"><span><i class="gantt-dot planned"></i>Kế hoạch</span><span><i class="gantt-dot running"></i>Đang chạy</span><span><i class="gantt-dot done"></i>Hoàn thành</span><span><i class="gantt-dot blocked"></i>Đang chờ</span></div>
        </div>
      </div>
    </div>
    <div id="scheduleBody">Đang tải...</div></section>
  </div>`;
  let cached=[];
  const panel=document.getElementById('schedulePanel'),stickyToolbar=document.getElementById('scheduleStickyToolbar');
  const syncStickyOffset=()=>panel?.style.setProperty('--schedule-toolbar-height',`${stickyToolbar?.offsetHeight||0}px`);
  window.scheduleStickyObserver?.disconnect();window.scheduleStickyObserver=new ResizeObserver(syncStickyOffset);window.scheduleStickyObserver.observe(stickyToolbar);syncStickyOffset();

  // --- REQ-UI-023: trên điện thoại bộ lọc là CÔNG CỤ PHỤ, không phải nội dung ---
  //
  // Trước hotfix này `.schedule-sticky-toolbar` bọc CẢ ba khối -- thanh lọc,
  // bốn thẻ KPI và chú giải màu -- và cả cụm đó `position:sticky`. Đo được
  // trên DOM thật: 444.8px ở 390x844 và 375x667, 646.6px ở 320x568. Chính con
  // số đó lại được bơm vào `--schedule-toolbar-height`, tức `top` sticky của
  // header PO, nên ở 320x568 header PO bị ghim ở y=715 trong một màn cao 568
  // -- nội dung Gantt còn ÂM 314px, không cách nào kéo tới. Ở 375x667 chỉ còn
  // 5% màn hình cho nội dung. Vuốt dọc không bị chặn bởi listener hay
  // touch-action (đã đo: không có handler nào, touch-action:auto ở mọi tầng)
  // -- nó "không chạy tự nhiên" vì thứ dưới ngón tay là một khối sticky cao
  // gần bằng màn hình, nên trang cuộn mà mắt không thấy gì đổi.
  //
  // Nên ở <=700px chỉ MỘT hàng ~48px được ở lại sticky: nút Bộ lọc + một dòng
  // tóm tắt. Phần chi tiết mở ra thành tấm (sheet) `position:fixed`, tức nó
  // KHÔNG cộng vào offsetHeight của thanh sticky -- đó là lý do
  // `--schedule-toolbar-height` tự đúng mà không phải cộng trừ px bằng tay.
  // Desktop giữ nguyên: `.schedule-compact-bar` ẩn, phần chi tiết nằm trong
  // dòng chảy như cũ.
  const filterSheet=document.getElementById('scheduleFilterSheet');
  const sheetTrigger=document.getElementById('scheduleFilterTrigger');
  const sheetBackdrop=document.getElementById('scheduleSheetBackdrop');
  const SHEET_MQ=window.matchMedia('(max-width:700px)');
  const sheetOpen=()=>panel.classList.contains('schedule-filter-open');
  const setSheet=open=>{
    panel.classList.toggle('schedule-filter-open',open);
    sheetTrigger.setAttribute('aria-expanded',String(open));
    // Chiều cao thanh sticky đổi khi tấm đóng/mở (phần chi tiết rời khỏi dòng
    // chảy), và header PO bám vào nó -- đo lại ngay, đừng đợi ResizeObserver.
    syncStickyOffset();
    if(open)filterSheet.querySelector('select,input,button')?.focus({preventScroll:true});
  };
  const closeSheet=()=>{if(sheetOpen())setSheet(false)};
  // Chỉ đóng sau khi CHỌN XONG. Gõ vào ô tìm nhanh thì giữ tấm mở, nếu không
  // mỗi ký tự lại đóng mất ô đang gõ.
  const closeSheetAfterPick=()=>{if(SHEET_MQ.matches)closeSheet()};
  sheetTrigger.onclick=()=>setSheet(!sheetOpen());
  document.getElementById('scheduleFilterClose').onclick=closeSheet;
  sheetBackdrop.onclick=closeSheet;
  // `sheetOpen()` là điều kiện BẮT BUỘC trước stopPropagation: ở desktop tấm
  // không bao giờ mở, mà nuốt Escape ở đây thì một modal/drawer đang mở phía
  // trên sẽ không đóng được bằng phím nữa.
  filterSheet.addEventListener('keydown',e=>{if(e.key==='Escape'&&sheetOpen()){e.stopPropagation();closeSheet();sheetTrigger.focus()}});
  sheetTrigger.addEventListener('keydown',e=>{if(e.key==='Escape'&&sheetOpen()){closeSheet()}});
  // Xoay ngang / đổi sang desktop: tấm không còn nghĩa, trả về trạng thái đóng
  // để phần chi tiết hiện lại trong dòng chảy.
  // Gỡ listener của lần vẽ trước trước khi gắn cái mới -- mỗi lần mở lại màn
  // này là một `panel` mới, và MediaQueryList sống suốt đời trang, nên không
  // gỡ thì listener cứ chồng lên nhau (cùng lý do scheduleStickyObserver ở
  // trên phải disconnect()).
  if(window.scheduleSheetMqHandler)SHEET_MQ.removeEventListener('change',window.scheduleSheetMqHandler);
  window.scheduleSheetMqHandler=closeSheet;
  SHEET_MQ.addEventListener('change',closeSheet);
  // <details> bộ lọc dùng chung tự gập ở <=700px (core/ui.js). Bên trong tấm
  // này thì gập thêm một lần nữa là bắt người dùng bấm "Bộ lọc" hai lần cho
  // cùng một việc -- đánh dấu userToggled để lần đồng bộ đó bỏ qua nó. Phải
  // chạy NGAY sau innerHTML: MutationObserver của core/ui.js là microtask.
  filterSheet.querySelectorAll('.ui-filter-disclosure').forEach(node=>{node.open=true;node.dataset.userToggled='1'});
  const ms=v=>{const d=v?new Date(v):null;return d&&!Number.isNaN(d.getTime())?d.getTime():null};
  const durationText=sec=>{sec=Math.max(0,Number(sec||0));if(sec<60)return `${Math.round(sec)} giây`;if(sec<3600)return `${Math.round(sec/60)} phút`;return `${(sec/3600).toFixed(sec%3600?1:0)} giờ`};
  const scheduleDate=v=>{const d=v?new Date(v):null;return d&&!Number.isNaN(d.getTime())?new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit',year:'numeric'}).format(d):'—'};
  const tickTime=d=>new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',hour12:false}).format(d);
  const tickDay=d=>new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit'}).format(d);
  const render=()=>{
    const filter=document.getElementById('schedulePoFilter')?.value||'';
    const query=(document.getElementById('scheduleSearch')?.value||'').trim().toLowerCase();
    const statusPick=document.getElementById('scheduleStatus')?.value||'';
    const opState=o=>o.blocked?'blocked':String(o.operation_status).toUpperCase()==='COMPLETED'?'done':Number(o.active_sessions)>0?'running':'planned';
    // Tìm nhanh gõ vào là lọc theo PO / Part / Operation (mã lẫn tên). Lọc ở
    // tầng DỮ LIỆU chứ không ẩn bằng CSS: ẩn bằng CSS thì "3 OP đang chạy" trên
    // đầu thẻ vẫn đếm cả những dòng đang bị giấu, và số liệu nói sai.
    const matches=x=>{
      if(statusPick&&opState(x)!==statusPick)return false;
      if(!query)return true;
      return [x.po_code,x.product,x.part_code,x.part_name,x.operation_code,x.operation_name]
        .some(v=>String(v||'').toLowerCase().includes(query));
    };
    const rows=(filter?cached.filter(x=>String(x.po_id)===filter):cached).filter(matches);
    scheduleSummary(cached,rows,{query,statusPick,filter});
    const groups=new Map();
    for(const r of rows){if(!groups.has(r.po_id))groups.set(r.po_id,{po:r,parts:new Map(),ops:[]});const g=groups.get(r.po_id);g.ops.push(r);if(!g.parts.has(r.part_id))g.parts.set(r.part_id,{part:r,ops:[]});g.parts.get(r.part_id).ops.push(r)}
    // Bao nhiêu PO được mở sẵn. 1 là đủ để trang mở ra đã có thứ đọc ngay mà
    // không thành một cuộn dài; phần còn lại người dùng tự mở.
    const SCHEDULE_AUTO_OPEN=1;
    let autoOpened=0;
    const body=document.getElementById('scheduleBody');
    if(!groups.size){body.innerHTML='<div class="empty-hint">Chưa có PO RELEASED, IN_PROGRESS hoặc PAUSED có Operation.</div>';return}
    body.innerHTML=[...groups.values()].map(g=>{
      const points=g.ops.flatMap(o=>[ms(o.actual_start_at||o.calculated_start_at||o.planned_start_at),ms(o.actual_end_at||o.calculated_end_at||o.planned_end_at)]).filter(Boolean);
      let min=points.length?Math.min(...points):Date.now(),max=points.length?Math.max(...points):min+3600000;if(max<=min)max=min+3600000;
      const span=max-min,pad=Math.max(span*.04,15*60000);min-=pad;max+=pad;const total=max-min;
      const ticks=Array.from({length:5},(_,i)=>new Date(min+total*i/4));
      const flowOps=g.ops.filter(o=>o.input_flow_enabled&&o.input_source_operation_id);
      const complete=g.ops.filter(o=>String(o.operation_status).toUpperCase()==='COMPLETED').length;
      const running=g.ops.filter(o=>Number(o.active_sessions)>0).length;
      const completion=g.ops.length?Math.round(g.ops.reduce((sum,o)=>sum+Number(o.progress_percent||0),0)/g.ops.length):0;
      const partSummary=[...g.parts.values()].map(p=>`${p.part.part_code||''}${p.part.part_name?` · ${p.part.part_name}`:''}`).join(' | ');
      const deadline=g.po.due_date||g.po.po_end;
      // Mặc định CHỈ mở PO đang có Operation chạy (hoặc PO được chọn qua bộ
      // lọc/URL). 8 PO x 10 OP mở sẵn = 11.7 viewport cuộn, đo được -- đó là
      // thứ người dùng than phiền. <details>/<summary> THẬT chứ không phải div
      // giả: bàn phím, screen-reader và Ctrl+F của trình duyệt đều hiểu sẵn,
      // và nếu JS chết thì `open` trong markup vẫn cho xem được nội dung.
      // Mặc định mở TỐI ĐA một PO, không phải "mọi PO đang chạy": với dữ liệu
      // thật gần như PO nào cũng có OP đang chạy, nên luật "mở nếu đang chạy"
      // vẫn cho ra 8/8 mở và trang vẫn 12 viewport (đo được). Mở đúng cái người
      // dùng đang quan tâm -- PO được chọn qua bộ lọc/URL, nếu không thì PO
      // đang chạy đầu tiên -- rồi để họ tự mở thêm.
      const isSelected=String(filter||'')===String(g.po.po_id);
      let openByDefault=false;
      if(isSelected)openByDefault=true;
      else if(!filter&&autoOpened<SCHEDULE_AUTO_OPEN&&running>0){openByDefault=true;autoOpened++}
      return `<details class="schedule-po gantt-po" data-po="${Number(g.po.po_id)}" data-po-code="${esc(g.po.po_code)}" data-running="${running}"${openByDefault?' open':''}>
        <summary class="schedule-po-head"><div class="schedule-po-identity"><b>${esc(g.po.po_code)}</b><span title="${esc(`${g.po.product||''}${partSummary?` · ${partSummary}`:''}`)}">${esc(g.po.product||partSummary||'Production Order')}</span></div><div class="schedule-po-progress"><strong>${completion}%</strong><span>${complete}/${g.ops.length} OP hoàn thành${deadline?` · Hạn ${scheduleDate(deadline)}`:''}</span></div><div class="schedule-po-actions"><span class="badge">${esc(g.po.po_status)}</span>${running>0?`<span class="schedule-po-live">${running} OP đang chạy</span>`:''}<button class="btn mini" type="button" onclick="event.preventDefault();event.stopPropagation();openProductionOrder(${Number(g.po.po_id)})">Mở PO</button></div></summary>
        <p class="gantt-scroll-hint" aria-hidden="true">Kéo ngang timeline để xem đầy đủ →</p>
        <div class="gantt-wrap"><div class="gantt-axis-label">Operation</div><div class="gantt-axis">${ticks.map((t,i)=>{
      // Nhãn trục là GIỜ:PHÚT, ngày chỉ hiện ở mốc đầu và khi sang ngày mới.
      // Trước đây mỗi mốc in đủ `HH:mm:ss dd/MM/yyyy`: năm mốc như vậy không thể
      // nằm vừa một trục 650px, nên ở 390px chúng chồng lên nhau và bị cắt cụt.
      const prev=i>0?ticks[i-1]:null;
      const newDay=i===0||!prev||tickDay(t)!==tickDay(prev);
      const pos=((t.getTime()-min)/total*100).toFixed(2);
      const edge=i===0?' edge-start':(i===ticks.length-1?' edge-end':'');
      return `<span class="gantt-tick${edge}" style="left:${pos}%"><b>${esc(tickTime(t))}</b>${newDay?`<i>${esc(tickDay(t))}</i>`:''}</span>`;
    }).join('')}</div>
          ${[...g.parts.values()].map(p=>`<section class="gantt-part"><h3><span>${esc(p.part.part_code)} · ${esc(p.part.part_name)}</span></h3>${p.ops.map(o=>{
            const st=ms(o.actual_start_at||o.calculated_start_at||o.planned_start_at)||min,en=ms(o.actual_end_at||o.calculated_end_at||o.planned_end_at)||st;
            const left=Math.max(0,(st-min)/total*100),width=Math.max(1.2,(Math.max(en,st+60000)-st)/total*100);
            const state=o.blocked?'blocked':String(o.operation_status).toUpperCase()==='COMPLETED'?'done':Number(o.active_sessions)>0?'running':'planned';
            return `<div class="gantt-row"><div class="gantt-label"><b>${esc(o.operation_code)}</b><span>${esc(o.operation_name)}</span><small>${Number(o.progress_percent||0).toFixed(0)}% · ${Number(o.done_qty||0)}/${Number(o.planned_quantity||0)} SP</small></div><div class="gantt-track"><div class="gantt-grid"></div><div class="gantt-bar ${state}" style="left:${left.toFixed(2)}%;width:${width.toFixed(2)}%" title="${esc(o.operation_code)} · ${fmt(st)} → ${fmt(en)}"><span>${durationText((en-st)/1000)}</span></div>${o.predecessor_code?`<div class="gantt-dependency" title="Sau ${esc(o.predecessor_code)}">↳ ${esc(o.predecessor_code)}</div>`:''}</div></div>`}).join('')}</section>`).join('')}
        </div>
        <section class="material-flow-section"><div class="material-flow-head"><div><h3>Material Flow</h3><p>Chỉ hiện các quan hệ giới hạn số lượng đã cấu hình.</p></div><span>${flowOps.length} liên kết</span></div>
          ${flowOps.length?`<div class="flow-grid">${flowOps.map(o=>{const supplied=Number(o.input_source_done_qty||0),consumed=Number(o.input_consumed_qty||0),available=Number(o.input_available_qty||0),plan=Math.max(Number(o.planned_quantity||0),1),pct=Math.min(100,available/plan*100);return `<article class="flow-card ${available<=0&&Number(o.done_qty||0)<Number(o.planned_quantity||0)?'flow-starved':''}"><div class="flow-link"><div><b>${esc(o.input_source_code||'OP nguồn')}</b><small>${supplied} SP đã ra</small></div><span>→</span><div><b>${esc(o.operation_code)}</b><small>${consumed} SP đã dùng</small></div></div><div class="flow-meter"><i style="width:${pct.toFixed(1)}%"></i></div><div class="flow-stats"><span><b>${available}</b> khả dụng</span><span><b>${Number(o.done_qty||0)}</b> đạt</span><span><b>${Number(o.defect_qty||0)}</b> NG</span></div><small>${o.defects_consume_input?'NG có tiêu hao đầu vào':'NG không tiêu hao đầu vào'}</small></article>`}).join('')}</div>`:'<div class="empty-hint compact">PO này chưa cấu hình giới hạn số lượng giữa các Operation.</div>'}
        </section></details>`
    }).join('')
  };
  // Tầng đầu: một dòng tóm tắt toàn xưởng để không phải cuộn mới biết tình hình.
  // Số liệu tính từ CÙNG mảng `cached` mà danh sách đang dùng -- không gọi thêm
  // API, không đổi business logic, chỉ tổ chức lại thông tin đã có.
  const scheduleSummary=(all,visible,ctx)=>{
    const box=document.getElementById('scheduleSummary');if(!box)return;
    const poIds=new Set(all.map(x=>x.po_id));
    const runningOps=all.filter(x=>Number(x.active_sessions)>0);
    const runningPos=new Set(runningOps.map(x=>x.po_id));
    const today=new Date();
    const latePos=new Set(all.filter(x=>{
      const d=x.due_date?new Date(x.due_date):null;
      const doneAll=false;
      return d&&!Number.isNaN(d.getTime())&&d<today&&!doneAll;
    }).map(x=>x.po_id));
    const riskPos=new Set(all.filter(x=>x.blocked||String(x.po_status).toUpperCase()==='LATE').map(x=>x.po_id));
    const ng=all.reduce((n,x)=>n+Number(x.defect_qty||0),0);
    const needFix=all.reduce((n,x)=>n+Number(x.rework_qty||0),0);
    const filtered=ctx.query||ctx.statusPick||ctx.filter;
    const visiblePos=new Set(visible.map(x=>x.po_id));
    box.innerHTML=[
      ['PO đang chạy',`${runningPos.size}/${poIds.size}`,`${runningOps.length} OP đang chạy`],
      ['PO trễ / nguy cơ',`${new Set([...latePos,...riskPos]).size}`,'quá hạn hoặc bị chặn'],
      ['Operation',`${all.length}`,`${runningOps.length} đang chạy`],
      ['NG / cần sửa',`${ng.toLocaleString('vi-VN')}`,`${needFix.toLocaleString('vi-VN')} chờ sửa`],
    ].map(([label,value,hint])=>`<article class="schedule-kpi"><small>${esc(label)}</small><strong>${esc(String(value))}</strong><span>${esc(hint)}</span></article>`).join('')
      +(filtered?`<p class="schedule-filter-note">Đang hiển thị <b>${visiblePos.size}</b> PO · <b>${visible.length}</b> Operation khớp bộ lọc.</p>`:'');
    // Bản MỘT DÒNG của đúng các con số trên, cho thanh sticky 48px ở điện
    // thoại: ở đó bốn thẻ KPI không nằm vừa, nhưng người dùng vẫn cần biết
    // xưởng đang thế nào mà không phải mở tấm lọc ra.
    const late=new Set([...latePos,...riskPos]).size;
    const status=document.getElementById('scheduleCompactStatus');
    if(status)status.textContent=filtered
      ? `Đang lọc · ${visiblePos.size}/${poIds.size} PO · ${visible.length} OP`
      : `${runningPos.size}/${poIds.size} PO chạy · ${all.length} OP${late?` · ${late} trễ/nguy cơ`:''}`;
    // Đếm bộ lọc đang bật, hiện ngay trên nút -- khi tấm đóng lại đó là dấu
    // hiệu duy nhất cho biết danh sách bên dưới đang bị cắt bớt.
    const activeCount=[ctx.filter,ctx.query,ctx.statusPick].filter(Boolean).length;
    const badge=document.getElementById('scheduleFilterCount');
    if(badge){badge.textContent=String(activeCount);badge.hidden=!activeCount}
  };

  // Trạng thái bộ lọc đi theo URL, dùng đúng AppNav.setQuery như các màn khác.
  const syncScheduleUrl=()=>AppNav.setQuery({
    po:document.getElementById('schedulePoFilter')?.value||'',
    q:document.getElementById('scheduleSearch')?.value||'',
    opstate:document.getElementById('scheduleStatus')?.value||'',
  });
  const restoreScheduleFilters=()=>{
    const url=new URL(location.href);
    const set=(id,key)=>{const el=document.getElementById(id);if(el&&url.searchParams.get(key)!==null)el.value=url.searchParams.get(key)};
    set('schedulePoFilter','po');set('scheduleSearch','q');set('scheduleStatus','opstate');
  };
  const setAllOpen=open=>document.querySelectorAll('#scheduleBody details.schedule-po').forEach(d=>{d.open=open});

  let scheduleLoaded=false;
  const load=async(preserveScroll=true)=>{const scrollX=window.scrollX,scrollY=window.scrollY;try{const data=await api('/api/production-schedule?limit=1000');cached=data.items||[];const select=document.getElementById('schedulePoFilter'),current=select.value,pos=[...new Map(cached.map(x=>[x.po_id,x])).values()];select.innerHTML='<option value="">Tất cả PO</option>'+pos.map(x=>`<option value="${x.po_id}">${esc(x.po_code)} · ${esc(x.product||'')}</option>`).join('');if(pos.some(x=>String(x.po_id)===current))select.value=current;select.onchange=()=>{render();syncScheduleUrl();syncStickyOffset();closeSheetAfterPick()};render();syncStickyOffset();if(preserveScroll)requestAnimationFrame(()=>window.scrollTo(scrollX,scrollY));scheduleLoaded=true}catch(e){MFUI.refreshError({loaded:scheduleLoaded,host:document.getElementById('scheduleBody'),error:e,retry:()=>load(false),screen:'Tiến trình sản xuất'})}};
  document.getElementById('scheduleReload').onclick=()=>{closeSheetAfterPick();load(true)};
  document.getElementById('scheduleReloadCompact').onclick=()=>load(true);
  const rerender=()=>{render();syncScheduleUrl();syncStickyOffset()};
  document.getElementById('scheduleSearch').oninput=MFUI.debounce(rerender,180);
  document.getElementById('scheduleStatus').onchange=()=>{rerender();closeSheetAfterPick()};
  document.getElementById('scheduleExpandAll').onclick=()=>{setAllOpen(true);closeSheetAfterPick()};
  document.getElementById('scheduleCollapseAll').onclick=()=>{setAllOpen(false);closeSheetAfterPick()};
  restoreScheduleFilters();
  await load(false);dashboardTimer=setInterval(()=>load(true),15000)
}
let templateUi={items:[],current:null,tree:null,equipment:[],dirty:false,isNew:false};
window.addEventListener('beforeunload',event=>{if(!templateUi.dirty)return;event.preventDefault();event.returnValue=''});
async function renderTemplates(selectId=null){
  title.textContent='Quy trình sản xuất mẫu';subtitle.textContent='Chuẩn hóa Part, Operation và thời gian định mức để tái sử dụng khi lập Production Order.';
  content.innerHTML=`<div class="page-shell">
   ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="tplSearch" placeholder="Nhập theo mã, tên hoặc sản phẩm"></label>',actions:'<button class="btn primary" id="tplNew">+ Tạo Template</button><button class="btn" id="tplCreatePO">Tạo Production Order</button><details class="template-tools"><summary class="btn">Công cụ</summary><div><button class="btn" id="tplImport">Nhập từ Excel</button><input id="tplImportFile" type="file" accept=".xlsx" hidden><button class="btn" id="tplExport">Xuất Excel</button><button class="btn" id="tplClone">Nhân bản Template</button><span></span><button class="btn" id="tplSeedDemo">Nạp dữ liệu mẫu</button><button class="btn danger" id="tplDeleteDemo">Xóa dữ liệu mẫu</button></div></details>'})}
   <section class="template-old-grid">
    <aside class="content-panel template-old-list-panel"><div class="content-panel-head"><div><h3>Danh sách Template</h3><p id="tplCount">0 mẫu</p></div></div><div id="tplList" class="content-panel-body template-old-list" aria-live="polite">Đang tải...</div></aside>
    <article id="tplEditor" class="panel template-old-editor"><div class="empty">Đang tải...</div></article>
   </section>
  </div>`;
  document.getElementById('tplNew').onclick=()=>newTemplateOld();
  document.getElementById('tplSeedDemo').onclick=async()=>{if(!confirm('Nạp/cập nhật 3 Template demo E10GRE/SMR10GRE? Bản demo mới chỉ giữ một vài ràng buộc số lượng, không ràng buộc thời gian hàng loạt.'))return;try{const d=await api('/api/templates/demo/seed',{method:'POST'});toast(`Demo ${d.version||''}: tạo ${d.created||0}, cập nhật ${d.updated||0} Template · ${d.quantity_links||0} ràng buộc số lượng`);renderTemplates()}catch(e){alert(e.message)}};
  document.getElementById('tplDeleteDemo').onclick=async()=>{if(!confirm('Xóa toàn bộ Template demo? Production Order đã tạo sẽ không bị xóa.'))return;try{const d=await api('/api/templates/demo',{method:'DELETE'});toast(`Đã xóa ${d.deleted} Template demo`);renderTemplates()}catch(e){alert(e.message)}};
  document.getElementById('tplClone').onclick=()=>cloneTemplateOld();
  document.getElementById('tplImport').onclick=()=>document.getElementById('tplImportFile').click();
  document.getElementById('tplImportFile').onchange=importTemplateExcel;
  document.getElementById('tplExport').onclick=exportTemplateExcel;
  document.getElementById('tplCreatePO').onclick=()=>templateUi.current&&instantiateTemplate(templateUi.current.id);
  document.getElementById('tplSearch').oninput=e=>drawTemplateOldList(e.target.value);
  try{const [td,ed]=await Promise.all([api('/api/templates?limit=500'),api('/api/equipment?limit=1000')]);templateUi.items=td.items||[];templateUi.equipment=ed.items||[];const chosen=templateUi.items.find(x=>Number(x.id)===Number(selectId))||templateUi.items[0];drawTemplateOldList('');if(chosen)await selectTemplateOld(chosen.id);else newTemplateOld()}catch(e){document.getElementById('tplEditor').innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}
}

// Nhập Template từ Excel: CHỌN FILE -> XEM TRƯỚC -> XÁC NHẬN.
//
// Trước đây chọn file là nhập luôn. Với file router thật (44 sheet, 112
// Operation) người bấm nút không hề biết mình sắp tạo ra cái gì -- và từ khi
// file mang theo thời gian setup, một lần bấm còn đẻ thêm hàng chục OP SETUP.
// Bước xem trước không ghi gì vào CSDL; nó chỉ nói "file này sẽ tạo ra đây" và
// cho bỏ bớt trước khi xác nhận.
async function importTemplateExcel(){
  return importRouterWorkbook(document.getElementById('tplImportFile'),
    document.getElementById('tplImport'),
    {onDone:id=>renderTemplates(id)});
}

// Một đường nhập cho CẢ HAI màn (Template và Production Order). Màn PO là người
// gọi, không phải luồng thứ hai: hai đường riêng là hai bộ ngữ nghĩa sẽ trôi
// khỏi nhau, và sai lệch chỉ lộ ra khi hai người nhập cùng một file rồi nhận
// hai kết quả khác nhau.
async function importRouterWorkbook(input,button,{onDone}={}){
  const file=input&&input.files[0];
  if(!file)return;
  const label=button?button.textContent:'';
  if(button){button.disabled=true;button.textContent='Đang đọc file...'}
  try{
    const fd=new FormData();fd.append('file',file);
    const r=await fetch('/api/templates/preview-workbook',{method:'POST',body:fd});
    const d=await r.json().catch(()=>({}));
    if(!r.ok||d.ok===false)throw new Error(d.detail||d.message||`HTTP ${r.status}`);
    showTemplateImportPreview(file,d,{onDone});
  }catch(e){alert(e.message)}
  finally{if(button){button.disabled=false;button.textContent=label}if(input)input.value=''}
}

// Người dùng đã tự tay bật/tắt ô SETUP nào thì nhớ lại, để việc tick lại OP cha
// không ghi đè ý muốn của họ (xem setupDefaultFor bên dưới).
function showTemplateImportPreview(file,data,{onDone}={}){
  const state=new Map();      // "PART|OP" -> {op:bool, setup:bool, hasSetup:bool}
  const setupTouched=new Set();
  for(const part of data.parts){
    for(const op of part.operations){
      state.set(`${part.code}|${op.code}`,
        {op:true,setup:!!op.requires_setup,hasSetup:!!op.requires_setup});
    }
  }
  const box=document.createElement('div');box.className='modal-backdrop';
  const counts=data.counts||{};
  const sections=data.sections||{warnings:(data.warnings||[]).map(w=>({message:w})),unused:[]};
  box.innerHTML=`<div class="modal modal-wide tpl-preview">
    <h2>Xem trước khi nhập</h2>
    <p class="modal-note">${esc(file.name)} — Template <b>${esc(data.template.code)}</b>
      · ${counts.parts||0} Part · ${counts.operations||0} Operation
      · <b>${counts.setups||0}</b> OP Setup sẽ được tạo</p>
    ${data.plan?`<div class="tpl-preview-plan">
      <div><b>Template</b><span>${esc(data.plan.template.message||'')}</span></div>
      <div><b>Production Order</b><span>${esc(data.plan.po.message||'')}</span></div>
    </div>`:''}
    ${(data.formula_issues||[]).length?`<details class="tpl-preview-formula" open><summary><b>Lỗi công thức / tham chiếu sai (${
      data.formula_issues.length})</b> — ${data.formula_issues.filter(i=>i.severity==='ERROR').length} đang tính sai, ${
      data.formula_issues.filter(i=>i.severity!=='ERROR').length} sai cấu trúc nhưng chưa lệch</summary>
      <p class="tpl-formula-help">Công thức ô tổng của block dưới vẫn trỏ về ô Thời gian Setup của block đầu (tham chiếu bị khoá dòng khi copy). <b>Sửa công thức trong file Excel rồi nhập/phân tích lại</b> — MESFlow không tự sửa file của bạn.</p>
      <table class="tpl-formula-table"><thead><tr><th>Mức</th><th>Vị trí</th><th>Công thức hiện tại</th><th>Tham chiếu đáng ngờ</th><th>Ô đúng</th><th>Ảnh hưởng</th></tr></thead><tbody>${
      data.formula_issues.map(i=>`<tr class="${i.severity==='ERROR'?'is-error':'is-warn'}">
        <td><span class="tpl-formula-sev">${i.severity==='ERROR'?'LỖI':'NGHI NGỜ'}</span></td>
        <td>${esc(i.sheet)}<br><small>dòng ${i.row_start}–${i.row_end} · ô <b>${esc(i.cell)}</b></small>
            <br><small>${esc(i.operation_code||'')} ${esc(i.operation_name||'')}</small></td>
        <td><code>${esc(i.formula)}</code></td>
        <td><code>${esc(i.suspect_ref||'')}</code><br><small>${esc(i.suspect_cell)} = ${
          i.suspect_value==null?'—':esc(String(i.suspect_value))} phút</small></td>
        <td><code>${esc(i.expected_cell)}</code><br><small>= ${
          i.expected_value==null?'—':esc(String(i.expected_value))} phút</small></td>
        <td>${i.delta_seconds==null?'không tính được'
          :(Math.abs(i.delta_seconds)>=1?`lệch <b>${Math.round(Math.abs(i.delta_seconds)/60)} phút</b> cho công đoạn này`
            :'chưa lệch — hai ô Setup đang tình cờ bằng nhau')}</td></tr>`).join('')}
      </tbody></table></details>`:''}
    ${(sections.warnings||[]).length?`<details class="tpl-preview-warn" open><summary><b>Cảnh báo cần xử lý (${
      sections.warnings.length})</b></summary><ul>${
      sections.warnings.map(w=>`<li>${esc(w.message||w)}</li>`).join('')}</ul></details>`:''}
    ${(sections.unused||[]).length?`<details class="tpl-preview-unused"><summary><b>Thông tin Excel có nhưng MESFlow chưa dùng trực tiếp (${
      sections.unused.length})</b></summary><table><thead><tr><th>Trường</th><th>Vị trí</th><th>Giá trị</th><th>Lý do</th></tr></thead><tbody>${
      sections.unused.map(u=>`<tr><td>${esc(u.field)}</td><td>${esc(u.sheet)} · ${esc(u.cell)}</td><td>${
        esc(String(u.raw||'').slice(0,60))}</td><td>${esc(u.reason)}</td></tr>`).join('')}</tbody></table></details>`:''}
    <div class="tpl-preview-toolbar">
      <label class="tpl-preview-all"><input type="checkbox" id="tplPvAll" checked> Chọn tất cả</label>
      <span class="tpl-preview-count" id="tplPvCount"></span>
    </div>
    <div class="tpl-preview-list">${data.parts.map(part=>`
      <section class="tpl-preview-part" data-part="${esc(part.code)}">
        <header><b>${esc(part.name)}</b><small>${esc(part.code)}</small></header>
        <div class="tpl-preview-ops">${part.operations.map(op=>`
          <div class="tpl-preview-op" data-key="${esc(part.code)}|${esc(op.code)}">
            <label class="tpl-preview-row">
              <input type="checkbox" class="tpl-pv-op" checked
                data-key="${esc(part.code)}|${esc(op.code)}">
              <span class="tpl-preview-main">
                <b>${esc(op.name)}</b>
                <small>${esc(op.code)}${op.standard_seconds_per_unit?
                  ` · ${op.standard_seconds_per_unit} s/sp`:''}</small>
              </span>
            </label>
            ${op.requires_setup?`
            <label class="tpl-preview-row tpl-preview-setup">
              <input type="checkbox" class="tpl-pv-setup" checked
                data-key="${esc(part.code)}|${esc(op.code)}">
              <span class="tpl-preview-main">
                <b><span class="tpl-tag-setup">SETUP</span> Tạo OP Setup</b>
                <small>${esc(op.setup_code||'')} · Thời gian setup: ${
                  op.expected_setup_minutes} phút</small>
              </span>
            </label>`:''}
          </div>`).join('')}</div>
      </section>`).join('')}</div>
    <div class="modal-actions">
      <button type="button" class="btn" id="tplPvCancel">Hủy</button>
      <button type="button" class="btn primary" id="tplPvConfirm">Nhập vào MESFlow</button>
    </div></div>`;
  document.body.appendChild(box);

  // OP SETUP không được phép đứng một mình. Bỏ tick OP cha thì ô setup vừa tắt
  // vừa KHOÁ -- không có đường nào bấm ra một setup mồ côi, kể cả bấm nhầm.
  const setupDefaultFor=key=>{
    const st=state.get(key);
    return setupTouched.has(key)?st.setup:st.hasSetup;
  };
  const sync=()=>{
    let ops=0,setups=0;
    for(const row of box.querySelectorAll('.tpl-preview-op')){
      const key=row.dataset.key,st=state.get(key);
      const opBox=row.querySelector('.tpl-pv-op'),setupBox=row.querySelector('.tpl-pv-setup');
      opBox.checked=st.op;
      row.classList.toggle('is-off',!st.op);
      if(setupBox){
        setupBox.disabled=!st.op;
        setupBox.checked=st.op&&st.setup;
      }
      if(st.op){ops++;if(st.hasSetup&&st.setup)setups++}
    }
    box.querySelector('#tplPvCount').textContent=
      `Đang chọn ${ops} Operation · ${setups} OP Setup`;
    box.querySelector('#tplPvConfirm').disabled=ops===0;
  };
  box.addEventListener('change',e=>{
    // "Chọn tất cả" KHÔNG mang data-key, nên phải xử lý TRƯỚC lần return sớm
    // bên dưới -- nếu không thì bỏ tick nó chẳng làm gì cả.
    if(e.target.id==='tplPvAll'){
      const on=e.target.checked;
      for(const [key,st] of state){st.op=on;st.setup=on?setupDefaultFor(key):false}
      return sync();
    }
    const key=e.target.dataset.key;
    if(!key)return;
    if(e.target.classList.contains('tpl-pv-op')){
      const st=state.get(key);
      st.op=e.target.checked;
      // Tick lại OP cha thì setup quay về mặc định, TRỪ KHI người dùng đã tự
      // tay đổi nó -- lúc đó ý muốn của họ thắng.
      st.setup=st.op?setupDefaultFor(key):false;
      sync();
    }else if(e.target.classList.contains('tpl-pv-setup')){
      setupTouched.add(key);
      state.get(key).setup=e.target.checked;
      sync();
    }
  });
  box.querySelector('#tplPvCancel').onclick=()=>box.remove();
  box.querySelector('#tplPvConfirm').onclick=async()=>{
    const button=box.querySelector('#tplPvConfirm');
    button.disabled=true;button.textContent='Đang nhập...';
    const selection=[];
    for(const [key,st] of state){
      if(!st.op)continue;
      const [part_code,operation_code]=key.split('|');
      selection.push({part_code,operation_code,include_setup:!!st.setup});
    }
    try{
      const fd=new FormData();
      fd.append('file',file);
      fd.append('selection',JSON.stringify(selection));
      // Ghi đè một Template dùng chung phải được xác nhận rõ ràng: từ màn PO, ý
      // định của người dùng là "tạo PO", không phải "viết lại Template".
      if(data.plan&&data.plan.template.needs_confirm)fd.append('confirm','1');
      const r=await fetch('/api/templates/import-workbook',{method:'POST',body:fd});
      const d=await r.json().catch(()=>({}));
      if(!r.ok||d.ok===false)throw new Error(d.detail||d.message||`HTTP ${r.status}`);
      box.remove();toast(d.message);
      if(onDone)await onDone(d.template_id,d);
    }catch(err){
      alert(err.message);
      button.disabled=false;button.textContent='Nhập vào MESFlow';
    }
  };
  sync();
}
async function exportTemplateExcel(){if(!templateUi.current?.id)return alert('Hãy chọn và lưu Template trước khi xuất Excel.');window.location.href=`/api/templates/${templateUi.current.id}/export-workbook`}

function drawTemplateOldList(q=''){
  const list=document.getElementById('tplList');if(!list)return;
  const s=String(q||'').toLowerCase(),rows=templateUi.items.filter(x=>JSON.stringify(x).toLowerCase().includes(s)),count=document.getElementById('tplCount');
  if(count)count.textContent=`${rows.length} mẫu`;
  list.innerHTML=rows.length?rows.map(x=>`<button class="template-old-card ${templateUi.current&&Number(templateUi.current.id)===Number(x.id)?'active':''}" onclick="selectTemplateOld(${x.id})"><span><b>${esc(x.code)}</b><em class="template-status ${x.active?'active':'inactive'}">${x.active?'Đang dùng':'Ngừng dùng'}</em></span><strong>${esc(x.name)}</strong><small>${esc(x.product||'Chưa khai báo sản phẩm')} · Phiên bản ${esc(x.version||'1.0')}</small><small>${x.part_count||0} Part · ${x.operation_count||0} Operation</small></button>`).join(''):`<div class="empty-hint"><b>Không có Template phù hợp</b><span>${s?'Thử nội dung tìm kiếm khác.':'Tạo Template đầu tiên để chuẩn hóa quy trình sản xuất.'}</span>${s?'':'<button class="btn primary" type="button" id="tplListCreate">Tạo Template</button>'}</div>`;
  const create=document.getElementById('tplListCreate');if(create)create.onclick=newTemplateOld;
}
window.selectTemplateOld=async id=>{if(templateUi.dirty&&!confirm('Template đang có thay đổi chưa lưu. Bỏ thay đổi?'))return;try{const [d,tree]=await Promise.all([api(`/api/templates/${id}`),api(`/api/templates/${id}/tree`)]);templateUi.current=d.item;templateUi.tree=tree;templateUi.isNew=false;templateUi.dirty=false;const _tplKeepFocus=document.activeElement&&document.activeElement.classList&&document.activeElement.classList.contains('template-old-card');drawTemplateOldList(document.getElementById('tplSearch')?.value||'');drawTemplateOldEditor();if(_tplKeepFocus){const _a=document.querySelector('#tplList .template-old-card.active');if(_a)_a.focus({preventScroll:true})}}catch(e){alert(e.message)}};
function newTemplateOld(){templateUi.current={id:null,code:'TPL-',name:'',product:'',version:'1.0',active:true};templateUi.tree={template:templateUi.current,parts:[],operations:[],equipment:[]};templateUi.isNew=true;templateUi.dirty=false;drawTemplateOldList(document.getElementById('tplSearch')?.value||'');drawTemplateOldEditor()}
function normalizeOldTree(){const parts=(templateUi.tree?.parts||[]).map((p,i)=>({...p,key:String(p.key||p.id||`new-${i}`),sort_order:p.sort_order??i,operations:[]}));const byKey=Object.fromEntries(parts.map(p=>[String(p.key),p]));const byId=Object.fromEntries(parts.filter(p=>p.id!==undefined&&p.id!==null&&p.id!=='').map(p=>[String(p.id),p]));for(const o of templateUi.tree?.operations||[]){const hasPartKey=o.part_key!==undefined&&o.part_key!==null&&o.part_key!=='';const hasPartId=o.part_id!==undefined&&o.part_id!==null&&o.part_id!=='';const p=(hasPartKey?byKey[String(o.part_key)]:null)||(hasPartId?byId[String(o.part_id)]:null);if(p)p.operations.push({...o})}return parts}
function oldEquipmentOptions(selected=''){return `<option value="">-- Không chọn thiết bị --</option>`+templateUi.equipment.filter(x=>x.active!==false).map(x=>`<option value="${esc(x.code)}" ${String(x.code)===String(selected)?'selected':''}>${esc(x.code)} · ${esc(x.name||'')}</option>`).join('')}

// Excel nguồn đã tạo/ghi đè Template này. Giữ cả lần nhập THẤT BẠI: file bị
// từ chối chính là file cần mở ra xem (xem migration 0046).
async function loadTemplateImportHistory(templateId){
  const box=document.getElementById('tplImportHistory');
  if(!box)return;
  box.innerHTML='<div class="panel-head"><div><h2>File Excel đã nhập</h2><p>Đang tải…</p></div></div>';
  try{
    const d=await api(`/api/templates/${templateId}/import-history`),rows=d.items||[];
    const label={CREATED:'Tạo mới',REPLACED:'Ghi đè',FAILED:'Thất bại'};
    box.innerHTML=`<div class="panel-head"><div><h2>File Excel đã nhập</h2><p>Nguồn đã tạo hoặc ghi đè Template này, gồm cả lần nhập bị từ chối.</p></div></div>`+
      (rows.length?`<div class="table-wrap"><table class="data-table"><thead><tr><th>Thời điểm</th><th>File</th><th>Kết quả</th><th>Part / OP</th><th>Ghi chú</th><th>Người nhập</th><th></th></tr></thead><tbody>${rows.map(x=>`<tr class="${x.outcome==='FAILED'?'tpl-import-failed':''}">
        <td>${MFUI.formatDateTime(x.created_at)}</td>
        <td><b>${esc(x.original_filename||'')}</b><small>${(Number(x.byte_size||0)/1024).toFixed(0)} KB</small></td>
        <td><span class="badge ${x.outcome==='FAILED'?'danger':'ok'}">${esc(label[x.outcome]||x.outcome)}</span></td>
        <td>${x.outcome==='FAILED'?'—':`${x.part_count} Part · ${x.operation_count} OP`}</td>
        <td>${esc(x.duplicate_operation_codes?'Mã OP trùng: '+x.duplicate_operation_codes:(x.error_message||''))}</td>
        <td>${esc(x.actor_username||'')}</td>
        <td><a class="btn mini" href="/api/templates/import-history/${x.id}/download">Tải file</a></td>
      </tr>`).join('')}</tbody></table></div>`
      :'<div class="empty-hint"><b>Chưa có file Excel nào</b><span>Template này được tạo/sửa trực tiếp trên màn hình, không qua nhập Excel.</span></div>');
  }catch(e){
    box.innerHTML=`<div class="panel-head"><div><h2>File Excel đã nhập</h2></div></div><div class="empty danger">${esc(e.message)}</div>`;
  }
}

// Tải NGUYÊN file Excel gốc (bytes đã upload) của Template đang chọn -- KHÔNG
// đi qua pipeline xuất/chèn QR. Resolve lần nhập THÀNH CÔNG gần nhất tại thời
// điểm click (không hardcode import id, không tải nhầm mẫu khác). Chưa có nguồn
// thì báo rõ, không nút chết, không lỗi 500.
async function reanalyzeTemplateSource(templateId){
  // Đọc lại file Excel gốc đã lưu để điền vị trí (tờ/dòng/ô/công thức) cho
  // Template nhập trước 71.0.0.312. Không tạo Template/PO mới, không sửa số.
  const btn=document.getElementById('tplReparseSource'),original=btn?.textContent;
  if(btn){btn.disabled=true;btn.textContent='Đang đọc file gốc…';}
  try{
    const d=await api(`/api/templates/${templateId}/reanalyze-source`,{method:'POST'});
    toast(d.message||'Đã đọc lại file gốc.');
    await window.selectTemplateOld(templateId);
  }catch(err){
    toast(err.message||'Không đọc lại được file Excel gốc.');
  }finally{
    if(btn){btn.disabled=false;btn.textContent=original;}
  }
}
async function downloadTemplateSource(templateId){
  const btn=document.getElementById('tplDownloadSource'),original=btn?.textContent;
  if(btn){btn.disabled=true;btn.textContent='Đang tìm file gốc…';}
  try{
    const d=await api(`/api/templates/${templateId}/import-history`);
    const ok=(d.items||[]).filter(x=>x.outcome!=='FAILED')
      .sort((a,b)=>new Date(b.created_at)-new Date(a.created_at));
    const src=ok[0];
    if(!src){toast('Chưa có file Excel gốc cho Template này.');return;}
    // Điều hướng tới endpoint tải nguyên bytes; Content-Disposition giữ tên gốc.
    const a=document.createElement('a');
    a.href=`/api/templates/import-history/${src.id}/download`;
    document.body.appendChild(a);a.click();a.remove();
    toast(`Đang tải file Excel gốc: ${src.original_filename||'router.xlsx'}`);
  }catch(e){alert(e.message||'Không tải được file Excel gốc.');}
  finally{if(btn?.isConnected){btn.disabled=false;btn.textContent=original;}}
}

// TỔNG THỜI GIAN GIA CÔNG DỰ KIẾN.
//
// Hai con số, cố ý: "Theo Excel" là ô tổng của chính file khách (đã lưu lúc
// import), "MESFlow tính" là tổng tính lại từ Operation đang có. Trên file thật
// hai số lệch 9,4% -- không phải lỗi làm tròn, mà là các block có hệ số BOM viết
// thẳng trong công thức Excel (`=$I$4*L14*10/3600+L11/60`), thứ trình đọc file
// không nhìn thấy được. Nên độ lệch chính là thông tin, không phải thứ để giấu:
// nó chỉ đúng những công đoạn hệ thống còn thiếu dữ liệu.
function fmtDuration(seconds){
  const s=Math.max(0,Math.round(Number(seconds)||0));
  const h=Math.floor(s/3600),m=Math.round((s-h*3600)/60);
  if(h&&m)return `${h} giờ ${m} phút`;
  if(h)return `${h} giờ`;
  return `${m} phút`;
}
function templateExpectedTimeBox(x){
  if(!x||!x.operation_count)return '';
  const calc=fmtDuration(x.calculated_seconds);
  const calcMin=Math.round((Number(x.calculated_seconds)||0)/60);
  if(!x.has_source){
    return `<div class="tpl-total"><div class="tpl-total-main"><span class="tpl-total-label">Tổng thời gian gia công dự kiến</span>`
      +`<strong title="${calcMin} phút">${esc(calc)}</strong></div>`
      +`<p class="tpl-total-note">MESFlow tính từ ${x.operation_count} Operation. File nguồn không có ô tổng để đối chiếu.</p></div>`;
  }
  const src=fmtDuration(x.source_seconds),d=Number(x.delta_seconds)||0;
  const partial=x.source_is_partial
    ?` Số theo Excel chỉ phủ ${x.source_operation_count}/${x.operation_count} Operation.`:'';
  const rows=`<div class="tpl-total-pair"><span>Theo Excel</span><strong title="${Math.round(Number(x.source_seconds)/60)} phút">${esc(src)}</strong></div>`
    +`<div class="tpl-total-pair"><span>MESFlow tính</span><strong title="${calcMin} phút">${esc(calc)}</strong></div>`;
  if(!x.mismatch){
    return `<div class="tpl-total"><div class="tpl-total-main"><span class="tpl-total-label">Tổng thời gian gia công dự kiến</span>`
      +`<strong title="${calcMin} phút">${esc(calc)}</strong><span class="tpl-total-ok">Khớp với Excel</span></div>${rows}`
      +(partial?`<p class="tpl-total-note">${esc(partial.trim())}</p>`:'')+`</div>`;
  }
  const sign=d>0?'+':'−';
  // Nêu ĐÍCH DANH các công đoạn lệch kèm hệ số suy ra được: "chênh 29 giờ" là
  // một con số, "5 công đoạn hệ số x2/x4/x10" là một việc làm được.
  const bad=x.mismatch_operations||[];
  // VỊ TRÍ trước, mã sau: người dùng đang cầm file Excel và cần tới đúng chỗ.
  // "Sheet X, dòng 8-19, ô M14" đưa họ tới nơi; một mã Operation thì không.
  // Template nhập TRƯỚC 71.0.0.312 không có cột vị trí (migration 0053 thêm
  // cột NULL được, cố ý không backfill: dữ liệu nằm trong file gốc chứ không
  // nằm trong DB). Khi đó phải NÓI RA lý do và cách lấy, chứ không im lặng bỏ
  // trống -- người đọc sẽ tưởng hệ thống không biết chỗ nào lệch.
  const missingWhere=bad.length&&bad.every(o=>!o.sheet);
  const where=o=>{
    if(!o.sheet)return '';
    const rows=(o.row_start&&o.row_end)?` dòng ${o.row_start}–${o.row_end}`
      :(o.row_start?` dòng ${o.row_start}`:'');
    return `<span class="tpl-total-where">${esc(o.sheet)}${rows}${o.cell?` · ô ${esc(o.cell)}`:''}</span>`;
  };
  const list=bad.length?`<ul class="tpl-total-list">`+bad.slice(0,8).map(o=>
      `<li>${where(o)}<code>${esc(o.code||'')}</code> ${esc(o.name||'')}`
      +(o.implied_multiplier?` <b>×${o.implied_multiplier}</b>`:'')
      +` <span>Excel ${esc(fmtDuration(o.source_seconds))} · MESFlow ${esc(fmtDuration(o.calculated_seconds))}`
      +` · chênh ${esc(fmtDuration(Math.abs(o.delta_seconds||0)))}</span>`
      +(o.formula?`<code class="tpl-total-formula">${esc(o.formula)}</code>`:'')
      +`</li>`
    ).join('')
    +(bad.length>8?`<li class="muted">…và ${bad.length-8} công đoạn nữa</li>`:'')
    +`</ul>`
    // Không bắt người dùng upload lại thứ hệ thống đang giữ: file gốc vẫn nằm
    // trong kho blob, và nút này đọc lại chính nó để điền vị trí. Chỉ chạm vào
    // năm cột chẩn đoán -- số giờ lệch giữ nguyên, vì nó là tín hiệu.
    +(missingWhere?`<p class="tpl-total-note">Template này nhập trước 71.0.0.312 nên chưa lưu vị trí trên file (tờ, dòng, ô, công thức). Hệ thống vẫn giữ file Excel gốc, bấm nút dưới đây để đọc lại và điền vị trí — không cần upload lại.</p>`
      +`<button class="btn" type="button" id="tplReparseSource">Phân tích lại file gốc</button>`:'')
    :'';
  return `<div class="tpl-total tpl-total-warn"><div class="tpl-total-main"><span class="tpl-total-label">Tổng thời gian gia công dự kiến</span>`
    +`<strong title="${calcMin} phút">${esc(calc)}</strong>`
    +`<span class="tpl-total-badge">Chênh ${sign}${esc(fmtDuration(Math.abs(d)))}</span></div>${rows}`
    +`<p class="tpl-total-note">Lệch ở <b>${x.mismatch_operation_count||bad.length}</b>/${x.operation_count} Operation. Nguyên nhân đã biết: công thức Excel của những block đó có thêm hệ số số lượng chi tiết (ví dụ <code>=$I$4*L14*10/3600</code>) — hệ số nằm trong công thức, không nằm trong ô nào, nên khi đọc file không lấy được.${esc(partial)}</p>${list}</div>`;
}
// Template KHÔNG có trường số lượng, nên ở đây không được phép bịa ra một
// "tổng". Cái tính được và có thật là thời gian dự kiến để một sản phẩm đi hết
// mọi Operation — nói rõ đó là cho 1 sản phẩm. Ô "Tổng thời gian dự kiến" vẫn
// hiện nhưng là "—", kèm lý do, để người dùng biết nó thiếu gì chứ không
// tưởng hệ thống quên tính.
function templateExpectedHtml(parts){
  const ops=(parts||[]).flatMap(p=>p.operations||[]);
  let perOne=0,counted=0;
  for(const o of ops){
    const t=expectedTiming({perUnitSeconds:o.standard_seconds_per_unit});
    if(t.hasPerUnit){perOne+=t.perUnitSeconds;counted++}
  }
  const perOneText=counted?fmtDuration(perOne):EXPECTED_EMPTY;
  return `<p class="template-expected-summary">`
    +`<span class="time-metric expected"><small>Dự kiến / 1 sản phẩm</small><b>${perOneText}</b></span>`
    +`<span class="time-metric expected total"><small>Tổng thời gian dự kiến</small><b>${EXPECTED_EMPTY}</b></span>`
    +`<small class="template-expected-note">Template chưa có số lượng — tổng được tính khi tạo Production Order.</small>`
    +`</p>`;
}
function drawTemplateOldEditor(){const e=document.getElementById('tplEditor'),t=templateUi.current;if(!e||!t)return;const parts=normalizeOldTree(),createPo=document.getElementById('tplCreatePO');if(createPo)createPo.disabled=!t.id;e.innerHTML=`<div class="panel-head template-old-head"><div><h2>${templateUi.isNew?'Template chưa đặt tên':`${esc(t.code)} · ${esc(t.name)}`}</h2><p>${templateUi.isNew?'Điền thông tin chung, sau đó thêm Part và Operation.':'Các Production Order đã tạo sẽ không bị thay đổi khi sửa Template này.'}</p></div><div class="template-editor-actions"><button class="btn primary" id="tplSave">Lưu thay đổi</button>${t.id?'<button class="btn" id="tplDownloadSource">⬇ Tải file Excel gốc</button>':''}${t.id?'<button class="btn danger" id="tplDelete">Xóa Template</button>':''}</div></div><div class="template-old-form"><label>Mã Template <small>Bắt buộc, không trùng</small><input id="tplCode" value="${esc(t.code||'')}"></label><label>Tên Template <small>Tên dễ nhận biết</small><input id="tplName" value="${esc(t.name||'')}"></label><label>Sản phẩm <small>Sản phẩm đầu ra</small><input id="tplProduct" value="${esc(t.product||'')}"></label><label>Phiên bản <small>Ví dụ: 1.0</small><input id="tplVersion" value="${esc(t.version||'1.0')}"></label><label class="template-old-check"><input id="tplActive" type="checkbox" ${t.active!==false?'checked':''}> Cho phép dùng Template này để tạo PO</label></div>${templateExpectedTimeBox(templateUi.tree&&templateUi.tree.expected_time)}<div class="template-old-section"><div class="panel-head"><div><h2>Cấu trúc sản xuất</h2><p>Mỗi Part chứa các Operation thực hiện trực tiếp trên Part đó.</p>${templateExpectedHtml(parts)}</div><button class="btn" id="tplAddPart">+ Thêm Part</button></div><div id="tplParts">${parts.length?parts.map(oldPartBox).join(''):'<div class="empty-hint"><b>Chưa có Part</b><span>Thêm Part đầu tiên, sau đó khai báo các Operation bên trong.</span><button class="btn" type="button" id="tplEmptyAddPart">+ Thêm Part</button></div>'}</div></div>${t.id?'<div class="template-old-section" id="tplImportHistory"></div>':''}`;
  if(t.id)loadTemplateImportHistory(t.id);
  ['tplCode','tplName','tplProduct','tplVersion','tplActive'].forEach(id=>document.getElementById(id).oninput=()=>templateUi.dirty=true);
  document.getElementById('tplSave').onclick=saveTemplateOld;if(t.id)document.getElementById('tplDelete').onclick=()=>removeTemplate(t.id);if(t.id)document.getElementById('tplDownloadSource').onclick=()=>downloadTemplateSource(t.id);const reparse=document.getElementById('tplReparseSource');if(reparse&&t.id)reparse.onclick=()=>reanalyzeTemplateSource(t.id);const addPart=()=>{const ps=normalizeOldTree();ps.push({key:`new-${Date.now()}`,code:'',name:'',sort_order:ps.length,operations:[]});applyOldParts(ps);templateUi.dirty=true;drawTemplateOldEditor()};document.getElementById('tplAddPart').onclick=addPart;const emptyAdd=document.getElementById('tplEmptyAddPart');if(emptyAdd)emptyAdd.onclick=addPart;bindOldEditorEvents(parts)
}
function oldPartBox(p,pi){const drawing=p.drawing_path?`<a class="template-drawing-link" href="/uploads/${esc(p.drawing_path)}" target="_blank">${esc(p.drawing_name||p.drawing_path.split('/').pop())}</a>`:'<span class="muted">Chưa đính kèm bản vẽ</span>';return `<section class="part-block template-old-part" data-part="${pi}"><header class="part-block-head template-old-part-head"><span class="part-block-badge template-part-number">Part ${pi+1}</span><label>Mã Part<input data-pf="code" value="${esc(p.code||'')}" placeholder="Ví dụ: P01"></label><label>Tên Part<input data-pf="name" value="${esc(p.name||'')}" placeholder="Tên chi tiết hoặc cụm"></label><button class="btn part-block-destructive" data-remove-part="${pi}">Xóa Part</button></header><div class="part-block-util template-part-drawing"><div><b>Bản vẽ kỹ thuật</b><span>${drawing}</span></div><input type="file" data-drawing-file="${pi}" accept=".pdf,.png,.jpg,.jpeg,.webp,.svg,.dxf,.dwg,.step,.stp,.iges,.igs,.zip" hidden><button class="btn" data-upload-drawing="${pi}">${p.drawing_path?'Đổi bản vẽ':'Đính kèm bản vẽ'}</button>${p.drawing_path?`<button class="btn danger" data-remove-drawing="${pi}">Gỡ</button>`:''}</div><div class="part-block-section template-old-part-title"><b>Danh sách Operation</b><span>Thực hiện theo thứ tự từ trên xuống.</span></div><div class="op-list template-old-op-table"><div class="op-list-head template-old-op-header no-order"><span>Mã OP</span><span>Tên Operation</span><span>Thiết bị</span><span>Thời gian / SP</span><span></span></div>${(p.operations||[]).map((o,oi)=>oldOperationRow(o,pi,oi)).join('')}</div><footer class="part-block-foot template-old-op-actions"><button class="btn part-block-add" data-add-op="${pi}">+ Thêm Operation</button></footer></section>`}
function cycleTimeDisplay(o){const sec=Number(o.standard_seconds_per_unit||0);if(sec>=60)return {value:Number((sec/60).toFixed(2)),unit:'minute'};return {value:sec,unit:'second'}}
function oldOperationRow(o,pi,oi){
  // Nhãn phải gọi tên Part. Giá trị vẫn là MÃ, vì input_source_code của
  // Template lưu mã chứ không lưu id (Operation thật chưa tồn tại lúc soạn
  // Template) -- nhưng hai Part được phép dùng lại một mã, nên nếu nhãn chỉ có
  // mã thì người soạn không phân biệt được hai dòng giống hệt nhau trong danh
  // sách, và bộ giải khi tạo PO sẽ từ chối vì mơ hồ mà họ không hiểu vì sao.
  const all=normalizeOldTree().flatMap(p=>(p.operations||[]).map(x=>({op:x,part:p})));
  const sources=all.filter(x=>x.op!==o&&String(x.op.code||'').trim()).map(x=>`<option value="${esc(String(x.op.code||'').toUpperCase())}" ${String(o.input_source_code||'').toUpperCase()===String(x.op.code||'').toUpperCase()?'selected':''}>${esc(x.part.code||'?')} → ${esc(x.op.code)} · ${esc(x.op.name||'')}</option>`).join('');return `<div class="op-row template-old-op-row no-order" data-part="${pi}" data-op="${oi}"><input data-of="code" value="${esc(o.code||'')}" placeholder="Mã OP"><input data-of="name" value="${esc(o.name||'')}" placeholder="Tên Operation"><select data-of="equipment_code">${oldEquipmentOptions(o.equipment_code||'')}</select><span class="op-cycle-cell"><span class="cycle-time-input"><input data-cycle-value type="number" min="0" step="0.01" value="${cycleTimeDisplay(o).value}"><select data-cycle-unit><option value="second" ${cycleTimeDisplay(o).unit==='second'?'selected':''}>giây/SP</option><option value="minute" ${cycleTimeDisplay(o).unit==='minute'?'selected':''}>phút/SP</option></select></span>${expectedPerUnitHtml(expectedTiming({perUnitSeconds:o.standard_seconds_per_unit}))}</span><button class="op-row-remove template-op-remove" type="button" title="Xóa Operation" aria-label="Xóa Operation" data-remove-op="${pi}:${oi}"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 7h14M9 7V4h6v3m-8 0 1 13h8l1-13M10 11v5m4-5v5"/></svg></button><div class="op-subrow template-flow-row"><label><input type="checkbox" data-flow-enabled ${o.input_flow_enabled?'checked':''}> Giới hạn đầu vào</label><select data-flow-source ${o.input_flow_enabled?'':'disabled'}><option value="">-- OP nguồn --</option>${sources}</select><select data-flow-kind ${o.input_flow_enabled?'':'disabled'}><option value="GOOD" ${String(o.input_source_kind||'GOOD')==='GOOD'?'selected':''}>Nguồn đạt</option><option value="REWORK" ${String(o.input_source_kind||'GOOD')==='REWORK'?'selected':''}>Nguồn lỗi sửa được</option></select></div></div>`}

function applyOldParts(parts){
  if(!templateUi.tree)templateUi.tree={parts:[],operations:[],equipment:[]};
  templateUi.tree.parts=parts.map(({operations,...part})=>part);
  templateUi.tree.operations=parts.flatMap(part=>(part.operations||[]).map(operation=>({...operation,part_key:part.key,part_id:part.id??operation.part_id??null})));
}

function bindOldEditorEvents(parts){document.querySelectorAll('[data-part]').forEach(row=>{if(!row.classList.contains('template-old-part'))return;const pi=Number(row.dataset.part);row.querySelectorAll('[data-pf]').forEach(el=>el.oninput=()=>{let v=el.value;if(el.dataset.pf==='sort_order')v=Number(v||0);parts[pi][el.dataset.pf]=v;applyOldParts(parts);templateUi.dirty=true})});document.querySelectorAll('.template-old-op-row').forEach(row=>{const pi=Number(row.dataset.part),oi=Number(row.dataset.op);row.querySelectorAll('[data-of]').forEach(el=>el.oninput=()=>{let v=el.value;if(['sort_order'].includes(el.dataset.of))v=Number(v||0);parts[pi].operations[oi][el.dataset.of]=v;applyOldParts(parts);templateUi.dirty=true});const cv=row.querySelector('[data-cycle-value]'),cu=row.querySelector('[data-cycle-unit]');const syncCycle=()=>{parts[pi].operations[oi].standard_seconds_per_unit=Number(cv.value||0)*(cu.value==='minute'?60:1);applyOldParts(parts);templateUi.dirty=true};cv.oninput=syncCycle;cu.onchange=syncCycle;const fe=row.querySelector('[data-flow-enabled]'),fs=row.querySelector('[data-flow-source]'),fk=row.querySelector('[data-flow-kind]');fe.onchange=()=>{parts[pi].operations[oi].input_flow_enabled=fe.checked;fs.disabled=!fe.checked;fk.disabled=!fe.checked;if(!fe.checked)parts[pi].operations[oi].input_source_code='';applyOldParts(parts);templateUi.dirty=true};fs.onchange=()=>{parts[pi].operations[oi].input_source_code=fs.value;applyOldParts(parts);templateUi.dirty=true};fk.onchange=()=>{parts[pi].operations[oi].input_source_kind=fk.value;applyOldParts(parts);templateUi.dirty=true}});document.querySelectorAll('[data-add-op]').forEach(b=>b.onclick=()=>{const pi=Number(b.dataset.addOp);parts[pi].operations.push({code:'',name:'',equipment_code:'',standard_seconds_per_unit:0,input_flow_enabled:false,input_source_code:'',input_source_kind:'GOOD',defects_consume_input:true,sort_order:parts[pi].operations.length});applyOldParts(parts);templateUi.dirty=true;drawTemplateOldEditor()});document.querySelectorAll('[data-remove-op]').forEach(b=>b.onclick=()=>{const [pi,oi]=b.dataset.removeOp.split(':').map(Number);parts[pi].operations.splice(oi,1);applyOldParts(parts);templateUi.dirty=true;drawTemplateOldEditor()});document.querySelectorAll('[data-upload-drawing]').forEach(b=>b.onclick=()=>document.querySelector(`[data-drawing-file="${b.dataset.uploadDrawing}"]`).click());document.querySelectorAll('[data-drawing-file]').forEach(input=>input.onchange=async()=>{const pi=Number(input.dataset.drawingFile),file=input.files[0];if(!file)return;const data=new FormData();data.append('file',file);input.disabled=true;try{const r=await fetch('/api/template-parts/upload-drawing',{method:'POST',body:data});const d=await r.json().catch(()=>({}));if(!r.ok||!d.ok)throw new Error(d.message||`HTTP ${r.status}`);parts[pi].drawing_path=d.path;parts[pi].drawing_name=d.name;applyOldParts(parts);templateUi.dirty=true;drawTemplateOldEditor();toast('Đã upload bản vẽ')}catch(err){alert(err.message)}finally{input.disabled=false}});document.querySelectorAll('[data-remove-drawing]').forEach(b=>b.onclick=()=>{const pi=Number(b.dataset.removeDrawing);parts[pi].drawing_path='';parts[pi].drawing_name='';applyOldParts(parts);templateUi.dirty=true;drawTemplateOldEditor()});document.querySelectorAll('[data-remove-part]').forEach(b=>b.onclick=()=>{const pi=Number(b.dataset.removePart),n=parts[pi].operations.length;if(n&&!confirm(`Part này có ${n} Operation. Xóa luôn?`))return;parts.splice(pi,1);applyOldParts(parts);templateUi.dirty=true;drawTemplateOldEditor()})}
async function saveTemplateOld(){const save=document.getElementById('tplSave'),original=save?.textContent||'Lưu thay đổi',payload={code:document.getElementById('tplCode').value.trim().toUpperCase(),name:document.getElementById('tplName').value.trim(),product:document.getElementById('tplProduct').value.trim(),version:document.getElementById('tplVersion').value.trim()||'1.0',active:document.getElementById('tplActive').checked};if(!payload.code||!payload.name)return alert('Mã và tên Template không được để trống.');const parts=normalizeOldTree();parts.forEach(p=>{p.code=String(p.code||'').trim().toUpperCase();p.name=String(p.name||'').trim();(p.operations||[]).forEach(o=>{o.code=String(o.code||'').trim().toUpperCase();o.name=String(o.name||'').trim()})});if(parts.some(p=>!p.code||!p.name))return alert('Mỗi Part phải có mã và tên.');if(parts.some(p=>(p.operations||[]).some(o=>!o.name)))return alert('Tên Operation không được để trống.');if(save){save.disabled=true;save.textContent='Đang lưu…'}try{let id=templateUi.current.id;if(templateUi.isNew){const d=await api('/api/templates',{method:'POST',body:JSON.stringify(payload)});id=d.id}else await api(`/api/templates/${id}`,{method:'PATCH',body:JSON.stringify(payload)});const treePayload={parts:parts.map(({operations,...p})=>p),operations:parts.flatMap(p=>(p.operations||[]).map(o=>({...o,part_key:p.key}))),equipment:templateUi.tree.equipment||[]};await api(`/api/templates/${id}/tree`,{method:'PUT',body:JSON.stringify(treePayload)});templateUi.dirty=false;toast('Đã lưu Template');await renderTemplates(id)}catch(e){alert(e.message);if(save?.isConnected){save.disabled=false;save.textContent=original}}}
async function cloneTemplateOld(){if(!templateUi.current?.id)return alert('Hãy chọn Template cần nhân bản.');const src=templateUi.current,code=prompt('Mã Template mới',`${src.code}-COPY`);if(!code)return;try{const d=await api('/api/templates',{method:'POST',body:JSON.stringify({code:code.trim().toUpperCase(),name:`${src.name} (bản sao)`,product:src.product||'',version:src.version||'1.0',active:false})});const parts=normalizeOldTree(),payload={parts:parts.map(({operations,...p})=>({...p,key:`copy-${p.key}`})),operations:[],equipment:templateUi.tree.equipment||[]};const keyMap=Object.fromEntries(parts.map(p=>[p.key,`copy-${p.key}`]));payload.operations=parts.flatMap(p=>(p.operations||[]).map(o=>({...o,part_key:keyMap[p.key]})));await api(`/api/templates/${d.id}/tree`,{method:'PUT',body:JSON.stringify(payload)});toast('Đã nhân bản Template');renderTemplates(d.id)}catch(e){alert(e.message)}}
window.removeTemplate=async id=>{if(!confirm('Xóa Template và toàn bộ Part/Operation bên trong?'))return;try{await api(`/api/templates/${id}`,{method:'DELETE'});toast('Đã xóa Template');renderTemplates()}catch(e){alert(e.message)}};
window.instantiateTemplate=async id=>{try{const [td,so]=await Promise.all([api(`/api/templates/${id}`),api('/api/sales-orders?limit=500')]);showInstantiateTemplateModal(td.item,so.items||[])}catch(e){alert(e.message)}};
function showInstantiateTemplateModal(t,salesOrders){const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal"><h2>Tạo Production Order</h2><p class="modal-note">Từ Template <b>${esc(t.code)} · ${esc(t.name)}</b></p><form id="instantiateForm"><div class="form-grid"><label>Mã Production Order<input name="code" required></label><label>Số lượng kế hoạch<input name="planned_quantity" type="number" min="1" value="1" required></label><label>Sales Order<select name="sales_order_id"><option value="">Không gắn</option>${salesOrders.map(x=>`<option value="${x.id}">${esc(x.order_no)} · ${esc(x.customer_name||'')}</option>`).join('')}</select></label><label>Ưu tiên<select name="priority"><option>NORMAL</option><option>HIGH</option><option>URGENT</option><option>LOW</option></select></label><label>Hạn giao<input name="due_date" type="date"></label>${poPlannedDateField('Bắt đầu dự kiến','planned_start_at')}${poPlannedDateField('Kết thúc dự kiến','planned_end_at')}<label class="full-row">Ghi chú<textarea name="notes" rows="3"></textarea></label></div><div class="modal-actions"><button type="button" class="btn" id="cancelInstantiate">Hủy</button><button class="btn primary" type="submit">Tạo Production Order</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancelInstantiate').onclick=()=>box.remove();box.querySelector('#instantiateForm').onsubmit=async e=>{e.preventDefault();const f=e.target,p={code:f.code.value.trim().toUpperCase(),planned_quantity:Number(f.planned_quantity.value||0),sales_order_id:f.sales_order_id.value?Number(f.sales_order_id.value):null,priority:f.priority.value,due_date:f.due_date.value||null,planned_start_at:localInputToIso(f.planned_start_at.value),planned_end_at:localInputToIso(f.planned_end_at.value,true),notes:f.notes.value.trim()};if(p.planned_start_at&&p.planned_end_at&&new Date(p.planned_end_at)<=new Date(p.planned_start_at))return alert('Ngày kết thúc dự kiến không được trước ngày bắt đầu.');try{const d=await api(`/api/templates/${t.id}/instantiate`,{method:'POST',body:JSON.stringify(p)});box.remove();toast(`Đã tạo ${d.production_order_code}: ${d.parts_created} Part · ${d.operations_created} OP`);openProductionOrder(Number(d.production_order_id))}catch(err){alert(err.message)}}}



function attachGuideTabs(active){
  // Compact horizontal sub-tab bar below the PageHeader, inside the page
  // content area -- reuses the app's one canonical navigation-tab
  // component (.mf-tabs/.mf-tab, shared with Exception Center/Production
  // Trace/System Logs) rather than inventing another tab visual language.
  // Re-parents whatever this render pass already put into #content (the
  // MESFlow hero+grid or the ESP hero+workspace) below the tab bar, inside
  // one .page-shell, so both render functions stay unchanged otherwise.
  const inner=content.firstElementChild;
  const tabs=document.createElement('nav');tabs.className='guide-tabs mf-tabs';
  tabs.innerHTML=`<button type="button" class="mf-tab ${active==='mesflow'?'active':''}" data-tab="mesflow">KIMEX</button><button type="button" class="mf-tab ${active==='esp'?'active':''}" data-tab="esp">ESP Kiosk</button>`;
  const buttons=tabs.querySelectorAll('button');buttons[0].onclick=()=>renderTutorials();buttons[1].onclick=()=>renderEspKioskTutorial();
  const shell=document.createElement('div');shell.className='page-shell';
  shell.appendChild(tabs);
  if(inner)shell.appendChild(inner);
  content.innerHTML='';content.appendChild(shell);
}

async function renderTutorials(){
  title.textContent='Hướng dẫn';
  subtitle.textContent='Video hướng dẫn được lưu riêng và có thể cập nhật mà không cần build lại KIMEX';
  content.innerHTML=`<div class="tutorial-shell">
    ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="tutorialSearch" placeholder="Tìm PO, Kiosk, phiên làm việc, phân quyền..."></label><label><span>Nhóm</span><select id="tutorialCategory"><option value="">Tất cả nhóm</option></select></label>'})}
    <div id="tutorialEmpty" class="empty" hidden><b>Video hướng dẫn chưa được publish.</b><span>Publish tutorial từ Deploy Agent để hiển thị thư viện.</span></div>
    <section id="tutorialGrid" class="tutorial-grid"></section>
    <div class="tutorial-player-backdrop" id="tutorialPlayer" hidden>
      <div class="tutorial-player-card">
        <div class="tutorial-player-head"><div><b id="tutorialPlayerTitle"></b><small id="tutorialPlayerDesc"></small></div><button class="btn" id="tutorialClose">Đóng</button></div>
        <video id="tutorialVideo" controls preload="metadata" playsinline></video>
      </div>
    </div>
  </div>`;attachGuideTabs('mesflow');
  const tutorialShell=content.querySelector('.tutorial-shell');
  let items=[];
  try{
    const response=await fetch('/tutorials/manifest.json',{credentials:'same-origin',cache:'no-store'});
    if(!response.ok)throw new Error('Video hướng dẫn chưa được publish.');
    const manifest=await response.json();items=(manifest.videos||manifest.items||[]).sort((a,b)=>Number(a.order||0)-Number(b.order||0)).map(x=>({...x,url:'/tutorials/'+x.file}));
  }catch(e){
    if(!tutorialShell.isConnected)return;
    document.getElementById('tutorialEmpty').hidden=false;
    document.getElementById('tutorialEmpty').querySelector('span').textContent=e.message||'Không đọc được thư viện hướng dẫn';
    return;
  }
  // A tab/page change removes this render's shell while its fetch is pending.
  if(!tutorialShell.isConnected)return;
  const grid=document.getElementById('tutorialGrid'),empty=document.getElementById('tutorialEmpty');
  const cat=document.getElementById('tutorialCategory'),search=document.getElementById('tutorialSearch');
  [...new Set(items.map(x=>x.category||'Khác'))].sort().forEach(x=>cat.insertAdjacentHTML('beforeend',`<option value="${esc(x)}">${esc(x)}</option>`));
  const draw=()=>{
    const q=(search.value||'').trim().toLowerCase(),c=cat.value;
    const rows=items.filter(x=>(!c||(x.category||'Khác')===c)&&(!q||`${x.title||''} ${x.description||''} ${x.category||''}`.toLowerCase().includes(q)));
    empty.hidden=rows.length>0;
    grid.innerHTML=rows.map((x,i)=>`<article class="tutorial-card" data-i="${items.indexOf(x)}">
      <div class="tutorial-thumb"><span>${esc(x.order||String(i+1).padStart(2,'0'))}</span><i>▶</i></div>
      <div class="tutorial-copy"><small>${esc(x.category||'Hướng dẫn')}</small><h3>${esc(x.title||x.file)}</h3><p>${esc(x.description||'')}</p>
      <div class="tutorial-meta">${x.duration||x.duration_seconds?`<span>${esc(x.duration||Math.round(Number(x.duration_seconds)/60)+' phút')}</span>`:''}${x.size_bytes?`<span>${Math.max(1,Math.round(Number(x.size_bytes)/1024/1024))} MB</span>`:''}</div></div>
    </article>`).join('');
    grid.querySelectorAll('.tutorial-card').forEach(card=>card.onclick=()=>openTutorial(items[Number(card.dataset.i)]));
  };
  const player=document.getElementById('tutorialPlayer'),video=document.getElementById('tutorialVideo');
  const openTutorial=x=>{
    document.getElementById('tutorialPlayerTitle').textContent=x.title||x.file;
    document.getElementById('tutorialPlayerDesc').textContent=x.description||'';
    video.src=x.url;video.onerror=()=>{document.getElementById('tutorialPlayerDesc').textContent='Video này hiện không tải được. Các video khác vẫn có thể xem.'};player.hidden=false; video.play().catch(()=>{});
  };
  const close=()=>{video.pause();video.removeAttribute('src');video.load();player.hidden=true};
  document.getElementById('tutorialClose').onclick=close;
  player.onclick=e=>{if(e.target===player)close()};
  search.oninput=draw;cat.onchange=draw;draw();
}

async function renderEspKioskTutorial(){
  title.textContent='Hướng dẫn';subtitle.textContent='Hướng dẫn KIMEX và thiết bị ESP Kiosk';
  content.innerHTML=`<div class="tutorial-shell esp-guide-shell"><section class="tutorial-hero esp-guide-hero"><div><span class="eyebrow">ESP KIOSK</span><div class="tutorial-meta" id="espTutorialVersions"></div></div></section><div id="espTutorialEmpty" class="empty" hidden><b>Chưa có video hướng dẫn ESP Kiosk được publish.</b><span>Vui lòng liên hệ quản trị viên.</span></div><section id="espTutorialWorkspace" class="esp-guide-workspace" hidden><aside class="esp-guide-list"><h3>Danh sách video</h3><div id="espTutorialList"></div></aside><article class="esp-guide-player"><div class="esp-guide-player-copy"><span id="espTutorialOrder"></span><div><h3 id="espTutorialPlayerTitle"></h3><p id="espTutorialPlayerDesc"></p></div></div><video id="espTutorialVideo" controls preload="metadata" playsinline></video></article></section></div>`;attachGuideTabs('esp');
  let manifest;
  try{manifest=(await api('/api/esp-kiosk-tutorial')).manifest}catch(e){const empty=document.getElementById('espTutorialEmpty');empty.hidden=false;empty.innerHTML='<b>Không tải được bộ hướng dẫn ESP Kiosk.</b><span>Vui lòng liên hệ quản trị viên.</span>';return}
  if(!manifest){document.getElementById('espTutorialEmpty').hidden=false;return}
  document.getElementById('espTutorialVersions').innerHTML=`<span>Firmware áp dụng: <b>${esc(manifest.firmware_version||'—')}</b></span><span>Phiên bản hướng dẫn: <b>${esc(manifest.tutorial_version||'—')}</b></span>`;
  const items=manifest.videos||[],empty=document.getElementById('espTutorialEmpty'),workspace=document.getElementById('espTutorialWorkspace');
  if(!items.length){empty.hidden=false;return}workspace.hidden=false;
  const list=document.getElementById('espTutorialList'),video=document.getElementById('espTutorialVideo');
  list.innerHTML=items.map((x,i)=>`<button type="button" data-i="${i}"><span>${i+1}</span><b>${esc(x.title||'Video hướng dẫn')}</b><small>${x.duration_seconds?`${Math.round(Number(x.duration_seconds))} giây`:''}</small></button>`).join('');
  const select=index=>{const item=items[index];video.pause();document.getElementById('espTutorialOrder').textContent=String(index+1).padStart(2,'0');document.getElementById('espTutorialPlayerTitle').textContent=item.title||'Video hướng dẫn';document.getElementById('espTutorialPlayerDesc').textContent=item.description||'';video.src=item.url;video.load();list.querySelectorAll('button').forEach((button,i)=>{button.classList.toggle('active',i===index);button.setAttribute('aria-current',i===index?'true':'false')})};
  list.querySelectorAll('button').forEach(button=>button.onclick=()=>select(Number(button.dataset.i)));select(0);
}

async function renderSimple(t,url){title.textContent=t;subtitle.textContent='Dữ liệu trực tiếp từ cơ sở dữ liệu';content.innerHTML='<div class="panel">Đang tải...</div>';try{const d=await api(url);content.innerHTML=`<div class="panel"><div class="panel-head"><h2>${t}</h2><button class="btn" onclick="openPage('${document.querySelector('.nav-item.active')?.dataset.page}')">Làm mới</button></div>${table(d.items||[])}</div>`}catch(e){content.innerHTML=`<div class="panel danger">${esc(e.message)}</div>`}}
async function renderMonitoring(){title.textContent='Monitoring';subtitle.textContent='Trạng thái dịch vụ và cơ sở dữ liệu';content.innerHTML='<div class="panel">Đang tải...</div>';try{const d=await api('/api/system/monitoring');content.innerHTML=`<div class="panel"><pre class="json">${esc(JSON.stringify(d,null,2))}</pre></div>`}catch(e){content.innerHTML=`<div class="panel danger">${esc(e.message)}</div>`}}

async function renderUsers(){
  title.textContent='Người dùng hệ thống';subtitle.textContent='Quản lý tài khoản, vai trò, quyền truy cập và trạng thái sử dụng.';
  if(!hasPermission('users.view')){
    content.innerHTML='<section class="panel empty">Bạn không có quyền xem danh sách người dùng.</section>';return;
  }
  try{
    const d=await api('/api/users'),items=d.items||[];
    window.userAdminData={items,roles:d.roles||[]};
    const active=items.filter(x=>x.active).length,admins=items.filter(x=>x.role==='admin').length,mustChange=items.filter(x=>x.must_change_password).length;
    content.innerHTML=`<div class="page-shell">
  <div class="page-header"><div class="page-header-actions"><button class="btn" id="rolePermissions">Vai trò & phân quyền</button><button class="btn" id="ownPassword">Đổi mật khẩu của tôi</button><button class="btn primary" id="addUser">+ Tạo người dùng</button></div></div>
  <div class="system-user-summary"><article><span>Tổng tài khoản</span><b>${items.length}</b></article><article><span>Đang hoạt động</span><b>${active}</b></article><article><span>Quản trị viên</span><b>${admins}</b></article><article><span>Chờ đổi mật khẩu</span><b>${mustChange}</b></article></div>
  ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="userSearch" placeholder="Tên đăng nhập hoặc tên hiển thị"></label><label><span>Vai trò</span><select id="userRole"><option value="">Tất cả vai trò</option>'+(d.roles||[]).map(r=>`<option value="${esc(r)}">${esc(userRoleText(r))}</option>`).join('')+'</select></label><label><span>Trạng thái</span><select id="userState"><option value="">Tất cả trạng thái</option><option value="active">Đang hoạt động</option><option value="locked">Đã khóa</option><option value="password">Chờ đổi mật khẩu</option></select></label>'})}
  <section class="content-panel"><div class="content-panel-head"><div><h3>Tài khoản theo bộ lọc</h3></div></div><div class="content-panel-body" id="userList"></div></section>
</div>`;
    const draw=()=>{
      const q=document.getElementById('userSearch').value.trim().toLowerCase();
      const role=document.getElementById('userRole').value;
      const state=document.getElementById('userState').value;
      const rows=items.filter(u=>(!q||`${u.username} ${u.display_name}`.toLowerCase().includes(q))&&(!role||u.role===role)&&(!state||(state==='active'&&u.active)||(state==='locked'&&!u.active)||(state==='password'&&u.must_change_password)));
      const rowHtml=rows.map(u=>{
        const mine=Number(u.id)===Number(window.MESFLOW_USER?.id)?' · Tài khoản của bạn':'';
        const security=u.must_change_password?'<span class="user-security warning">Cần đổi mật khẩu</span><small>Yêu cầu đổi ở lần đăng nhập tiếp theo</small>':'<span class="user-security ok">Mật khẩu đã xác nhận</span><small>Không có yêu cầu bắt buộc</small>';
        return `<tr><td><b>${esc(u.display_name)}</b><small>@${esc(u.username)}${mine}</small></td><td><span class="user-role ${esc(u.role)}">${esc(userRoleText(u.role))}</span><small>${esc(userRoleHint(u.role))}</small></td><td><span class="user-access ${u.active?'active':'locked'}"><i></i>${u.active?'Đang hoạt động':'Đã khóa'}</span></td><td>${security}</td><td><div class="system-user-actions"><button class="btn" onclick="editUser(${u.id})">Sửa tài khoản</button><button class="btn" data-reset-user="${u.id}">Đặt lại mật khẩu</button></div></td></tr>`;
      }).join('');
      document.getElementById('userList').innerHTML=rows.length?`<div class="system-user-count">Hiển thị <b>${rows.length}</b> / ${items.length} tài khoản</div><div class="table-wrap"><table class="system-user-table"><thead><tr><th>Người dùng</th><th>Vai trò và phạm vi</th><th>Trạng thái truy cập</th><th>Bảo mật</th><th>Thao tác</th></tr></thead><tbody>${rowHtml}</tbody></table></div>`:'<div class="catalog-empty"><b>Không có tài khoản phù hợp</b><span>Thử thay đổi bộ lọc hiện tại.</span></div>';
      document.querySelectorAll('[data-reset-user]').forEach(button=>button.onclick=()=>{const user=items.find(item=>Number(item.id)===Number(button.dataset.resetUser));resetUserPassword(user.id,user.username)});
    };
    ['userSearch','userRole','userState'].forEach(id=>document.getElementById(id).addEventListener(id==='userSearch'?'input':'change',draw));draw();
    const addUser=document.getElementById('addUser');if(addUser){addUser.disabled=!hasPermission('users.manage');addUser.onclick=()=>userModal()}
    document.getElementById('rolePermissions').onclick=()=>{AppNav.push(()=>renderUsers());AppNav.setQuery({roles:1},{replace:false});renderRolePermissions()};
    document.getElementById('ownPassword').onclick=changeOwnPasswordModal;
  }catch(e){content.innerHTML=`<div class="panel empty">Không tải được danh sách người dùng: ${esc(e.message)}</div>`}
}
function userRoleText(role){return {admin:'Quản trị viên',manager:'Quản lý',supervisor:'Quản đốc',operator:'Vận hành',viewer:'Chỉ xem',super_admin:'Super Admin / IT'}[role]||role}
function userRoleHint(role){return {admin:'Toàn quyền hệ thống',manager:'Quản lý kế hoạch và vận hành',supervisor:'Điều hành và xử lý tại xưởng',operator:'Thao tác sản xuất và kiosk',viewer:'Chỉ theo dõi dữ liệu',super_admin:'Bảo trì kỹ thuật MESFlow: sức khỏe, lỗi hệ thống, dịch vụ'}[role]||'Phạm vi theo cấu hình hệ thống'}
window.editUser=id=>{const u=window.userAdminData.items.find(x=>Number(x.id)===Number(id));userModal(u)};
function userModal(user=null){
  // Task spec section 4: only a Super Admin phiên làm việc may grant/keep the
  // Super Admin role -- the backend rejects it either way, but offering it
  // in the dropdown to anyone else would just produce a confusing 403 after
  // filling the whole form. user?.role==='super_admin' keeps it visible
  // (but the backend still 403s any actual change) so a non-super-admin
  // viewing a Super Admin's own account sees their real role instead of it
  // silently vanishing from the list.
  const allRoles=window.userAdminData?.roles||['admin','manager','supervisor','operator','viewer','super_admin'];
  const roles=allRoles.filter(r=>r!=='super_admin'||isSuperAdmin()||user?.role==='super_admin');
  const box=document.createElement('div');box.className='modal-backdrop';
  box.innerHTML=`<div class="modal system-user-modal"><div class="catalog-modal-head"><div><h2>${user?'Chỉnh sửa tài khoản':'Tạo người dùng'}</h2><p>${user?'Cập nhật tên hiển thị, vai trò hoặc trạng thái truy cập.':'Cấp tài khoản riêng theo đúng vai trò công việc.'}</p></div><button type="button" class="btn" id="cancel">Đóng</button></div><form><div class="form-grid"><label>Tên đăng nhập<input name="username" value="${esc(user?.username||'')}" ${user?'disabled':''} required placeholder="Ví dụ: nguyenvana"></label><label>Tên hiển thị<input name="display_name" value="${esc(user?.display_name||'')}" required></label><label>Vai trò<select name="role">${roles.map(r=>`<option value="${r}" ${user?.role===r?'selected':''}>${esc(userRoleText(r))}</option>`).join('')}</select></label>${user?'<label class="form-check"><input class="form-check-input" type="checkbox" name="active" '+(user.active?'checked':'')+'><span class="form-check-label">Cho phép đăng nhập</span></label>':`<label>Mật khẩu ban đầu<input name="password" type="password" minlength="8" required><small>Tối thiểu 8 ký tự, có chữ và số.</small></label><label class="form-check"><input class="form-check-input" type="checkbox" name="must_change_password" checked><span class="form-check-label">Yêu cầu đổi mật khẩu ở lần đăng nhập sau</span></label>`}</div><div class="modal-actions"><button type="button" class="btn" data-user-cancel>Hủy</button><button class="btn primary">${user?'Lưu thay đổi':'Tạo tài khoản'}</button></div></form></div>`;
  document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('[data-user-cancel]').onclick=()=>box.remove();box.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target,p={display_name:f.display_name.value.trim(),role:f.role.value};if(user)p.active=f.active.checked;else Object.assign(p,{username:f.username.value.trim(),password:f.password.value,must_change_password:f.must_change_password.checked});try{await api(user?`/api/users/${user.id}`:'/api/users',{method:user?'PATCH':'POST',body:JSON.stringify(p)});box.remove();toast(user?'Đã cập nhật người dùng':'Đã tạo người dùng');renderUsers()}catch(err){alert(err.message)}};
}
window.resetUserPassword=(id,username)=>{const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal"><h2>Reset mật khẩu · ${esc(username)}</h2><form><label>Mật khẩu mới<input name="password" type="password" minlength="8" required></label><label class="form-check"><input class="form-check-input" type="checkbox" name="must_change" checked><span class="form-check-label">Bắt đổi mật khẩu sau khi đăng nhập</span></label><p class="modal-note">Tối thiểu 8 ký tự, có chữ và số.</p><div class="modal-actions"><button type="button" class="btn" id="cancel">Hủy</button><button class="btn danger">Reset mật khẩu</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('form').onsubmit=async e=>{e.preventDefault();if(!confirm(`Đặt mật khẩu mới cho ${username}?`))return;try{await api(`/api/users/${id}/reset-password`,{method:'POST',body:JSON.stringify({password:e.target.password.value,must_change_password:e.target.must_change.checked})});box.remove();toast('Đã reset mật khẩu');renderUsers()}catch(err){alert(err.message)}}};
function changeOwnPasswordModal(){const box=document.createElement('div');box.className='modal-backdrop';box.innerHTML=`<div class="modal"><h2>Đổi mật khẩu của tôi</h2><form><label>Mật khẩu hiện tại<input name="current_password" type="password" required></label><label>Mật khẩu mới<input name="new_password" type="password" minlength="8" required></label><label>Nhập lại mật khẩu mới<input name="confirm_password" type="password" minlength="8" required></label><div class="modal-actions"><button type="button" class="btn" id="cancel">Hủy</button><button class="btn primary">Đổi mật khẩu</button></div></form></div>`;document.body.appendChild(box);box.querySelector('#cancel').onclick=()=>box.remove();box.querySelector('form').onsubmit=async e=>{e.preventDefault();const f=e.target;if(f.new_password.value!==f.confirm_password.value)return alert('Mật khẩu nhập lại không khớp');try{await api('/api/auth/change-password',{method:'POST',body:JSON.stringify({current_password:f.current_password.value,new_password:f.new_password.value})});box.remove();toast('Đã đổi mật khẩu')}catch(err){alert(err.message)}}}


function kioskDisplayNumber(kiosk){
  const value=kiosk.display_number;
  return Number.isInteger(value)&&value>=1&&value<=2147483647?String(value).padStart(2,'0'):'';
}
function kioskDisplayLabel(kiosk){
  const name=kiosk.device_name&&kiosk.device_name!==kiosk.device_uuid?kiosk.device_name:'Kiosk',number=kioskDisplayNumber(kiosk);
  return number?name+' · '+number:name;
}
// "Cần duyệt lại" hint: the server saw this ACTIVE kiosk's bind refused (no
// current token). The signal is unauthenticated, so the UI only informs; the
// admin acts explicitly through "Đặt Chờ duyệt lại" (existing PENDING flow).
function kioskReapprovalHint(kiosk){
  if(!kiosk.reapproval_hint)return '';
  const uuid=String(kiosk.device_uuid||''),mac=kiosk.reported_mac||kiosk.usb_provision_mac||'';
  return `<div class="kiosk-reapproval-hint"><b>Cần duyệt lại</b><span>Bị từ chối kết nối ${Number(kiosk.refused_bind_count||1)} lần · gần nhất ${kiosk.last_refused_bind_at?fmt(kiosk.last_refused_bind_at):'—'}</span><span>Mã máy ${esc(uuid.slice(0,8))}…${mac?` · MAC ${esc(mac)}`:''}</span><small>Tín hiệu chưa xác thực: kiểm tra màn hình máy hiện CẦN DUYỆT LẠI, rồi bấm Đặt Chờ duyệt lại và duyệt mã 6 ký tự.</small></div>`;
}
function kioskIdentityDetails(kiosk){
  // Device details (SSID, RSSI, MAC, IP, firmware, server origin...) live in
  // pages/kiosk-details.js; this fallback only runs if that file failed to load.
  if(window.MFKioskDetails)return MFKioskDetails.summary(kiosk);
  return `<details class="kiosk-identity-details"><summary>Thông tin kỹ thuật</summary><small>UUID: ${esc(kiosk.device_uuid||'—')}</small></details>`;
}

async function renderKioskManagement(){
  title.textContent='Quản lý trạm Kiosk';subtitle.textContent='Đăng ký thiết bị, theo dõi online/offline, action log và lỗi theo từng trạm';
  content.innerHTML=`<div class="page-shell">
  <div class="page-header"><div id="kmSummary" class="daily-kpis kiosk-kpis"></div><div class="page-header-actions"><button class="btn" id="kmReload">Làm mới</button></div></div>
  ${MFUI.filterBar({content:'<label><span>Tìm nhanh</span><input id="kmSearch" placeholder="Tìm mã máy, tên, trạm, IP, firmware..."></label><label><span>Trạng thái</span><select id="kmState"><option value="">Tất cả trạng thái</option><option value="reapproval">Cần duyệt lại</option><option value="online">Online</option><option value="offline">Offline</option><option value="error">Có lỗi</option><option value="PENDING">Chờ duyệt</option><option value="DISABLED">Đã khóa</option></select></label>'})}
  <section class="content-panel"><div class="content-panel-head"><div><h3>Kiosk theo bộ lọc</h3></div></div><div id="kmReapproval"></div><div class="content-panel-body" id="kmList">Đang tải...</div></section>
  <div class="panel" id="kmDetail"><div class="empty">Chọn một kiosk để xem action timeline.</div></div>
</div>`;
  let data={kiosks:[]},selectedDevice='';
  const draw=()=>{
    const q=(document.getElementById('kmSearch').value||'').trim().toLowerCase(),f=document.getElementById('kmState').value;
    const kiosks=data.kiosks||[],exact=/^\d+$/.test(q)?kiosks.filter(x=>kioskDisplayNumber(x)&&x.display_number===Number(q)):[];
    // Prefer the permanent machine number; retain station/name searching
    // when a numeric query has no exact machine-number match.
    let rows=exact.length?exact:kiosks.filter(x=>JSON.stringify(x).toLowerCase().includes(q));
    if(f==='reapproval')rows=rows.filter(x=>x.reapproval_hint);else if(f==='online')rows=rows.filter(x=>x.online);else if(f==='offline')rows=rows.filter(x=>!x.online);else if(f==='error')rows=rows.filter(x=>Number(x.open_error_count||0)>0||x.last_error);else if(f)rows=rows.filter(x=>x.status===f);
    document.getElementById('kmList').innerHTML=rows.length?`<div class="kiosk-grid">${rows.map(x=>`<article class="kiosk-card ${x.online?'online':'offline'} ${x.open_error_count||x.offline_conflict_count?'has-error':''}" data-device="${esc(x.device_uuid)}"><div class="kiosk-card-head"><div><b class="kiosk-device-label">${esc(kioskDisplayLabel(x))}</b></div><span class="badge ${x.online?'ok':'muted'}">${x.online?'Online':'Offline'}</span>${x.generation_stale?'<span class="badge warn" title="Chưa đối chiếu (DR reconciliation) với generation hiện tại của server">Đang đối chiếu DR</span>':''}${x.reapproval_hint?'<span class="badge danger">Cần duyệt lại</span>':''}</div>${kioskReapprovalHint(x)}<div class="kiosk-meta"><span>Trạm: <b>${esc(x.station_code||'Chưa gán')}</b></span><span>UI: ${esc(x.ui_state||'UNKNOWN')}</span><span>Chờ đồng bộ: ${x.queue_size||0}</span><span>Đã đồng bộ offline: ${x.offline_synced_count||0}</span><span>Xung đột offline: ${x.offline_conflict_count||0}</span><span>Trùng lặp (replay): ${x.duplicate_replay_count||0}</span><span>Sequence gần nhất: ${x.last_sequence_received||0}</span><span>Replay sau DR: ${x.reconcile_replay_count||0}</span><span>Lần đồng bộ cuối: ${x.last_offline_sync_at?fmt(x.last_offline_sync_at):'—'}</span></div>${kioskIdentityDetails(x)}${x.last_error?`<div class="kiosk-last-error">${esc(x.last_error)}</div>`:''}<footer><small>Heartbeat ${x.last_heartbeat_at?fmt(x.last_heartbeat_at):'chưa có'}</small><b>${x.open_error_count||0} lỗi mở</b>${x.status==='PENDING'&&x.enrollment_code?`<button class="btn mini primary" type="button" data-enroll="${Number(x.id)}" data-code="${esc(x.enrollment_code)}" data-requested="${esc(x.enroll_station_code||'')}" data-device="${esc(x.device_uuid)}">${x.enrollment_window_open?'Đã duyệt · chờ kiosk nhận':'Duyệt đăng ký'} · ${esc(x.enrollment_code)}</button>`:''}${x.status==='PENDING'?`<button class="btn mini primary" type="button" data-usb-provision="${Number(x.id)}" data-device="${esc(x.device_uuid)}">Nạp tự động qua USB</button>`:''}${x.status==='ACTIVE'&&!/^WEB-/i.test(x.device_uuid||'')?`<button class="btn mini danger" type="button" data-reenroll="${Number(x.id)}" data-device="${esc(x.device_uuid)}"${x.reapproval_hint?' data-reason="REAPPROVAL_REQUIRED"':''}>${x.reapproval_hint?'Đặt Chờ duyệt lại':'Thu hồi &amp; đăng ký lại'}</button><button class="btn mini" type="button" data-lock-kiosk="${Number(x.id)}" data-device="${esc(x.device_uuid)}">Khóa</button>`:''}<button class="btn mini" type="button" data-rename-kiosk="${Number(x.id)}">Đổi tên</button>${/^WEB-/i.test(x.device_uuid||'')?`<button class="btn mini" type="button" data-issue-token="${Number(x.id)}" data-station="${x.station_id||''}" data-device="${esc(x.device_uuid)}">Cấp token</button>`:''}</footer></article>`).join('')}</div>`:'<div class="empty">Không có kiosk phù hợp.</div>';
    document.querySelectorAll('.kiosk-card').forEach(el=>el.onclick=()=>show(el.dataset.device));
    document.querySelectorAll('.kiosk-identity-details').forEach(el=>el.onclick=e=>e.stopPropagation());
    // stopPropagation: the whole card is a click target for the timeline.
    document.querySelectorAll('[data-issue-token]').forEach(b=>b.onclick=e=>{e.stopPropagation();issueKioskToken(b.dataset)});
    document.querySelectorAll('[data-reenroll]').forEach(b=>b.onclick=e=>{e.stopPropagation();reenrollKiosk(b.dataset)});
    document.querySelectorAll('[data-lock-kiosk]').forEach(b=>b.onclick=e=>{e.stopPropagation();lockKiosk(b.dataset)});
    document.querySelectorAll('[data-enroll]').forEach(b=>b.onclick=e=>{e.stopPropagation();approveKioskEnrollment(b.dataset)});
    document.querySelectorAll('[data-rename-kiosk]').forEach(b=>b.onclick=e=>{e.stopPropagation();renameKiosk(b.dataset.renameKiosk)});
    document.querySelectorAll('[data-usb-provision]').forEach(b=>b.onclick=e=>{e.stopPropagation();usbProvisionKiosk(b.dataset.usbProvision,b.dataset.device)});
  };

  const renameKiosk=identityId=>{
    const kiosk=(data.kiosks||[]).find(x=>Number(x.id)===Number(identityId));
    if(!kiosk)return;
    const number=kioskDisplayNumber(kiosk),numberNote=number?'Mã máy: <b>'+esc(number)+'</b>':/^WEB-/i.test(kiosk.device_uuid||'')?'Kiosk trình duyệt không dùng mã máy.':'Mã máy: Chưa cấp';
    const modal=MFUI.openModal({id:'kioskName',title:'Đổi tên kiosk',size:'MD',
      content:`<p class="modal-note">Đặt tên dễ nhận biết, ví dụ Máy 1 hoặc Máy cắt 2. Tên được lưu trên MESFlow. ESP có firmware hỗ trợ tên máy sẽ tự đồng bộ khi kết nối.</p>
        <p class="modal-note">${numberNote}</p>${kioskIdentityDetails(kiosk)}
        <label class="ui-field" for="knName"><span>Tên kiosk</span><input id="knName" type="text" value="${esc(kiosk.device_name||'')}" maxlength="63" required autocomplete="off" aria-describedby="knHelp knError"></label>
        <p class="modal-note" id="knHelp">Dùng tên ngắn, dễ nhận biết để đọc trên màn hình kiosk.</p>
        <p class="modal-inline-error hidden" id="knError" role="alert"></p>`,
      footer:'<button class="btn" id="knCancel" type="button">Hủy</button><button class="btn primary" id="knSave" type="button">Lưu tên</button>'});
    const field=modal.root.querySelector('#knName'),error=modal.root.querySelector('#knError'),save=modal.root.querySelector('#knSave');
    modal.root.querySelector('#knCancel').onclick=()=>modal.close();
    const submit=async()=>{
      if(save.disabled)return;
      const name=field.value.trim();
      error.classList.add('hidden');
      if(!name||new TextEncoder().encode(name).length>63||/[\u0000-\u001f\u007f]/u.test(name)){
        error.textContent=!name?'Nhập tên kiosk.':'Tên quá dài hoặc chứa ký tự không hợp lệ. Hãy dùng tên ngắn hơn.';error.classList.remove('hidden');field.focus();return;
      }
      save.disabled=true;
      try{
        const result=await api(`/api/kiosk-management/${Number(kiosk.id)}/name`,{method:'PATCH',body:JSON.stringify({device_name:name})});
        modal.close();toast(result.changed?'Đã đổi tên kiosk':'Tên kiosk không thay đổi');
        await load();if(selectedDevice===kiosk.device_uuid)await show(selectedDevice);
      }catch(err){error.textContent=err.message;error.classList.remove('hidden');save.disabled=false;}
    };
    save.onclick=submit;
    field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();submit();}};
    requestAnimationFrame(()=>{if(field.isConnected){field.focus();field.select();}});
  };

  const usbProvisionKiosk=async(identityId,deviceUuid)=>{
    if(!window.isSecureContext||!navigator.serial)return alert('Cần Chrome/Edge trên HTTPS có hỗ trợ USB Serial.');
    let port,reader,writer,readTask,maintenanceEntered=false,lines=[],waiters=[],buffer='';
    const settle=()=>{for(const w of waiters){const i=lines.findIndex(w.test);if(i>=0){const line=lines.splice(i,1)[0];w.done=true;clearTimeout(w.timer);w.resolve(line)}}waiters=waiters.filter(w=>!w.done)};
    try{
      // requestPort must run from this user gesture: browser permission is the
      // physical-presence check. No secret or device token is read by JS.
      port=await navigator.serial.requestPort();await port.open({baudRate:115200});
      reader=port.readable.getReader();writer=port.writable.getWriter();
      readTask=(async()=>{const decoder=new TextDecoder();try{while(true){const {value,done}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let n;while((n=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,n).replace(/\r$/,'');buffer=buffer.slice(n+1);lines.push(line);settle()}}}catch(_){}})();
      const waitLine=(test,ms=10000)=>new Promise((resolve,reject)=>{const i=lines.findIndex(test);if(i>=0)return resolve(lines.splice(i,1)[0]);const w={test,resolve,reject,done:false};w.timer=setTimeout(()=>{w.done=true;reject(new Error('USB response timed out'))},ms);waiters.push(w)});
      const send=async text=>{await writer.write(new TextEncoder().encode(text+'\n'))};
      await send('maintenance confirm');
      await waitLine(x=>x.includes('[MAINT] USB maintenance confirm'),12000);
      maintenanceEntered=true;
      const challenge=await api(`/api/kiosk-management/${Number(identityId)}/usb-enrollment/challenge`,{method:'POST',body:JSON.stringify({})});
      if(challenge.device_uuid!==deviceUuid)throw new Error('Server challenge returned a different kiosk identity.');
      await send(`usb-provision-proof ${challenge.challenge}`);
      const line=await waitLine(x=>x.startsWith('MESFLOW_USB_PROOF:'),12000);
      const proof=JSON.parse(line.slice('MESFLOW_USB_PROOF:'.length));
      if(proof.device_uuid!==deviceUuid)throw new Error('USB device UUID does not match the selected PENDING record.');
      const result=await api(`/api/kiosk-management/${Number(identityId)}/usb-enrollment/complete`,{method:'POST',body:JSON.stringify({...proof,challenge:challenge.challenge})});
      await send(`usb-provision-commit ${result.device_id}`);
      await waitLine(x=>x===`[USB-PROVISION] DEVICE_ID_SAVED ${result.device_id}`,10000);
      await send('maintenance exit');
      let active=false;
      for(let i=0;i<20;i++){await new Promise(r=>setTimeout(r,1500));const state=await api('/api/kiosk-management/overview');const row=(state.kiosks||[]).find(x=>x.device_uuid===deviceUuid);if(row?.status==='ACTIVE'){active=true;break}}
      if(active){toast(`Đã nạp ${result.device_id}; server xác nhận ACTIVE.`);await load()}
      else {alert(`USB proof hợp lệ, cửa sổ claim đã mở cho ${result.device_id}; server vẫn chưa xác nhận ACTIVE. Kiosk cần online để tự nhận token.`);await load()}
    }catch(err){alert(`Không hoàn tất enrollment USB: ${err.message}`)}
    finally{if(maintenanceEntered)try{if(writer)await writer.write(new TextEncoder().encode('maintenance exit\n'))}catch(_){}try{if(reader)await reader.cancel()}catch(_){}try{if(writer)await writer.close()}catch(_){}try{if(reader)reader.releaseLock()}catch(_){}try{if(port)await port.close()}catch(_){}if(readTask)await Promise.race([readTask,new Promise(r=>setTimeout(r,500))])}
  };

  // Hardware kiosk enrollment (ESP): the device sent its own secret and shows
  // a 6-char code on its screen. Approving opens a 15-minute window for THIS
  // one device; it claims its token itself. No token is shown to the admin.
  const approveKioskEnrollment=async({enroll:identityId,code,requested,device})=>{
    const kiosk=(data.kiosks||[]).find(x=>Number(x.id)===Number(identityId))||{device_uuid:device},label=kioskDisplayLabel(kiosk);
    let stations=[];
    try{stations=(await api('/api/stations?limit=500')).items||[]}catch(_){stations=[]}
    const options=stations.map(x=>`<option value="${x.id}" ${String(requested||'').toUpperCase()===String(x.code||'').toUpperCase()?'selected':''}>${esc(x.code)} · ${esc(x.name||'')}</option>`).join('');
    const modal=MFUI.openModal({id:'kioskEnroll',title:`Duyệt kiosk ${label}`,size:'MD',
      content:`<p class="modal-note">Chỉ duyệt khi mã trên màn hình kiosk trùng với mã dưới đây. Kiosk sẽ tự nhận quyền trong 15 phút; quá hạn thì duyệt lại.</p>
        <p class="kiosk-enroll-code" style="font-size:2rem;font-weight:700;letter-spacing:.3em;text-align:center">${esc(code)}</p>
        ${kioskIdentityDetails(kiosk)}
        <label class="ui-field"><span>Trạm của kiosk${requested?` (kiosk đề nghị: ${esc(requested)})`:''}</span><select id="keStation">${options||'<option value="">Chưa có trạm nào</option>'}</select></label>`,
      footer:`<button class="btn" id="keCancel" type="button">Hủy</button><button class="btn primary" id="keSubmit" type="button" ${stations.length?'':'disabled'}>Mã trùng khớp · Duyệt</button>`});
    modal.root.querySelector('#keCancel').onclick=()=>modal.close();
    modal.root.querySelector('#keSubmit').onclick=async()=>{
      const stationId=Number(modal.root.querySelector('#keStation').value||0);
      if(!stationId)return alert('Chọn trạm cho kiosk này trước.');
      try{
        const d=await api(`/api/kiosk-management/${Number(identityId)}/approve-enrollment`,{method:'POST',body:JSON.stringify({station_id:stationId})});
        modal.close();toast(`Đã duyệt ${label}; hiệu lực tới ${fmt(d.approved_until)}`);load();
      }catch(err){alert(`Không duyệt được: ${err.message}`)}
    };
  };

  // Hardware (ESP) kiosk whose token must be revoked (lost/leaked): move it to
  // PENDING through the audited status route. The old token stops working at
  // once (verify_token* requires ACTIVE); the device then shows its 6-char code
  // and the admin approves it with "Duyệt đăng ký", which issues a NEW token
  // only the device can claim. There is deliberately no PENDING -> ACTIVE
  // button: set_status keeps the old token_hash, so that would revive it.
  const reenrollKiosk=async({reenroll:identityId,device,reason})=>{
    const kiosk=(data.kiosks||[]).find(x=>Number(x.id)===Number(identityId))||{device_uuid:device},label=kioskDisplayLabel(kiosk);
    const modal=MFUI.openModal({id:'kioskReenroll',title:`Thu hồi token & đăng ký lại ${label}`,size:'MD',
      content:`${reason?'<p class="modal-note warn">Máy báo <b>CẦN DUYỆT LẠI</b> (tín hiệu chưa xác thực). Chỉ tiếp tục khi màn hình của đúng máy này đang hiện CẦN DUYỆT LẠI.</p>':''}<p class="modal-note">Token hiện tại của máy này sẽ <b>mất hiệu lực ngay</b>. Máy chuyển sang <b>Chờ duyệt</b>, tự gửi yêu cầu đăng ký và hiện <b>mã 6 ký tự</b> trên màn hình. Khi mã trên máy trùng với mã ở thẻ kiosk, bấm <b>Duyệt đăng ký</b> để máy tự nhận token mới.</p>
        ${kioskIdentityDetails(kiosk)}`,
      footer:'<button class="btn" id="krCancel" type="button">Hủy</button><button class="btn danger" id="krSubmit" type="button">Thu hồi &amp; chuyển Chờ duyệt</button>'});
    modal.root.querySelector('#krCancel').onclick=()=>modal.close();
    modal.root.querySelector('#krSubmit').onclick=async()=>{
      try{
        await api(`/api/kiosk-management/${Number(identityId)}/status`,{method:'POST',body:JSON.stringify(reason?{status:'PENDING',reason}:{status:'PENDING'})});
        modal.close();toast(`Đã thu hồi token ${label}; chờ máy hiện mã để duyệt`);load();
      }catch(err){alert(`Không thu hồi được: ${err.message}`)}
    };
  };
  // Lock a hardware kiosk (lost/stolen/suspect): DISABLED rejects every token
  // check and every execution call at once. The UI offers no transition back
  // to ACTIVE (set_status keeps the old token_hash, finding B8); bringing a
  // locked kiosk back is an explicit admin/backend decision.
  const lockKiosk=async({lockKiosk:identityId,device})=>{
    const kiosk=(data.kiosks||[]).find(x=>Number(x.id)===Number(identityId))||{device_uuid:device},label=kioskDisplayLabel(kiosk);
    const modal=MFUI.openModal({id:'kioskLock',title:`Khóa ${label}`,size:'MD',
      content:`<p class="modal-note">Máy này sẽ bị <b>từ chối mọi thao tác</b> ngay lập tức cho tới khi quản trị viên xử lý lại.</p>${kioskIdentityDetails(kiosk)}`,
      footer:'<button class="btn" id="klCancel" type="button">Hủy</button><button class="btn danger" id="klSubmit" type="button">Khóa máy</button>'});
    modal.root.querySelector('#klCancel').onclick=()=>modal.close();
    modal.root.querySelector('#klSubmit').onclick=async()=>{
      try{
        await api(`/api/kiosk-management/${Number(identityId)}/status`,{method:'POST',body:JSON.stringify({status:'DISABLED'})});
        modal.close();toast(`Đã khóa ${label}`);load();
      }catch(err){alert(`Không khóa được: ${err.message}`)}
    };
  };
  // A kiosk writes to the real production record, so it authenticates as a
  // device. This is the only way to mint that credential: the API existed
  // (POST /api/kiosk-identities/<id>/approve) but nothing called it, so a
  // browser kiosk on a shop-floor screen with nobody signed in had no way to
  // get one. Issuing replaces any previous token, which is why the dialog
  // says so rather than leaving an admin to discover it by logging a terminal
  // out mid-shift.
  const issueKioskToken=async({issueToken:identityId,station,device})=>{
    const kiosk=(data.kiosks||[]).find(x=>Number(x.id)===Number(identityId))||{device_uuid:device},label=kioskDisplayLabel(kiosk);
    let stations=[];
    try{stations=(await api('/api/stations?limit=500')).items||[]}catch(_){stations=[]}
    const options=stations.map(x=>`<option value="${x.id}" ${String(station||'')===String(x.id)?'selected':''}>${esc(x.code)} · ${esc(x.name||'')}</option>`).join('');
    const modal=MFUI.openModal({id:'kioskToken',title:`Cấp token cho ${label}`,size:'MD',
      content:`<p class="modal-note">Token là chìa khóa để máy này ghi dữ liệu sản xuất. Cấp token mới sẽ <b>vô hiệu hóa token cũ</b> của chính máy này — máy đang dùng sẽ mất quyền cho tới khi nạp lại.</p>
        ${kioskIdentityDetails(kiosk)}
        <label class="ui-field"><span>Trạm của kiosk</span><select id="ktStation">${options||'<option value="">Chưa có trạm nào</option>'}</select></label>`,
      footer:`<button class="btn" id="ktCancel" type="button">Hủy</button><button class="btn primary" id="ktSubmit" type="button" ${stations.length?'':'disabled'}>Cấp token</button>`});
    modal.root.querySelector('#ktCancel').onclick=()=>modal.close();
    modal.root.querySelector('#ktSubmit').onclick=async()=>{
      const stationId=Number(modal.root.querySelector('#ktStation').value||0);
      if(!stationId)return alert('Chọn trạm cho kiosk này trước.');
      try{
        const d=await api(`/api/kiosk-identities/${Number(identityId)}/approve`,{method:'POST',body:JSON.stringify({station_id:stationId})});
        const url=`${location.origin}/kiosk?token=${encodeURIComponent(d.token)}`;
        modal.body.innerHTML=`<p class="modal-note">Token chỉ hiện <b>một lần</b>. Mở đường dẫn dưới đây trên đúng máy kiosk — màn hình sẽ lưu token rồi tự xóa nó khỏi thanh địa chỉ.</p>
          <label class="ui-field"><span>Đường dẫn nạp cho máy kiosk</span><input id="ktUrl" readonly value="${esc(url)}"></label>
          <label class="ui-field"><span>Token</span><input id="ktToken" readonly value="${esc(d.token)}"></label>`;
        modal.footer.innerHTML='<button class="btn" id="ktDone" type="button">Đóng</button><button class="btn primary" id="ktCopy" type="button">Copy đường dẫn</button>';
        modal.footer.querySelector('#ktDone').onclick=()=>{modal.close();load()};
        modal.footer.querySelector('#ktCopy').onclick=async()=>{
          const field=modal.body.querySelector('#ktUrl');field.select();
          try{await navigator.clipboard.writeText(url);toast('Đã copy đường dẫn nạp kiosk')}catch(_){toast('Bấm Ctrl+C để copy đường dẫn đang chọn')}
        };
      }catch(err){alert(`Không cấp được token: ${err.message}`)}
    };
  };
  const eventHtml=x=>{
    const severe=x.severity==='ERROR'||x.severity==='CRITICAL';
    const resolve= x.status!=='RESOLVED'&&severe ? `<button class="btn mini" data-resolve="${x.id}">Đã xử lý</button>` : '';
    const badge=x.status==='RESOLVED'?'ok':severe?'danger':'muted';
    return `<article class="event-row ${String(x.severity||'info').toLowerCase()}"><time>${fmt(x.occurred_at)}</time><div><b>${esc(x.event_type)}</b><span>${esc(x.message||'')}</span><small>${esc(x.employee_no||'')} ${esc(x.employee_name||'')} · ${esc(x.operation_code||'')} ${esc(x.operation_name||'')}</small></div><div><span class="badge ${badge}">${esc(x.status)}</span>${resolve}</div></article>`;
  };
  const show=async device=>{
    selectedDevice=device;
    const kiosk=(data.kiosks||[]).find(x=>x.device_uuid===device)||{device_uuid:device};
    const box=document.getElementById('kmDetail');box.innerHTML='Đang tải action log...';
    try{const d=await api(`/api/kiosk-management/${encodeURIComponent(device)}/events?limit=300`),rows=d.items||[];
      box.innerHTML=`${window.MFKioskDetails?MFKioskDetails.panel(kiosk,data.server):''}<div class="panel-head"><div><h2>Dòng thời gian thao tác · ${esc(kioskDisplayLabel(kiosk))}</h2><p>Quét mã, bắt đầu/kết thúc phiên làm việc, heartbeat, đồng bộ offline và lỗi phát sinh tại kiosk.</p></div></div>${rows.length?`<div class="event-timeline">${rows.map(eventHtml).join('')}</div>`:'<div class="empty">Kiosk chưa có nhật ký thao tác.</div>'}`;
      box.querySelectorAll('[data-resolve]').forEach(b=>b.onclick=async()=>{const note=prompt('Ghi chú xử lý lỗi:')||'';await api(`/api/kiosk/events/${b.dataset.resolve}/resolve`,{method:'POST',body:JSON.stringify({note})});show(device);load()});
    }catch(e){box.innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}
  };
  const load=async()=>{try{data=await api('/api/kiosk-management/overview');const s=data.summary||{},gen=data.generation||{};const ra=Number(s.reapproval_count||0),rb=document.getElementById('kmReapproval');rb.innerHTML=ra?`<div class="kiosk-reapproval-banner"><b>${ra} kiosk cần duyệt lại</b><span>Máy đã kích hoạt nhưng bị từ chối kết nối vì mất token.</span><button class="btn mini primary" type="button" id="kmShowReapproval">Xem</button></div>`:'';if(ra)document.getElementById('kmShowReapproval').onclick=()=>{document.getElementById('kmState').value='reapproval';draw()};document.getElementById('kmSummary').innerHTML=[['Tổng kiosk',s.identity_count||0],['Online',s.online_count||0],['Chờ đăng ký',s.pending_count||0],['Có lỗi',s.error_count||0],['Xung đột offline',s.offline_conflict_count||0],['Đang đối chiếu DR',s.reconciling_count||0],['Cần duyệt lại',s.reapproval_count||0]].map(x=>`<article><small>${x[0]}</small><b>${x[1]}</b></article>`).join('')+`<article class="kiosk-generation-card"><small>Server generation hiện tại</small><b>${esc(gen.generation_id||'—')}</b><span>${esc(gen.cluster_id||'MESFLOW-PROD')} · ${gen.bumped_at?fmt(gen.bumped_at):'chưa từng bump'}</span></article>`;draw()}catch(e){document.getElementById('kmList').innerHTML=`<div class="empty danger">${esc(e.message)}</div>`}};
  document.getElementById('kmReload').onclick=load;document.getElementById('kmSearch').oninput=draw;document.getElementById('kmState').onchange=draw;await load();
}


function prettyJson(v){try{return JSON.stringify(typeof v==='string'?JSON.parse(v):v,null,2)}catch{return String(v||'')}}
function systemLogStatCard(label,value){return `<article class="card"><small>${esc(label)}</small><b>${esc(value)}</b></article>`}
function logOutcomeBadge(x){const c=x==='SUCCESS'?'ok':x==='SLOW'?'warn':x==='ERROR'?'danger':'bad';return `<span class="badge ${c}">${esc(x||'')}</span>`}


async function renderSessionManagement(){
  if(dashboardTimer){clearInterval(dashboardTimer);dashboardTimer=null}
  title.textContent='Quản lý phiên làm việc';subtitle.textContent='Lọc, kiểm tra chi tiết và chỉnh sửa phiên làm việc ngay trong danh sách';
  content.innerHTML=`<div class="page-shell" id="sessionManagementPage">${MFUI.filterBar({content:'<div class="session-manage-filter"><label><span>Ngày</span><input type="date" id="smDate"></label><label><span>PO</span><select id="smPo"><option value="">Tất cả PO</option></select></label><label><span>Part</span><select id="smPart"><option value="">Tất cả Part</option></select></label><label><span>Operation</span><select id="smOp"><option value="">Tất cả OP</option></select></label><label><span>Nhân viên</span><select id="smEmp"><option value="">Tất cả công nhân</option></select></label><label><span>Trạng thái</span><select id="smStatus"><option value="">OPEN và CLOSED</option><option value="OPEN">Đang chạy</option><option value="CLOSED">Đã kết thúc</option></select></label><label><span>Tình trạng xử lý</span><select id="smProcessing"><option value="">Tất cả</option><option value="ACTION">Cần xử lý</option><option value="DONE">Đã xử lý</option><option value="EXCLUDED">Đã loại khỏi báo cáo</option></select></label><label class="session-search-filter"><span>Tìm kiếm</span><input id="smSearch" placeholder="Tên, PO hoặc Operation"></label></div><input type="hidden" id="smActivity" value="recent">',clearId:'smReset',actions:'<button class="btn" id="smReload">Làm mới</button>'})}<div id="smExceptionContext"></div><div id="smInboxBanner"></div><section class="content-panel"><div class="content-panel-head"><div><h3>Phiên làm việc theo bộ lọc</h3><p id="smSessionCount" aria-live="polite">Đang tải…</p></div></div><div class="content-panel-body" id="smSessionList"></div></section></div>`+`<div class="modal-backdrop session-edit-backdrop hidden" id="smModal" role="dialog" aria-modal="true" aria-labelledby="smEditTitle"><div class="modal session-edit-card"><div class="session-edit-modal-head"><div><h2 id="smEditTitle">Chỉnh sửa phiên làm việc <span id="smEditId"></span></h2><p>Thay đổi sẽ được audit và tính lại dữ liệu Operation/PO.</p></div><button class="btn" id="smClose" type="button">Đóng</button></div><div class="session-edit-sections"><fieldset><legend>Sản lượng</legend><div class="session-edit-grid"><label>Số đạt<input type="number" min="0" id="smEditGood"></label><label>Số NG<input type="number" min="0" id="smEditDefect"></label><label>Lỗi sửa được<input type="number" min="0" id="smEditRework"></label></div></fieldset><fieldset><legend>Thời gian</legend><div class="session-edit-grid"><label>Bắt đầu<input type="datetime-local" id="smEditStart"></label><label>Kết thúc<input type="datetime-local" id="smEditEnd"></label></div></fieldset><fieldset><legend>Phân công</legend><div class="session-edit-grid"><label>Công nhân<select id="smEditEmp"></select></label><label>Trạm<select id="smEditStation"><option value="">Không gán</option></select></label></div></fieldset><details class="session-advanced"><summary>Advanced · thay đổi nghiệp vụ</summary><p>Chỉ thay đổi trạng thái khi đã xác minh phiên làm việc bị ghi nhận sai. Để chuyển Operation, dùng nút "Chuyển Operation" riêng bên dưới.</p><div class="session-edit-grid"><label>Trạng thái<select id="smEditStatus"><option value="OPEN">Đang chạy</option><option value="CLOSED">Đã kết thúc</option></select></label></div></details><label>Ghi chú<input id="smEditNote"></label><label>Lý do chỉnh sửa <b>*</b><textarea id="smEditReason" placeholder="Ví dụ: nhập nhầm sản lượng hoặc quên kết thúc phiên làm việc"></textarea></label><div class="modal-inline-error hidden" id="smEditError" role="alert"></div></div><div class="session-secondary-actions" id="smSecondaryActions"><button class="btn" id="smTransferOpBtn" type="button">Chuyển Operation</button><button class="btn" id="smExcludeBtn" type="button">Loại khỏi báo cáo</button></div><div class="panel-actions"><button class="btn" id="smCancel" type="button">Hủy</button><button class="btn primary" id="smSave" type="button">Lưu và tính lại</button></div></div></div>`+
  `<div class="modal-backdrop session-edit-backdrop hidden" id="soModal" role="dialog" aria-modal="true"><div class="modal session-edit-card"><div class="session-edit-modal-head"><div><h2>Chuyển Operation <span id="soEditId"></span></h2><p>Phiên làm việc giữ nguyên thời gian và sản lượng; chỉ đổi Operation được giao. Report/KPI sẽ tính theo Operation mới.</p></div><button class="btn" id="soClose" type="button">Đóng</button></div><div class="session-edit-sections"><label>Operation hiện tại<input id="soCurrentOp" disabled></label><label>Operation mới<select id="soNewOp"></select></label><label class="session-cross-part-confirm hidden" id="soCrossPartWrap"><input type="checkbox" id="soCrossPartConfirm"> Tôi xác nhận chuyển sang Part khác (đã kiểm tra kỹ)</label><label>Lý do <b>*</b><textarea id="soReason" placeholder="Ví dụ: Giao nhầm Operation"></textarea></label><div class="modal-inline-error hidden" id="soError" role="alert"></div></div><div class="panel-actions"><button class="btn" id="soCancel" type="button">Hủy</button><button class="btn primary" id="soSave" type="button">Xác nhận chuyển</button></div></div></div>`+
  `<div class="modal-backdrop session-edit-backdrop hidden" id="exModal" role="dialog" aria-modal="true"><div class="modal session-edit-card"><div class="session-edit-modal-head"><div><h2 id="exTitle">Loại khỏi báo cáo</h2><p id="exHelp">Phiên làm việc vẫn còn trong lịch sử/audit; chỉ không tính thời gian, sản lượng, KPI và tiến độ Operation nữa.</p></div><button class="btn" id="exClose" type="button">Đóng</button></div><div class="session-edit-sections"><label id="exReasonSelectWrap">Lý do <b>*</b><select id="exReasonSelect"><option value="">Chọn lý do</option><option value="Không thực hiện công việc">Không thực hiện công việc</option><option value="Duplicate">Duplicate</option><option value="Dữ liệu test">Dữ liệu test</option><option value="Sai dữ liệu không thể phục hồi">Sai dữ liệu không thể phục hồi</option><option value="Khác">Khác</option></select></label><label class="hidden" id="exReasonOtherWrap">Ghi rõ lý do<textarea id="exReasonOther"></textarea></label><label id="exReasonTextWrap" class="hidden">Lý do khôi phục <b>*</b><textarea id="exReasonText" placeholder="Ví dụ: Loại nhầm, đây là phiên làm việc thật"></textarea></label><div class="modal-inline-error hidden" id="exError" role="alert"></div></div><div class="panel-actions"><button class="btn" id="exCancel" type="button">Hủy</button><button class="btn primary" id="exSave" type="button">Xác nhận</button></div></div></div>`;
  let opsReport={items:[],filters:{}},sessionReport={items:[],filters:{}},expandedSessionId=null,editing=null;
  const el=id=>document.getElementById(id);
  const exceptionContext=window.MESFLOW_SESSION_EXCEPTION_CONTEXT||null;
  const employeeContext=exceptionContext?null:window.MESFLOW_EMPLOYEE_SESSION_CONTEXT||null;
  // Both contexts point at one phiên làm việc to highlight and one place to return
  // to; only the banner copy/back-fallback differs, so the rest of this
  // page (filters, expand/scroll-to-session) reads a single `returnContext`.
  const returnContext=exceptionContext||employeeContext;
  if(exceptionContext){
    const d=new Date(exceptionContext.startedAt);
    el('smDate').value=Number.isNaN(d.getTime())?siteToday():new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(d);
    el('smExceptionContext').innerHTML=`<div class="session-exception-context"><div><b>Đang xử lý ${esc(exceptionContext.exceptionLabel||'bất thường')} · phiên làm việc #${Number(exceptionContext.sessionId)}</b><span>Kiểm tra và sửa phiên làm việc nếu cần. Sau khi lưu, quay lại danh sách bất thường để xác nhận kết quả.</span></div>${AppNav.backButtonHtml('Quay lại danh sách bất thường','smBackException')}</div>`;
    el('smBackException').onclick=()=>{window.MESFLOW_SESSION_EXCEPTION_CONTEXT=null;AppNav.back(()=>openPage('session-exceptions',document.querySelector('[data-page="session-exceptions"]')))};
  }else if(employeeContext){
    const d=new Date(employeeContext.startedAt);
    el('smDate').value=Number.isNaN(d.getTime())?siteToday():new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit'}).format(d);
    el('smExceptionContext').innerHTML=`<div class="session-exception-context"><div><b>Phiên làm việc #${Number(employeeContext.sessionId)} · ${esc(employeeContext.employeeLabel||'Nhân viên')}</b><span>Xem chi tiết phiên làm việc từ hồ sơ nhân viên. Bấm quay lại để về danh sách Nhân viên.</span></div>${AppNav.backButtonHtml('Quay lại Nhân viên','smBackEmployee')}</div>`;
    el('smBackEmployee').onclick=()=>{window.MESFLOW_EMPLOYEE_SESSION_CONTEXT=null;AppNav.back(()=>openPage('employees',document.querySelector('[data-page="employees"]')))};
  }else el('smDate').value=siteToday();
  // "Session cần xử lý" banner (spec section 3): only when this page isn't
  // already showing a specific return-context banner above, so the two
  // never stack/compete for attention.
  if(!returnContext){
    // ĐÚNG MỘT NGUỒN với chỗ nút này dẫn tới. Trước bản vá, con số đọc từ
    // /api/session-exceptions -- một phép chiếu ĐỘNG tính lại bằng SQL mỗi lần
    // đọc, bộ luật riêng, từ vựng trạng thái riêng (NEW/IN_PROGRESS/...) --
    // còn Trung tâm ngoại lệ mà nút dẫn tới lại vẽ từ /api/exceptions, tức
    // bảng exception_records đã vật chất hoá (OPEN/ACKNOWLEDGED/RESOLVED/
    // AUTO_IGNORED/MANUAL_IGNORED). Hai bộ luật thì sớm muộn cũng lệch nhau,
    // và ngày 2026-09-15 trên TEST chúng lệch thật: banner báo 1 phiên làm việc cần
    // xử lý, bấm vào thì màn hình trống trơn.
    //
    // Nên bỏ hẳn nguồn thứ hai ở đây thay vì thêm một lớp đồng bộ nữa: đọc
    // CHÍNH câu mà Trung tâm ngoại lệ đọc, cùng view mặc định 'action' (chỉ
    // OPEN/ACKNOWLEDGED -- RESOLVED, MANUAL_IGNORED và AUTO_IGNORED đều nằm
    // ngoài). Cùng endpoint, cùng phạm vi, nên "đếm > 0" và "Inbox có ít nhất
    // một việc" không còn là hai câu hỏi khác nhau nữa. Endpoint đó cũng tự
    // chạy reconcile() trước khi trả lời, nên con số không bao giờ là dư âm
    // của một lần dò cũ.
    api('/api/exceptions?view=action&page_size=200').then(d=>{
      // Vẫn đếm SESSION chứ không đếm dòng: một Session dính hai luật khác
      // nhau (ví dụ vừa tự đóng hết ca vừa có sản lượng 0) sinh hai bản ghi
      // ngoại lệ hợp lệ, và banner nói "N session" chứ không nói "N ngoại lệ".
      // Đây là lỗi đã sửa ngày 2026-09-02, giữ nguyên tinh thần đó.
      // Đếm trên CHÍNH những dòng Inbox sẽ vẽ, nên count>0 kéo theo Inbox có
      // dòng -- bất biến mà bản vá này tồn tại để giữ.
      const count=new Set((d.items||[]).map(x=>x.session_id).filter(Boolean)).size;
      if(!count){el('smInboxBanner').innerHTML='';return}
      el('smInboxBanner').innerHTML=`<div class="session-inbox-banner"><div><b>Phiên làm việc bất thường cần xử lý</b><span>${count} trường hợp đang chờ kiểm tra hoặc bổ sung số liệu.</span></div><button class="btn primary" id="smGoInbox" type="button">Xem ngay</button></div>`;
      el('smGoInbox').onclick=()=>openPage('session-exceptions',document.querySelector('[data-page="session-exceptions"]'));
    }).catch(()=>{el('smInboxBanner').innerHTML=''});
  }
  const localInput=v=>{if(!v)return '';const d=new Date(v);if(Number.isNaN(d.getTime()))return '';return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(d).replace(' ','T').slice(0,16)};
  const toIso=v=>v?new Date(v+':00+07:00').toISOString():null;
  const hm=v=>new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(v));
  const displayDuration=x=>{const seconds=Number(x.work_duration_seconds??x.duration_seconds??0),minutes=Math.floor(seconds/60);return `${Math.floor(minutes/60)}h ${String(minutes%60).padStart(2,'0')}m`};
  const setOptions=(select,placeholder,rows,label,value)=>{select.innerHTML=`<option value="">${placeholder}</option>`+rows.map(x=>`<option value="${x.id}">${label(x)}</option>`).join('');select.value=rows.some(x=>String(x.id)===String(value))?String(value):'';return select.value};
  const fillFilters=(requested={})=>{const f=opsReport.filters||{},po=el('smPo'),part=el('smPart'),op=el('smOp'),emp=el('smEmp');const normalized={};normalized.po=setOptions(po,'Tất cả PO',f.production_orders||[],x=>`${esc(x.code)} · ${esc(x.product||'')}`,requested.po??po.value);normalized.part=setOptions(part,'Tất cả Part',f.parts||[],x=>`${esc(x.code)} · ${esc(x.name||'')}`,requested.part??part.value);normalized.operation=setOptions(op,'Tất cả OP',f.operations||[],x=>`${esc(x.code)} · ${esc(x.name)}`,requested.operation??op.value);normalized.employee=setOptions(emp,'Tất cả công nhân',f.employees||[],x=>`${esc(x.employee_no)} · ${esc(x.name)}`,requested.employee??emp.value);return normalized};
  // Uses the shared kv-grid primitive from session-detail.js (same layout
  // as the Session Exception detail drawer) so the two "Session Detail"
  // surfaces never drift into separate grid implementations.
  const detailHtml=x=>{const recorded=mfOutputRecorded(x);const rows=[
    {label:'Mã phiên làm việc',value:`#${esc(x.session_id)}`},
    {label:'Nhân viên',value:`${esc(x.employee_code)} · ${esc(x.employee_name)}`},
    {label:'Production Order',value:esc(x.po_code||'—')},
    {label:'Part',value:esc(`${x.part_code||'—'}${x.part_name?' · '+x.part_name:''}`)},
    {label:'Operation',value:esc(MFUI.opIdentityText({name:x.operation_name,code:x.operation_code}))},
    {label:'Bắt đầu / Kết thúc',value:`${fmt(x.started_at)} → ${x.ended_at?fmt(x.ended_at):'Đang chạy'}`},
    {label:'Thời lượng',value:esc(displayDuration(x))},
    {label:'Sản lượng',value:MFUI.qtyLine({good:x.good_qty,defect:x.defect_qty,rework:x.rework_qty,scrap:x.scrap_qty,recorded})},
    {label:'Trạm',value:esc(x.station_code||x.station_name||'Không gán')},
    {label:'Device / kiosk',value:esc(x.device_uuid||'—')},
    {label:'Trạng thái',value:(x.status==='OPEN'?'<span class="badge warning">Đang chạy</span>':'<span class="badge success">Đã kết thúc</span>')+(x.closed_by_system?' <span class="badge">Tự động kết thúc</span>':'')+' '+unconfirmedQtyBadgeHtml(x)+' '+excludedBadgeHtml(x)},
    {label:'Ghi chú',value:esc(x.note||'Không có ghi chú'),wide:true}
  ];return `<div class="session-accordion-detail" id="smSessionDetail-${x.session_id}">${kvGrid(rows)}<div class="session-detail-actions"><button class="btn sm-edit" data-id="${x.session_id}" type="button">Sửa phiên làm việc</button></div></div>`};
  const processingMatch=x=>{
    const mode=el('smProcessing').value;if(!mode)return true;
    if(mode==='EXCLUDED')return !!x.excluded_from_reports;
    if(x.excluded_from_reports)return false;
    const needsAction=x.closed_by_system&&x.quantity_confirmed===false;
    return mode==='ACTION'?needsAction:!needsAction;
  };
  const drawSessions=()=>{const q=(el('smSearch').value||'').trim().toLowerCase(),all=sessionReport.items||[],rows=all.filter(x=>(!q||JSON.stringify(x).toLowerCase().includes(q))&&processingMatch(x));el('smSessionCount').textContent=`${rows.length} phiên làm việc`;el('smSessionList').innerHTML=rows.length?`<div class="session-accordion-list">${rows.map(x=>{const rework=Number(x.rework_qty||0);return `<article class="session-accordion-item ${x.status==='OPEN'?'open':''}"><button class="session-accordion-trigger" type="button" data-session-id="${x.session_id}" aria-label="Mở chi tiết phiên làm việc ${x.session_id}"><span class="session-row-employee"><b>${esc(x.employee_name||'—')}</b><small>${esc(x.employee_code||'—')} · #${x.session_id}</small></span><span class="session-row-operation">${MFUI.opIdentity({name:x.operation_name,code:x.operation_code,inline:true,meta:`${x.po_code||'—'} / ${x.part_code||'—'}${x.part_name?` · ${x.part_name}`:''}`})}</span><span class="session-row-time"><b>${hm(x.started_at)} → ${x.ended_at?hm(x.ended_at):'Đang chạy'}</b><small>${displayDuration(x)}</small></span><span class="session-row-output"><b>${MFUI.qtyLine({good:x.good_qty,defect:x.defect_qty,recorded:mfOutputRecorded(x)})}</b><small>${mfOutputRecorded(x)?(rework?`${MFUI.formatQuantity(rework)} sửa được`:'Không có rework'):'Chưa nhập sản lượng'}</small></span><span class="session-row-status">${MFUI.statusBadge(x.status)} ${unconfirmedQtyBadgeHtml(x)} ${excludedBadgeHtml(x)}</span></button></article>`}).join('')}</div>`:MFUI.emptyState('Không có phiên làm việc phù hợp','Thử xóa bớt bộ lọc hoặc chọn ngày khác.');document.querySelectorAll('.session-accordion-trigger').forEach(button=>button.onclick=()=>SessionDetailDrawer.open(Number(button.dataset.sessionId),{onOpenManagement:x=>{
    // Real bug found 2026-08-26: SessionDetailDrawer renders through
    // MFUI.openDrawer(), whose overlay z-index (--ui-z-drawer:1000) sits
    // above #smModal's plain .modal-backdrop (z-index:40). Opening "Mở
    // trong Quản lý Session" without closing the drawer first left the
    // edit modal rendered but functionally unreachable, stacked underneath
    // the still-open drawer overlay.
    SessionDetailDrawer.close();openEdit(Number(x.session_id))
  }}))};
  let loadSequence=0;
  const filterState=()=>({po:el('smPo').value,part:el('smPart').value,operation:el('smOp').value,employee:el('smEmp').value});
  const loadFilterOptions=async(requested,sequence)=>{const qs=new URLSearchParams({po_id:requested.po||'',part_id:requested.part||'',activity:'recent',limit:'1'});opsReport=await api('/api/session-management/operations?'+qs);if(sequence!==loadSequence)return null;let normalized=fillFilters(requested);if(normalized.po!==requested.po||normalized.part!==requested.part){const normalizedQs=new URLSearchParams({po_id:normalized.po,part_id:normalized.part,activity:'recent',limit:'1'});opsReport=await api('/api/session-management/operations?'+normalizedQs);if(sequence!==loadSequence)return null;normalized=fillFilters(normalized)}return normalized};
  const loadSessions=async(preserveScroll=true,requestedState=null)=>{const sequence=++loadSequence,scrollX=window.scrollX,scrollY=window.scrollY;el('smSessionList').innerHTML=MFUI.loadingState('Đang tải phiên làm việc…');try{const requested=requestedState||filterState(),normalized=await loadFilterOptions(requested,sequence);if(!normalized||sequence!==loadSequence)return;syncSessionUrl();const filterParams={po_id:normalized.po,part_id:normalized.part,operation_id:normalized.operation,employee_id:normalized.employee},day=el('smDate').value,sessionQs=new URLSearchParams({...filterParams,status:el('smStatus').value,from:day,to:day,limit:'500'});sessionReport=await api('/api/session-management?'+sessionQs);if(sequence!==loadSequence)return;drawSessions();if(returnContext){requestAnimationFrame(()=>document.querySelector(`[data-session-id="${Number(returnContext.sessionId)}"]`)?.scrollIntoView({behavior:'smooth',block:'center'}))}else if(preserveScroll)requestAnimationFrame(()=>window.scrollTo(scrollX,scrollY))}catch(e){if(sequence!==loadSequence)return;el('smSessionList').innerHTML=MFUI.errorState(e.message||'Không tải được phiên làm việc.','smRetry');el('smRetry').onclick=()=>loadSessions(false)}};
  const openEdit=id=>{editing=(sessionReport.items||[]).find(x=>Number(x.session_id)===id);if(!editing)return;const f=sessionReport.filters||{};el('smEditId').textContent='#'+id;el('smEditEmp').innerHTML=(f.employees||[]).map(x=>`<option value="${x.id}">${esc(x.employee_no)} · ${esc(x.name)}</option>`).join('');el('smEditStation').innerHTML='<option value="">Không gán</option>'+(f.stations||[]).map(x=>`<option value="${x.id}">${esc(x.code)} · ${esc(x.name)}</option>`).join('');el('smEditEmp').value=editing.employee_id;el('smEditStation').value=editing.station_id||'';el('smEditStatus').value=editing.status;el('smEditStart').value=localInput(editing.started_at);el('smEditEnd').value=localInput(editing.ended_at);el('smEditGood').value=editing.good_qty||0;el('smEditDefect').value=editing.defect_qty||0;el('smEditRework').value=editing.rework_qty||0;el('smEditNote').value=editing.note||'';el('smEditReason').value='';el('smEditEnd').disabled=editing.status==='OPEN';el('smExcludeBtn').textContent=editing.excluded_from_reports?'Khôi phục vào báo cáo':'Loại khỏi báo cáo';el('smModal').classList.remove('hidden');document.body.classList.add('modal-open');setTimeout(()=>el('smEditReason').focus(),0)};
  const openTransferOperation=()=>{
    if(!editing)return;const f=sessionReport.filters||{};
    el('soEditId').textContent='#'+editing.session_id;
    el('soCurrentOp').value=`${editing.operation_code||''} · ${editing.operation_name||''}`;
    el('soNewOp').innerHTML=(f.operations||[]).filter(x=>Number(x.id)!==Number(editing.operation_id)).map(x=>`<option value="${x.id}">${esc(x.code)} · ${esc(x.name)}</option>`).join('');
    el('soCrossPartConfirm').checked=false;el('soCrossPartWrap').classList.add('hidden');el('soReason').value='';el('soError').classList.add('hidden');
    close();el('soModal').classList.remove('hidden');document.body.classList.add('modal-open');setTimeout(()=>el('soReason').focus(),0);
  };
  const closeTransferOperation=()=>{el('soModal').classList.add('hidden');document.body.classList.remove('modal-open')};
  el('smTransferOpBtn').onclick=openTransferOperation;
  el('soClose').onclick=el('soCancel').onclick=closeTransferOperation;
  el('soModal').onclick=e=>{if(e.target===el('soModal'))closeTransferOperation()};
  el('soSave').onclick=async()=>{
    const reason=el('soReason').value.trim(),error=el('soError'),button=el('soSave');error.classList.add('hidden');
    if(!reason){error.textContent='Nhập lý do chuyển Operation (ví dụ: Giao nhầm Operation).';error.classList.remove('hidden');el('soReason').focus();return}
    button.disabled=true;button.textContent='Đang chuyển…';
    try{
      await api(`/api/supervisor/sessions/${editing.session_id}/transfer-operation`,{method:'POST',body:JSON.stringify({operation_id:el('soNewOp').value,reason,confirm_cross_part:el('soCrossPartConfirm').checked})});
      toast('Đã chuyển Operation. Tiến độ/KPI đã được tính lại.');closeTransferOperation();await loadSessions(true)
    }catch(e){
      // Cross-Part transfers are blocked by default until explicitly confirmed
      // (spec section 6) -- surface that as an inline checkbox instead of a
      // dead-end error, matching "cảnh báo rõ" rather than just refusing.
      if(/Part khác/.test(e.message||'')){el('soCrossPartWrap').classList.remove('hidden');error.textContent=e.message;error.classList.remove('hidden')}
      else{error.textContent=e.message||'Không chuyển được Operation. Thử lại.';error.classList.remove('hidden')}
    }finally{button.disabled=false;button.textContent='Xác nhận chuyển'}
  };
  const openExcludeRestore=()=>{
    if(!editing)return;
    const excluded=!!editing.excluded_from_reports;
    el('exTitle').textContent=excluded?'Khôi phục vào báo cáo':'Loại khỏi báo cáo';
    el('exHelp').textContent=excluded?'Phiên làm việc sẽ được tính lại vào thời gian, sản lượng, KPI và tiến độ Operation.':'Phiên làm việc vẫn còn trong lịch sử/audit; chỉ không tính thời gian, sản lượng, KPI và tiến độ Operation nữa.';
    el('exReasonSelectWrap').classList.toggle('hidden',excluded);
    el('exReasonOtherWrap').classList.add('hidden');
    el('exReasonTextWrap').classList.toggle('hidden',!excluded);
    el('exReasonSelect').value='';el('exReasonOther').value='';el('exReasonText').value='';el('exError').classList.add('hidden');
    close();el('exModal').classList.remove('hidden');document.body.classList.add('modal-open');
  };
  const closeExcludeRestore=()=>{el('exModal').classList.add('hidden');document.body.classList.remove('modal-open')};
  el('smExcludeBtn').onclick=openExcludeRestore;
  el('exClose').onclick=el('exCancel').onclick=closeExcludeRestore;
  el('exModal').onclick=e=>{if(e.target===el('exModal'))closeExcludeRestore()};
  el('exReasonSelect').onchange=()=>el('exReasonOtherWrap').classList.toggle('hidden',el('exReasonSelect').value!=='Khác');
  el('exSave').onclick=async()=>{
    const excluded=!!editing.excluded_from_reports,error=el('exError'),button=el('exSave');error.classList.add('hidden');
    const reason=excluded?el('exReasonText').value.trim():(el('exReasonSelect').value==='Khác'?el('exReasonOther').value.trim():el('exReasonSelect').value);
    if(!reason){error.textContent='Phải chọn hoặc nhập lý do.';error.classList.remove('hidden');return}
    button.disabled=true;button.textContent='Đang lưu…';
    try{
      await api(`/api/supervisor/sessions/${editing.session_id}/${excluded?'restore':'exclude'}`,{method:'POST',body:JSON.stringify({reason})});
      toast(excluded?'Đã đưa phiên làm việc trở lại báo cáo':'Đã loại phiên làm việc khỏi báo cáo');closeExcludeRestore();await loadSessions(true)
    }catch(e){error.textContent=e.message||'Không lưu được. Thử lại.';error.classList.remove('hidden')}
    finally{button.disabled=false;button.textContent='Xác nhận'}
  };
  const close=()=>{el('smModal').classList.add('hidden');document.body.classList.remove('modal-open');editing=null};el('smClose').onclick=el('smCancel').onclick=close;el('smModal').onclick=e=>{if(e.target===el('smModal'))close()};document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!el('smModal').classList.contains('hidden'))close()},{once:false});el('smEditStatus').onchange=e=>{el('smEditEnd').disabled=e.target.value==='OPEN';if(e.target.value==='OPEN')el('smEditEnd').value=''};
  el('smSave').onclick=async()=>{const reason=el('smEditReason').value.trim(),error=el('smEditError'),button=el('smSave');error.classList.add('hidden');if(!reason){error.textContent='Nhập lý do để người kiểm tra hiểu vì sao phiên làm việc được sửa.';error.classList.remove('hidden');el('smEditReason').focus();return}button.disabled=true;button.textContent='Đang lưu…';try{await api(`/api/supervisor/sessions/${editing.session_id}`,{method:'PATCH',body:JSON.stringify({employee_id:el('smEditEmp').value,station_id:el('smEditStation').value||null,status:el('smEditStatus').value,started_at:toIso(el('smEditStart').value),ended_at:toIso(el('smEditEnd').value),good_qty:el('smEditGood').value,defect_qty:el('smEditDefect').value,rework_qty:el('smEditRework').value,note:el('smEditNote').value,reason})});toast(exceptionContext?'Đã sửa phiên làm việc. Quay lại màn hình bất thường để xác nhận kết quả.':'Đã cập nhật phiên làm việc và tính lại Operation/PO');close();await loadSessions(true)}catch(e){error.textContent=e.message||'Không lưu được phiên làm việc. Thử lại.';error.classList.remove('hidden')}finally{button.disabled=false;button.textContent='Lưu và tính lại'}};
  const syncSessionUrl=()=>AppNav.setQuery({date:el('smDate').value,po:el('smPo').value,employee:el('smEmp').value,status:el('smStatus').value,part:el('smPart').value,operation:el('smOp').value,q:el('smSearch').value});
  const refreshFiltered=()=>loadSessions(false);
  el('smPo').onchange=()=>{el('smPart').value='';el('smOp').value='';refreshFiltered()};el('smPart').onchange=()=>{el('smOp').value='';refreshFiltered()};el('smOp').onchange=refreshFiltered;el('smEmp').onchange=refreshFiltered;el('smStatus').onchange=refreshFiltered;el('smDate').onchange=refreshFiltered;el('smSearch').oninput=MFUI.debounce(()=>{syncSessionUrl();drawSessions()},250);el('smProcessing').onchange=drawSessions;el('smReload').onclick=()=>loadSessions(true);el('smReset').onclick=()=>{el('smDate').value=siteToday();el('smPo').value='';el('smPart').value='';el('smOp').value='';el('smEmp').value='';el('smStatus').value='';el('smSearch').value='';loadSessions(false)};
  const query=new URLSearchParams(location.search);if(query.get('date'))el('smDate').value=query.get('date');el('smStatus').value=query.get('status')||'';el('smSearch').value=query.get('q')||'';
  await loadSessions(false,{po:query.get('po')||'',part:query.get('part')||'',operation:query.get('operation')||'',employee:query.get('employee')||''});
}


async function renderRolePermissions(){
  if(!hasPermission('users.view'))return alert('Bạn không có quyền xem phân quyền.');
  title.textContent='Vai trò & phân quyền';subtitle.textContent='Quy định người dùng được xem tab nào và được phép thao tác gì';
  const d=await api('/api/roles');
  const roles=d.roles||[],perms=d.permissions||[],grants=d.grants||{};
  const grouped={};for(const p of perms)(grouped[p.module]??=[]).push(p);
  content.innerHTML=`<section class="panel rbac-panel"><div class="panel-head"><div><h2>Ma trận quyền theo vai trò</h2><p>Admin luôn toàn quyền. Thay đổi được áp dụng cho lần gọi API kế tiếp; menu cập nhật sau khi đăng nhập lại.</p></div>${AppNav.backButtonHtml('Người dùng','rbacBack')}</div><div class="rbac-scroll"><table class="rbac-table"><thead><tr><th>Module / quyền</th>${roles.map(r=>`<th>${esc(r.name)}<small>${esc(r.code)}</small></th>`).join('')}</tr></thead><tbody>${Object.entries(grouped).map(([module,items])=>`<tr class="rbac-module"><td colspan="${roles.length+1}">${esc(module)}</td></tr>${items.map(p=>`<tr><td><b>${esc(p.name)}</b><small>${esc(p.action)} · ${esc(p.code)}</small></td>${roles.map(r=>{const fixed=r.code==='admin'||r.code==='super_admin';const checked=fixed||(grants[r.code]||[]).includes(p.code);return `<td><input type="checkbox" data-role="${esc(r.code)}" data-perm="${esc(p.code)}" ${checked?'checked':''} ${fixed?'disabled':''}></td>`}).join('')}</tr>`).join('')}`).join('')}</tbody></table></div><div class="panel-actions rbac-actions"><span id="rbacState"></span>${hasPermission('roles.manage')?'<button class="btn primary" id="rbacSave">Lưu phân quyền</button>':''}</div></section>`;
  document.getElementById('rbacBack').onclick=()=>{AppNav.setQuery({roles:null});AppNav.back(()=>renderUsers())};
  const save=document.getElementById('rbacSave');if(save)save.onclick=async()=>{save.disabled=true;const state=document.getElementById('rbacState');state.textContent='Đang lưu…';try{for(const r of roles.filter(x=>x.code!=='admin'&&x.code!=='super_admin')){const permissions=[...document.querySelectorAll(`input[data-role="${r.code}"]:checked`)].map(x=>x.dataset.perm);await api(`/api/roles/${encodeURIComponent(r.code)}/permissions`,{method:'PUT',body:JSON.stringify({permissions})})}state.textContent='Đã lưu. Người dùng đang đăng nhập nên đăng xuất/đăng nhập lại để menu cập nhật.';toast('Đã cập nhật phân quyền')}catch(e){state.textContent=e.message||'Không lưu được phân quyền'}finally{save.disabled=false}};
}
// Boot deep link ?roles=1 cần gọi được từ template.
window.renderRolePermissions=renderRolePermissions;
