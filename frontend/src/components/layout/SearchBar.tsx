"use client";

import { Loader2, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { useDebounce } from "@/hooks/useDebounce";
import { useStockSearch } from "@/hooks/useStockData";
import { cn } from "@/lib/utils";

const TICKER_PATTERN = /^[A-Za-z0-9]{3,5}$/;

export function SearchBar({ className }: { className?: string }) {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  // Gõ xong 500ms mới gọi API /search
  const debounced = useDebounce(query, 500);
  const { data: results = [], isFetching } = useStockSearch(debounced);
  const pending = query.trim() !== debounced.trim() || isFetching;

  // Phím "/" để focus ô tìm kiếm từ bất kỳ đâu
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.key === "/" && !["INPUT", "TEXTAREA"].includes(target.tagName)) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function go(ticker: string) {
    setQuery("");
    setOpen(false);
    inputRef.current?.blur();
    router.push(`/stocks/${ticker.toUpperCase()}`);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const pick = results[active];
      if (pick && !pending) go(pick.ticker);
      else if (TICKER_PATTERN.test(query.trim())) go(query.trim());
    } else if (e.key === "Escape") {
      setOpen(false);
      inputRef.current?.blur();
    }
  }

  const showList = open && query.trim().length > 0;

  return (
    <div className={cn("relative w-full max-w-xl", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-600 dark:text-slate-300 z-10" />
      <Input
        ref={inputRef}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={onKeyDown}
        placeholder="Tìm mã hoặc tên công ty (VD: FPT, Vinamilk)…"
        className="h-9.5 pr-9 pl-9 text-sm font-semibold border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 shadow-sm focus-visible:ring-1 focus-visible:ring-slate-400 dark:focus-visible:ring-slate-600 transition-all rounded-xl"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && results[active] ? `${listId}-${active}` : undefined}
      />
      <span className="absolute top-1/2 right-3 -translate-y-1/2 text-slate-500">
        {pending && query ? (
          <Loader2 className="size-4 animate-spin text-slate-600 dark:text-slate-400" aria-label="Đang tìm" />
        ) : (
          <kbd className="hidden rounded-md border border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 text-[10px] font-bold text-slate-600 dark:text-slate-300 sm:inline shadow-2xs">
            /
          </kbd>
        )}
      </span>

      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="absolute top-full right-0 left-0 z-50 mt-1.5 max-h-96 overflow-auto rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 p-1.5 text-slate-900 dark:text-slate-100 shadow-xl"
        >
          {results.length === 0 && !pending && (
            <li className="px-3 py-2.5 text-xs font-medium text-slate-500 dark:text-slate-400">
              Không tìm thấy “{query.trim()}”
              {TICKER_PATTERN.test(query.trim()) && " - nhấn Enter để mở mã này"}
            </li>
          )}
          {results.map((item, i) => (
            <li
              key={item.ticker}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault();
                go(item.ticker);
              }}
              onMouseEnter={() => setActive(i)}
              className={cn(
                "flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-xs font-semibold transition-colors",
                i === active
                  ? "bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-white"
                  : "text-slate-700 dark:text-slate-300"
              )}
            >
              <span className="w-12 font-extrabold text-sm text-slate-900 dark:text-white">{item.ticker}</span>
              <span className="min-w-0 flex-1 truncate font-medium text-slate-500 dark:text-slate-400">
                {item.short_name ?? item.company_name}
              </span>
              <span className="flex shrink-0 items-center gap-1">
                {item.is_vn30 && (
                  <Badge variant="secondary" className="bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-[10px] font-bold border-none">
                    VN30
                  </Badge>
                )}
                <Badge variant="outline" className="border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400 text-[10px]">
                  {item.exchange}
                </Badge>
                {!item.has_data && (
                  <Badge variant="outline" className="border-slate-200 dark:border-slate-800 text-slate-400 text-[10px]">
                    chưa có dữ liệu
                  </Badge>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}