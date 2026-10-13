"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useChartColors } from "@/hooks/useChartColors";
import { useFinancials } from "@/hooks/useStockData";
import type { FinancialPeriod } from "@/lib/api";
import { formatBillion, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

const label = (p: FinancialPeriod) => (p.quarter ? `Q${p.quarter}/${String(p.year).slice(2)}` : String(p.year));

const ROWS: { key: keyof FinancialPeriod; label: string; fmt: (v: number | null | undefined) => string }[] = [
  { key: "revenue", label: "Doanh thu", fmt: formatBillion },
  { key: "net_income", label: "LNST cổ đông mẹ", fmt: formatBillion },
  { key: "net_margin", label: "Biên LN ròng", fmt: (v) => formatPercent(v) },
  { key: "gross_margin", label: "Biên LN gộp", fmt: (v) => formatPercent(v) },
  { key: "roe", label: "ROE", fmt: (v) => formatPercent(v) },
  { key: "roa", label: "ROA", fmt: (v) => formatPercent(v) },
  { key: "eps", label: "EPS (đ)", fmt: (v) => formatNumber(v, 0) },
  { key: "pe", label: "P/E", fmt: (v) => formatNumber(v) },
  { key: "pb", label: "P/B", fmt: (v) => formatNumber(v) },
  { key: "debt_to_equity", label: "Nợ/VCSH", fmt: (v) => formatNumber(v) },
  { key: "operating_cash_flow", label: "Dòng tiền HĐKD", fmt: formatBillion },
];

const SERIES = [
  { key: "revenue", name: "Doanh thu", color: "series-1" },
  { key: "net_income", name: "LNST cổ đông mẹ", color: "series-2" },
] as const;

export function FinancialChart({ ticker }: { ticker: string }) {
  const [period, setPeriod] = useState<"year" | "quarter">("year");
  const { data, isLoading, isFetching } = useFinancials(ticker, period);
  const c = useChartColors();
  const rows = (data ?? []).filter((p) => p.revenue != null || p.net_income != null);
  const axis = { stroke: c["chart-axis"], fontSize: 11, tickLine: false, axisLine: false } as const;

  return (
    <Card className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none">
      <CardHeader>
        <CardTitle>Kết quả kinh doanh</CardTitle>
        <CardDescription>
          Đơn vị tỷ đồng · {period === "quarter" ? "số liệu từng quý, chỉ số tính theo 4 quý gần nhất" : "theo năm tài chính"}
        </CardDescription>
        <CardAction className="flex gap-1">
          <Button size="xs" variant={period === "year" ? "secondary" : "ghost"} onClick={() => setPeriod("year")}>
            Năm
          </Button>
          <Button size="xs" variant={period === "quarter" ? "secondary" : "ghost"} onClick={() => setPeriod("quarter")}>
            Quý
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className={cn("flex flex-col gap-4 transition-opacity", isFetching && !isLoading && "opacity-60")}>
        {isLoading ? (
          <Skeleton className="h-64 w-full" />
        ) : (
          <>
            {/* Legend */}
            <div className="flex gap-4 text-xs text-muted-foreground">
              {SERIES.map((s) => (
                <span key={s.key} className="inline-flex items-center gap-1.5">
                  <span className="size-2.5 rounded-sm" style={{ background: c[s.color] }} aria-hidden />
                  {s.name}
                </span>
              ))}
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rows.map((p) => ({ ...p, label: label(p) }))} barGap={2} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke={c["chart-grid"]} />
                  <XAxis dataKey="label" {...axis} />
                  <YAxis
                    {...axis}
                    width={56}
                    tickFormatter={(v: number) => (Math.abs(v) >= 1000 ? `${formatNumber(v / 1000, 0)}N tỷ` : formatNumber(v, 0))}
                  />
                  <Tooltip
                    cursor={{ fill: c["chart-grid"], fillOpacity: 0.5 }}
                    content={({ active, payload, label: l }) => {
                      if (!active || !payload?.length) return null;
                      return (
                        <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
                          <div className="mb-1 text-muted-foreground">{l}</div>
                          {payload.map((item) => (
                            <div key={String(item.dataKey)} className="flex items-center gap-2">
                              <span className="h-0.5 w-3 rounded" style={{ background: item.color }} aria-hidden />
                              <span className="font-semibold tabular-nums">{formatBillion(item.value as number)}</span>
                              <span className="text-muted-foreground">{item.name}</span>
                            </div>
                          ))}
                        </div>
                      );
                    }}
                  />
                  {SERIES.map((s) => (
                    <Bar
                      key={s.key}
                      dataKey={s.key}
                      name={s.name}
                      fill={c[s.color]}
                      maxBarSize={24}
                      radius={[4, 4, 0, 0]}
                      isAnimationActive={false}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Bảng số liệu xen kẽ 2 màu dòng (Style Excel Table) */}
            <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
              <Table className="tabular-nums text-xs">
                <TableHeader>
                  <TableRow className="bg-slate-100/80 dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800">
                    <TableHead className="sticky left-0 z-10 bg-slate-100 dark:bg-slate-900 font-bold text-slate-700 dark:text-slate-200">
                      Chỉ tiêu
                    </TableHead>
                    {rows.map((p) => (
                      <TableHead key={label(p)} className="text-right font-bold text-slate-700 dark:text-slate-200">
                        {label(p)}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {ROWS.map((r, index) => {
                    const isEven = index % 2 === 0;
                    return (
                      <TableRow
                        key={r.key}
                        className={cn(
                          "transition-colors hover:bg-indigo-50/50 dark:hover:bg-indigo-950/30",
                          isEven ? "bg-white dark:bg-slate-950" : "bg-slate-50/80 dark:bg-slate-900/40"
                        )}
                      >
                        <TableCell
                          className={cn(
                            "sticky left-0 z-10 font-medium whitespace-nowrap border-r border-slate-100 dark:border-slate-800/60",
                            isEven ? "bg-white dark:bg-slate-950" : "bg-slate-50 dark:bg-slate-900"
                          )}
                        >
                          {r.label}
                        </TableCell>
                        {rows.map((p) => (
                          <TableCell key={label(p)} className="text-right whitespace-nowrap">
                            {r.fmt(p[r.key] as number | null)}
                          </TableCell>
                        ))}
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}