import { Card, CardContent } from "@/components/ui/card";
import type { Dashboard } from "@/lib/api";
import { formatBillion, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Tile {
  label: string;
  value: string;
  note?: string;
  tone?: "up" | "down";
}

function StatTile({ tile }: { tile: Tile }) {
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">{tile.label}</span>
        <span
          className={cn(
            "text-xl font-semibold tracking-tight",
            tile.tone === "up" && "text-up-text",
            tile.tone === "down" && "text-down-text",
          )}
        >
          {tile.value}
        </span>
        {tile.note && <span className="text-[11px] leading-tight text-muted-foreground">{tile.note}</span>}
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

  const tiles: Tile[] = [
    {
      label: val?.method ?? "P/E",
      value: main?.current != null ? `${formatNumber(main.current)}x` : "—",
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
      note: other?.median != null ? `Trung vị ${formatNumber(other.median)}x` : undefined,
    },
    {
      label: "ROE",
      value: formatPercent(ttm?.roe),
      note: ttm?.basis,
    },
    {
      label: pio?.variant === "financial" ? "F-Score (tổ chức tài chính)" : "Piotroski F-Score",
      value: pio ? `${pio.score}/${pio.max_score}` : "—",
      note: pio ? `${pio.rating?.toLowerCase() ?? ""} · năm ${pio.fiscal_year}` : "Chưa đủ 2 năm BCTC",
    },
    {
      label: "EPS 4 quý",
      value: val?.eps_ttm != null ? `${formatNumber(val.eps_ttm, 0)} đ` : "—",
      note: "Theo số CP lưu hành hiện tại",
    },
    {
      label: "Vốn hoá",
      value: formatBillion(val?.market_cap),
      note: val ? `${formatNumber(val.shares_outstanding / 1e6, 1)} triệu CP` : undefined,
    },
    {
      label: "Tăng trưởng LNST",
      value: formatPercent(ttm?.net_income_growth_pct, 1, true),
      tone: signTone(ttm?.net_income_growth_pct),
      note: `Doanh thu ${formatPercent(ttm?.revenue_growth_pct, 1, true)} so với cùng kỳ`,
    },
    {
      label: "Biến động 1 năm",
      value: formatPercent(ta.risk.volatility_1y_pct, 0),
      note: `Sụt giảm tối đa ${formatPercent(ta.risk.max_drawdown_1y_pct, 0)}`,
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {tiles.map((t) => (
        <StatTile key={t.label} tile={t} />
      ))}
    </div>
  );
}
