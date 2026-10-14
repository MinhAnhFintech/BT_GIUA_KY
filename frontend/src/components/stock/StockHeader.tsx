"use client";

import { Star } from "lucide-react";
import Image from "next/image";
import { useState } from "react";

import { ChangeText } from "@/components/common/ChangeText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useWatchlist } from "@/hooks/useWatchlist";
import type { Dashboard } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

import { ExportReportButton } from "./ExportReportButton";

const COMPANY_TYPE: Record<string, string> = {
  NH: "Ngân hàng",
  CK: "Chứng khoán",
  BH: "Bảo hiểm",
  CT: "Doanh nghiệp",
};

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

export function StockHeader({
  data,
  refreshing,
}: {
  data: Dashboard;
  refreshing?: boolean;
}) {
  const { stock, technical } = data;
  const { has, toggle } = useWatchlist();
  const watched = has(stock.ticker);
  const tone = priceTone(technical.price.change_pct);

  const [coverError, setCoverError] = useState(false);

  return (
    <div
      className={cn(
        "relative flex flex-col justify-end overflow-hidden rounded-3xl border bg-slate-950 p-6 md:p-10 min-h-[260px] md:min-h-[340px] shadow-lg",
        tone.wrap,
      )}
    >
      {/* 1. ẢNH NỀN COVER DÙNG CHUNG - GIỮ LẠI MÀU GỐC */}
      {!coverError && (
        <Image
          src="/covers/default.jpg"
          alt="Ảnh nền thị trường"
          fill
          priority
          // Đã XÓA mix-blend-luminosity để giữ lại màu thật của bức ảnh
          // Tăng opacity lên 90% (hoặc bạn có thể xóa luôn opacity-90 để ảnh gốc sáng 100%)
          className="object-cover opacity-90"
          onError={() => setCoverError(true)}
        />
      )}

      {/* Lớp Overlay Gradient: Chỉ tối ở phần đáy để đọc chữ (from-slate-950/90), phần trên trong suốt (to-transparent) để lộ rõ màu ảnh */}
      <div
        className={cn(
          "absolute inset-0 z-0 bg-gradient-to-t from-slate-950/95 via-slate-950/50 to-transparent",
          coverError && "bg-gradient-to-br from-slate-900 to-slate-950",
        )}
      />

      {/* 2. CÁC HIỆU ỨNG TRANG TRÍ */}
      <div
        className={cn("absolute inset-y-0 left-0 z-0 w-2", tone.bar)}
        aria-hidden
      />
      <div
        className={cn(
          "pointer-events-none absolute -right-12 -top-12 z-0 size-48 rounded-full blur-3xl",
          tone.glow,
        )}
        aria-hidden
      />

      {/* 3. NỘI DUNG CHÍNH */}
      <div className="relative z-10 flex flex-wrap items-end justify-between gap-8 mt-auto pt-16">
        {/* Nhận diện cổ phiếu */}
        <div className="min-w-0 flex items-center gap-4">
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-3 md:gap-4">
              <h1 className="text-6xl font-black tracking-tighter text-white sm:text-7xl md:text-8xl drop-shadow-md">
                {stock.ticker}
              </h1>
              <div className="flex items-center gap-2 mb-1 md:mb-3">
                <Badge
                  className="bg-indigo-500/30 text-indigo-100 border-indigo-500/30 py-1 backdrop-blur-sm"
                  variant="outline"
                >
                  {stock.exchange}
                </Badge>
                {stock.is_vn30 && (
                  <Badge className="border-transparent bg-fuchsia-500 text-white py-1 shadow-sm">
                    VN30
                  </Badge>
                )}
                {stock.company_type && (
                  <Badge
                    className="bg-cyan-500/30 text-cyan-100 border-cyan-500/30 py-1 backdrop-blur-sm"
                    variant="outline"
                  >
                    {COMPANY_TYPE[stock.company_type] ?? stock.company_type}
                  </Badge>
                )}
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => toggle(stock.ticker)}
                  aria-pressed={watched}
                  aria-label={
                    watched
                      ? "Bỏ khỏi danh sách theo dõi"
                      : "Thêm vào danh sách theo dõi"
                  }
                  className={cn(
                    "rounded-full text-white hover:bg-white/20 backdrop-blur-sm",
                    watched && "bg-amber-500/30 text-amber-300",
                  )}
                >
                  <Star
                    className={watched ? "fill-amber-400 text-amber-400" : ""}
                  />
                </Button>
                <ExportReportButton ticker={stock.ticker} />
              </div>
            </div>

            <div className="flex items-center gap-3 mt-1">
              <p className="truncate text-lg md:text-xl font-extrabold text-white drop-shadow-sm">
                {stock.company_name}
              </p>
              {stock.industry && (
                <>
                  <span className="text-slate-300">•</span>
                  <p className="truncate text-base font-medium text-slate-200 drop-shadow-sm">
                    {stock.industry}
                  </p>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Giá hiện tại */}
        <div className="text-right">
          <div className="text-sm font-bold uppercase tracking-wider text-slate-200 mb-1 drop-shadow-sm">
            Giá đóng cửa
          </div>
          <div
            className={cn(
              "text-6xl font-black tracking-tighter tabular-nums sm:text-7xl drop-shadow-md",
              tone.price,
            )}
          >
            {formatPrice(technical.price.close)}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-end gap-3 text-sm">
            <span className="rounded-full bg-slate-900/70 px-4 py-1.5 text-base md:text-lg font-bold shadow-sm ring-1 ring-inset ring-slate-600 backdrop-blur-md text-white">
              <ChangeText
                pct={technical.price.change_pct}
                change={technical.price.change}
              />
            </span>
            <span className="text-xs md:text-sm font-medium text-slate-200 drop-shadow-sm">
              Phiên {formatDate(technical.as_of)}
              {refreshing && " · đang cập nhật…"}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
