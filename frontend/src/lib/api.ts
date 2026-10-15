import axios, { AxiosError } from "axios";

import type { components } from "./api-types";

/** Kiểu dữ liệu sinh tự động từ OpenAPI của backend: `npm run gen:api` */
type Schemas = components["schemas"];
export type HealthStatus = Schemas["HealthStatus"];
export type StockSearchItem = Schemas["StockSearchItem"];
export type StockQuote = Schemas["StockQuote"];
export type ScreenerItem = Schemas["ScreenerItem"];
export type PriceBar = Schemas["PriceBar"];
export type ChartData = Schemas["ChartDataResponse"];
export type Dashboard = Schemas["DashboardResponse"];
export type FinancialPeriod = Schemas["FinancialPeriod"];
export type Signal = Schemas["Signal"];
export type Recommendation = Schemas["Recommendation"];
export type Valuation = Schemas["Valuation"];
export type Piotroski = Schemas["Piotroski"];
export type Insights = Schemas["InsightsResponse"];
export type NewsItem = Schemas["NewsItem"];
export type Keyword = Schemas["Keyword"];
export type AnnualReportInsight = Schemas["AnnualReportInsight"];
export type ThemeInsight = Schemas["ThemeInsight"];
export type ThemeTrendPoint = Schemas["ThemeTrendPoint"];
export type DocumentsData = Schemas["DocumentsResponse"];
export type CompanyDocument = Schemas["DocumentItem"];
export type FinancialAnalysis = Schemas["FinancialAnalysis"];
export type IncomeLine = Schemas["IncomeLine"];
export type ReportRequest = Schemas["ReportRequest"];
export type ReportTask = Schemas["ReportTaskOut"];
export type SentimentLabel = NonNullable<NewsItem["sentiment_label"]>;

export interface StandardResponse<T> {
  success: boolean;
  message: string;
  data: T | null;
}

export const api = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1",
  timeout: 15_000,
});

export type ApiErrorCode = "STOCK_NOT_FOUND" | "NO_PRICE_DATA" | "NETWORK" | "UNKNOWN";

export class ApiError extends Error {
  constructor(
    public code: ApiErrorCode,
    message: string,
    public status?: number,
  ) {
    super(message);
  }
}

function toApiError(error: unknown): ApiError {
  if (error instanceof AxiosError) {
    const detail = error.response?.data?.detail;
    if (detail && typeof detail === "object" && "code" in detail) {
      return new ApiError(detail.code, detail.message, error.response?.status);
    }
    if (!error.response) {
      return new ApiError("NETWORK", "Không kết nối được máy chủ phân tích");
    }
    return new ApiError("UNKNOWN", typeof detail === "string" ? detail : error.message, error.response.status);
  }
  return new ApiError("UNKNOWN", String(error));
}

async function get<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  try {
    const { data } = await api.get<StandardResponse<T>>(url, { params });
    return data.data as T;
  } catch (error) {
    throw toApiError(error);
  }
}

export const stockApi = {
  health: () => get<HealthStatus>("/health"),
  search: (q: string, limit = 8) => get<StockSearchItem[]>("/stocks/search", { q, limit }),
  quotes: (tickers: string[]) => get<StockQuote[]>("/stocks/quotes", { tickers: tickers.join(",") }),
  groupQuotes: (group = "VN30") => get<StockQuote[]>("/stocks/quotes", { group }),
  screener: (group = "VN30") => get<ScreenerItem[]>("/stocks/screener", { group }),
  history: (ticker: string, limit = 2000) => get<ChartData>(`/stocks/${ticker}/history`, { limit, indicators: true }),
  dashboard: (ticker: string) => get<Dashboard>(`/stocks/${ticker}/dashboard`),
  financials: (ticker: string, period: "year" | "quarter") =>
    get<FinancialPeriod[]>(`/stocks/${ticker}/financials`, { period }),
  insights: (ticker: string, days = 90) => get<Insights>(`/stocks/${ticker}/insights`, { days }),
  documents: (ticker: string) => get<DocumentsData>(`/stocks/${ticker}/documents`),
  setAnalysisTrash: async (ticker: string, documentId: number, deleted: boolean) => {
    try {
      const { data } = await api.post<StandardResponse<null>>(
        `/stocks/${ticker}/documents/${documentId}/analysis/${deleted ? "trash" : "restore"}`,
      );
      return data.message;
    } catch (error) {
      throw toApiError(error);
    }
  },
  mineDocument: async (ticker: string, documentId: number) => {
    try {
      const { data } = await api.post<StandardResponse<null>>(`/stocks/${ticker}/documents/${documentId}/mine`);
      return data.message;
    } catch (error) {
      throw toApiError(error);
    }
  },
  generateReport: async (body: ReportRequest) => {
    try {
      const { data } = await api.post<StandardResponse<ReportTask>>("/reports/generate", body);
      return data.data as ReportTask;
    } catch (error) {
      throw toApiError(error);
    }
  },
  reportTask: (taskId: string) => get<ReportTask>(`/reports/tasks/${taskId}`),
  syncStock: async (ticker: string) => {
    try {
      await api.post(`/sync/stocks/${ticker}`);
    } catch (error) {
      throw toApiError(error);
    }
  },
};
