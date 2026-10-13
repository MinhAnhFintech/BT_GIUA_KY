"use client";

import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  LineSeries,
  LineStyle,
  type MouseEventParams,
  type Time,
  createChart,
} from "lightweight-charts";
import { useTheme } from "next-themes";
import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { PriceBar } from "@/lib/api";
import { formatDate, formatNumber, formatPercent, formatPrice, formatVolume } from "@/lib/format";
import { cn } from "@/lib/utils";

const RANGES = [
  { key: "3M", label: "3T", months: 3 },
  { key: "6M", label: "6T", months: 6 },
  { key: "1Y", label: "1N", months: 12 },
  { key: "ALL", label: "Tất cả", months: null },
] as const;
type RangeKey = (typeof RANGES)[number]["key"];

const MA_SERIES = [
  { key: "ma20", label: "MA20", color: "--series-1" },
  { key: "ma50", label: "MA50", color: "--series-2" },
  { key: "ma200", label: "MA200", color: "--series-3" },
] as const;

const PANE_HEIGHTS = { price: 340, volume: 70, rsi: 90, macd: 100 };

function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function withAlpha(hex: string, alpha: number) {
  const a = Math.round(alpha * 255).toString(16).padStart(2, "0");
  return `${hex}${a}`;
}

function shiftMonths(isoDate: string, months: number) {
  const d = new Date(`${isoDate}T00:00:00`);
  d.setMonth(d.getMonth() - months);
  return d.toISOString().slice(0, 10);
}

interface Series {
  candles: ISeriesApi<"Candlestick">;
  ma: Record<string, ISeriesApi<"Line">>;
  volume: ISeriesApi<"Histogram">;
  rsi: ISeriesApi<"Line">;
  macd: ISeriesApi<"Line">;
  signal: ISeriesApi<"Line">;
  hist: ISeriesApi<"Histogram">;
}

