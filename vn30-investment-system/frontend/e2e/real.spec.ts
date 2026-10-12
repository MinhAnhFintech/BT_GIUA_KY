// Real research data (VCI, internal use). Requires the server: CHAY_UNG_DUNG.cmd.
import { writeFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { blockExternal, collectConsoleErrors, expectAccessible, expectNoHorizontalOverflow, expectNoRecommendationWords, shot } from './helpers';

const PAGES = [
  { path: '/', name: '1-tong-quan', heading: 'Tổng quan' },
  { path: '/rankings', name: '2-xep-hang', heading: 'Xếp hạng theo điểm tiêu chí' },
  { path: '/stocks', name: '3-chon-ma', heading: 'Chi tiết mã' },
  { path: '/documents', name: '4-tai-lieu', heading: 'Tài liệu doanh nghiệp' },
  { path: '/backtest', name: '5-backtest', heading: 'Backtest' },
  { path: '/reports', name: '6-bao-cao', heading: 'Báo cáo PDF' },
  { path: '/settings', name: '7-cai-dat', heading: 'Cài đặt & nhật ký' },
  { path: '/stocks/MSN', name: '8-chi-tiet-MSN', heading: 'MSN' },
];

const EXPECTED_HTTP = /Failed to load resource: the server responded with a status of (404|409|501)/;

test.beforeAll(async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.ok(), 'Chưa chạy máy chủ 127.0.0.1:8000 (CHAY_UNG_DUNG.cmd)').toBeTruthy();
  const body = await health.json();
  expect(body.data_mode).toBe('real');
  // Read-only run on an idle server: no refresh/analysis may write the DB meanwhile.
  expect(body.writer, 'Có tiến trình đang ghi DB: chờ xong rồi chạy E2E').toBeNull();
  expect(body.active_jobs, 'Có tác vụ đang chạy: chờ xong rồi chạy E2E').toEqual([]);
});

for (const viewport of [
  { label: 'desktop', width: 1366, height: 900 },
  { label: 'mobile-360', width: 360, height: 780 },
]) {
  for (const page of PAGES) {
    test(`${page.name} (${viewport.label})`, async ({ page: p }) => {
      await p.setViewportSize({ width: viewport.width, height: viewport.height });
      const errors = collectConsoleErrors(p);
      const external = await blockExternal(p);
      await p.goto(page.path);
      await expect(p.getByRole('heading', { level: 1, name: page.heading })).toBeVisible();
      await expect(p.locator('.state-loading')).toHaveCount(0);
      await expect(p.locator('footer')).toContainText('không phải khuyến nghị đầu tư');
      await expect(p.locator('footer')).toContainText('xác suất tăng giá');
      if (page.path === '/stocks/MSN') await expect(p.locator('.chart-host canvas').first()).toBeVisible();
      await expectNoHorizontalOverflow(p);
      await expectNoRecommendationWords(p);
      await expectAccessible(p, `${page.name} ${viewport.label}`);
      await shot(p, `real/${page.name}-${viewport.label}`);
      expect(errors.filter((e) => !EXPECTED_HTTP.test(e))).toEqual([]);
      expect(external, 'request ra ngoài máy (CDN/font/analytics)').toEqual([]);
    });
  }
}

test('xếp hạng hiện trong dưới 1 giây, có điểm trước/sau chặn và ghi chú chưa kiểm chứng', async ({ page, request }) => {
  const api: number[] = [];
  for (let i = 0; i < 5; i++) {
    const started = Date.now();
    expect((await request.get('/api/rankings')).ok()).toBeTruthy();
    api.push(Date.now() - started);
  }
  const started = Date.now();
  await page.goto('/rankings');
  await expect(page.locator('table').first().locator('tbody tr').first()).toBeVisible();
  const visible = Date.now() - started;
  console.log(`API /api/rankings: ${api.join(', ')} ms; bảng hiện sau ${visible} ms`);
  expect(Math.max(...api)).toBeLessThan(1000);
  expect(visible).toBeLessThan(1000);
  await expect(page.getByRole('columnheader', { name: 'S trước chặn' })).toBeVisible();
  await expect(page.getByRole('columnheader', { name: 'Hạng trước chặn' })).toBeVisible();
  const config = await (await request.get('/api/config')).json();
  if (config.sector_metrics.volatile_margin.enabled) {
    await expect(page.locator('.cap-note')).toContainText('chưa kiểm chứng bằng backtest');
  }
  await expect(page.locator('.price-note')).toContainText('phiên');
});

