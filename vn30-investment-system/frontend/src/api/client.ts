// Typed access to the local API. Types come from schema.d.ts, generated from the live
// OpenAPI spec (npm run gen:api); nothing here invents or caches numbers.
import type { components } from './schema';

export type Schemas = components['schemas'];
export type AppConfig = Schemas['ConfigResponse'];
export type Health = Schemas['HealthResponse'];
export type Mode = Schemas['ModeResponse'];
export type JobInfo = Schemas['JobInfo'];
export type JobResult = Schemas['JobResult'];
export type JobAccepted = Schemas['JobAccepted'];
export type RunAccepted = Schemas['RunAccepted'];
export type Ranking = Schemas['RankingResponse'];
export type ScoreRow = Schemas['ScoreRow'];
export type Freshness = Schemas['DataFreshness'];
export type Analysis = Schemas['StockAnalysisResponse'];
export type NewsPage = Schemas['NewsResponse'];
export type NewsItem = Schemas['NewsItemOut'];
export type Prices = Schemas['PriceResponse'];
export type Constituents = Schemas['ConstituentsResponse'];
export type RunsPage = Schemas['RunsPage'];
export type RunSummary = Schemas['RunSummary'];
export type Sensitivity = Schemas['SensitivityResponse'];
export type ReportsPage = Schemas['ReportsPage'];
export type LogsPage = Schemas['LogsResponse'];
export type QualityPage = Schemas['QualityResponse'];
export type CancelResponse = Schemas['CancelResponse'];
export type BacktestRequest = Schemas['BacktestRequest'];
export type ChangesImport = Schemas['ChangesImportResponse'];
export type DocumentList = Schemas['DocumentListResponse'];
export type DocumentInfo = Schemas['DocumentOut'];
export type DocumentCoverage = Schemas['DocumentCoverageResponse'];
export type DocumentSummary = Schemas['DocumentSummaryResponse'];
export type DocumentPage = Schemas['DocumentPageResponse'];

/** Every API failure carries the server's envelope code and message (or a network code). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown, type?: string): Promise<T> {
  let response: Response;
  const form = body instanceof FormData; // multipart: the browser sets the boundary header
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined || form ? {} : { 'Content-Type': type ?? 'application/json' },
      body: body === undefined ? undefined : form ? body : type ? (body as string) : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Không kết nối được máy chủ cục bộ (127.0.0.1:8000)');
  }
  const text = await response.text();
  let data: unknown = undefined;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    throw new ApiError(response.status, 'INVALID_RESPONSE', 'Máy chủ trả dữ liệu không phải JSON');
  }
  if (!response.ok) {
    const envelope = (data as { error?: { code?: string; message?: string; details?: unknown } })?.error;
    throw new ApiError(
      response.status,
      envelope?.code ?? `HTTP_${response.status}`,
      envelope?.message ?? 'Lỗi không rõ từ máy chủ',
      envelope?.details,
    );
  }
  return data as T;
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export function withQuery(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>('GET', withQuery(path, query)),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  postCsv: <T>(path: string, csv: string) => request<T>('POST', path, csv, 'text/csv'),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, form),
};
