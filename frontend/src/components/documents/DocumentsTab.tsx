"use client";

import { FileSearch } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { useDocuments } from "@/hooks/useStockData";

import { DocumentLibrary } from "./DocumentLibrary";
import { FinancialAnalysisCard } from "./FinancialAnalysisCard";

export function DocumentsTab({ ticker }: { ticker: string }) {
  const { data, isLoading, error } = useDocuments(ticker);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-4" aria-busy="true" aria-label="Đang tải kho tài liệu">
        <Skeleton className="h-96" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (error || !data) {
    return <p className="text-sm text-down-text">Không tải được kho tài liệu: {error?.message ?? "lỗi không xác định"}</p>;
  }

  return (
    <div className="flex flex-col gap-4">
      <p className="flex items-start gap-2 text-xs text-muted-foreground">
        <FileSearch className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span>
          Số liệu ở tab Tổng quan lấy từ dữ liệu có cấu trúc (VCI). Ở đây AI đọc thẳng file PDF BCTC gốc: ý kiến của kiểm toán
          viên, bảng kết quả kinh doanh, rồi tự kiểm tra cộng trừ và đối chiếu từng chỉ tiêu với dữ liệu hệ thống.
        </span>
      </p>
      {data.analyses.length === 0 ? (
        <p className="rounded-lg border p-4 text-sm text-muted-foreground">
          Chưa có BCTC nào của {ticker} được phân tích. Chọn một báo cáo trong kho bên dưới và bấm “Phân tích”.
        </p>
      ) : (
        <div className="grid gap-4 2xl:grid-cols-2">
          {data.analyses.map((a) => (
            <FinancialAnalysisCard key={a.document.id} analysis={a} />
          ))}
        </div>
      )}
      <DocumentLibrary ticker={ticker} data={data} />
    </div>
  );
}
