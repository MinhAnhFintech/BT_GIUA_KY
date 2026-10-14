"use client";

import {
  DatabaseZap,
  FileText,
  LineChart,
  Loader2,
  SearchX,
  Sparkles,
  WifiOff,
} from "lucide-react";
import { useState } from "react";

import { DocumentsTab } from "@/components/documents/DocumentsTab";
import { AiInsightsTab } from "@/components/insights/AiInsightsTab";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useDashboard, useHistory, useSyncStock } from "@/hooks/useStockData";
import { ApiError, type Dashboard, type PriceBar } from "@/lib/api";
import { cn } from "@/lib/utils";

import { CandlestickChart } from "./CandlestickChart";
import { DashboardCards } from "./DashboardCards";
import { FinancialChart } from "./FinancialChart";
import { PiotroskiCard } from "./PiotroskiCard";
import { RecommendationCard } from "./RecommendationCard";
import { RiskPanel } from "./RiskPanel";
import { SignalsCard } from "./SignalsCard";
import { StockHeader } from "./StockHeader";
import { ValuationChart } from "./ValuationChart";

/* ------------------------------------------------------------------ */
/* Màu theo CHỨC NĂNG của từng khối (class viết đầy đủ cho Tailwind)   */
/*   blue = chỉ số · violet = biểu đồ giá · emerald = khuyến nghị      */
/*   fuchsia = tín hiệu · cyan = định giá · indigo = tài chính         */
/*   rose = rủi ro                                                      */
/* ------------------------------------------------------------------ */
const TONES = {
  blue: {
    dot: "bg-blue-500",
    label: "text-blue-700 dark:text-blue-300",
    border: "border-t-blue-500",
    wash: "from-blue-500/10",
  },
  violet: {
    dot: "bg-violet-500",
    label: "text-violet-700 dark:text-violet-300",
    border: "border-t-violet-500",
    wash: "from-violet-500/10",
  },
  emerald: {
    dot: "bg-emerald-500",
    label: "text-emerald-700 dark:text-emerald-300",
    border: "border-t-emerald-500",
    wash: "from-emerald-500/10",
  },
  fuchsia: {
    dot: "bg-fuchsia-500",
    label: "text-fuchsia-700 dark:text-fuchsia-300",
    border: "border-t-fuchsia-500",
    wash: "from-fuchsia-500/10",
  },
  cyan: {
    dot: "bg-cyan-500",
    label: "text-cyan-700 dark:text-cyan-300",
    border: "border-t-cyan-500",
    wash: "from-cyan-500/10",
  },
  indigo: {
    dot: "bg-indigo-500",
    label: "text-indigo-700 dark:text-indigo-300",
    border: "border-t-indigo-500",
    wash: "from-indigo-500/10",
  },
  rose: {
    dot: "bg-rose-500",
    label: "text-rose-700 dark:text-rose-300",
    border: "border-t-rose-500",
    wash: "from-rose-500/10",
  },
  amber: {
    dot: "bg-amber-500",
    label: "text-amber-700 dark:text-amber-300",
    border: "border-t-amber-500",
    wash: "from-amber-500/10",
  },
} as const;
type Tone = keyof typeof TONES;

