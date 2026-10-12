import { useEffect, useState } from 'react';
import { api, ApiError, type ChangesImport, type Constituents, type JobAccepted, type RunAccepted } from '../api/client';
import { Empty, ErrorState, FinishedJobs, JobProgress, Loading, SourceTip, TableWrap } from '../components/ui';
import { day, todayVN } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { BASIS, sectorLabel } from '../lib/labels';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

function WriterBusyNote() {
  const { health, active } = useJobs();
  const writer = active.find((j) => j.kind === 'refresh' || j.kind === 'vn30_refresh');
  return (
    <p className="busy-note" role="status">
      <code className="code">WRITER_BUSY</code> Đang có tác vụ ghi dữ liệu
      {writer ? ` (${writer.kind === 'refresh' ? 'cập nhật dữ liệu' : 'cập nhật rổ'})` : health?.writer ? ` (tiến trình ${health.writer.split(':')[0]})` : ''}: các nút ghi tạm
      khóa đến khi xong hoặc hủy.
    </p>
  );
}

function RefreshStep() {
  const { active, writerBusy, track, followUpError } = useJobs();
  const [error, setError] = useState<ApiError>();
  const jobs = active.filter((j) => j.kind === 'refresh' || j.kind === 'vn30_refresh');
  return (
    <section className="card step" aria-labelledby="step1">
      <h2 id="step1"><span className="step-num">01</span> Cập nhật dữ liệu &amp; rổ VN30</h2>
      <p className="small">
        Tải giá, tin và kiểm tra kỳ BCTC mới cho các mã của rổ (BCTC chỉ tải lại khi có kỳ mới hoặc nội dung đổi), sau đó tự cập nhật rổ
        VN30 hôm nay. Có thể hủy giữa chừng; phần đã xong được giữ và lần sau tiếp tục.
      </p>
      <button
        type="button"
        className="btn btn-primary"
        disabled={writerBusy}
        onClick={async () => {
          setError(undefined);
          try {
            track(await api.post<JobAccepted>('/api/data/refresh', {}), 'vn30_refresh');
          } catch (e) {
            setError(e as ApiError);
          }
        }}
      >
        Cập nhật dữ liệu &amp; rổ
      </button>
      {writerBusy && <WriterBusyNote />}
      {jobs.map((job) => (
        <JobProgress
          key={job.job_id}
          job={job}
          onCancel={async () => {
            try {
              await api.post(`/api/jobs/${job.job_id}/cancel`);
            } catch (e) {
              setError(e as ApiError);
            }
          }}
        />
      ))}
      <FinishedJobs kinds={['refresh', 'vn30_refresh']} />
      {followUpError && <ErrorState error={followUpError} title="Không tự cập nhật được rổ sau khi tải dữ liệu" />}
      {error && <ErrorState error={error} title="Không bắt đầu được" />}
    </section>
  );
}

function AnalysisStep({ date, setDate, basket }: { date: string; setDate: (d: string) => void; basket: Constituents | undefined }) {
  const { active, track, finished } = useJobs();
  const [error, setError] = useState<ApiError>();
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const members = basket?.members.map((m) => m.symbol) ?? [];
  useEffect(() => setChosen(new Set(members)), [basket]); // eslint-disable-line react-hooks/exhaustive-deps
  const running = active.find((j) => j.kind === 'analysis');
  const done = finished.find((j) => j.kind === 'analysis' && j.status === 'completed');
  const toggle = (symbol: string) =>
    setChosen((set) => {
      const next = new Set(set);
      if (next.has(symbol)) next.delete(symbol);
      else next.add(symbol);
      return next;
    });
  return (
    <section className="card step" aria-labelledby="step2">
      <h2 id="step2"><span className="step-num">02</span> Chạy phân tích</h2>
      <div className="form-row">
        <label>
          Ngày phân tích{' '}
          <input type="date" value={date} max={todayVN()} onChange={(e) => setDate(e.target.value)} />
        </label>
        <span className="small muted">FA luôn so trong cả rổ VN30 của ngày này; chọn 1–30 mã để báo cáo.</span>
      </div>
      {basket?.verified ? (
        <fieldset className="symbols">
          <legend>
            Mã báo cáo ({chosen.size}/{members.length}){' '}
            <button type="button" className="btn btn-ghost btn-small" onClick={() => setChosen(new Set(members))}>
              Chọn tất cả
            </button>{' '}
            <button type="button" className="btn btn-ghost btn-small" onClick={() => setChosen(new Set())}>
              Bỏ chọn
            </button>
          </legend>
          {members.map((symbol) => (
            <label key={symbol} className="check">
              <input type="checkbox" checked={chosen.has(symbol)} onChange={() => toggle(symbol)} /> {symbol}
            </label>
          ))}
        </fieldset>
      ) : (
        <p className="warn-text small">Chưa có rổ VN30 hợp lệ cho ngày này (xem bảng rổ bên dưới).</p>
      )}
      <button
        type="button"
        className="btn btn-primary"
        disabled={Boolean(running) || !basket?.verified || chosen.size === 0}
        onClick={async () => {
          setError(undefined);
          try {
            const symbols = chosen.size === members.length ? undefined : [...chosen].sort();
            track(await api.post<RunAccepted>('/api/runs', { as_of_date: date, symbols }));
          } catch (e) {
            setError(e as ApiError);
          }
        }}
      >
        Chạy phân tích ngày {day(date)}
      </button>
      {running && (
        <JobProgress
          job={running}
          onCancel={async () => {
            try {
              await api.post(`/api/runs/${running.job_id}/cancel`);
            } catch (e) {
              setError(e as ApiError);
            }
          }}
        />
      )}
      <FinishedJobs kinds={['analysis']} />
      {done && (
        <p>
          <Link to={`/rankings?run=${done.job_id}`} className="btn">
            Xem xếp hạng của lần chạy vừa xong
          </Link>
        </p>
      )}
      {error && <ErrorState error={error} title="Không chạy được phân tích" />}
    </section>
  );
}

