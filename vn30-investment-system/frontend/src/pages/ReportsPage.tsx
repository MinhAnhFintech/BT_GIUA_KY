import { useState } from 'react';
import { api, ApiError, type JobAccepted, type ReportsPage as Reports } from '../api/client';
import { Empty, ErrorState, FinishedJobs, JobProgress, Loading, Pager, TableWrap } from '../components/ui';
import { dateTime } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

export function ReportsPage() {
  const { active, finished, track } = useJobs();
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<ApiError>();
  const done = finished.filter((j) => j.kind === 'report').length;
  const reports = useApi(() => api.get<Reports>('/api/reports', { limit: 20, offset }), `${offset}:${done}`);
  const running = active.find((j) => j.kind === 'report');
  return (
    <>
      <h1>Báo cáo PDF</h1>
      <p className="lead">
        Báo cáo tạo từ một lần chạy đã lưu (cùng dữ liệu, cấu hình và hash), có ghi chú điểm không phải xác suất tăng giá. Báo cáo chứa dữ liệu VCI:
        chỉ dùng nội bộ.
      </p>
      <section className="card">
        <button
          type="button"
          className="btn btn-primary"
          disabled={Boolean(running)}
          onClick={async () => {
            setError(undefined);
            try {
              track(await api.post<JobAccepted>('/api/reports/summary', {}));
            } catch (e) {
              setError(e as ApiError);
            }
          }}
        >
          Tạo báo cáo tổng hợp (lần chạy mới nhất)
        </button>
        <p className="small muted">
          Báo cáo từng mã: mở mã ở <Link to="/rankings">Xếp hạng</Link> rồi bấm "Tạo báo cáo PDF".
        </p>
        {running && <JobProgress job={running} />}
        <FinishedJobs kinds={['report']} />
        {error && <ErrorState error={error} title="Không tạo được báo cáo" />}
      </section>
      <section className="card" aria-labelledby="list-title">
        <h2 id="list-title">Đã tạo</h2>
        {reports.status === 'loading' && <Loading />}
        {reports.status === 'error' && <ErrorState error={reports.error} onRetry={reports.reload} />}
        {reports.status === 'ok' &&
          (reports.data.items.length === 0 ? (
            <Empty title="Chưa có báo cáo" />
          ) : (
            <>
              <TableWrap label="Danh sách báo cáo">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Tạo lúc</th>
                      <th scope="col">Loại</th>
                      <th scope="col">Mã</th>
                      <th scope="col">Lần chạy</th>
                      <th scope="col">SHA-256</th>
                      <th scope="col">Tải về</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reports.data.items.map((r) => (
                      <tr key={r.report_id}>
                        <th scope="row">{dateTime(r.created_at)}</th>
                        <td>{r.kind === 'stock' ? 'Từng mã' : 'Tổng hợp'}</td>
                        <td>{r.symbol ?? '—'}</td>
                        <td>
                          <code>{r.run_id?.slice(0, 8) ?? '—'}</code>
                        </td>
                        <td>
                          <code>{r.file_sha256.slice(0, 12)}</code>
                        </td>
                        <td>
                          <a href={r.download_url}>PDF</a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableWrap>
              <Pager page={reports.data.page} onChange={setOffset} />
            </>
          ))}
      </section>
      <p><Link to="/documents">Mở trang Tài liệu doanh nghiệp</Link></p>
    </>
  );
}
