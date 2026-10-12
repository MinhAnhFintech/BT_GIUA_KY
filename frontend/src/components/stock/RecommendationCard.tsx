import { Minus, ShieldCheck, TrendingDown, TrendingUp } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTION = {
  MUA: { icon: TrendingUp, tone: "text-up-text", bar: "bg-up", ring: "ring-up/40 bg-up/10" },
  "NẮM GIỮ": { icon: Minus, tone: "text-warn-text", bar: "bg-warn", ring: "ring-warn/40 bg-warn/10" },
  BÁN: { icon: TrendingDown, tone: "text-down-text", bar: "bg-down", ring: "ring-down/40 bg-down/10" },
} as const;

function Meter({ label, value }: { label: string; value: number | null | undefined }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs text-muted-foreground">
        <span>{label}</span>
        <span className="font-medium text-foreground tabular-nums">{value ?? "—"}/100</span>
      </div>
      <div className="h-1.5 rounded-full bg-muted" role="meter" aria-valuenow={value ?? 0} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <div className="h-full rounded-full bg-series-1" style={{ width: `${value ?? 0}%` }} />
      </div>
    </div>
  );
}

export function RecommendationCard({ data }: { data: Dashboard }) {
  const rec = data.recommendation;
  const fv = data.fundamental.valuation?.fair_value;
  const style = ACTION[rec.action];
  const Icon = style.icon;

  return (
    <Card>
      <CardHeader>
        <CardDescription>Khuyến nghị tổng hợp</CardDescription>
        <CardTitle className="flex items-center gap-3">
          <span className={cn("inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-2xl font-bold ring-1", style.ring, style.tone)}>
            <Icon className="size-6" aria-hidden />
            {rec.action}
          </span>
          <span className="text-3xl font-semibold">{rec.score}</span>
          <span className="text-sm font-normal text-muted-foreground">/100</span>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* Thang điểm: vùng BÁN ≤40 · NẮM GIỮ · MUA ≥65 */}
        <div>
          <div className="relative h-2 overflow-hidden rounded-full bg-muted">
            <div className={cn("h-full rounded-full", style.bar)} style={{ width: `${rec.score}%` }} />
            <div className="absolute inset-y-0 left-[40%] w-0.5 bg-background" aria-hidden />
            <div className="absolute inset-y-0 left-[65%] w-0.5 bg-background" aria-hidden />
          </div>
          <div className="relative mt-1 h-4 text-[10px] text-muted-foreground">
            <span className="absolute left-0">BÁN</span>
            <span className="absolute left-[40%] -translate-x-1/2">40</span>
            <span className="absolute left-[52%] -translate-x-1/2">NẮM GIỮ</span>
            <span className="absolute left-[65%] -translate-x-1/2">65</span>
            <span className="absolute right-0">MUA</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Meter label="Cơ bản (60%)" value={rec.fundamental_score} />
          <Meter label="Kỹ thuật (40%)" value={rec.technical_score} />
        </div>

        <div className="flex items-start gap-2 text-sm">
          <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <div>
              Độ tin cậy: <span className="font-medium whitespace-nowrap">{rec.confidence}</span>
            </div>
            <div className="text-xs text-muted-foreground">
              {rec.confidence === "CAO"
                ? "Cơ bản và kỹ thuật cùng chiều"
                : rec.confidence === "THẤP"
                  ? "Thiếu dữ liệu cơ bản, chỉ dựa vào kỹ thuật"
                  : "Tín hiệu cơ bản và kỹ thuật chưa đồng thuận"}
            </div>
          </div>
        </div>

        {fv && fv.low != null && fv.base != null && (
          <div className="rounded-lg bg-muted/60 p-3 text-sm">
            <div className="text-xs text-muted-foreground">
              Vùng giá tham chiếu ({data.fundamental.valuation?.method} về P25 – trung vị lịch sử)
            </div>
            <div className="mt-0.5 font-semibold tabular-nums">
              {formatPrice(fv.low)} – {formatPrice(fv.base)} đ
              <span className="ml-2 font-normal text-muted-foreground">
                ({formatPercent(fv.upside_low_pct, 1, true)} đến {formatPercent(fv.upside_base_pct, 1, true)})
              </span>
            </div>
          </div>
        )}

        <p className="text-[11px] leading-snug text-muted-foreground">{rec.disclaimer}</p>
      </CardContent>
    </Card>
  );
}
