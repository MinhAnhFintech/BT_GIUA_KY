import { BadgeCheck, ChevronRight, ExternalLink, FileSearch, Info, ShieldAlert } from "lucide-react";

import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { AnnualReportInsight } from "@/lib/api";
import { formatBillion, formatDateTime, formatPercent } from "@/lib/format";

import { ReportThemes } from "./ReportThemes";

function Growth({ computed, reported }: { computed?: number | null; reported?: number | null }) {
  const value = computed ?? reported;
  if (value == null) return null;
  return (
    <span className={value >= 0 ? "text-up-text" : "text-down-text"}>
      {value >= 0 ? "▲" : "▼"} {formatPercent(value, 1, true)} so với năm trước
    </span>
  );
}

export function AnnualReportCard({ report, ticker }: { report: AnnualReportInsight | null; ticker: string }) {
  if (!report) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Báo cáo thường niên</CardTitle>
          <CardDescription>Chưa có báo cáo thường niên nào của {ticker} được bóc tách.</CardDescription>
        </CardHeader>
        <CardContent className="text-xs text-muted-foreground">
          Chạy script bóc tách với link PDF của doanh nghiệp:
          <code className="mt-1 block rounded bg-muted px-2 py-1 font-mono">
            python scripts/mine_annual_report.py --ticker {ticker} --year 2025 --url &lt;link PDF&gt;
          </code>
        </CardContent>
      </Card>
    );
  }

  const plan = report.revenue_plan;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FileSearch className="size-4" aria-hidden />
          Báo cáo thường niên {report.year}
        </CardTitle>
        <CardDescription>
          AI đọc {report.page_count ?? "?"} trang PDF
          {(report.ocr_pages ?? []).length > 0 && ` (${report.ocr_pages?.length} trang scan đã OCR)`} · bóc tách lúc{" "}
          {formatDateTime(report.extracted_at)} · số trang ghi kèm để đối chiếu
        </CardDescription>
        {report.source_url && (
          <CardAction>
            <a
              href={report.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline"
            >
              PDF gốc <ExternalLink className="size-3" aria-hidden />
            </a>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        {/* Kế hoạch kinh doanh năm sau */}
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Kế hoạch kinh doanh {plan?.year ?? report.year + 1}</h3>
          {plan ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border p-3">
                  <div className="text-xs text-muted-foreground">Doanh thu kế hoạch</div>
                  <div className="text-2xl font-semibold tabular-nums">{formatBillion(plan.revenue)}</div>
                  <div className="text-xs tabular-nums">
                    <Growth computed={plan.revenue_growth_pct} reported={plan.revenue_growth_pct_reported} />
                  </div>
                  {plan.revenue_prev != null && (
                    <div className="text-xs text-muted-foreground tabular-nums">Năm {plan.year - 1}: {formatBillion(plan.revenue_prev)}</div>
                  )}
                </div>
                {plan.profit_before_tax != null && (
                  <div className="rounded-lg border p-3">
                    <div className="text-xs text-muted-foreground">Lợi nhuận trước thuế kế hoạch</div>
                    <div className="text-2xl font-semibold tabular-nums">{formatBillion(plan.profit_before_tax)}</div>
                    <div className="text-xs tabular-nums">
                      <Growth computed={plan.profit_before_tax_growth_pct} reported={plan.profit_before_tax_growth_pct_reported} />
                    </div>
                    {plan.profit_before_tax_prev != null && (
                      <div className="text-xs text-muted-foreground tabular-nums">
                        Năm {plan.year - 1}: {formatBillion(plan.profit_before_tax_prev)}
                      </div>
                    )}
                  </div>
                )}
              </div>
              <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
                {plan.verified ? (
                  <>
                    <BadgeCheck className="mt-0.5 size-3.5 shrink-0 text-up-text" aria-hidden />
                    Đã kiểm tra chéo: tăng trưởng tự tính từ số liệu khớp với tỷ lệ in trong báo cáo (trang {plan.page}).
                  </>
                ) : (
                  <>
                    <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                    Lấy từ {plan.method} (trang {plan.page}); % tăng trưởng là số doanh nghiệp tự công bố, chưa tự kiểm tra chéo được.
                  </>
                )}
              </p>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">Không tìm thấy bảng kế hoạch doanh thu trong báo cáo.</p>
          )}
        </section>

        {/* Tầm nhìn / sứ mệnh */}
        {report.vision.length > 0 && (
          <section className="flex flex-col gap-2">
            <h3 className="text-sm font-semibold">Tầm nhìn & sứ mệnh</h3>
            {report.vision.map((v) => (
              <blockquote key={v.page + v.text.slice(0, 20)} className="border-l-2 border-series-1 pl-3 text-sm leading-relaxed">
                “{v.text}”
                <footer className="mt-1 text-xs text-muted-foreground">
                  {v.heading ? `${v.heading.charAt(0)}${v.heading.slice(1).toLowerCase()} · ` : ""}trang {v.page}
                </footer>
              </blockquote>
            ))}
          </section>
        )}

        <ReportThemes themes={report.themes ?? []} trend={report.theme_trend ?? []} year={report.year} wordCount={report.word_count} />

        {/* Rủi ro */}
        <section className="flex flex-col gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <ShieldAlert className="size-4" aria-hidden />
            Rủi ro doanh nghiệp tự nhận diện ({report.risks.length})
          </h3>
          {report.risks.length === 0 ? (
            <p className="text-sm text-muted-foreground">Không tìm thấy bảng quản trị rủi ro.</p>
          ) : (
            <ul className="divide-y rounded-lg border">
              {report.risks.map((r) => (
                <li key={r.name}>
                  <details className="group px-3 py-2">
                    <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium [&::-webkit-details-marker]:hidden">
                      <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
                      <span className="flex-1">{r.name}</span>
                      <span className="text-xs font-normal text-muted-foreground">tr. {r.page}</span>
                    </summary>
                    <div className="mt-2 flex flex-col gap-2 pl-6 text-sm">
                      <p className="text-muted-foreground">{r.description}</p>
                      {r.mitigations.length > 0 && (
                        <div>
                          <div className="text-xs font-medium">Biện pháp quản trị</div>
                          <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                            {r.mitigations.map((m) => (
                              <li key={m}>{m}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          )}
        </section>

        {report.warnings.length > 0 && (
          <ul className="list-disc pl-4 text-xs text-muted-foreground">
            {report.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
