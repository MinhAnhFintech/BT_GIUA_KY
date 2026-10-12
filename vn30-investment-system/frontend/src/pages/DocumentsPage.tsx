// Company documents (stage 5): Zenodo annual-report index + manual upload, FTS5 search with
// page numbers, verbatim summaries. Document text is external content: rendered as plain text.
import { useEffect, useState, type FormEvent } from 'react';
import {
  api,
  ApiError,
  type DocumentCoverage,
  type DocumentInfo,
  type DocumentList,
  type DocumentPage,
  type DocumentSummary,
  type JobAccepted,
} from '../api/client';
import { Empty, ErrorState, FinishedJobs, FlagList, JobProgress, Loading, Pager, TableWrap } from '../components/ui';
import { dateTime, day, int, MISSING, shortHash } from '../lib/format';
import { useJobs } from '../lib/jobs';
import { useApi } from '../lib/useApi';

type Filters = { symbol?: string; type?: string; year?: number; q?: string };

const TEXT_STATUS: Record<string, string> = {
  EXTRACTED: 'Đã trích xuất chữ',
  PARTIAL_TEXT: 'Một số trang chưa trích xuất',
  NO_TEXT_LAYER: 'Chưa trích xuất (bản scan, cần OCR)',
  OCR_DONE: 'Đã trích xuất (có OCR)',
};

function mb(bytes: number): string {
  return `${(bytes / 1024 / 1024).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} MB`;
}

