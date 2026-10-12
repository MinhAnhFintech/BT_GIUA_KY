import { useState, type FormEvent } from 'react';
import { api, ApiError, type BacktestRequest, type JobAccepted, type JobResult } from '../api/client';
import { useConfig } from '../components/Layout';
import { Empty, ErrorState, FinishedJobs, JobProgress, JobStatusBadge, Loading } from '../components/ui';
import { isNum, num } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { useApi } from '../lib/useApi';

/** Generic, faithful rendering of what the backtest job returned (stage 7 defines it). */
function Result({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) return <span className="muted">—</span>;
  if (isNum(value)) return <>{num(value, 4)}</>;
  if (typeof value !== 'object') return <>{String(value)}</>;
  if (Array.isArray(value)) {
    if (value.length > 25) return <span className="muted">{value.length} phần tử</span>;
    return (
      <ul className="plain">
        {value.map((v, i) => (
          <li key={i}>
            <Result value={v} depth={depth + 1} />
          </li>
        ))}
      </ul>
    );
  }
  if (depth > 3) return <span className="muted">…</span>;
  return (
    <dl className="kv small">
      {Object.entries(value as Record<string, unknown>).map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>
            <Result value={v} depth={depth + 1} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function LastResult({ id }: { id: string }) {
  const { track, active, finished } = useJobs();
  const [error, setError] = useState<ApiError>();
  const job = useApi(() => api.get<JobResult>(`/api/backtests/${id}`), id);
  if (job.status === 'loading') return <Loading />;
  if (job.status === 'error') return <ErrorState error={job.error} onRetry={job.reload} />;
  const result = (job.data.result ?? {}) as Record<string, unknown>;
  const pdf = finished.find(j => j.kind === 'report' && (j.result as Record<string, unknown>)?.kind === 'backtest');
  const pdfUrl = (pdf?.result as Record<string, unknown>)?.download_url;
  return (
    <section className="card" aria-labelledby="bt-result">
      <h2 id="bt-result">
        Kết quả backtest <JobStatusBadge status={job.data.status} />
      </h2>
      {job.data.error && <p className="warn-text"><code className="code">{job.data.error}</code></p>}
      <Result value={job.data.result} />
      {typeof result.backtest_run_id === 'string' && <button className="btn" disabled={active.some(j => j.kind === 'report')} onClick={async () => {
        try { track(await api.post<JobAccepted>(`/api/backtests/${result.backtest_run_id}/report`)); }
        catch (e) { setError(e as ApiError); }
      }}>Xuất PDF backtest</button>}
      {typeof pdfUrl === 'string' && <a className="btn" href={pdfUrl}>Tải PDF backtest</a>}
      {error && <ErrorState error={error} />}
    </section>
  );
}

export function BacktestPage() {
  const config = useConfig();
  const { active, finished, track } = useJobs();
  const [error, setError] = useState<ApiError>();
  const [form, setForm] = useState<BacktestRequest>({dataset: 'real'});
  const running = active.find((j) => j.kind === 'backtest');
  const last = finished.find((j) => j.kind === 'backtest');
  const defaults = (config?.backtest ?? {}) as Record<string, unknown>;
  const modes = Object.keys((defaults.modes as Record<string, unknown>) ?? {});
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(undefined);
    try {
      const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v !== '' && v !== undefined));
      track(await api.post<JobAccepted>('/api/backtests', body));
    } catch (e) {
      setError(e as ApiError);
    }
  };
  return (
    <>
      <h1>Backtest</h1>
      <p className="lead">
        Backtest chặt (giai đoạn 7) chỉ dùng rổ VN30 đã xác minh hoặc đúng ngày quan sát, dữ liệu point-in-time và chi phí giao dịch. Thiếu căn cứ thì
        máy chủ từ chối và nêu lý do; giao diện không tự tạo đường vốn. Kết quả quá khứ không bảo đảm tương lai.
      </p>
      <form className="card form" onSubmit={submit}>
        <div className="form-grid">
          <label>
            Dữ liệu kiểm tra
            <select value={form.dataset ?? 'real'} onChange={e => setForm({dataset: e.target.value as 'real' | 'synthetic'})}>
              <option value="real">Dữ liệu thật đã xác minh</option>
              <option value="synthetic">SYNTHETIC — kiểm tra cơ chế</option>
            </select>
          </label>
          {form.dataset === 'synthetic' && <label>
            Quan hệ trong dữ liệu tổng hợp
            <select value={form.relation ?? 'known'} onChange={e => setForm({...form, relation: e.target.value as 'known' | 'random'})}>
              <option value="known">Quan hệ biết trước</option>
              <option value="random">Ngẫu nhiên độc lập</option>
            </select>
          </label>}
          <label>
            Từ ngày
            <input type="date" value={form.start_date ?? ''} onChange={(e) => setForm({ ...form, start_date: e.target.value || undefined })} />
          </label>
          <label>
            Đến ngày
            <input type="date" value={form.end_date ?? ''} onChange={(e) => setForm({ ...form, end_date: e.target.value || undefined })} />
          </label>
          <label>
            Chế độ điểm
            <select value={form.mode ?? ''} onChange={(e) => setForm({ ...form, mode: e.target.value || undefined })}>
              <option value="">Mặc định ({String(defaults.default_mode ?? '—')})</option>
              {modes.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          <label>
            Số mã nắm giữ (top N)
            <input
              type="number"
              min={1}
              max={30}
              placeholder={`Mặc định ${String(defaults.top_n ?? '—')}`}
              value={form.top_n ?? ''}
              onChange={(e) => setForm({ ...form, top_n: e.target.value ? Number(e.target.value) : undefined })}
            />
          </label>
        </div>
        <p className="small muted">Phí, thuế, trượt giá, kỳ tái cân bằng: theo cấu hình backtest.yaml (xem trang Dữ liệu &amp; hệ thống).</p>
        <button type="submit" className="btn btn-primary" disabled={Boolean(running)}>
          Chạy backtest
        </button>
        {running && (
          <JobProgress
            job={running}
            onCancel={async () => {
              try {
                await api.post(`/api/jobs/${running.job_id}/cancel`);
              } catch (e) {
                setError(e as ApiError);
              }
            }}
          />
        )}
        <FinishedJobs kinds={['backtest']} />
        {error && <ErrorState error={error} title="Không chạy được backtest" />}
      </form>
      {form.dataset === 'synthetic' && <p className="warn-text" role="status">SYNTHETIC — kiểm tra cơ chế, không phải bằng chứng hiệu quả. Không dùng dữ liệu VCI; không backtest NEWS.</p>}
      {last && <LastResult id={last.job_id} />}
      {!last && !running && <Empty title="Chưa có báo cáo backtest đã kiểm chứng">Engine so sánh FA, TA, FA+TA và bật/tắt chặn biên. Chế độ chặn được chọn từ train đã kết thúc, rồi đánh giá trên test; dữ liệu SYNTHETIC chỉ kiểm tra cơ chế.</Empty>}
    </>
  );
}
