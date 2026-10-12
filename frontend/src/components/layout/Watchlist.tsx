"use client";

import { Star, X } from "lucide-react";
import Link from "next/link";

import { ChangeText } from "@/components/common/ChangeText";
import { Skeleton } from "@/components/ui/skeleton";
import { useQuotes } from "@/hooks/useStockData";
import { useWatchlist } from "@/hooks/useWatchlist";
import { formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Watchlist({ activePath, onNavigate }: { activePath: string | null; onNavigate?: () => void }) {
  const { tickers, remove } = useWatchlist();
  const { data: quotes, isLoading } = useQuotes(tickers);
  const byTicker = new Map(quotes?.map((q) => [q.ticker, q]));

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2 px-2 pb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
        <Star className="size-3.5" aria-hidden />
        Danh sách theo dõi
      </div>

      {tickers.length === 0 && (
        <p className="px-2 py-3 text-sm text-muted-foreground">
          Chưa có mã nào. Bấm ☆ trên trang cổ phiếu để thêm.
        </p>
      )}

      {tickers.map((ticker) => {
        const q = byTicker.get(ticker);
        const activeRoute = activePath === `/stocks/${ticker}`;
        return (
          <div key={ticker} className="group relative">
            <Link
              href={`/stocks/${ticker}`}
              onClick={onNavigate}
              className={cn(
                "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition-colors hover:bg-sidebar-accent",
                activeRoute && "bg-sidebar-accent font-medium",
              )}
            >
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{ticker}</div>
                <div className="truncate text-xs text-muted-foreground">{q?.short_name ?? " "}</div>
              </div>
              {isLoading ? (
                <Skeleton className="h-8 w-16" />
              ) : (
                <div className="text-right text-xs">
                  <div className="font-medium tabular-nums">{formatPrice(q?.close)}</div>
                  <ChangeText pct={q?.change_pct} showIcon={false} />
                </div>
              )}
            </Link>
            <button
              type="button"
              onClick={() => remove(ticker)}
              aria-label={`Bỏ ${ticker} khỏi danh sách theo dõi`}
              className="absolute top-1/2 -left-1 hidden -translate-y-1/2 rounded-full bg-background p-0.5 text-muted-foreground shadow ring-1 ring-border group-hover:block hover:text-foreground focus-visible:block"
            >
              <X className="size-3" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
