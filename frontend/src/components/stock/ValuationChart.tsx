"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useChartColors } from "@/hooks/useChartColors";
import type { Valuation } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";

export function ValuationChart({ valuation }: { valuation: Valuation | null | undefined }) {
  const c = useChartColors();
  if (!valuation) return null;

  const key = valuation.primary_metric;
  const stats = key === "pb" ? valuation.pb : valuation.pe;
  const points = valuation.history.filter((p) => p[key] != null).map((p) => ({ date: p.date, value: p[key] as number }));
  if (points.length < 10 || stats.median == null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Dải định giá {valuation.method}</CardTitle>
          <CardDescription>Chưa đủ lịch sử để dựng dải định giá.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const axis = { stroke: c["chart-axis"], fontSize: 11, tickLine: false, axisLine: false } as const;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Dải định giá {valuation.method} theo lịch sử</CardTitle>
        <CardDescription>
          Hiện tại {formatNumber(stats.current)}x · bách phân vị {formatNumber(stats.percentile, 0)} · vùng nhạt = P25–P75 (
          {formatNumber(stats.p25)}x – {formatNumber(stats.p75)}x), đường ngang = trung vị {formatNumber(stats.median)}x
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={c["chart-grid"]} />
              <XAxis
                dataKey="date"
                {...axis}
                minTickGap={48}
                tickFormatter={(d: string) => `${d.slice(5, 7)}/${d.slice(2, 4)}`}
              />
              {/* P/B thường < 10: giữ 1 chữ số thập phân để nhãn trục không bị trùng (2x, 2x...) */}
              <YAxis
                {...axis}
                width={44}
                domain={["auto", "auto"]}
                tickFormatter={(v: number) => `${formatNumber(v, (stats.max ?? 0) < 10 ? 1 : 0)}x`}
              />
              <ReferenceArea y1={stats.p25 ?? undefined} y2={stats.p75 ?? undefined} fill={c["series-1"]} fillOpacity={0.1} />
              <ReferenceLine
                y={stats.median}
                stroke={c["chart-axis"]}
                label={{ value: `Trung vị ${formatNumber(stats.median, 1)}x`, position: "insideTopRight", fill: c["chart-axis"], fontSize: 10 }}
              />
              <Tooltip
                cursor={{ stroke: c["chart-axis"], strokeWidth: 1 }}
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null;
                  const p = payload[0].payload as { date: string; value: number };
                  return (
                    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
                      <div className="text-sm font-semibold tabular-nums">{formatNumber(p.value)}x</div>
                      <div className="text-muted-foreground">
                        {valuation.method} · {formatDate(p.date)}
                      </div>
                    </div>
                  );
                }}
              />
              <Line
                type="monotone"
                dataKey="value"
                stroke={c["series-1"]}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, stroke: c.surface, strokeWidth: 2 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-2 text-[11px] text-muted-foreground">
          {valuation.method} theo ngày = giá × {formatNumber(valuation.shares_outstanding / 1e6, 1)} triệu CP / (
          {valuation.method === "P/E" ? "LNST 4 quý" : "VCSH"}) đã công bố tại ngày đó. Dao động lịch sử {formatNumber(stats.min)}x –{" "}
          {formatNumber(stats.max)}x.
        </p>
      </CardContent>
    </Card>
  );
}
