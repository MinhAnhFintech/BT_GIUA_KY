import { useCallback, useSyncExternalStore } from "react";

const STORAGE_KEY = "stock-watchlist";
const DEFAULT_WATCHLIST = ["FPT", "VCB", "HPG", "VNM", "MWG", "SSI"];
const EVENT = "watchlist-change";

let cache: string[] | null = null;

function read(): string[] {
  if (cache) return cache;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    cache = Array.isArray(parsed) ? parsed.filter((t): t is string => typeof t === "string") : DEFAULT_WATCHLIST;
  } catch {
    cache = DEFAULT_WATCHLIST; // chế độ ẩn danh / bị chặn bộ nhớ: vẫn chạy với danh sách mặc định
  }
  return cache;
}

function write(next: string[]) {
  cache = next;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // bỏ qua: danh sách vẫn giữ trong bộ nhớ của phiên hiện tại
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => {
    if (e.key === STORAGE_KEY) {
      cache = null;
      onChange();
    }
  };
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onStorage); // đồng bộ giữa các tab
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

export function useWatchlist() {
  const tickers = useSyncExternalStore(subscribe, read, () => DEFAULT_WATCHLIST);

  const toggle = useCallback((ticker: string) => {
    const current = read();
    write(current.includes(ticker) ? current.filter((t) => t !== ticker) : [...current, ticker]);
  }, []);

  const remove = useCallback((ticker: string) => write(read().filter((t) => t !== ticker)), []);

  return { tickers, toggle, remove, has: (ticker: string) => tickers.includes(ticker) };
}
