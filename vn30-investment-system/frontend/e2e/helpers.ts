import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';

export const ARTIFACTS = 'e2e-artifacts';

/** WCAG 2.1 A/AA rules; any serious or critical violation fails the test. */
export async function expectAccessible(page: Page, label: string) {
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  const bad = result.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(
    bad.map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`),
    `axe ${label}`,
  ).toEqual([]);
  return result.violations.length;
}

/** No page-level horizontal scroll: wide tables scroll inside their own region. */
export async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, 'page wider than viewport').toBeLessThanOrEqual(1);
}

/** Results use percentile language: no Buy/Sell wording anywhere in our UI text. */
export async function expectNoRecommendationWords(page: Page) {
  const text = await page.locator('body').innerText();
  // News titles are external text (e.g. "đăng ký bán cổ phiếu") and are excluded.
  const ours = await page.evaluate(() => {
    const clone = document.body.cloneNode(true) as HTMLElement;
    clone.querySelectorAll('.news-title, .reasons, td.small').forEach((n) => n.remove());
    return clone.innerText;
  });
  expect(text.length).toBeGreaterThan(0);
  expect(ours).not.toMatch(/\b(MUA|BÁN|Buy|Sell|BUY|SELL)\b/);
  expect(ours).not.toMatch(/\b(Mua|Bán)\b(?! lẻ)/);
  expect(ours).not.toMatch(/(nên|khuyến nghị)\s+(mua|bán)/i);
}

export async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${ARTIFACTS}/${name}.png`, fullPage: true });
}

/** Offline proof: every request leaving 127.0.0.1 is recorded and aborted (no CDN, no font
 *  service, no analytics). Returns the live list of blocked URLs. */
export async function blockExternal(page: Page): Promise<string[]> {
  const blocked: string[] = [];
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.hostname === '127.0.0.1' || url.hostname === 'localhost' || url.protocol === 'data:' || url.protocol === 'blob:') {
      return route.continue();
    }
    blocked.push(url.href);
    return route.abort();
  });
  return blocked;
}

export function collectConsoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  page.on('pageerror', (e) => errors.push(e.message));
  return errors;
}

/** A one-page SYNTHETIC PDF (Helvetica, ASCII text) built by hand, for upload tests. */
export function syntheticPdf(lines: string[]): Buffer {
  const esc = (s: string) => s.replace(/[\()]/g, (c) => `\${c}`);
  const content = ['BT', '/F1 11 Tf', '14 TL', '40 800 Td', ...lines.map((l) => `(${esc(l)}) Tj T*`), 'ET'].join('\n');
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${Buffer.byteLength(content, 'latin1')} >>\nstream\n${content}\nendstream`,
  ];
  let body = '%PDF-1.4\n';
  const offsets: number[] = [];
  objects.forEach((obj, i) => {
    offsets.push(Buffer.byteLength(body, 'latin1'));
    body += `${i + 1} 0 obj\n${obj}\nendobj\n`;
  });
  const xref = Buffer.byteLength(body, 'latin1');
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  body += offsets.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('');
  body += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(body, 'latin1');
}
