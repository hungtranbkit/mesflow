// MESFlow Local Standby kiosk page (served from loopback by the standby node).
// Every floor event gets a UUID BEFORE it is sent and stays in the localStorage
// outbox until the service answers committed:true. A timeout is never treated
// as "not recorded": the same event (same UUID, same body) is resent.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const OUTBOX = 'mesflow.standby.outbox.v1', RESULTS = 'mesflow.standby.results.v1';
  const st = { station: localStorage.getItem('mesflow.standby.station') || '', mode: 'UNKNOWN', employeeQr: '', finishKey: '', scanning: false };

  const api = async (path, body) => {
    const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Standby-Client': 'kiosk' }, body: JSON.stringify(body) };
    const r = await fetch(path, { cache: 'no-store', ...opt });
    let j = {}; try { j = await r.json(); } catch (_) { /* keep {} */ }
    if (!r.ok) { const e = new Error(j.code || ('HTTP ' + r.status)); e.code = j.code; e.http = r.status; e.detail = j.detail; throw e; }
    return j;
  };
  const toast = (msg) => { $('toast').textContent = msg; clearTimeout(toast.t); toast.t = setTimeout(() => { $('toast').textContent = ''; }, 6000); };
  const load = (k) => { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (_) { return []; } };
  const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : ([1e7] + -1e3 + -4e3 + -8e3 + -1e11).replace(/[018]/g, c => (c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16)));
  const text = (el, value) => { el.textContent = value; return el; };
  const li = (...parts) => { const n = document.createElement('li'); parts.forEach(p => n.append(p)); return n; };
  const span = (cls, value) => { const s = document.createElement('span'); s.className = cls; s.textContent = value; return s; };

  const REASONS = {
    QC_HOLD: 'Đang giữ QC — không được bắt đầu', EMPLOYEE_UNKNOWN: 'Không tìm thấy nhân viên', EMPLOYEE_REVOKED: 'Nhân viên đã bị khóa',
    OP_UNKNOWN: 'Không tìm thấy công đoạn', ALREADY_OPEN: 'Người này đang có phiên mở', SNAPSHOT_EXPIRED: 'Dữ liệu quá cũ — không bắt đầu được (dùng phiếu giấy)',
    SNAPSHOT_STALE: 'Dữ liệu cũ — ghi tạm, chờ duyệt', OWNERSHIP_UNVERIFIED: 'Chưa xác minh quyền ghi trạm — ghi tạm', GRANT_EXPIRED: 'Quyền ghi trạm đã hết hạn — ghi tạm, chờ duyệt', MAIN_SESSION_STATE_UNKNOWN: 'Phiên trên Main chưa rõ — ghi tạm',
    ACTIVATION_PROVISIONAL: 'Kích hoạt khi Main còn trả lời — ghi tạm', START_PROVISIONAL: 'Phiên bắt đầu ở trạng thái tạm', SESSION_UNKNOWN_OR_CLOSED: 'Phiên không tồn tại hoặc đã kết thúc',
    QTY_INVALID: 'Số lượng không hợp lệ', UNKNOWN_PRIOR_OUTCOME: 'Có thể trùng thao tác trước khi khẩn cấp — Main sẽ kiểm tra',
    DRAINING_NO_NEW_START: 'Trạm đang dừng nhận việc mới — chỉ kết thúc phiên', STANDBY_NOT_ACTIVE: 'Trạm không nhận giao dịch (đã đóng băng / chờ bàn giao)', AMBIGUOUS_EMPLOYEE_QR: 'Thẻ trùng nhiều người', AMBIGUOUS_OPERATION_QR: 'Tem trùng nhiều công đoạn',
  };
  const reasonText = (rs) => (rs || []).map(r => REASONS[r] || (r.startsWith('OP_NOT_STARTABLE') ? 'Công đoạn chưa sẵn sàng (' + r.split(':')[1] + ')' : r)).join('; ');
  // Never "success": a local commit is temporary until a second person applies it on Main.
  const STATUS = { CONFIRMED_LOCAL: 'Đã lưu trên máy (tạm)', PROVISIONAL: 'Đã lưu trên máy (tạm, cần xem xét)', REJECTED: 'Từ chối', PENDING: 'Đang gửi…' };

  // ---------------------------------------------------------------- outbox
  const enqueue = (body) => { const box = load(OUTBOX); box.push(body); save(OUTBOX, box); flush(); };
  let flushing = false;
  async function flush() {
    if (flushing) return; flushing = true;
    try {
      let box = load(OUTBOX);
      while (box.length) {
        const body = box[0];
        let r;
        try { r = await api('/standby/v1/events', body); } catch (e) {
          if (e.http && e.http < 500 && e.code !== 'JOURNAL_READ_ONLY') {     // definitive answer, not a lost ACK
            record({ event_id: body.event_id, status: 'REJECTED', reasons: [e.code] }, body);
            box.shift(); save(OUTBOX, box); continue;
          }
          toast(e.code === 'JOURNAL_READ_ONLY' ? 'Máy standby đang khóa ghi (' + (e.detail || '') + ') — dùng phiếu giấy' : 'Chưa nhận được xác nhận — sẽ gửi lại cùng mã giao dịch');
          break;                                                             // keep it; resend identical later
        }
        if (r.committed) { record(r, body); box.shift(); save(OUTBOX, box); }
        else break;
      }
    } finally { flushing = false; renderOutbox(); }
  }
  function record(r, body) {
    const res = load(RESULTS); res.unshift({ at: new Date().toISOString(), type: body.event_type, status: r.status, reasons: r.reasons, event_id: r.event_id });
    save(RESULTS, res.slice(0, 30)); renderResults();
    toast((body.event_type === 'START' ? 'Bắt đầu: ' : 'Kết thúc: ') + (STATUS[r.status] || r.status) + (r.reasons && r.reasons.length ? ' — ' + reasonText(r.reasons) : ''));
    refreshSessions();
  }
  function renderResults() {
    const ul = $('results'); ul.replaceChildren();
    load(RESULTS).forEach(r => ul.append(li(span('', new Date(r.at).toLocaleTimeString('vi-VN') + ' ' + r.type), span('st-' + r.status, (STATUS[r.status] || r.status) + (r.reasons && r.reasons.length ? ': ' + reasonText(r.reasons) : '')))));
  }
  function renderOutbox() { const n = load(OUTBOX).length; text($('outboxInfo'), n ? n + ' giao dịch chờ xác nhận (sẽ tự gửi lại)' : 'Không có giao dịch chờ.'); }

  // ------------------------------------------------------------------ scan
  function onScan(raw, source) {
    const value = String(raw || '').trim(); if (!value) return;
    if (!st.employeeQr) {
      st.employeeQr = value; text($('stepTitle'), '2. Quét tem công đoạn'); text($('scanState'), 'Đã nhận thẻ nhân viên. Quét tem công đoạn để BẮT ĐẦU, hoặc chọn phiên mở để KẾT THÚC.');
      return;
    }
    const body = { event_id: uuid(), event_type: 'START', station_code: st.station, employee_qr: st.employeeQr, operation_qr: value, source, client_time: new Date().toISOString() };
    if ($('priorUnknown').checked) body.prior_unknown = true;
    enqueue(body);
    $('priorUnknown').checked = false;
    resetScan();
  }
  function resetScan() { st.employeeQr = ''; text($('stepTitle'), '1. Quét thẻ nhân viên'); text($('scanState'), ''); $('scanInput').value = ''; $('scanInput').focus(); }

  let stream = null;
  async function toggleCamera() {
    if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; $('video').hidden = true; return; }
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }); }
    catch (e) { toast('Không mở được camera: ' + e.name + ' — dùng máy quét USB hoặc gõ tay'); return; }
    const v = $('video'), c = $('canvas'), ctx = c.getContext('2d', { willReadFrequently: true });
    v.srcObject = stream; v.hidden = false; await v.play();
    let last = '', lastAt = 0;
    const tick = () => {
      if (!stream) return;
      if (v.videoWidth) {
        c.width = v.videoWidth; c.height = v.videoHeight; ctx.drawImage(v, 0, 0);
        const code = window.jsQR && window.jsQR(ctx.getImageData(0, 0, c.width, c.height).data, c.width, c.height);
        if (code && code.data && (code.data !== last || Date.now() - lastAt > 3000)) { last = code.data; lastAt = Date.now(); onScan(code.data, 'CAMERA'); }
      }
      setTimeout(tick, 250);
    };
    tick();
  }

  // --------------------------------------------------------------- sessions
  async function refreshSessions() {
    if (st.mode !== 'EMERGENCY' && st.mode !== 'DRAINING') return;
    let items = [];
    try { items = (await api('/standby/v1/sessions?station_code=' + encodeURIComponent(st.station))).items || []; } catch (_) { return; }
    const ul = $('sessions'); ul.replaceChildren();
    if (!items.length) ul.append(li(span('meta', 'Chưa có phiên mở.')));
    items.forEach(s => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Kết thúc';
      b.onclick = () => { st.finishKey = s.session_key; text($('finishWho'), (s.employee_no || s.employee_id) + ' ' + (s.employee_name || '') + ' — ' + (s.operation_code || s.operation_id)); $('finishForm').hidden = false; };
      ul.append(li(span('st-' + s.status, (s.employee_no || '') + ' ' + (s.employee_name || '') + ' · ' + (s.operation_code || '') + ' · ' + new Date(s.started_at).toLocaleTimeString('vi-VN')), b));
    });
  }

  // ------------------------------------------------------------------ status
  async function refreshStatus() {
    let s; try { s = await api('/standby/v1/status'); } catch (_) { text($('modeBadge'), 'Mất kết nối dịch vụ'); return; }
    const sel = $('station'); const codes = new Set([...(s.snapshot ? s.snapshot.stations_granted : []), ...s.stations.map(x => x.station_code)]);
    if (st.station) codes.add(st.station);
    const want = [...codes].sort();
    if ([...sel.options].map(o => o.value).join() !== want.join()) { sel.replaceChildren(...want.map(c => new Option(c, c))); }
    if (!st.station && want.length) st.station = want[0];
    sel.value = st.station;
    const station = s.stations.find(x => x.station_code === st.station);
    st.mode = station ? station.mode : 'NORMAL';
    const badge = $('modeBadge'); badge.className = 'badge ' + (st.mode === 'NORMAL' ? 'normal' : (st.mode === 'EMERGENCY' || st.mode === 'DRAINING') ? 'emergency' : 'handback');
    const label = { NORMAL: 'Thường', EMERGENCY: 'KHẨN CẤP', DRAINING: 'KHẨN CẤP – đang dừng nhận việc', FROZEN: 'Đã đóng băng – chờ duyệt trên Main', HANDBACK_REQUESTED: 'Chờ duyệt bàn giao' }[st.mode] || st.mode;
    text(badge, label + (station && station.ownership !== 'VERIFIED' && st.mode !== 'NORMAL' ? ' (chưa xác minh quyền trạm)' : ''));
    const syncItems = Object.entries(s.sync || {}).map(([k, v]) => li(span('st-sync-' + k, v.label + ': ' + v.count)));
    if (syncItems.length) syncItems.push(li(span('meta', s.official_note || '')));
    $('syncInfo').replaceChildren(...syncItems.map(n => n.cloneNode(true))); $('frozenSync').replaceChildren(...syncItems);
    if (station && st.mode === 'FROZEN') text($('frozenInfo'), 'Mốc đóng băng: seq ' + station.hwm_seq + (station.carried_over && station.carried_over.length ? ' · ' + station.carried_over.length + ' phiên chuyển sang Main' : ''));
    text($('snapInfo'), s.snapshot ? 'Dữ liệu v' + s.snapshot.version + ' · ' + Math.round(s.snapshot.age_s / 60) + ' phút · ' + ({ FRESH: 'mới', STALE: 'CŨ', EXPIRED: 'HẾT HẠN' }[s.snapshot.state]) : 'Chưa có dữ liệu đã ký');
    text($('journalInfo'), s.journal.read_only_reason ? 'NHẬT KÝ KHÓA GHI: ' + s.journal.read_only_reason : 'Nhật ký ' + s.journal.count + ' · trống ' + Math.round(s.journal.free_mb) + ' MB');
    const working = st.mode === 'EMERGENCY' || st.mode === 'DRAINING';
    $('normalView').hidden = st.mode !== 'NORMAL'; $('emergencyView').hidden = !working; $('frozenView').hidden = st.mode !== 'FROZEN';
    $('handbackView').hidden = st.mode !== 'HANDBACK_REQUESTED'; $('drainBanner').hidden = st.mode !== 'DRAINING';
    $('drainForm').hidden = st.mode !== 'EMERGENCY'; $('freezeForm').hidden = st.mode !== 'DRAINING';
    if (working) refreshSessions();
  }

  // ------------------------------------------------------------------ wiring
  $('station').onchange = (e) => { st.station = e.target.value; localStorage.setItem('mesflow.standby.station', st.station); refreshStatus(); };
  $('scanForm').onsubmit = (e) => { e.preventDefault(); onScan($('scanInput').value, $('sourceSel').value); $('scanInput').value = ''; };
  $('resetBtn').onclick = resetScan; $('cameraBtn').onclick = toggleCamera;
  $('finishCancel').onclick = () => { $('finishForm').hidden = true; st.finishKey = ''; };
  $('finishForm').onsubmit = (e) => {
    e.preventDefault(); const f = new FormData(e.target);
    enqueue({ event_id: uuid(), event_type: 'FINISH', station_code: st.station, local_session_key: st.finishKey, good_qty: Number(f.get('good_qty')), defect_qty: Number(f.get('defect_qty')), rework_qty: Number(f.get('rework_qty')), source: 'MANUAL', client_time: new Date().toISOString() });
    e.target.hidden = true; e.target.reset(); st.finishKey = '';
  };
  $('activateForm').onsubmit = async (e) => {
    e.preventDefault(); const f = new FormData(e.target);
    try {
      const r = await api('/standby/v1/emergency/activate', { station_code: st.station, username: f.get('username'), pin: f.get('pin'), reason: f.get('reason'), partition_override: f.get('partition_override') === 'on', second_path: f.get('second_path'), second_path_note: f.get('second_path_note') });
      toast('Đã kích hoạt khẩn cấp trạm ' + r.station_code + (r.ownership === 'VERIFIED' ? '' : ' — chưa xác minh quyền trạm: mọi giao dịch là TẠM'));
      e.target.reset(); refreshStatus();
    } catch (err) {
      toast({ MAIN_REACHABLE: 'Main vẫn hoạt động — không kích hoạt. Dùng kiosk chính.', PIN_INVALID: 'Sai PIN', ACTIVATOR_LOCKED: 'Khóa 15 phút do sai PIN nhiều lần', ACTIVATOR_NOT_AUTHORISED: 'Tài khoản không có quyền kích hoạt', ALREADY_ACTIVE: 'Trạm này đã ở chế độ khẩn cấp', SECOND_PATH_UNVERIFIED: 'Cần kiểm tra Main bằng đường thứ hai (4G/máy khác/admin) và ghi kết quả', SNAPSHOT_EXPIRED: 'Dữ liệu đã hết hạn — dùng phiếu giấy', OVERRIDE_REQUIRES_ADMIN: 'Chỉ admin được kích hoạt khi Main còn trả lời' }[err.code] || ('Không kích hoạt được: ' + err.code));
    }
  };
  ['drainForm', 'freezeForm'].forEach(id => { $(id).onsubmit = async (e) => {
    e.preventDefault(); const f = new FormData(e.target);
    try {
      const r = await api('/standby/v1/' + e.target.dataset.op, { station_code: st.station, username: f.get('username'), pin: f.get('pin'), reason: f.get('reason') });
      toast(r.status === 'FROZEN' ? 'Trạm đã đóng băng tại seq ' + r.hwm_seq : 'Đang dừng nhận việc mới: còn ' + (r.open_sessions || []).length + ' phiên mở');
      e.target.reset(); refreshStatus();
    } catch (err) { toast({ PIN_INVALID: 'Sai PIN', ACTIVATOR_LOCKED: 'Khóa 15 phút do sai PIN nhiều lần', ACTIVATOR_NOT_AUTHORISED: 'Tài khoản không có quyền' }[err.code] || ('Không thực hiện được: ' + err.code)); }
  }; });
  document.querySelectorAll('button[data-op]').forEach(b => b.onclick = async () => {
    const out = b.closest('#handbackView') ? $('hbOut') : b.closest('#frozenView') ? $('frozenOut') : $('opOut');
    let actor = 'operator';
    if (b.dataset.op === 'handback/request') { actor = (prompt('Tài khoản người yêu cầu bàn giao') || '').trim(); if (!actor) return; }
    try { const r = await api('/standby/v1/' + b.dataset.op, { station_code: st.station, actor }); out.textContent = JSON.stringify(r, null, 2); }
    catch (e) { out.textContent = (e.code || e.message) + (e.detail ? '\n' + e.detail : ''); }
    refreshStatus();
  });
  document.addEventListener('click', (e) => { if ((st.mode === 'EMERGENCY' || st.mode === 'DRAINING') && !e.target.closest('form,button,select,input,details')) $('scanInput').focus(); });

  renderResults(); renderOutbox(); refreshStatus(); flush();
  setInterval(refreshStatus, 5000); setInterval(flush, 3000);
})();
