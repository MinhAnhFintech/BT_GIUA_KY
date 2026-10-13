import { Card, CardContent } from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { formatBillion, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

/* Chỉ dùng 3 màu nhận diện nhóm (chấm nhỏ ở nhãn) + xanh/đỏ cho tín hiệu tốt/xấu.
   Còn lại giữ trung tính để con số là điểm nhấn chính. */
const GROUP = {
  valuation: "bg-cyan-500",
  quality: "bg-blue-500",
  market: "bg-slate-400",
} as const;
type Group = keyof typeof GROUP;

interface Tile {
  label: string;
  value: string;
  note?: string;
  group: Group;
  tone?: "up" | "down";
  /** 0-100: hiển thị thanh vị trí (vd bách phân vị định giá) */
  bar?: number | null;
  featured?: boolean;
}

function StatTile({ tile }: { tile: Tile }) {
  return (
    <Card
      size="sm"
      className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none hover:shadow-md transition-shadow"
    >
      <CardContent className="flex flex-col gap-1 p-3">
        <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <span className={cn("size-1.5 rounded-full", GROUP[tile.group])} aria-hidden />
          {tile.label}
        </span>
        <span
          className={cn(
            "text-xl md:text-2xl font-bold leading-tight tracking-tight tabular-nums",
            tile.tone === "up" && "text-emerald-600 dark:text-emerald-400",
            tile.tone === "down" && "text-rose-600 dark:text-rose-400",
          )}
        >
          {tile.value}
        </span>
        {tile.bar != null && (
          <div className="h-1 w-full rounded-full bg-muted mt-0.5" aria-hidden>
            <div className="h-full rounded-full bg-cyan-500" style={{ width: `${Math.min(100, Math.max(0, tile.bar))}%` }} />
          </div>
        )}
        {tile.note && <span className="text-[11px] leading-tight text-muted-foreground mt-0.5">{tile.note}</span>}
      </CardContent>
    </Card>
  );
}

const signTone = (v: number | null | undefined) => (v == null ? undefined : v >= 0 ? "up" : "down");

export function DashboardCards({ data }: { data: Dashboard }) {
  const { fundamental: fa, technical: ta } = data;
  const val = fa.valuation;
  const ttm = fa.ttm;
  const pio = fa.piotroski;
  const main = val ? (val.primary_metric === "pb" ? val.pb : val.pe) : null;
  const other = val ? (val.primary_metric === "pb" ? val.pe : val.pb) : null;

  // Định giá rẻ so với lịch sử (<= P25) là tốt, đắt (>= P75) là xấu
  const pct = main?.percentile ?? null;
  const valTone = pct == null ? undefined : pct <= 25 ? "up" : pct >= 75 ? "down" : undefined;
  // Piotroski: 7-9 mạnh, 0-3 yếu
  const pioTone = pio ? (pio.score >= 7 ? "up" : pio.score <= 3 ? "down" : undefined) : undefined;

  const tiles: Tile[] = [
    {
      label: val?.method ?? "P/E",
      value: main?.current != null ? `${formatNumber(main.current)}x` : "—",
      group: "valuation",
      featured: true,
      tone: valTone,
      bar: pct,
      note:
        main?.percentile != null
          ? `Bách phân vị ${formatNumber(main.percentile, 0)} · trung vị ${formatNumber(main.median)}x`
          : val?.method === "P/E" && main?.current == null
            ? "Không xác định (lợi nhuận âm)"
            : undefined,
    },
    {
      label: val?.method === "P/B" ? "P/E" : "P/B",
      value: other?.current != null ? `${formatNumber(other.current)}x` : "—",
      group: "valuation",
      note: other?.median != null ? `Trung vị ${formatNumber(other.median)}x` : undefined,
    },
    {
      label: "ROE",
      value: formatPercent(ttm?.roe),
      group: "quality",
      note: ttm?.basis,
    },
    {
      label: pio?.variant === "financial" ? "F-Score (tổ chức tài chính)" : "Piotroski F-Score",
      value: pio ? `${pio.score}/${pio.max_score}` : "—",
      group: "quality",
      tone: pioTone,
      note: pio ? `${pio.rating?.toLowerCase() ?? ""} · năm ${pio.fiscal_year}` : "Chưa đủ 2 năm BCTC",
    },
    {
      label: "EPS 4 quý",
      value: val?.eps_ttm != null ? `${formatNumber(val.eps_ttm, 0)} đ` : "—",
      group: "quality",
      note: "Theo số CP lưu hành hiện tại",
    },
    {
      label: "Vốn hoá",
      value: formatBillion(val?.market_cap),
      group: "market",
      note: val ? `${formatNumber(val.shares_outstanding / 1e6, 1)} triệu CP` : undefined,
    },
    {
      label: "Tăng trưởng LNST",
      value: formatPercent(ttm?.net_income_growth_pct, 1, true),
      group: "quality",
      tone: signTone(ttm?.net_income_growth_pct),
      note: `Doanh thu ${formatPercent(ttm?.revenue_growth_pct, 1, true)} so với cùng kỳ`,
    },
    {
      label: "Biến động 1 năm",
      value: formatPercent(ta.risk.volatility_1y_pct, 0),
      group: "market",
      note: `Sụt giảm tối đa ${formatPercent(ta.risk.max_drawdown_1y_pct, 0)}`,
    },
  ];

  return (
    <div className="flex flex-col gap-2 p-3">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {tiles.map((t) => (
          <StatTile key={t.label} tile={t} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 px-1 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className={cn("size-1.5 rounded-full", GROUP.valuation)} aria-hidden />
          Định giá
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className={cn("size-1.5 rounded-full", GROUP.quality)} aria-hidden />
          Chất lượng & tăng trưởng
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className={cn("size-1.5 rounded-full", GROUP.market)} aria-hidden />
          Thị trường & rủi ro
        </span>
        <span className="ml-auto">Xanh/đỏ chỉ dùng cho tín hiệu tốt/xấu</span>
      </div>
    </div>
  );
}