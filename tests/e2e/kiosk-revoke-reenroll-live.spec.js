// End-to-end, NO mocks: real admin login, the real /kiosk-management UI, and
// a simulated ESP talking to the STRICT API (production defaults), all on one
// isolated database. Proves the 2026-12-03 re-enrollment flow (#72 UI + B8):
//   ACTIVE hardware card -> "Thu hồi & đăng ký lại" -> PENDING, old token dead
//   -> device shows its code -> "Duyệt đăng ký" -> device claims a NEW token
//   -> old token still dead, new token works, other kiosk untouched;
//   "Khóa" -> DISABLED; the UI never offers a way back to ACTIVE.
const { test, expect, request: pwRequest } = require('@playwright/test');
const crypto = require('crypto');

const STRICT = process.env.MESFLOW_STRICT_BASE_URL || 'http://mesflow-test-api-strict:8080';
const ADMIN = { username: process.env.MESFLOW_TEST_USERNAME || 'admin', password: process.env.MESFLOW_TEST_PASSWORD || 'Admin@123456' };

test.describe.configure({ retries: 0 });

function newDevice(tag) {
  return { uuid: `E2E-B8-${tag}-${crypto.randomUUID()}`, secret: crypto.randomBytes(32).toString('hex') };
}

async function connect(dev, d) {
  const r = await dev.post(`${STRICT}/api/kiosk/connect`, { data: {
    device_uuid: d.uuid, device_id: 'ESP32-KIOSK-001', device_secret: d.secret,
    firmware_version: '5.6.17', hardware_profile: 'es3c28p-n16r8-m910-gm65uart1' } });
  return { status: r.status(), body: await r.json().catch(() => ({})) };
}

async function tokenWorks(dev, d, token) {
  const hb = await dev.post(`${STRICT}/api/kiosk/heartbeat`, { data: { device_uuid: d.uuid }, headers: { 'X-Kiosk-Token': token } });
  const snap = await dev.get(`${STRICT}/api/kiosk/offline-snapshot`, { headers: { 'X-Device-UUID': d.uuid, 'X-Kiosk-Token': token } });
  return hb.status() === 200 && snap.status() === 200;
}

async function login(page) {
  await page.goto('/login?noauto=1');
  await page.fill('#username', ADMIN.username);
  await page.fill('#password', ADMIN.password);
  await Promise.all([page.waitForURL(/\/app/), page.locator('#loginForm button[type=submit], #loginForm button').first().click()]);
}

// The approval dialog needs at least one station; an isolated DB may have none.
async function ensureStation(page) {
  const list = await page.request.get('/api/stations?limit=500');
  if (((await list.json()).items || []).length) return;
  const r = await page.request.post('/api/stations', { data: { code: `E2E-B8-${Date.now()}`, name: 'E2E B8', workshop: 'TEST', production_line: 'TEST' } });
  expect(r.ok(), await r.text()).toBe(true);
}

async function openKioskManagement(page) {
  await page.goto('/app?page=kiosk-management');
  await expect(page.locator('#kmList')).toBeVisible();
}

const card = (page, d) => page.locator(`article.kiosk-card[data-device="${d.uuid}"]`);

async function approveInUi(page, d, code) {
  await openKioskManagement(page);
  const btn = card(page, d).locator('[data-enroll]');
  await expect(btn).toContainText(code);
  await btn.click();
  const modal = page.locator('.ui-modal, [role=dialog]').filter({ hasText: code }).last();
  await expect(modal).toBeVisible();
  await page.locator('#keSubmit').click();
  await expect(card(page, d).locator('[data-enroll]')).toContainText('Đã duyệt');
}

async function enrollViaUi(page, dev, d) {
  await ensureStation(page);
  const pending = await connect(dev, d);
  expect(pending.status).toBe(403);
  expect(pending.body.error).toBe('KIOSK_ENROLLMENT_PENDING');
  await approveInUi(page, d, pending.body.enrollment_code);
  const claim = await connect(dev, d);
  expect(claim.status).toBe(200);
  return claim.body.kiosk_token;
}

