"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Keyword } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

import { SENTIMENT, SentimentTag, scoreToLabel } from "./sentiment";

const MIN_PX = 12;
const MAX_PX = 30;
// Ngưỡng tô màu cao hơn ngưỡng của từng tin: mã có tin chung tích cực (vd +0,25) không bị tô xanh cả đám mây
const TONE_THRESHOLD = 0.3;

export function KeywordCloud({ keywords }: { keywords: Keyword[] }) {
  const [view, setView] = useState<"cloud" | "list">("cloud");
  const max = Math.max(...keywords.map((k) => k.count), 1);
  const min = Math.min(...keywords.map((k) => k.count), max);
  // Cỡ chữ theo căn bậc hai số tin: diện tích chữ ~ tần suất, từ hiếm vẫn đọc được
  const size = (count: number) =>
    max === min ? (MIN_PX + MAX_PX) / 2 : MIN_PX + ((Math.sqrt(count) - Math.sqrt(min)) / (Math.sqrt(max) - Math.sqrt(min))) * (MAX_PX - MIN_PX);
  // Xếp theo chữ cái để từ to / nhỏ đan xen như một đám mây, không thành bảng xếp hạng
  const cloud = [...keywords].sort((a, b) => a.term.localeCompare(b.term, "vi"));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Từ khoá nổi bật</CardTitle>
        <CardDescription>Cỡ chữ = số tin nhắc đến · màu và ▲▼ khi cảm xúc trung bình của các tin đó vượt ±0,3</CardDescription>
        <CardAction className="flex gap-1">
          <Button size="xs" variant={view === "cloud" ? "secondary" : "ghost"} onClick={() => setView("cloud")}>
            Word cloud
          </Button>
          <Button size="xs" variant={view === "list" ? "secondary" : "ghost"} onClick={() => setView("list")}>
            Danh sách
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent>
        {keywords.length === 0 ? (
          <p className="text-sm text-muted-foreground">Chưa đủ tin để rút trích từ khoá (cần từ xuất hiện ở ít nhất 2 tin).</p>
        ) : view === "cloud" ? (
          <>
            <ul className="flex flex-wrap items-baseline justify-center gap-x-4 gap-y-1 py-2" aria-label="Đám mây từ khoá">
              {cloud.map((k) => {
                const label = scoreToLabel(k.score, TONE_THRESHOLD);
                return (
                  <li
                    key={k.term}
                    className={cn(
                      "leading-tight font-semibold",
                      label === "NEUTRAL" ? "text-foreground/80" : SENTIMENT[label].text,
                    )}
                    style={{ fontSize: `${size(k.count)}px` }}
                    title={`${k.term}: ${k.count} tin · điểm ${k.score > 0 ? "+" : ""}${formatNumber(k.score, 2)}`}
                  >
                    {label === "POSITIVE" && <span className="mr-0.5 align-super text-[0.5em]" aria-hidden>▲</span>}
                    {label === "NEGATIVE" && <span className="mr-0.5 align-super text-[0.5em]" aria-hidden>▼</span>}
                    {k.term}
                    <span className="sr-only">
                      , {k.count} tin, {SENTIMENT[label].label}
                    </span>
                  </li>
                );
              })}
            </ul>
            <div className="mt-2 flex justify-center gap-4 text-xs text-muted-foreground">
              <span className="text-up-text">▲ tích cực</span>
              <span>trung lập</span>
              <span className="text-down-text">▼ tiêu cực</span>
            </div>
          </>
        ) : (
          <div className="max-h-80 overflow-y-auto rounded-md border">
            <Table className="tabular-nums">
              <TableHeader>
                <TableRow>
                  <TableHead>Từ khoá</TableHead>
                  <TableHead className="text-right">Số tin</TableHead>
                  <TableHead>Cảm xúc TB</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {keywords.map((k) => (
                  <TableRow key={k.term}>
                    <TableCell className="font-medium">{k.term}</TableCell>
                    <TableCell className="text-right">{k.count}</TableCell>
                    <TableCell>
                      <SentimentTag label={scoreToLabel(k.score, TONE_THRESHOLD)} score={k.score} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
