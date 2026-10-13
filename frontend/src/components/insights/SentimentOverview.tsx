"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useChartColors } from "@/hooks/useChartColors";
import type { Insights } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

import { SENTIMENT, SENTIMENT_ORDER, SentimentTag, scoreToLabel } from "./sentiment";

const SERIES = [
  { key: "positive", label: "POSITIVE", color: "up" },
  { key: "neutral", label: "NEUTRAL", color: "neutral-mark" },
  { key: "negative", label: "NEGATIVE", color: "down" },
] as const;

export function SentimentOverview({ data }: { data: Insights }) {
  const c = useChartColors();
  const [view, setView] = useState<"chart" | "table">("chart");
  const s = data.sentiment;
  const weeks = s.weekly.map((w) => ({ ...w, label: formatDate(w.week_start).slice(0, 5) }));
  const axis = { stroke: c["chart-axis"], fontSize: 11, tickLine: false, axisLine: false } as const;
  const counts = { POSITIVE: s.positive, NEUTRAL: s.neutral, NEGATIVE: s.negative };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Cảm xúc tin tức {data.days} ngày</CardTitle>
        <CardDescription>
          {s.count} tin CafeF · điểm mỗi tin = P(tích cực) − P(tiêu cực), từ −1 đến +1
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* Ô số liệu: nhãn tổng hợp + số tin theo từng nhãn */}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border p-3">
            <div className="text-xs text-muted-foreground">Xu hướng chung</div>
            {s.tone ? (
              <SentimentTag
                label={scoreToLabel(s.average_score ?? 0)}
                className="mt-1 text-base [&_svg]:size-4"
              />
            ) : (
              <div className="mt-1 text-base">—</div>
            )}
            <div className="mt-0.5 text-xs text-muted-foreground tabular-nums">
              điểm TB {s.average_score != null ? `${s.average_score > 0 ? "+" : ""}${formatNumber(s.average_score, 2)}` : "—"}
            </div>
          </div>
          {SENTIMENT_ORDER.map((label) => {
            const { icon: Icon, text, label: name } = SENTIMENT[label];
            return (
              <div key={label} className="rounded-lg border p-3">
                <div className={cn("inline-flex items-center gap-1 text-xs font-medium", text)}>
                  <Icon className="size-3.5" aria-hidden />
                  {name}
                </div>
                <div className="mt-1 text-2xl font-semibold tabular-nums">{counts[label]}</div>
                <div className="text-xs text-muted-foreground tabular-nums">
                  {s.count ? formatNumber((counts[label] / s.count) * 100, 0) : 0}% số tin
                </div>
              </div>
            );
          })}
        </div>

        {weeks.length > 0 && (
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                {SERIES.map((ser) => (
                  <span key={ser.key} className="inline-flex items-center gap-1.5">
                    <span className="size-2.5 rounded-sm" style={{ background: c[ser.color] }} aria-hidden />
                    {SENTIMENT[ser.label].label}
                  </span>
                ))}
              </div>
              <div className="flex gap-1">
                <Button size="xs" variant={view === "chart" ? "secondary" : "ghost"} onClick={() => setView("chart")}>
                  Biểu đồ
                </Button>
                <Button size="xs" variant={view === "table" ? "secondary" : "ghost"} onClick={() => setView("table")}>
                  Bảng
                </Button>
              </div>
            </div>

            {view === "chart" ? (
              <div className="h-48 w-full" aria-label="Số tin theo tuần, chia theo cảm xúc">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={weeks} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
                    <CartesianGrid vertical={false} stroke={c["chart-grid"]} />
                    <XAxis dataKey="label" {...axis} />
                    <YAxis {...axis} width={28} allowDecimals={false} />
                    <Tooltip
                      cursor={{ fill: c["chart-grid"], fillOpacity: 0.5 }}
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const w = payload[0].payload as (typeof weeks)[number];
                        return (
                          <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
                            <div className="mb-1 text-muted-foreground">Tuần từ {formatDate(w.week_start)}</div>
                            {SERIES.map((ser) => (
                              <div key={ser.key} className="flex items-center gap-2">
                                <span className="size-2 rounded-sm" style={{ background: c[ser.color] }} aria-hidden />
                                <span className="w-4 font-semibold tabular-nums">{w[ser.key]}</span>
                                <span className="text-muted-foreground">{SENTIMENT[ser.label].label}</span>
                              </div>
                            ))}
                            <div className="mt-1 text-muted-foreground tabular-nums">
                              Điểm TB {w.average_score > 0 ? "+" : ""}
                              {formatNumber(w.average_score, 2)}
                            </div>
                          </div>
                        );
                      }}
                    />
                    {SERIES.map((ser) => (
                      <Bar
                        key={ser.key}
                        dataKey={ser.key}
                        stackId="sentiment"
                        fill={c[ser.color]}
                        // Khe 2px màu nền giữa các đoạn xếp chồng
                        stroke={c.surface}
                        strokeWidth={1}
                        maxBarSize={28}
                        isAnimationActive={false}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="overflow-x-auto rounded-md border">
                <Table className="tabular-nums">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Tuần từ</TableHead>
                      {SERIES.map((ser) => (
                        <TableHead key={ser.key} className="text-right">
                          {SENTIMENT[ser.label].label}
                        </TableHead>
                      ))}
                      <TableHead className="text-right">Điểm TB</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {weeks.map((w) => (
                      <TableRow key={w.week_start}>
                        <TableCell>{formatDate(w.week_start)}</TableCell>
                        <TableCell className="text-right">{w.positive}</TableCell>
                        <TableCell className="text-right">{w.neutral}</TableCell>
                        <TableCell className="text-right">{w.negative}</TableCell>
                        <TableCell className="text-right">
                          {w.average_score > 0 ? "+" : ""}
                          {formatNumber(w.average_score, 2)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
