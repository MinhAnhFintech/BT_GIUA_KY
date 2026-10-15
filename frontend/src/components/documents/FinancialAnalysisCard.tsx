"use client";

import { AlertTriangle, BadgeCheck, CircleSlash, Database, ExternalLink, FileWarning, Info, ScanText, ShieldCheck, XCircle, FileText, Trash2 } from "lucide-react";

import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { FinancialAnalysis, IncomeLine } from "@/lib/api";
import { formatBillion, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

/** Ý kiến kiểm toán: icon + màu chữ nhận diện chuẩn */
const OPINION = {
  UNMODIFIED: { icon: ShieldCheck, tone: "text-emerald-600 dark:text-emerald-400 border-emerald-500/30 bg-emerald-500/10" },
  QUALIFIED: { icon: AlertTriangle, tone: "text-amber-600 dark:text-amber-400 border-amber-500/30 bg-amber-500/10" },
  ADVERSE: { icon: XCircle, tone: "text-rose-600 dark:text-rose-400 border-rose-500/30 bg-rose-500/10" },
  DISCLAIMER: { icon: XCircle, tone: "text-rose-600 dark:text-rose-400 border-rose-500/30 bg-rose-500/10" },
  NOT_AUDITED: { icon: CircleSlash, tone: "text-slate-500 border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800" },
  UNKNOWN: { icon: FileWarning, tone: "text-slate-500 border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800" },
} as const;

const money = (line: IncomeLine, v: number | null | undefined) =>
  v == null ? "—" : line.key.startsWith("eps") ? `${formatNumber(v, 0)} đ` : formatBillion(v / 1e9);

/** Kỳ của cột "Kỳ này": năm / quý / lũy kế 6-9 tháng (BCTC soát xét quý 2 thường là lũy kế 6 tháng) */
function periodLabel(quarter: number | null, year: number | null, basis: string | null | undefined): string {
  if (!year) return "kỳ báo cáo";
  if (!quarter) return `năm ${year}`;
  if (quarter === 6) return `6 tháng đầu năm ${year}`;
  if (basis === "CUMULATIVE" && quarter > 1) return `lũy kế ${3 * quarter} tháng năm ${year}`;
  return `quý ${quarter}/${year}`;
}

function change(current: number | null | undefined, previous: number | null | undefined): number | null {
  if (current == null || previous == null || previous <= 0 || current < 0) return null;
  return (current / previous - 1) * 100;
}

export function FinancialAnalysisCard({ analysis, onTrash, trashPending = false }: {
  analysis: FinancialAnalysis;
  onTrash?: () => void;
  trashPending?: boolean;
}) {
  const { document: doc, audit, income_statement: income } = analysis;
  const opinion = OPINION[audit.opinion];
  const OpinionIcon = opinion.icon;
  
  const recon = new Map((income?.reconciliation ?? []).map((r) => [r.key, r]));
  const checks = income?.checks ?? [];
  const checksOk = checks.filter((c) => c.ok).length;
  // 0/0 phép kiểm tra = chưa kiểm chứng được, không phải "đạt"
  const checksPass = checks.length > 0 && checksOk === checks.length;
  const matched = income?.reconciliation?.filter((r) => r.match).length ?? 0;
  const compared = income?.reconciliation?.length ?? 0;
  // Nguồn và mức kiểm tra tách riêng: bảng PDF có thể còn thiếu chỉ tiêu hoặc chưa có nguồn đối chiếu.
  const fromPdf = analysis.figures_source === "PDF";
  const hidden = analysis.figures_source === "UNVERIFIED";
  const refName = analysis.reference_source;
  const pdfNeedsReview = fromPdf && analysis.quality?.needs_review;
  const comparisonNote = analysis.reference_note ?? "Chưa có số cùng kỳ, cùng phạm vi để đối chiếu độc lập.";
  const auditFromScan = audit.pages.some((p) => analysis.ocr_pages.includes(p));

  return (
    <Card className="border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-none">
      <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80">
        <div className="flex items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
              <FileText className="size-4 text-indigo-600 dark:text-indigo-400 shrink-0" />
              {doc.title}
            </CardTitle>
            <CardDescription className="text-xs text-slate-500 mt-1">
              {analysis.page_count} trang
              {analysis.ocr_pages.length > 0 && ` · OCR ${analysis.ocr_pages.length} trang scan (tr. ${analysis.ocr_pages.join(", ")})`}
              {income && fromPdf && ` · KQKD trang ${income.page}${income.last_page ? `–${income.last_page}` : ""}, mẫu ${income.template_name}`}
            </CardDescription>
          </div>
          <CardAction className="flex flex-wrap items-center justify-end gap-2">
            <a
              href={doc.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-800 text-xs font-semibold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              PDF gốc <ExternalLink className="size-3" aria-hidden />
            </a>
            {onTrash && (
              <Button size="xs" variant="outline" onClick={onTrash} disabled={trashPending}
                aria-label={`Chuyển vào thùng rác: ${doc.title}`} title="Giữ kết quả OCR để khôi phục khi cần">
                <Trash2 className="size-3.5" aria-hidden /> {trashPending ? "Đang chuyển…" : "Thùng rác"}
              </Button>
            )}
          </CardAction>
        </div>
      </CardHeader>

      <CardContent className="flex flex-col gap-4 pt-4">
        {/* 1. KHỐI Ý KIẾN KIỂM TOÁN NỔI BẬT */}
        <section className="flex flex-col gap-2 rounded-xl border border-slate-200/80 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-900/30 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className={cn("inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-extrabold tracking-tight", opinion.tone)}>
              <OpinionIcon className="size-4" aria-hidden />
              {audit.opinion === "NOT_AUDITED" ? audit.opinion_label : `Ý kiến kiểm toán: ${audit.opinion_label}`}
            </span>
            <div className="flex items-center gap-3 text-xs font-semibold text-slate-500 dark:text-slate-400">
              {audit.auditor && <span>Đơn vị: <strong className="text-slate-800 dark:text-slate-200">{audit.auditor}</strong></span>}
              {audit.pages.length > 0 && <span>(tr. {audit.pages.join(", ")})</span>}
            </div>
          </div>

          {audit.excerpt && (
            <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300 italic border-l-2 border-slate-300 dark:border-slate-700 pl-2.5 py-0.5 mt-1">
              “{audit.excerpt}”
              {auditFromScan && (
                <span className="not-italic text-[10px] text-slate-400"> (trích từ bản scan bằng OCR, có thể sai chính tả; xem PDF gốc)</span>
              )}
            </p>
          )}

          {audit.emphasis_of_matter && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-200/80 dark:border-amber-900/40 bg-amber-50/50 dark:bg-amber-950/20 p-2.5 text-xs text-amber-900 dark:text-amber-200 mt-1">
              <Info className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
              <div className="leading-relaxed">
                <span className="font-extrabold text-amber-800 dark:text-amber-300">Vấn đề cần nhấn mạnh: </span>
                {audit.emphasis_of_matter}
              </div>
            </div>
          )}
        </section>

        {/* 2. KHỐI KQKD ĐỌC TỪ PDF + ĐỐI CHIẾU DỮ LIỆU */}
        {analysis.figures_note && (
          <p
            className={cn(
              "flex items-start gap-2 rounded-lg border p-2.5 text-xs font-semibold",
              fromPdf && !pdfNeedsReview
                ? "border-emerald-200 dark:border-emerald-900/50 bg-emerald-50/50 dark:bg-emerald-950/20 text-emerald-900 dark:text-emerald-200"
                : pdfNeedsReview
                  ? "border-amber-200 dark:border-amber-900/50 bg-amber-50/50 dark:bg-amber-950/20 text-amber-900 dark:text-amber-200"
                : hidden
                  ? "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/40 text-slate-600 dark:text-slate-300"
                  : "border-sky-200 dark:border-sky-900/50 bg-sky-50/50 dark:bg-sky-950/20 text-sky-900 dark:text-sky-200"
            )}
          >
            <Database className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            {analysis.figures_note}
          </p>
        )}
        {income && !hidden && income.lines.length > 0 ? (
          <section className="flex flex-col gap-3">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
              Báo cáo kết quả hoạt động kinh doanh
              <span className="ml-1.5 font-semibold text-slate-500 dark:text-slate-400">
                ({periodLabel(doc.quarter, doc.year, income.period_basis)} · {income.template_name})
              </span>
            </h3>
            {/* Thanh thông số kiểm tra nhanh */}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold border-b border-slate-100 dark:border-slate-800/80 pb-2">
              <div className="flex items-center gap-4">
                <span className={cn("inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border", checksPass ? "text-emerald-700 bg-emerald-50 border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950/50" : "text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-300 dark:bg-amber-950/50")}>
                  {checksPass ? <BadgeCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}
                  Kiểm tra số học: {checksOk}/{checks.length}
                </span>

                {compared > 0 && (
                  <span className={cn("inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border", matched === compared ? "text-emerald-700 bg-emerald-50 border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950/50" : "text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-300 dark:bg-amber-950/50")}>
                    {matched === compared ? <BadgeCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}
                    Đối chiếu {refName}: {matched}/{compared}
                  </span>
                )}
              </div>

              {(analysis.reference_note || compared === 0) && (
                <span className="text-slate-400 font-normal italic text-[11px]">
                  {compared === 0 ? comparisonNote : analysis.reference_note}
                </span>
              )}
            </div>

            {/* Bảng KQKD đối chiếu */}
            <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950">
              <Table className="tabular-nums text-xs">
                <TableHeader>
                  <TableRow className="border-b-2 border-slate-200 dark:border-slate-800">
                    <TableHead className="font-extrabold text-slate-900 dark:text-slate-100">Chỉ tiêu tài chính</TableHead>
                    <TableHead className="text-right font-extrabold text-slate-900 dark:text-slate-100 min-w-[100px]">Kỳ này</TableHead>
                    <TableHead className="text-right font-extrabold text-slate-900 dark:text-slate-100 min-w-[100px]">Cùng kỳ</TableHead>
                    <TableHead className="text-right font-extrabold text-slate-900 dark:text-slate-100 min-w-[80px]">+/−</TableHead>
                    {compared > 0 && <TableHead className="font-extrabold text-slate-900 dark:text-slate-100 min-w-[140px]">Đối chiếu{refName ? ` ${refName}` : ""}</TableHead>}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {income.lines.map((line) => {
                    const r = recon.get(line.key);
                    const pct = change(line.current, line.previous);
                    return (
                      <TableRow key={line.key} className="hover:bg-slate-50/50 dark:hover:bg-slate-900/40 border-t border-slate-100 dark:border-slate-800/50">
                        <TableCell className="max-w-64">
                          <span className="font-bold text-slate-900 dark:text-slate-100">{line.label}</span>
                          {line.printed_code && <span className="ml-1.5 text-[10px] font-semibold text-slate-400">(Mã {line.printed_code})</span>}
                        </TableCell>
                        <TableCell className="text-right font-extrabold whitespace-nowrap text-slate-900 dark:text-white">{money(line, line.current)}</TableCell>
                        <TableCell className="text-right whitespace-nowrap text-slate-500 dark:text-slate-400 font-medium">{money(line, line.previous)}</TableCell>
                        <TableCell
                          className={cn(
                            "text-right whitespace-nowrap font-bold",
                            pct == null ? "text-slate-400" : pct >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"
                          )}
                        >
                          {pct == null ? "—" : `${pct >= 0 ? "▲" : "▼"} ${formatPercent(Math.abs(pct), 1)}`}
                        </TableCell>
                        {compared > 0 && <TableCell className="whitespace-nowrap text-xs">
                          {!r ? (
                            <span className="text-slate-400" title="Chỉ tiêu này chưa có số đối chiếu độc lập cùng kỳ, cùng phạm vi">—</span>
                          ) : r.match ? (
                            <span className="inline-flex items-center gap-1 font-bold text-emerald-600 dark:text-emerald-400">
                              <BadgeCheck className="size-3.5" aria-hidden /> Khớp
                            </span>
                          ) : (
                            <span
                              className="inline-flex items-center gap-1 font-bold text-amber-600 dark:text-amber-400"
                              title={`${refName}: ${money(line, r.reference)}`}
                            >
                              <AlertTriangle className="size-3.5" aria-hidden /> Lệch {formatNumber(r.diff_pct, 2)}%
                            </span>
                          )}
                        </TableCell>}
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>

            {/* Chi tiết kiểm tra công thức số học */}
            {checks.length > 0 && (
              <details className="text-xs group">
                <summary className="cursor-pointer font-bold text-slate-500 hover:text-slate-900 dark:hover:text-slate-200 transition-colors py-1">
                  ► Chi tiết kiểm tra tính đúng đắn của số liệu cộng trừ ({checksOk}/{checks.length})
                </summary>
                <ul className="mt-2 flex flex-col gap-1.5 pl-3 border-l-2 border-slate-200 dark:border-slate-800">
                  {checks.map((c) => (
                    <li key={c.formula} className={cn("flex items-center gap-2 text-xs", c.ok ? "text-slate-700 dark:text-slate-300" : "text-amber-600 dark:text-amber-400 font-bold")}>
                      {c.ok ? <BadgeCheck className="size-3.5 text-emerald-600" aria-hidden /> : <AlertTriangle className="size-3.5 text-amber-500" aria-hidden />}
                      <span className="font-mono">{c.formula}</span>
                      {!c.ok && <span className="tabular-nums font-normal text-slate-500">(Tính toán: {formatBillion(c.expected / 1e9)}, BCTC ghi: {formatBillion(c.actual / 1e9)})</span>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        ) : (
          <p className="text-xs text-slate-400 italic p-3 rounded-lg border border-dashed border-slate-200 dark:border-slate-800 text-center">
            {analysis.figures_source === "UNVERIFIED"
              ? "Số đọc từ PDF scan chưa đạt kiểm tra, và VCI / KBS chưa có số cùng kỳ, cùng phạm vi (vd BCTC công ty mẹ) nên tạm ẩn. Hãy xem PDF gốc."
              : "Chưa bóc tách được bảng Kết quả kinh doanh từ file PDF này."}
          </p>
        )}

        {/* 3. KHỐI CẢNH BÁO MÔ HÌNH */}
        {analysis.warnings.length > 0 && (
          <div className="rounded-xl border border-amber-200 dark:border-amber-900/50 bg-amber-50/40 dark:bg-amber-950/20 p-3 text-xs space-y-1.5">
            <div className="font-bold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
              <AlertTriangle className="size-4 shrink-0 text-amber-600" aria-hidden />
              Lưu ý & Cảnh báo từ mô hình bóc tách BCTC:
            </div>
            <ul className="flex flex-col gap-1 text-slate-700 dark:text-slate-300 pl-5 list-disc">
              {analysis.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {fromPdf && analysis.ocr_pages.length > 0 && (
          <p className="flex items-center gap-1.5 text-[11px] text-slate-400 pt-1 border-t border-slate-100 dark:border-slate-800/80">
            <ScanText className="size-3.5 shrink-0 text-indigo-500" aria-hidden />
            Số liệu được đọc từ PDF bằng OCR. Xem riêng kết quả kiểm tra số học, đối chiếu nguồn và cảnh báo còn thiếu ở trên.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
