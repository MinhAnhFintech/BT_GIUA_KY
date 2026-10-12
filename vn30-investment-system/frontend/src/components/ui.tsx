import { useEffect, useId, useState, type ReactNode } from 'react';
import { ApiError, type JobInfo } from '../api/client';
import { day, dateTime, duration, MISSING, num } from '../lib/format';
import { eta, useJobs } from '../lib/jobs';
import { BASIS, flagInfo, FLAGS, JOB_KIND, JOB_STATUS, STATUS } from '../lib/labels';
import type { Freshness } from '../api/client';

export function Loading({ label = 'Đang tải dữ liệu từ máy chủ…' }: { label?: string }) {
  return (
    <div className="state state-loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  );
}

/** Error state: always the envelope code and message from the server. */
export function ErrorState({ error, onRetry, title }: { error: ApiError; onRetry?: () => void; title?: string }) {
  return (
    <div className="state state-error" role="alert">
      <strong>{title ?? 'Không tải được dữ liệu'}</strong>
      <p>
        <code className="code">{error.code}</code> {error.message}
      </p>
      {error.details !== undefined && error.details !== null && <Details value={error.details} />}
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          Thử lại
        </button>
      )}
    </div>
  );
}

function Details({ value }: { value: unknown }) {
  if (typeof value === 'string') return <p className="muted">{value}</p>;
  if (typeof value !== 'object' || value === null) return null;
  const entries = Object.entries(value as Record<string, unknown>).filter(([, v]) => v !== null && v !== undefined);
  if (!entries.length) return null;
  return (
    <dl className="kv small">
      {entries.slice(0, 6).map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state state-empty">
      <strong>{title}</strong>
      {children && <div>{children}</div>}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone = status === 'COMPLETE' ? 'ok' : status === 'PARTIAL_ANALYSIS' ? 'warn' : 'risk';
  return <span className={`badge badge-${tone}`}>{STATUS[status] ?? status}</span>;
}

export function JobStatusBadge({ status }: { status: string }) {
  const tone =
    status === 'completed' ? 'ok' : status === 'failed' ? 'risk' : status === 'running' || status === 'pending' ? 'info' : 'warn';
  return <span className={`badge badge-${tone}`}>{JOB_STATUS[status] ?? status}</span>;
}

/** Accessible tooltip: a focusable button whose description is the source/formula text. */
export function SourceTip({ children, label = 'Nguồn và cách tính' }: { children: ReactNode; label?: string }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <span className="tip" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        className="tip-button"
        aria-label={label}
        aria-describedby={id}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
      >
        i
      </button>
      <span role="tooltip" id={id} className={open ? 'tip-body open' : 'tip-body'}>
        {children}
      </span>
    </span>
  );
}

export function FlagList({ flags }: { flags: string[] }) {
  if (!flags.length) return <span className="muted">Không có</span>;
  return (
    <ul className="flags">
      {flags.map((flag) => {
        const info = flagInfo(flag);
        return (
          <li key={flag}>
            <span className={`flag flag-${info.tone}`} title={`${info.label}: ${info.meaning}`}>
              {info.label}
              {info.detail ? ` (${info.detail})` : ''}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function FlagLegend({ only }: { only?: string[] }) {
  const codes = only ? [...new Set(only.map((f) => f.split(':')[0]))] : Object.keys(FLAGS);
  if (!codes.length) return null;
  return (
    <details className="legend">
      <summary>Chú giải cờ cảnh báo</summary>
      <dl>
        {codes.map((code) => {
          const info = flagInfo(code);
          return (
            <div key={code}>
              <dt>
                <span className={`flag flag-${info.tone}`}>{info.label}</span> <code className="code">{code}</code>
              </dt>
              <dd>{info.meaning}</dd>
            </div>
          );
        })}
      </dl>
    </details>
  );
}

/** Data freshness and the latest price session versus the analysis date. */
export function FreshnessPanel({ freshness, membership }: { freshness: Freshness; membership?: { basis: string; day: string; source: string } | null }) {
  const stale = freshness.price_session_latest !== null && freshness.price_session_latest !== freshness.as_of_date;
  return (
    <section className="freshness" aria-label="Độ mới dữ liệu">
      <p className={stale ? 'price-note warn' : 'price-note'}>
        <strong>{freshness.price_note}</strong>
      </p>
      <dl className="kv">
        <div>
          <dt>Ngày phân tích</dt>
          <dd>{day(freshness.as_of_date)}</dd>
        </div>
        <div>
          <dt>Mốc cắt dữ liệu</dt>
          <dd>{dateTime(freshness.known_at)}</dd>
        </div>
        <div>
          <dt>Phiên giá mới nhất / cũ nhất</dt>
          <dd>
            {day(freshness.price_session_latest)} / {day(freshness.price_session_oldest)}
          </dd>
        </div>
        <div>
          <dt>Kỳ BCTC mới nhất / cũ nhất</dt>
          <dd>
            {day(freshness.financial_period_latest)} / {day(freshness.financial_period_oldest)}
          </dd>
        </div>
        <div>
          <dt>Kiểm tra tin gần nhất</dt>
          <dd>{dateTime(freshness.news_checked_latest)}</dd>
        </div>
        {membership !== undefined && (
          <div>
            <dt>Rổ VN30</dt>
            <dd>
              {membership ? `${BASIS[membership.basis] ?? membership.basis}, ${day(membership.day)}` : 'Lần chạy cũ: không ghi căn cứ rổ'}
            </dd>
          </div>
        )}
      </dl>
      {freshness.stale_price_symbols.length > 0 && (
        <p className="warn-text">Mã có giá cũ: {freshness.stale_price_symbols.join(', ')}</p>
      )}
    </section>
  );
}

/** Progress of a server job (by id) with an estimate from the observed rate, and cancel. */
export function JobProgress({ job, onCancel }: { job: JobInfo; onCancel?: () => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const progress = job.progress ?? 0;
  const remaining = eta(job, now);
  const elapsed = (now - new Date(job.created_at).getTime()) / 1000;
  return (
    <div className="job" aria-live="polite">
      <div className="job-head">
        <strong>{JOB_KIND[job.kind] ?? job.kind}</strong> <JobStatusBadge status={job.cancel_requested ? 'cancel_requested' : job.status} />
        {job.stage && <span className="muted"> · đang xử lý: {job.stage}</span>}
      </div>
      <div
        className="progress"
        role="progressbar"
        aria-label={`Tiến độ ${JOB_KIND[job.kind] ?? job.kind}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(progress * 100)}
      >
        <span style={{ width: `${Math.max(2, progress * 100)}%` }} />
      </div>
      <p className="small muted">
        {num(progress * 100, 0)}% · đã chạy {duration(elapsed)} ·{' '}
        {remaining === undefined ? 'đang ước lượng thời gian còn lại' : `còn khoảng ${duration(remaining)} (ước lượng theo tốc độ hiện tại)`}
      </p>
      {onCancel && !job.cancel_requested && (
        <button type="button" className="btn btn-ghost" onClick={onCancel}>
          Hủy
        </button>
      )}
    </div>
  );
}

/** Final state of watched jobs: completed, failed, interrupted, cancelled. */
export function FinishedJobs({ kinds }: { kinds?: string[] }) {
  const { finished, dismiss } = useJobs();
  const list = finished.filter((j) => !kinds || kinds.includes(j.kind));
  if (!list.length) return null;
  return (
    <ul className="finished" aria-live="polite">
      {list.map((job) => (
        <li key={job.job_id} className={`finished-${job.status}`}>
          <span>
            {JOB_KIND[job.kind] ?? job.kind}: <JobStatusBadge status={job.status} />
            {job.error && (
              <>
                {' '}
                <code className="code">{job.error}</code>
              </>
            )}
            {job.status === 'interrupted' && ' Máy chủ đã khởi động lại giữa chừng; có thể chạy lại (phần đã xong được giữ).'}
            {job.status === 'cancelled' && ' Đã dừng theo yêu cầu; phần đã xong được giữ.'}
            {job.status === 'failed' && typeof job.result?.error === 'string' && <span> · {job.result.error}</span>}
            {job.finished_at && <span className="muted"> · {dateTime(job.finished_at)}</span>}
          </span>
          <button type="button" className="btn btn-ghost btn-small" onClick={() => dismiss(job.job_id)} aria-label="Ẩn thông báo">
            Ẩn
          </button>
        </li>
      ))}
    </ul>
  );
}

export function TableWrap({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}

export function Pager({ page, onChange }: { page: { limit: number; offset: number; total: number; next_offset: number | null }; onChange: (offset: number) => void }) {
  const from = page.total ? page.offset + 1 : 0;
  const to = Math.min(page.offset + page.limit, page.total);
  return (
    <nav className="pager" aria-label="Phân trang">
      <button type="button" className="btn btn-ghost btn-small" disabled={page.offset === 0} onClick={() => onChange(Math.max(0, page.offset - page.limit))}>
        Trang trước
      </button>
      <span className="small">
        {from}–{to} / {page.total}
      </span>
      <button type="button" className="btn btn-ghost btn-small" disabled={page.next_offset === null} onClick={() => page.next_offset !== null && onChange(page.next_offset)}>
        Trang sau
      </button>
    </nav>
  );
}

export function Score({ value, digits = 2 }: { value: number | null | undefined; digits?: number }) {
  return value === null || value === undefined ? <span className="muted" title="Không có điểm (xem lý do)">{MISSING}</span> : <>{num(value, digits)}</>;
}