/* Khối có nhãn màu + dải màu phía trên để phân biệt chức năng */
function Section({
  tone,
  label,
  className,
  children,
}: {
  tone: Tone;
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  const t = TONES[tone];
  return (
    <section className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <div
        className={cn(
          "flex items-center gap-2 px-1 text-xs font-bold uppercase tracking-wider",
          t.label,
        )}
      >
        <span className={cn("size-2 rounded-full", t.dot)} aria-hidden />
        {label}
      </div>
      <div
        className={cn(
          "overflow-hidden rounded-xl border-t-4 bg-gradient-to-b to-transparent shadow-sm",
          t.border,
          t.wash,
        )}
      >
        {children}
      </div>
    </section>
  );
}

/* Tab: màu riêng cho từng tab khi được chọn */
const TAB_TONE = {
  indigo:
    "data-[state=active]:text-indigo-600 data-active:text-indigo-600 data-[state=active]:after:bg-indigo-500 dark:data-[state=active]:text-indigo-300 dark:data-active:text-indigo-300",
  fuchsia:
    "data-[state=active]:text-fuchsia-600 data-active:text-fuchsia-600 data-[state=active]:after:bg-fuchsia-500 dark:data-[state=active]:text-fuchsia-300 dark:data-active:text-fuchsia-300",
  cyan: "data-[state=active]:text-cyan-600 data-active:text-cyan-600 data-[state=active]:after:bg-cyan-500 dark:data-[state=active]:text-cyan-300 dark:data-active:text-cyan-300",
} as const;

export function StockDashboard({ ticker }: { ticker: string }) {
  const [syncing, setSyncing] = useState(false);
  const dashboard = useDashboard(ticker, { pollWhileMissing: syncing });
  const history = useHistory(ticker, dashboard.isSuccess);
  const sync = useSyncStock(ticker);

  const error = dashboard.error instanceof ApiError ? dashboard.error : null;

  if (dashboard.isPending && !error) return <DashboardSkeleton />;

  if (error?.code === "STOCK_NOT_FOUND") {
    return (
      <EmptyState
        icon={SearchX}
        tone="amber"
        title={`Không tìm thấy mã ${ticker}`}
      >
        Mã này không có trong danh sách niêm yết HOSE / HNX / UPCOM. Hãy kiểm
        tra lại hoặc tìm theo tên công ty.
      </EmptyState>
    );
  }

  if (error?.code === "NO_PRICE_DATA") {
    return (
      <EmptyState
        icon={DatabaseZap}
        tone="cyan"
        title={`${ticker} chưa có dữ liệu trong hệ thống`}
      >
        <p>
          Hệ thống sẽ tải lịch sử giá và báo cáo tài chính của mã này từ vnstock
          (mất khoảng 15–30 giây).
        </p>
        <Button
          className="mt-4 bg-cyan-600 text-white hover:bg-cyan-600/90"
          disabled={syncing}
          onClick={() => {
            setSyncing(true);
            sync.mutate();
          }}
        >
          {syncing ? <Loader2 className="animate-spin" /> : <DatabaseZap />}
          {syncing
            ? "Đang đồng bộ, trang sẽ tự cập nhật…"
            : "Đồng bộ dữ liệu ngay"}
        </Button>
        {sync.isError && (
          <p className="mt-2 rounded-md bg-rose-500/10 p-2 text-sm text-rose-700 dark:text-rose-300">
            Không gửi được yêu cầu đồng bộ: {sync.error.message}
          </p>
        )}
      </EmptyState>
    );
  }

  if (!dashboard.data) {
    return (
      <EmptyState icon={WifiOff} tone="rose" title="Không tải được dữ liệu">
        <p>{error?.message ?? "Lỗi không xác định"}</p>
        <Button
          className="mt-4 border-rose-500/40 text-rose-700 hover:bg-rose-500/10 dark:text-rose-300"
          variant="outline"
          onClick={() => dashboard.refetch()}
        >
          Thử lại
        </Button>
      </EmptyState>
    );
  }

  const data = dashboard.data;
  return (
    // Khi làm mới: giữ nguyên khung cũ, làm mờ nhẹ - không nháy skeleton
    <div
      className={cn(
        "flex flex-col gap-5 p-4 transition-opacity md:p-6",
        dashboard.isFetching && "opacity-70",
      )}
    >
      <StockHeader data={data} refreshing={dashboard.isFetching} />

      <Tabs defaultValue="overview">
        <TabsList
          variant="line"
          className="w-full justify-start gap-1 border-b"
        >
          <TabsTrigger
            value="overview"
            className={cn("font-semibold", TAB_TONE.indigo)}
          >
            <LineChart aria-hidden />
            Tổng quan
          </TabsTrigger>
          <TabsTrigger
            value="ai"
            className={cn("font-semibold", TAB_TONE.fuchsia)}
          >
            <Sparkles aria-hidden />
            AI Insights
          </TabsTrigger>
          <TabsTrigger
            value="documents"
            className={cn("font-semibold", TAB_TONE.cyan)}
          >
            <FileText aria-hidden />
            Tài liệu & BCTC
          </TabsTrigger>
        </TabsList>
        {/* Tab chưa mở thì không render -> chỉ gọi API insights khi người dùng chọn */}
        <TabsContent value="overview" className="flex flex-col gap-5 pt-3">
          <OverviewTab ticker={ticker} data={data} bars={history.data?.bars} />
        </TabsContent>
        <TabsContent value="ai" className="pt-3">
          <AiInsightsTab ticker={ticker} />
        </TabsContent>
        <TabsContent value="documents" className="pt-3">
          <DocumentsTab ticker={ticker} />
        </TabsContent>
      </Tabs>
    </div>
  );
}

function OverviewTab({
  ticker,
  data,
  bars,
}: {
  ticker: string;
  data: Dashboard;
  bars: PriceBar[] | undefined;
}) {
  return (
    <div className="flex flex-col gap-8">
      {" "}
      {/* Tăng khoảng cách giữa các phần (gap-8) để giao diện thoáng hơn */}
      {/* 1. KHUYẾN NGHỊ */}
      <section className="flex flex-col gap-2">
        <div className="flex items-center gap-2 px-2 text-sm font-extrabold uppercase tracking-wide text-emerald-700 dark:text-emerald-300">
          <span className="size-2.5 rounded-full bg-emerald-500" aria-hidden />
          Khuyến nghị
        </div>
        <div className="overflow-hidden rounded-3xl border border-emerald-500/20 bg-gradient-to-b from-emerald-500/10 to-transparent shadow-sm">
          <RecommendationCard data={data} />
        </div>
      </section>
      {/* 2. CHỈ SỐ CHÍNH */}
      <section className="flex flex-col gap-2">
        <div className="flex items-center gap-2 px-2 text-sm font-extrabold uppercase tracking-wide text-blue-700 dark:text-blue-300">
          <span className="size-2.5 rounded-full bg-blue-500" aria-hidden />
          Chỉ số chính
        </div>
        <div className="overflow-hidden rounded-3xl border border-blue-500/20 bg-gradient-to-b from-blue-500/10 to-transparent shadow-sm p-4">
          <DashboardCards data={data} />
        </div>
      </section>
      {/* 3. BIỂU ĐỒ GIÁ */}
      <Section
        tone="violet"
        label="Biểu đồ giá"
        className="text-sm font-extrabold"
      >
        <Card className="rounded-none border-0 bg-transparent shadow-none">
          <CardHeader>
            <CardDescription className="text-sm">
              Nến ngày, giá điều chỉnh ·{" "}
              <span className="font-bold text-amber-600 dark:text-amber-400">
                MA20
              </span>{" "}
              /{" "}
              <span className="font-bold text-blue-600 dark:text-blue-400">
                MA50
              </span>{" "}
              /{" "}
              <span className="font-bold text-fuchsia-600 dark:text-fuchsia-400">
                MA200
              </span>
            </CardDescription>
          </CardHeader>
          <CardContent>
            {bars ? (
              <CandlestickChart bars={bars} />
            ) : (
              <Skeleton className="h-[640px] w-full" />
            )}
          </CardContent>
        </Card>
      </Section>
      {/* 4. TÍN HIỆU KỸ THUẬT */}
      <Section
        tone="fuchsia"
        label="Tín hiệu kỹ thuật"
        className="text-sm font-extrabold"
      >
        <SignalsCard data={data} />
      </Section>
      {/* 5. CÁC PHẦN CÒN LẠI */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Section
          tone="cyan"
          label="Định giá"
          className="text-sm font-extrabold"
        >
          <ValuationChart valuation={data.fundamental.valuation} />
        </Section>
        <Section
          tone="blue"
          label="Sức khỏe tài chính"
          className="text-sm font-extrabold"
        >
          <PiotroskiCard piotroski={data.fundamental.piotroski} />
        </Section>
      </div>
      <Section
        tone="indigo"
        label="Kết quả kinh doanh"
        className="text-sm font-extrabold"
      >
        <FinancialChart ticker={ticker} />
      </Section>
      <Section tone="rose" label="Rủi ro" className="text-sm font-extrabold">
        <RiskPanel data={data} />
      </Section>
    </div>
  );
}

const EMPTY_TONE: Record<
  "amber" | "cyan" | "rose",
  { card: string; icon: string }
> = {
  amber: {
    card: "border-t-amber-500 from-amber-500/10",
    icon: "bg-amber-500/15 text-amber-600 dark:text-amber-400",
  },
  cyan: {
    card: "border-t-cyan-500 from-cyan-500/10",
    icon: "bg-cyan-500/15 text-cyan-600 dark:text-cyan-400",
  },
  rose: {
    card: "border-t-rose-500 from-rose-500/10",
    icon: "bg-rose-500/15 text-rose-600 dark:text-rose-400",
  },
};

function EmptyState({
  icon: Icon,
  tone,
  title,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>;
  tone: "amber" | "cyan" | "rose";
  title: string;
  children: React.ReactNode;
}) {
  const t = EMPTY_TONE[tone];
  return (
    <div className="flex min-h-[60vh] items-center justify-center p-6">
      <Card
        className={cn(
          "max-w-md border-t-4 bg-gradient-to-b to-transparent text-center shadow-md",
          t.card,
        )}
      >
        <CardHeader className="items-center">
          <span
            className={cn(
              "mx-auto flex size-16 items-center justify-center rounded-full",
              t.icon,
            )}
          >
            <Icon className="size-8" />
          </span>
          <CardTitle className="mt-3 text-lg">{title}</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          {children}
        </CardContent>
      </Card>
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <div
      className="flex flex-col gap-5 p-4 md:p-6"
      aria-busy="true"
      aria-label="Đang tải dữ liệu"
    >
      <Skeleton className="h-32 w-full rounded-2xl" />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex flex-col gap-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-24 rounded-xl" />
            ))}
          </div>
          <Skeleton className="h-[700px] rounded-xl" />
        </div>
        <div className="flex flex-col gap-5">
          <Skeleton className="h-80 rounded-xl" />
          <Skeleton className="h-96 rounded-xl" />
        </div>
      </div>
    </div>
  );
}
