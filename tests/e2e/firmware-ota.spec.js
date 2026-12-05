const { test, expect } = require('@playwright/test');
const crypto = require('crypto');

// Firmware & OTA admin page end to end: real MESFlow + PostgreSQL behind the
// test edge, the MOCK Deploy Agent from compose.test.yml (no device
// connection, so nothing is ever flashed). Synthetic kiosks only, created
// through the same legacy bind + authenticated heartbeat a kiosk would use.
const MOCK = (process.env.MOCK_DEPLOY_AGENT_URL || 'http://mock-deploy-agent:8090').replace(/\/$/, '');
const CTRL = { 'X-Mock-Control': '1' };

// -- a valid legacy-ota package, built in memory (store-only zip) -------------------
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const crc32 = buf => { let c = 0xFFFFFFFF; for (const b of buf) c = CRC[(c ^ b) & 0xFF] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
function zip(files) {
  const locals = [], centrals = []; let offset = 0;
  for (const [name, data] of files) {
    const n = Buffer.from(name), crc = crc32(data);
    const local = Buffer.alloc(30); local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4);
    local.writeUInt32LE(crc, 14); local.writeUInt32LE(data.length, 18); local.writeUInt32LE(data.length, 22); local.writeUInt16LE(n.length, 26);
    const central = Buffer.alloc(46); central.writeUInt32LE(0x02014b50, 0); central.writeUInt16LE(20, 4); central.writeUInt16LE(20, 6);
    central.writeUInt32LE(crc, 16); central.writeUInt32LE(data.length, 20); central.writeUInt32LE(data.length, 24); central.writeUInt16LE(n.length, 28); central.writeUInt32LE(offset, 42);
    locals.push(local, n, data); centrals.push(central, n); offset += 30 + n.length + data.length;
  }
  const cd = Buffer.concat(centrals), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(files.length, 8); end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, cd, end]);
}
function legacyPackage(version = '5.6.19') {
  const marker = Buffer.from(`MESFLOW_FW_IDENTITY:version=${version};build=20261205.0002.ge2e;profile=es3c28p-n16r8-m910-gm65uart1;hw=ES3C28P;end`);
  const app = Buffer.concat([Buffer.from([0xE9]), Buffer.alloc(64), marker, Buffer.alloc(2048, 0xFF)]);
  const bin = `esp-kiosk-${version}-es3c28p-n16r8-m910-gm65uart1-app.bin`;
  const manifest = { version, hardware_model: 'ES3C28P', filename: bin, size: app.length, sha256: crypto.createHash('sha256').update(app).digest('hex'),
    build_id: '20261205.0002.ge2e', commit: 'e'.repeat(40), profile_id: 'es3c28p-n16r8-m910-gm65uart1', artifact_type: 'app' };
  return { appSha: manifest.sha256, buffer: zip([[bin, app], [`esp-kiosk-${version}-es3c28p-n16r8-m910-gm65uart1.manifest.json`, Buffer.from(JSON.stringify(manifest))]]) };
}

async function makeKiosk(request, label) {
  const device = `FWOTA-E2E-${label}-${crypto.randomUUID()}`;
  const bind = await request.post('/api/kiosk/bind', { data: { device_uuid: device, device_name: `E2E ${label}`, hardware_model: 'ES3C28P', firmware_version: '5.6.18', ota_capable: true } });
  expect(bind.ok()).toBe(true);
  const token = (await bind.json()).kiosk_token;
  const hb = await request.post('/api/station/heartbeat', { headers: { 'X-Kiosk-Token': token }, data: {
    device_uuid: device, ui_state: 'READY', queue_size: 0, firmware_version: '5.6.18', firmware_build: '20261205.0001',
    hardware_model: 'ES3C28P', hardware_profile: 'es3c28p-n16r8-m910-gm65uart1', ota_capable: true } });
  expect((await hb.json()).details_verified).toBe(true);
  return device;
}

const mockState = async request => (await request.get(`${MOCK}/__mock/state`, { headers: CTRL })).json();

test.beforeEach(async ({ request }) => {
  expect((await request.post(`${MOCK}/__mock/reset`, { headers: CTRL })).ok()).toBe(true);
});

