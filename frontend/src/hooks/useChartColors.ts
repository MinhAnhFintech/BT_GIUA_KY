import { useTheme } from "next-themes";
import { useMemo } from "react";

const TOKENS = ["series-1", "series-2", "series-3", "up", "down", "neutral-mark", "chart-grid", "chart-axis"] as const;
type Token = (typeof TOKENS)[number];
export type ChartColors = Record<Token | "surface", string>;

const FALLBACK: ChartColors = {
  surface: "#ffffff",
  "series-1": "#2a78d6",
  "series-2": "#eb6834",
  "series-3": "#1baf7a",
  up: "#0ca30c",
  down: "#d03b3b",
  "neutral-mark": "#8a8a8a",
  "chart-grid": "#ececec",
  "chart-axis": "#8a8a8a",
};

/** Đọc token màu từ CSS theo theme hiện tại (SVG attribute không hiểu var(--x)). */
export function useChartColors(): ChartColors {
  const { resolvedTheme } = useTheme();
  return useMemo(() => {
    if (typeof document === "undefined") return FALLBACK;
    const style = getComputedStyle(document.documentElement);
    const tokens = Object.fromEntries(
      TOKENS.map((t) => [t, style.getPropertyValue(`--${t}`).trim() || FALLBACK[t]]),
    ) as Record<Token, string>;
    // Nền card (dùng cho vòng 2px quanh điểm đánh dấu)
    return { ...tokens, surface: resolvedTheme === "dark" ? "#171717" : "#ffffff" };
  }, [resolvedTheme]);
}
