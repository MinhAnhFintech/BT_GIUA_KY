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
      <div
        className="flex flex-col gap-6"
        aria-busy="true"
        aria-label="Đang tải kho tài liệu"
      >
        <Skeleton className="h-28 w-full rounded-2xl" />
        <Skeleton className="h-96 w-full rounded-2xl" />
        <Skeleton className="h-80 w-full rounded-2xl" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-rose-200 dark:border-rose-900/50 bg-rose-50/50 dark:bg-rose-950/20 p-4 text-sm font-bold text-rose-600 dark:text-rose-400">
        <AlertCircle className="size-5 shrink-0" />
        <span>
          Không tải được kho tài liệu: {error?.message ?? "lỗi không xác định"}
        </span>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 w-full">
      {/* 1. KHỐI CHÚ THÍCH VỀ AI - Mở rộng toàn khung ngang, chữ to rõ */}
      <div className="flex items-start gap-3.5 rounded-2xl border border-indigo-200 dark:border-indigo-900/50 bg-slate-50 dark:bg-slate-900/60 p-5 text-slate-700 dark:text-slate-300 shadow-sm">
        <div className="mt-0.5 flex size-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 shrink-0">
          <FileSearch className="size-5" aria-hidden />
        </div>
        <div className="space-y-1.5">
          <p className="font-extrabold text-slate-900 dark:text-white text-base">
            Phân tích chuyên sâu từ Báo cáo tài chính gốc (PDF)
          </p>
          <p className="text-sm md:text-base text-slate-600 dark:text-slate-300 leading-relaxed font-medium">
            Ý kiến kiểm toán được đọc từ PDF BCTC gốc (CafeF). Bảng KQKD chỉ
            dùng số đọc từ PDF khi đã qua kiểm tra số học và khớp dữ liệu hệ
            thống; nếu không, số liệu lấy từ VCI (Vietcap) hoặc KBS (KB
            Securities) và được đối chiếu chéo giữa hai nguồn. Mỗi báo cáo ghi
            rõ nguồn số liệu đang hiển thị.
          </p>
        </div>
      </div>

      {/* 2. PHẦN BÁO CÁO ĐÃ ĐƯỢC AI PHÂN TÍCH */}
      <div className="flex flex-col gap-4 w-full">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <h2 className="text-lg md:text-xl font-black text-slate-900 dark:text-white flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-xl bg-fuchsia-500/15 text-fuchsia-600 dark:text-fuchsia-400">
              <Sparkles className="size-4.5" />
            </span>
            Kết quả Phân tích AI ({data.analyses.length})
          </h2>
        </div>

        {data.analyses.length === 0 ? (
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-8 text-center text-sm md:text-base font-semibold text-slate-500">
            Chưa có BCTC nào của{" "}
            <strong className="text-slate-900 dark:text-slate-100">
              {ticker}
            </strong>{" "}
            được phân tích. Bạn hãy chọn một báo cáo trong kho bên dưới và bấm{" "}
            <span className="font-bold text-indigo-600 dark:text-indigo-400">
              “Phân tích”
            </span>
            .
          </div>
        ) : (
          /* Trải dài full-width hoặc chia 2 cột lớn lấp đầy trọn vẹn màn hình */
          <div className="grid gap-6 xl:grid-cols-2 w-full">
            {data.analyses.map((a) => (
              <div key={a.document.id} className="w-full">
                <FinancialAnalysisCard analysis={a} />
              </div>
            ))}
          </div>
        )}

        {/* BCTC đã lưu nhưng sai cấu trúc: API vẫn trả các tài liệu khác, báo riêng tài liệu lỗi */}
        {(data.analysis_errors?.length ?? 0) > 0 && (
          <div className="rounded-xl border border-amber-200 dark:border-amber-900/50 bg-amber-50/40 dark:bg-amber-950/20 p-3 text-xs">
            <div className="font-bold text-amber-800 dark:text-amber-300 mb-1.5">
              {data.analysis_errors!.length} BCTC chưa hiển thị được, cần phân tích lại:
            </div>
            <ul className="flex flex-col gap-1 text-slate-700 dark:text-slate-300 pl-5 list-disc">
              {data.analysis_errors!.map((e) => (
                <li key={e.document_id}>
                  <strong>{e.title}</strong> — {e.message}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* 3. KHO TÀI LIỆU GỐC - Nằm ở dưới cùng, chiếm trọn không gian ngang */}
      <div className="flex flex-col gap-4 w-full pt-2">
        <DocumentLibrary ticker={ticker} data={data} />
      </div>
    </div>
  );
}
