import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, stockApi } from "@/lib/api";

const MINUTE = 60_000;

export const stockKeys = {
  search: (q: string) => ["stocks", "search", q] as const,
  quotes: (tickers: string[]) => ["stocks", "quotes", [...tickers].sort().join(",")] as const,
  groupQuotes: (group: string) => ["stocks", "quotes", "group", group] as const,
  screener: (group: string) => ["stocks", "screener", group] as const,
  dashboard: (ticker: string) => ["stocks", ticker, "dashboard"] as const,
  history: (ticker: string) => ["stocks", ticker, "history"] as const,
  financials: (ticker: string, period: string) => ["stocks", ticker, "financials", period] as const,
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
