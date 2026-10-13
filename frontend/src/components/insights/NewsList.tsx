"use client";

import { ExternalLink, FileText } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { NewsItem, SentimentLabel } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

import { SENTIMENT, SENTIMENT_ORDER, SentimentTag } from "./sentiment";

function NewsRow({ item }: { item: NewsItem }) {
  const label = item.sentiment_label;
  return (
    <li className="flex gap-3 py-3">
      {/* Vạch màu bên trái = nhãn cảm xúc (nhãn chữ vẫn hiển thị bên dưới) */}
      <span className={cn("w-1 shrink-0 rounded-full", label ? SENTIMENT[label].mark : "bg-muted")} aria-hidden />
      <div className="flex min-w-0 flex-col gap-1">
        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          className="group inline-flex items-start gap-1 text-sm font-medium hover:underline"
        >
          {item.is_disclosure && <FileText className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-label="Công bố thông tin" />}
          <span>{item.title}</span>
          <ExternalLink className="mt-0.5 size-3 shrink-0 opacity-0 transition-opacity group-hover:opacity-60" aria-hidden />
        </a>
        {item.summary && <p className="line-clamp-2 text-xs text-muted-foreground">{item.summary}</p>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <SentimentTag label={label} score={item.sentiment_score} />
          <span className="tabular-nums">{formatDateTime(item.published_at)}</span>
          <span>{item.is_disclosure ? "Công bố thông tin" : item.source}</span>
        </div>
      </div>
    </li>
  );
}

export function HighlightsCard({ items }: { items: NewsItem[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Tin nổi bật</CardTitle>
        <CardDescription>Tin có tín hiệu rõ nhất (tích cực hoặc tiêu cực), xếp theo độ mạnh của điểm</CardDescription>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">Không có tin nào mang tín hiệu rõ ràng trong giai đoạn này - phần lớn là tin trung lập.</p>
        ) : (
          <ul className="divide-y">
            {items.map((n) => (
              <NewsRow key={n.url} item={n} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export function NewsListCard({ items }: { items: NewsItem[] }) {
  const [filter, setFilter] = useState<SentimentLabel | "ALL">("ALL");
  const rows = filter === "ALL" ? items : items.filter((n) => n.sentiment_label === filter);
  const count = (l: SentimentLabel) => items.filter((n) => n.sentiment_label === l).length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Toàn bộ tin tức</CardTitle>
        <CardDescription>Nguồn CafeF · tin công bố thông tin đánh dấu bằng biểu tượng tài liệu</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-1" role="group" aria-label="Lọc theo cảm xúc">
          <Button size="xs" variant={filter === "ALL" ? "secondary" : "ghost"} aria-pressed={filter === "ALL"} onClick={() => setFilter("ALL")}>
            Tất cả ({items.length})
          </Button>
          {SENTIMENT_ORDER.map((l) => (
            <Button key={l} size="xs" variant={filter === l ? "secondary" : "ghost"} aria-pressed={filter === l} onClick={() => setFilter(l)}>
              {SENTIMENT[l].label} ({count(l)})
            </Button>
          ))}
        </div>
        <ul className="max-h-[560px] divide-y overflow-y-auto pr-1">
          {rows.map((n) => (
            <NewsRow key={n.url} item={n} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
