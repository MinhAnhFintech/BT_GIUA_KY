// SYNTHETIC demo server (port 8001, throw-away DB): the full operating flow through the UI,
// job states (cancel, reload mid-run), writer lock, empty/error states and XSS.
import { expect, test, type Page } from '@playwright/test';
import { collectConsoleErrors, expectAccessible, expectNoHorizontalOverflow, expectNoRecommendationWords, shot, syntheticPdf } from './helpers';

test.describe.configure({ mode: 'serial' });

const PAGES = ['/', '/rankings', '/stocks', '/documents', '/backtest', '/reports', '/settings'];

async function waitIdle(page: Page) {
  await expect
    .poll(async () => (await (await page.request.get('/api/health')).json()).active_jobs.length, { timeout: 180_000, intervals: [1000] })
    .toBe(0);
}

test('trước khi có dữ liệu: nhãn DEMO trên mọi trang, trạng thái rỗng', async ({ page }) => {
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.locator('.demo-banner')).toContainText('SYNTHETIC');
    await expect(page.locator('footer')).toContainText('CHẾ ĐỘ DEMO SYNTHETIC');
  }
  await page.goto('/rankings');
  await expect(page.getByText('Chưa có kết quả phân tích')).toBeVisible();
  await expect(page.getByRole('button', { name: /Thoát demo/ })).toBeVisible();
  await shot(page, 'demo/0-rong');
});

test('lỗi hiển thị mã và thông điệp envelope', async ({ page }) => {
  await page.goto('/stocks/ZZZZ');
  await expect(page.getByRole('alert')).toContainText(/RUN_NOT_FOUND|SYMBOL_NOT_IN_RUN|NOT_FOUND/);
  await shot(page, 'demo/0-loi');
});

