"use client";

import { Star, X, TrendingUp, TrendingDown, Minus } from "lucide-react";
import Link from "next/link";

import { ChangeText } from "@/components/common/ChangeText";
import { Skeleton } from "@/components/ui/skeleton";
import { useQuotes } from "@/hooks/useStockData";
import { useWatchlist } from "@/hooks/useWatchlist";
import { formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

// Định nghĩa trạng thái khuyến nghị với dải màu tối giản & tinh tế
const STATUS_STYLE = {
  MUA: {
    icon: TrendingUp,
    text: "MUA",
    badge:
      "text-emerald-700 bg-emerald-50 border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950/60 dark:border-emerald-800",
    dot: "bg-emerald-500",
  },
  "NẮM GIỮ": {
    icon: Minus,
    text: "NẮM GIỮ",
    badge:
      "text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-300 dark:bg-amber-950/60 dark:border-amber-800",
    dot: "bg-amber-500",
  },
  BÁN: {
    icon: TrendingDown,
    text: "BÁN",
    badge:
      "text-rose-700 bg-rose-50 border-rose-200 dark:text-rose-300 dark:bg-rose-950/60 dark:border-rose-800",
    dot: "bg-rose-500",
  },
} as const;

export function Watchlist({
  activePath,
  onNavigate,
}: {
  activePath: string | null;
  onNavigate?: () => void;
}) {
  const { tickers, remove } = useWatchlist();
  const { data: quotes, isLoading } = useQuotes(tickers);
  const byTicker = new Map(quotes?.map((q) => [q.ticker, q]));

  return (
    <div className="flex flex-col">
      {/* Tiêu đề phần danh sách theo dõi */}
      <div className="flex items-center justify-between px-2 pb-2 text-[11px] font-bold tracking-wider text-slate-500 dark:text-slate-400 uppercase">
        <span className="flex items-center gap-1.5">
          <Star
            className="size-3.5 fill-amber-400 text-amber-400"
            aria-hidden
          />
          Danh sách theo dõi
        </span>
        <span className="text-[10px] font-bold text-slate-500 px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800">
          {tickers.length}
        </span>
      </div>

      {tickers.length === 0 && (
        <p className="px-2 py-4 text-xs text-slate-400 italic text-center">
          Chưa có mã nào. Bấm ☆ trên trang cổ phiếu để thêm.
        </p>
      )}

      {/* Cấu trúc danh sách phẳng liên tục (dùng divide-y, không tách ô) */}
      <div className="divide-y divide-slate-100 dark:divide-slate-800/80 border-y border-slate-200/80 dark:border-slate-800">
        {tickers.map((ticker) => {
          const q = byTicker.get(ticker);
          const activeRoute = activePath === `/stocks/${ticker}`;

          // Lấy trường action an toàn (tránh lỗi TypeScript TS2339)
          const rawAction = (q as { action?: string })?.action;
          const actionKey =
            (rawAction as keyof typeof STATUS_STYLE) ?? "NẮM GIỮ";
          const status = STATUS_STYLE[actionKey] ?? STATUS_STYLE["NẮM GIỮ"];

          return (
            <div key={ticker} className="group relative">
              <Link
                href={`/stocks/${ticker}`}
                onClick={onNavigate}
                className={cn(
                  "flex items-center justify-between px-2.5 py-2 transition-all duration-200 rounded-xl border border-transparent hover:-translate-y-1 active:translate-y-0 active:scale-95",
                  activeRoute
                    ? "bg-slate-100 dark:bg-slate-800 font-bold border-l-2 border-l-indigo-600 border-transparent rounded-r-xl rounded-l-sm"
                    : "hover:bg-slate-100/70 dark:hover:bg-slate-800/60 hover:shadow-md hover:border-slate-200/50 dark:hover:border-slate-700/50",
                )}
              >
                {/* Tên mã + Badge tình trạng cổ phiếu */}
                <div className="min-w-0 flex-1 pr-2">
                  <div className="flex items-center gap-1.5">
                    <span className="font-extrabold text-xs text-slate-900 dark:text-slate-100">
                      {ticker}
                    </span>

                    {/* Badge trạng thái MUA / BÁN / NẮM GIỮ siêu gọn (chỉ hiển thị khi có dữ liệu) */}
                    {rawAction && (
                      <span
                        className={cn(
                          "inline-flex items-center gap-0.5 px-1 py-0.2 rounded border text-[9px] font-extrabold tracking-tight",
                          status.badge,
                        )}
                      >
                        <span
                          className={cn("size-1 rounded-full", status.dot)}
                          aria-hidden
                        />
                        {status.text}
                      </span>
                    )}
                  </div>
                  <div className="truncate text-[10px] text-slate-400 font-medium mt-0.5">
                    {q?.short_name ?? "..."}
                  </div>
                </div>

                {/* Giá đóng cửa & % Biến động */}
                {isLoading ? (
                  <Skeleton className="h-6 w-14 rounded" />
                ) : (
                  <div className="text-right text-xs">
                    <div className="font-bold tabular-nums text-slate-900 dark:text-slate-100">
                      {formatPrice(q?.close)}
                    </div>
                    <div className="text-[10px] font-semibold">
                      <ChangeText pct={q?.change_pct} showIcon={false} />
                    </div>
                  </div>
                )}
              </Link>

              {/* Nút Xóa mã khỏi Watchlist (Chỉ nổi lên khi rê chuột vào dòng) */}
              <button
                type="button"
                onClick={() => remove(ticker)}
                aria-label={`Bỏ ${ticker} khỏi danh sách theo dõi`}
                className="absolute top-1/2 right-1 -translate-y-1/2 opacity-0 group-hover:opacity-100 p-1 rounded bg-white dark:bg-slate-800 text-slate-400 hover:text-rose-500 shadow border border-slate-200 dark:border-slate-700 transition-opacity"
              >
                <X className="size-3" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
