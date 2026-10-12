# ruff: noqa: E501 - long Vietnamese sentences mirrored verbatim from the dashboard legend
"""Flag legend for PDFs: a mirror of FLAGS in frontend/src/lib/labels.ts.

test_pdf_reports.py::test_pdf_flag_legend_matches_the_dashboard keeps both identical.
"""

FLAGS: dict[str, tuple[str, str]] = {
    "PUBLICATION_INFERRED": (
        "Ngày công bố suy luận",
        "Nguồn không ghi ngày công bố: ngày có hiệu lực = cuối năm tài chính + độ trễ cấu hình (110 ngày). Tài liệu không dùng để chấm điểm.",
    ),
    "TEXT_NOT_EXTRACTED_ON_SOME_PAGES": (
        "Có trang chưa trích xuất chữ",
        "Trang không có lớp chữ (bản scan). Cần OCR (Tesseract, tiếng Việt) để tìm kiếm và tóm tắt các trang này.",
    ),
    "TICKER_REUSED": (
        "Mã dùng lại",
        "Báo cáo thuộc pháp nhân cũ từng dùng cùng mã, không phải doanh nghiệp hiện tại.",
    ),
    "USER_UPLOAD": (
        "Người dùng tải lên",
        "Tài liệu do người dùng tải lên; nguồn và quyền sử dụng do người tải chịu trách nhiệm.",
    ),
    "LOW_CONFIDENCE": (
        "Độ tin cậy thấp",
        "Nhóm ngành dưới 5 mã: chỉ tiêu FA chấm theo ngưỡng tuyệt đối kết hợp lịch sử 12–20 quý của chính công ty, không so được phân vị trong ngành.",
    ),
    "GENERIC_SECTOR_SET": (
        "Bộ chỉ tiêu chung",
        "Ngành chưa có bộ chỉ tiêu riêng (bất động sản, dầu khí, khác): dùng bộ chung theo đề bài.",
    ),
    "VOLATILE_MARGIN": (
        "Biên lợi nhuận biến động",
        "Ít nhất 2/3 thước đo (CV, độ lệch chuẩn, MAD) của biên lợi nhuận 12–20 quý trước vượt ngưỡng. Không có nghĩa doanh nghiệp có tính chu kỳ: có thể do ghi nhận theo dự án, lãi bất thường, thay đổi hợp nhất.",
    ),
    "MARGIN_PEAK_CAP": (
        "Chặn đỉnh biên",
        'Biên hiện tại ≥ phân vị 80 của lịch sử biến động: điểm các chỉ tiêu dễ "đẹp giả" bị chặn ở 50. Quy tắc chưa kiểm chứng bằng backtest; điểm trước khi chặn luôn hiển thị bên cạnh.',
    ),
    "MARGIN_CHECK_UNAVAILABLE": (
        "Không kiểm tra được biên",
        "Thiếu biên lợi nhuận hoặc lịch sử dưới 12 quý: không xét biến động, không chặn.",
    ),
    "CYCLICAL_SECTOR": (
        "Ngành chu kỳ",
        "Nhãn thông tin theo danh sách ngành chu kỳ đã duyệt; không làm đổi điểm.",
    ),
    "NO_NEWS": (
        "Không có tin",
        "Nguồn tin đã kiểm tra thành công và không có tin trong cửa sổ 30 ngày: NEWS = 50 (trung lập). Khác với lỗi nguồn tin.",
    ),
    "NO_RELEVANT_NEWS": (
        "Không có tin đủ điều kiện",
        "Có tin nhưng không tin nào đủ độ tin cậy để tính: NEWS = 50 (trung lập).",
    ),
    "TA_GAP_RULE_UNCHECKED": (
        "Chưa kiểm tra phiên thiếu",
        "Không có lịch giao dịch để đếm phiên thiếu trong cửa sổ chỉ báo.",
    ),
    "TA_GAP_IN_WINDOW": (
        "Thiếu phiên trong cửa sổ",
        "Có phiên giao dịch của thị trường mà mã không có dữ liệu trong cửa sổ chỉ báo (chỉ báo vẫn tính khi thiếu ≤ 10% cửa sổ).",
    ),
    "LIQUIDITY_UNKNOWN": (
        "Không rõ thanh khoản",
        "Không tính được giá trị giao dịch bình quân 20 phiên.",
    ),
    "LOW_LIQUIDITY": (
        "Thanh khoản thấp",
        "Giá trị giao dịch bình quân 20 phiên dưới ngưỡng cấu hình (chỉ gắn cờ, không chấm điểm).",
    ),
    "SECTOR_UNMAPPED": (
        "Chưa gán ngành",
        "Mã chưa có trong cấu hình ngành: dùng bộ chỉ tiêu chung.",
    ),
}


