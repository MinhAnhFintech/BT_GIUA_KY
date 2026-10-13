"use client";

import { ArrowDownRight, ArrowUpRight, Minus, TrendingUp, Cpu, FileText } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import type { Dashboard, Signal } from "@/lib/api";
import { formatNumber, formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const SIGNAL = {
  bullish: { icon: ArrowUpRight, tone: "text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/20", label: "Tích cực" },
  bearish: { icon: ArrowDownRight, tone: "text-rose-600 dark:text-rose-400 bg-rose-500/10 border-rose-500/20", label: "Tiêu cực" },
  neutral: { icon: Minus, tone: "text-slate-500 bg-slate-500/10 border-slate-500/20", label: "Trung lập" },
} as const;

const TREND = { UPTREND: "Xu hướng Tăng", DOWNTREND: "Xu hướng Giảm", SIDEWAYS: "Xu hướng Đi ngang" } as const;

function SignalList({ signals }: { signals: Signal[] }) {
  if (!signals || signals.length === 0) {
    return <p className="text-xs text-slate-400 italic">Không có tín hiệu đáng chú ý</p>;
  }

  return (
    <ul className="flex flex-col gap-2">
      {signals.map((s, i) => {
        const cfg = SIGNAL[s.type];
        const Icon = cfg.icon;
        return (
          <li
            key={i}
            className="flex items-start gap-2.5 text-xs leading-relaxed p-2 rounded-xl border border-slate-100 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-900/30"
          >
            <span className={cn("mt-0.5 p-1 rounded-lg border shrink-0", cfg.tone)}>
              <Icon className="size-3.5" aria-label={cfg.label} />
            </span>
            <span className="font-medium text-slate-700 dark:text-slate-300">{s.message}</span>
          </li>
        );
      })}
    </ul>
  );
}

export function SignalsCard({ data }: { data: Dashboard }) {
  const ta = data.technical;
  const ind = ta.indicators;
  const returns = Object.entries(ta.returns_pct);

  return (
    <Card className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base font-bold flex items-center gap-2 text-slate-900 dark:text-white">
            <TrendingUp className="size-4 text-indigo-600 dark:text-indigo-400" />
            Tín hiệu phân tích
          </CardTitle>
          <span className="text-xs font-bold px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 text-slate-700 dark:text-slate-300">
            {TREND[ta.trend]}
          </span>
        </div>
        <CardDescription className="text-xs text-slate-400 pt-1 flex items-center gap-3">
          <span>Điểm KT: <strong className="text-slate-900 dark:text-slate-100">{ta.score}/100</strong></span>
          <span>·</span>
          <span>Điểm CB: <strong className="text-slate-900 dark:text-slate-100">{data.fundamental.score.score ?? "—"}/100</strong></span>
        </CardDescription>
      </CardHeader>

      <CardContent className="flex flex-col gap-4">
        {/* Tín hiệu Kỹ thuật */}
        <div>
          <h3 className="mb-2 text-[11px] font-bold tracking-wider text-slate-400 uppercase flex items-center gap-1.5">
            <Cpu className="size-3.5" />
            Tín hiệu Kỹ thuật
          </h3>
          <SignalList signals={ta.signals} />
        </div>

        <Separator className="bg-slate-100 dark:bg-slate-800/80" />

        {/* Tín hiệu Cơ bản */}
        <div>
          <h3 className="mb-2 text-[11px] font-bold tracking-wider text-slate-400 uppercase flex items-center gap-1.5">
            <FileText className="size-3.5" />
            Tín hiệu Cơ bản
          </h3>
          <SignalList signals={data.fundamental.signals} />
        </div>

        <Separator className="bg-slate-100 dark:bg-slate-800/80" />

        {/* Lưới các chỉ số chi tiết */}
        <div className="grid grid-cols-3 gap-2 text-xs tabular-nums">
          <div className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
            <div className="text-[10px] font-medium text-slate-400 uppercase">RSI (14)</div>
            <div className="font-extrabold text-slate-900 dark:text-slate-100 text-sm mt-0.5">{formatNumber(ind.rsi14, 1)}</div>
          </div>
          <div className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
            <div className="text-[10px] font-medium text-slate-400 uppercase">MACD Hist</div>
            <div className="font-extrabold text-slate-900 dark:text-slate-100 text-sm mt-0.5">{formatNumber(ind.macd_hist, 3)}</div>
          </div>
          <div className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
            <div className="text-[10px] font-medium text-slate-400 uppercase">MA200</div>
            <div className="font-extrabold text-slate-900 dark:text-slate-100 text-sm mt-0.5">{formatPrice(ind.ma200)}</div>
          </div>

          {/* Lợi suất các mốc */}
          {returns.map(([k, v]) => (
            <div key={k} className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
              <div className="text-[10px] font-medium text-slate-400 uppercase">
                {k.replace("M", "T").replace("1Y", "1N")}
              </div>
              <div
                className={cn(
                  "font-extrabold text-sm mt-0.5",
                  v != null && (v >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400")
                )}
              >
                {formatPercent(v, 1, true)}
              </div>
            </div>
          ))}

          {/* Biên độ 52 tuần */}
          <div className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
            <div className="text-[10px] font-medium text-slate-400 uppercase">Cao 52 tuần</div>
            <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">{formatPrice(ta.price.high_52w)}</div>
          </div>
          <div className="p-2 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/20">
            <div className="text-[10px] font-medium text-slate-400 uppercase">Thấp 52 tuần</div>
            <div className="font-bold text-slate-900 dark:text-slate-100 mt-0.5">{formatPrice(ta.price.low_52w)}</div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}