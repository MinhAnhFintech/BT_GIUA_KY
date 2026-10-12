// Fails when src/api/schema.d.ts is not what openapi-typescript generates from
// openapi.json (which backend tests pin to the live API): types cannot drift.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dir = mkdtempSync(join(tmpdir(), 'vn30-types-'));
const out = join(dir, 'schema.d.ts');
try {
  execFileSync(process.execPath, ['node_modules/openapi-typescript/bin/cli.js', 'openapi.json', '-o', out], { stdio: 'pipe' });
  const fresh = readFileSync(out, 'utf8').replace(/\r\n/g, '\n');
  const committed = readFileSync('src/api/schema.d.ts', 'utf8').replace(/\r\n/g, '\n');
  if (fresh !== committed) {
    console.error('src/api/schema.d.ts lệch openapi.json: chạy npm run gen:api');
    process.exit(1);
  }
  console.log('API types khớp openapi.json');
} finally {
  rmSync(dir, { recursive: true, force: true });
}
