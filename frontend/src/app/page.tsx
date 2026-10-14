"use client";

import {
  Minus,
  TrendingDown,
  TrendingUp,
  Search,
  Sparkles,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChangeText } from "@/components/common/ChangeText";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useScreener } from "@/hooks/useStockData";
import { formatNumber, formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTIONS = {
  MUA: {
    icon: TrendingUp,
    label: "MUA",
    badge:
      "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    cardBorder: "hover:border-emerald-500/50 hover:shadow-emerald-500/10",
    progress: "bg-emerald-500",
  },
  "NẮM GIỮ": {
    icon: Minus,
    label: "NẮM GIỮ",
    badge:
      "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30",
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
  const itemsPerPage = 9;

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
    currentPage * itemsPerPage,
  );

  const counts = {
    MUA: items.filter((i) => i.action === "MUA").length,
    "NẮM GIỮ": items.filter((i) => i.action === "NẮM GIỮ").length,
    BÁN: items.filter((i) => i.action === "BÁN").length,
  };

  return (
    <div className="flex flex-col gap-6 p-4 md:p-8 max-w-[1400px] mx-auto">
      {/* HERO BANNER */}
      <div className="relative overflow-hidden rounded-3xl text-white shadow-xl border border-slate-800 bg-slate-950">
        {/* Lớp 1: Ảnh nền VN30 */}
        <Image
          src="/images/VN303.jpg"
          alt="Biểu đồ chứng khoán VN30"
          fill
          priority
          sizes="(max-width: 768px) 100vw, 1400px"
          className="object-cover object-[center_32%]"
        />

        {/* Lớp 2: Lớp phủ gradient từ tối sang trong suốt để làm rõ nội dung chữ */}
        <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/60 to-transparent" />

        {/* Lớp 3: Nội dung chính */}
        <div className="relative z-10 flex flex-col justify-end p-6 md:p-8 min-h-[350px] md:min-h-[400px]">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-6">
            {/* Khối chữ */}
            <div className="space-y-3 max-w-xl">
              <div className="inline-flex items-center gap-2 rounded-full bg-slate-950/60 backdrop-blur-md border border-white/10 px-3 py-1 text-xs font-medium text-indigo-300 shadow-sm">
                <Sparkles className="size-3.5 text-amber-400" />
                VN30 Stock Screener & AI Ranking
              </div>
              <h1 className="text-3xl md:text-4xl font-extrabold tracking-tight text-white drop-shadow-md">
                Cơ Hội Đầu Tư Cổ Phiếu VN30
              </h1>
              <p className="text-sm text-slate-200 drop-shadow">
                Đánh giá tự động:{" "}
                <span className="text-blue-300 font-bold">60% Cơ bản</span> +{" "}
                <span className="text-violet-300 font-bold">40% Kỹ thuật</span>
              </p>
            </div>

            {/* Ô TÌM KIẾM MÃ */}
            <div className="relative w-full md:w-80 bg-slate-950/60 backdrop-blur-md rounded-xl border border-white/20 p-1.5 shadow-2xl">
              <Search className="absolute left-4 top-1/2 -translate-y-1/2 size-4 text-slate-300" />
              <input
                type="text"
                placeholder="Tìm mã cổ phiếu (FPT, VCB...)"
                value={searchTerm}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  setCurrentPage(1);
                }}
                className="w-full bg-transparent pl-10 pr-4 py-2 text-sm text-white placeholder-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-400 rounded-lg transition-all"
              />
            </div>
          </div>
        </div>
      </div>

      {/* THANH BỘ LỌC TÍN HIỆU (MUA / NẮM GIỮ / BÁN) */}
      <div className="flex flex-col gap-4 bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm w-full">
        <div className="grid grid-cols-2 md:grid-cols-4 w-full gap-4">
          {/* NÚT TẤT CẢ */}
          <Button
            size="lg"
            variant="outline"
            onClick={() => {
              setFilter("ALL");
              setCurrentPage(1);
            }}
            // Dùng relative, overflow-hidden để chứa khối màu trượt
            // Lớp before:.. cấu hình khối màu bắt đầu từ x=0 (scale-x-0) và neo ở lề trái (origin-left)
            className={cn(
              "relative z-0 overflow-hidden w-full rounded-xl font-bold text-sm h-12 transition-all duration-300 active:scale-95 border",
              "before:absolute before:inset-0 before:-z-10 before:origin-left before:scale-x-0 before:transition-transform before:duration-300 before:ease-out",
              filter === "ALL"
                ? "bg-slate-900 text-white border-slate-900 shadow-md dark:bg-slate-100 dark:text-slate-900 dark:border-slate-100"
                : "bg-transparent border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-transparent hover:text-white dark:hover:text-slate-900 hover:border-slate-900 dark:hover:border-slate-100 before:bg-slate-900 dark:before:bg-slate-100 hover:before:scale-x-100",
            )}
          >
            {/* Gói text trong thẻ span z-10 để nó luôn nổi lên trên lớp màu trượt */}
            <span className="relative z-10">Tất cả ({items.length})</span>
          </Button>

          {/* NÚT MUA - TRƯỢT MÀU XANH LÁ */}
          <Button
            size="lg"
            variant="outline"
            onClick={() => {
              setFilter("MUA");
              setCurrentPage(1);
            }}
            className={cn(
              "relative z-0 overflow-hidden w-full rounded-xl font-bold text-sm h-12 transition-all duration-300 active:scale-95 border",
              "before:absolute before:inset-0 before:-z-10 before:origin-left before:scale-x-0 before:transition-transform before:duration-300 before:ease-out",
              filter === "MUA"
                ? "bg-emerald-500 text-white border-emerald-500 shadow-md"
                : "bg-transparent border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-transparent hover:text-white hover:border-emerald-500 before:bg-emerald-500 hover:before:scale-x-100",
            )}
          >
            <span className="relative z-10">MUA ({counts.MUA})</span>
          </Button>

          {/* NÚT NẮM GIỮ - TRƯỢT MÀU VÀNG */}
          <Button
            size="lg"
            variant="outline"
            onClick={() => {
              setFilter("NẮM GIỮ");
              setCurrentPage(1);
            }}
            className={cn(
              "relative z-0 overflow-hidden w-full rounded-xl font-bold text-sm h-12 transition-all duration-300 active:scale-95 border",
              "before:absolute before:inset-0 before:-z-10 before:origin-left before:scale-x-0 before:transition-transform before:duration-300 before:ease-out",
              filter === "NẮM GIỮ"
                ? "bg-amber-500 text-white border-amber-500 shadow-md"
                : "bg-transparent border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-transparent hover:text-white hover:border-amber-500 before:bg-amber-500 hover:before:scale-x-100",
            )}
          >
            <span className="relative z-10">NẮM GIỮ ({counts["NẮM GIỮ"]})</span>
          </Button>

          {/* NÚT BÁN - TRƯỢT MÀU ĐỎ */}
          <Button
            size="lg"
            variant="outline"
            onClick={() => {
              setFilter("BÁN");
              setCurrentPage(1);
            }}
            className={cn(
              "relative z-0 overflow-hidden w-full rounded-xl font-bold text-sm h-12 transition-all duration-300 active:scale-95 border",
              "before:absolute before:inset-0 before:-z-10 before:origin-left before:scale-x-0 before:transition-transform before:duration-300 before:ease-out",
              filter === "BÁN"
                ? "bg-rose-500 text-white border-rose-500 shadow-md"
                : "bg-transparent border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-transparent hover:text-white hover:border-rose-500 before:bg-rose-500 hover:before:scale-x-100",
            )}
          >
            <span className="relative z-10">BÁN ({counts.BÁN})</span>
          </Button>
        </div>

        {/* Text hiển thị */}
        <div className="text-xs text-muted-foreground font-medium text-right w-full">
          Hiển thị {paginatedItems.length}/{filteredItems.length} mã
        </div>
      </div>

      {/* 3. LƯỚI THẺ CỔ PHIẾU (CARD GRID VIEW) */}
      {error ? (
        <div className="p-8 text-center text-rose-500 bg-rose-50 rounded-2xl">
          Không tải được dữ liệu: {error.message}
        </div>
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
                  act.cardBorder,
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
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold border",
                      act.badge,
                    )}
                  >
                    <Icon className="size-3.5" />
                    {item.action}
                  </span>
                </CardHeader>

                <CardContent className="space-y-4 pt-1">
                  {/* HÀNG GIÁ & BIẾN ĐỘNG */}
                  <div className="flex items-baseline justify-between border-b pb-3 border-slate-100 dark:border-slate-800">
                    <div>
                      <span className="text-2xl font-extrabold tracking-tight">
                        {formatPrice(item.close)}
                      </span>
                      <span className="text-xs text-muted-foreground ml-1">
                        đ
                      </span>
                    </div>
                    <ChangeText
                      pct={item.change_pct}
                      className="font-bold text-sm"
                    />
                  </div>

                  {/* THANH ĐIỂM ĐÁNH GIÁ TỔNG HỢP */}
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-semibold">
                      <span className="text-muted-foreground">
                        Điểm đánh giá:
                      </span>
                      <span className="font-bold text-indigo-600 dark:text-indigo-400">
                        {item.score}/100
                      </span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                      <div
                        className={cn(
                          "h-full rounded-full transition-all duration-500",
                          act.progress,
                        )}
                        style={{ width: `${item.score}%` }}
                      />
                    </div>
                  </div>

                  {/* CÁC CHỈ SỐ CƠ BẢN PHỤ */}
                  <div className="grid grid-cols-3 gap-2 bg-slate-50 dark:bg-slate-800/50 p-2.5 rounded-xl text-center text-xs">
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">
                        ROE
                      </div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                        {formatPercent(item.roe)}
                      </div>
                    </div>
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">
                        F-Score
                      </div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                        {item.piotroski ?? "—"}
                      </div>
                    </div>
                    <div>
                      <div className="text-muted-foreground text-[10px] uppercase">
                        Định giá
                      </div>
                      <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">
                        {item.valuation_multiple
                          ? `${formatNumber(item.valuation_multiple)}x`
                          : "—"}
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
