// Static checks on the dashboard source (run by npm run build):
//  * no recommendation wording (Mua/Bán/Buy/Sell/"khuyến nghị mua") — results are
//    percentile language only; "Bán lẻ" (retail) and "không phải khuyến nghị" are allowed;
//  * no HTML injection sinks (external text such as news titles is rendered as text);
//  * no mock / random / sample data and no hard-coded decimal data arrays.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.(tsx?|css)$/.test(name) && !name.endsWith('.d.ts') ? [path] : [];
  });
}

const RULES = [
  { re: /\b(MUA|BÁN|Buy|BUY|Sell|SELL|Strong Buy|Outperform|Underperform)\b/, why: 'ngôn ngữ khuyến nghị' },
  { re: /\b(Mua|Bán)\b(?! lẻ)/, why: 'ngôn ngữ khuyến nghị (Mua/Bán)' },
  { re: /(nên|khuyến nghị|khuyên)\s+(mua|bán|nắm giữ)/i, why: 'ngôn ngữ khuyến nghị' },
  { re: /dangerouslySetInnerHTML|\.innerHTML\s*=|outerHTML|insertAdjacentHTML|document\.write/, why: 'chèn HTML' },
  { re: /Math\.random|faker|\bmock(ed|Data)?\b|sampleData|dummy/i, why: 'dữ liệu giả' },
  { re: /\[\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+/, why: 'mảng số liệu hard-code' },
];

const problems = [];
for (const file of files('src')) {
  readFileSync(file, 'utf8')
    .split(/\r?\n/)
    .forEach((line, index) => {
      if (line.trim().startsWith('//') || line.trim().startsWith('*')) return; // comments
      for (const rule of RULES) {
        if (rule.re.test(line)) problems.push(`${file}:${index + 1}: ${rule.why}: ${line.trim().slice(0, 120)}`);
      }
    });
}
if (problems.length) {
  console.error(problems.join('\n'));
  process.exit(1);
}
console.log(`Kiểm tra văn bản UI: ${files('src').length} file, không vi phạm`);
