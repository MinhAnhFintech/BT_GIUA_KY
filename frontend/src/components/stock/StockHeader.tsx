"use client";

import { Star } from "lucide-react";

import { ChangeText } from "@/components/common/ChangeText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useWatchlist } from "@/hooks/useWatchlist";
import type { Dashboard } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";

import { ExportReportButton } from "./ExportReportButton";

const COMPANY_TYPE: Record<string, string> = { NH: "Ngân hàng", CK: "Chứng khoán", BH: "Bảo hiểm", CT: "Doanh nghiệp" };

export function StockHeader({ data, refreshing }: { data: Dashboard; refreshing?: boolean }) {
  const { stock, technical } = data;
  const { has, toggle } = useWatchlist();
  const watched = has(stock.ticker);

  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">{stock.ticker}</h1>
          <Badge variant="outline">{stock.exchange}</Badge>
          {stock.is_vn30 && <Badge variant="secondary">VN30</Badge>}
          {stock.company_type && <Badge variant="outline">{COMPANY_TYPE[stock.company_type] ?? stock.company_type}</Badge>}
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => toggle(stock.ticker)}
            aria-pressed={watched}
            aria-label={watched ? "Bỏ khỏi danh sách theo dõi" : "Thêm vào danh sách theo dõi"}
          >
            <Star className={watched ? "fill-warn text-warn" : ""} />
          </Button>
          <ExportReportButton ticker={stock.ticker} />
        </div>
        <p className="mt-1 truncate text-sm text-muted-foreground">
          {stock.company_name}
          {stock.industry && ` · ${stock.industry}`}
        </p>
      </div>

      <div className="text-right">
        {/* Con số chủ đạo của trang: giá hiện tại */}
        <div className="text-4xl font-semibold tracking-tight sm:text-5xl">{formatPrice(technical.price.close)}</div>
        <div className="mt-1 flex items-center justify-end gap-2 text-sm">
          <ChangeText pct={technical.price.change_pct} change={technical.price.change} />
          <span className="text-muted-foreground">
            · phiên {formatDate(technical.as_of)}
            {refreshing && " · đang cập nhật…"}
          </span>
        </div>
      </div>
    </div>
  );
}