export function CandlestickChart({ bars }: { bars: PriceBar[] }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<Series | null>(null);
  const { resolvedTheme } = useTheme();
  const [range, setRange] = useState<RangeKey>("6M");
  const [hovered, setHovered] = useState<PriceBar | null>(null);
  const [view, setView] = useState<"chart" | "table">("chart");

  const byTime = useMemo(() => new Map(bars.map((b, i) => [b.time, { bar: b, prev: bars[i - 1] }])), [bars]);
  const shown = hovered ?? bars[bars.length - 1];
  const shownPrev = shown ? byTime.get(shown.time)?.prev : undefined;

  // Tạo chart + series một lần cho mỗi bộ dữ liệu
  useEffect(() => {
    const el = containerRef.current;
    if (!el || bars.length === 0) return;

    const priceFormat = { type: "custom" as const, formatter: (p: number) => formatPrice(p), minMove: 0.01 };
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, fontFamily: "inherit", fontSize: 11 },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, rightOffset: 4, minBarSpacing: 2 },
      localization: { locale: "vi-VN", dateFormat: "dd/MM/yyyy" },
    });

    // Đường giá đóng cửa gần nhất: nét liền mảnh (không dùng nét đứt cho đường tham chiếu)
    const candles = chart.addSeries(CandlestickSeries, {
      borderVisible: false,
      priceFormat,
      priceLineStyle: LineStyle.Solid,
      priceLineWidth: 1,
    });
    const ma = Object.fromEntries(
      MA_SERIES.map((m) => [
        m.key,
        chart.addSeries(LineSeries, {
          lineWidth: 2,
          priceLineVisible: false,
          crosshairMarkerVisible: false,
          lastValueVisible: true, // nhãn giá trị ở trục: kênh định danh không chỉ dựa vào màu
          priceFormat,
        }),
      ]),
    );
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceLineVisible: false }, 1);
    const rsi = chart.addSeries(
      LineSeries,
      { lineWidth: 2, priceLineVisible: false, title: "RSI14", priceFormat: { type: "price", precision: 1, minMove: 0.1 } },
      2,
    );
    const hist = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 3);
    const macd = chart.addSeries(
      LineSeries,
      { lineWidth: 2, priceLineVisible: false, title: "MACD", priceFormat: { type: "price", precision: 2, minMove: 0.01 } },
      3,
    );
    const signal = chart.addSeries(
      LineSeries,
      { lineWidth: 1, priceLineVisible: false, title: "Signal", priceFormat: { type: "price", precision: 2, minMove: 0.01 } },
      3,
    );

    candles.setData(bars.map((b) => ({ time: b.time as Time, open: b.open, high: b.high, low: b.low, close: b.close })));
    for (const m of MA_SERIES) {
      ma[m.key].setData(bars.filter((b) => b[m.key] != null).map((b) => ({ time: b.time as Time, value: b[m.key]! })));
    }
    rsi.setData(bars.filter((b) => b.rsi14 != null).map((b) => ({ time: b.time as Time, value: b.rsi14! })));
    macd.setData(bars.filter((b) => b.macd != null).map((b) => ({ time: b.time as Time, value: b.macd! })));
    signal.setData(bars.filter((b) => b.macd_signal != null).map((b) => ({ time: b.time as Time, value: b.macd_signal! })));

    // Tỷ lệ chiều cao các khung (autoSize co giãn theo container, nên dùng stretch factor thay vì px cố định)
    const panes = chart.panes();
    const heights = [PANE_HEIGHTS.price, PANE_HEIGHTS.volume, PANE_HEIGHTS.rsi, PANE_HEIGHTS.macd];
    panes.forEach((pane, i) => pane.setStretchFactor(heights[i] ?? 100));

    const onMove = (param: MouseEventParams<Time>) => {
      setHovered(param.time ? (byTime.get(param.time as string)?.bar ?? null) : null);
    };
    chart.subscribeCrosshairMove(onMove);

    chartRef.current = chart;
    seriesRef.current = { candles, ma, volume, rsi, macd, signal, hist };
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, [bars, byTime]);

  // Màu theo theme: đọc token CSS (sáng/tối là 2 bộ màu đã kiểm định riêng, không tự đảo màu)
  useEffect(() => {
    const chart = chartRef.current;
    const s = seriesRef.current;
    if (!chart || !s) return;
    const up = cssVar("--up");
    const down = cssVar("--down");
    const grid = cssVar("--chart-grid");
    const axis = cssVar("--chart-axis");

    chart.applyOptions({
      layout: { textColor: axis, panes: { separatorColor: grid, separatorHoverColor: grid } },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      crosshair: { vertLine: { color: axis, labelBackgroundColor: axis }, horzLine: { color: axis, labelBackgroundColor: axis } },
    });
    s.candles.applyOptions({ upColor: up, downColor: down, wickUpColor: up, wickDownColor: down });
    for (const m of MA_SERIES) s.ma[m.key].applyOptions({ color: cssVar(m.color) });
    s.rsi.applyOptions({ color: cssVar("--series-1") });
    s.macd.applyOptions({ color: cssVar("--series-1") });
    s.signal.applyOptions({ color: cssVar("--series-2") });

    s.volume.setData(
      bars.map((b, i) => ({
        time: b.time as Time,
        value: b.volume,
        color: withAlpha(i > 0 && b.close < bars[i - 1].close ? down : up, 0.45),
      })),
    );
    s.hist.setData(
      bars
        .filter((b) => b.macd_hist != null)
        .map((b) => ({ time: b.time as Time, value: b.macd_hist!, color: withAlpha(b.macd_hist! >= 0 ? up : down, 0.55) })),
    );
    // Ngưỡng RSI 70/30: đường liền mảnh (không dùng nét đứt)
    const lines = [70, 30].map((price) =>
      s.rsi.createPriceLine({ price, color: axis, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "" }),
    );
    // Khi unmount (vd chuyển tab), effect tạo chart dọn trước và đã gọi chart.remove():
    // series lúc đó đã bị huỷ, gọi removePriceLine sẽ ném "Object is disposed"
    return () => {
      if (seriesRef.current === s) lines.forEach((l) => s.rsi.removePriceLine(l));
    };
  }, [bars, resolvedTheme]);

  // Khoảng thời gian hiển thị
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || bars.length === 0) return;
    const preset = RANGES.find((r) => r.key === range)!;
    const last = bars[bars.length - 1].time;
    if (preset.months == null) chart.timeScale().fitContent();
    else chart.timeScale().setVisibleRange({ from: shiftMonths(last, preset.months) as Time, to: last as Time });
  }, [range, bars]);

  const change = shown && shownPrev ? (shown.close / shownPrev.close - 1) * 100 : null;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="group" aria-label="Khoảng thời gian">
          {RANGES.map((r) => (
            <Button
              key={r.key}
              size="xs"
              variant={range === r.key ? "secondary" : "ghost"}
              aria-pressed={range === r.key}
              onClick={() => {
                setRange(r.key);
                setView("chart");
              }}
            >
              {r.label}
            </Button>
          ))}
        </div>
        <div className="ml-auto flex gap-1" role="group" aria-label="Kiểu hiển thị">
          <Button size="xs" variant={view === "chart" ? "secondary" : "ghost"} onClick={() => setView("chart")}>
            Biểu đồ
          </Button>
          <Button size="xs" variant={view === "table" ? "secondary" : "ghost"} onClick={() => setView("table")}>
            Bảng
          </Button>
        </div>
      </div>

      {/* Chú giải động: giá trị lên trước, nhãn theo sau; khoá màu là vạch ngắn */}
      {shown && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-live="polite">
          <span className="font-medium text-foreground">{formatDate(shown.time)}</span>
          {(["open", "high", "low", "close"] as const).map((k) => (
            <span key={k}>
              {{ open: "Mở", high: "Cao", low: "Thấp", close: "Đóng" }[k]}{" "}
              <span className="font-medium text-foreground tabular-nums">{formatPrice(shown[k])}</span>
            </span>
          ))}
          <span className={cn("tabular-nums", change != null && (change >= 0 ? "text-up-text" : "text-down-text"))}>
            {formatPercent(change, 2, true)}
          </span>
          <span>
            KL <span className="font-medium text-foreground tabular-nums">{formatVolume(shown.volume)}</span>
          </span>
          {MA_SERIES.map((m) => (
            <span key={m.key} className="inline-flex items-center gap-1">
              <span className="inline-block h-0.5 w-3 rounded" style={{ background: `var(${m.color})` }} aria-hidden />
              {m.label} <span className="font-medium text-foreground tabular-nums">{formatPrice(shown[m.key])}</span>
            </span>
          ))}
          <span>
            RSI <span className="font-medium text-foreground tabular-nums">{formatNumber(shown.rsi14, 1)}</span>
          </span>
        </div>
      )}

      <div className={cn(view === "table" && "hidden")}>
        <div
          ref={containerRef}
          className="w-full"
          style={{ height: Object.values(PANE_HEIGHTS).reduce((a, b) => a + b, 0) + 40 }}
          role="img"
          aria-label="Biểu đồ nến giá cổ phiếu kèm MA20/50/200, khối lượng, RSI và MACD"
        />
        <div className="mt-1 flex flex-wrap gap-x-4 text-[11px] text-muted-foreground">
          <span>Khung dưới: Khối lượng · RSI(14) với ngưỡng 70/30 · MACD(12,26,9)</span>
        </div>
      </div>

      {view === "table" && (
        <div className="max-h-[560px] overflow-auto rounded-md border">
          <Table>
            <TableHeader className="sticky top-0 bg-background">
              <TableRow>
                <TableHead>Ngày</TableHead>
                <TableHead className="text-right">Mở</TableHead>
                <TableHead className="text-right">Cao</TableHead>
                <TableHead className="text-right">Thấp</TableHead>
                <TableHead className="text-right">Đóng</TableHead>
                <TableHead className="text-right">%</TableHead>
                <TableHead className="text-right">Khối lượng</TableHead>
                <TableHead className="text-right">RSI</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="tabular-nums">
              {[...bars].reverse().slice(0, 120).map((b) => {
                const prev = byTime.get(b.time)?.prev;
                const pct = prev ? (b.close / prev.close - 1) * 100 : null;
                return (
                  <TableRow key={b.time}>
                    <TableCell>{formatDate(b.time)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.open)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.high)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.low)}</TableCell>
                    <TableCell className="text-right font-medium">{formatPrice(b.close)}</TableCell>
                    <TableCell className={cn("text-right", pct != null && (pct >= 0 ? "text-up-text" : "text-down-text"))}>
                      {formatPercent(pct, 2, true)}
                    </TableCell>
                    <TableCell className="text-right">{formatVolume(b.volume)}</TableCell>
                    <TableCell className="text-right">{formatNumber(b.rsi14, 1)}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
