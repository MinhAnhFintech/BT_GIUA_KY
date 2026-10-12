import { api, type Ranking } from '../api/client';
import { Empty, ErrorState, Loading, StatusBadge } from '../components/ui';
import { sectorLabel } from '../lib/labels';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

export function StockSelectionPage() {
  const result = useApi(() => api.get<Ranking>('/api/rankings'), 'latest');
  return <>
    <h1>Chi tiết mã</h1>
    <p className="lead">Chọn mã từ lần phân tích của máy chủ để xem biểu đồ, breakdown và nguồn dữ liệu.</p>
    {result.status === 'loading' && <Loading />}
    {result.status === 'error' && (result.error.code === 'RUN_NOT_FOUND' ? <Empty title="Chưa có lần phân tích"><Link to="/">Về Tổng quan để chạy phân tích</Link></Empty> : <ErrorState error={result.error} onRetry={result.reload} />)}
    {result.status === 'ok' && <section className="card" aria-label="Danh sách mã đã phân tích"><ul className="plain">{[...result.data.main_ranking, ...result.data.secondary_ranking].sort((a,b) => a.symbol.localeCompare(b.symbol)).map(row => <li key={row.symbol}><Link to={`/stocks/${row.symbol}?run=${result.data.run_id}`} className="symbol">{row.symbol}</Link> · {sectorLabel(row.sector)} · <StatusBadge status={row.status} /></li>)}</ul></section>}
  </>;
}
