"use client";

import { Sparkles } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { useInsights } from "@/hooks/useStockData";
import { formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

import { AnnualReportCard } from "./AnnualReportCard";
import { KeywordCloud } from "./KeywordCloud";
import { HighlightsCard, NewsListCard } from "./NewsList";
import { SentimentOverview } from "./SentimentOverview";

export function AiInsightsTab({ ticker }: { ticker: string }) {
  const { data, isLoading, error, isFetching } = useInsights(ticker);

  if (isLoading) {
    return (
      <div className="grid gap-4 lg:grid-cols-2" aria-busy="true" aria-label="Đang tải AI Insights">
        <Skeleton className="h-72" />
        <Skeleton className="h-72" />
        <Skeleton className="h-96" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (error || !data) {
    return <p className="text-sm text-down-text">Không tải được AI Insights: {error?.message ?? "lỗi không xác định"}</p>;
  }

  return (
    <div className={cn("flex flex-col gap-4 transition-opacity", isFetching && "opacity-70")}>
      <p className="flex items-start gap-2 text-xs text-muted-foreground">
        <Sparkles className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span>
          Cảm xúc tin tức chấm tự động bằng {data.model.method}. Trên 112 tin kiểm thử gán nhãn tay, độ chính xác{" "}
          {formatPercent(data.model.holdout_accuracy * 100, 0)} (PhoBERT dùng riêng: {formatPercent(data.model.baseline_accuracy * 100, 0)}). Đây là
          tín hiệu tham khảo, không thay thế việc đọc tin gốc.
        </span>
      </p>

      <div className="grid gap-4 lg:grid-cols-2">
        <SentimentOverview data={data} />
        <KeywordCloud keywords={data.keywords} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <HighlightsCard items={data.highlights} />
          <NewsListCard items={data.news} />
        </div>
        {/* Cột tin rất dài: thẻ BCTN co theo nội dung và bám theo khi cuộn */}
        <div className="min-w-0 xl:sticky xl:top-20 xl:self-start">
          <AnnualReportCard report={data.annual_report} ticker={data.ticker} />
        </div>
      </div>
    </div>
  );
}
