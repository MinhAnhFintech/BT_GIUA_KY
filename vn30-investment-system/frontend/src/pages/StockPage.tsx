import { useState } from 'react';
import { api, ApiError, type Analysis, type JobAccepted, type NewsPage, type Prices } from '../api/client';
import { PriceChart } from '../components/PriceChart';
import { Empty, ErrorState, FinishedJobs, FlagLegend, FlagList, FreshnessPanel, JobProgress, Loading, Pager, Score, SourceTip, StatusBadge, TableWrap } from '../components/ui';
import { MarginCapNote } from './RankingPage';
import { dateTime, day, int, isNum, num, pct, vnd } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { DIRECTIONS, EVENTS, metricLabel, sectorLabel } from '../lib/labels';
import { Link, useLocation } from '../lib/router';
import { useApi } from '../lib/useApi';

type Entry = Record<string, unknown>;
type Part = { score: number | null; status: string; weight: number; reasons: string[]; detail?: Record<string, Entry> };

function value(entry: Entry): string {
  const v = entry.value;
  if (!isNum(v)) return '—';
  if (entry.unit === 'ratio') return pct(v, 1);
  if (entry.unit === 'multiple') return `${num(v, 2)}x`;
  if (entry.unit === 'days') return `${num(v, 0)} ngày`;
  return num(v, 2);
}

function mode(entry: Entry): string {
  if (entry.mode === 'sector_percentile') return `Phân vị trong ngành (${entry.peers} mã)`;
  if (entry.mode === 'absolute+own_history')
    return `Ngưỡng tuyệt đối ${num(entry.absolute_score, 1)} + lịch sử ${entry.history_quarters} quý ${num(entry.own_history_score, 1)}`;
  if (entry.mode === 'absolute') return `Ngưỡng tuyệt đối ${num(entry.absolute_score, 1)}`;
  return '—';
}

