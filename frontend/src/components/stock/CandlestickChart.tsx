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
import { RotateCcw } from "lucide-react";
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

/* Màu cố định cho từng chỉ báo: chip bật/tắt, đường trên biểu đồ và chú giải dùng chung một màu */
const COLORS = {
  ma20: "#f59e0b", // vàng
  ma50: "#3b82f6", // xanh dương
  ma200: "#d946ef", // hồng tím
  volume: "#0ea5e9", // xanh da trời
  rsi: "#8b5cf6", // tím
  macd: "#06b6d4", // xanh ngọc
  signal: "#f97316", // cam
} as const;

const MA_SERIES = [
  { key: "ma20", label: "MA20", color: COLORS.ma20 },
  { key: "ma50", label: "MA50", color: COLORS.ma50 },
  { key: "ma200", label: "MA200", color: COLORS.ma200 },
] as const;

type IndKey = "ma20" | "ma50" | "ma200" | "volume" | "rsi" | "macd";
type IndState = Record<IndKey, boolean>;

const INDICATORS: { key: IndKey; label: string; color: string; hint: string }[] = [
  { key: "ma20", label: "MA20", color: COLORS.ma20, hint: "Trung bình giá 20 phiên: xu hướng ngắn hạn" },
  { key: "ma50", label: "MA50", color: COLORS.ma50, hint: "Trung bình giá 50 phiên: xu hướng trung hạn" },
  { key: "ma200", label: "MA200", color: COLORS.ma200, hint: "Trung bình giá 200 phiên: xu hướng dài hạn" },
  { key: "volume", label: "Khối lượng", color: COLORS.volume, hint: "Khối lượng giao dịch mỗi phiên" },
  { key: "rsi", label: "RSI 14", color: COLORS.rsi, hint: "Sức mạnh giá: trên 70 là quá mua, dưới 30 là quá bán" },
  { key: "macd", label: "MACD", color: COLORS.macd, hint: "Động lượng xu hướng: MACD cắt lên Signal là tín hiệu tăng" },
];

const ALL_ON: IndState = { ma20: true, ma50: true, ma200: true, volume: true, rsi: true, macd: true };
const ALL_OFF: IndState = { ma20: false, ma50: false, ma200: false, volume: false, rsi: false, macd: false };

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
  volume?: ISeriesApi<"Histogram">;
  rsi?: ISeriesApi<"Line">;
  macd?: ISeriesApi<"Line">;
  signal?: ISeriesApi<"Line">;
  hist?: ISeriesApi<"Histogram">;
}

function Chip({
  on,
  color,
  label,
  hint,
  onClick,
}: {
  on: boolean;
  color: string;
  label: string;
  hint: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      title={hint}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-all",
        on ? "text-foreground shadow-sm" : "border-border text-muted-foreground opacity-60 hover:opacity-100",
      )}
      style={on ? { borderColor: color, background: `color-mix(in srgb, ${color} 16%, transparent)` } : undefined}
    >
      <span className="size-2 rounded-full" style={{ background: color }} aria-hidden />
      {label}
    </button>
  );
}

function Pill({ tone, children }: { tone: "up" | "down" | "flat"; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        "rounded-full px-2 py-0.5 text-[11px] font-semibold",
        tone === "up" && "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
        tone === "down" && "bg-rose-500/15 text-rose-700 dark:text-rose-300",
        tone === "flat" && "bg-slate-500/15 text-slate-600 dark:text-slate-300",
      )}
    >
      {children}
    </span>
  );
}

