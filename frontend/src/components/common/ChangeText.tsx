import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";

import { direction, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

const tone = {
  up: "text-up-text",
  down: "text-down-text",
  flat: "text-muted-foreground",
};

const Icon = { up: ArrowUpRight, down: ArrowDownRight, flat: Minus };

/** % thay đổi kèm mũi tên + dấu: hướng tăng/giảm không chỉ dựa vào màu. */
export function ChangeText({
  pct,
  change,
  className,
  showIcon = true,
}: {
  pct: number | null | undefined;
  change?: number | null;
  className?: string;
  showIcon?: boolean;
}) {
  const dir = direction(pct);
  const I = Icon[dir];
  return (
    <span className={cn("inline-flex items-center gap-0.5 tabular-nums", tone[dir], className)}>
      {showIcon && <I className="size-3.5" aria-hidden />}
      {change != null && <span>{change > 0 ? "+" : ""}{formatNumber(change * 1000, 0)}</span>}
      <span>{change != null ? ` (${formatPercent(pct, 2, true)})` : formatPercent(pct, 2, true)}</span>
    </span>
  );
}
