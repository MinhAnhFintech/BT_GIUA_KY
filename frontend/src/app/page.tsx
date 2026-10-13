"use client";

import { Minus, TrendingDown, TrendingUp, Search, Sparkles, LayoutGrid, List, ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChangeText } from "@/components/common/ChangeText";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useScreener } from "@/hooks/useStockData";
import type { ScreenerItem } from "@/lib/api";
import { formatNumber, formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTIONS = {
  MUA: {
    icon: TrendingUp,
    label: "MUA",
    badge: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    cardBorder: "hover:border-emerald-500/50 hover:shadow-emerald-500/10",
    progress: "bg-emerald-500",
  },
  "NẮM GIỮ": {
    icon: Minus,
    label: "NẮM GIỮ",
    badge: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30",
    cardBorder: "hover:border-amber-500/50 hover:shadow-amber-500/10",
    progress: "bg-amber-500",
  },
  BÁN: {
    icon: TrendingDown,
    label: "BÁN",
    badge: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/30",
    cardBorder: "hover:border-rose-500/50 hover:shadow-rose-500/10",
    progress: "bg-rose-500",
  },
} as const;

type Action = keyof typeof ACTIONS;

export default function HomePage() {
  const router = useRouter();
  const { data, isLoading, error } = useScreener();
  const [filter, setFilter] = useState<Action | "ALL">("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 9; // Hiển thị 9 thẻ/trang (3x3)

  const items = data ?? [];

  // 1. Lọc theo danh mục & tìm kiếm
  const filteredItems = items.filter((item) => {
    const matchesFilter = filter === "ALL" || item.action === filter;
    const matchesSearch =
      item.ticker.toLowerCase().includes(searchTerm.toLowerCase()) ||
      item.short_name?.toLowerCase().includes(searchTerm.toLowerCase());
    return matchesFilter && matchesSearch;
  });

  // 2. Tính toán phân trang
  const totalPages = Math.ceil(filteredItems.length / itemsPerPage) || 1;
  const paginatedItems = filteredItems.slice(
    (currentPage - 1) * itemsPerPage,
    currentPage * itemsPerPage
  );

  const counts = {
    MUA: items.filter((i) => i.action === "MUA").length,
    "NẮM GIỮ": items.filter((i) => i.action === "NẮM GIỮ").length,
    BÁN: items.filter((i) => i.action === "BÁN").length,
  };

  return (
    <div className="flex flex-col gap-6 p-4 md:p-8 max-w-[1400px] mx-auto">
      
      {/* HERO BANNER */}
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 p-6 md:p-8 text-white shadow-xl">
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-indigo-200 backdrop-blur-md">
              <Sparkles className="size-3.5 text-amber-300" />
              VN30 Stock Screener & AI Ranking
            </div>
            <h1 className="text-2xl md:text-3xl font-extrabold tracking-tight bg-gradient-to-r from-white to-indigo-200 bg-clip-text text-transparent">
              Cơ Hội Đầu Tư Cổ Phiếu VN30
            </h1>
            <p className="text-xs md:text-sm text-slate-300">
              Đánh giá tự động: <span className="text-blue-300 font-semibold">60% Cơ bản</span> + <span className="text-violet-300 font-semibold">40% Kỹ thuật</span>
            </p>
          </div>

          {/* Ô TÌM KIẾM MÃ */}
          <div className="relative w-full md:w-72">
            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 size-4 text-slate-400" />
            <input
              type="text"
              placeholder="Tìm mã cổ phiếu (FPT, VCB...)"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setCurrentPage(1); // Reset về trang 1 khi gõ tìm kiếm
              }}
              className="w-full rounded-xl bg-white/10 border border-white/20 pl-10 pr-4 py-2 text-sm text-white placeholder-slate-400 backdrop-blur-md focus:outline-none focus:ring-2 focus:ring-indigo-400"
            />
          </div>
        </div>
      </div>

      {/* THANH BỘ LỌC TÍN HIỆU (MUA / NẮM GIỮ / BÁN) */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={filter === "ALL" ? "default" : "outline"}
            onClick={() => { setFilter("ALL"); setCurrentPage(1); }}
            className="rounded-xl font-bold"
          >
            Tất cả ({items.length})
          </Button>
          <Button
            size="sm"
            variant={filter === "MUA" ? "default" : "outline"}
            onClick={() => { setFilter("MUA"); setCurrentPage(1); }}
            className="rounded-xl font-bold border-emerald-500/30 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/10"
          >
            🟢 MUA ({counts.MUA})
          </Button>
          <Button
            size="sm"
            variant={filter === "NẮM GIỮ" ? "default" : "outline"}
            onClick={() => { setFilter("NẮM GIỮ"); setCurrentPage(1); }}
            className="rounded-xl font-bold border-amber-500/30 text-amber-600 dark:text-amber-400 hover:bg-amber-500/10"
          >
            🟡 NẮM GIỮ ({counts["NẮM GIỮ"]})
          </Button>
          <Button
            size="sm"
            variant={filter === "BÁN" ? "default" : "outline"}
            onClick={() => { setFilter("BÁN"); setCurrentPage(1); }}
            className="rounded-xl font-bold border-rose-500/30 text-rose-600 dark:text-rose-400 hover:bg-rose-500/10"
          >
            🔴 BÁN ({counts.BÁN})
          </Button>
        </div>

        <div className="text-xs text-muted-foreground font-medium">
          Hiển thị {paginatedItems.length}/{filteredItems.length} mã
        </div>
      </div>

      {/* 3. LƯỚI THẺ CỔ PHIẾU (CARD GRID VIEW) */}
      {error ? (
        <div className="p-8 text-center text-rose-500 bg-rose-50 rounded-2xl">Không tải được dữ liệu: {error.message}</div>
      ) : isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-64 w-full rounded-2xl" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {paginatedItems.map((item) => {
            const act = ACTIONS[item.action];
            const Icon = act.icon;

            return (
              <Card
                key={item.ticker}
                onClick={() => router.push(`/stocks/${item.ticker}`)}
                className={cn(
                  "group relative overflow-hidden rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm transition-all duration-300 hover:-translate-y-1 hover:shadow-xl cursor-pointer",
                  act.cardBorder
                )}
              >
                <CardHeader className="pb-3 flex flex-row items-center justify-between space-y-0">
                  <div className="flex items-center gap-3">
                    <div className="flex size-10 items-center justify-center rounded-xl bg-indigo-50 dark:bg-indigo-950 text-indigo-600 dark:text-indigo-400 font-black text-base">
                      {item.ticker}
                    </div>
                    <div>
                      <CardTitle className="text-base font-bold group-hover:text-indigo-600 transition-colors">
                        {item.ticker}
                      </CardTitle>
                      <p className="text-xs text-muted-foreground truncate max-w-[140px]">
                        {item.short_name}
                      </p>
                    </div>
                  </div>

                  {/* BADGE TÍN HIỆU */}
                  <span className={cn("inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold border", act.badge)}>
                    <Icon className="size-3.5" />
                    {item.action}
                  </span>
                </CardHeader>

                <CardContent className="space-y-4 pt-1">
                  {/* HÀNG GIÁ & BIẾN ĐỘNG */}
                  <div className="flex items-baseline justify-between border-b pb-3 border-slate-100 dark:border-slate-800">
                    <div>
                      <span className="text-2xl font-extrabold tracking-tight">{formatPrice(item.close)}</span>
                      <span className="text-xs text-muted-foreground ml-1">đ</span>
                    </div>
                    <ChangeText pct={item.change_pct} className="font-bold text-sm" />
                  </div>

                  {/* THANH ĐIỂM ĐÁNH GIÁ TỔNG HỢP */}
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-semibold">
                      <span className="text-muted-foreground">Điểm đánh giá:</span>
                      <span className="font-bold text-indigo-600 dark:text-indigo-400">{item.score}/100</span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                      <div
                        className={cn("h-full rounded-full transition-all duration-500", act.progress)}
                        style={{ width: `${item.score}%` }}
                      />
                    </div>
                  </div>

                  {/* CÁC CHỈ SỐ CƠ BẢN PHỤ */}
                  <div className="grid grid-cols-3 gap-2 bg-slate-50 dark:bg-slate-800/50 p-2.5 rounded-xl text-center text-xs">
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">ROE</div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">{formatPercent(item.roe)}</div>
                    </div>
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">F-Score</div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">{item.piotroski ?? "—"}/9</div>
                    </div>
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">Định giá</div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                        {item.valuation_multiple ? `${formatNumber(item.valuation_multiple)}x` : "—"}
                      </div>
                    </div>
                  </div>

                  {/* NÚT CHI TIẾT */}
                  <div className="pt-1 text-right">
                    <span className="inline-flex items-center text-xs font-bold text-indigo-600 dark:text-indigo-400 group-hover:translate-x-1 transition-transform">
                      Xem phân tích chi tiết →
                    </span>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* 4. THANH PHÂN TRANG (PAGINATION) */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 mt-4">
          <Button
            size="sm"
            variant="outline"
            disabled={currentPage === 1}
            onClick={() => setCurrentPage((p) => p - 1)}
            className="rounded-xl"
          >
            <ChevronLeft className="size-4 mr-1" /> Trước
          </Button>
          
          <span className="text-xs font-bold px-3">
            Trang {currentPage} / {totalPages}
          </span>

          <Button
            size="sm"
            variant="outline"
            disabled={currentPage === totalPages}
            onClick={() => setCurrentPage((p) => p + 1)}
            className="rounded-xl"
          >
            Sau <ChevronRight className="size-4 ml-1" />
          </Button>
        </div>
      )}
    </div>
  );
}