test('cập nhật: hủy giữa chừng hiện trạng thái đã hủy', async ({ page }) => {
  await page.goto('/vn30');
  await page.getByRole('button', { name: 'Cập nhật dữ liệu & rổ' }).click();
  await expect(page.getByRole('progressbar').first()).toBeVisible();
  await expect(page.getByText('WRITER_BUSY', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Cập nhật dữ liệu & rổ' })).toBeDisabled();
  await page.getByRole('button', { name: 'Hủy' }).first().click();
  await expect(page.locator('.finished-cancelled')).toContainText('Đã hủy', { timeout: 60_000 });
  await shot(page, 'demo/1-da-huy');
  await waitIdle(page);
});

test('job đang running: tải lại trang vẫn thấy tiến độ và nút Hủy, Hủy sau tải lại vẫn có tác dụng', async ({ page }) => {
  await page.goto('/vn30');
  await page.getByRole('button', { name: 'Cập nhật dữ liệu & rổ' }).click();
  const running = async () =>
    ((await (await page.request.get('/api/health')).json()).active_jobs as { kind: string; status: string; progress: number | null; job_id: string }[]).find(
      (j) => j.kind === 'refresh' && j.status === 'running',
    );
  await expect.poll(async () => Boolean(await running()), { timeout: 30_000, intervals: [250] }).toBe(true);
  await page.reload();
  const job = page.locator('.job').filter({ hasText: 'Cập nhật dữ liệu' });
  await expect(job).toBeVisible();
  await expect(job.getByText('Đang chạy')).toBeVisible();
  const bar = job.getByRole('progressbar');
  await expect(bar).toBeVisible();
  // The bar shows the server's progress for this job id, not a client-side guess.
  await expect
    .poll(async () => {
      const server = await running();
      const shown = Number(await bar.getAttribute('aria-valuenow'));
      return server ? Math.abs(Math.round((server.progress ?? 0) * 100) - shown) <= 10 : true;
    })
    .toBe(true);
  const cancel = job.getByRole('button', { name: 'Hủy' });
  await expect(cancel).toBeEnabled();
  await shot(page, 'demo/1b-dang-chay-sau-tai-lai');
  await cancel.click();
  await expect(page.locator('.finished-cancelled')).toContainText('Đã hủy', { timeout: 60_000 });
  await waitIdle(page);
  const jobs = (await (await page.request.get('/api/logs', { params: { kind: 'refresh', limit: 1, entries: 0 } })).json()).items;
  expect(jobs[0].status).toBe('cancelled');
});

test('cập nhật: tiến độ đọc từ máy chủ, giữ khi tải lại trang, rồi tự cập nhật rổ', async ({ page }) => {
  const errors = collectConsoleErrors(page);
  await page.goto('/vn30');
  await page.getByRole('button', { name: 'Cập nhật dữ liệu & rổ' }).click();
  await expect(page.getByRole('progressbar').first()).toBeVisible();
  await page.reload();
  await expect(page.getByRole('progressbar').first()).toBeVisible();
  await expect(page.locator('.job')).toContainText(/còn khoảng|đang ước lượng/);
  await shot(page, 'demo/2-tien-do');
  await expect(page.locator('.finished-completed').filter({ hasText: 'Cập nhật rổ VN30' })).toBeVisible({ timeout: 180_000 });
  await waitIdle(page);
  await page.reload();
  await expect(page.getByText('Ảnh chụp rổ quan sát đúng ngày')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Thành phần rổ' }).locator('tbody tr')).toHaveCount(30);
  expect(errors.filter((e) => !/status of (404|409)/.test(e))).toEqual([]);
});

test('chạy phân tích rồi xem xếp hạng', async ({ page }) => {
  await page.goto('/vn30');
  await page.getByRole('button', { name: /Chạy phân tích ngày/ }).click();
  await page.getByRole('link', { name: 'Xem xếp hạng của lần chạy vừa xong' }).click({ timeout: 180_000 });
  await expect(page.getByRole('heading', { level: 1, name: 'Xếp hạng theo điểm tiêu chí' })).toBeVisible();
  await expect(page.locator('table').first().locator('tbody tr').first()).toBeVisible();
  await expect(page.locator('.demo-banner')).toBeVisible();
  await expect(page.locator('.freshness')).toContainText('Ảnh chụp rổ quan sát đúng ngày');
  await expectNoRecommendationWords(page);
  await expectAccessible(page, 'demo ranking');
  await shot(page, 'demo/3-xep-hang');
});

test('tiêu đề tin độc hại hiển thị dạng văn bản, không chạy script, không tạo link javascript:', async ({ page }) => {
  await page.goto('/stocks/DMA');
  const title = page.locator('.news-title').filter({ hasText: 'kiểm thử XSS' });
  await expect(title).toBeVisible();
  await expect(title).toContainText('<img src=x onerror=');
  await expect(title).toContainText('<script>');
  expect(await page.evaluate(() => (window as unknown as { __xss?: string }).__xss)).toBeUndefined();
  await expect(page.locator('.news img, .news script')).toHaveCount(0);
  await expect(page.locator('a[href^="javascript:"]')).toHaveCount(0);
  await expectNoHorizontalOverflow(page);
  await shot(page, 'demo/4-xss');
});

test('mọi trang demo: khả năng truy cập và màn hình 360 px', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  for (const path of [...PAGES, '/stocks/DMA']) {
    await page.goto(path);
    await expect(page.locator('.demo-banner')).toBeVisible();
    await expect(page.locator('.state-loading')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
    await expectAccessible(page, `demo ${path} 360px`);
  }
  await shot(page, 'demo/5-mobile-chi-tiet');
});

test('đủ bảy trang; tài liệu: độ phủ "chưa có", demo không tải Zenodo, tải lên, tìm có số trang, tóm tắt "không tìm thấy"', async ({ page }) => {
  await page.goto('/documents');
  await expect(page.getByRole('navigation', { name: 'Trang chính' }).getByRole('link')).toHaveCount(7);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Tài liệu doanh nghiệp');
  const coverage = page.getByRole('region', { name: 'Độ phủ tài liệu theo mã' });
  await expect(coverage.locator('tbody tr')).toHaveCount(30);
  await expect(coverage.getByText('chưa có').first()).toBeVisible();
  await expect(page.getByText('CC-BY-4.0')).toBeVisible();
  // Demo is offline: the Zenodo import is refused with the error envelope.
  await page.getByRole('button', { name: 'Cập nhật chỉ mục Zenodo' }).click();
  await expect(page.getByText('DEMO_MODE_OFFLINE')).toBeVisible();
  // Upload a SYNTHETIC PDF whose text contains markup: shown as text, never executed.
  const pdf = syntheticPdf([
    'TEST_ONLY SYNTHETIC bao cao <img src=x onerror=window.__xss=1>',
    'Doanh thu thuan nam 2025 dat 100 ty dong theo so lieu gia lap.',
  ]);
  const upload = page.getByRole('region', { name: 'Tải tài liệu lên (thủ công)' });
  await upload.locator('input[name=file]').setInputFiles({ name: 'synthetic.pdf', mimeType: 'application/pdf', buffer: pdf });
  await upload.locator('select[name=symbol]').selectOption('DMA');
  await upload.locator('select[name=doc_type]').selectOption('business_results');
  await upload.locator('input[name=fiscal_year]').fill('2025');
  await page.getByRole('button', { name: 'Tải lên' }).click();
  await expect(page.getByRole('status').filter({hasText:'Đã lưu'})).toContainText('1 trang');
  await page.getByLabel(/Nội dung/).fill('doanh thu');
  await page.getByRole('button', { name: 'Tra cứu tài liệu' }).click();
  await expect(page.getByRole('heading', { name: /1 trang khớp/ })).toBeVisible();
  await expect(page.locator('.news').getByText('trang 1', { exact: true })).toBeVisible();
  await expect(page.locator('mark').first()).toHaveText(/doanh/i);
  await page.getByLabel(/Nội dung/).fill('trai phieu chuyen doi');
  await page.getByRole('button', { name: 'Tra cứu tài liệu' }).click();
  await expect(page.getByText('Không tìm thấy trong các tài liệu đã lưu')).toBeVisible();
  await page.getByLabel(/Nội dung/).fill('');
  await page.getByRole('button', { name: 'Tra cứu tài liệu' }).click();
  await expect(page.getByRole('heading', { name: 'Tài liệu đã lưu (1 / 1)' })).toBeVisible();
  const card = page.locator('article.doc').first();
  await card.getByLabel(/Tóm tắt theo chủ đề/).selectOption('co_tuc');
  await card.getByRole('button', { name: 'Trích câu kèm trang' }).click();
  await expect(card.getByText('Không tìm thấy nội dung khớp trong tài liệu')).toBeVisible();
  await card.getByRole('button', { name: 'Xem chữ trang' }).click();
  await expect(card.locator('pre')).toContainText('<img src=x onerror=');
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  await expect(page.locator('article.doc img')).toHaveCount(0);
  await expectNoHorizontalOverflow(page);
  await expectAccessible(page, 'demo documents');
  await shot(page, 'demo/6-tai-lieu');
});

test('lỗi đọc trạng thái cuối không làm mất job id; tải lại vẫn thấy interrupted', async ({ page }) => {
  const id='11111111-1111-4111-8111-111111111111';
  await page.addInitScript(id => localStorage.setItem('vn30.watchedJobs',JSON.stringify([{id,kind:'analysis'}])),id);
  await page.route(`**/api/jobs/${id}`, route=>route.abort());
  await page.goto('/vn30');
  await expect.poll(async()=>page.evaluate(()=>JSON.parse(localStorage.getItem('vn30.watchedJobs')??'[]').length)).toBe(1);
  await page.waitForTimeout(1700);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('vn30.watchedJobs')??'[]').length)).toBe(1);
  await page.unroute(`**/api/jobs/${id}`);
  await page.reload();
  await expect(page.locator('.finished-interrupted')).toContainText('INTERRUPTED_ON_RESTART');
  await expect(page.locator('.finished-interrupted')).toContainText(/gián đoạn/);
});

