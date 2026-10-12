import { defineConfig, devices } from '@playwright/test';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// real: the research server (CHAY_UNG_DUNG.cmd, 127.0.0.1:8000) on VCI data. Its
//       screenshots contain VCI data and stay in the git-ignored e2e-artifacts/.
// demo: a second server on 8001 in SYNTHETIC mode with throw-away databases.
const demoDir = join(tmpdir(), 'vn30-e2e');
const python = process.env.VN30_PYTHON ?? join(process.env.USERPROFILE ?? process.env.HOME ?? '', '.venv', 'Scripts', 'python.exe');

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'e2e-artifacts/test-output',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [['list']],
  use: { trace: 'off', screenshot: 'off', locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' },
  projects: [
    { name: 'real', testMatch: /real\.spec\.ts/, use: { ...devices['Desktop Chrome'], baseURL: process.env.VN30_E2E_REAL_URL ?? 'http://127.0.0.1:8000' } },
    { name: 'demo', testMatch: /demo\.spec\.ts/, use: { ...devices['Desktop Chrome'], baseURL: 'http://127.0.0.1:8001' } },
  ],
  webServer: {
    command: `"${python}" -m scripts.e2e_demo_seed "${join(demoDir, 'demo.sqlite3')}" && "${python}" -m backend.app.api --port 8001`,
    cwd: '..',
    url: 'http://127.0.0.1:8001/api/health',
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      VN30_DATA_MODE: 'demo',
      VN30_DEMO_DB_PATH: join(demoDir, 'demo.sqlite3'),
      VN30_DB_PATH: join(demoDir, 'not-research.sqlite3'),
      PYTHONIOENCODING: 'utf-8',
    },
  },
});
