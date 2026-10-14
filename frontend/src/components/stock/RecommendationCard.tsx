"use client";

import { Minus, ShieldCheck, TrendingDown, TrendingUp } from "lucide-react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTION = {
  MUA: {
    icon: TrendingUp,
    tone: "text-emerald-600 dark:text-emerald-400",
    bar: "bg-emerald-500",
    ring: "border-emerald-500/30 bg-emerald-500/10",
  },
  "NẮM GIỮ": {
    icon: Minus,
    tone: "text-amber-600 dark:text-amber-400",
    bar: "bg-amber-500",
    ring: "border-amber-500/30 bg-amber-500/10",
  },
  BÁN: {
    icon: TrendingDown,
    tone: "text-rose-600 dark:text-rose-400",
    bar: "bg-rose-500",
    ring: "border-rose-500/30 bg-rose-500/10",
  },
} as const;

function Meter({
  label,
  value,
}: {
  label: string;
  value: number | null | undefined;
}) {
  return (
    <div className="flex flex-col gap-2 p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-900/50">
      <div className="flex justify-between text-sm font-bold">
        <span className="text-slate-700 dark:text-slate-300">{label}</span>
        <span className="text-slate-900 dark:text-slate-100 tabular-nums">
          {value ?? "—"}
          <span className="text-xs font-semibold text-slate-400">/100</span>
        </span>
      </div>
      <div
        className="h-2 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden"
        role="meter"
        aria-valuenow={value ?? 0}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
      >
        <div
          className="h-full rounded-full bg-indigo-600 dark:bg-indigo-500 transition-all duration-500"
          style={{ width: `${value ?? 0}%` }}
        />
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
    <Card className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none">
      <CardHeader className="pb-3">
        <CardDescription className="text-xs font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Khuyến nghị đầu tư
        </CardDescription>
        <CardTitle className="flex items-center justify-between pt-1">
          {/* Tăng kích thước chữ MUA/BÁN/NẮM GIỮ lên text-2xl */}
          <span
            className={cn(
              "inline-flex items-center gap-2.5 rounded-2xl px-4 py-2 text-2xl font-black border shadow-sm",
              style.ring,
              style.tone,
            )}
          >
            <Icon className="size-6" aria-hidden />
            {rec.action}
          </span>
          <div className="text-right">
            <span className="text-4xl font-black text-slate-900 dark:text-white tracking-tight tabular-nums">
              {rec.score}
            </span>
            <span className="text-sm font-bold text-slate-400 ml-1">
              /100 điểm
            </span>
          </div>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* Thang điểm trực quan */}
        <div className="space-y-1.5">
          <div className="relative h-2.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
            <div
              className={cn(
                "h-full rounded-full transition-all duration-500",
                style.bar,
              )}
              style={{ width: `${rec.score}%` }}
            />
            <div
              className="absolute inset-y-0 left-[40%] w-0.5 bg-white dark:bg-slate-950 z-10"
              aria-hidden
            />
            <div
              className="absolute inset-y-0 left-[65%] w-0.5 bg-white dark:bg-slate-950 z-10"
              aria-hidden
            />
          </div>
          <div className="relative h-5 text-xs font-bold text-slate-500">
            <span className="absolute left-0">BÁN</span>
            <span className="absolute left-[40%] -translate-x-1/2">40</span>
            <span className="absolute left-[52%] -translate-x-1/2 text-slate-700 dark:text-slate-300">
              NẮM GIỮ
            </span>
            <span className="absolute left-[65%] -translate-x-1/2">65</span>
            <span className="absolute right-0">MUA</span>
          </div>
        </div>

        {/* 2 Thẻ điểm Cơ bản & Kỹ thuật */}
        <div className="grid grid-cols-2 gap-3.5">
          <Meter label="Cơ bản (60%)" value={rec.fundamental_score} />
          <Meter label="Kỹ thuật (40%)" value={rec.technical_score} />
        </div>

        {/* Độ tin cậy */}
        <div className="flex items-start gap-3 text-sm p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/30">
          <ShieldCheck
            className="mt-0.5 size-5 shrink-0 text-slate-600 dark:text-slate-400"
            aria-hidden
          />
          <div>
            <div className="font-extrabold text-slate-900 dark:text-slate-100">
              Độ tin cậy:{" "}
              <span className="text-indigo-600 dark:text-indigo-400">
                {rec.confidence}
              </span>
            </div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mt-0.5 leading-normal">
              {rec.confidence === "CAO"
                ? "Mô hình Cơ bản và Kỹ thuật đưa ra tín hiệu đồng thuận"
                : rec.confidence === "THẤP"
                  ? "Thiếu dữ liệu BCTC cơ bản, hệ thống phân tích thuần kỹ thuật"
                  : "Tín hiệu Cơ bản và Kỹ thuật có sự lệch pha nhẹ"}
            </div>
          </div>
        </div>

        {/* Vùng giá tham chiếu */}
        {fv && fv.low != null && fv.base != null && (
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/30 p-3.5 text-sm space-y-1">
            <div className="text-xs font-bold text-slate-500">
              Vùng giá tham chiếu định giá ({data.fundamental.valuation?.method}
              )
            </div>
            <div className="font-extrabold text-slate-900 dark:text-slate-100 text-base tabular-nums flex items-baseline justify-between">
              <span>
                {formatPrice(fv.low)} – {formatPrice(fv.base)} đ
              </span>
              <span className="text-sm font-extrabold text-emerald-600 dark:text-emerald-400">
                ({formatPercent(fv.upside_low_pct, 1, true)} ~{" "}
                {formatPercent(fv.upside_base_pct, 1, true)})
              </span>
            </div>
          </div>
        )}

        <p className="text-xs leading-relaxed text-slate-500 italic border-t pt-2.5 border-slate-200 dark:border-slate-800">
          {rec.disclaimer}
        </p>
      </CardContent>
    </Card>
  );
}