export function CandlestickChart({ bars }: { bars: PriceBar[] }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<Series | null>(null);
  const { resolvedTheme } = useTheme();
  const [range, setRange] = useState<RangeKey>("6M");
  const [hovered, setHovered] = useState<PriceBar | null>(null);
  const [view, setView] = useState<"chart" | "table">("chart");
  const [ind, setInd] = useState<IndState>(ALL_ON);

  const byTime = useMemo(() => new Map(bars.map((b, i) => [b.time, { bar: b, prev: bars[i - 1] }])), [bars]);
  const shown = hovered ?? bars[bars.length - 1];
  const shownPrev = shown ? byTime.get(shown.time)?.prev : undefined;

  const toggle = (k: IndKey) => setInd((s) => ({ ...s, [k]: !s[k] }));

  // Tạo chart + series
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
          color: m.color,
          lineWidth: 2,
          priceLineVisible: false,
          crosshairMarkerVisible: false,
          lastValueVisible: true,
          priceFormat,
        }),
      ]),
    );

    let pane = 1;
    const heights = [PANE_HEIGHTS.price];

    let volume: Series["volume"];
    if (ind.volume) {
      volume = chart.addSeries(
        HistogramSeries,
        { priceFormat: { type: "volume" }, priceLineVisible: false, title: "KL" },
        pane++,
      );
      heights.push(PANE_HEIGHTS.volume);
    }

    let rsi: Series["rsi"];
    if (ind.rsi) {
      rsi = chart.addSeries(
        LineSeries,
        {
          color: COLORS.rsi,
          lineWidth: 2,
          priceLineVisible: false,
          title: "RSI14",
          priceFormat: { type: "price", precision: 1, minMove: 0.1 },
        },
        pane++,
      );
      heights.push(PANE_HEIGHTS.rsi);
    }

    let hist: Series["hist"];
    let macd: Series["macd"];
    let signal: Series["signal"];
    if (ind.macd) {
      hist = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, pane);
      macd = chart.addSeries(
        LineSeries,
        {
          color: COLORS.macd,
          lineWidth: 2,
          priceLineVisible: false,
          title: "MACD",
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        },
        pane,
      );
      signal = chart.addSeries(
        LineSeries,
        {
          color: COLORS.signal,
          lineWidth: 1,
          priceLineVisible: false,
          title: "Signal",
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        },
        pane,
      );
      heights.push(PANE_HEIGHTS.macd);
    }

    candles.setData(bars.map((b) => ({ time: b.time as Time, open: b.open, high: b.high, low: b.low, close: b.close })));
    for (const m of MA_SERIES) {
      ma[m.key].setData(bars.filter((b) => b[m.key] != null).map((b) => ({ time: b.time as Time, value: b[m.key]! })));
    }
    rsi?.setData(bars.filter((b) => b.rsi14 != null).map((b) => ({ time: b.time as Time, value: b.rsi14! })));
    macd?.setData(bars.filter((b) => b.macd != null).map((b) => ({ time: b.time as Time, value: b.macd! })));
    signal?.setData(bars.filter((b) => b.macd_signal != null).map((b) => ({ time: b.time as Time, value: b.macd_signal! })));

    chart.panes().forEach((p, i) => p.setStretchFactor(heights[i] ?? 100));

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
  }, [bars, byTime, ind.volume, ind.rsi, ind.macd]);

  useEffect(() => {
    const s = seriesRef.current;
    if (!s) return;
    for (const m of MA_SERIES) s.ma[m.key].applyOptions({ visible: ind[m.key] });
  }, [bars, ind.ma20, ind.ma50, ind.ma200, ind.volume, ind.rsi, ind.macd]);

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

    s.volume?.setData(
      bars.map((b, i) => ({
        time: b.time as Time,
        value: b.volume,
        color: withAlpha(i > 0 && b.close < bars[i - 1].close ? down : up, 0.45),
      })),
    );
    s.hist?.setData(
      bars
        .filter((b) => b.macd_hist != null)
        .map((b) => ({ time: b.time as Time, value: b.macd_hist!, color: withAlpha(b.macd_hist! >= 0 ? up : down, 0.55) })),
    );

    const rsi = s.rsi;
    const lines = rsi
      ? [
          rsi.createPriceLine({ price: 70, color: down, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "Quá mua" }),
          rsi.createPriceLine({ price: 30, color: up, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "Quá bán" }),
        ]
      : [];

    return () => {
      if (rsi && seriesRef.current === s) lines.forEach((l) => rsi.removePriceLine(l));
    };
  }, [bars, resolvedTheme, ind.volume, ind.rsi, ind.macd]);

  const applyRange = () => {
    const chart = chartRef.current;
    if (!chart || bars.length === 0) return;
    const preset = RANGES.find((r) => r.key === range)!;
    const last = bars[bars.length - 1].time;
    if (preset.months == null) chart.timeScale().fitContent();
    else chart.timeScale().setVisibleRange({ from: shiftMonths(last, preset.months) as Time, to: last as Time });
  };
  
  // biome-ignore lint/correctness/useExhaustiveDependencies: applyRange đọc range/bars
  useEffect(applyRange, [range, bars, ind.volume, ind.rsi, ind.macd]);

  const change = shown && shownPrev ? (shown.close / shownPrev.close - 1) * 100 : null;

  const rsiNow = shown?.rsi14 ?? null;
  const rsiState = rsiNow == null ? null : rsiNow >= 70 ? "over" : rsiNow <= 30 ? "under" : "mid";
  const macdUp = shown?.macd_hist != null ? shown.macd_hist >= 0 : null;
  const aboveMa50 = shown?.ma50 != null ? shown.close >= shown.ma50 : null;
  const aboveMa200 = shown?.ma200 != null ? shown.close >= shown.ma200 : null;

  const paneCount = 1 + Number(ind.volume) + Number(ind.rsi) + Number(ind.macd);
  const chartHeight =
    PANE_HEIGHTS.price +
    (ind.volume ? PANE_HEIGHTS.volume : 0) +
    (ind.rsi ? PANE_HEIGHTS.rsi : 0) +
    (ind.macd ? PANE_HEIGHTS.macd : 0) +
    40;

  return (
    <div className="flex flex-col gap-3">
      {/* Hàng 1: khoảng thời gian + kiểu hiển thị (giữ nguyên màu tím nút Indigo & Fuchsia) */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="group" aria-label="Khoảng thời gian">
          {RANGES.map((r) => (
            <Button
              key={r.key}
              size="xs"
              variant="ghost"
              aria-pressed={range === r.key}
              onClick={() => {
                setRange(r.key);
                setView("chart");
              }}
              className={cn(
                "rounded-full font-medium ring-1 ring-inset",
                range === r.key
                  ? "bg-indigo-500 text-white ring-indigo-500 hover:bg-indigo-500/90"
                  : "bg-indigo-500/10 text-indigo-700 ring-indigo-500/30 dark:text-indigo-300",
              )}
            >
              {r.label}
            </Button>
          ))}
          <Button
            size="xs"
            variant="ghost"
            title="Về lại khoảng thời gian đã chọn"
            onClick={() => {
              setView("chart");
              applyRange();
            }}
          >
            <RotateCcw aria-hidden />
            Đặt lại
          </Button>
        </div>
        <div className="ml-auto flex gap-1" role="group" aria-label="Kiểu hiển thị">
          {(
            [
              ["chart", "Biểu đồ"],
              ["table", `Bảng (${bars.length})`],
            ] as const
          ).map(([k, label]) => (
            <Button
              key={k}
              size="xs"
              variant="ghost"
              aria-pressed={view === k}
              onClick={() => setView(k)}
              className={cn(
                "rounded-full font-medium ring-1 ring-inset",
                view === k
                  ? "bg-fuchsia-500 text-white ring-fuchsia-500 hover:bg-fuchsia-500/90"
                  : "bg-fuchsia-500/10 text-fuchsia-700 ring-fuchsia-500/30 dark:text-fuchsia-300",
              )}
            >
              {label}
            </Button>
          ))}
        </div>
      </div>

      {/* Hàng 2: bật/tắt chỉ báo */}
      {view === "chart" && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Chỉ báo kỹ thuật">
          <span className="mr-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">Chỉ báo</span>
          {INDICATORS.map((i) => (
            <Chip key={i.key} on={ind[i.key]} color={i.color} label={i.label} hint={i.hint} onClick={() => toggle(i.key)} />
          ))}
          <span className="mx-1 h-4 w-px bg-border" aria-hidden />
          <Button size="xs" variant="ghost" onClick={() => setInd(ALL_ON)} title="Bật tất cả chỉ báo">
            Tất cả
          </Button>
          <Button size="xs" variant="ghost" onClick={() => setInd(ALL_OFF)} title="Chỉ xem biểu đồ nến">
            Chỉ nến
          </Button>
        </div>
      )}

      {/* Khung chú giải thông số: ĐÃ ĐƯỢC ĐƯA VỀ NỀN TRẮNG TRƠN (bg-white dark:bg-slate-950) */}
      {shown && (
        <div className="flex flex-col gap-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-3 shadow-sm">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-live="polite">
            <span className="font-semibold text-foreground">{formatDate(shown.time)}</span>
            {(["open", "high", "low", "close"] as const).map((k) => (
              <span key={k}>
                {{ open: "Mở", high: "Cao", low: "Thấp", close: "Đóng" }[k]}{" "}
                <span className="font-medium text-foreground tabular-nums">{formatPrice(shown[k])}</span>
              </span>
            ))}
            <span
              className={cn(
                "font-semibold tabular-nums",
                change != null && (change >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"),
              )}
            >
              {formatPercent(change, 2, true)}
            </span>
            <span>
              KL <span className="font-medium text-foreground tabular-nums">{formatVolume(shown.volume)}</span>
            </span>
          </div>

          {(ind.ma20 || ind.ma50 || ind.ma200 || ind.rsi) && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              {MA_SERIES.filter((m) => ind[m.key]).map((m) => (
                <span key={m.key} className="inline-flex items-center gap-1">
                  <span className="inline-block h-1 w-3 rounded" style={{ background: m.color }} aria-hidden />
                  {m.label} <span className="font-medium text-foreground tabular-nums">{formatPrice(shown[m.key])}</span>
                </span>
              ))}
              {ind.rsi && (
                <span className="inline-flex items-center gap-1">
                  <span className="inline-block h-1 w-3 rounded" style={{ background: COLORS.rsi }} aria-hidden />
                  RSI <span className="font-medium text-foreground tabular-nums">{formatNumber(shown.rsi14, 1)}</span>
                </span>
              )}
            </div>
          )}

          {/* Nhận định nhanh */}
          <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-100 dark:border-slate-800/80">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Nhận định</span>
            {rsiState && (
              <Pill tone={rsiState === "over" ? "down" : rsiState === "under" ? "up" : "flat"}>
                RSI {rsiState === "over" ? "quá mua" : rsiState === "under" ? "quá bán" : "trung tính"}
              </Pill>
            )}
            {macdUp != null && <Pill tone={macdUp ? "up" : "down"}>MACD {macdUp ? "động lượng tăng" : "động lượng giảm"}</Pill>}
            {aboveMa50 != null && <Pill tone={aboveMa50 ? "up" : "down"}>{aboveMa50 ? "Trên" : "Dưới"} MA50</Pill>}
            {aboveMa200 != null && <Pill tone={aboveMa200 ? "up" : "down"}>{aboveMa200 ? "Trên" : "Dưới"} MA200</Pill>}
          </div>
        </div>
      )}

      {/* Vùng vẽ Chart */}
      <div className={cn(view === "table" && "hidden")}>
        <div
          ref={containerRef}
          className="w-full bg-white dark:bg-slate-950 rounded-xl border border-slate-100 dark:border-slate-800/50 p-2"
          style={{ height: chartHeight }}
          role="img"
          aria-label="Biểu đồ nến giá cổ phiếu kèm các chỉ báo kỹ thuật đang bật"
        />
        {paneCount > 1 && (
          <div className="mt-1 flex flex-wrap gap-x-4 text-[11px] text-muted-foreground px-1">
            <span>
              Khung dưới:{" "}
              {[ind.volume && "Khối lượng", ind.rsi && "RSI(14) với ngưỡng 70/30", ind.macd && "MACD(12,26,9)"]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>
        )}
      </div>

      {/* Vùng Bảng dữ liệu */}
      {view === "table" && (
        <div className="max-h-[560px] overflow-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950">
          <Table>
            <TableHeader className="sticky top-0 bg-white dark:bg-slate-950 shadow-sm">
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
            <TableBody className="tabular-nums divide-y divide-slate-100 dark:divide-slate-800">
              {[...bars].reverse().map((b) => {
                const prev = byTime.get(b.time)?.prev;
                const pct = prev ? (b.close / prev.close - 1) * 100 : null;
                const rsiTone =
                  b.rsi14 == null
                    ? ""
                    : b.rsi14 >= 70
                      ? "text-rose-600 dark:text-rose-400"
                      : b.rsi14 <= 30
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "";
                return (
                  <TableRow key={b.time} className="hover:bg-slate-50/50 dark:hover:bg-slate-900/50">
                    <TableCell>{formatDate(b.time)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.open)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.high)}</TableCell>
                    <TableCell className="text-right">{formatPrice(b.low)}</TableCell>
                    <TableCell className="text-right font-medium">{formatPrice(b.close)}</TableCell>
                    <TableCell
                      className={cn(
                        "text-right font-medium",
                        pct != null && (pct >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"),
                      )}
                    >
                      {formatPercent(pct, 2, true)}
                    </TableCell>
                    <TableCell className="text-right">{formatVolume(b.volume)}</TableCell>
                    <TableCell className={cn("text-right font-medium", rsiTone)}>{formatNumber(b.rsi14, 1)}</TableCell>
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