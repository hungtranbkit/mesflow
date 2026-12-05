const { test, expect } = require('@playwright/test');

// Synthetic identities only. The overview is mocked; the status write is
// captured, never sent to a real kiosk.
const NEEDS = 'a1b2c3d4-0000-4000-8000-000000000001';
const HEALTHY = 'a1b2c3d4-0000-4000-8000-000000000002';
const PENDING = 'a1b2c3d4-0000-4000-8000-000000000003';

async function boot(page) {
  const state = { writes: [] };
  const kiosks = [
    { id: 1, device_uuid: NEEDS, display_number: 7, device_name: 'Máy thử 7', status: 'ACTIVE', online: false,
      reapproval_hint: true, refused_bind_count: 3, last_refused_bind_at: '2026-12-05T06:00:00+00:00', reported_mac: 'AA:BB:CC:00:00:07' },
    { id: 2, device_uuid: HEALTHY, display_number: 8, device_name: 'Máy thử 8', status: 'ACTIVE', online: true, reapproval_hint: false },
    { id: 3, device_uuid: PENDING, display_number: 9, device_name: 'Máy thử 9', status: 'PENDING', online: false, enrollment_code: 'ABC123', reapproval_hint: false },
  ];
  await page.route('**/api/kiosk-management/overview', route => route.fulfill({ json: {
    ok: true, summary: { identity_count: 3, online_count: 1, pending_count: 1, reapproval_count: 1 },
    generation: { generation_id: 'test-generation', cluster_id: 'TEST' }, kiosks,
  } }));
  await page.route(/\/api\/kiosk-management\/[^/]+\/events\?/, route => route.fulfill({ json: { ok: true, items: [] } }));
  await page.route(/\/api\/kiosk-management\/\d+\/status$/, route => {
    state.writes.push({ url: route.request().url(), body: route.request().postDataJSON() });
    return route.fulfill({ json: { ok: true, item: { id: 1, status: 'PENDING', token_revoked: true } } });
  });
  const login = await page.request.post('/api/auth/test-auto-login');
  expect(login.ok()).toBe(true);
  await page.goto('/app?page=kiosk-management');
  await expect(page.locator('.kiosk-card')).toHaveCount(3);
  return state;
}

test('needs-reapproval kiosk is surfaced and the explicit action is audited', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const state = await boot(page);

  await expect(page.locator('.kiosk-reapproval-banner')).toContainText('1 kiosk cần duyệt lại');
  const card = page.locator(`[data-device="${NEEDS}"].kiosk-card`);
  await expect(card.locator('.badge.danger')).toHaveText('Cần duyệt lại');
  const hint = card.locator('.kiosk-reapproval-hint');
  await expect(hint).toContainText('3 lần');
  await expect(hint).toContainText('Mã máy a1b2c3d4');
  await expect(hint).toContainText('MAC AA:BB:CC:00:00:07');
  await expect(hint).toContainText('chưa xác thực');
  await expect(page.locator(`[data-device="${HEALTHY}"].kiosk-card .kiosk-reapproval-hint`)).toHaveCount(0);

  await page.locator('#kmShowReapproval').click();
  await expect(page.locator('.kiosk-card')).toHaveCount(1);

  // Nothing is written until the admin confirms in the modal.
  await card.getByRole('button', { name: 'Đặt Chờ duyệt lại' }).click();
  await expect(page.getByRole('dialog')).toContainText('CẦN DUYỆT LẠI');
  expect(state.writes).toHaveLength(0);
  await page.locator('#krCancel').click();
  expect(state.writes).toHaveLength(0);

  await card.getByRole('button', { name: 'Đặt Chờ duyệt lại' }).click();
  await page.locator('#krSubmit').click();
  await expect.poll(() => state.writes.length).toBe(1);
  expect(state.writes[0].url).toMatch(/\/api\/kiosk-management\/1\/status$/);
  expect(state.writes[0].body).toEqual({ status: 'PENDING', reason: 'REAPPROVAL_REQUIRED' });
  expect(errors).toEqual([]);
});

test('kiosks without the hint keep the normal re-enroll action', async ({ page }) => {
  await boot(page);
  const card = page.locator(`[data-device="${HEALTHY}"].kiosk-card`);
  await expect(card.getByRole('button', { name: 'Thu hồi & đăng ký lại' })).toBeVisible();
  await expect(card.locator('.badge.danger')).toHaveCount(0);
});

test('normal kiosk management has no USB provisioning button; approval paths stay reachable', async ({ page }) => {
  await boot(page);
  await expect(page.locator('[data-usb-provision]')).toHaveCount(0);
  await expect(page.getByText('Nạp tự động qua USB')).toHaveCount(0);

  const states = page.locator('#kmState option');
  await expect(states.filter({ hasText: 'Chờ duyệt' })).toHaveCount(1);
  await expect(states.filter({ hasText: 'Cần duyệt lại' })).toHaveCount(1);

  await page.locator('#kmState').selectOption('PENDING');
  await expect(page.locator('.kiosk-card')).toHaveCount(1);
  const pending = page.locator(`[data-device="${PENDING}"].kiosk-card`);
  await expect(pending.getByRole('button', { name: /Duyệt đăng ký · ABC123/ })).toBeVisible();

  await page.locator('#kmState').selectOption('reapproval');
  await expect(page.locator('.kiosk-card')).toHaveCount(1);
  await expect(page.locator(`[data-device="${NEEDS}"].kiosk-card`).getByRole('button', { name: 'Đặt Chờ duyệt lại' })).toBeVisible();
});
