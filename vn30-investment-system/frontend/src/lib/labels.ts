// Vietnamese labels and the flag legend. Text only: every number shown comes from the API.
// backend/tests/test_frontend_contract.py checks that every flag the backend can emit has
// an entry in FLAGS.

export type FlagInfo = { label: string; meaning: string; tone: 'info' | 'warn' | 'risk' };

export const FLAGS: Record<string, FlagInfo> = {
  // Company documents (stage 5).
  PUBLICATION_INFERRED: {
    label: 'Ngày công bố suy luận',
    meaning: 'Nguồn không ghi ngày công bố: ngày có hiệu lực = cuối năm tài chính + độ trễ cấu hình (110 ngày). Tài liệu không dùng để chấm điểm.',
    tone: 'info',
  },
  TEXT_NOT_EXTRACTED_ON_SOME_PAGES: {
    label: 'Có trang chưa trích xuất chữ',
    meaning: 'Trang không có lớp chữ (bản scan). Cần OCR (Tesseract, tiếng Việt) để tìm kiếm và tóm tắt các trang này.',
    tone: 'warn',
  },
  TICKER_REUSED: {
    label: 'Mã dùng lại',
    meaning: 'Báo cáo thuộc pháp nhân cũ từng dùng cùng mã, không phải doanh nghiệp hiện tại.',
    tone: 'risk',
  },
  USER_UPLOAD: {
    label: 'Người dùng tải lên',
    meaning: 'Tài liệu do người dùng tải lên; nguồn và quyền sử dụng do người tải chịu trách nhiệm.',
    tone: 'info',
  },
  LOW_CONFIDENCE: {
    label: 'Độ tin cậy thấp',
    meaning:
      'Nhóm ngành dưới 5 mã: chỉ tiêu FA chấm theo ngưỡng tuyệt đối kết hợp lịch sử 12–20 quý của chính công ty, không so được phân vị trong ngành.',
    tone: 'warn',
  },
  GENERIC_SECTOR_SET: {
    label: 'Bộ chỉ tiêu chung',
    meaning: 'Ngành chưa có bộ chỉ tiêu riêng (bất động sản, dầu khí, khác): dùng bộ chung theo đề bài.',
    tone: 'info',
  },
  VOLATILE_MARGIN: {
    label: 'Biên lợi nhuận biến động',
    meaning:
      'Ít nhất 2/3 thước đo (CV, độ lệch chuẩn, MAD) của biên lợi nhuận 12–20 quý trước vượt ngưỡng. Không có nghĩa doanh nghiệp có tính chu kỳ: có thể do ghi nhận theo dự án, lãi bất thường, thay đổi hợp nhất.',
    tone: 'warn',
  },
  MARGIN_PEAK_CAP: {
    label: 'Chặn đỉnh biên',
    meaning:
      'Biên hiện tại ≥ phân vị 80 của lịch sử biến động: điểm các chỉ tiêu dễ "đẹp giả" bị chặn ở 50. Quy tắc chưa kiểm chứng bằng backtest; điểm trước khi chặn luôn hiển thị bên cạnh.',
    tone: 'risk',
  },
  MARGIN_CHECK_UNAVAILABLE: {
    label: 'Không kiểm tra được biên',
    meaning: 'Thiếu biên lợi nhuận hoặc lịch sử dưới 12 quý: không xét biến động, không chặn.',
    tone: 'info',
  },
  CYCLICAL_SECTOR: {
    label: 'Ngành chu kỳ',
    meaning: 'Nhãn thông tin theo danh sách ngành chu kỳ đã duyệt; không làm đổi điểm.',
    tone: 'info',
  },
  NO_NEWS: {
    label: 'Không có tin',
    meaning:
      'Nguồn tin đã kiểm tra thành công và không có tin trong cửa sổ 30 ngày: NEWS = 50 (trung lập). Khác với lỗi nguồn tin.',
    tone: 'info',
  },
  NO_RELEVANT_NEWS: {
    label: 'Không có tin đủ điều kiện',
    meaning: 'Có tin nhưng không tin nào đủ độ tin cậy để tính: NEWS = 50 (trung lập).',
    tone: 'info',
  },
  TA_GAP_RULE_UNCHECKED: {
    label: 'Chưa kiểm tra phiên thiếu',
    meaning: 'Không có lịch giao dịch để đếm phiên thiếu trong cửa sổ chỉ báo.',
    tone: 'warn',
  },
  TA_GAP_IN_WINDOW: {
    label: 'Thiếu phiên trong cửa sổ',
    meaning:
      'Có phiên giao dịch của thị trường mà mã không có dữ liệu trong cửa sổ chỉ báo (chỉ báo vẫn tính khi thiếu ≤ 10% cửa sổ).',
    tone: 'warn',
  },
  LIQUIDITY_UNKNOWN: {
    label: 'Không rõ thanh khoản',
    meaning: 'Không tính được giá trị giao dịch bình quân 20 phiên.',
    tone: 'warn',
  },
  LOW_LIQUIDITY: {
    label: 'Thanh khoản thấp',
    meaning: 'Giá trị giao dịch bình quân 20 phiên dưới ngưỡng cấu hình (chỉ gắn cờ, không chấm điểm).',
    tone: 'warn',
  },
  SECTOR_UNMAPPED: {
    label: 'Chưa gán ngành',
    meaning: 'Mã chưa có trong cấu hình ngành: dùng bộ chỉ tiêu chung.',
    tone: 'warn',
  },
};

