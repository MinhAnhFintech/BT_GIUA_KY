"use client";

import { Star } from "lucide-react";

import { ChangeText } from "@/components/common/ChangeText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useWatchlist } from "@/hooks/useWatchlist";
import type { Dashboard } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

import { ExportReportButton } from "./ExportReportButton";

const COMPANY_TYPE: Record<string, string> = { NH: "Ngân hàng", CK: "Chứng khoán", BH: "Bảo hiểm", CT: "Doanh nghiệp" };

/* Màu nền/viền/chữ của khối giá theo chiều biến động phiên */
function priceTone(pct: number | null | undefined) {
  if (pct == null || pct === 0) {
    return {
      wrap: "border-amber-500/30 from-amber-500/15 via-amber-500/5",
      bar: "bg-amber-500",
      price: "text-amber-600 dark:text-amber-400",
      glow: "bg-amber-500/25",
    };
  }
  return pct > 0
    ? {
        wrap: "border-emerald-500/30 from-emerald-500/15 via-emerald-500/5",
        bar: "bg-emerald-500",
        price: "text-emerald-600 dark:text-emerald-400",
        glow: "bg-emerald-500/25",
      }
    : {
        wrap: "border-rose-500/30 from-rose-500/15 via-rose-500/5",
        bar: "bg-rose-500",
        price: "text-rose-600 dark:text-rose-400",
        glow: "bg-rose-500/25",
      };
}

export function StockHeader({ data, refreshing }: { data: Dashboard; refreshing?: boolean }) {
  const { stock, technical } = data;
  const { has, toggle } = useWatchlist();
  const watched = has(stock.ticker);
  const tone = priceTone(technical.price.change_pct);

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border bg-gradient-to-br to-transparent p-4 shadow-sm md:p-6",
        tone.wrap,
      )}
    >
      {/* Dải màu bên trái + vầng sáng trang trí */}
      <div className={cn("absolute inset-y-0 left-0 w-1.5", tone.bar)} aria-hidden />
      <div className={cn("pointer-events-none absolute -right-12 -top-12 size-48 rounded-full blur-3xl", tone.glow)} aria-hidden />

      <div className="relative flex flex-wrap items-end justify-between gap-4">
        {/* Nhận diện cổ phiếu */}
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-4xl font-extrabold tracking-tight sm:text-5xl">{stock.ticker}</h1>
            <Badge className="bg-indigo-500/15 text-indigo-700 dark:text-indigo-300" variant="outline">
              {stock.exchange}
            </Badge>
            {stock.is_vn30 && (
              <Badge className="border-transparent bg-fuchsia-500 text-white hover:bg-fuchsia-500/90">VN30</Badge>
            )}
            {stock.company_type && (
              <Badge className="bg-cyan-500/15 text-cyan-700 dark:text-cyan-300" variant="outline">
                {COMPANY_TYPE[stock.company_type] ?? stock.company_type}
              </Badge>
            )}
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={() => toggle(stock.ticker)}
              aria-pressed={watched}
              aria-label={watched ? "Bỏ khỏi danh sách theo dõi" : "Thêm vào danh sách theo dõi"}
              className={cn("rounded-full", watched && "bg-amber-500/15")}
            >
              <Star className={watched ? "fill-amber-400 text-amber-500" : ""} />
            </Button>
            <ExportReportButton ticker={stock.ticker} />
          </div>
          <p className="mt-2 truncate text-base font-medium text-foreground/80">{stock.company_name}</p>
          {stock.industry && (
            <p className="mt-0.5 truncate text-sm text-muted-foreground">Ngành: {stock.industry}</p>
          )}
        </div>

        {/* Giá hiện tại: con số chủ đạo */}
        <div className="text-right">
          <div className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Giá đóng cửa</div>
          <div className={cn("text-5xl font-extrabold tracking-tight tabular-nums sm:text-6xl", tone.price)}>
            {formatPrice(technical.price.close)}
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-end gap-2 text-sm">
            <span className="rounded-full bg-background/70 px-2.5 py-1 text-base font-semibold shadow-sm ring-1 ring-inset ring-border">
              <ChangeText pct={technical.price.change_pct} change={technical.price.change} />
            </span>
            <span className="text-xs text-muted-foreground">
              Phiên {formatDate(technical.as_of)}
              {refreshing && " · đang cập nhật…"}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}