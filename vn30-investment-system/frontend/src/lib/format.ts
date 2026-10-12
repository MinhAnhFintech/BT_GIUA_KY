// vi-VN formatting. Missing values are shown as an em dash, never as 0.
const TZ = 'Asia/Ho_Chi_Minh';
const cache = new Map<number, Intl.NumberFormat>();

function numberFormat(digits: number): Intl.NumberFormat {
  let format = cache.get(digits);
  if (!format) {
    format = new Intl.NumberFormat('vi-VN', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
    cache.set(digits, format);
  }
  return format;
}

export const MISSING = '—';

export function isNum(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function num(value: unknown, digits = 2): string {
  return isNum(value) ? numberFormat(digits).format(value) : MISSING;
}

/** 0.179 -> "17,9%" */
export function pct(fraction: unknown, digits = 1): string {
  return isNum(fraction) ? `${numberFormat(digits).format(fraction * 100)}%` : MISSING;
}

export function int(value: unknown): string {
  return isNum(value) ? numberFormat(0).format(value) : MISSING;
}

/** Large VND amounts: 394594733000 -> "394,6 tỷ đồng". */
export function vnd(value: unknown): string {
  if (!isNum(value)) return MISSING;
  const abs = Math.abs(value);
  if (abs >= 1e12) return `${num(value / 1e12, 2)} nghìn tỷ đồng`;
  if (abs >= 1e9) return `${num(value / 1e9, 1)} tỷ đồng`;
  if (abs >= 1e6) return `${num(value / 1e6, 1)} triệu đồng`;
  return `${int(value)} đồng`;
}

/** "2026-10-12" (a VN calendar date, no time zone shift) -> "12/10/2026" */
export function day(iso: string | null | undefined): string {
  if (!iso) return MISSING;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : iso;
}

const dateTimeFormat = new Intl.DateTimeFormat('vi-VN', {
  timeZone: TZ,
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

/** ISO timestamp with offset -> "12/10/2026 09:41 (GMT+7)" */
export function dateTime(iso: string | null | undefined): string {
  if (!iso) return MISSING;
  const value = new Date(iso);
  return Number.isNaN(value.getTime()) ? iso : `${dateTimeFormat.format(value)} (GMT+7)`;
}

export function duration(seconds: number | null | undefined): string {
  if (!isNum(seconds)) return MISSING;
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} giây`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  if (minutes < 60) return rest ? `${minutes} phút ${rest} giây` : `${minutes} phút`;
  return `${Math.floor(minutes / 60)} giờ ${minutes % 60} phút`;
}

/** Today in Vietnam as YYYY-MM-DD (the API's analysis dates are VN dates). */
export function todayVN(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TZ }).format(new Date());
}

export function shortHash(hash: string | null | undefined, length = 12): string {
  return hash ? hash.slice(0, length) : MISSING;
}
