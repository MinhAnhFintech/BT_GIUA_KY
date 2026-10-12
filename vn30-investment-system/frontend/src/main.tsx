// Bundled locally (OFL-1.1, see NOTICE): no font CDN, works offline.
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/600.css';
import './styles.css';
import { StrictMode, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { Layout } from './components/Layout';
import { Empty } from './components/ui';
import { JobsProvider } from './lib/jobs';
import { Link, RouterProvider, useLocation } from './lib/router';
import { BacktestPage } from './pages/BacktestPage';
import { DataPage } from './pages/DataPage';
import { OperationsPage } from './pages/OperationsPage';
import { RankingPage } from './pages/RankingPage';
import { ReportsPage } from './pages/ReportsPage';
import { RunsPage } from './pages/RunsPage';
import { StockPage } from './pages/StockPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { StockSelectionPage } from './pages/StockSelectionPage';

const TITLES: Record<string, string> = {
  '/': 'Tổng quan',
  '/rankings': 'Xếp hạng theo điểm tiêu chí',
  '/stocks': 'Chi tiết mã',
  '/documents': 'Tài liệu doanh nghiệp',
  '/settings': 'Cài đặt & nhật ký',
  '/vn30': 'Rổ VN30 & cập nhật',
  '/runs': 'Lần chạy & độ nhạy',
  '/backtest': 'Backtest',
  '/reports': 'Báo cáo PDF',
  '/data': 'Dữ liệu & hệ thống',
};

function Page() {
  const { path, query } = useLocation();
  const stock = /^\/stocks\/([A-Za-z][A-Za-z0-9]{2,4})\/?$/.exec(path);
  useEffect(() => {
    document.title = `${stock ? `${stock[1].toUpperCase()} · Chi tiết mã` : (TITLES[path] ?? 'Không tìm thấy')} · VN30`;
  }, [path, stock]);
  if (stock) return <StockPage key={stock[1]} symbol={stock[1].toUpperCase()} />;
  switch (path) {
    case '/':
      return query.has('run') ? <RankingPage /> : <OperationsPage heading="Tổng quan" />;
    case '/rankings':
      return <RankingPage />;
    case '/stocks':
      return <StockSelectionPage />;
    case '/documents':
      return <DocumentsPage />;
    case '/settings':
      return <DataPage heading="Cài đặt & nhật ký" />;
    case '/vn30':
      return <OperationsPage />;
    case '/runs':
      return <RunsPage />;
    case '/backtest':
      return <BacktestPage />;
    case '/reports':
      return <ReportsPage />;
    case '/data':
      return <DataPage />;
    default:
      return (
        <Empty title="Không tìm thấy trang">
          <Link to="/">Về bảng xếp hạng</Link>
        </Empty>
      );
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider>
      <JobsProvider>
        <Layout>
          <Page />
        </Layout>
      </JobsProvider>
    </RouterProvider>
  </StrictMode>,
);
