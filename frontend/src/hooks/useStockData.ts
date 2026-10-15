import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, type ReportRequest, stockApi } from "@/lib/api";

const MINUTE = 60_000;

export const stockKeys = {
  search: (q: string) => ["stocks", "search", q] as const,
  quotes: (tickers: string[]) => ["stocks", "quotes", [...tickers].sort().join(",")] as const,
  groupQuotes: (group: string) => ["stocks", "quotes", "group", group] as const,
  screener: (group: string) => ["stocks", "screener", group] as const,
  dashboard: (ticker: string) => ["stocks", ticker, "dashboard"] as const,
  history: (ticker: string) => ["stocks", ticker, "history"] as const,
  financials: (ticker: string, period: string) => ["stocks", ticker, "financials", period] as const,
  insights: (ticker: string) => ["stocks", ticker, "insights"] as const,
  documents: (ticker: string) => ["stocks", ticker, "documents"] as const,
  reportTask: (taskId: string) => ["reports", taskId] as const,
};

/** Không thử lại với lỗi nghiệp vụ (mã không tồn tại / chưa có dữ liệu). */
function retryUnlessBusinessError(failureCount: number, error: Error) {
  if (error instanceof ApiError && (error.code === "STOCK_NOT_FOUND" || error.code === "NO_PRICE_DATA")) {
    return false;
  }
  return failureCount < 2;
}

export function useStockSearch(query: string) {
  const q = query.trim();
  return useQuery({
    queryKey: stockKeys.search(q),
    queryFn: () => stockApi.search(q),
    enabled: q.length > 0,
    staleTime: 5 * MINUTE,
    placeholderData: keepPreviousData,
  });
}

export function useDashboard(ticker: string, options?: { pollWhileMissing?: boolean }) {
  return useQuery({
    queryKey: stockKeys.dashboard(ticker),
    queryFn: () => stockApi.dashboard(ticker),
    staleTime: MINUTE,
    retry: retryUnlessBusinessError,
    // Đang đồng bộ một mã mới: hỏi lại mỗi 3 giây tới khi có dữ liệu
    refetchInterval: (query) =>
      options?.pollWhileMissing && query.state.error instanceof ApiError && query.state.error.code === "NO_PRICE_DATA"
        ? 3000
        : false,
  });
}

export function useHistory(ticker: string, enabled = true) {
  return useQuery({
    queryKey: stockKeys.history(ticker),
    queryFn: () => stockApi.history(ticker),
    staleTime: MINUTE,
    enabled,
    retry: retryUnlessBusinessError,
  });
}

export function useFinancials(ticker: string, period: "year" | "quarter", enabled = true) {
  return useQuery({
    queryKey: stockKeys.financials(ticker, period),
    queryFn: () => stockApi.financials(ticker, period),
    staleTime: 10 * MINUTE,
    enabled,
    placeholderData: keepPreviousData,
  });
}

/** Tin tức được cào 4 lần/ngày -> dữ liệu ít đổi, cache 5 phút. */
export function useInsights(ticker: string, enabled = true) {
  return useQuery({
    queryKey: stockKeys.insights(ticker),
    queryFn: () => stockApi.insights(ticker),
    staleTime: 5 * MINUTE,
    enabled,
    retry: retryUnlessBusinessError,
  });
}

/** Kho tài liệu PDF; đang có tài liệu bóc tách (OCR 1-4 phút) thì hỏi lại mỗi 5 giây. */
export function useDocuments(ticker: string) {
  return useQuery({
    queryKey: stockKeys.documents(ticker),
    queryFn: () => stockApi.documents(ticker),
    staleTime: 5 * MINUTE,
    retry: retryUnlessBusinessError,
    refetchInterval: (query) =>
      query.state.data?.items.some((d) => d.status === "PENDING" || d.status === "PROCESSING") ? 5000 : false,
  });
}

export function useMineDocument(ticker: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (documentId: number) => stockApi.mineDocument(ticker, documentId),
    onSuccess: () => client.invalidateQueries({ queryKey: stockKeys.documents(ticker) }),
  });
}

export function useAnalysisTrash(ticker: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ documentId, deleted }: { documentId: number; deleted: boolean }) =>
      stockApi.setAnalysisTrash(ticker, documentId, deleted),
    onSuccess: () => client.invalidateQueries({ queryKey: stockKeys.documents(ticker) }),
  });
}

export function useGenerateReport() {
  return useMutation({ mutationFn: (body: ReportRequest) => stockApi.generateReport(body) });
}

/** Trạng thái task xuất PDF: hỏi lại mỗi 2 giây đến khi COMPLETED / FAILED. */
export function useReportTask(taskId: string | null) {
  return useQuery({
    queryKey: stockKeys.reportTask(taskId ?? ""),
    queryFn: () => stockApi.reportTask(taskId!),
    enabled: !!taskId,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "COMPLETED" || status === "FAILED" ? false : 2000;
    },
    // Tab PDF vừa mở làm trang này chuyển xuống nền; mặc định TanStack Query ngừng polling khi tab ẩn
    // -> phải hỏi tiếp ở nền, nếu không tab PDF sẽ trống mãi
    refetchIntervalInBackground: true,
  });
}

export function useQuotes(tickers: string[]) {
  return useQuery({
    queryKey: stockKeys.quotes(tickers),
    queryFn: () => stockApi.quotes(tickers),
    enabled: tickers.length > 0,
    staleTime: MINUTE,
    placeholderData: keepPreviousData,
  });
}

export function useScreener(group = "VN30") {
  return useQuery({
    queryKey: stockKeys.screener(group),
    queryFn: () => stockApi.screener(group),
    staleTime: 5 * MINUTE,
  });
}

export function useSyncStock(ticker: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => stockApi.syncStock(ticker),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["stocks", ticker] });
    },
  });
}