/** "TA_GAP_IN_WINDOW:rsi14:3" -> legend of TA_GAP_IN_WINDOW plus the detail. */
export function flagInfo(flag: string): FlagInfo & { code: string; detail?: string } {
  const [code, ...rest] = flag.split(':');
  const info = FLAGS[code] ?? {
    label: code,
    meaning: 'Cờ chưa có chú giải trong giao diện.',
    tone: 'info' as const,
  };
  const detail = rest.length === 2 ? `${metricLabel(rest[0])}: thiếu ${rest[1]} phiên` : rest.join(':') || undefined;
  return { ...info, code, detail };
}

export const STATUS: Record<string, string> = {
  COMPLETE: 'Đủ dữ liệu',
  PARTIAL_ANALYSIS: 'Phân tích một phần',
  INSUFFICIENT_DATA: 'Không đủ dữ liệu',
};

export const JOB_STATUS: Record<string, string> = {
  accepted: 'Đã nhận',
  pending: 'Đang chờ',
  running: 'Đang chạy',
  completed: 'Hoàn tất',
  failed: 'Lỗi',
  interrupted: 'Bị gián đoạn',
  cancelled: 'Đã hủy',
  cancel_requested: 'Đang hủy',
};

export const JOB_KIND: Record<string, string> = {
  refresh: 'Cập nhật dữ liệu',
  vn30_refresh: 'Cập nhật rổ VN30',
  analysis: 'Phân tích',
  report: 'Báo cáo PDF',
  backtest: 'Backtest',
  documents: 'Tài liệu doanh nghiệp',
};

export const SECTORS: Record<string, string> = {
  banking: 'Ngân hàng',
  securities: 'Chứng khoán',
  technology: 'Công nghệ',
  retail: 'Bán lẻ',
  steel: 'Thép',
  consumer_staples: 'Tiêu dùng thiết yếu',
  real_estate: 'Bất động sản',
  oil_gas: 'Dầu khí',
  general: 'Khác (bộ chung)',
};

export function sectorLabel(sector: string | null | undefined): string {
  return sector ? (SECTORS[sector] ?? sector) : '—';
}

const METRICS: Record<string, string> = {
  roe: 'ROE',
  roa: 'ROA',
  nim: 'Biên lãi ròng (NIM)',
  npl: 'Tỷ lệ nợ xấu',
  npl_coverage: 'Bao phủ nợ xấu',
  casa: 'Tỷ lệ CASA',
  cir: 'Chi phí/thu nhập (CIR)',
  loan_growth: 'Tăng trưởng tín dụng',
  pb: 'P/B',
  pe: 'P/E',
  pe_relative_history: 'P/E so với lịch sử 3–5 năm',
  brokerage_revenue_yoy: 'Tăng trưởng doanh thu môi giới',
  margin_equity: 'Dư nợ margin/vốn chủ',
  fvtpl_profit_yoy: 'Tăng trưởng lãi FVTPL',
  revenue_yoy: 'Tăng trưởng doanh thu',
  profit_yoy: 'Tăng trưởng lợi nhuận',
  eps_yoy: 'Tăng trưởng EPS',
  gross_margin: 'Biên lợi nhuận gộp',
  net_margin: 'Biên lợi nhuận ròng',
  inventory_turnover: 'Vòng quay hàng tồn kho',
  inventory_days: 'Số ngày tồn kho',
  cash_cycle: 'Chu kỳ tiền mặt',
  net_debt_ebitda: 'Nợ ròng/EBITDA',
  ev_ebitda: 'EV/EBITDA',
  price_ma200: 'Giá so với MA200',
  ma20_ma50: 'MA20 so với MA50',
  macd_histogram_pct: 'Histogram MACD / giá',
  rsi14: 'RSI 14 phiên',
  volume20_volume60: 'Khối lượng 20 phiên / 60 phiên',
  atr_close: 'ATR14 / giá',
};

export function metricLabel(metric: string): string {
  return METRICS[metric] ?? metric;
}

export const EVENTS: Record<string, string> = {
  earnings: 'Kết quả kinh doanh',
  dividend: 'Cổ tức',
  legal: 'Pháp lý',
  senior_personnel: 'Nhân sự cấp cao',
  leadership: 'Nhân sự',
  related_party: 'Giao dịch bên liên quan',
  merger: 'M&A, góp/thoái vốn',
  insider: 'Giao dịch nội bộ',
  capital: 'Vốn, trái phiếu',
  operations: 'Dự án, hợp đồng',
  governance: 'Quản trị',
  other: 'Khác',
};

export const DIRECTIONS: Record<string, string> = {
  positive: 'Tích cực',
  negative: 'Tiêu cực',
  neutral: 'Trung lập',
  mixed: 'Lẫn lộn',
};

export const BASIS: Record<string, string> = {
  OBSERVED_SNAPSHOT: 'Ảnh chụp rổ quan sát đúng ngày',
  VERIFIED_HISTORY: 'Lịch sử rổ đã xác minh (vn30_changes.csv)',
};
