"use client";

import { BadgeCheck, ExternalLink, Loader2, Sparkles, XCircle, FolderOpen, FileText, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMineDocument, useAnalysisTrash } from "@/hooks/useStockData";
import type { CompanyDocument, DocumentsData } from "@/lib/api";
import { formatBillion, formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const MINABLE = new Set(["FINANCIAL_STATEMENT", "ANNUAL_REPORT"]);
const PAGE = 40;

function attributes(doc: CompanyDocument): string {
  const parts = [];
  if (doc.consolidated === true) parts.push("Hợp nhất");
  if (doc.consolidated === false) parts.push("Công ty mẹ");
  if (doc.assurance === "AUDITED") parts.push("Đã kiểm toán");
  if (doc.assurance === "REVIEWED") parts.push("Đã soát xét");
  return parts.join(" · ");
}

function Status({ doc, onMine, onRestore, busy }: { doc: CompanyDocument; onMine: () => void; onRestore: () => void; busy: boolean }) {
  if (doc.analysis_deleted_at) {
    return <span className="inline-flex flex-col gap-1 text-xs text-slate-500">
      Trong thùng rác
      <Button size="xs" variant="outline" onClick={onRestore} disabled={busy}>
        <RotateCcw className="size-3" aria-hidden /> Khôi phục
      </Button>
    </span>;
  }
  if (doc.status === "PENDING" || doc.status === "PROCESSING") {
    return (
      <span className="inline-flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
        <Loader2 className="size-3.5 animate-spin text-indigo-500" aria-hidden /> Đang phân tích…
      </span>
    );
  }
  if (doc.status === "COMPLETED") {
    const s = doc.summary;
    return (
      <span className="inline-flex flex-col gap-0.5 text-xs">
        <span className="inline-flex items-center gap-1 font-bold text-emerald-600 dark:text-emerald-400">
          <BadgeCheck className="size-3.5" aria-hidden /> Đã phân tích AI
        </span>
        {s?.net_profit != null && (
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 tabular-nums">
            LNST: {formatBillion(s.net_profit / 1e9)}
          </span>
        )}
        {s?.compared ? (
          <span className="text-[10px] text-slate-400 tabular-nums">Đối chiếu khớp {s.matched}/{s.compared}</span>
        ) : null}
      </span>
    );
  }
  if (doc.status === "FAILED") {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-semibold text-rose-600 dark:text-rose-400" title={doc.error_message ?? ""}>
        <XCircle className="size-3.5" aria-hidden /> Lỗi
        <Button size="xs" variant="ghost" onClick={onMine} disabled={busy} className="h-6 px-1.5 text-xs underline">
          Thử lại
        </Button>
      </span>
    );
  }
  if (!MINABLE.has(doc.category)) return <span className="text-xs text-slate-400 font-medium">—</span>;
  return (
    <Button
      size="xs"
      variant="outline"
      onClick={onMine}
      disabled={busy}
      className="h-7 border-slate-300 dark:border-slate-700 hover:border-indigo-500 hover:text-indigo-600 dark:hover:border-indigo-400 font-bold text-xs rounded-lg transition-all"
    >
      <Sparkles className="size-3 text-indigo-500" aria-hidden /> Phân tích
    </Button>
  );
}

