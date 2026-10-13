import { Minus, TrendingDown, TrendingUp } from "lucide-react";

import type { SentimentLabel } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Màu trạng thái luôn đi kèm icon + chữ (không dựa riêng vào màu). */
export const SENTIMENT = {
  POSITIVE: { label: "Tích cực", icon: TrendingUp, text: "text-up-text", mark: "bg-up" },
  NEUTRAL: { label: "Trung lập", icon: Minus, text: "text-muted-foreground", mark: "bg-neutral-mark" },
  NEGATIVE: { label: "Tiêu cực", icon: TrendingDown, text: "text-down-text", mark: "bg-down" },
} as const satisfies Record<SentimentLabel, unknown>;

export const SENTIMENT_ORDER: SentimentLabel[] = ["POSITIVE", "NEUTRAL", "NEGATIVE"];

export function SentimentTag({
  label,
  score,
  className,
}: {
  label: SentimentLabel | null | undefined;
  score?: number | null;
  className?: string;
}) {
  if (!label) return <span className="text-xs text-muted-foreground">Chưa chấm</span>;
  const { label: text, icon: Icon, text: tone } = SENTIMENT[label];
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap", tone, className)}>
      <Icon className="size-3.5" aria-hidden />
      {text}
      {score != null && label !== "NEUTRAL" && (
        <span className="tabular-nums opacity-80">({score > 0 ? "+" : ""}{formatNumber(score, 2)})</span>
      )}
    </span>
  );
}

/** Điểm [-1, 1] -> nhãn hiển thị cho từ khoá / tuần. */
export function scoreToLabel(score: number, threshold = 0.15): SentimentLabel {
  if (score >= threshold) return "POSITIVE";
  if (score <= -threshold) return "NEGATIVE";
  return "NEUTRAL";
}