function ChangesUpload({ onDone }: { onDone: () => void }) {
  const { writerBusy } = useJobs();
  const [result, setResult] = useState<ChangesImport>();
  const [error, setError] = useState<ApiError>();
  return (
    <details className="upload">
      <summary>Nhập vn30_changes.csv (lịch sử thay đổi rổ đã kiểm chứng)</summary>
      <p className="small">
        Cột: period, effective_date, symbol_in, symbol_out, hose_notice_url, verified. File được kiểm tra trước khi ghi; dòng lỗi được báo kèm
        số dòng.
      </p>
      <input
        type="file"
        accept=".csv,text/csv"
        aria-label="Chọn file vn30_changes.csv"
        disabled={writerBusy}
        onChange={async (e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          setError(undefined);
          setResult(undefined);
          try {
            setResult(await api.postCsv<ChangesImport>('/api/vn30/changes', await file.text()));
            onDone();
          } catch (err) {
            setError(err as ApiError);
          }
        }}
      />
      {result && (
        <p className="small" role="status">
          Đã nhập {result.rows} dòng (sha256 {result.sha256.slice(0, 12)}). Lịch sử đã xác minh:{' '}
          {result.coverage.verified_from ? `${day(result.coverage.verified_from)} → ${day(result.coverage.verified_to)}` : 'chưa có'}.
        </p>
      )}
      {error && <ErrorState error={error} title="File không hợp lệ" />}
    </details>
  );
}

