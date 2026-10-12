import type { Metadata } from "next";

import { StockDashboard } from "@/components/stock/StockDashboard";

export async function generateMetadata(props: PageProps<"/stocks/[ticker]">): Promise<Metadata> {
  const { ticker } = await props.params;
  return { title: `${ticker.toUpperCase()} - Phân tích cổ phiếu` };
}

export default async function StockPage(props: PageProps<"/stocks/[ticker]">) {
  const { ticker } = await props.params;
  // key: đổi mã thì reset toàn bộ state của dashboard (khoảng thời gian, trạng thái đồng bộ...)
  const symbol = decodeURIComponent(ticker).toUpperCase();
  return <StockDashboard key={symbol} ticker={symbol} />;
}
