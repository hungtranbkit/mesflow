// Browser check of Main's standby admin console (flag ON, DEV stack). Needs BASE, OUT, SEED (JSON from console_seed.py).
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = process.env.BASE, OUT = process.env.OUT || '/tmp/standby-console', SEED = JSON.parse(process.env.SEED);
fs.mkdirSync(OUT, { recursive: true });
const results = [];
const check = (n, ok, d = '') => { results.push({ name: n, ok: !!ok, detail: d }); console.log(`${ok ? 'PASS' : 'FAIL'} ${n} ${d}`); };

async function login(ctx, user, pass) {
  const r = await ctx.request.post(BASE + '/api/auth/login', { data: { username: user, password: pass } });
  if (!r.ok()) throw new Error('login ' + user + ' ' + r.status());
}

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  // ---- second person (manager) reviews and decides
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await login(ctx, SEED.manager, SEED.manager_pw);
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push('pageerror:' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console:' + m.text()); });
  await page.goto(BASE + '/api/standby/v1/admin/console');
  await page.waitForSelector('#incidents tbody tr');
  const row = page.locator('#incidents tbody tr', { hasText: SEED.node });
  check('incident listed with activator and open count', (await row.textContent()).includes('admin') && (await row.textContent()).includes('STAGED:4'));
  check('page warns staging is not official and four-eyes applies', (await page.textContent('header')).includes('chưa') && (await page.textContent('header')).includes('không'));
  await row.locator('button').click();
  await page.waitForSelector('#events tbody tr');
  check('staging shows 4 events with flags', (await page.locator('#events tbody tr').count()) === 4 && (await page.textContent('#events')).includes('PROVISIONAL:SNAPSHOT_STALE'));
  await page.screenshot({ path: `${OUT}/01-staging.png`, fullPage: true });
  // ---- the activator ('admin') cannot decide events of the emergency they activated, even with the right manifest
  const actx = await browser.newContext();
  await login(actx, 'admin', SEED.admin_pw);
  const ids = SEED.event_ids.join(',');
  const apv = await (await actx.request.get(BASE + `/api/standby/v1/admin/preview?node_id=${SEED.node}&station_code=${SEED.station}&action=apply&event_ids=${ids}`)).json();
  const self = await actx.request.post(BASE + '/api/standby/v1/admin/decisions', { data: { decision_id: '00000000-0000-4000-8000-0000000000aa',
    node_id: SEED.node, station_code: SEED.station, action: 'apply', event_ids: SEED.event_ids, manifest_sha256: apv.manifest_sha256, note: 'self approve attempt' } });
  check('activator refused with FOUR_EYES (403) on the real manifest', self.status() === 403 && (await self.text()).includes('FOUR_EYES'), String(self.status()));
  await actx.close();
  await page.check('#all');
  await page.click('#pv-apply');
  await page.waitForSelector('#confirm:not([hidden])');
  const manifest = await page.textContent('#cf-manifest');
  check('preview shows a manifest hash and a summary', /^[0-9a-f]{64}$/.test(manifest) && (await page.textContent('#cf-summary')).includes('cần xem xét: 2'), manifest);
  await page.click('#cf-go');                                         // flagged events, no note -> refused
  await page.waitForFunction(() => document.getElementById('msg').textContent.includes('Từ chối'));
  check('flagged batch without a note is refused', (await page.textContent('#msg')).includes('note'));
  await page.fill('#cf-note', 'Đã đối chiếu phiếu giấy ca sáng');
  await page.click('#cf-go');
  await page.waitForFunction(() => document.getElementById('msg').textContent.includes('Đã ghi quyết định'));
  check('second person applies the previewed batch', (await page.textContent('#msg')).includes('APPLIED:4'), await page.textContent('#msg'));
  await page.screenshot({ path: `${OUT}/02-decided.png`, fullPage: true });
  await page.waitForFunction(() => document.querySelectorAll('#audit tbody tr').length > 0);
  check('audit shows the decision by the manager', (await page.textContent('#audit')).includes('DECISION_APPLY') && (await page.textContent('#audit')).includes(SEED.manager));
  const ctx2 = await browser.newContext();
  await login(ctx2, 'admin', SEED.admin_pw);
  const pv = await ctx2.request.get(BASE + `/api/standby/v1/admin/preview?node_id=${SEED.node}&station_code=${SEED.station}&action=discard`);
  check('nothing left to decide after apply', (await pv.json()).event_ids.length === 0);
  const unexpected = errors.filter(e => !/status of (400|403|409)/.test(e));
  check('no page errors / CSP violations', unexpected.length === 0 && !errors.some(e => /Content Security Policy|Refused to/.test(e)), JSON.stringify(unexpected.slice(0, 3)));
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2));
  const failed = results.filter(x => !x.ok).length; console.log(`SUMMARY ${results.length - failed}/${results.length} passed`);
  await browser.close(); process.exit(failed ? 1 : 0);
})().catch(e => { console.error('E2E_ERROR', e.message); fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 2)); process.exit(2); });
