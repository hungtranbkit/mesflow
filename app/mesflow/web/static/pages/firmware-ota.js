/* Firmware & OTA (ESP kiosk) — /?page=firmware-ota
 *
 * Talks ONLY to MESFlow's own /api/firmware-ota/* routes. MESFlow calls the
 * Deploy Agent server-to-server; this page never sees an Agent URL or token.
 * Every button here is also enforced server-side (ota.* permissions,
 * same-origin, kill switch, target checks); hiding a button is UX only.
 * Device data is escaped with esc() before it reaches innerHTML.
 */
(function(){
  'use strict';
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  // Same rule as the server's permission_required(): app.js hasPermission().
  const can=(code)=>typeof hasPermission==='function'&&hasPermission(code);
  const OPEN=new Set(['PENDING','DOWNLOADING','FLASHING','REBOOTING','HEALTHCHECK']);
  const STATE_LABEL={PENDING:'Chờ thiết bị',DOWNLOADING:'Đang tải',FLASHING:'Đang ghi',REBOOTING:'Khởi động lại',HEALTHCHECK:'Kiểm tra sau nạp',SUCCESS:'Thành công',FAILED:'Thất bại',RUNNING:'Đang chạy',CANCELLED:'Đã huỷ'};
  const READY_LABEL={READY:'Sẵn sàng',OFFLINE:'Mất kết nối',DEVICE_BUSY:'Đang thao tác',WAITING_SYNC:'Chờ đồng bộ',DEVICE_NOT_HEALTHY:'Chưa ổn định'};
  const badge=(s)=>{const k=String(s||'');const cls=k==='SUCCESS'||k==='READY'?'ok':k==='FAILED'||k==='OFFLINE'?'danger':OPEN.has(k)||k==='RUNNING'?'warn':'';return `<span class="badge ${cls}">${esc(STATE_LABEL[k]||READY_LABEL[k]||k||'—')}</span>`};
  const fmt=(t)=>{if(t===null||t===undefined||t==='')return '—';const d=typeof t==='number'?new Date(t*1000):new Date(t);return Number.isNaN(d.getTime())?esc(t):d.toLocaleString('vi-VN',{hour12:false})};
  const short=(sha)=>sha?`<code title="${esc(sha)}">${esc(String(sha).slice(0,12))}…</code>`:'—';
  let state={data:null,selected:new Set(),preflight:null,timer:null};

  async function load(){
    const data=await api('/api/firmware-ota/overview');
    state.data=data;
    for(const id of [...state.selected])if(!data.devices.some(d=>d.kiosk_id===id))state.selected.delete(id);
    draw();
    clearTimeout(state.timer);
    if((data.jobs||[]).some(j=>j.status==='RUNNING')&&document.body.dataset.page==='firmware-ota')state.timer=setTimeout(()=>load().catch(()=>{}),15000);
  }

  function drawDevices(d,canDeploy){
    if(!d.devices.length)return '<div class="empty"><b>Chưa có kiosk ESP nào đang hoạt động</b></div>';
    return `<div class="table-wrap"><table><thead><tr>${canDeploy?'<th></th>':''}<th>Kiosk</th><th>Phần cứng</th><th>Firmware</th><th>Trạng thái</th><th>OTA gần nhất</th></tr></thead><tbody>${d.devices.map(k=>{
      const job=k.ota_open_job||k.ota_last_job;
      const name=k.kiosk_name&&k.kiosk_name!==k.kiosk_id?k.kiosk_name:'Kiosk';
      return `<tr>${canDeploy?`<td><input type="checkbox" data-fw-target="${esc(k.kiosk_id)}" ${state.selected.has(k.kiosk_id)?'checked':''} ${!k.ota_capable?'disabled title="Thiết bị chưa hỗ trợ OTA"':k.ota_open_job?'disabled title="Thiết bị đang có job OTA"':''}></td>`:''}
        <td><b>${esc(name)}</b>${k.display_number?` <span class="badge">#${esc(k.display_number)}</span>`:''}<span class="cell-sub">${esc(k.kiosk_id)}${k.station_code?' · '+esc(k.station_code):''}</span></td>
        <td>${esc(k.hardware_model||'—')}<span class="cell-sub">${esc(k.hardware_profile||'')}</span></td>
        <td><b>${esc(k.firmware_version||'—')}</b><span class="cell-sub">${esc(k.firmware_build||'')}</span></td>
        <td>${badge(k.reason)}${k.ota_capable?'':' <span class="badge">Không OTA</span>'}</td>
        <td>${job?`${badge(job.status)} <span class="cell-sub">${esc(job.version||'')} · ${fmt(job.updated_at)}${job.error?' · '+esc(job.error):''}</span>`:'<span class="muted">Chưa có</span>'}</td></tr>`}).join('')}</tbody></table></div>`;
  }

  function drawJobs(d,canControl){
    if(d.agent_error)return `<div class="empty"><b>Không đọc được Deploy Agent</b><span>${esc(d.agent_error)}</span></div>`;
    if(!d.jobs.length)return '<div class="empty"><b>Chưa có job OTA</b></div>';
    return d.jobs.map(j=>`<details class="panel" style="margin-bottom:10px" ${j.status==='RUNNING'?'open':''}><summary><b>${esc(j.version||'?')}</b> → ${j.devices.length} thiết bị · ${badge(j.status)} <span class="muted">${fmt(j.created_at)} · job ${esc(String(j.id||'').slice(0,8))}</span></summary>
      <div class="table-wrap" style="margin-top:10px"><table><thead><tr><th>Kiosk</th><th>Trạng thái</th><th>Lỗi</th><th>Cập nhật</th></tr></thead><tbody>${j.devices.map(x=>`<tr><td>${esc(x.kiosk_id)}</td><td>${badge(x.status)}</td><td>${esc(x.error||'')}</td><td>${fmt(x.updated_at)}</td></tr>`).join('')}</tbody></table></div>
      <p class="muted">SHA256 app: ${short(j.sha256)} · ${esc(j.filename||'')}</p>
      ${canControl&&j.status==='RUNNING'?`<button class="btn" data-fw-cancel="${esc(j.id)}">Huỷ job (không ngắt thiết bị đang ghi)</button>`:''}</details>`).join('');
  }

  function drawFirmware(d){
    if(!d.firmware.length)return '<div class="empty"><b>Chưa có firmware trên Deploy Agent</b></div>';
    return `<div class="table-wrap"><table><thead><tr><th>Version</th><th>Phần cứng</th><th>Tệp</th><th>Kích thước</th><th>SHA256</th><th>Tải lên</th></tr></thead><tbody>${d.firmware.map(f=>`<tr><td><b>${esc(f.version)}</b></td><td>${esc(f.hardware_model)}</td><td>${esc(f.filename)}</td><td>${Number(f.size||0).toLocaleString('vi-VN')} B</td><td>${short(f.sha256)}</td><td>${fmt(f.created_at)}</td></tr>`).join('')}</tbody></table></div>`;
  }

  function drawDeploy(d){
    const pf=state.preflight;
    const ids=[...state.selected];
    return `<div class="panel" id="fwDeployPanel"><div class="panel-head"><h2>Duyệt nạp firmware qua OTA</h2>${d.config.deploy_enabled?'<span class="badge ok">OTA đang bật</span>':'<span class="badge warn">OTA đang tắt trên máy chủ</span>'}</div>
      <p class="muted">Chọn tối đa ${esc(d.config.max_targets)} kiosk ở bảng trên, chọn gói <code>.legacy-ota.zip</code>, bấm <b>Kiểm tra</b>. MESFlow tự xác minh SHA256, kích thước và định danh firmware trước khi gửi sang Deploy Agent.</p>
      <div class="form-grid"><label style="display:grid;gap:6px;font-size:12px;font-weight:700">Gói firmware<input type="file" id="fwFile" accept=".zip"></label><label style="display:grid;gap:6px;font-size:12px;font-weight:700">Thiết bị đã chọn<input readonly value="${esc(ids.join(', ')||'— chưa chọn —')}"></label></div>
      <div class="panel-actions" style="margin-top:12px"><button class="btn" id="fwPreflight" ${ids.length?'':'disabled'}>Kiểm tra</button></div>
      <div id="fwPreflightOut">${pf?drawPreflight(pf,d):''}</div></div>`;
  }

  function drawPreflight(pf,d){
    if(!pf.ok)return `<p class="danger"><b>${esc(pf.error)}</b> ${esc(pf.message||'')}</p>${(pf.refused||[]).map(r=>`<div class="danger">${esc(r.kiosk_id)}: ${esc(r.reason)}</div>`).join('')}`;
    const p=pf.package;
    return `<div class="detail-grid" style="margin-top:12px"><div><small class="muted">Version</small><b> ${esc(p.version)}</b></div><div><small class="muted">Build</small> ${esc(p.build_id||'—')}</div><div><small class="muted">Phần cứng</small> ${esc(p.hardware_model)}</div><div><small class="muted">SHA256 app</small> ${short(p.app_sha256)}</div><div><small class="muted">SHA256 gói</small> ${short(p.package_sha256)}</div></div>
      <p>Thiết bị: ${pf.targets.map(t=>`<b>${esc(t.kiosk_name||t.kiosk_id)}</b> (${esc(t.firmware_version)} → ${esc(p.version)}, ${esc(READY_LABEL[t.reason]||t.reason)})`).join(', ')}</p>
      ${d.config.deploy_enabled?`<div class="form-grid"><label style="display:grid;gap:6px;font-size:12px;font-weight:700">Gõ lại version để xác nhận<input id="fwConfirmVersion" autocomplete="off"></label><label style="display:grid;gap:6px;font-size:12px;font-weight:700">Gõ lại số thiết bị<input id="fwConfirmCount" inputmode="numeric" autocomplete="off"></label></div>
      <div class="panel-actions" style="margin-top:12px"><button class="btn primary" id="fwDeploy">Duyệt và tạo job OTA</button></div>`:'<p class="muted">OTA đang tắt trên máy chủ này nên chỉ kiểm tra được, không tạo job.</p>'}`;
  }

  function draw(){
    const d=state.data;
    const canDeploy=can('ota.deploy'),canControl=can('ota.control');
    const running=(d.jobs||[]).filter(j=>j.status==='RUNNING').length;
    content.innerHTML=`<div class="page-shell">
      ${d.config.agent_configured?'':'<div class="panel danger" style="margin-bottom:14px">Chưa cấu hình kết nối Deploy Agent trên máy chủ MESFlow (MESFLOW_DEPLOY_AGENT_OTA_URL / MESFLOW_DEPLOY_AGENT_TOKEN).</div>'}
      <div class="cards"><div class="card metric"><small>Kiosk ESP</small><strong>${d.devices.length}</strong></div><div class="card metric"><small>Đang trực tuyến</small><strong>${d.devices.filter(x=>x.online).length}</strong></div><div class="card metric"><small>Job đang chạy</small><strong>${running}</strong></div><div class="card metric"><small>Firmware trên Agent</small><strong>${d.firmware.length}</strong></div></div>
      <div class="panel" style="margin-top:16px"><div class="panel-head"><h2>Thiết bị</h2><button class="btn" id="fwRefresh">Làm mới</button></div>${drawDevices(d,canDeploy)}</div>
      ${canDeploy?`<div style="margin-top:16px">${drawDeploy(d)}</div>`:''}
      <div class="panel" style="margin-top:16px"><div class="panel-head"><h2>Job OTA</h2></div>${drawJobs(d,canControl)}</div>
      <div class="panel" style="margin-top:16px"><div class="panel-head"><h2>Firmware</h2></div>${drawFirmware(d)}</div></div>`;
    bind();
  }

  async function postForm(extra){
    const file=document.getElementById('fwFile')?.files?.[0];
    if(!file)throw new Error('Chưa chọn gói firmware');
    const fd=new FormData();fd.append('firmware',file);fd.append('kiosk_ids',JSON.stringify([...state.selected]));
    for(const [k,v] of Object.entries(extra))fd.append(k,v);
    // MFNet directly (not api()): api() would label a FormData body as JSON.
    // A POST that creates a job is never retried (not idempotent).
    try{return await MFNet.json('/api/firmware-ota/deployments',{method:'POST',body:fd,group:'firmware-ota',headers:{'X-Action-Name':'firmware_ota_deploy'}})}
    catch(e){return e.body&&typeof e.body==='object'?e.body:{ok:false,error:e.message}}
  }

  function bind(){
    document.getElementById('fwRefresh')?.addEventListener('click',()=>load().catch(e=>toast(e.message)));
    content.querySelectorAll('[data-fw-target]').forEach(cb=>cb.addEventListener('change',()=>{
      const id=cb.dataset.fwTarget;cb.checked?state.selected.add(id):state.selected.delete(id);
      if(state.selected.size>state.data.config.max_targets){state.selected.delete(id);cb.checked=false;toast(`Tối đa ${state.data.config.max_targets} thiết bị mỗi lần`)}
      state.preflight=null;draw()}));
    document.getElementById('fwPreflight')?.addEventListener('click',async()=>{
      try{state.preflight=await postForm({dry_run:'1'})}catch(e){state.preflight={ok:false,error:e.message}}
      document.getElementById('fwPreflightOut').innerHTML=drawPreflight(state.preflight,state.data);bindDeploy()});
    bindDeploy();
    content.querySelectorAll('[data-fw-cancel]').forEach(b=>b.addEventListener('click',async()=>{
      const reason=prompt('Lý do huỷ job OTA (ghi vào nhật ký):');if(reason===null)return;
      try{await api(`/api/firmware-ota/jobs/${encodeURIComponent(b.dataset.fwCancel)}/cancel`,{method:'POST',body:JSON.stringify({reason})});toast('Đã huỷ job');await load()}catch(e){toast(e.message)}}));
  }

  function bindDeploy(){
    document.getElementById('fwDeploy')?.addEventListener('click',async(ev)=>{
      ev.target.disabled=true;
      try{
        const r=await postForm({confirm_version:document.getElementById('fwConfirmVersion').value.trim(),confirm_target_count:document.getElementById('fwConfirmCount').value.trim()});
        if(!r.ok){state.preflight={...state.preflight,ok:false,error:r.error,message:r.message,refused:r.refused};document.getElementById('fwPreflightOut').innerHTML=drawPreflight(state.preflight,state.data);return}
        toast(`Đã tạo job OTA ${String(r.job?.id||'').slice(0,8)}`);state.preflight=null;state.selected.clear();await load();
      }catch(e){toast(e.message)}finally{ev.target.disabled=false}});
  }

  async function render(){
    title.textContent='Firmware & OTA';
    subtitle.textContent='Kiosk ESP, firmware trên Deploy Agent và trạng thái OTA từng thiết bị';
    content.innerHTML='<div class="page-shell"><div class="empty">Đang tải…</div></div>';
    try{await load()}catch(e){content.innerHTML=`<div class="page-shell"><div class="empty"><b>Không tải được</b><span>${esc(e.message)}</span></div></div>`}
  }
  registerPage('firmware-ota',render);
})();
