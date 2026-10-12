import { useMemo, useState } from 'react';
import { api, type Ranking, type ScoreRow } from '../api/client';
import { useConfig } from '../components/Layout';
import { Empty, ErrorState, FlagLegend, FlagList, FreshnessPanel, Loading, Score, SourceTip, StatusBadge, TableWrap } from '../components/ui';
import { dateTime, day, num, pct, shortHash } from '../lib/format';
import { sectorLabel } from '../lib/labels';
import { Link, useLocation } from '../lib/router';
import { useApi } from '../lib/useApi';

function ScoreBar({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) return null;
  return (
    <span className="bar" aria-hidden="true">
      <span style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </span>
  );
}

function RowScore({ row, value, part }: { row: ScoreRow; value: number | null | undefined; part: string }) {
  return <><Score value={value} /> <SourceTip label={`Nguồn điểm ${part} ${row.symbol}`}>
    <span className="tip-line">Nguồn: {row.source ?? 'Lần chạy chưa ghi nguồn, xem chi tiết mã'}</span>
    <span className="tip-line">Ngày phân tích: {day(row.as_of_date)}, phiên giá: {day(row.price_as_of)}</span>
    <span className="tip-line">Kỳ tài chính: {day(row.financials_period)}, mốc cắt tin: {dateTime(row.news_cutoff)}</span>
    <span className="tip-line">Điểm {part} tính bằng cấu hình của lần chạy; chỉ tiêu và nguồn chi tiết nằm ở trang mã.</span>
  </SourceTip></>;
}

function Weights() {
  const weights = useConfig()?.scoring.weights;
  if (!weights) return <>—</>;
  return (
    <>
      {Object.entries(weights)
        .map(([name, weight]) => `${name} ${pct(weight, 0)}`)
        .join(' · ')}
    </>
  );
}

export function MarginCapNote() {
  const rule = useConfig()?.sector_metrics.volatile_margin;
  if (!rule?.enabled) return null;
  return (
    <p className="cap-note" role="note">
      <strong>Chặn đỉnh biên đang bật — chưa kiểm chứng bằng backtest.</strong> Mã có cờ "Chặn đỉnh biên" bị giới
      hạn điểm một số chỉ tiêu FA ở {num(rule.cap_score, 0)}; cột "S trước chặn" và "Hạng trước chặn" cho thấy kết quả nếu không chặn.
      {rule.validation ? ` (${rule.validation})` : ''}
    </p>
  );
}

