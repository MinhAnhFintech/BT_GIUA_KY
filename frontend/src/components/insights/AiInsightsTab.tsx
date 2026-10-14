"use client";

import { Sparkles } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { useDocuments, useInsights } from "@/hooks/useStockData";
import { formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

import { AnnualReportCard } from "./AnnualReportCard";
import { FinancialAnalysisCard } from "../documents/FinancialAnalysisCard";
import { KeywordCloud } from "./KeywordCloud";
import { HighlightsCard, NewsListCard } from "./NewsList";
import { SentimentOverview } from "./SentimentOverview";

export function AiInsightsTab({ ticker }: { ticker: string }) {
  const { data, isLoading, error, isFetching } = useInsights(ticker);
  const { data: documents, isLoading: isDocumentsLoading, error: documentsError } = useDocuments(ticker);

  if (isLoading) {
    return (
      <div
        className="flex flex-col gap-6"
        aria-busy="true"
        aria-label="Đang tải AI Insights"
      >
        <Skeleton className="h-72 w-full rounded-2xl" />
        <Skeleton className="h-72 w-full rounded-2xl" />
        <Skeleton className="h-96 w-full rounded-2xl" />
        <Skeleton className="h-96 w-full rounded-2xl" />
      </div>
    );
  }
  if (error || !data) {
    return (
      <p className="text-sm font-semibold text-rose-500">
        Không tải được AI Insights: {error?.message ?? "lỗi không xác định"}
      </p>
    );
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-6 transition-opacity",
        isFetching && "opacity-70",
      )}
    >
      {/* Khối chú thích đầu trang */}
      <p className="flex items-start gap-2.5 text-xs md:text-sm font-medium text-slate-600 dark:text-slate-400 bg-slate-50 dark:bg-slate-900/50 p-3.5 rounded-xl border border-slate-200 dark:border-slate-800">
        <Sparkles
          className="mt-0.5 size-4 shrink-0 text-indigo-500"
          aria-hidden
        />
        <span>
          Cảm xúc tin tức chấm tự động bằng {data.model.method}. Trên 112 tin
          kiểm thử gán nhãn tay, độ chính xác{" "}
          <strong className="text-slate-900 dark:text-white">
            {formatPercent(data.model.holdout_accuracy * 100, 0)}
          </strong>{" "}
          (PhoBERT dùng riêng:{" "}
          <strong className="text-slate-900 dark:text-white">
            {formatPercent(data.model.baseline_accuracy * 100, 0)}
          </strong>
          ). Đây là tín hiệu tham khảo, không thay thế việc đọc tin gốc.
        </span>
      </p>

      {/* 1. Hàng trên cùng: Cảm xúc tin 90 ngày & Từ khóa nổi bật */}
      <div className="grid gap-6 lg:grid-cols-2">
        <SentimentOverview data={data} />
        <KeywordCloud keywords={data.keywords} />
      </div>

      {/* 2. Tin nổi bật - Chiếm trọn không gian ngang */}
      <div className="w-full">
        <HighlightsCard items={data.highlights} />
      </div>

      {/* 3. Toàn bộ tin tức - Chiếm trọn không gian ngang */}
      <div className="w-full">
        <NewsListCard items={data.news} />
      </div>

      <section className="flex flex-col gap-4">
        <h2 className="text-lg font-semibold">BCTC và kết quả kinh doanh</h2>
        {documentsError ? (
          <p className="text-sm text-rose-500">Không tải được kết quả bóc tách BCTC.</p>
        ) : isDocumentsLoading ? (
          <Skeleton className="h-56 w-full" />
        ) : documents?.analyses.length ? (
          documents.analyses.map((analysis) => (
            <FinancialAnalysisCard key={analysis.document.id} analysis={analysis} />
          ))
        ) : (
          <p className="text-sm text-muted-foreground">Chưa có BCTC nào được bóc tách.</p>
        )}
      </section>

      {/* Báo cáo thường niên */}
      <div className="w-full">
        <AnnualReportCard report={data.annual_report} ticker={data.ticker} />
      </div>
    </div>
  );
}
