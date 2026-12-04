const { test, expect } = require('@playwright/test');

// Kiosk device details on /kiosk-management: real values, explicit freshness,
// "Không rõ" for legacy/missing data, escaped device strings, UUID copy, and
// no horizontal overflow on desktop or iPhone widths.
const NOW = '2026-12-03T08:00:00Z';
const FRESH = '2026-12-03T07:59:30Z';
const STALE = '2026-12-03T07:50:00Z';
const OLD = '2026-12-02T08:00:00Z';
const EVIL_SSID = '<img src=x onerror="window.__kdXss=1">';
const LONG_NAME = 'Máy<b>XSS</b>' + 'Đ'.repeat(40);

const KIOSKS = [
  { id: 1, device_uuid: 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa', display_number: 1, device_name: 'Máy 1', status: 'ACTIVE',
    station_code: 'ST-01', station_name: 'Cắt', online: true, server_now: NOW, details_verified_at: FRESH,
    wifi_ssid: 'Xưởng 2', wifi_rssi: -58, reported_mac: '84:C7:BB:79:39:6C', reported_local_ip: '192.168.1.41',
    firmware_version: '7.1.0', firmware_build: '20261201.1', reported_server_origin: 'https://mes.example.vn', reported_server_env: 'PROD',
    observed_server_origin: 'https://mes.example.vn', observed_server_env: 'PROD', uptime_seconds: 93784,
    // New firmware (ESP #64 v1): enum reset_reason wins over the numeric boot_reason.
    details_schema_version: 1, boot_count: 12, reset_reason: 'POWERON', boot_reason: '4', abnormal_boot_streak: 0,
    usb_provision_mac: '84:C7:BB:79:39:6C', last_ip: '10.99.99.99' },
  { id: 2, device_uuid: 'bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb', display_number: 2, device_name: LONG_NAME, status: 'ACTIVE',
    station_code: 'ST-02', online: false, server_now: NOW, details_verified_at: STALE, wifi_ssid: EVIL_SSID, wifi_rssi: -84,
    reported_server_origin: 'http://192.168.1.10:8080', reported_server_env: 'DEV',
    observed_server_origin: 'https://mes.example.vn', observed_server_env: 'PROD', boot_reason: '9',
    // Authenticated, partly reported: numeric boot_reason only (no v1 reset_reason), and a reported MAC
    // that differs from the USB-proven one.
    reported_mac: '02:00:00:00:00:01', usb_provision_mac: '84:C7:BB:79:39:6C' },
  { id: 3, device_uuid: 'cccccccc-3333-4333-8333-cccccccccccc', display_number: 3, device_name: 'Máy cũ', status: 'ACTIVE',
    online: false, server_now: NOW, details_verified_at: null, last_unverified_heartbeat_at: FRESH,
    // Legacy values written before authentication existed: must NOT be shown as device facts.
    firmware_version: '4.0.0', wifi_rssi: -40, last_ip: '10.0.0.9' },
  { id: 4, device_uuid: 'dddddddd-4444-4444-8444-dddddddddddd', display_number: 4, device_name: 'Máy chưa từng gửi', status: 'ACTIVE',
    online: false, server_now: NOW, details_verified_at: null },
  { id: 6, device_uuid: 'WEB-KIOSK-01', display_number: null, device_name: 'Trình duyệt xưởng', status: 'ACTIVE',
    online: true, server_now: NOW, details_verified_at: null, last_heartbeat_at: FRESH },
  { id: 5, device_uuid: 'eeeeeeee-5555-4555-8555-eeeeeeeeeeee', display_number: 5, device_name: 'Máy mất kết nối', status: 'ACTIVE',
    online: false, server_now: NOW, details_verified_at: OLD, wifi_ssid: 'Kho', wifi_rssi: -71 },
];

