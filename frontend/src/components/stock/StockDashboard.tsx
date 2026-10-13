"use client";

import { DatabaseZap, FileText, LineChart, Loader2, SearchX, Sparkles, WifiOff } from "lucide-react";
import { useState } from "react";

import { DocumentsTab } from "@/components/documents/DocumentsTab";
import { AiInsightsTab } from "@/components/insights/AiInsightsTab";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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

export function StockDashboard({ ticker }: { ticker: string }) {
  const [syncing, setSyncing] = useState(false);
  const dashboard = useDashboard(ticker, { pollWhileMissing: syncing });
  const history = useHistory(ticker, dashboard.isSuccess);
  const sync = useSyncStock(ticker);

  const error = dashboard.error instanceof ApiError ? dashboard.error : null;

  if (dashboard.isPending && !error) return <DashboardSkeleton />;

  if (error?.code === "STOCK_NOT_FOUND") {
    return (
      <EmptyState icon={SearchX} title={`Không tìm thấy mã ${ticker}`}>
        Mã này không có trong danh sách niêm yết HOSE / HNX / UPCOM. Hãy kiểm tra lại hoặc tìm theo tên công ty.
      </EmptyState>
    );
  }

  if (error?.code === "NO_PRICE_DATA") {
    return (
      <EmptyState icon={DatabaseZap} title={`${ticker} chưa có dữ liệu trong hệ thống`}>
        <p>Hệ thống sẽ tải lịch sử giá và báo cáo tài chính của mã này từ vnstock (mất khoảng 15–30 giây).</p>
        <Button
          className="mt-4"
          disabled={syncing}
          onClick={() => {
            setSyncing(true);
            sync.mutate();
          }}
        >
          {syncing ? <Loader2 className="animate-spin" /> : <DatabaseZap />}
          {syncing ? "Đang đồng bộ, trang sẽ tự cập nhật…" : "Đồng bộ dữ liệu ngay"}
        </Button>
        {sync.isError && <p className="mt-2 text-sm text-down-text">Không gửi được yêu cầu đồng bộ: {sync.error.message}</p>}
      </EmptyState>
    );
  }

  if (!dashboard.data) {
    return (
      <EmptyState icon={WifiOff} title="Không tải được dữ liệu">
        <p>{error?.message ?? "Lỗi không xác định"}</p>
        <Button className="mt-4" variant="outline" onClick={() => dashboard.refetch()}>
          Thử lại
        </Button>
      </EmptyState>
    );
  }

  const data = dashboard.data;
  return (
    // Khi làm mới: giữ nguyên khung cũ, làm mờ nhẹ - không nháy skeleton
    <div className={cn("flex flex-col gap-4 p-4 transition-opacity md:p-6", dashboard.isFetching && "opacity-70")}>
      <StockHeader data={data} refreshing={dashboard.isFetching} />

      <Tabs defaultValue="overview">
        <TabsList variant="line">
          <TabsTrigger value="overview">
            <LineChart aria-hidden />
            Tổng quan
          </TabsTrigger>
          <TabsTrigger value="ai">
            <Sparkles aria-hidden />
            AI Insights
          </TabsTrigger>
          <TabsTrigger value="documents">
            <FileText aria-hidden />
            Tài liệu & BCTC
          </TabsTrigger>
        </TabsList>
        {/* Tab chưa mở thì không render -> chỉ gọi API insights khi người dùng chọn */}
        <TabsContent value="overview" className="flex flex-col gap-4 pt-2">
          <OverviewTab ticker={ticker} data={data} bars={history.data?.bars} />
        </TabsContent>
        <TabsContent value="ai" className="pt-2">
          <AiInsightsTab ticker={ticker} />
        </TabsContent>
        <TabsContent value="documents" className="pt-2">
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
    <>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-4">
          <DashboardCards data={data} />
          <Card>
            <CardHeader>
              <CardTitle>Biểu đồ giá</CardTitle>
              <CardDescription>Nến ngày, giá điều chỉnh · MA20 / MA50 / MA200</CardDescription>
            </CardHeader>
            <CardContent>
              {bars ? (
                <CandlestickChart bars={bars} />
              ) : (
                <Skeleton className="h-[640px] w-full" />
              )}
            </CardContent>
          </Card>
        </div>
        <div className="flex flex-col gap-4">
          <RecommendationCard data={data} />
          <SignalsCard data={data} />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <ValuationChart valuation={data.fundamental.valuation} />
        <PiotroskiCard piotroski={data.fundamental.piotroski} />
      </div>

      <FinancialChart ticker={ticker} />
      <RiskPanel data={data} />
    </>
  );
}

function EmptyState({
  icon: Icon,
  title,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-[60vh] items-center justify-center p-6">
      <Card className="max-w-md text-center">
        <CardHeader className="items-center">
          <Icon className="mx-auto size-10 text-muted-foreground" />
          <CardTitle className="mt-2">{title}</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">{children}</CardContent>
      </Card>
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-4 p-4 md:p-6" aria-busy="true" aria-label="Đang tải dữ liệu">
      <div className="flex justify-between">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-8 w-40" />
          <Skeleton className="h-4 w-72" />
        </div>
        <Skeleton className="h-12 w-40" />
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-24" />
            ))}
          </div>
          <Skeleton className="h-[700px]" />
        </div>
        <div className="flex flex-col gap-4">
          <Skeleton className="h-80" />
          <Skeleton className="h-96" />
        </div>
      </div>
    </div>
  );
}
