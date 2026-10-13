/** Định dạng số theo chuẩn Việt Nam. Giá từ API ở đơn vị nghìn đồng. */

const vi = (digits: number) =>
  new Intl.NumberFormat("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

const empty = "—";

/** 57.1 (nghìn đồng) -> "57.100" */
export function formatPrice(thousandVnd: number | null | undefined): string {
  if (thousandVnd == null) return empty;
  return vi(0).format(Math.round(thousandVnd * 1000));
}

export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value == null) return empty;
  return vi(digits).format(value);
}

export function formatPercent(value: number | null | undefined, digits = 1, signed = false): string {
  if (value == null) return empty;
  const text = `${vi(digits).format(value)}%`;
  return signed && value > 0 ? `+${text}` : text;
}

/** Số tiền đơn vị tỷ đồng -> "1.234 tỷ" / "12,3 nghìn tỷ" */
export function formatBillion(value: number | null | undefined): string {
  if (value == null) return empty;
  if (Math.abs(value) >= 1000) return `${vi(1).format(value / 1000)} nghìn tỷ`;
  return `${vi(0).format(value)} tỷ`;
}

export function formatVolume(value: number | null | undefined): string {
  if (value == null) return empty;
  if (value >= 1e6) return `${vi(2).format(value / 1e6)} tr`;
  if (value >= 1e3) return `${vi(1).format(value / 1e3)} N`;
  return vi(0).format(value);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return empty;
  const [y, m, d] = value.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

const viDateTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** Mốc thời gian ISO (có múi giờ) -> "11/10/2026 00:02" theo giờ Việt Nam. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return empty;
  const parts = Object.fromEntries(viDateTime.formatToParts(new Date(value)).map((p) => [p.type, p.value]));
  return `${parts.day}/${parts.month}/${parts.year} ${parts.hour}:${parts.minute}`;
}

/** Chiều thay đổi giá: dùng cho màu tăng/giảm (luôn kèm dấu +/- và mũi tên, không dựa vào màu). */
export function direction(value: number | null | undefined): "up" | "down" | "flat" {
  if (value == null || value === 0) return "flat";
  return value > 0 ? "up" : "down";
}
