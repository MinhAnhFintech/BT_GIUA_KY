// Writes public/NOTICE.txt (copied into dist/) from the packages actually bundled:
// production dependencies only, with their license id and full license text.
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createHash } from 'node:crypto';

const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';
const dirs = execFileSync(npm, ['ls', '--omit=dev', '--all', '--parseable'], { encoding: 'utf8', shell: true })
  .split(/\r?\n/)
  .filter(Boolean)
  .slice(1);
const seen = new Set();
const parts = [
  'VN30 Investment Opportunity Analyzer – dashboard',
  'Third-party software bundled in this build (production dependencies only).',
  'Dev tools (Vite, TypeScript, Playwright, axe-core, openapi-typescript) are not shipped.',
  'Charts: TradingView Lightweight Charts™, Copyright (c) TradingView, Inc. https://www.tradingview.com/',
  '',
];
const missing = [];
const upstream = JSON.parse(readFileSync('licenses/sources.json', 'utf8'));
for (const dir of dirs) {
  const pkg = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'));
  const id = `${pkg.name}@${pkg.version}`;
  if (seen.has(id)) continue;
  seen.add(id);
  const file = readdirSync(dir).find((f) => /^(licen[cs]e|copying)(\.|$)/i.test(f));
  let text = file ? readFileSync(join(dir, file), 'utf8').trim() : null;
  if (!text && upstream[id]) {
    const local = readFileSync(join('licenses', `${pkg.name}-${pkg.version}.LICENSE`));
    if (createHash('sha256').update(local).digest('hex') !== upstream[id].sha256) throw new Error(`License hash mismatch: ${id}`);
    text = local.toString('utf8').trim() + `\n\nUpstream license source: ${upstream[id].url}`;
  }
  if (!text) missing.push(id);
  parts.push('='.repeat(78), `${id}  —  ${pkg.license ?? 'UNKNOWN'}`, pkg.homepage ?? (typeof pkg.repository === 'string' ? pkg.repository : pkg.repository?.url ?? ''), '');
  parts.push(text ?? `No license file in the package; package.json declares ${pkg.license}. Upstream: ${pkg.author?.name ?? pkg.author ?? ''}`, '');
}
const allowed = /^(MIT|ISC|Apache-2\.0|OFL-1\.1|BSD-2-Clause|BSD-3-Clause)$/;
const bad = [...seen].filter((id) => {
  const dir = dirs.find((d) => existsSync(join(d, 'package.json')) && id.startsWith(JSON.parse(readFileSync(join(d, 'package.json'), 'utf8')).name + '@'));
  return dir && !allowed.test(JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8')).license ?? '');
});
if (bad.length) {
  console.error(`Giấy phép ngoài danh sách cho phép: ${bad.join(', ')}`);
  process.exit(1);
}
if (missing.length) throw new Error(`Missing license text: ${missing.join(', ')}`);
writeFileSync('public/NOTICE.txt', parts.join('\n') + '\n', 'utf8');
writeFileSync('../NOTICE', parts.join('\n') + '\n', 'utf8');
console.log(`NOTICE: ${seen.size} gói (${[...seen].join(', ')})${missing.length ? `; thiếu file LICENSE: ${missing.join(', ')}` : ''}`);