function FaTable({ part }: { part: Part }) {
  const detail = part.detail ?? {};
  const summary = (detail._summary ?? {}) as Entry;
  const metrics = Object.entries(detail).filter(([k]) => !k.startsWith('_'));
  return (
    <>
      <p className="small">
        Bộ chỉ tiêu <strong>{String(summary.indicator_set ?? '—')}</strong> cho ngành {sectorLabel(String(summary.sector ?? ''))}:{' '}
        {String(summary.set_reason ?? '')} Số mã cùng ngành trong rổ: {String(summary.peers_in_sector ?? '—')}. Độ phủ trọng số{' '}
        {pct(summary.total_weight_covered, 0)}.
      </p>
      <TableWrap label="Breakdown FA">
        <table className="table">
          <caption className="sr-only">Các chỉ tiêu FA, giá trị, cách chấm và điểm</caption>
          <thead>
            <tr>
              <th scope="col">Chỉ tiêu</th>
              <th scope="col" className="num">Giá trị</th>
              <th scope="col">Kỳ</th>
              <th scope="col">Cách chấm</th>
              <th scope="col" className="num">Điểm</th>
              <th scope="col" className="num">Điểm trước chặn</th>
              <th scope="col" className="num">Trọng số</th>
              <th scope="col" className="num">Đóng góp</th>
            </tr>
          </thead>
          <tbody>
            {metrics.map(([metric, entry]) => {
              const cap = entry.margin_cap as Entry | undefined;
              return (
                <tr key={metric}>
                  <th scope="row">
                    {metricLabel(metric)}{' '}
                    <SourceTip label={`Nguồn và cách tính ${metricLabel(metric)}`}>
                      <span className="tip-line">Nguồn: {String(entry.source ?? '—')}</span>
                      <span className="tip-line">Kỳ {String(entry.period ?? '—')}, giá tại {day(entry.as_of as string)}</span>
                      <span className="tip-line">Công thức: {String(entry.formula ?? '—')}</span>
                      {Array.isArray(entry.inputs) && entry.inputs.length > 0 && <span className="tip-line">Đầu vào: {(entry.inputs as string[]).join('; ')}</span>}
                      <span className="tip-line">Căn cứ ngưỡng: {String(entry.basis ?? '—')}</span>
                      <span className="tip-line">Hướng: {entry.direction === 'lower' ? 'càng thấp càng tốt' : 'càng cao càng tốt'}</span>
                    </SourceTip>
                  </th>
                  <td className="num">{value(entry)}</td>
                  <td>{String(entry.period ?? '—')}</td>
                  <td className="small">{entry.status === 'N/A' ? <span className="warn-text">{String(entry.reason ?? 'Thiếu dữ liệu')}</span> : mode(entry)}</td>
                  <td className="num">
                    <Score value={entry.score as number | null} />
                  </td>
                  <td className={cap ? 'num capped' : 'num muted'}>{cap ? num(cap.uncapped_score, 2) : '—'}</td>
                  <td className="num">{pct(entry.weight, 0)}</td>
                  <td className="num">{num(entry.weighted_contribution, 2)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableWrap>
      {Object.keys((summary.excluded_indicators as Entry) ?? {}).length > 0 && (
        <p className="small muted">
          Chỉ tiêu không dùng cho ngành này:{' '}
          {Object.entries(summary.excluded_indicators as Record<string, string>)
            .map(([k, why]) => `${metricLabel(k)} (${why})`)
            .join('; ')}
        </p>
      )}
    </>
  );
}

function MarginCheck({ check }: { check: Entry }) {
  const signal = (check.signal ?? {}) as Entry;
  const votes = (check.volatile_by_measure ?? {}) as Record<string, boolean>;
  const thresholds = check.threshold as Record<string, number> | number;
  const yes = (v: unknown) => (v === true ? 'có' : v === false ? 'không' : '—');
  return (
    <section className="card" aria-labelledby="margin-title">
      <h3 id="margin-title">Kiểm tra biên lợi nhuận biến động</h3>
      <p className="small">
        Tín hiệu: {metricLabel(String(signal.metric ?? ''))} = {pct(signal.value, 1)}, ở phân vị {num(signal.history_percentile, 0)} của{' '}
        {String(signal.history_quarters ?? '—')} quý trước. Quy tắc:{' '}
        {check.measure === 'vote' ? `biến động khi ít nhất ${check.min_votes}/3 thước đo đạt ngưỡng` : `thước đo ${check.measure}`}; đỉnh khi
        phân vị ≥ {String(check.peak_percentile)}; điểm bị chặn ở {String(check.cap_score)}.
      </p>
      <TableWrap label="Ba thước đo độ biến động">
        <table className="table compact">
          <thead>
            <tr>
              <th scope="col">Thước đo</th>
              <th scope="col" className="num">Giá trị</th>
              <th scope="col" className="num">Ngưỡng</th>
              <th scope="col">Biến động?</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">CV</th>
              <td className="num">{num(signal.history_cv, 3)}</td>
              <td className="num">{typeof thresholds === 'object' ? num(thresholds.cv, 2) : '—'}</td>
              <td>{yes(votes.cv)}</td>
            </tr>
            <tr>
              <th scope="row">Độ lệch chuẩn (điểm %)</th>
              <td className="num">{isNum(signal.history_std_pp) ? num(signal.history_std_pp * 100, 2) : '—'}</td>
              <td className="num">{typeof thresholds === 'object' ? num(thresholds.std_pp * 100, 1) : '—'}</td>
              <td>{yes(votes.std_pp)}</td>
            </tr>
            <tr>
              <th scope="row">MAD (điểm %)</th>
              <td className="num">{isNum(signal.history_mad_pp) ? num(signal.history_mad_pp * 100, 2) : '—'}</td>
              <td className="num">{typeof thresholds === 'object' ? num(thresholds.mad_pp * 100, 1) : '—'}</td>
              <td>{yes(votes.mad_pp)}</td>
            </tr>
          </tbody>
        </table>
      </TableWrap>
      <p className="small">
        Kết luận: biến động <strong>{yes(check.volatile)}</strong> ({String(check.votes ?? '—')}/3 phiếu), đỉnh <strong>{yes(check.peak)}</strong>
        {check.peak && check.enabled ? ' → các chỉ tiêu dễ đẹp giả bị chặn ở 50.' : '.'} {String(check.validation ?? '')}
      </p>
      {typeof signal.note === 'string' && <p className="small muted">{signal.note}</p>}
    </section>
  );
}

function TaTable({ part, source, knownAt }: { part: Part; source?: string; knownAt: string }) {
  const detail = part.detail ?? {};
  const summary = (detail._summary ?? {}) as Entry;
  return (
    <>
      <p className="small">
        {String(summary.sessions ?? '—')} phiên đã biết, phiên cuối {day(summary.last_session as string)}; giá trị giao dịch bình quân 20 phiên{' '}
        {vnd(summary.liquidity_vnd)} (chỉ gắn cờ, không chấm điểm).
      </p>
      <TableWrap label="Breakdown TA">
        <table className="table">
          <caption className="sr-only">Các chỉ báo TA, giá trị và điểm</caption>
          <thead>
            <tr>
              <th scope="col">Chỉ báo</th>
              <th scope="col" className="num">Giá trị</th>
              <th scope="col" className="num">Điểm</th>
              <th scope="col" className="num">Trọng số</th>
              <th scope="col" className="num">Đóng góp</th>
              <th scope="col">Phiên tối thiểu / thiếu</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(detail)
              .filter(([k]) => !k.startsWith('_'))
              .map(([metric, entry]) => (
                <tr key={metric}>
                  <th scope="row">{metricLabel(metric)} <SourceTip label={`Nguồn chỉ báo ${metricLabel(metric)}`}><span className="tip-line">Nguồn: {source ?? 'Chưa ghi nhận'}</span><span className="tip-line">Phiên: {day(summary.last_session as string)}; mốc cắt: {dateTime(knownAt)}</span><span className="tip-line">Tính từ OHLCV thật bằng tham số chỉ báo của cấu hình đã lưu.</span></SourceTip></th>
                  <td className="num">{num(entry.raw, 4)}</td>
                  <td className="num">
                    <Score value={entry.score as number | null} />
                  </td>
                  <td className="num">{pct(entry.weight, 0)}</td>
                  <td className="num">{num(entry.weighted_contribution, 2)}</td>
                  <td className="small">
                    {String(entry.min_sessions ?? '—')} / {String(entry.gap_sessions ?? '—')}
                    {typeof entry.reason === 'string' && <span className="warn-text"> · {entry.reason}</span>}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </TableWrap>
    </>
  );
}

function News({ symbol, runId }: { symbol: string; runId: string }) {
  const [offset, setOffset] = useState(0);
  const news = useApi(() => api.get<NewsPage>(`/api/stocks/${symbol}/news`, { run_id: runId, limit: 20, offset }), `${symbol}:${runId}:${offset}`);
  if (news.status === 'loading') return <Loading label="Đang tải tin…" />;
  if (news.status === 'error') return <ErrorState error={news.error} onRetry={news.reload} />;
  const data = news.data;
  return (
    <>
      <p className="small">
        Cửa sổ {data.window_days} ngày · {int(data.counts.analyzed)} tin phân tích, {int(data.counts.eligible)} tin được tính (
        {int(data.counts.eligible_with_tone)} có giọng điệu), {int(data.counts.ineligible)} tin không đủ điều kiện, {int(data.counts.with_link)}{' '}
        tin có link. NEWS: <Score value={data.score} /> <StatusBadge status={data.status} />
      </p>
      {data.reasons.length > 0 && <p className="small warn-text">{data.reasons.join('; ')}</p>}
      {data.items.length === 0 ? (
        <Empty title="Không có tin trong cửa sổ">
          <FlagList flags={data.flags} />
        </Empty>
      ) : (
        <ol className="news">
          {data.items.map((item, index) => (
            <li key={`${item.record_id ?? 'x'}-${index}`} className={item.eligible ? '' : 'ineligible'}>
              <div className="news-head">
                <time dateTime={item.published_at}>{dateTime(item.published_at)}</time>
                <span className="badge badge-info">{EVENTS[item.event_type] ?? item.event_type}</span>
                <span className={`badge badge-${item.direction === 'positive' ? 'ok' : item.direction === 'negative' ? 'risk' : 'neutral'}`}>
                  {DIRECTIONS[item.direction] ?? item.direction}
                </span>
              </div>
              {/* External text: rendered as plain text by React, never as HTML. */}
              <p className="news-title">{item.title}</p>
              {item.normalized_title && (
                // Still external text (expanded abbreviations): plain text, excluded from wording checks.
                <p className="small muted news-title">Quy tắc từ khóa đọc (đã mở rộng viết tắt): {item.normalized_title}</p>
              )}
              <p className="small muted">
                Điểm tin {num(item.sentiment_score, 0)} · độ tin cậy {num(item.confidence, 2)} · trọng số {num(item.weight, 3)} ·{' '}
                {item.eligible ? 'được tính' : `không tính: ${item.reason}`}
                {item.matched_terms && Object.values(item.matched_terms).some((t) => t.length) && (
                  <> · từ khóa: {Object.values(item.matched_terms).flat().join(', ')}</>
                )}{' '}
                ·{' '}
                {item.url && /^https?:\/\//.test(item.url) ? (
                  <a href={item.url} target="_blank" rel="noopener noreferrer nofollow">
                    Mở bài gốc
                  </a>
                ) : (
                  <span>{item.link_note ?? 'Nguồn không cung cấp link bài'}</span>
                )}
                {item.record_id !== null && <> · bản ghi #{item.record_id}</>}
              </p>
            </li>
          ))}
        </ol>
      )}
      <Pager page={data.page} onChange={setOffset} />
    </>
  );
}

function ReportButton({ symbol, runId }: { symbol: string; runId: string }) {
  const { track, active } = useJobs();
  const [error, setError] = useState<ApiError>();
  const running = active.find((j) => j.kind === 'report');
  return (
    <div className="actions">
      <button
        type="button"
        className="btn"
        disabled={Boolean(running)}
        onClick={async () => {
          setError(undefined);
          try {
            track(await api.post<JobAccepted>(`/api/reports/stock/${symbol}`, { run_id: runId }));
          } catch (e) {
            setError(e as ApiError);
          }
        }}
      >
        Tạo báo cáo PDF cho {symbol}
      </button>
      {running && <JobProgress job={running} />}
      <FinishedJobs kinds={['report']} />
      {error && <ErrorState error={error} title="Không tạo được báo cáo" />}
      <p className="small muted">
        File PDF xem ở trang <Link to="/reports">Báo cáo PDF</Link>.
      </p>
    </div>
  );
}

export function StockPage({ symbol }: { symbol: string }) {
  const { query } = useLocation();
  const runParam = query.get('run') ?? undefined;
  const analysis = useApi(() => api.get<Analysis>(`/api/stocks/${symbol}/analysis`, { run_id: runParam }), `${symbol}:${runParam}`);
  const runId = analysis.status === 'ok' ? analysis.data.run_id : undefined;
  const prices = useApi(
    () => (runId ? api.get<Prices>(`/api/stocks/${symbol}/prices`, { run_id: runId, indicators: true }) : new Promise<Prices>(() => undefined)),
    `${symbol}:${runId}`,
  );

  if (analysis.status === 'loading') return <Loading />;
  if (analysis.status === 'error')
    return (
      <>
        <h1>{symbol}</h1>
        <ErrorState error={analysis.error} onRetry={analysis.reload} />
        <p>
          <Link to="/rankings">← Về bảng xếp hạng</Link>
        </p>
      </>
    );
  const a = analysis.data;
  const parts = a.breakdown as unknown as Record<'FA' | 'TA' | 'NEWS', Part>;
  const faSummary = (parts.FA?.detail?._summary ?? {}) as Entry;
  const capped = a.total_score_before_margin_cap !== null && a.total_score_before_margin_cap !== undefined && a.total_score_before_margin_cap !== a.total_score;
  return (
    <>
      <p>
        <Link to={runParam ? `/rankings?run=${runParam}` : '/rankings'}>← Bảng xếp hạng</Link>
      </p>
      <h1>
        {a.symbol} <span className="muted h1-sub">{sectorLabel(a.sector)}</span> <StatusBadge status={a.status} />
      </h1>
      <section className="scores" aria-label="Điểm tổng hợp">
        <div className="score-card main">
          <span className="score-label">S (sau chặn)</span>
          <span className="score-value">
            <Score value={a.total_score} />
          </span>
        </div>
        <div className={capped ? 'score-card capped' : 'score-card'}>
          <span className="score-label">S trước chặn</span>
          <span className="score-value">
            <Score value={a.total_score_before_margin_cap} />
          </span>
        </div>
        <div className="score-card">
          <span className="score-label">FA sau chặn (trước chặn)</span>
          <span className="score-value">
            <Score value={a.fa_score} /> <span className="small muted">({num(a.fa_score_before_margin_cap, 2)})</span>
          </span>
        </div>
        <div className="score-card">
          <span className="score-label">TA</span>
          <span className="score-value">
            <Score value={a.ta_score} />
          </span>
        </div>
        <div className="score-card">
          <span className="score-label">NEWS</span>
          <span className="score-value">
            <Score value={a.news_score} />
          </span>
        </div>
        <div className="score-card">
          <span className="score-label">Độ đủ dữ liệu</span>
          <span className="score-value">{num(a.data_completeness, 0)}%</span>
        </div>
      </section>
      {capped && <MarginCapNote />}
      {a.reasons.length > 0 && (
        <ul className="reasons-box">
          {a.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      <section className="card" aria-labelledby="flags-title">
        <h2 id="flags-title">Cờ cảnh báo</h2>
        <FlagList flags={a.flags} />
        <FlagLegend only={a.flags} />
      </section>
      <FreshnessPanel freshness={a.data_freshness} />
      <section className="card" aria-labelledby="chart-title">
        <h2 id="chart-title">Giá, MA, khối lượng, RSI, MACD</h2>
        {a.last_price && (
          <p className="small">
            Giá đóng cửa phiên {day((a.last_price as Entry).session as string)}: {num((a.last_price as Entry).close, 2)} {String((a.last_price as Entry).unit ?? '')}
          </p>
        )}
        {prices.status === 'loading' && <Loading label="Đang tải giá…" />}
        {prices.status === 'error' && <ErrorState error={prices.error} onRetry={prices.reload} />}
        {prices.status === 'ok' && <PriceChart prices={prices.data} />}
      </section>
      <section className="card" aria-labelledby="fa-title">
        <h2 id="fa-title">
          FA: <Score value={parts.FA?.score} /> <StatusBadge status={parts.FA?.status ?? 'INSUFFICIENT_DATA'} />
        </h2>
        {parts.FA?.reasons?.length > 0 && <p className="small warn-text">{parts.FA.reasons.join('; ')}</p>}
        {parts.FA?.detail ? <FaTable part={parts.FA} /> : <Empty title="Không có chi tiết FA" />}
      </section>
      {Boolean(faSummary.margin_check) && <MarginCheck check={faSummary.margin_check as Entry} />}
      <section className="card" aria-labelledby="ta-title">
        <h2 id="ta-title">
          TA: <Score value={parts.TA?.score} /> <StatusBadge status={parts.TA?.status ?? 'INSUFFICIENT_DATA'} />
        </h2>
        {parts.TA?.reasons?.length > 0 && <p className="small warn-text">{parts.TA.reasons.join('; ')}</p>}
        {parts.TA?.detail ? <TaTable part={parts.TA} knownAt={a.known_at} source={typeof a.provenance.source === 'string' ? a.provenance.source : undefined} /> : <Empty title="Không có chi tiết TA" />}
      </section>
      <section className="card" aria-labelledby="news-title">
        <h2 id="news-title">Tin tức và điểm từng tin</h2>
        <p className="small muted">
          Phân loại theo quy tắc từ khóa; độ tin cậy là quy ước của quy tắc, không phải xác suất thống kê. NEWS hiện gần như không phân biệt các
          mã (xem METHODOLOGY.md).
        </p>
        <News symbol={a.symbol} runId={a.run_id} />
      </section>
      <section className="card" aria-labelledby="trace-title">
        <h2 id="trace-title">Truy vết và báo cáo</h2>
        <dl className="kv small">
          <div>
            <dt>Lần chạy</dt>
            <dd>
              <code>{a.run_id}</code>
            </dd>
          </div>
          <div>
            <dt>Cấu hình / dữ liệu</dt>
            <dd>
              <code>{a.config_hash.slice(0, 12)}</code> / <code>{a.data_hash.slice(0, 12)}</code>
            </dd>
          </div>
          {Object.entries(a.provenance as Record<string, Entry>)
            .filter(([, v]) => v && typeof v === 'object' && 'count' in v)
            .map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>
                  {int(v.count)} bản ghi · sha256 <code>{String(v.sha256 ?? '').slice(0, 12)}</code>
                </dd>
              </div>
            ))}
        </dl>
        <ReportButton symbol={a.symbol} runId={a.run_id} />
      </section>
    </>
  );
}