test('chi tiết mã: biểu đồ, breakdown FA theo ngành, kiểm tra biên, tin có điểm, nguồn', async ({ page }) => {
  await page.goto('/stocks/MSN');
  await expect(page.getByRole('figure', { name: /Biểu đồ nến MSN/ })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Breakdown FA' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Kiểm tra biên lợi nhuận biến động' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Ba thước đo độ biến động' })).toBeVisible();
  const tip = page.getByRole('button', { name: /Nguồn và cách tính/ }).first();
  await tip.focus();
  await expect(page.getByRole('tooltip').filter({ hasText: 'Nguồn:' }).first()).toBeVisible();
  await expect(page.locator('.news li').first()).toBeVisible();
  await expect(page.locator('.news').first()).toContainText('Nguồn không cung cấp link bài');
  await page.getByText('Chú giải cờ cảnh báo').click();
  await expect(page.locator('.legend dd').first()).toBeVisible();
});

test('lần chạy: mở độ nhạy trọng số', async ({ page }) => {
  await page.goto('/runs');
  await page.getByRole('button', { name: 'Độ nhạy' }).first().click();
  await expect(page.getByRole('heading', { name: /Độ nhạy trọng số/ })).toBeVisible();
  await shot(page, 'real/4b-do-nhay');
});

// For manual cross-checking against published statements (VCB, FPT): full-page shots and
// the FA/TA tables as text. VCI data: written to the git-ignored e2e-artifacts/real/.
for (const symbol of ['VCB', 'FPT']) {
  test(`chi tiết ${symbol} để đối chiếu tay`, async ({ page }) => {
    const external = await blockExternal(page);
    await page.setViewportSize({ width: 1366, height: 900 });
    await page.goto(`/stocks/${symbol}`);
    await expect(page.getByRole('heading', { level: 1, name: new RegExp(symbol) })).toBeVisible();
    await expect(page.locator('.chart-host canvas').first()).toBeVisible();
    await expect(page.locator('.state-loading')).toHaveCount(0);
    await shot(page, `real/doi-chieu-${symbol}`);
    const table = async (name: string) =>
      page
        .getByRole('region', { name })
        .locator('tr')
        .evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('th,td')].map((c) => (c as HTMLElement).innerText.replace(/\s+/g, ' ').trim()).join(' | ')));
    const lines = [
      `# ${symbol}: số liệu hiển thị trên trang chi tiết (dữ liệu VCI, nội bộ)`,
      '',
      (await page.locator('.scores').innerText()).replace(/\n+/g, ' · '),
      '',
      (await page.locator('.freshness').first().innerText()).replace(/\n+/g, ' · '),
      '',
      '## FA',
      ...(await table('Breakdown FA')),
      '',
      '## TA',
      ...(await table('Breakdown TA')),
    ];
    writeFileSync(`e2e-artifacts/real/doi-chieu-${symbol}.md`, lines.join('\n') + '\n', 'utf8');
    expect(external).toEqual([]);
  });
}

test('tài liệu thật (Zenodo CC BY 4.0): 30/30 mã có chỉ mục, tìm có số trang, tóm tắt trích câu kèm trang', async ({ page }) => {
  const external = await blockExternal(page);
  await page.goto('/documents');
  await expect(page.getByText(/30\/30/)).toBeVisible();
  await page.getByLabel(/Nội dung/).fill('cổ tức');
  await page.getByRole('button', { name: 'Tra cứu tài liệu' }).click();
  await expect(page.getByRole('heading', { name: /trang khớp/ })).toBeVisible();
  const first = page.locator('.news li').first();
  await expect(first.getByText(/^trang \d+$/)).toBeVisible();
  await expect(first.locator('mark').first()).toHaveText(/cổ|tức/i);
  await expect(first.getByRole('link', { name: /Mở PDF tại trang \d+/ })).toHaveAttribute('href', /#page=\d+$/);
  const card = page.locator('article.doc').first();
  await card.getByLabel(/Tóm tắt theo chủ đề/).selectOption('ket_qua_kinh_doanh');
  await card.getByRole('button', { name: 'Trích câu kèm trang' }).click();
  await expect(card.getByText(/câu trích nguyên văn, kèm số trang/)).toBeVisible();
  await expect(card.getByRole('link', { name: /\(trang \d+\)/ }).first()).toBeVisible();
  await expectAccessible(page, 'real documents');
  await shot(page, 'real/9-tai-lieu-tim-kiem');
  expect(external).toEqual([]);
});
