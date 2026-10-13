import { ChevronRight, ScanText } from "lucide-react";

import type { ThemeInsight, ThemeTrendPoint } from "@/lib/api";
import { formatNumber } from "@/lib/format";

/** Tô đậm từ khoá trong câu ví dụ (không phân biệt hoa thường). */
function Highlight({ text, keyword }: { text: string; keyword: string }) {
  const i = text.toLowerCase().indexOf(keyword.toLowerCase());
  if (i < 0 || !keyword) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark className="rounded-sm bg-series-1/15 px-0.5 text-foreground">{text.slice(i, i + keyword.length)}</mark>
      {text.slice(i + keyword.length)}
    </>
  );
}

function Trend({ themeKey, trend, year }: { themeKey: string; trend: ThemeTrendPoint[]; year: number }) {
  const prev = [...trend].reverse().find((p) => p.year < year && p.values[themeKey] != null);
  if (!prev) return null;
  const now = trend.find((p) => p.year === year)?.values[themeKey];
  const before = prev.values[themeKey];
  if (now == null) return null;
  const up = now > before;
  const same = Math.abs(now - before) < 0.05;
  return (
    <span className="text-xs text-muted-foreground tabular-nums">
      {prev.year}: {formatNumber(before, 1)}{" "}
      {same ? "=" : <span className={up ? "text-up-text" : "text-down-text"}>{up ? "▲" : "▼"}</span>}
    </span>
  );
}

export function ReportThemes({
  themes,
  trend,
  year,
  wordCount,
}: {
  themes: ThemeInsight[];
  trend: ThemeTrendPoint[];
  year: number;
  wordCount: number | null | undefined;
}) {
  if (themes.length === 0) return null;
  const max = Math.max(...themes.map((t) => t.per_10k_words), 1);

  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">Chủ đề doanh nghiệp nhấn mạnh</h3>
      <p className="text-xs text-muted-foreground">
        Số lần đề cập trên 10.000 từ{wordCount ? ` (báo cáo dài ${formatNumber(wordCount, 0)} từ)` : ""}, đếm theo từ điển
        của vn-annual-report-miner. So sánh được giữa các năm và giữa các công ty.
      </p>
      <ul className="divide-y rounded-lg border">
        {themes.map((t) => (
          <li key={t.key}>
            <details className="group px-3 py-2">
              <summary className="flex cursor-pointer list-none flex-col gap-1.5 [&::-webkit-details-marker]:hidden">
                <div className="flex items-center gap-2 text-sm">
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
                  <span className="flex-1 font-medium">{t.label}</span>
                  <Trend themeKey={t.key} trend={trend} year={year} />
                  <span className="w-14 text-right font-semibold tabular-nums">{formatNumber(t.per_10k_words, 1)}</span>
                </div>
                {/* Một chuỗi độ lớn -> một màu; giá trị đã ghi bằng chữ bên phải */}
                <div className="ml-6 h-1.5 rounded-full bg-muted" aria-hidden>
                  <div className="h-full rounded-full bg-series-1" style={{ width: `${(t.per_10k_words / max) * 100}%` }} />
                </div>
              </summary>
              <div className="mt-2 flex flex-col gap-2 pl-6 text-xs">
                <p className="text-muted-foreground tabular-nums">
                  {formatNumber(t.hits, 0)} lần trên {t.pages} trang
                  {t.fuzzy_hits > 0 && ` (${t.fuzzy_hits} lần khớp gần đúng trên trang OCR)`}
                  {t.breakdown && " · " + t.breakdown.map((b) => `${b.label} ${formatNumber(b.hits, 0)}`).join(" · ")}
                </p>
                {t.top_keywords.length > 0 && (
                  <ul className="flex flex-wrap gap-1" aria-label="Từ khoá xuất hiện nhiều nhất">
                    {t.top_keywords.map((k) => (
                      <li key={k.keyword} className="rounded-full border px-2 py-0.5">
                        {k.keyword} <span className="text-muted-foreground tabular-nums">{k.count}</span>
                      </li>
                    ))}
                  </ul>
                )}
                {t.examples.map((e) => (
                  <blockquote key={e.page} className="border-l-2 border-border pl-2 leading-relaxed">
                    <Highlight text={e.text} keyword={e.keyword} />
                    <footer className="mt-0.5 flex items-center gap-1 text-muted-foreground">
                      trang {e.page}
                      {e.ocr && (
                        <span className="inline-flex items-center gap-0.5">
                          · <ScanText className="size-3" aria-hidden /> OCR
                        </span>
                      )}
                    </footer>
                  </blockquote>
                ))}
              </div>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