test('admin revokes a hardware kiosk from the UI and re-enrolls it with a new credential', async ({ page }, testInfo) => {
  const dev = await pwRequest.newContext();
  const a = newDevice('A'), b = newDevice('B');
  const statusWrites = [];
  page.on('request', r => { if (/\/api\/kiosk-management\/\d+\/status$/.test(r.url())) statusWrites.push(r.postDataJSON()); });
  page.on('dialog', d => d.accept());

  await login(page);
  const oldA = await enrollViaUi(page, dev, a);
  const tokB = await enrollViaUi(page, dev, b);
  expect(await tokenWorks(dev, a, oldA)).toBe(true);

  // ACTIVE hardware card offers revoke + lock, never an ACTIVE action.
  await openKioskManagement(page);
  const cardA = card(page, a);
  await expect(cardA.locator('[data-reenroll]')).toHaveText('Thu hồi & đăng ký lại');
  await expect(cardA.locator('[data-lock-kiosk]')).toHaveText('Khóa');
  await page.screenshot({ path: testInfo.outputPath('1-active-card.png'), fullPage: false });

  await cardA.locator('[data-reenroll]').click();
  await expect(page.locator('#krSubmit')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('2-revoke-confirm.png') });
  await page.locator('#krSubmit').click();
  await expect(cardA.locator('[data-reenroll]')).toHaveCount(0);
  await expect(cardA.locator('[data-usb-provision]')).toHaveCount(0);        // USB provisioning is not in the normal kiosk UI

  expect(await tokenWorks(dev, a, oldA)).toBe(false);                         // revoked at once
  expect(await tokenWorks(dev, b, tokB)).toBe(true);                          // other kiosk untouched

  // The device reconnects with its own secret, shows a fresh code, admin approves THAT code.
  const pending = await connect(dev, a);
  expect(pending.status).toBe(403);
  await approveInUi(page, a, pending.body.enrollment_code);
  await page.screenshot({ path: testInfo.outputPath('3-approved-waiting-claim.png') });
  const claim = await connect(dev, a);
  expect(claim.status).toBe(200);
  const newA = claim.body.kiosk_token;
  expect(newA).not.toBe(oldA);
  expect(await tokenWorks(dev, a, newA)).toBe(true);
  expect(await tokenWorks(dev, a, oldA)).toBe(false);
  expect((await connect(dev, a)).status).toBe(403);                           // claim is single-use

  // "Khóa" -> DISABLED: the new token stops too, and no UI path leads back to ACTIVE.
  await openKioskManagement(page);
  await card(page, a).locator('[data-lock-kiosk]').click();
  await page.locator('#klSubmit').click();
  await expect(card(page, a).locator('[data-lock-kiosk]')).toHaveCount(0);
  expect(await tokenWorks(dev, a, newA)).toBe(false);
  await page.screenshot({ path: testInfo.outputPath('4-locked.png') });

  expect(statusWrites).toEqual([{ status: 'PENDING' }, { status: 'DISABLED' }]);
  expect(statusWrites.some(w => w.status === 'ACTIVE')).toBe(false);
  await dev.dispose();
});

test('a forged cross-site request cannot revoke a kiosk even with the admin session', async ({ page }) => {
  const dev = await pwRequest.newContext();
  const c = newDevice('C');
  await login(page);
  const tok = await enrollViaUi(page, dev, c);
  await openKioskManagement(page);
  const id = await card(page, c).locator('[data-reenroll]').getAttribute('data-reenroll');
  const forged = await page.request.post(`/api/kiosk-management/${id}/status`, {
    data: { status: 'PENDING' }, headers: { Origin: 'https://evil.example', 'Sec-Fetch-Site': 'cross-site' } });
  expect(forged.status()).toBe(403);
  expect(await tokenWorks(dev, c, tok)).toBe(true);
  await dev.dispose();
});

test('mobile 390px: the revoke action is reachable and confirmed', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const dev = await pwRequest.newContext();
  const m = newDevice('M');
  await login(page);
  const tok = await enrollViaUi(page, dev, m);
  await openKioskManagement(page);
  const btn = card(page, m).locator('[data-reenroll]');
  await btn.scrollIntoViewIfNeeded();
  await expect(btn).toBeVisible();
  await btn.click();
  await page.locator('#krSubmit').click();
  await expect(card(page, m).locator('[data-reenroll]')).toHaveCount(0);
  expect(await tokenWorks(dev, m, tok)).toBe(false);
  await dev.dispose();
});
