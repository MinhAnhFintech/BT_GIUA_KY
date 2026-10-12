"use client";

import { Minus, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChangeText } from "@/components/common/ChangeText";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useScreener } from "@/hooks/useStockData";
import type { ScreenerItem } from "@/lib/api";
import { formatNumber, formatPercent, formatPrice } from "@/lib/format";
import { cn } from "@/lib/utils";

const ACTIONS = {
  MUA: { icon: TrendingUp, tone: "text-up-text" },
  "NẮM GIỮ": { icon: Minus, tone: "text-warn-text" },
  BÁN: { icon: TrendingDown, tone: "text-down-text" },
} as const;
type Action = keyof typeof ACTIONS;
const TREND = { UPTREND: "Tăng", DOWNTREND: "Giảm", SIDEWAYS: "Đi ngang" } as const;

function ActionLabel({ action }: { action: Action }) {
  const { icon: Icon, tone } = ACTIONS[action];
  return (
    <span className={cn("inline-flex items-center gap-1 font-semibold", tone)}>
      <Icon className="size-4" aria-hidden />
      {action}
    </span>
  );
}

export default function HomePage() {
  const router = useRouter();
  const { data, isLoading, error } = useScreener();
  const [filter, setFilter] = useState<Action | "ALL">("ALL");
  const items = data ?? [];
  const counts = Object.fromEntries((Object.keys(ACTIONS) as Action[]).map((a) => [a, items.filter((i) => i.action === a).length]));
  const rows = filter === "ALL" ? items : items.filter((i) => i.action === filter);

  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Cơ hội đầu tư rổ VN30</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Xếp hạng theo điểm tổng hợp = 60% cơ bản (Piotroski, ROE, tăng trưởng, định giá lịch sử) + 40% kỹ thuật (xu
          hướng, MACD, RSI). Bấm một mã để xem phân tích chi tiết.
        </p>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {(Object.keys(ACTIONS) as Action[]).map((a) => (
          <Card key={a} size="sm">
            <CardContent className="flex flex-col gap-1">
              <ActionLabel action={a} />
              <span className="text-3xl font-semibold">{isLoading ? "…" : counts[a]}</span>
              <span className="text-xs text-muted-foreground">mã</span>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Bảng xếp hạng</CardTitle>
          <CardDescription>Giá đóng cửa phiên gần nhất, đơn vị đồng. Vùng giá tham chiếu: bội số định giá quay về P25 lịch sử.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <div className="flex gap-1" role="group" aria-label="Lọc theo khuyến nghị">
            {(["ALL", ...Object.keys(ACTIONS)] as (Action | "ALL")[]).map((f) => (
              <Button key={f} size="xs" variant={filter === f ? "secondary" : "ghost"} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f === "ALL" ? `Tất cả (${items.length})` : `${f} (${counts[f] ?? 0})`}
              </Button>
            ))}
          </div>

          {error ? (
            <p className="text-sm text-down-text">Không tải được bảng xếp hạng: {error.message}</p>
          ) : isLoading ? (
            <div className="flex flex-col gap-2">
              {Array.from({ length: 10 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table className="tabular-nums">
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-6">#</TableHead>
                    <TableHead>Mã</TableHead>
                    <TableHead className="text-right">Giá</TableHead>
                    <TableHead className="text-right">+/-</TableHead>
                    <TableHead>Khuyến nghị</TableHead>
                    <TableHead className="min-w-24">Điểm</TableHead>
                    <TableHead className="text-right">Cơ bản</TableHead>
                    <TableHead className="text-right">Kỹ thuật</TableHead>
                    <TableHead>Xu hướng</TableHead>
                    <TableHead className="text-right">Định giá</TableHead>
                    <TableHead className="text-right">ROE</TableHead>
                    <TableHead className="text-right">F-Score</TableHead>
                    <TableHead className="text-right">Tham chiếu</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((item: ScreenerItem) => (
                    <TableRow
                      key={item.ticker}
                      className="cursor-pointer"
                      onClick={() => router.push(`/stocks/${item.ticker}`)}
                    >
                      <TableCell className="text-muted-foreground">{items.indexOf(item) + 1}</TableCell>
                      <TableCell>
                        <Link href={`/stocks/${item.ticker}`} className="font-semibold hover:underline" onClick={(e) => e.stopPropagation()}>
                          {item.ticker}
                        </Link>
                        <div className="max-w-32 truncate text-xs text-muted-foreground">{item.short_name}</div>
                      </TableCell>
                      <TableCell className="text-right font-medium">{formatPrice(item.close)}</TableCell>
                      <TableCell className="text-right">
                        <ChangeText pct={item.change_pct} showIcon={false} />
                      </TableCell>
                      <TableCell>
                        <ActionLabel action={item.action} />
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <span className="w-6 font-medium">{item.score}</span>
                          <div className="h-1.5 flex-1 rounded-full bg-muted" aria-hidden>
                            <div className="h-full rounded-full bg-series-1" style={{ width: `${item.score}%` }} />
                          </div>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">{item.fundamental_score ?? "—"}</TableCell>
                      <TableCell className="text-right">{item.technical_score}</TableCell>
                      <TableCell>{TREND[item.trend]}</TableCell>
                      <TableCell className="text-right whitespace-nowrap">
                        {item.valuation_multiple != null ? `${item.valuation_method} ${formatNumber(item.valuation_multiple)}x` : "—"}
                        {item.valuation_percentile != null && (
                          <div className="text-xs text-muted-foreground">bpv {formatNumber(item.valuation_percentile, 0)}</div>
                        )}
                      </TableCell>
                      <TableCell className="text-right">{formatPercent(item.roe)}</TableCell>
                      <TableCell className="text-right">{item.piotroski ?? "—"}</TableCell>
                      <TableCell className="text-right">
                        <ChangeText pct={item.upside_low_pct} showIcon={false} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