async function boot(page) {
  await page.route('**/api/kiosk-management/overview', route => route.fulfill({ json: {
    ok: true, summary: { identity_count: KIOSKS.length, online_count: 1 }, generation: { generation_id: 'g', cluster_id: 'TEST' },
    server: { environment: 'test', role: 'DEV' }, kiosks: KIOSKS,
  } }));
  await page.route(/\/api\/kiosk-management\/[^/]+\/events\?/, route => route.fulfill({ json: { ok: true, items: [] } }));
  const login = await page.request.post('/api/auth/test-auto-login');
  expect(login.ok()).toBe(true);
  await page.goto('/app?page=kiosk-management');
  await expect(page.locator('.kiosk-card')).toHaveCount(KIOSKS.length);
}
const card = (page, k) => page.locator(`.kiosk-card[data-device="${k.device_uuid}"]`);
const row = (scope, label) => scope.locator('.kd-row').filter({ has: scope.page().locator('dt', { hasText: new RegExp(`^${label}$`) }) }).locator('dd');

for (const viewport of [{ name: 'desktop', width: 1366, height: 900 }, { name: 'iphone', width: 390, height: 844 }]) {
  test.describe(viewport.name, () => {
    test.use({ viewport: { width: viewport.width, height: viewport.height }, hasTouch: viewport.name === 'iphone' });

    test(`details render real values, freshness and unknowns (${viewport.name})`, async ({ page }) => {
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await boot(page);

      const fresh = card(page, KIOSKS[0]);
      await expect(fresh.locator('.kd-fresh')).toHaveText('Mới');
      await expect(fresh.locator('.kd-chips')).toContainText('Xưởng 2');
      await expect(fresh.locator('.kd-chips')).toContainText('-58 dBm · Tốt');
      await fresh.locator('.kd summary').click();
      const d = fresh.locator('.kd');
      await expect(row(d, 'MAC \\(thiết bị báo\\)')).toHaveText('84:C7:BB:79:39:6C');
      await expect(row(d, 'MAC đã xác minh qua USB')).toHaveText('84:C7:BB:79:39:6C');
      await expect(row(d, 'IP nội bộ')).toHaveText('192.168.1.41');
      await expect(row(d, 'Firmware')).toHaveText('7.1.0 · build 20261201.1');
      await expect(row(d, 'Trạm')).toHaveText('ST-01 — Cắt');
      await expect(row(d, 'Thời gian chạy')).toContainText('1 ngày 2 giờ');
      await expect(row(d, 'Số lần khởi động')).toHaveText('12');
      await expect(row(d, 'Lý do khởi động gần nhất')).toHaveText('Cấp nguồn (POWERON)');
      await expect(row(d, 'Khởi động bất thường liên tiếp')).toHaveText('0');
      // Duplicate legacy card fields are gone; the only IP shown is the verified one.
      await expect(fresh.locator('.kiosk-meta')).not.toContainText('IP:');
      await expect(fresh.locator('.kiosk-meta')).not.toContainText('Wi-Fi:');
      await expect(fresh).not.toContainText('10.99.99.99');
      await expect(row(d, 'Máy chủ cấu hình \\(kiosk khai báo\\)')).toContainText('https://mes.example.vn');
      await expect(row(d, 'Máy chủ cấu hình \\(kiosk khai báo\\)').locator('.kd-env')).toHaveText('PROD');
      await expect(d.locator('.kd-warn')).toHaveCount(0);
      // Opening details did not open the timeline.
      await expect(page.locator('#kmDetail')).toContainText('Chọn một kiosk');

      // Stale data with a malicious SSID and mismatched server: escaped, labelled, warned.
      const stale = card(page, KIOSKS[1]);
      await expect(stale.locator('.kd-fresh')).toHaveText('Dữ liệu cũ');
      await stale.locator('.kd summary').click();
      await expect(row(stale.locator('.kd'), 'Wi-Fi \\(SSID\\)')).toHaveText(EVIL_SSID);
      await expect(stale.locator('.kd img')).toHaveCount(0);
      await expect(row(stale.locator('.kd'), 'Tín hiệu Wi-Fi')).toContainText('Rất yếu');
      await expect(row(stale.locator('.kd'), 'Máy chủ nhận heartbeat \\(server ghi nhận\\)').locator('.kd-warn')).toContainText('máy chủ khác');
      await expect(stale.locator('.kd-warn')).toHaveCount(2);  // server mismatch + USB MAC mismatch
      await expect(row(stale.locator('.kd'), 'Máy chủ cấu hình \\(kiosk khai báo\\)').locator('.kd-env')).toHaveText('DEV');
      await expect(row(stale.locator('.kd'), 'Tên máy')).toHaveText(LONG_NAME);
      await expect(stale.locator('.kd b', { hasText: 'XSS' })).toHaveCount(0);
      await expect(row(stale.locator('.kd'), 'Lý do khởi động gần nhất')).toContainText('Sụt áp');
      await expect(row(stale.locator('.kd'), 'Lý do khởi động gần nhất')).toContainText('mã 9');
      await expect(row(stale.locator('.kd'), 'MAC \\(thiết bị báo\\)')).toContainText('Khác MAC đã xác minh qua USB');
      await expect(row(stale.locator('.kd'), 'Số lần khởi động')).toHaveText('Không rõ');

      // Unverified legacy kiosk: legacy values are not presented as device facts.
      const legacy = card(page, KIOSKS[2]);
      await expect(legacy.locator('.kd-fresh')).toHaveText('Chưa xác thực');
      await legacy.locator('.kd summary').click();
      for (const label of ['MAC \\(thiết bị báo\\)', 'Wi-Fi \\(SSID\\)', 'Tín hiệu Wi-Fi', 'IP nội bộ', 'Firmware', 'Số lần khởi động']) {
        await expect(row(legacy.locator('.kd'), label)).toHaveText('Không rõ');
      }
      await expect(legacy.locator('.kd')).toContainText('Heartbeat chưa xác thực cuối');
      await expect(legacy).not.toContainText('10.0.0.9');
      // Unverified legacy firmware value is not shown on the card either.
      await expect(legacy).not.toContainText('4.0.0');
      await expect(page.locator('.kiosk-card[data-device="WEB-KIOSK-01"] .kd-fresh')).toHaveText('Kiosk trình duyệt');
      await expect(card(page, KIOSKS[3]).locator('.kd-fresh')).toHaveText('Chưa có dữ liệu');
      await expect(card(page, KIOSKS.find(k => k.device_name === 'Máy mất kết nối')).locator('.kd-fresh')).toHaveText('Mất kết nối');

      // Selecting a kiosk shows the full panel above its timeline.
      await legacy.locator('.kiosk-device-label').click();
      await expect(page.locator('#kmDetail .kd-panel')).toContainText('Thông tin thiết bị');
      await expect(page.locator('#kmDetail .kd-panel .kd-fresh')).toHaveText('Chưa xác thực');
      await expect(page.locator('#kmDetail .kd-hint')).toContainText('Máy chủ này: DEV');

      expect(await page.evaluate(() => window.__kdXss)).toBeUndefined();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      expect(errors).toEqual([]);
    });

    test(`copy UUID without opening the timeline (${viewport.name})`, async ({ page }) => {
      // Record what is copied on either path: the async Clipboard API (secure
      // context) or the textarea + execCommand fallback (plain-HTTP CI host).
      await page.addInitScript(() => {
        window.__kdCopied = [];
        const select = HTMLTextAreaElement.prototype.select;
        HTMLTextAreaElement.prototype.select = function () { window.__kdCopied.push(this.value); return select.call(this); };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          const write = navigator.clipboard.writeText.bind(navigator.clipboard);
          navigator.clipboard.writeText = text => { window.__kdCopied.push(text); return write(text).catch(() => {}); };
        }
      });
      await boot(page);
      const fresh = card(page, KIOSKS[0]);
      await fresh.locator('.kd summary').click();
      const button = fresh.getByRole('button', { name: 'Sao chép UUID' });
      await expect(button).toBeVisible();
      const box = await button.boundingBox();
      expect(box.height).toBeGreaterThanOrEqual(viewport.name === 'iphone' ? 40 : 28);
      await button.click();
      await expect(button).toHaveText(/Đã sao chép|Không sao chép được/);
      expect(await page.evaluate(() => window.__kdCopied)).toContain(KIOSKS[0].device_uuid);
      await expect(page.locator('#kmDetail')).toContainText('Chọn một kiosk');
    });
  });
}
