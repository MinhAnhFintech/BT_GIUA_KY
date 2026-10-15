"use client";

import { RotateCcw, Trash2 } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { useAnalysisTrash } from "@/hooks/useStockData";
import type { DocumentsData } from "@/lib/api";

import { FinancialAnalysisCard } from "./FinancialAnalysisCard";

/** Danh sách BCTC đã phân tích + nút thùng rác / hoàn tác / khôi phục.
 *  Dùng chung cho tab "Tài liệu & BCTC" và tab "AI Insights": cùng query nên chuyển vào thùng rác ở tab này
 *  thì tab kia cũng cập nhật. */
export function FinancialAnalysesList({ ticker, data, empty, columns = 2 }: {
  ticker: string;
  data: DocumentsData;
  empty: ReactNode;
  columns?: 1 | 2;
}) {
  const trash = useAnalysisTrash(ticker);
  const trashed = data.trashed_analyses ?? [];

  return (
    <div className="flex flex-col gap-4 w-full">
      {trash.isError && <p role="alert" className="text-sm text-rose-600">{trash.error.message}</p>}
      {trash.isSuccess && (
        <div role="status" className="flex flex-wrap items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
          {trash.data}
          {trash.variables.deleted && <Button size="xs" variant="outline" disabled={trash.isPending}
            onClick={() => trash.mutate({ documentId: trash.variables.documentId, deleted: false })}>
            <RotateCcw className="size-3.5" aria-hidden /> Hoàn tác
          </Button>}
        </div>
      )}

      {data.analyses.length === 0 ? empty : (
        <div className={columns === 2 ? "grid gap-6 xl:grid-cols-2 w-full" : "flex flex-col gap-6 w-full"}>
          {data.analyses.map((a) => (
            <div key={a.document.id} className="w-full">
              <FinancialAnalysisCard analysis={a}
                onTrash={() => trash.mutate({ documentId: a.document.id, deleted: true })}
                trashPending={trash.isPending} />
            </div>
          ))}
        </div>
      )}

      <details className="rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <summary className="cursor-pointer font-semibold text-sm">
          <Trash2 className="mr-2 inline size-4" aria-hidden />
          Thùng rác ({trashed.length})
        </summary>
        <p className="mt-3 text-xs text-slate-500">Thùng rác dùng chung cho nhóm. PDF và kết quả OCR vẫn được lưu; khôi phục không chạy phân tích lại.</p>
        {trashed.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">Thùng rác đang trống.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-200 dark:divide-slate-800">
            {trashed.map((doc) => (
              <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0 flex-1 text-sm">
                  <p className="font-semibold">{doc.title}</p>
                  {doc.analysis_deleted_at && <p className="mt-1 text-xs text-slate-500">
                    Đã chuyển: {new Date(doc.analysis_deleted_at).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })}
                  </p>}
                </div>
                <Button size="sm" variant="outline" disabled={trash.isPending}
                  aria-label={`Khôi phục: ${doc.title}`}
                  onClick={() => trash.mutate({ documentId: doc.id, deleted: false })}>
                  <RotateCcw className="size-3.5" aria-hidden /> Khôi phục
                </Button>
              </li>
            ))}
          </ul>
        )}
      </details>
    </div>
  );
}
