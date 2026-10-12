"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useHealth } from "@/hooks/useHealth";

function StatusBadge({ value }: { value?: string }) {
  if (!value) return <Badge variant="destructive">không kết nối</Badge>;
  return <Badge variant={value === "ok" ? "default" : "destructive"}>{value}</Badge>;
}

export default function Home() {
  const { data, isLoading, isError } = useHealth();
  const health = data?.data;

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-16">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Phân tích cơ hội đầu tư cổ phiếu</h1>
        <p className="mt-2 text-muted-foreground">
          Giai đoạn 1 – kiểm tra kết nối Frontend ↔ Backend ↔ PostgreSQL.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Trạng thái hệ thống</CardTitle>
          <CardDescription>Dữ liệu từ GET /api/v1/health</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {isLoading ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-5 w-56" />
              <Skeleton className="h-5 w-72" />
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <span>Backend API</span>
                <StatusBadge value={isError ? undefined : health?.api} />
              </div>
              <div className="flex items-center justify-between">
                <span>PostgreSQL</span>
                <StatusBadge value={isError ? undefined : health?.database} />
              </div>
              <div>
                <span>Bảng dữ liệu ({health?.tables.length ?? 0})</span>
                <div className="mt-2 flex flex-wrap gap-2">
                  {health?.tables.map((t) => (
                    <Badge key={t} variant="outline">
                      {t}
                    </Badge>
                  ))}
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
