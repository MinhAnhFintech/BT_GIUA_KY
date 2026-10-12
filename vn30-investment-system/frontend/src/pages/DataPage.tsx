import { useState } from 'react';
import { api, type LogsPage, type QualityPage } from '../api/client';
import { useConfig } from '../components/Layout';
import { Empty, ErrorState, JobStatusBadge, Loading, Pager, TableWrap } from '../components/ui';
import { dateTime, day, duration, num } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { JOB_KIND } from '../lib/labels';
import { useApi } from '../lib/useApi';
import { Link } from '../lib/router';

function Quality() {
  const [offset, setOffset] = useState(0);
  const [symbol, setSymbol] = useState('');
  const issues = useApi(() => api.get<QualityPage>('/api/data/quality', { symbol: symbol || undefined, limit: 20, offset }), `${symbol}:${offset}`);
  return (
    <section className="card" aria-labelledby="quality-title">
      <h2 id="quality-title">Kiểm tra chất lượng dữ liệu</h2>
      <label className="field-inline">
        Lọc theo mã{' '}
        <input
          value={symbol}
          maxLength={5}
          onChange={(e) => {
            setOffset(0);
            setSymbol(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''));
          }}
          placeholder="VD: FPT"
        />
      </label>
      {issues.status === 'loading' && <Loading />}
      {issues.status === 'error' && <ErrorState error={issues.error} onRetry={issues.reload} />}
      {issues.status === 'ok' &&
        (issues.data.items.length === 0 ? (
          <Empty title="Không có vấn đề nào được ghi nhận" />
        ) : (
          <>
            <TableWrap label="Vấn đề chất lượng dữ liệu">
              <table className="table compact">
                <thead>
                  <tr>
                    <th scope="col">Phát hiện</th>
                    <th scope="col">Mã</th>
                    <th scope="col">Mức</th>
                    <th scope="col">Mã lỗi</th>
                    <th scope="col">Chi tiết</th>
                  </tr>
                </thead>
                <tbody>
                  {issues.data.items.map((issue, i) => (
                    <tr key={`${issue.code}-${issue.symbol}-${i}`}>
                      <th scope="row">{dateTime(issue.detected_at)}</th>
                      <td>{issue.symbol ?? '—'}</td>
                      <td>
                        <span className={`badge badge-${issue.severity === 'HIGH' ? 'risk' : 'warn'}`}>{issue.severity}</span>
                      </td>
                      <td>
                        <code className="code">{issue.code}</code>
                      </td>
                      <td className="small">{issue.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
            <Pager page={issues.data.page} onChange={setOffset} />
          </>
        ))}
    </section>
  );
}

function Logs() {
  const [offset, setOffset] = useState(0);
  const logs = useApi(() => api.get<LogsPage>('/api/logs', { limit: 10, offset, entries: 0 }), String(offset));
  return (
    <section className="card" aria-labelledby="logs-title">
      <h2 id="logs-title">Nhật ký cập nhật và phân tích</h2>
      {logs.status === 'loading' && <Loading />}
      {logs.status === 'error' && <ErrorState error={logs.error} onRetry={logs.reload} />}
      {logs.status === 'ok' &&
        (logs.data.items.length === 0 ? (
          <Empty title="Chưa có nhật ký" />
        ) : (
          <>
            <TableWrap label="Nhật ký">
              <table className="table compact">
                <thead>
                  <tr>
                    <th scope="col">Bắt đầu</th>
                    <th scope="col">Loại</th>
                    <th scope="col">Trạng thái</th>
                    <th scope="col">Ngày dữ liệu</th>
                    <th scope="col" className="num">Số mã</th>
                    <th scope="col" className="num">Tiến độ</th>
                    <th scope="col">Thời gian theo bước</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.data.items.map((log) => (
                    <tr key={log.run_id}>
                      <th scope="row">{dateTime(log.started_at)}</th>
                      <td>{JOB_KIND[log.kind] ?? log.kind}</td>
                      <td>
                        <JobStatusBadge status={log.status} />
                      </td>
                      <td>{day(log.as_of_date)}</td>
                      <td className="num">{log.symbols}</td>
                      <td className="num">{num(log.progress * 100, 0)}%</td>
                      <td className="small">
                        {Object.entries(log.seconds_by_stage)
                          .filter(([, s]) => s >= 1)
                          .sort((a, b) => b[1] - a[1])
                          .slice(0, 4)
                          .map(([stage, s]) => `${stage} ${duration(s)}`)
                          .join(' · ') || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
            <Pager page={logs.data.page} onChange={setOffset} />
          </>
        ))}
    </section>
  );
}

export function DataPage({ heading = 'Dữ liệu & hệ thống' }: { heading?: string }) {
  const { health, active } = useJobs();
  const config = useConfig();
  return (
    <>
      <h1>{heading}</h1>
      <p className="lead">Cấu hình chỉ đọc, phiên bản và nhật ký từ máy chủ. <Link to="/runs">Xem lần chạy và độ nhạy trọng số</Link>.</p>
      {config && <section className="card" aria-labelledby="config-title"><h2 id="config-title">Cấu hình chấm điểm</h2><dl className="kv">{Object.entries(config.scoring.weights).map(([name, weight]) => <div key={name}><dt>Trọng số {name}</dt><dd>{num(weight * 100, 0)}%</dd></div>)}{Object.entries(config.versions).map(([name, version]) => <div key={name}><dt>Phiên bản {name}</dt><dd>{version}</dd></div>)}</dl><p className="small">Thay đổi cấu hình tạo hash và phiên bản riêng; lịch sử lần chạy giữ cấu hình đã sử dụng.</p></section>}
      <section className="card" aria-labelledby="health-title">
        <h2 id="health-title">Trạng thái máy chủ</h2>
        {!health ? (
          <Loading />
        ) : (
          <dl className="kv">
            <div>
              <dt>Chế độ dữ liệu</dt>
              <dd>{health.data_mode === 'demo' ? 'DEMO – SYNTHETIC' : 'Dữ liệu nghiên cứu (VCI, nội bộ)'}</dd>
            </div>
            <div>
              <dt>Kiểm tra lúc</dt>
              <dd>{dateTime(health.generated_at)}</dd>
            </div>
            <div>
              <dt>Khóa API nguồn</dt>
              <dd>{health.api_key_present ? 'Đã cấu hình (.env)' : 'Chưa cấu hình'}</dd>
            </div>
            <div>
              <dt>Tiến trình đang ghi</dt>
              <dd>{health.writer ?? 'Không'}</dd>
            </div>
            <div>
              <dt>Tác vụ đang chạy</dt>
              <dd>{active.length ? active.map((j) => JOB_KIND[j.kind] ?? j.kind).join(', ') : 'Không'}</dd>
            </div>
            <div>
              <dt>Cấu hình</dt>
              <dd>
                <code>{health.config_hash.slice(0, 12)}</code> · {Object.entries(health.config_versions).map(([k, v]) => `${k} ${v}`).join(' · ')}
              </dd>
            </div>
          </dl>
        )}
        {config?.sector_metrics.volatile_margin && (
          <p className="small">
            Quy tắc biên biến động: {config.sector_metrics.volatile_margin.enabled ? 'bật' : 'tắt'},{' '}
            {config.sector_metrics.volatile_margin.measure === 'vote'
              ? `bỏ phiếu ${config.sector_metrics.volatile_margin.min_votes}/3 thước đo`
              : `thước đo ${config.sector_metrics.volatile_margin.measure}`}{' '}
            · {config.sector_metrics.volatile_margin.validation}
          </p>
        )}
      </section>
      <Logs />
      <Quality />
    </>
  );
}
