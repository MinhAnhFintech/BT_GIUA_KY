"use client";

import { Popover } from "@base-ui/react/popover";
import { CheckCircle2, ExternalLink, FileDown, Loader2, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useGenerateReport, useReportTask } from "@/hooks/useStockData";
import type { ReportRequest } from "@/lib/api";

type Section = NonNullable<ReportRequest["sections"]>[number];
type Period = NonNullable<ReportRequest["price_period"]>;

const SECTIONS: { key: Section; label: string }[] = [
  { key: "summary", label: "Tóm tắt & khuyến nghị" },
  { key: "technical", label: "Phân tích kỹ thuật" },
  { key: "fundamental", label: "Phân tích cơ bản & định giá" },
  { key: "ai", label: "AI Insights (tin tức, BCTN)" },
  { key: "documents", label: "Kiểm chứng BCTC (PDF gốc)" },
];
const PERIODS: { key: Period; label: string }[] = [
  { key: "6M", label: "6 tháng" },
  { key: "1Y", label: "1 năm" },
  { key: "2Y", label: "2 năm" },
];

export function ExportReportButton({ ticker }: { ticker: string }) {
  const [sections, setSections] = useState<Section[]>(SECTIONS.map((s) => s.key));
  const [period, setPeriod] = useState<Period>("1Y");
  const [taskId, setTaskId] = useState<string | null>(null);
  const tab = useRef<Window | null>(null);
  const generate = useGenerateReport();
  const task = useReportTask(taskId);
  const status = task.data?.status;
  const busy = generate.isPending || status === "PENDING" || status === "PROCESSING";

  // Xong thì chuyển tab đã mở sẵn sang file PDF; lỗi thì đóng tab
  useEffect(() => {
    if (status === "COMPLETED" && task.data?.download_url) {
      if (tab.current && !tab.current.closed) tab.current.location.href = task.data.download_url;
      tab.current = null;
    } else if (status === "FAILED") {
      tab.current?.close();
      tab.current = null;
    }
  }, [status, task.data?.download_url]);

  const start = () => {
    // Mở tab ngay trong thao tác click (trình duyệt chặn window.open gọi sau khi chờ API)
    tab.current = window.open("", "_blank");
    tab.current?.document.write(
      `<title>Đang tạo báo cáo ${ticker}…</title><p style="font-family:sans-serif;padding:2rem">Đang tạo báo cáo PDF ${ticker}…</p>`,
    );
    setTaskId(null);
    generate.mutate(
      { ticker, sections, price_period: period },
      {
        onSuccess: (t) => setTaskId(t.task_id),
        onError: () => {
          tab.current?.close();
          tab.current = null;
        },
      },
    );
  };

  const toggle = (key: Section) =>
    setSections((prev) => (prev.includes(key) ? prev.filter((s) => s !== key) : SECTIONS.map((s) => s.key).filter((k) => k === key || prev.includes(k))));

  return (
    <Popover.Root>
      <Popover.Trigger render={<Button variant="outline" size="sm" />}>
        {busy ? <Loader2 className="animate-spin" aria-hidden /> : <FileDown aria-hidden />}
        Xuất báo cáo PDF
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} align="end" className="z-50">
          <Popover.Popup className="w-72 rounded-lg border bg-popover p-4 text-sm text-popover-foreground shadow-lg outline-none">
            <Popover.Title className="font-semibold">Báo cáo phân tích {ticker}</Popover.Title>
            <fieldset className="mt-3 flex flex-col gap-1.5">
              <legend className="mb-1 text-xs text-muted-foreground">Nội dung</legend>
              {SECTIONS.map((s) => (
                <label key={s.key} className="flex cursor-pointer items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-[var(--series-1)]"
                    checked={sections.includes(s.key)}
                    onChange={() => toggle(s.key)}
                    disabled={busy}
                  />
                  {s.label}
                </label>
              ))}
            </fieldset>
            <fieldset className="mt-3">
              <legend className="mb-1 text-xs text-muted-foreground">Biểu đồ giá</legend>
              <div className="flex gap-1" role="radiogroup">
                {PERIODS.map((p) => (
                  <Button key={p.key} size="xs" variant={period === p.key ? "secondary" : "ghost"} role="radio"
                          aria-checked={period === p.key} onClick={() => setPeriod(p.key)} disabled={busy}>
                    {p.label}
                  </Button>
                ))}
              </div>
            </fieldset>

            <Button className="mt-4 w-full" onClick={start} disabled={busy || sections.length === 0}>
              {busy ? <Loader2 className="animate-spin" aria-hidden /> : <FileDown aria-hidden />}
              {busy ? (status === "PROCESSING" ? "Đang dựng PDF…" : "Đang xếp hàng…") : "Tạo PDF"}
            </Button>

            <div className="mt-2 min-h-5 text-xs" aria-live="polite">
              {generate.isError && <p className="text-down-text">{generate.error.message}</p>}
              {status === "FAILED" && (
                <p className="flex items-start gap-1 text-down-text">
                  <XCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  {task.data?.error_message ?? "Tạo báo cáo thất bại"}
                </p>
              )}
              {status === "COMPLETED" && task.data?.download_url && (
                <p className="flex items-center gap-1 text-up-text">
                  <CheckCircle2 className="size-3.5" aria-hidden /> Đã tạo xong.
                  <a href={task.data.download_url} target="_blank" rel="noopener noreferrer"
                     className="inline-flex items-center gap-0.5 font-medium underline">
                    Mở PDF <ExternalLink className="size-3" aria-hidden />
                  </a>
                </p>
              )}
            </div>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
