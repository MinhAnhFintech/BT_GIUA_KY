import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import type { Dashboard, Signal } from "@/lib/api";
import { formatNumber, formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const SIGNAL = {
  bullish: { icon: ArrowUpRight, tone: "text-up-text", label: "Tích cực" },
  bearish: { icon: ArrowDownRight, tone: "text-down-text", label: "Tiêu cực" },
  neutral: { icon: Minus, tone: "text-muted-foreground", label: "Trung lập" },
} as const;

const TREND = { UPTREND: "Xu hướng tăng", DOWNTREND: "Xu hướng giảm", SIDEWAYS: "Đi ngang" } as const;

function SignalList({ signals }: { signals: Signal[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {signals.map((s, i) => {
        const cfg = SIGNAL[s.type];
        const Icon = cfg.icon;
        return (
          <li key={i} className="flex items-start gap-2 text-sm">
            <Icon className={cn("mt-0.5 size-4 shrink-0", cfg.tone)} aria-label={cfg.label} />
            <span>{s.message}</span>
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
    <Card>
      <CardHeader>
        <CardTitle>Tín hiệu phân tích</CardTitle>
        <CardDescription>
          {TREND[ta.trend]} · điểm kỹ thuật {ta.score}/100 · điểm cơ bản {data.fundamental.score.score ?? "—"}/100
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div>
          <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Kỹ thuật</h3>
          <SignalList signals={ta.signals} />
        </div>
        <Separator />
        <div>
          <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Cơ bản</h3>
          <SignalList signals={data.fundamental.signals} />
        </div>
        <Separator />
        <dl className="grid grid-cols-3 gap-x-4 gap-y-2 text-sm tabular-nums">
          <div><dt className="text-xs text-muted-foreground">RSI(14)</dt><dd className="font-medium">{formatNumber(ind.rsi14, 1)}</dd></div>
          <div><dt className="text-xs text-muted-foreground">MACD hist</dt><dd className="font-medium">{formatNumber(ind.macd_hist, 3)}</dd></div>
          <div><dt className="text-xs text-muted-foreground">MA200</dt><dd className="font-medium">{formatPrice(ind.ma200)}</dd></div>
          {returns.map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-muted-foreground">Lợi suất {k.replace("M", " tháng").replace("1Y", "1 năm")}</dt>
              <dd className={cn("font-medium", v != null && (v >= 0 ? "text-up-text" : "text-down-text"))}>
                {formatPercent(v, 1, true)}
              </dd>
            </div>
          ))}
          <div><dt className="text-xs text-muted-foreground">Cao 52 tuần</dt><dd className="font-medium">{formatPrice(ta.price.high_52w)}</dd></div>
          <div><dt className="text-xs text-muted-foreground">Thấp 52 tuần</dt><dd className="font-medium">{formatPrice(ta.price.low_52w)}</dd></div>
        </dl>
      </CardContent>
    </Card>
  );
}