export function DocumentLibrary({ ticker, data }: { ticker: string; data: DocumentsData }) {
  const mine = useMineDocument(ticker);
  const trash = useAnalysisTrash(ticker);
  const [category, setCategory] = useState<string>("FINANCIAL_STATEMENT");
  const [year, setYear] = useState<number | "ALL">("ALL");
  const [limit, setLimit] = useState(PAGE);

  const categories = useMemo(() => {
    const seen = new Map<string, { label: string; count: number }>();
    for (const d of data.items) {
      const c = seen.get(d.category) ?? { label: d.category_label, count: 0 };
      c.count += 1;
      seen.set(d.category, c);
    }
    return [...seen.entries()];
  }, [data.items]);

  const inCategory = data.items.filter((d) => d.category === category);
  const years = [...new Set(inCategory.map((d) => d.year).filter((y): y is number => y != null))].sort((a, b) => b - a);
  const rows = inCategory.filter((d) => year === "ALL" || d.year === year);

  return (
    <Card className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none">
      <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80">
        <CardTitle className="text-base font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
          <FolderOpen className="size-4.5 text-indigo-600 dark:text-indigo-400 shrink-0" />
          Kho tài liệu PDF ({data.items.length})
        </CardTitle>
        <CardDescription className="text-xs text-slate-500 mt-1">
          Lưu trữ tài liệu chính thức của <strong className="text-slate-800 dark:text-slate-200">{ticker}</strong> (nguồn CafeF). Bấm <span className="font-bold text-slate-700 dark:text-slate-300">“Phân tích”</span> để kích hoạt AI đọc & bóc tách dữ liệu (1–4 phút).
        </CardDescription>
      </CardHeader>

      <CardContent className="flex flex-col gap-4 pt-4">
        {/* Bộ lọc Loại tài liệu */}
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Loại tài liệu">
          {categories.map(([key, c]) => {
            const active = category === key;
            return (
              <Button
                key={key}
                size="xs"
                variant="ghost"
                aria-pressed={active}
                onClick={() => {
                  setCategory(key);
                  setYear("ALL");
                  setLimit(PAGE);
                }}
                className={cn(
                  "rounded-lg font-bold text-xs border transition-all px-3 py-1.5",
                  active
                    ? "bg-slate-900 text-white border-slate-900 dark:bg-slate-100 dark:text-slate-900 dark:border-slate-100 shadow-xs"
                    : "border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                )}
              >
                {c.label} <span className="ml-1 opacity-70">({c.count})</span>
              </Button>
            );
          })}
        </div>

        {/* Bộ lọc Năm */}
        {years.length > 1 && (
          <div className="flex flex-wrap items-center gap-1 pl-1 text-xs" role="group" aria-label="Năm">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-2">Năm:</span>
            <Button
              size="xs"
              variant={year === "ALL" ? "secondary" : "ghost"}
              onClick={() => setYear("ALL")}
              className={cn("rounded-md text-xs font-semibold px-2.5 h-6", year === "ALL" && "bg-slate-200 dark:bg-slate-800 font-bold")}
            >
              Tất cả
            </Button>
            {years.slice(0, 12).map((y) => (
              <Button
                key={y}
                size="xs"
                variant={year === y ? "secondary" : "ghost"}
                onClick={() => setYear(y)}
                className={cn("rounded-md text-xs font-semibold px-2 h-6", year === y && "bg-slate-200 dark:bg-slate-800 font-bold")}
              >
                {y}
              </Button>
            ))}
          </div>
        )}

        {trash.isError && <p role="alert" className="text-sm text-rose-600">{trash.error.message}</p>}
        {trash.isSuccess && <p role="status" className="text-xs text-emerald-700">{trash.data}</p>}
        {mine.isError && (
          <div className="p-2.5 rounded-lg border border-rose-200 dark:border-rose-900/50 bg-rose-50/50 dark:bg-rose-950/20 text-xs font-bold text-rose-600 dark:text-rose-400">
            Lỗi phân tích: {mine.error.message}
          </div>
        )}
        {mine.isSuccess && (
          <div className="p-2.5 rounded-lg border border-emerald-200 dark:border-emerald-900/50 bg-emerald-50/50 dark:bg-emerald-950/20 text-xs font-bold text-emerald-700 dark:text-emerald-300">
            {mine.data}
          </div>
        )}

        {/* Bảng Kho Tài Liệu */}
        <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950">
          <Table className="tabular-nums text-xs">
            <TableHeader>
              <TableRow className="border-b-2 border-slate-200 dark:border-slate-800">
                <TableHead className="w-28 font-extrabold text-slate-900 dark:text-slate-100">Kỳ / Ngày</TableHead>
                <TableHead className="font-extrabold text-slate-900 dark:text-slate-100">Tên tài liệu PDF</TableHead>
                <TableHead className="w-48 font-extrabold text-slate-900 dark:text-slate-100">AI Phân tích</TableHead>
                <TableHead className="w-16 text-right font-extrabold text-slate-900 dark:text-slate-100">Mở</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.slice(0, limit).map((doc) => (
                <TableRow
                  key={doc.id}
                  className={cn(
                    "hover:bg-slate-50/60 dark:hover:bg-slate-900/40 border-t border-slate-100 dark:border-slate-800/60 transition-colors",
                    doc.status === "COMPLETED" && "bg-slate-50/30 dark:bg-slate-900/20"
                  )}
                >
                  <TableCell className="whitespace-nowrap font-bold text-slate-500 dark:text-slate-400">
                    {doc.period ?? (doc.published_on ? formatDate(doc.published_on) : doc.year ?? "—")}
                  </TableCell>

                  <TableCell>
                    <div className="font-extrabold text-slate-900 dark:text-slate-100 text-xs flex items-center gap-1.5">
                      <FileText className="size-3.5 text-slate-400 shrink-0" />
                      {doc.title}
                    </div>
                    {attributes(doc) && (
                      <div className="text-[10px] font-semibold text-slate-400 pl-5 mt-0.5">
                        {attributes(doc)}
                      </div>
                    )}
                  </TableCell>

                  <TableCell>
                    <Status doc={doc} busy={mine.isPending || trash.isPending} onMine={() => mine.mutate(doc.id)}
                      onRestore={() => trash.mutate({ documentId: doc.id, deleted: false })} />
                  </TableCell>

                  <TableCell className="text-right">
                    <a
                      href={doc.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={`Mở PDF ${doc.title}`}
                      className="inline-flex items-center justify-center size-7 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                      <ExternalLink className="size-3.5" aria-hidden />
                    </a>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        {rows.length > limit && (
          <Button
            size="sm"
            variant="outline"
            className="self-center font-bold text-xs border-slate-300 dark:border-slate-700 rounded-xl px-4 py-2 hover:bg-slate-100 dark:hover:bg-slate-800"
            onClick={() => setLimit((l) => l + PAGE)}
          >
            Xem thêm ({rows.length - limit} tài liệu còn lại)
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
