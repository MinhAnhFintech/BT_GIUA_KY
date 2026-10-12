"use client";

import { CandlestickChart, LayoutDashboard, Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";

import { SearchBar } from "./SearchBar";
import { ThemeToggle } from "./ThemeToggle";
import { Watchlist } from "./Watchlist";

function HomeLink({ active, onNavigate }: { active: boolean; onNavigate: () => void }) {
  return (
    <Link
      href="/"
      onClick={onNavigate}
      className={cn(
        "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-sidebar-accent",
        active && "bg-sidebar-accent font-medium",
      )}
    >
      <LayoutDashboard className="size-4" aria-hidden />
      Cơ hội đầu tư VN30
    </Link>
  );
}

/**
 * usePathname chỉ dùng để tô sáng mục đang mở. Với cacheComponents, đọc pathname dưới route động
 * phải nằm trong Suspense -> fallback là chính menu đó (không tô sáng) để layout vẫn prerender được.
 */
function ActiveHomeLink({ onNavigate }: { onNavigate: () => void }) {
  return <HomeLink active={usePathname() === "/"} onNavigate={onNavigate} />;
}

function ActiveWatchlist({ onNavigate }: { onNavigate: () => void }) {
  return <Watchlist activePath={usePathname()} onNavigate={onNavigate} />;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const closeMobile = () => setMobileOpen(false);

  const sidebar = (
    <div className="flex h-full flex-col">
      <Link href="/" onClick={closeMobile} className="flex h-14 items-center gap-2 px-4 font-semibold">
        <CandlestickChart className="size-5 text-series-1" aria-hidden />
        <span>StockLens VN</span>
      </Link>
      <Separator />
      <nav className="p-2">
        <Suspense fallback={<HomeLink active={false} onNavigate={closeMobile} />}>
          <ActiveHomeLink onNavigate={closeMobile} />
        </Suspense>
      </nav>
      <Separator />
      <ScrollArea className="min-h-0 flex-1 p-2">
        <Suspense fallback={<Watchlist activePath={null} onNavigate={closeMobile} />}>
          <ActiveWatchlist onNavigate={closeMobile} />
        </Suspense>
      </ScrollArea>
      <p className="border-t p-3 text-[11px] leading-snug text-muted-foreground">
        Dữ liệu: vnstock (VCI). Giá điều chỉnh, đơn vị đồng. Chỉ mang tính tham khảo.
      </p>
    </div>
  );

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r bg-sidebar text-sidebar-foreground lg:block">
        {sidebar}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-black/40"
            aria-label="Đóng menu"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 border-r bg-sidebar shadow-xl">
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-3 right-2"
              onClick={() => setMobileOpen(false)}
              aria-label="Đóng menu"
            >
              <X className="size-4" />
            </Button>
            {sidebar}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-background/85 px-4 backdrop-blur">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="Mở danh sách theo dõi"
          >
            <Menu className="size-4" />
          </Button>
          <SearchBar />
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </header>
        <main className="flex-1">{children}</main>
      </div>
    </div>
  );
}