function Basket({ data, onReload }: { data: Constituents; onReload: () => void }) {
  const coverage = data.coverage;
  return (
    <section className="card" aria-labelledby="basket-title">
      <h2 id="basket-title">
        Rổ VN30 ngày {day(data.date)}{' '}
        <SourceTip label="Căn cứ rổ">
          <span className="tip-line">Ảnh chụp quan sát: danh sách lấy từ nguồn trong đúng ngày đó, chỉ dùng cho ngày đó.</span>
          <span className="tip-line">Lịch sử đã xác minh: dựng ngược qua vn30_changes.csv (thông báo HOSE).</span>
          <span className="tip-line">Ngày khác: bị từ chối, không suy rổ từ ngày khác.</span>
        </SourceTip>
      </h2>
      {data.verified ? (
        <p>
          <span className="badge badge-ok">{BASIS[data.basis ?? ''] ?? data.basis}</span> {data.members.length} mã
        </p>
      ) : (
        <p className="warn-text" role="status">
          <code className="code">MEMBERSHIP_UNVERIFIED</code> {data.reason}
        </p>
      )}
      {coverage && (
        <dl className="kv small">
          <div>
            <dt>Ngày có ảnh chụp rổ</dt>
            <dd>{coverage.observed_days.map((d) => day(d)).join(', ') || 'chưa có'}</dd>
          </div>
          <div>
            <dt>Lịch sử đã xác minh</dt>
            <dd>{coverage.verified_from ? `${day(coverage.verified_from)} → ${day(coverage.verified_to)}` : 'chưa có (cần vn30_changes.csv)'}</dd>
          </div>
          {coverage.notes.map((note) => (
            <div key={note}>
              <dt>Ghi chú</dt>
              <dd>{note}</dd>
            </div>
          ))}
        </dl>
      )}
      {data.members.length > 0 && (
        <TableWrap label="Thành phần rổ">
          <table className="table compact">
            <thead>
              <tr>
                <th scope="col">Mã</th>
                <th scope="col">Ngành</th>
                <th scope="col">Hiệu lực</th>
                <th scope="col">Nguồn</th>
              </tr>
            </thead>
            <tbody>
              {data.members.map((m) => (
                <tr key={m.symbol}>
                  <th scope="row">{m.symbol}</th>
                  <td>{sectorLabel(m.sector)}</td>
                  <td>
                    {day(m.effective_from)} → {m.effective_to ? day(m.effective_to) : 'nay'}
                  </td>
                  <td className="small">{m.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}
      <ChangesUpload onDone={onReload} />
    </section>
  );
}

export function OperationsPage({ heading = 'Rổ VN30 & cập nhật dữ liệu' }: { heading?: string }) {
  const [date, setDate] = useState(todayVN);
  const { active } = useJobs();
  const writers = active.filter((j) => j.kind === 'vn30_refresh' || j.kind === 'refresh').length;
  const basket = useApi(() => api.get<Constituents>('/api/vn30/constituents', { date }), `${date}:${writers}`);
  const memberCount = basket.status === 'ok' ? basket.data.members.length : 30;

  return (
    <>
      <div className="hero-banner">
        <div className="hero-header">
          <div>
            <h1 className="hero-title">{heading}</h1>
            <p className="hero-desc">
              Hệ thống định lượng rổ VN30 theo chuẩn đa tiêu chí: cơ bản (FA), kỹ thuật (TA) và tin tức (NEWS). Quy trình khép kín: cập nhật dữ liệu và rổ → chạy phân tích → xem xếp hạng.
            </p>
          </div>
          <span className="hero-badge">
            <span className="pulse-indicator" aria-hidden="true" /> Đồng bộ trực tiếp
          </span>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-title">Quy mô phân tích</span>
            <span className="kpi-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="10"/><path d="m4.93 4.93 4.24 4.24"/><path d="m14.83 9.17 4.24-4.24"/><path d="m14.83 14.83 4.24 4.24"/><path d="m9.17 14.83-4.24 4.24"/></svg>
            </span>
          </div>
          <div className="kpi-value">{memberCount} Mã</div>
          <div className="kpi-footer">
            <span>Toàn bộ rổ VN30</span>
            <span className="kpi-pill kpi-pill-info">HOSE</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-title">Mô hình chuẩn hóa S</span>
            <span className="kpi-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>
            </span>
          </div>
          <div className="kpi-value">0 – 100</div>
          <div className="kpi-footer">
            <span>Trọng số 45 · 35 · 20</span>
            <span className="kpi-pill kpi-pill-success">FA · TA · NEWS</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-title">Tiến độ &amp; Trạng thái</span>
            <span className="kpi-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></svg>
            </span>
          </div>
          <div className="kpi-value">{writers > 0 ? 'Đang ghi' : 'Sẵn sàng'}</div>
          <div className="kpi-footer">
            <span>Máy chủ nghiên cứu</span>
            <span className="kpi-pill kpi-pill-success">{writers > 0 ? 'Đang xử lý' : 'Khả dụng'}</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-title">Điều hướng nhanh</span>
            <span className="kpi-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>
            </span>
          </div>
          <div className="kpi-value">
            <Link to="/rankings" style={{ fontSize: '1.25rem', textDecoration: 'none', color: 'var(--brand-2)' }}>Xếp hạng →</Link>
          </div>
          <div className="kpi-footer">
            <span>Bảng phân vị tiêu chí</span>
            <Link to="/documents" className="kpi-pill kpi-pill-info" style={{ textDecoration: 'none' }}>Tài liệu</Link>
          </div>
        </div>
      </div>

      <p><Link to="/rankings">Xem xếp hạng theo điểm tiêu chí</Link> · <Link to="/documents">Tra cứu tài liệu doanh nghiệp</Link></p>
      <p className="lead">Quy trình: cập nhật dữ liệu và rổ → chạy phân tích → xem xếp hạng. Tiến độ đọc từ máy chủ, giữ nguyên khi tải lại trang.</p>
      <RefreshStep />
      <AnalysisStep date={date} setDate={setDate} basket={basket.status === 'ok' ? basket.data : undefined} />
      {basket.status === 'loading' && <Loading />}
      {basket.status === 'error' && <ErrorState error={basket.error} onRetry={basket.reload} />}
      {basket.status === 'ok' && (basket.data.coverage || basket.data.members.length ? <Basket data={basket.data} onReload={basket.reload} /> : <Empty title="Chưa có dữ liệu rổ VN30">Bấm "Cập nhật dữ liệu &amp; rổ".</Empty>)}
    </>
  );
}
