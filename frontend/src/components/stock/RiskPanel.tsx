import { AlertTriangle, Info } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import type { Dashboard } from "@/lib/api";
import { formatDate } from "@/lib/format";

export function RiskPanel({ data }: { data: Dashboard }) {
  const { risks, data_quality: dq } = data;
  return (
    <div className="flex flex-col gap-3">
      <Alert>
        <AlertTriangle aria-hidden />
        <AlertTitle>Rủi ro cần lưu ý</AlertTitle>
        <AlertDescription>
          {risks.length === 0 ? (
            "Không phát hiện rủi ro nổi bật theo các tiêu chí định lượng."
          ) : (
            <ul className="list-disc pl-4">
              {risks.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </AlertDescription>
      </Alert>
      <Alert>
        <Info aria-hidden />
        <AlertTitle>Chất lượng dữ liệu</AlertTitle>
        <AlertDescription>
          <p>
            Giá đến phiên {formatDate(dq.price_as_of)} · BCTC mới nhất {dq.latest_financial_period ?? "—"}.
          </p>
          {dq.warnings.length > 0 ? (
            <ul className="mt-1 list-disc pl-4">
              {dq.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : (
            <p>Các kiểm tra tự động (cân đối kế toán, tổng 4 quý so với năm, OHLC) đều đạt.</p>
          )}
        </AlertDescription>
      </Alert>
    </div>
  );
}