def flag_text(flag: str) -> tuple[str, str]:
    """(label, meaning); a flag with a detail ("CODE:detail") uses its code."""
    code = flag.split(":", 1)[0]
    return FLAGS.get(code, (code, "Cờ chưa có chú giải"))


# Mirror of SECTORS in frontend/src/lib/labels.ts (same parity test).
SECTORS: dict[str, str] = {
    "banking": "Ngân hàng",
    "securities": "Chứng khoán",
    "technology": "Công nghệ",
    "retail": "Bán lẻ",
    "steel": "Thép",
    "consumer_staples": "Tiêu dùng thiết yếu",
    "real_estate": "Bất động sản",
    "oil_gas": "Dầu khí",
    "general": "Khác (bộ chung)",
}


def sector_label(sector: str | None) -> str:
    return SECTORS.get(sector or "", sector or "—")


# Mirror of METRICS and EVENTS in frontend/src/lib/labels.ts (same parity test).
METRICS: dict[str, str] = {
    "roe": "ROE",
    "roa": "ROA",
    "nim": "Biên lãi ròng (NIM)",
    "npl": "Tỷ lệ nợ xấu",
    "npl_coverage": "Bao phủ nợ xấu",
    "casa": "Tỷ lệ CASA",
    "cir": "Chi phí/thu nhập (CIR)",
    "loan_growth": "Tăng trưởng tín dụng",
    "pb": "P/B",
    "pe": "P/E",
    "pe_relative_history": "P/E so với lịch sử 3–5 năm",
    "brokerage_revenue_yoy": "Tăng trưởng doanh thu môi giới",
    "margin_equity": "Dư nợ margin/vốn chủ",
    "fvtpl_profit_yoy": "Tăng trưởng lãi FVTPL",
    "revenue_yoy": "Tăng trưởng doanh thu",
    "profit_yoy": "Tăng trưởng lợi nhuận",
    "eps_yoy": "Tăng trưởng EPS",
    "gross_margin": "Biên lợi nhuận gộp",
    "net_margin": "Biên lợi nhuận ròng",
    "inventory_turnover": "Vòng quay hàng tồn kho",
    "inventory_days": "Số ngày tồn kho",
    "cash_cycle": "Chu kỳ tiền mặt",
    "net_debt_ebitda": "Nợ ròng/EBITDA",
    "ev_ebitda": "EV/EBITDA",
    "price_ma200": "Giá so với MA200",
    "ma20_ma50": "MA20 so với MA50",
    "macd_histogram_pct": "Histogram MACD / giá",
    "rsi14": "RSI 14 phiên",
    "volume20_volume60": "Khối lượng 20 phiên / 60 phiên",
    "atr_close": "ATR14 / giá",
}
EVENTS: dict[str, str] = {
    "earnings": "Kết quả kinh doanh",
    "dividend": "Cổ tức",
    "legal": "Pháp lý",
    "senior_personnel": "Nhân sự cấp cao",
    "leadership": "Nhân sự",
    "related_party": "Giao dịch bên liên quan",
    "merger": "M&A, góp/thoái vốn",
    "insider": "Giao dịch nội bộ",
    "capital": "Vốn, trái phiếu",
    "operations": "Dự án, hợp đồng",
    "governance": "Quản trị",
    "other": "Khác",
}


def metric_label(metric: str) -> str:
    return METRICS.get(metric, metric)
