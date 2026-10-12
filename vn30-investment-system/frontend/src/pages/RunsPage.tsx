import { useState } from 'react';
import { api, type RunsPage as Runs, type Sensitivity } from '../api/client';
import { Empty, ErrorState, JobStatusBadge, Loading, Pager, TableWrap } from '../components/ui';
import { dateTime, day, num, pct, shortHash } from '../lib/format';
import { Link, navigate, useLocation } from '../lib/router';
import { useApi } from '../lib/useApi';

type SetInfo = { weights: Record<string, number>; spearman_vs_base: number | null; top5_overlap: number; top10_overlap: number; max_rank_shift: number };
type StockInfo = { ranks: Record<string, number | null>; max_shift: number | null; stability: string };

function SensitivityView({ runId }: { runId: string }) {
  const data = useApi(() => api.get<Sensitivity>(`/api/runs/${runId}/sensitivity`), runId);
  if (data.status === 'loading') return <Loading />;
  if (data.status === 'error') return <ErrorState error={data.error} onRetry={data.reload} />;
  const sets = data.data.sets as Record<string, SetInfo>;
  const stocks = data.data.per_stock as Record<string, StockInfo>;
  const names = Object.keys(sets);
  return (
    <section className="card" aria-labelledby="sens-title">
      <h2 id="sens-title">Độ nhạy trọng số · lần chạy ngày {day(data.data.as_of_date)}</h2>
      <p className="small muted">{data.data.note}</p>
      <TableWrap label="Các bộ trọng số">
        <table className="table compact">
          <thead>
            <tr>
              <th scope="col">Bộ trọng số</th>
              <th scope="col">FA / TA / NEWS</th>
              <th scope="col" className="num">Spearman so với gốc</th>
              <th scope="col" className="num">Top 5 trùng</th>
              <th scope="col" className="num">Top 10 trùng</th>
              <th scope="col" className="num">Dịch hạng lớn nhất</th>
            </tr>
          </thead>
          <tbody>
            {names.map((name) => (
              <tr key={name}>
                <th scope="row">
                  {name}
                  {name === data.data.base ? ' (gốc)' : ''}
                </th>
                <td>
                  {pct(sets[name].weights.FA, 0)} / {pct(sets[name].weights.TA, 0)} / {pct(sets[name].weights.NEWS, 0)}
                </td>
                <td className="num">{num(sets[name].spearman_vs_base, 3)}</td>
                <td className="num">{sets[name].top5_overlap}/5</td>
                <td className="num">{sets[name].top10_overlap}/10</td>
                <td className="num">{sets[name].max_rank_shift}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>
      <TableWrap label="Hạng của từng mã theo bộ trọng số">
        <table className="table compact">
          <thead>
            <tr>
              <th scope="col">Mã</th>
              {names.map((n) => (
                <th key={n} scope="col" className="num">
                  {n}
                </th>
              ))}
              <th scope="col" className="num">Dịch tối đa</th>
              <th scope="col">Đánh giá</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(stocks).map(([symbol, info]) => (
              <tr key={symbol}>
                <th scope="row">
                  <Link to={`/stocks/${symbol}?run=${runId}`}>{symbol}</Link>
                </th>
                {names.map((n) => (
                  <td key={n} className="num">
                    {info.ranks[n] ?? '—'}
                  </td>
                ))}
                <td className="num">{info.max_shift ?? '—'}</td>
                <td>{info.stability}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>
    </section>
  );
}

export function RunsPage() {
  const { query } = useLocation();
  const selected = query.get('run');
  const [offset, setOffset] = useState(0);
  const runs = useApi(() => api.get<Runs>('/api/runs', { limit: 20, offset }), String(offset));
  return (
    <>
      <h1>Lần chạy phân tích &amp; độ nhạy</h1>
      <p className="lead">Mỗi lần chạy lưu cấu hình, hash dữ liệu và kết quả; chọn một lần chạy để xem xếp hạng hoặc độ nhạy trọng số.</p>
      {runs.status === 'loading' && <Loading />}
      {runs.status === 'error' && <ErrorState error={runs.error} onRetry={runs.reload} />}
      {runs.status === 'ok' &&
        (runs.data.items.length === 0 ? (
          <Empty title="Chưa có lần chạy nào">
            <Link to="/vn30">Chạy phân tích</Link>
          </Empty>
        ) : (
          <section className="card">
            <TableWrap label="Danh sách lần chạy">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Ngày phân tích</th>
                    <th scope="col">Trạng thái</th>
                    <th scope="col">Bắt đầu</th>
                    <th scope="col" className="num">Bảng chính / phụ</th>
                    <th scope="col">Cấu hình</th>
                    <th scope="col">Kết quả</th>
                    <th scope="col">Xem</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.data.items.map((run) => (
                    <tr key={run.run_id} aria-current={run.run_id === selected ? 'true' : undefined}>
                      <th scope="row">{day(run.as_of_date)}</th>
                      <td>
                        <JobStatusBadge status={run.status} />
                        {run.format === 'legacy' && <span className="badge badge-warn">Định dạng cũ</span>}
                      </td>
                      <td>{dateTime(run.created_at)}</td>
                      <td className="num">
                        {run.main} / {run.secondary}
                      </td>
                      <td>
                        <code>{shortHash(run.config_hash, 8)}</code>
                      </td>
                      <td>
                        <code>{shortHash(run.result_hash, 8)}</code>
                      </td>
                      <td>
                        {run.status === 'completed' && run.format === 'v3' ? (
                          <span className="row-actions">
                            <Link to={`/rankings?run=${run.run_id}`}>Xếp hạng</Link>
                            <button type="button" className="btn btn-ghost btn-small" onClick={() => navigate(`/runs?run=${run.run_id}`)}>
                              Độ nhạy
                            </button>
                          </span>
                        ) : run.format === 'legacy' ? (
                          <span className="small muted">Lưu trước giai đoạn 3, không đọc lại được</span>
                        ) : (
                          <span className="small muted">Không có kết quả</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
            <Pager page={runs.data.page} onChange={setOffset} />
          </section>
        ))}
      {selected && <SensitivityView runId={selected} />}
    </>
  );
}
