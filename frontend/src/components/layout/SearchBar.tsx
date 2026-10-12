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
      else if (TICKER_PATTERN.test(query.trim())) go(query.trim()); // gõ đúng mã thì đi luôn, không cần chờ gợi ý
    } else if (e.key === "Escape") {
      setOpen(false);
      inputRef.current?.blur();
    }
  }

  const showList = open && query.trim().length > 0;

  return (
    <div className={cn("relative w-full max-w-xl", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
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
        placeholder="Tìm mã hoặc tên công ty (VD: FPT, vinamilk)…"
        className="h-9 pr-9 pl-8"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && results[active] ? `${listId}-${active}` : undefined}
      />
      <span className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground">
        {pending && query ? (
          <Loader2 className="size-4 animate-spin" aria-label="Đang tìm" />
        ) : (
          <kbd className="hidden rounded border px-1.5 text-[10px] sm:inline">/</kbd>
        )}
      </span>

      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="absolute top-full right-0 left-0 z-50 mt-1 max-h-96 overflow-auto rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg"
        >
          {results.length === 0 && !pending && (
            <li className="px-3 py-2 text-sm text-muted-foreground">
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
                "flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm",
                i === active && "bg-accent text-accent-foreground",
              )}
            >
              <span className="w-12 font-semibold">{item.ticker}</span>
              <span className="min-w-0 flex-1 truncate text-muted-foreground">
                {item.short_name ?? item.company_name}
              </span>
              <span className="flex shrink-0 items-center gap-1">
                {item.is_vn30 && <Badge variant="secondary">VN30</Badge>}
                <Badge variant="outline">{item.exchange}</Badge>
                {!item.has_data && (
                  <Badge variant="outline" className="text-muted-foreground">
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