test('admin creates a single-device OTA job, follows per-device status and cancels it', async ({ page, request }) => {
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const target = await makeKiosk(request, 'A');
  const bystander = await makeKiosk(request, 'B');
  const pkg = legacyPackage();

  expect((await page.request.post('/api/auth/test-auto-login')).ok()).toBe(true);
  await page.goto('/app?page=firmware-ota');
  await expect(page.locator('[data-page="firmware-ota"]').first()).toBeVisible();
  const targetBox = page.locator(`[data-fw-target="${target}"]`);
  await expect(targetBox).toBeEnabled();
  await expect(page.locator(`[data-fw-target="${bystander}"]`)).toBeVisible();

  await targetBox.check();
  await page.setInputFiles('#fwFile', { name: 'esp-kiosk-5.6.19.legacy-ota.zip', mimeType: 'application/zip', buffer: pkg.buffer });
  await page.locator('#fwPreflight').click();
  const out = page.locator('#fwPreflightOut');
  await expect(out).toContainText('5.6.19');
  await expect(out).toContainText('5.6.18 → 5.6.19');
  await expect(out.locator(`code[title="${pkg.appSha}"]`)).toHaveCount(1);
  // The dry run reached MESFlow only: the Agent got no upload.
  expect((await mockState(request)).calls.filter(c => c.path === '/api/esp-ota/upload')).toHaveLength(0);

  // Wrong confirmation is refused by the server, still no upload.
  await page.locator('#fwConfirmVersion').fill('5.6.18');
  await page.locator('#fwConfirmCount').fill('1');
  await page.locator('#fwDeploy').click();
  await expect(out).toContainText('CONFIRMATION_MISMATCH');
  expect((await mockState(request)).calls.filter(c => c.path === '/api/esp-ota/upload')).toHaveLength(0);

  // Re-run the check, confirm correctly, create the job.
  await page.locator('#fwPreflight').click();
  await page.locator('#fwConfirmVersion').fill('5.6.19');
  await page.locator('#fwConfirmCount').fill('1');
  await page.locator('#fwDeploy').click();
  await expect.poll(async () => (await mockState(request)).jobs.length).toBe(1);
  const state = await mockState(request);
  const upload = state.calls.find(c => c.path === '/api/esp-ota/upload');
  expect(upload.kiosk_ids).toEqual([target]);
  expect(upload.app_sha256).toBe(pkg.appSha);
  expect(state.calls.every(c => c.auth_ok)).toBe(true);
  const jobId = state.jobs[0].id;

  // The device moves (simulated by the mock); the page shows it per device.
  const jobPanel = page.locator('details', { hasText: '5.6.19' }).first();
  await expect(jobPanel).toContainText('Chờ thiết bị');
  await request.post(`${MOCK}/__mock/progress`, { headers: CTRL, data: { job_id: jobId, kiosk_id: target, status: 'DOWNLOADING' } });
  await page.locator('#fwRefresh').click();
  await expect(jobPanel).toContainText('Đang tải');
  await expect(page.locator(`[data-fw-target="${target}"]`)).toBeDisabled();

  page.once('dialog', d => d.accept('E2E dừng thử'));
  await jobPanel.locator('[data-fw-cancel]').click();
  await expect.poll(async () => (await mockState(request)).jobs[0].status).toBe('CANCELLED');
  await expect(page.locator('details', { hasText: '5.6.19' }).first()).toContainText('Đã huỷ');

  // MESFlow wrote the trail to the business audit log.
  const audit = await page.request.get('/api/audit-logs?entity_type=firmware_ota&limit=20');
  const actions = JSON.stringify(await audit.json());
  for (const a of ['FIRMWARE_OTA_DEPLOY_REFUSED', 'FIRMWARE_OTA_DEPLOY_REQUESTED', 'FIRMWARE_OTA_JOB_CREATED', 'FIRMWARE_OTA_JOB_CANCELLED']) expect(actions).toContain(a);
  expect(actions).not.toContain('test-mock-deploy-agent-token');
  expect(errors).toEqual([]);
});

test('view-only role sees inventory and jobs but no deploy or cancel controls', async ({ page, request, browser }) => {
  await makeKiosk(request, 'V');
  expect((await page.request.post('/api/auth/test-auto-login')).ok()).toBe(true);
  const username = `fwota-sup-${Date.now()}`;
  const created = await page.request.post('/api/users', { data: { username, display_name: 'OTA viewer', role: 'supervisor', password: 'Viewer@123456' } });
  expect(created.ok()).toBe(true);

  const ctx = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const viewer = await ctx.newPage();
  const login = await viewer.request.post('/api/auth/login', { data: { username, password: 'Viewer@123456' } });
  expect(login.ok()).toBe(true);
  if ((await login.json()).user?.must_change_password) {
    expect((await viewer.request.post('/api/auth/change-password', { data: { current_password: 'Viewer@123456', new_password: 'Viewer@654321' } })).ok()).toBe(true);
    // A password change ends the session by design: sign in again, otherwise
    // /app bounces to /login and this stack's test auto-login signs in as admin.
    expect((await viewer.request.post('/api/auth/login', { data: { username, password: 'Viewer@654321' } })).ok()).toBe(true);
  }
  expect((await (await viewer.request.get('/api/auth/me')).json()).user?.role).toBe('supervisor');
  await viewer.goto('/app?page=firmware-ota');
  await expect(viewer.locator('table').first()).toBeVisible();
  await expect(viewer.locator('[data-fw-target]')).toHaveCount(0);
  await expect(viewer.locator('#fwDeployPanel')).toHaveCount(0);
  await expect(viewer.locator('[data-fw-cancel]')).toHaveCount(0);
  const forced = await viewer.request.post('/api/firmware-ota/jobs/00000000-0000-0000-0000-000000000000/cancel', { data: {} });
  expect(forced.status()).toBe(403);
  await ctx.close();
});
