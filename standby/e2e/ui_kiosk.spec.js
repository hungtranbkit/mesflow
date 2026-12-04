// Browser check of the standby kiosk page (node ui_kiosk.spec.js; needs BASE, OUT).
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = process.env.BASE, OUT = process.env.OUT || '/tmp/standby-ui';
fs.mkdirSync(OUT, { recursive: true });
const results = [];
const check = (n, ok, d = '') => { results.push({ name: n, ok: !!ok, detail: d }); console.log(`${ok ? 'PASS' : 'FAIL'} ${n} ${d}`); };

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror:' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console:' + m.text()); });
  await page.goto(BASE + '/');
  await page.waitForSelector('#normalView:not([hidden])');
  check('normal mode shown first, no scan input', await page.isVisible('#normalView') && !(await page.isVisible('#scanInput')));
  await page.screenshot({ path: `${OUT}/01-normal-desktop.png`, fullPage: true });
  await page.click('#activateBox summary');
  await page.fill('#activateForm [name=username]', 'totruong');
  await page.fill('#activateForm [name=pin]', 'wrong-pin');
  await page.fill('#activateForm [name=reason]', 'Main không phản hồi (diễn tập DEV)');
  await page.selectOption('#activateForm [name=second_path]', 'PHONE_4G');
  await page.fill('#activateForm [name=second_path_note]', '4G cũng không mở được Main');
  await page.check('#activateForm [name=confirmed]');
  await page.locator('#activateBox').screenshot({ path: `${OUT}/01b-activate-second-path.png` });
  await page.click('#activateForm button[type=submit]');
  await page.waitForFunction(() => document.getElementById('toast').textContent.includes('Sai PIN'));
  check('wrong PIN refused with a clear message', true);
  await page.fill('#activateForm [name=pin]', '12345678');
  await page.click('#activateForm button[type=submit]');
  await page.waitForSelector('#emergencyView:not([hidden])', { timeout: 15000 });
  check('supervisor activation -> emergency view', (await page.textContent('#modeBadge')).includes('KHẨN CẤP'));

  // START via USB-HID style typing + Enter
  await page.fill('#scanInput', 'WF|EMP|E001'); await page.press('#scanInput', 'Enter');
  await page.fill('#scanInput', 'WF|OP|OP10'); await page.press('#scanInput', 'Enter');
  await page.waitForFunction(() => document.querySelector('#results li .st-CONFIRMED_LOCAL'));
  check('START recorded as temporary, never "success"', (await page.textContent('#results')).includes('Đã lưu trên máy (tạm)')
    && !(await page.textContent('#emergencyView')).includes('Thành công'));
  check('red banner says data is temporary until approved', (await page.textContent('#emergencyView .banner')).includes('dữ liệu TẠM'));
  // QC hold refused
  await page.fill('#scanInput', 'WF|EMP|E002'); await page.press('#scanInput', 'Enter');
  await page.fill('#scanInput', 'WF|OP|OP11'); await page.press('#scanInput', 'Enter');
  await page.waitForFunction(() => document.querySelector('#results li .st-REJECTED'));
  check('QC hold refused in the UI', (await page.textContent('#results')).includes('QC'));

  // lost ACK: server commits, the reply is dropped; the page must resend the SAME event
  let dropped = 0, sentIds = [];
  await page.route('**/standby/v1/events', async route => {
    const body = JSON.parse(route.request().postData()); sentIds.push(body.event_id);
    if (dropped === 0) { dropped++; await route.fetch(); return route.abort('connectionreset'); }
    return route.continue();
  });
  await page.fill('#scanInput', 'WF|EMP|E003'); await page.press('#scanInput', 'Enter');
  await page.fill('#scanInput', 'WF|OPID|10'); await page.press('#scanInput', 'Enter');
  await page.waitForFunction(() => [...document.querySelectorAll('#results li')].length >= 3, null, { timeout: 20000 });
  await page.unroute('**/standby/v1/events');
  const status = await (await page.request.get(BASE + '/standby/v1/status')).json();
  check('lost ACK resent with the same UUID, stored once', sentIds.length >= 2 && new Set(sentIds).size === 1 && status.journal.count === 3,
    `sent=${sentIds.length} unique=${new Set(sentIds).size} journal=${status.journal.count}`);
  check('outbox empty after ACK', (await page.textContent('#outboxInfo')).includes('Không có'));

  // FINISH from the open-session list
  await page.waitForSelector('#sessions button');
  await page.click('#sessions li:first-child button');
  await page.fill('#finishForm [name=good_qty]', '9');
  await page.click('#finishForm button[type=submit]');
  await page.waitForFunction(() => [...document.querySelectorAll('#results li')].length >= 4);
  check('FINISH from session list recorded', (await page.textContent('#results li:first-child')).includes('FINISH'));
  await page.screenshot({ path: `${OUT}/02-emergency-desktop.png`, fullPage: true });

  await page.goto(BASE + '/dashboard.html');
  await page.waitForFunction(() => document.getElementById('journal').children.length > 0);
  const dash = await page.textContent('main');
  check('dashboard shows journal/snapshot/stations', dash.includes('Bình thường') && dash.includes('EMERGENCY') && dash.includes('epoch 3'));
  await page.screenshot({ path: `${OUT}/03-dashboard-desktop.png`, fullPage: true });

  const m = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const mp = await m.newPage(); mp.on('pageerror', e => errors.push('m:' + e.message));
  await mp.goto(BASE + '/'); await mp.waitForSelector('#emergencyView:not([hidden])');
  const ovf = await mp.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  await mp.screenshot({ path: `${OUT}/04-emergency-mobile.png`, fullPage: true });
  check('390px: no horizontal overflow', ovf <= 1, `overflow=${ovf}`);
  const tooSmall = await mp.evaluate(() => [...document.querySelectorAll('#emergencyView button')].filter(b => b.offsetParent && b.getBoundingClientRect().height < 44).length);
  check('touch targets >= 44px', tooSmall === 0, `small=${tooSmall}`);
  // ---- drain -> freeze (high-water mark), labels stay honest
  await page.goto(BASE + '/'); await page.waitForSelector('#emergencyView:not([hidden])');
  await page.check('#priorUnknown');
  await page.fill('#scanInput', 'WF|EMP|E002'); await page.press('#scanInput', 'Enter');
  await page.fill('#scanInput', 'WF|OP|OP10'); await page.press('#scanInput', 'Enter');
  await page.waitForFunction(() => document.querySelector('#results li:first-child').textContent.includes('Có thể trùng'));
  check('operator-declared prior outcome flagged', true);
  await page.click('#drainForm >> xpath=ancestor::details/summary');
  await page.fill('#drainForm [name=username]', 'totruong');
  await page.fill('#drainForm [name=pin]', '12345678');
  await page.fill('#drainForm [name=reason]', 'Main đã phục hồi (diễn tập DEV)');
  await page.click('#drainForm button[type=submit]');
  await page.waitForSelector('#drainBanner:not([hidden])', { timeout: 15000 });
  check('drain -> DRAINING banner, freeze form offered', (await page.textContent('#modeBadge')).includes('đang dừng') && await page.isVisible('#freezeForm'));
  await page.fill('#scanInput', 'WF|EMP|E001'); await page.press('#scanInput', 'Enter');
  await page.fill('#scanInput', 'WF|OP|OP10'); await page.press('#scanInput', 'Enter');
  await page.waitForFunction(() => document.querySelector('#results li:first-child').textContent.includes('dừng nhận việc mới'));
  check('START refused while draining', true);
  for (let i = 0; i < 5 && await page.isVisible('#emergencyView'); i++) {
    const btn = await page.$('#sessions li button'); if (!btn) { await page.waitForTimeout(500); continue; }
    await btn.click(); await page.fill('#finishForm [name=good_qty]', '1'); await page.click('#finishForm button[type=submit]');
    await page.waitForTimeout(1500);
  }
  await page.waitForSelector('#frozenView:not([hidden])', { timeout: 20000 });
  const fz = await page.textContent('#frozenView');
  check('last FINISH froze the station at a high-water mark', /Mốc đóng băng: seq \d+/.test(fz) && fz.includes('Chỉ lưu trên máy (chưa gửi Main)'), fz.slice(0, 160));
  await page.screenshot({ path: `${OUT}/05-frozen-desktop.png`, fullPage: true });
  const st2 = await (await page.request.get(BASE + '/standby/v1/status')).json();
  check('status: FROZEN with hwm', st2.stations[0].mode === 'FROZEN' && st2.stations[0].hwm_seq === st2.journal.max_seq, JSON.stringify(st2.stations[0]).slice(0, 160));
  await page.goto(BASE + '/dashboard.html');
  await page.waitForFunction(() => document.getElementById('sync').children.length > 0);
  const d2 = await page.textContent('main');
  check('dashboard separates staged from official', d2.includes('CHƯA chính thức') && d2.includes('CHÍNH THỨC') && d2.includes('mốc seq'));
  await page.screenshot({ path: `${OUT}/06-dashboard-frozen.png`, fullPage: true });

  // Expected network errors only: the deliberate wrong-PIN 403, the START refused while draining (409)
  // and the deliberately reset lost-ACK reply.
  const unexpected = errors.filter(e => !/Failed to load resource: (the server responded with a status of (403|409)|net::ERR_CONNECTION_RESET)/.test(e));
  check('no page errors / CSP violations', unexpected.length === 0 && !errors.some(e => /Content Security Policy|Refused to/.test(e)), JSON.stringify(unexpected.slice(0, 3)));
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2));
  const failed = results.filter(r => !r.ok).length; console.log(`SUMMARY ${results.length - failed}/${results.length} passed`);
  await browser.close(); process.exit(failed ? 1 : 0);
})().catch(e => { console.error('E2E_ERROR', e.message); fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2)); process.exit(2); });