test('nút bật/tắt demo đổi DB, giữ dữ liệu demo riêng và nhãn SYNTHETIC', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button',{name:/Thoát demo/}).click();
  await expect(page.getByRole('button',{name:'Bật chế độ demo (SYNTHETIC)'})).toBeVisible();
  await expect(page.locator('.demo-banner')).toHaveCount(0);
  await page.getByRole('button',{name:'Bật chế độ demo (SYNTHETIC)'}).click();
  await expect(page.locator('.demo-banner')).toContainText('SYNTHETIC');
  await page.goto('/rankings');
  await expect(page.locator('table').first().locator('tbody tr').first()).toBeVisible();
});

test('walk-forward SYNTHETIC chạy engine, trả IC và xuất PDF bất đồng bộ', async ({ page }) => {
  await page.goto('/backtest');
  await page.getByLabel('Dữ liệu kiểm tra').selectOption('synthetic');
  await expect(page.getByRole('status').filter({hasText:'không phải bằng chứng hiệu quả'})).toBeVisible();
  await page.getByRole('button', {name:'Chạy backtest', exact:true}).click();
  const result = page.locator('section[aria-labelledby="bt-result"]');
  await expect(result).toContainText('SYNTHETIC', {timeout:60000});
  await expect(result).toContainText('completed_train_mean_spearman_ic');
  await page.getByRole('button', {name:'Xuất PDF backtest', exact:true}).click();
  await expect(page.getByRole('link', {name:'Tải PDF backtest', exact:true})).toBeVisible({timeout:60000});
  await expectAccessible(page, 'walk-forward result');
  await shot(page, 'demo/7-walk-forward');
});
