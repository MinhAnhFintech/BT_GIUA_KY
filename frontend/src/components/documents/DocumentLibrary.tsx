"use client";

import { BadgeCheck, ExternalLink, Loader2, Sparkles, XCircle } from "lucide-react";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMineDocument } from "@/hooks/useStockData";
import type { CompanyDocument, DocumentsData } from "@/lib/api";
import { formatBillion, formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const MINABLE = new Set(["FINANCIAL_STATEMENT", "ANNUAL_REPORT"]);
const PAGE = 40;

function attributes(doc: CompanyDocument): string {
  const parts = [];
  if (doc.consolidated === true) parts.push("hợp nhất");
  if (doc.consolidated === false) parts.push("công ty mẹ");
  if (doc.assurance === "AUDITED") parts.push("đã kiểm toán");
  if (doc.assurance === "REVIEWED") parts.push("đã soát xét");
  return parts.join(" · ");
}

function Status({ doc, onMine, busy }: { doc: CompanyDocument; onMine: () => void; busy: boolean }) {
  if (doc.status === "PENDING" || doc.status === "PROCESSING") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <Loader2 className="size-3.5 animate-spin" aria-hidden /> Đang phân tích…
      </span>
    );
  }
  if (doc.status === "COMPLETED") {
    const s = doc.summary;
    return (
      <span className="inline-flex flex-col text-xs">
        <span className="inline-flex items-center gap-1 text-up-text">
          <BadgeCheck className="size-3.5" aria-hidden /> Đã phân tích
        </span>
        {s?.net_profit != null && <span className="text-muted-foreground tabular-nums">LNST {formatBillion(s.net_profit / 1e9)}</span>}
        {s?.compared ? <span className="text-muted-foreground tabular-nums">khớp VCI {s.matched}/{s.compared}</span> : null}
        {s?.risks != null && <span className="text-muted-foreground">{s.risks} rủi ro · {s.themes} chủ đề</span>}
      </span>
    );
  }
  if (doc.status === "FAILED") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-down-text" title={doc.error_message ?? ""}>
        <XCircle className="size-3.5" aria-hidden /> Lỗi
        <Button size="xs" variant="ghost" onClick={onMine} disabled={busy}>Thử lại</Button>
      </span>
    );
  }
  if (!MINABLE.has(doc.category)) return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <Button size="xs" variant="outline" onClick={onMine} disabled={busy}>
      <Sparkles aria-hidden /> Phân tích
    </Button>
  );
}

export function DocumentLibrary({ ticker, data }: { ticker: string; data: DocumentsData }) {
  const mine = useMineDocument(ticker);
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
    <Card>
      <CardHeader>
        <CardTitle>Kho tài liệu</CardTitle>
        <CardDescription>
          {data.items.length} tài liệu PDF của {ticker} (nguồn CafeF). Bấm “Phân tích” để AI đọc một BCTC / báo cáo thường
          niên bất kỳ (1–4 phút, bản scan được OCR).
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-1" role="group" aria-label="Loại tài liệu">
          {categories.map(([key, c]) => (
            <Button key={key} size="xs" variant={category === key ? "secondary" : "ghost"} aria-pressed={category === key}
                    onClick={() => { setCategory(key); setYear("ALL"); setLimit(PAGE); }}>
              {c.label} ({c.count})
            </Button>
          ))}
        </div>
        {years.length > 1 && (
          <div className="flex flex-wrap gap-1" role="group" aria-label="Năm">
            <Button size="xs" variant={year === "ALL" ? "secondary" : "ghost"} onClick={() => setYear("ALL")}>Mọi năm</Button>
            {years.slice(0, 12).map((y) => (
              <Button key={y} size="xs" variant={year === y ? "secondary" : "ghost"} onClick={() => setYear(y)}>{y}</Button>
            ))}
          </div>
        )}
        {mine.isError && <p className="text-xs text-down-text">{mine.error.message}</p>}
        {mine.isSuccess && <p className="text-xs text-muted-foreground">{mine.data}</p>}
        <div className="overflow-x-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-24">Kỳ / ngày</TableHead>
                <TableHead>Tài liệu</TableHead>
                <TableHead className="w-44">AI phân tích</TableHead>
                <TableHead className="w-16 text-right">PDF</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.slice(0, limit).map((doc) => (
                <TableRow key={doc.id} className={cn(doc.status === "COMPLETED" && "bg-muted/40")}>
                  <TableCell className="whitespace-nowrap tabular-nums text-muted-foreground">
                    {doc.period ?? (doc.published_on ? formatDate(doc.published_on) : doc.year ?? "—")}
                  </TableCell>
                  <TableCell>
                    <div className="font-medium">{doc.title}</div>
                    {attributes(doc) && <div className="text-xs text-muted-foreground">{attributes(doc)}</div>}
                  </TableCell>
                  <TableCell>
                    <Status doc={doc} busy={mine.isPending} onMine={() => mine.mutate(doc.id)} />
                  </TableCell>
                  <TableCell className="text-right">
                    <a href={doc.url} target="_blank" rel="noopener noreferrer" aria-label={`Mở PDF ${doc.title}`}
                       className="inline-flex items-center text-muted-foreground hover:text-foreground">
                      <ExternalLink className="size-4" aria-hidden />
                    </a>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        {rows.length > limit && (
          <Button size="sm" variant="ghost" className="self-center" onClick={() => setLimit((l) => l + PAGE)}>
            Xem thêm ({rows.length - limit} tài liệu)
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
