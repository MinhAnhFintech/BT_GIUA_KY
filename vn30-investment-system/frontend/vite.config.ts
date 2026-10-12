import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Production: `npm run build` -> dist/, served by the FastAPI process (one command,
// CHAY_UNG_DUNG.cmd). Development: Vite on 5173 proxies /api to the backend.
export default defineConfig({
  plugins: [react()],
  build: { sourcemap: false, chunkSizeWarningLimit: 700 },
  server: {
    port: 5173,
    proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } },
  },
});