export function DocumentsPage() {
  const jobs = useJobs();
  const [version, setVersion] = useState(0);
  const coverage = useApi(() => api.get<DocumentCoverage>('/api/documents/coverage'), `coverage-${version}`);
  const [form, setForm] = useState<Filters>({});
  const [filters, setFilters] = useState<Filters>({});
  const [offset, setOffset] = useState(0);
  const listing = useApi(
    () => api.get<DocumentList>('/api/documents', { ...filters, limit: 20, offset }),
    JSON.stringify([filters, offset, version]),
  );
  const [actionError, setActionError] = useState<ApiError>();
  const running = jobs.active.find((j) => j.kind === 'documents');
  const finishedDocs = jobs.finished.filter((j) => j.kind === 'documents').length;

  // A finished document job changes coverage and the stored list: read them again.
  useEffect(() => setVersion((v) => v + 1), [finishedDocs]);

  const start = async (path: string, body?: unknown) => {
    setActionError(undefined);
    try {
      jobs.track(await api.post<JobAccepted>(path, body));
    } catch (error) {
      setActionError(error as ApiError);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setOffset(0);
    setFilters({ ...form, q: form.q?.trim() || undefined });
  };

  return (
    <>
      <h1>Tài liệu doanh nghiệp</h1>
      <p className="lead">
        Báo cáo thường niên từ chỉ mục Zenodo (tải từng tệp khi cần, kiểm tra SHA-256) và tài liệu bạn tải lên. Tìm toàn văn có số trang; tóm tắt là
        câu trích nguyên văn kèm trang, không có nguồn thì ghi “không tìm thấy”. Tài liệu không dùng để chấm điểm.
      </p>

      {running && <JobProgress job={running} onCancel={() => api.post(`/api/jobs/${running.job_id}/cancel`).then(jobs.refreshNow)} />}
      <FinishedJobs kinds={['documents']} />
      {actionError && <ErrorState error={actionError} title="Không bắt đầu được tác vụ tài liệu" />}

      <section className="card" aria-labelledby="src-title">
        <div className="card-head">
          <h2 id="src-title">Nguồn, giấy phép và độ phủ</h2>
          <button type="button" className="btn" disabled={Boolean(running)} onClick={() => start('/api/documents/catalog/refresh')}>
            Cập nhật chỉ mục Zenodo
          </button>
        </div>
        {coverage.status === 'loading' && <Loading label="Đang đọc độ phủ tài liệu…" />}
        {coverage.status === 'error' && <ErrorState error={coverage.error} onRetry={coverage.reload} />}
        {coverage.status === 'ok' && <CoveragePanel data={coverage.data} busy={Boolean(running)} onFetch={(ids) => start('/api/documents/fetch', { catalog_ids: ids })} />}
      </section>

      <section className="card" aria-labelledby="search-title">
        <h2 id="search-title">Tra cứu</h2>
        <form className="form" onSubmit={submit}>
          <div className="form-grid">
            <label>
              Mã cổ phiếu
              <input maxLength={5} value={form.symbol ?? ''} onChange={(e) => setForm({ ...form, symbol: e.target.value.toUpperCase() || undefined })} />
            </label>
            <label>
              Năm tài chính
              <input type="number" min={1990} max={2100} value={form.year ?? ''} onChange={(e) => setForm({ ...form, year: e.target.value ? Number(e.target.value) : undefined })} />
            </label>
            <label>
              Loại tài liệu
              <select value={form.type ?? ''} onChange={(e) => setForm({ ...form, type: e.target.value || undefined })}>
                <option value="">Tất cả</option>
                {coverage.status === 'ok' &&
                  Object.entries(coverage.data.types).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Nội dung (không cần dấu thanh)
              <input value={form.q ?? ''} maxLength={200} onChange={(e) => setForm({ ...form, q: e.target.value || undefined })} />
            </label>
          </div>
          <button type="submit" className="btn btn-primary">
            Tra cứu tài liệu
          </button>
        </form>
        {listing.status === 'loading' && <Loading label="Đang tra cứu…" />}
        {listing.status === 'error' && <ErrorState error={listing.error} onRetry={listing.reload} />}
        {listing.status === 'ok' && <Results data={listing.data} onPage={setOffset} />}
      </section>

      <UploadForm symbols={coverage.status === 'ok' ? coverage.data.rows.map((r) => r.symbol) : []} types={coverage.status === 'ok' ? coverage.data.types : {}} onDone={() => setVersion((v) => v + 1)} />
    </>
  );
}

function CoveragePanel({ data, busy, onFetch }: { data: DocumentCoverage; busy: boolean; onFetch: (ids: number[]) => void }) {
  const [year, setYear] = useState<Record<string, number>>({});
  return (
    <>
      <TableWrap label="Độ phủ tài liệu theo mã">
        <table>
          <thead>
            <tr>
              <th scope="col">Mã</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Năm có trong chỉ mục</th>
              <th scope="col">Đã lưu</th>
              <th scope="col">Tải báo cáo thường niên</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => {
              const pending = row.catalog.filter((c) => c.stored_document_id === null);
              const chosen = year[row.symbol] ?? pending[0]?.catalog_id;
              return (
                <tr key={row.symbol}>
                  <th scope="row">{row.symbol}</th>
                  <td>{row.status === 'CHUA_CO' ? <span className="badge badge-neutral">chưa có</span> : <span className="badge badge-ok">có tài liệu</span>}</td>
                  <td className="small">
                    {row.catalog.length === 0
                      ? 'chưa có'
                      : row.catalog.map((c) => (
                          <span key={c.catalog_id} title={c.note ?? undefined} className={c.stored_document_id ? 'badge badge-ok' : c.note ? 'badge badge-risk' : 'badge badge-neutral'}>
                            {c.fiscal_year ?? MISSING}
                          </span>
                        ))}
                  </td>
                  <td>{row.stored ? int(row.stored) : 'chưa có'}</td>
                  <td>
                    {pending.length === 0 ? (
                      <span className="small muted">{row.catalog.length ? 'đã lưu đủ' : MISSING}</span>
                    ) : (
                      <span className="row-actions">
                        <label className="sr-only" htmlFor={`year-${row.symbol}`}>
                          Năm cần tải của {row.symbol}
                        </label>
                        <select id={`year-${row.symbol}`} value={chosen} onChange={(e) => setYear({ ...year, [row.symbol]: Number(e.target.value) })}>
                          {pending.map((c) => (
                            <option key={c.catalog_id} value={c.catalog_id}>
                              {c.fiscal_year} · {mb(c.size_bytes)}
                              {c.note ? ' · mã dùng lại' : ''}
                            </option>
                          ))}
                        </select>
                        <button type="button" className="btn btn-small" disabled={busy || chosen === undefined} onClick={() => chosen !== undefined && onFetch([chosen])}>
                          Tải
                        </button>
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableWrap>
    </>
  );
}

function Results({ data, onPage }: { data: DocumentList; onPage: (offset: number) => void }) {
  return (
    <>
      {data.hits !== null && data.hits !== undefined && (
        <section aria-labelledby="hits-title">
          <h3 id="hits-title">Kết quả tìm “{data.filters.q as string}”: {int(data.hits_total ?? 0)} trang khớp</h3>
          {data.hits.length === 0 ? (
            <Empty title="Không tìm thấy">{data.not_found_message}</Empty>
          ) : (
            <ol className="news">
              {data.hits.map((hit) => (
                <li key={`${hit.document_id}-${hit.page}`}>
                  <div className="news-head">
                    <strong>{hit.symbol}</strong> <span className="badge badge-info">trang {hit.page}</span> <span className="small muted">{hit.title}</span>
                  </div>
                  {/* External text: plain text segments, matches highlighted with <mark>. */}
                  <p className="news-title">
                    {hit.snippet.map((part, i) => (part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>))}
                  </p>
                  <p className="small">
                    <a href={`/api/documents/${hit.document_id}/file#page=${hit.page}`} target="_blank" rel="noopener noreferrer">
                      Mở PDF tại trang {hit.page}
                    </a>
                  </p>
                </li>
              ))}
            </ol>
          )}
          <Pager page={data.page} onChange={onPage} />
        </section>
      )}
      <h3>Tài liệu đã lưu ({int(data.documents.length)}{data.hits ? '' : ` / ${int(data.page.total)}`})</h3>
      {data.documents.length === 0 ? (
        <Empty title="Chưa có tài liệu">Tải báo cáo thường niên từ bảng độ phủ hoặc tải tệp PDF lên ở cuối trang.</Empty>
      ) : (
        data.documents.map((doc) => <DocumentCard key={doc.id} doc={doc} />)
      )}
      {!data.hits && <Pager page={data.page} onChange={onPage} />}
    </>
  );
}

function DocumentCard({ doc }: { doc: DocumentInfo }) {
  const [topic, setTopic] = useState('ket_qua_kinh_doanh');
  const [summary, setSummary] = useState<DocumentSummary | ApiError>();
  const [pageNo, setPageNo] = useState(1);
  const [pageText, setPageText] = useState<DocumentPage | ApiError>();
  const summarize = async () => {
    try {
      setSummary(await api.get<DocumentSummary>(`/api/documents/${doc.id}/summary`, { topic }));
    } catch (error) {
      setSummary(error as ApiError);
    }
  };
  const readPage = async () => {
    try {
      setPageText(await api.get<DocumentPage>(`/api/documents/${doc.id}/pages/${pageNo}`));
    } catch (error) {
      setPageText(error as ApiError);
    }
  };
  return (
    <article className="card doc">
      <div className="card-head">
        <h4>{doc.title}</h4>
        <a className="btn btn-small" href={doc.download_url} target="_blank" rel="noopener noreferrer">
          Xem / tải PDF
        </a>
      </div>
      <p className="small">
        {doc.symbol} · {doc.doc_type_label} · {doc.period ?? doc.fiscal_year ?? MISSING} · {int(doc.pages)} trang · {mb(doc.size_bytes)} ·{' '}
        {TEXT_STATUS[doc.text_status] ?? doc.text_status} ({int(doc.text_pages)} trang có chữ{doc.ocr_pages ? `, ${int(doc.ocr_pages)} trang OCR` : ''})
      </p>
      <p className="small muted">
        Nguồn: {doc.source}
        {doc.source_url && <> · {doc.source_url}</>} · giấy phép: {doc.license} · ngày có hiệu lực: {doc.available_at ? day(doc.available_at) : MISSING}
        {doc.publication_inferred && ' (suy luận)'} · tệp {doc.file_name} · SHA-256 {shortHash(doc.sha256)}
      </p>
      <FlagList flags={doc.flags} />
      <div className="row-actions">
        <label>
          Tóm tắt theo chủ đề{' '}
          <select value={topic} onChange={(e) => setTopic(e.target.value)}>
            <option value="ket_qua_kinh_doanh">Kết quả kinh doanh</option>
            <option value="co_tuc">Cổ tức</option>
            <option value="ke_hoach">Kế hoạch năm tới</option>
            <option value="rui_ro">Rủi ro</option>
            <option value="quan_tri">Quản trị, nhân sự</option>
          </select>
        </label>
        <button type="button" className="btn btn-small" onClick={summarize}>
          Trích câu kèm trang
        </button>
        <label>
          Trang{' '}
          <input type="number" min={1} max={doc.pages} value={pageNo} onChange={(e) => setPageNo(Number(e.target.value) || 1)} style={{ width: '5rem' }} />
        </label>
        <button type="button" className="btn btn-small" onClick={readPage}>
          Xem chữ trang
        </button>
      </div>
      {summary instanceof ApiError && <ErrorState error={summary} />}
      {summary && !(summary instanceof ApiError) && (
        <div className="summary" aria-live="polite">
          <p className="small">
            <strong>{summary.message}</strong> · {summary.method}
          </p>
          {summary.found && (
            <ul>
              {summary.sentences.map((s, i) => (
                <li key={i}>
                  <span className="news-title">“{s.text}”</span>{' '}
                  <a href={`${doc.download_url}#page=${s.page}`} target="_blank" rel="noopener noreferrer">
                    (trang {s.page})
                  </a>
                </li>
              ))}
            </ul>
          )}
          <p className="small muted">Trích dẫn: {summary.citation}</p>
        </div>
      )}
      {pageText instanceof ApiError && <ErrorState error={pageText} />}
      {pageText && !(pageText instanceof ApiError) && (
        <div className="page-text">
          <p className="small muted">
            {pageText.citation} · cách lấy chữ: {pageText.method === 'none' ? 'chưa trích xuất (cần OCR)' : pageText.method}
          </p>
          <pre className="news-title">{pageText.text || 'Trang không có chữ trích xuất được.'}</pre>
        </div>
      )}
    </article>
  );
}

function UploadForm({ symbols, types, onDone }: { symbols: string[]; types: Record<string, string>; onDone: () => void }) {
  const [state, setState] = useState<{ ok?: DocumentInfo; error?: ApiError; busy?: boolean }>({});
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    for (const [key, value] of [...form.entries()]) if (value === '') form.delete(key);
    setState({ busy: true });
    try {
      const ok = await api.upload<DocumentInfo>('/api/documents/upload', form);
      setState({ ok });
      onDone();
    } catch (error) {
      setState({ error: error as ApiError });
    }
  };
  return (
    <section className="card" aria-labelledby="upload-title">
      <h2 id="upload-title">Tải tài liệu lên (thủ công)</h2>
      <p className="small">
        Chỉ PDF, tối đa 150 MB. Hãy chỉ tải tài liệu bạn có quyền sử dụng (ví dụ BCTC, công bố thông tin công khai) và ghi link nguồn. Tệp trùng nội dung
        (cùng SHA-256) được lưu một lần.
      </p>
      <form className="form" onSubmit={submit}>
        <div className="form-grid">
          <label>
            Tệp PDF
            <input name="file" type="file" accept="application/pdf,.pdf" required />
          </label>
          <label>
            Mã
            <select name="symbol" required defaultValue="">
              <option value="" disabled>
                Chọn mã
              </option>
              {symbols.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Loại
            <select name="doc_type" required defaultValue="financial_statement_quarter">
              {Object.entries(types).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Năm tài chính
            <input name="fiscal_year" type="number" min={1990} max={2100} />
          </label>
          <label>
            Kỳ (2026-Q2, 2026-H1…)
            <input name="period" pattern="\d{4}(-Q[1-4]|-H[12])?" />
          </label>
          <label>
            Ngày công bố
            <input name="published_at" type="date" />
          </label>
          <label>
            Link nguồn
            <input name="source_url" type="url" placeholder="https://" />
          </label>
        </div>
        <button type="submit" className="btn btn-primary" disabled={state.busy}>
          {state.busy ? 'Đang tải lên và trích xuất…' : 'Tải lên'}
        </button>
      </form>
      {state.error && <ErrorState error={state.error} title="Không lưu được tài liệu" />}
      {state.ok && (
        <p role="status">
          Đã lưu “{state.ok.title}”: {int(state.ok.pages)} trang, {TEXT_STATUS[state.ok.text_status] ?? state.ok.text_status}.
        </p>
      )}
    </section>
  );
}
