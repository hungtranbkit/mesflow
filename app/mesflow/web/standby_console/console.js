'use strict';
(function () {
  const API = '/api/standby/v1/admin';
  const $ = (id) => document.getElementById(id);
  let current = null;      // {node_id, station_code}
  let pending = null;      // previewed decision {decision_id, action, manifest_sha256, event_ids}

  function msg(text, ok) { const m = $('msg'); m.textContent = text; m.className = ok ? 'ok' : 'err'; }
  function uuid() { return crypto.randomUUID ? crypto.randomUUID() : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = crypto.getRandomValues(new Uint8Array(1))[0] & 15; return (c === 'x' ? r : (r & 3) | 8).toString(16); }); }
  async function call(method, path, body) {
    const opt = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    const r = await fetch(API + path, opt);
    let data = {};
    try { data = await r.json(); } catch (e) { data = {}; }
    if (!r.ok || data.ok === false) { const e = new Error(data.message || data.error || ('HTTP ' + r.status)); e.status = r.status; throw e; }
    return data;
  }
  function cell(tr, text, cls) { const td = document.createElement('td'); td.textContent = text == null ? '' : String(text); if (cls) td.className = cls; tr.appendChild(td); return td; }
  function button(td, label, fn) { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click', fn); td.appendChild(b); return b; }
  function states(obj) { return Object.entries(obj || {}).map(([k, v]) => k + ':' + v).join(' '); }
  function clear(id) { const tb = $(id).querySelector('tbody'); tb.textContent = ''; return tb; }

  async function loadIncidents() {
    const tb = clear('incidents');
    const data = await call('GET', '/incidents');
    for (const it of data.items) {
      const tr = document.createElement('tr');
      [it.node_id, it.station_code, it.activation_id, it.activated_by, it.mode, it.ownership, it.activated_at,
        it.open, it.flagged_open].forEach((v) => cell(tr, v));
      cell(tr, states(it.by_state));
      cell(tr, it.handback ? it.handback.state : '');
      button(cell(tr, ''), 'Xem staging', () => openStaging(it.node_id, it.station_code));
      tb.appendChild(tr);
    }
  }

  async function openStaging(node, station) {
    current = { node_id: node, station_code: station }; pending = null; $('confirm').hidden = true;
    $('staging').hidden = false; $('sel').textContent = node + ' / ' + station;
    const q = new URLSearchParams({ node_id: node, station_code: station, action: 'apply' });
    const data = await call('GET', '/preview?' + q);
    const tb = clear('events');
    for (const e of data.events) {
      const tr = document.createElement('tr');
      const td = document.createElement('td'); const cb = document.createElement('input');
      cb.type = 'checkbox'; cb.value = e.event_id; cb.className = 'pick'; td.appendChild(cb); tr.appendChild(td);
      cell(tr, e.seq); cell(tr, e.event_type); cell(tr, e.state + (e.reason_code ? ' (' + e.reason_code + ')' : ''));
      cell(tr, e.employee_id); cell(tr, e.operation_id);
      cell(tr, e.event_type === 'FINISH' ? [e.good_qty, e.defect_qty, e.rework_qty].join('/') : '');
      cell(tr, e.received_at); cell(tr, (e.local_reasons || []).join(', '));
      cell(tr, (e.review || []).join(', '), (e.review || []).length ? 'flag' : '');
      const live = cell(tr, (e.live || []).join(', '), (e.live || []).length ? 'flag' : '');
      if ((e.hard || []).length) { const s = document.createElement('span'); s.className = 'hard'; s.textContent = ' chỉ huỷ: ' + e.hard.join(','); live.appendChild(s); }
      cell(tr, e.attempts);
      tb.appendChild(tr);
    }
    if (!data.events.length) msg('Không còn sự kiện chờ quyết định cho ' + node + ' / ' + station + '.', true);
  }

  async function previewDecision(action) {
    if (!current) return;
    const ids = Array.from(document.querySelectorAll('.pick:checked')).map((c) => c.value);
    if (!ids.length) { msg('Chọn ít nhất một sự kiện.'); return; }
    const q = new URLSearchParams({ ...current, action, event_ids: ids.join(',') });
    const data = await call('GET', '/preview?' + q);
    pending = { decision_id: uuid(), action, manifest_sha256: data.manifest_sha256, event_ids: data.event_ids };
    $('cf-action').textContent = action === 'apply' ? 'ÁP DỤNG vào sổ chính thức' : 'HUỶ BỎ (không áp dụng)';
    $('cf-manifest').textContent = data.manifest_sha256;
    $('cf-summary').textContent = data.event_ids.length + ' sự kiện; sạch: ' + data.clean.length + ', cần xem xét: '
      + data.needs_review.length + ', chỉ được huỷ: ' + data.hard.length + '. Người bật: ' + data.activated_by.join(', ');
    $('confirm').hidden = false;
  }

  async function confirmDecision() {
    if (!pending) return;
    try {
      // The same decision_id is reused if this click is retried after a lost response: Main answers with the stored result.
      const out = await call('POST', '/decisions', { ...pending, ...current, note: $('cf-note').value });
      const by = {}; out.results.forEach((r) => { by[r.state] = (by[r.state] || 0) + 1; });
      msg('Đã ghi quyết định ' + out.decision_id.slice(0, 8) + (out.duplicate ? ' (đã có từ trước)' : '') + ': ' + states(by), true);
      pending = null; $('confirm').hidden = true; $('cf-note').value = '';
      await refresh(); if (current) await openStaging(current.node_id, current.station_code);
    } catch (e) { msg('Từ chối: ' + e.message + (e.status === 409 ? ' – hãy xem trước lại.' : '')); }
  }

  async function loadHandbacks() {
    const tb = clear('handbacks');
    const data = await call('GET', '/handbacks');
    for (const h of data.items) {
      const tr = document.createElement('tr');
      [h.node_id, h.station_code, h.activation_id, h.max_seq, h.event_count, h.activated_by, h.requested_by, h.state,
        h.decided_by].forEach((v) => cell(tr, v));
      const td = cell(tr, '');
      if (h.state === 'PENDING') {
        button(td, 'Duyệt', async () => {
          const note = prompt('Ghi chú duyệt handback (tuỳ chọn)') || '';
          try { await call('POST', '/handbacks/' + h.id + '/approve', { note }); msg('Đã duyệt handback; grant đã thu hồi.', true); } catch (e) { msg('Từ chối: ' + e.message); }
          await refresh();
        });
        button(td, 'Từ chối', async () => {
          const note = prompt('Lý do từ chối (≥ 5 ký tự)') || '';
          try { await call('POST', '/handbacks/' + h.id + '/reject', { note }); msg('Đã từ chối handback.', true); } catch (e) { msg('Từ chối: ' + e.message); }
          await refresh();
        });
      }
      tb.appendChild(tr);
    }
  }

  async function loadAudit() {
    const tb = clear('audit');
    const data = await call('GET', '/audit?limit=50');
    for (const a of data.items) {
      const tr = document.createElement('tr');
      [a.at, a.actor, a.action, a.node_id, a.station_code, a.target, JSON.stringify(a.detail)].forEach((v) => cell(tr, v));
      tb.appendChild(tr);
    }
  }

  async function refresh() {
    try { await Promise.all([loadIncidents(), loadHandbacks(), loadAudit()]); } catch (e) { msg('Lỗi tải: ' + e.message); }
  }

  $('reload').addEventListener('click', refresh);
  $('all').addEventListener('change', (ev) => document.querySelectorAll('.pick').forEach((c) => { c.checked = ev.target.checked; }));
  $('pv-apply').addEventListener('click', () => previewDecision('apply').catch((e) => msg(e.message)));
  $('pv-discard').addEventListener('click', () => previewDecision('discard').catch((e) => msg(e.message)));
  $('cf-go').addEventListener('click', confirmDecision);
  $('cf-cancel').addEventListener('click', () => { pending = null; $('confirm').hidden = true; });
  refresh();
})();
