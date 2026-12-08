const {test,expect}=require('@playwright/test');
// Public /demo: synthetic ESP32 kiosk + Control Tower. No login, no /api/, no other origin.
for(const viewport of [{width:1440,height:900},{width:390,height:844}])test(`/demo kiosk → Tổng quan ${viewport.width}x${viewport.height}`,async({page,baseURL})=>{
  const errors=[],bad=[];page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{const u=new URL(r.url());if(u.origin!==new URL(baseURL).origin||u.pathname.startsWith('/api/'))bad.push(r.url())});
  await page.setViewportSize(viewport);await page.goto('/demo');
  await expect(page.locator('.demo-bar')).toContainText('DEMO MODE');
  const nav=async id=>{if(viewport.width<900)await page.locator('#menuToggle').click();await page.locator(`[data-page=${id}]`).click()};
  await nav('kiosk');
  const lcd=page.locator('.esp-lcd'),key=k=>page.locator(`[data-key="${k}"]`).click(),row=page.locator('[data-ct=live] [data-op=a20]');
  await expect(page.locator('#espKeys [data-key]')).toHaveText([...'123456789*0#']);
  await expect(lcd).toContainText('QUÉT THẺ NHÂN VIÊN');
  await page.locator('#scanOp').click();await expect(lcd).toContainText('QUET THE TRUOC');await key('5');
  await page.locator('#scanEmp').click();await expect(lcd).toContainText('QUÉT CÔNG ĐOẠN');
  await page.locator('#scanOp').click();await expect(lcd).toContainText('ĐANG LÀM');await expect(row).toContainText('Đang làm');
  await page.locator('#scanEmp').click();await expect(lcd).toContainText('SẢN PHẨM ĐẠT');
  for(const k of '429')await key(k);await key('*');await expect(lcd).toContainText('42');await key('#');
  await expect(lcd).toContainText('SẢN PHẨM LỖI');await key('3');await key('#');await expect(lcd).toContainText('CÓ LỖI SỬA ĐƯỢC?');
  await key('1');await key('5');await key('#');await expect(lcd).toContainText('KHÔNG LỚN HƠN LỖI TỔNG');await key('2');await key('#');
  await expect(lcd).toContainText('Phế');await key('#');await expect(lcd).toContainText('ĐÃ GHI NHẬN');
  await expect(row).toContainText('362');await expect(row).not.toContainText('Đang làm');
  await nav('overview');await expect(page.locator('[data-ct=full] [data-op=a20]')).toContainText('362');
  await page.locator('#reset').click();await expect(page.locator('[data-ct=full] [data-op=a20]')).toContainText('320');
  expect(await page.evaluate(()=>localStorage.length)).toBe(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  expect(bad).toEqual([]);expect(errors).toEqual([]);
});