function MainTable({ rows, runId }: { rows: ScoreRow[]; runId: string }) {
  return (
    <TableWrap label="Bảng xếp hạng chính">
      <table className="table">
        <caption className="sr-only">Bảng xếp hạng chính theo điểm tiêu chí S</caption>
        <thead>
          <tr>
            <th scope="col">Hạng</th>
            <th scope="col">Mã</th>
            <th scope="col">Ngành</th>
            <th scope="col" className="num">FA</th>
            <th scope="col" className="num">TA</th>
            <th scope="col" className="num">NEWS</th>
            <th scope="col" className="num">S</th>
            <th scope="col" className="num">S trước chặn</th>
            <th scope="col" className="num">Hạng trước chặn</th>
            <th scope="col">Nhóm phân vị</th>
            <th scope="col" className="num">Độ đủ dữ liệu</th>
            <th scope="col">Cờ</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const capped = row.total_score_before_margin_cap !== null && row.total_score_before_margin_cap !== row.total_score;
            return (
              <tr key={row.symbol}>
                <td className="num">
                  <span className={`rank-badge ${row.rank === 1 ? 'rank-1' : row.rank === 2 ? 'rank-2' : row.rank === 3 ? 'rank-3' : 'rank-other'}`}>
                    {row.rank}
                  </span>
                </td>
                <th scope="row">
                  <Link to={`/stocks/${row.symbol}?run=${runId}`} className="symbol">
                    {row.symbol}
                  </Link>
                </th>
                <td>{sectorLabel(row.sector)}</td>
                <td className="num">
                  <RowScore row={row} value={row.fa_score} part="FA" />
                </td>
                <td className="num">
                  <RowScore row={row} value={row.ta_score} part="TA" />
                </td>
                <td className="num">
                  <RowScore row={row} value={row.news_score} part="NEWS" />
                </td>
                <td className="num strong">
                  <RowScore row={row} value={row.total_score} part="S" />
                  <ScoreBar value={row.total_score} />
                </td>
                <td className={capped ? 'num capped' : 'num muted'}>
                  <RowScore row={row} value={row.total_score_before_margin_cap} part="S trước chặn" />
                </td>
                <td className={capped ? 'num capped' : 'num muted'}>{row.rank_before_margin_cap ?? '—'}</td>
                <td className="tier">
                  {row.tier ?? '—'}
                  {row.percentile !== null && row.percentile !== undefined && <span className="muted small"> (phân vị {num(row.percentile, 0)})</span>}
                </td>
                <td className="num">{num(row.data_completeness, 0)}%</td>
                <td>
                  <FlagList flags={row.flags ?? []} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableWrap>
  );
}

function SecondaryTable({ rows, runId }: { rows: ScoreRow[]; runId: string }) {
  return (
    <TableWrap label="Bảng phụ: mã chưa đủ điều kiện">
      <table className="table">
        <caption className="sr-only">Mã không vào bảng chính và lý do</caption>
        <thead>
          <tr>
            <th scope="col">Mã</th>
            <th scope="col">Ngành</th>
            <th scope="col">Trạng thái</th>
            <th scope="col" className="num">FA</th>
            <th scope="col" className="num">TA</th>
            <th scope="col" className="num">NEWS</th>
            <th scope="col" className="num">Độ đủ dữ liệu</th>
            <th scope="col">Lý do</th>
            <th scope="col">Cờ</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.symbol}>
              <th scope="row">
                <Link to={`/stocks/${row.symbol}?run=${runId}`} className="symbol">
                  {row.symbol}
                </Link>
              </th>
              <td>{sectorLabel(row.sector)}</td>
              <td>
                <StatusBadge status={row.status} />
              </td>
              <td className="num">
                <Score value={row.fa_score} />
              </td>
              <td className="num">
                <Score value={row.ta_score} />
              </td>
              <td className="num">
                <Score value={row.news_score} />
              </td>
              <td className="num">{num(row.data_completeness, 0)}%</td>
              <td className="reasons">
                <ul>
                  {(row.reasons ?? []).map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </td>
              <td>
                <FlagList flags={row.flags ?? []} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  );
}

export function RankingPage() {
  const { query } = useLocation();
  const runId = query.get('run') ?? undefined;
  const ranking = useApi(() => api.get<Ranking>('/api/rankings', { run_id: runId }), runId ?? 'latest');
  const [sector, setSector] = useState('');
  const [sort, setSort] = useState('rank');
  const [symbol, setSymbol] = useState('');
  const rows = useMemo(
    () => (ranking.status === 'ok' ? ranking.data.main_ranking.filter((r) => (!sector || r.sector === sector) && r.symbol.includes(symbol.toUpperCase())).sort((a,b) => sort==='symbol' ? a.symbol.localeCompare(b.symbol) : sort==='rank' ? a.rank-b.rank : Number(b[sort as keyof ScoreRow] ?? -1)-Number(a[sort as keyof ScoreRow] ?? -1)) : []),
    [ranking, sector, sort, symbol],
  );

  const mainList = ranking.status === 'ok' ? ranking.data.main_ranking : [];
  const top1 = mainList[0];
  const avgScore = mainList.length > 0 ? mainList.reduce((acc, r) => acc + (r.total_score ?? 0), 0) / mainList.length : 0;
  const avgCompleteness = mainList.length > 0 ? mainList.reduce((acc, r) => acc + (r.data_completeness ?? 0), 0) / mainList.length : 0;

  return (
    <>
      <h1>Xếp hạng theo điểm tiêu chí</h1>
      <p className="lead">
        Điểm S đo mức đáp ứng các tiêu chí FA/TA/NEWS đã cấu hình, so trong rổ VN30 tại ngày phân tích. Điểm không phải
        xác suất tăng giá hay lợi suất kỳ vọng, và không phải khuyến nghị.
      </p>
      {ranking.status === 'loading' && <Loading />}
      {ranking.status === 'error' &&
        (ranking.error.code === 'RUN_NOT_FOUND' ? (
          <Empty title="Chưa có kết quả phân tích">
            <p>
              Vào <Link to="/vn30">Rổ VN30 &amp; cập nhật</Link> để cập nhật dữ liệu và chạy phân tích.
            </p>
          </Empty>
        ) : (
          <ErrorState error={ranking.error} onRetry={ranking.reload} />
        ))}
      {ranking.status === 'ok' && (
        <>
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-header">
                <span className="kpi-title">Mã đạt điều kiện</span>
                <span className="kpi-icon" aria-hidden="true">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
                </span>
              </div>
              <div className="kpi-value">{ranking.data.main_ranking.length} mã</div>
              <div className="kpi-footer">
                <span>Rổ so sánh FA ({ranking.data.peer_universe.length} mã)</span>
                <span className="kpi-pill kpi-pill-success">Bảng chính</span>
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span className="kpi-title">Dẫn đầu bảng (Hạng 1)</span>
                <span className="kpi-icon" aria-hidden="true">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="8" r="6"/><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"/></svg>
                </span>
              </div>
              <div className="kpi-value">{top1 ? top1.symbol : '—'}</div>
              <div className="kpi-footer">
                <span>Điểm S: {top1?.total_score !== null && top1?.total_score !== undefined ? num(top1.total_score, 1) : '—'}</span>
                <span className="kpi-pill kpi-pill-info">Top 1</span>
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span className="kpi-title">Điểm S trung bình</span>
                <span className="kpi-icon" aria-hidden="true">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/></svg>
                </span>
              </div>
              <div className="kpi-value">{num(avgScore, 1)}</div>
              <div className="kpi-footer">
                <span>Thang điểm 0 – 100</span>
                <span className="kpi-pill kpi-pill-info">Trung bình</span>
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span className="kpi-title">Độ đủ dữ liệu TB</span>
                <span className="kpi-icon" aria-hidden="true">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>
                </span>
              </div>
              <div className="kpi-value">{num(avgCompleteness, 0)}%</div>
              <div className="kpi-footer">
                <span>Chỉ tiêu tài chính &amp; giá</span>
                <span className="kpi-pill kpi-pill-success">Đầy đủ</span>
              </div>
            </div>
          </div>
          <FreshnessPanel freshness={ranking.data.data_freshness} membership={ranking.data.membership} />
          <section aria-labelledby="main-title" className="card">
            <div className="card-head">
              <h2 id="main-title">Bảng chính ({ranking.data.main_ranking.length} mã)</h2>
              <label className="field-inline">
                Ngành{' '}
                <select value={sector} onChange={(e) => setSector(e.target.value)}>
                  <option value="">Tất cả</option>
                  {Object.keys(ranking.data.by_sector).map((s) => (
                    <option key={s} value={s}>
                      {sectorLabel(s)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <MarginCapNote />
            <div className="form-row"><label>Lọc mã<input value={symbol} onChange={e=>setSymbol(e.target.value)} maxLength={5} /></label><label>Sắp xếp<select value={sort} onChange={e=>setSort(e.target.value)}><option value="rank">Hạng</option><option value="symbol">Mã</option><option value="total_score">S giảm dần</option><option value="fa_score">FA giảm dần</option><option value="ta_score">TA giảm dần</option><option value="news_score">NEWS giảm dần</option></select></label></div>
            {rows.length ? <MainTable rows={rows} runId={ranking.data.run_id} /> : <Empty title="Không có mã nào trong bảng chính" />}
            <FlagLegend only={ranking.data.main_ranking.flatMap((r) => r.flags ?? [])} />
          </section>
          <section aria-labelledby="secondary-title" className="card">
            <h2 id="secondary-title">Bảng phụ: chưa đủ điều kiện xếp hạng ({ranking.data.secondary_ranking.length} mã)</h2>
            <p className="muted small">Thiếu dữ liệu không bị tính là 0 và không phân bổ lại trọng số: mã thiếu thành phần không có điểm S.</p>
            {ranking.data.secondary_ranking.length ? <SecondaryTable rows={ranking.data.secondary_ranking} runId={ranking.data.run_id} /> : <Empty title="Không có mã nào trong bảng phụ" />}
          </section>
          <section className="card trace" aria-label="Truy vết lần chạy">
            <h2>Truy vết</h2>
            <dl className="kv small">
              <div>
                <dt>Lần chạy</dt>
                <dd>
                  <code>{ranking.data.run_id}</code>
                </dd>
              </div>
              <div>
                <dt>Ngày phân tích</dt>
                <dd>{day(ranking.data.as_of_date)}</dd>
              </div>
              <div>
                <dt>Tạo lúc</dt>
                <dd>{dateTime(ranking.data.generated_at)}</dd>
              </div>
              <div>
                <dt>
                  Cấu hình <SourceTip label="Phiên bản cấu hình">{Object.entries(ranking.data.config_versions).map(([k, v]) => `${k}: ${v}`).join(' · ')}</SourceTip>
                </dt>
                <dd>
                  <code>{shortHash(ranking.data.config_hash)}</code>
                </dd>
              </div>
              <div>
                <dt>Hash dữ liệu / kết quả</dt>
                <dd>
                  <code>{shortHash(ranking.data.data_hash)}</code> / <code>{shortHash(ranking.data.result_hash)}</code>
                </dd>
              </div>
              <div>
                <dt>Rổ so sánh FA</dt>
                <dd>{ranking.data.peer_universe.length} mã</dd>
              </div>
              <div>
                <dt>Trọng số</dt>
                <dd>
                  <Weights />
                </dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </>
  );
}
