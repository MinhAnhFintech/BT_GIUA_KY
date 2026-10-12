import { CheckCircle2, CircleDashed, XCircle } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Piotroski } from "@/lib/api";
import { formatNumber } from "@/lib/format";

const UNIT: Record<string, string> = {
  roa_positive: "%",
  roa_improving: "%",
  cfo_positive: " tỷ",
  accruals: " tỷ",
  leverage_not_increasing: "",
  current_ratio_improving: "x",
  no_dilution: "% VCSH",
  gross_margin_improving: "%",
  asset_turnover_improving: "x",
  net_margin_improving: "%",
};

export function PiotroskiCard({ piotroski }: { piotroski: Piotroski | null | undefined }) {
  if (!piotroski) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Piotroski F-Score</CardTitle>
          <CardDescription>Cần ít nhất 2 năm BCTC liên tiếp để tính.</CardDescription>
        </CardHeader>
      </Card>
    );
  }
  const p = piotroski;
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {p.variant === "financial" ? "F-Score điều chỉnh cho tổ chức tài chính" : "Piotroski F-Score"}:{" "}
          <span className="tabular-nums">
            {p.score}/{p.max_score}
          </span>{" "}
          <span className="text-sm font-normal text-muted-foreground">({p.rating?.toLowerCase()})</span>
        </CardTitle>
        <CardDescription>
          Năm {p.fiscal_year} so với {p.compared_with}
          {p.variant === "financial" && " · bỏ các tiêu chí không phù hợp ngành tài chính"}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col divide-y">
          {p.criteria.map((c) => {
            const unit = UNIT[c.key] ?? "";
            const Icon = c.passed == null ? CircleDashed : c.passed ? CheckCircle2 : XCircle;
            const tone = c.passed == null ? "text-muted-foreground" : c.passed ? "text-up-text" : "text-down-text";
            const status = c.passed == null ? "Thiếu dữ liệu" : c.passed ? "Đạt" : "Không đạt";
            return (
              <li key={c.key} className="flex items-start gap-2 py-2 text-sm">
                <Icon className={`mt-0.5 size-4 shrink-0 ${tone}`} aria-hidden />
                <div className="min-w-0 flex-1">
                  <div>{c.name}</div>
                  {(c.current != null || c.previous != null) && (
                    <div className="text-xs text-muted-foreground tabular-nums">
                      {formatNumber(c.current)}
                      {unit}
                      {c.previous != null && ` (trước: ${formatNumber(c.previous)}${unit})`}
                    </div>
                  )}
                </div>
                <span className={`shrink-0 text-xs font-medium ${tone}`}>{status}</span>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}
