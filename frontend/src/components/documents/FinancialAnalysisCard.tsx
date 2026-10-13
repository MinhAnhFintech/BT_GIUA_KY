import { AlertTriangle, BadgeCheck, CircleSlash, ExternalLink, FileWarning, Info, ScanText, ShieldCheck, XCircle } from "lucide-react";

import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { FinancialAnalysis, IncomeLine } from "@/lib/api";
import { formatBillion, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Ý kiến kiểm toán: icon + chữ (không chỉ dựa vào màu). */
const OPINION = {
  UNMODIFIED: { icon: ShieldCheck, tone: "text-up-text" },
  QUALIFIED: { icon: AlertTriangle, tone: "text-warn-text" },
  ADVERSE: { icon: XCircle, tone: "text-down-text" },
  DISCLAIMER: { icon: XCircle, tone: "text-down-text" },
  NOT_AUDITED: { icon: CircleSlash, tone: "text-muted-foreground" },
  UNKNOWN: { icon: FileWarning, tone: "text-muted-foreground" },
} as const;

const money = (line: IncomeLine, v: number | null | undefined) =>
  v == null ? "—" : line.key.startsWith("eps") ? `${formatNumber(v, 0)} đ` : formatBillion(v / 1e9);

function change(current: number | null | undefined, previous: number | null | undefined): number | null {
  if (current == null || previous == null || previous <= 0 || current < 0) return null;
  return (current / previous - 1) * 100;
}

export function FinancialAnalysisCard({ analysis }: { analysis: FinancialAnalysis }) {
  const { document: doc, audit, income_statement: income } = analysis;
  const opinion = OPINION[audit.opinion];
  const recon = new Map((income?.reconciliation ?? []).map((r) => [r.key, r]));
  const checks = income?.checks ?? [];
  const checksOk = checks.filter((c) => c.ok).length;
  const matched = income?.reconciliation?.filter((r) => r.match).length ?? 0;
  const compared = income?.reconciliation?.length ?? 0;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{doc.title}</CardTitle>
        <CardDescription>
          {analysis.page_count} trang
          {analysis.ocr_pages.length > 0 && ` · OCR ${analysis.ocr_pages.length} trang scan (tr. ${analysis.ocr_pages.join(", ")})`}
          {income && ` · KQKD trang ${income.page}${income.last_page ? `–${income.last_page}` : ""}, mẫu ${income.template_name}`}
        </CardDescription>
        <CardAction>
          <a href={doc.url} target="_blank" rel="noopener noreferrer"
             className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline">
            PDF gốc <ExternalLink className="size-3" aria-hidden />
          </a>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* Kiểm toán */}
        <section className="flex flex-col gap-1.5 rounded-lg border p-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className={cn("inline-flex items-center gap-1.5 text-sm font-semibold", opinion.tone)}>
              <opinion.icon className="size-4" aria-hidden />
              {audit.opinion === "NOT_AUDITED" ? audit.opinion_label : `Ý kiến kiểm toán: ${audit.opinion_label}`}
            </span>
            {audit.auditor && <span className="text-xs text-muted-foreground">Kiểm toán: {audit.auditor}</span>}
            {audit.pages.length > 0 && <span className="text-xs text-muted-foreground">tr. {audit.pages.join(", ")}</span>}
          </div>
          {audit.excerpt && <p className="text-xs leading-relaxed text-muted-foreground">“{audit.excerpt}”</p>}
          {audit.emphasis_of_matter && (
            <p className="flex items-start gap-1.5 rounded-md bg-muted/60 p-2 text-xs leading-relaxed">
              <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              <span>
                <span className="font-medium">Vấn đề cần nhấn mạnh: </span>
                {audit.emphasis_of_matter}
              </span>
            </p>
          )}
        </section>

        {/* KQKD đọc từ PDF + đối chiếu */}
        {income ? (
          <section className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
              <span className={cn("inline-flex items-center gap-1", checksOk === checks.length ? "text-up-text" : "text-warn-text")}>
                {checksOk === checks.length ? <BadgeCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}
                Kiểm tra số học {checksOk}/{checks.length}
              </span>
              {compared > 0 && (
                <span className={cn("inline-flex items-center gap-1", matched === compared ? "text-up-text" : "text-warn-text")}>
                  {matched === compared ? <BadgeCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}
                  Khớp dữ liệu hệ thống {matched}/{compared} chỉ tiêu
                </span>
              )}
              {analysis.reference_note && <span className="text-muted-foreground">{analysis.reference_note}</span>}
            </div>
            <div className="overflow-x-auto rounded-md border">
              <Table className="tabular-nums">
                <TableHeader>
                  <TableRow>
                    <TableHead>Chỉ tiêu</TableHead>
                    <TableHead className="text-right">Kỳ này</TableHead>
                    <TableHead className="text-right">Cùng kỳ</TableHead>
                    <TableHead className="text-right">+/−</TableHead>
                    <TableHead>Đối chiếu VCI</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {income.lines.map((line) => {
                    const r = recon.get(line.key);
                    const pct = change(line.current, line.previous);
                    return (
                      <TableRow key={line.key}>
                        <TableCell className="max-w-64">
                          <span className="font-medium">{line.label}</span>
                          {line.printed_code && <span className="ml-1 text-xs text-muted-foreground">(mã {line.printed_code})</span>}
                        </TableCell>
                        <TableCell className="text-right whitespace-nowrap">{money(line, line.current)}</TableCell>
                        <TableCell className="text-right whitespace-nowrap text-muted-foreground">{money(line, line.previous)}</TableCell>
                        <TableCell className={cn("text-right whitespace-nowrap", pct == null ? "text-muted-foreground" : pct >= 0 ? "text-up-text" : "text-down-text")}>
                          {pct == null ? "—" : `${pct >= 0 ? "▲" : "▼"} ${formatPercent(Math.abs(pct), 1)}`}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs">
                          {!r ? (
                            <span className="text-muted-foreground">—</span>
                          ) : r.match ? (
                            <span className="inline-flex items-center gap-1 text-up-text"><BadgeCheck className="size-3.5" aria-hidden />khớp</span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-warn-text" title={`VCI: ${money(line, r.reference)}`}>
                              <AlertTriangle className="size-3.5" aria-hidden />lệch {formatNumber(r.diff_pct, 2)}% (VCI {money(line, Math.abs(r.reference))})
                            </span>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
            {checks.length > 0 && (
              <details className="text-xs">
                <summary className="cursor-pointer text-muted-foreground">Chi tiết kiểm tra số học</summary>
                <ul className="mt-1 flex flex-col gap-0.5 pl-1">
                  {checks.map((c) => (
                    <li key={c.formula} className={cn("inline-flex items-center gap-1", c.ok ? "text-up-text" : "text-warn-text")}>
                      {c.ok ? <BadgeCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}
                      <span className="text-foreground">{c.formula}</span>
                      {!c.ok && <span className="tabular-nums">(tính được {formatBillion(c.expected / 1e9)}, báo cáo ghi {formatBillion(c.actual / 1e9)})</span>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        ) : (
          <p className="text-sm text-muted-foreground">Chưa đọc được bảng kết quả kinh doanh từ PDF này.</p>
        )}

        {analysis.warnings.length > 0 && (
          <ul className="flex flex-col gap-1 text-xs text-warn-text">
            {analysis.warnings.map((w) => (
              <li key={w} className="flex items-start gap-1.5">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                <span>{w}</span>
              </li>
            ))}
          </ul>
        )}
        {analysis.ocr_pages.length > 0 && (
          <p className="flex items-center gap-1 text-[11px] text-muted-foreground">
            <ScanText className="size-3" aria-hidden /> Bản scan được đọc bằng OCR (EasyOCR qua vn-annual-report-miner); số liệu đã qua kiểm tra số học và đối chiếu ở trên.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
