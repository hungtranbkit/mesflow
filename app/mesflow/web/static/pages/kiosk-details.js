/* Kiosk device details for /kiosk-management (heartbeat details contract v1).
 *
 * Renders only what the server returned from AUTHENTICATED heartbeats
 * (details_verified_at). A value the kiosk never reported, or that failed
 * server validation, is shown as "Không rõ" -- never guessed. Every string
 * from the device (SSID, name, origin...) goes through esc(); nothing here
 * builds HTML from unescaped device data.
 *
 * Kept out of app.js so the kiosk-card work in other lanes does not conflict;
 * app.js only calls MFKioskDetails.summary()/panel().
 */
(function(){
  'use strict';
  const FRESH_SECONDS=120, STALE_SECONDS=15*60;
  const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const UNKNOWN='<span class="kd-unknown">Không rõ</span>';
  const has=v=>v!==null&&v!==undefined&&v!=='';
  const val=v=>has(v)?esc(v):UNKNOWN;
  const time=v=>{if(!v)return null;const d=new Date(v);return Number.isNaN(d.getTime())?null:d};
  const fmtTime=v=>{const d=time(v);if(!d)return null;try{return new Intl.DateTimeFormat('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(d)}catch(_){return d.toISOString()}};
  const ago=s=>s<60?`${Math.round(s)} giây trước`:s<3600?`${Math.round(s/60)} phút trước`:s<86400?`${Math.round(s/3600)} giờ trước`:`${Math.round(s/86400)} ngày trước`;
  const duration=s=>{s=Math.max(0,Math.floor(Number(s)||0));const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return d?`${d} ngày ${h} giờ`:h?`${h} giờ ${m} phút`:`${m} phút`};
  // reset_reason enum sent by ESP #64 v1, and the older numeric boot_reason
  // (esp_reset_reason_t). Unknown codes are shown as sent, escaped.
  const RESET_ENUM={'POWERON':'Cấp nguồn','EXT-PIN':'Chân reset ngoài','SW':'Phần mềm khởi động lại','PANIC':'Lỗi phần mềm (panic)','INT-WDT':'Watchdog ngắt','TASK-WDT':'Watchdog tác vụ','OTHER-WDT':'Watchdog','DEEPSLEEP':'Thức dậy từ deep sleep','BROWNOUT':'Sụt áp (brownout)','SDIO':'SDIO','UNKNOWN':'Không xác định'};
  const RESET={0:'Không xác định',1:'Cấp nguồn',2:'Chân reset ngoài',3:'Phần mềm khởi động lại',4:'Lỗi phần mềm (panic)',5:'Watchdog ngắt',6:'Watchdog tác vụ',7:'Watchdog',8:'Thức dậy từ deep sleep',9:'Sụt áp (brownout)',10:'SDIO',11:'USB',12:'JTAG',13:'eFuse',14:'Nhiễu nguồn',15:'CPU treo'};

  function serverNow(k){return time(k&&k.server_now)||new Date()}
  function ageSeconds(k,v){const d=time(v);return d?Math.max(0,(serverNow(k)-d)/1000):null}

  // Freshness of the authenticated details, from the server clock.
  function freshness(k){
    const age=ageSeconds(k,k.details_verified_at);
    if(age===null&&/^WEB-/i.test(String(k.device_uuid||''))){
      return {key:'unknown',label:'Kiosk trình duyệt',hint:'Kiosk trình duyệt không gửi thông tin phần cứng (Wi-Fi, MAC, firmware).'};
    }
    if(age===null){
      return has(k.last_unverified_heartbeat_at)
        ?{key:'unverified',label:'Chưa xác thực',hint:'Chỉ nhận heartbeat không có token hợp lệ; thông tin thiết bị không được cập nhật.'}
        :{key:'unknown',label:'Chưa có dữ liệu',hint:'Kiosk chưa gửi heartbeat xác thực nào (firmware cũ hoặc chưa kết nối).'};
    }
    if(age<=FRESH_SECONDS)return {key:'fresh',label:'Mới',hint:`Heartbeat xác thực ${ago(age)}.`};
    if(age<=STALE_SECONDS)return {key:'stale',label:'Dữ liệu cũ',hint:`Heartbeat xác thực cuối ${ago(age)}.`};
    return {key:'offline',label:'Mất kết nối',hint:`Heartbeat xác thực cuối ${ago(age)}.`};
  }

  function rssiQuality(dbm){
    if(!has(dbm)||!Number.isFinite(Number(dbm)))return null;
    const v=Number(dbm);
    if(v>=-60)return {key:'good',label:'Tốt',bars:4};
    if(v>=-70)return {key:'fair',label:'Khá',bars:3};
    if(v>=-80)return {key:'weak',label:'Yếu',bars:2};
    return {key:'poor',label:'Rất yếu',bars:1};
  }
  function rssiHtml(dbm){
    const q=rssiQuality(dbm);if(!q)return UNKNOWN;
    const bars=[1,2,3,4].map(i=>`<i class="${i<=q.bars?'on':''}"></i>`).join('');
    return `<span class="kd-rssi kd-rssi-${q.key}" role="img" aria-label="Tín hiệu ${esc(q.label)} ${esc(dbm)} dBm"><span class="kd-bars" aria-hidden="true">${bars}</span><b>${esc(dbm)} dBm</b> · ${esc(q.label)}</span>`;
  }
  function envBadge(env){
    if(env==='PROD')return '<span class="badge ok kd-env" title="Ước đoán theo tên miền">PROD</span>';
    if(env==='DEV')return '<span class="badge warn kd-env" title="Ước đoán theo tên miền">DEV</span>';
    return '<span class="badge muted kd-env" title="Không xác định được môi trường">?</span>';
  }
  function originHtml(origin,env){return has(origin)?`<code class="kd-code">${esc(origin)}</code> ${envBadge(env)}`:UNKNOWN}
  function resetReason(k){
    const e=reported(k,k.reset_reason);
    if(has(e))return RESET_ENUM[e]?`${esc(RESET_ENUM[e])} <span class="kd-note">(${esc(e)})</span>`:esc(e);
    const v=reported(k,k.boot_reason);if(!has(v))return UNKNOWN;
    const n=Number(v);return Number.isInteger(n)&&RESET[n]?`${esc(RESET[n])} <span class="kd-note">(mã ${esc(n)})</span>`:esc(v);
  }
  function macHtml(k){
    const m=reported(k,k.reported_mac),usb=k.usb_provision_mac;
    if(!has(m))return UNKNOWN;
    const warn=has(usb)&&String(usb).toUpperCase()!==m?'<div class="kd-warn" role="note">Khác MAC đã xác minh qua USB — kiểm tra lại thiết bị.</div>':'';
    return `<code class="kd-code">${esc(m)}</code>${warn}`;
  }
  function stationText(k){return [k.station_code,k.station_name].filter(has).join(' — ')}
  function nameText(k){return has(k.device_name)?k.device_name:(has(k.display_number)?`Máy ${k.display_number}`:'')}

  // Device-reported values exist only after an authenticated heartbeat.
  function reported(k,v){return has(k.details_verified_at)?v:null}

  function rows(k){
    const verified=has(k.details_verified_at);
    const fw=[reported(k,k.firmware_version),reported(k,k.firmware_build)].filter(has).join(' · build ');
    const mismatch=verified&&has(k.reported_server_origin)&&has(k.observed_server_origin)&&k.reported_server_origin!==k.observed_server_origin;
    const uptime=reported(k,k.uptime_seconds);
    return [
      ['Tên máy',val(nameText(k))],
      ['Trạm',val(stationText(k))],
      ['UUID',`<span class="kd-uuid"><small class="kd-code">${val(k.device_uuid)}</small>${has(k.device_uuid)?`<button type="button" class="btn mini kd-copy" data-kd-copy="${esc(k.device_uuid)}" aria-label="Sao chép UUID">Sao chép</button>`:''}</span>`],
      ['MAC (thiết bị báo)',macHtml(k)],
      ...(has(k.usb_provision_mac)?[['MAC đã xác minh qua USB',`<code class="kd-code">${esc(k.usb_provision_mac)}</code>`]]:[]),
      ['Wi-Fi (SSID)',has(reported(k,k.wifi_ssid))?`<span class="kd-ssid">${esc(k.wifi_ssid)}</span>`:UNKNOWN],
      ['Tín hiệu Wi-Fi',rssiHtml(reported(k,k.wifi_rssi))],
      ['IP nội bộ',has(reported(k,k.reported_local_ip))?`<code class="kd-code">${esc(k.reported_local_ip)}</code>`:UNKNOWN],
      ['Firmware',val(fw)],
      ['Máy chủ cấu hình (kiosk khai báo)',originHtml(reported(k,k.reported_server_origin),k.reported_server_env)],
      ['Máy chủ nhận heartbeat (server ghi nhận)',originHtml(reported(k,k.observed_server_origin),k.observed_server_env)+(mismatch?'<div class="kd-warn" role="note">Kiosk khai báo máy chủ khác với máy chủ đang nhận heartbeat.</div>':'')],
      ['Thời gian chạy',has(uptime)?`${esc(duration(uptime))} <span class="kd-note">(tính tới heartbeat xác thực cuối)</span>`:UNKNOWN],
      ['Số lần khởi động',val(reported(k,k.boot_count))],
      ['Lý do khởi động gần nhất',resetReason(k)],
      ['Khởi động bất thường liên tiếp',val(reported(k,k.abnormal_boot_streak))],
      ['Heartbeat xác thực cuối',has(k.details_verified_at)?`${esc(fmtTime(k.details_verified_at)||'')} <span class="kd-note">(${esc(ago(ageSeconds(k,k.details_verified_at)))})</span>`:UNKNOWN],
      ...(has(k.last_unverified_heartbeat_at)?[['Heartbeat chưa xác thực cuối',`${esc(fmtTime(k.last_unverified_heartbeat_at)||'')} <span class="kd-note">(không dùng để cập nhật)</span>`]]:[]),
    ];
  }
  function list(k){return `<dl class="kd-grid">${rows(k).map(([t,d])=>`<div class="kd-row"><dt>${esc(t)}</dt><dd>${d}</dd></div>`).join('')}</dl>`}
  function badge(k){const f=freshness(k);return `<span class="kd-fresh kd-fresh-${f.key}" title="${esc(f.hint)}">${esc(f.label)}</span>`}

  // Concise line for the card + full list behind a disclosure.
  function summary(k){
    k=k||{};
    const q=rssiQuality(reported(k,k.wifi_rssi));
    const chips=[
      has(reported(k,k.wifi_ssid))?`<span class="kd-chip kd-ssid" title="Wi-Fi">${esc(k.wifi_ssid)}</span>`:'',
      q?`<span class="kd-chip kd-rssi-${q.key}">${esc(k.wifi_rssi)} dBm · ${esc(q.label)}</span>`:'',
      has(reported(k,k.reported_local_ip))?`<span class="kd-chip">${esc(k.reported_local_ip)}</span>`:'',
    ].filter(Boolean).join('');
    return `<details class="kiosk-identity-details kd" data-kd-device="${esc(k.device_uuid||'')}"><summary>Thông tin thiết bị ${badge(k)}</summary>${chips?`<div class="kd-chips">${chips}</div>`:''}${list(k)}</details>`;
  }
  // Full section for the selected kiosk (above its action timeline).
  function panel(k,server){
    k=k||{};
    const f=freshness(k),role=server&&(server.role||server.environment);
    return `<section class="kd-panel" aria-label="Thông tin thiết bị"><div class="kd-panel-head"><h3>Thông tin thiết bị</h3>${badge(k)}</div><p class="kd-hint">${esc(f.hint)}${role?` Máy chủ này: <b>${esc(role)}</b>.`:''} Giá trị do thiết bị tự báo cáo; không dùng để cấp quyền.</p>${list(k)}</section>`;
  }

  async function copyText(text){
    try{if(navigator.clipboard&&window.isSecureContext){await navigator.clipboard.writeText(text);return true}}catch(_){}
    const area=document.createElement('textarea');area.value=text;area.setAttribute('readonly','');area.style.position='fixed';area.style.opacity='0';
    document.body.appendChild(area);area.select();let ok=false;try{ok=document.execCommand('copy')}catch(_){}area.remove();return ok;
  }
  // Capture phase: runs before the card's own click (which opens the
  // timeline) and before .kiosk-identity-details stops propagation.
  document.addEventListener('click',async e=>{
    const btn=e.target&&e.target.closest&&e.target.closest('[data-kd-copy]');
    if(!btn)return;
    e.preventDefault();e.stopPropagation();
    const ok=await copyText(btn.dataset.kdCopy||'');
    btn.textContent=ok?'Đã sao chép':'Không sao chép được';btn.classList.toggle('kd-copied',ok);
    setTimeout(()=>{btn.textContent='Sao chép';btn.classList.remove('kd-copied')},1500);
  },true);

  window.MFKioskDetails={summary,panel,freshness,rssiQuality};
})();
