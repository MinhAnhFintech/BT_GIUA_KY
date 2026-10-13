"use client";

import { FileSearch, Sparkles, AlertCircle } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { useDocuments } from "@/hooks/useStockData";

import { DocumentLibrary } from "./DocumentLibrary";
import { FinancialAnalysisCard } from "./FinancialAnalysisCard";

export function DocumentsTab({ ticker }: { ticker: string }) {
  const { data, isLoading, error } = useDocuments(ticker);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-5" aria-busy="true" aria-label="Đang tải kho tài liệu">
        <Skeleton className="h-28 w-full rounded-2xl" />
        <Skeleton className="h-96 w-full rounded-2xl" />
        <Skeleton className="h-80 w-full rounded-2xl" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-rose-200 dark:border-rose-900/50 bg-rose-50/50 dark:bg-rose-950/20 p-4 text-sm font-semibold text-rose-600 dark:text-rose-400">
        <AlertCircle className="size-4 shrink-0" />
        <span>Không tải được kho tài liệu: {error?.message ?? "lỗi không xác định"}</span>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {/* 1. KHỐI CHÚ THÍCH VỀ AI - ÁNH MÀU INDIGO/BLUE NHẸ */}
      <div className="flex items-start gap-3 rounded-2xl border border-indigo-100 dark:border-indigo-900/40 bg-slate-50/60 dark:bg-slate-900/40 p-4 text-sm text-slate-700 dark:text-slate-300">
        <div className="mt-0.5 flex size-8 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 shrink-0">
          <FileSearch className="size-4.5" aria-hidden />
        </div>
        <div className="space-y-1">
          <p className="font-bold text-slate-900 dark:text-slate-100 text-sm">
            Phân tích chuyên sâu từ Báo cáo tài chính gốc (PDF)
          </p>
          <p className="text-xs md:text-sm text-slate-500 dark:text-slate-400 leading-relaxed">
            Số liệu ở tab Tổng quan lấy từ dữ liệu có cấu trúc (VCI). Tại đây, AI đọc trực tiếp file PDF BCTC gốc: kiểm tra ý kiến của kiểm toán viên, đối soát bảng KQKD và tự động đối chiếu từng chỉ tiêu với dữ liệu hệ thống.
          </p>
        </div>
      </div>

      {/* 2. PHẦN BÁO CÁO ĐÃ ĐƯỢC AI PHÂN TÍCH */}
      <div className="space-y-3">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-2">
          <h2 className="text-base md:text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <span className="flex size-7 items-center justify-center rounded-lg bg-fuchsia-500/10 text-fuchsia-600 dark:text-fuchsia-400">
              <Sparkles className="size-4" />
            </span>
            Kết quả Phân tích AI ({data.analyses.length})
          </h2>
        </div>

        {data.analyses.length === 0 ? (
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-6 text-center text-sm text-slate-500">
            Chưa có BCTC nào của <strong className="text-slate-900 dark:text-slate-100">{ticker}</strong> được phân tích. Bạn hãy chọn một báo cáo trong kho bên dưới và bấm <span className="font-semibold text-indigo-600 dark:text-indigo-400">“Phân tích”</span>.
          </div>
        ) : (
          <div className="grid gap-5 2xl:grid-cols-2">
            {data.analyses.map((a) => (
              <FinancialAnalysisCard key={a.document.id} analysis={a} />
            ))}
          </div>
        )}
      </div>

      {/* 3. KHO TÀI LIỆU GỐC */}
      <div className="space-y-3 pt-2">
        <DocumentLibrary ticker={ticker} data={data} />
      </div>
    </div>
  );
}