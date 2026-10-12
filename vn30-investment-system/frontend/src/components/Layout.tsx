import { createContext, useContext, useState, type ReactNode } from 'react';
import { api, ApiError, type Mode, type AppConfig } from '../api/client';
import { num } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { JOB_KIND } from '../lib/labels';
import { Link, useLocation } from '../lib/router';
import { useApi } from '../lib/useApi';

const ConfigCtx = createContext<AppConfig | undefined>(undefined);
export const useConfig = () => useContext(ConfigCtx);

export const PAGES = [
  { to: '/', label: 'Tổng quan' },
  { to: '/rankings', label: 'Xếp hạng' },
  { to: '/stocks', label: 'Chi tiết mã' },
  { to: '/documents', label: 'Tài liệu' },
  { to: '/backtest', label: 'Backtest' },
  { to: '/reports', label: 'Xuất PDF' },
  { to: '/settings', label: 'Cài đặt & nhật ký' },
];

function active(path: string, to: string): boolean {
  if (to === '/') return path === '/' || path === '/vn30';
  if (to === '/settings') return ['/settings', '/data', '/runs'].includes(path);
  return path.startsWith(to);
}

function ModeSwitch({ mode }: { mode: 'real' | 'demo' | undefined }) {
  const { writerBusy, active } = useJobs();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  if (!mode) return null;
  const target = mode === 'demo' ? 'real' : 'demo';
  return (
    <div className="mode-switch">
      <button
        type="button"
        className={mode === 'demo' ? 'btn btn-demo' : 'btn btn-ghost'}
        disabled={busy || writerBusy || active.length > 0}
        onClick={async () => {
          setBusy(true);
          setError(undefined);
          try {
            await api.post<Mode>('/api/mode', { mode: target });
            window.location.assign('/');
          } catch (e) {
            setError(e as ApiError);
            setBusy(false);
          }
        }}
      >
        {mode === 'demo' ? 'Thoát demo, về dữ liệu nghiên cứu' : 'Bật chế độ demo (SYNTHETIC)'}
      </button>
      {(writerBusy || active.length > 0) && <span className="small muted">Chờ tác vụ hiện tại kết thúc để đổi chế độ.</span>}
      {error && (
        <p className="small error-text" role="alert">
          <code className="code">{error.code}</code> {error.message}
        </p>
      )}
    </div>
  );
}

export function Layout({ children }: { children: ReactNode }) {
  const { path } = useLocation();
  const { health, healthError, active: jobs } = useJobs();
  const config = useApi(() => api.get<AppConfig>('/api/config'), 'config');
  const mode = health?.data_mode;
  return (
    <ConfigCtx.Provider value={config.status === 'ok' ? config.data : undefined}>
      <a className="skip" href="#main">
        Bỏ qua điều hướng
      </a>
      {mode === 'demo' && (
        <div className="demo-banner" role="note">
          CHẾ ĐỘ DEMO · Dữ liệu giả lập SYNTHETIC, mã giả (DMA, DMB…), không phải dữ liệu thị trường.
        </div>
      )}
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 3v18h18" />
              <path d="m19 9-5 5-4-4-3 3" />
            </svg>
          </span>
          <span>
            <strong style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              Phân tích cơ hội đầu tư VN30
              <span className="pulse-indicator" title="Kết nối trực tiếp máy chủ" />
            </strong>
            <span className="brand-sub">
              {config.status === 'ok'
                ? `S = ${Object.entries(config.data.scoring.weights)
                    .map(([name, weight]) => `${num(weight, 2)}·${name}`)
                    .join(' + ')} · `
                : ''}
              công cụ nghiên cứu nội bộ
            </span>
          </span>
        </div>
        <ModeSwitch mode={mode} />
      </header>
      <nav className="nav" aria-label="Trang chính">
        <ul>
          {PAGES.map((page) => (
            <li key={page.to}>
              <Link to={page.to} aria-current={active(path, page.to) ? 'page' : undefined}>
                {page.label}
              </Link>
            </li>
          ))}
        </ul>
        {jobs.length > 0 && (
          <Link to="/vn30" className="nav-jobs" aria-label="Tác vụ đang chạy">
            {jobs.map((j) => `${JOB_KIND[j.kind] ?? j.kind} ${Math.round((j.progress ?? 0) * 100)}%`).join(' · ')}
          </Link>
        )}
      </nav>
      {healthError && (
        <div className="server-down" role="alert">
          Không kết nối được máy chủ: <code className="code">{healthError.code}</code> {healthError.message}
        </div>
      )}
      <main id="main" className="main">
        {children}
      </main>
      <footer className="footer">
        <p>
          <strong>{config.status === 'ok' ? config.data.scoring.disclaimer : 'Công cụ hỗ trợ phân tích, không phải khuyến nghị đầu tư.'}</strong>{' '}
          {config.status === 'ok' ? config.data.scoring.score_meaning : 'Điểm không phải xác suất tăng giá.'}
        </p>
        <p className="small muted">
          {mode === 'demo'
            ? 'Dữ liệu giả lập SYNTHETIC, không liên quan đến công ty niêm yết nào.'
            : mode === 'real' ? 'Dữ liệu nguồn VCI qua vnstock chỉ dùng nội bộ, không phân phối lại.' : 'Đang xác định chế độ dữ liệu từ máy chủ.'}
          {config.status === 'ok' && <> Cấu hình {config.data.config_hash.slice(0, 12)} · {Object.values(config.data.versions).join(' · ')}</>}
          {mode === 'demo' && ' · CHẾ ĐỘ DEMO SYNTHETIC'} · <a href="/NOTICE.txt">Giấy phép phần mềm bên thứ ba</a>
        </p>
      </footer>
    </ConfigCtx.Provider>
  );
}
