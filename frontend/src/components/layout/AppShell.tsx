"use client";

import { CandlestickChart, LayoutDashboard, Menu, X, ChevronRight, Sparkles } from "lucide-react";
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
        "flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-semibold transition-all group",
        active
          ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/20"
          : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800/60 hover:text-slate-900 dark:hover:text-white"
      )}
    >
      <div className="flex items-center gap-3">
        <LayoutDashboard className="size-4" aria-hidden />
        <span>Cơ hội đầu tư VN30</span>
      </div>
      <ChevronRight
        className={cn(
          "size-4 transition-transform group-hover:translate-x-0.5",
          active ? "opacity-100" : "opacity-0 group-hover:opacity-100"
        )}
      />
    </Link>
  );
}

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
    <div className="flex h-full flex-col justify-between bg-slate-50/70 dark:bg-slate-900/80 backdrop-blur-xl">
      <div>
        {/* LOGO THƯƠNG HIỆU */}
        <Link
          href="/"
          onClick={closeMobile}
          className="flex h-16 items-center gap-3 px-5 border-b border-slate-200/60 dark:border-slate-800"
        >
          <div className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 text-white shadow-md shadow-indigo-500/20">
            <CandlestickChart className="size-5" aria-hidden />
          </div>
          <div>
            <span className="font-extrabold text-base tracking-tight bg-gradient-to-r from-blue-600 via-indigo-600 to-purple-600 bg-clip-text text-transparent">
              StockLens VN
            </span>
            <div className="flex items-center gap-1 text-[10px] text-slate-400 font-semibold tracking-wider uppercase">
              <Sparkles className="size-2.5 text-amber-500" />
              VN30 Analytics
            </div>
          </div>
        </Link>

        {/* MENU CHÍNH */}
        <nav className="p-3">
          <Suspense fallback={<HomeLink active={false} onNavigate={closeMobile} />}>
            <ActiveHomeLink onNavigate={closeMobile} />
          </Suspense>
        </nav>

        <div className="px-3">
          <Separator className="bg-slate-200/60 dark:bg-slate-800" />
        </div>

        {/* DANH SÁCH THEO DÕI */}
        <ScrollArea className="h-[calc(100vh-220px)] p-3">
          <Suspense fallback={<Watchlist activePath={null} onNavigate={closeMobile} />}>
            <ActiveWatchlist onNavigate={closeMobile} />
          </Suspense>
        </ScrollArea>
      </div>

      {/* FOOTER BÊN DƯỚI */}
      <div className="p-3 border-t border-slate-200/60 dark:border-slate-800 bg-slate-100/50 dark:bg-slate-900/50">
        <p className="text-[10px] leading-snug text-slate-400 text-center font-medium">
          Dữ liệu: <span className="font-semibold text-slate-600 dark:text-slate-300">vnstock (VCI)</span>
          <br />
          Giá điều chỉnh · Đơn vị đồng
        </p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-100/40 dark:bg-slate-950">
      {/* SIDEBAR DESKTOP */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-slate-200/80 dark:border-slate-800 z-40 lg:block">
        {sidebar}
      </aside>

      {/* MOBILE MENU BACKDROP */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm transition-opacity"
            aria-label="Đóng menu"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-slate-200 dark:border-slate-800 bg-background shadow-2xl">
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-3.5 right-3 z-10 rounded-full"
              onClick={() => setMobileOpen(false)}
              aria-label="Đóng menu"
            >
              <X className="size-4" />
            </Button>
            {sidebar}
          </aside>
        </div>
      )}

      {/* NỘI DUNG CHÍNH (HEADER + MAIN) */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-slate-200/80 dark:border-slate-800 bg-white/80 dark:bg-slate-900/80 px-4 md:px-6 backdrop-blur-md">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden rounded-xl"
            onClick={() => setMobileOpen(true)}
            aria-label="Mở danh sách theo dõi"
          >
            <Menu className="size-5" />
          </Button>

          <div className="flex-1 max-w-md">
            <SearchBar />
          </div>

          <div className="ml-auto flex items-center gap-2">
            <ThemeToggle />
          </div>
        </header>

        <main className="flex-1">{children}</main>
      </div>
    </div>
  );
}