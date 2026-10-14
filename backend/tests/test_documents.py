"""Kho tài liệu PDF + bóc tách BCTC (ý kiến kiểm toán, KQKD, đối chiếu). Chạy offline: dữ liệu OCR giả lập."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import document_client as dc
from app.services.document_service import DocumentService
from app.services import financial_report_miner as fm
from app.services.financial_report_miner import Box

# ---------------------------------------------------------------- Danh mục CafeF


@pytest.mark.parametrize(
    "raw, group, expected",
    [
        ({"Name": "Báo cáo tài chính hợp nhất năm 2025 (đã kiểm toán)", "Time": "CN/2025", "Year": 2025,
          "Link": "https://x/a.pdf"}, 1, ("FINANCIAL_STATEMENT", "2025", 0, True, "AUDITED")),
        ({"Name": "Báo cáo tài chính công ty mẹ quý 2 năm 2026 (đã soát xét)", "Time": "Q2/2026", "Year": 2026,
          "Link": "https://x/b.pdf?v=1"}, 1, ("FINANCIAL_STATEMENT", "Q2/2026", 2, False, "REVIEWED")),
        ({"Name": "Báo cáo tài chính quý 3 năm 2025", "Time": "Q3/2025", "Year": 2025, "Link": "https://x/c.pdf"},
         1, ("FINANCIAL_STATEMENT", "Q3/2025", 3, None, None)),
        ({"Name": "Báo cáo thường niên năm 2025", "Time": "CN/2025", "Year": 2025, "Link": "https://x/d.pdf"},
         3, ("ANNUAL_REPORT", "2025", 0, None, None)),
        ({"Name": "Nghị quyết đại hội cổ đông thường niên", "Time": "24-04-2026", "Year": 0, "Link": "https://x/e.pdf"},
         4, ("RESOLUTION_AGM", None, None, None, None)),
        ({"Name": "Báo cáo tình hình quản trị công ty", "Time": "30-07-2025", "Year": 0, "Link": "https://x/f.pdf"},
         5, ("GOVERNANCE_REPORT", None, None, None, None)),
    ],
)
def test_parse_catalog_item(raw, group, expected):
    item = dc.parse_item(raw, group)
    assert (item.category, item.period, item.quarter, item.consolidated, item.assurance) == expected


def test_resolution_date_and_non_pdf_skipped():
    item = dc.parse_item({"Name": "Nghị quyết Hội đồng Quản trị", "Time": "31-07-2026", "Link": "https://x/n.pdf"}, 4)
    assert item.published_on.isoformat() == "2026-07-31" and item.year == 2026
    assert dc.parse_item({"Name": "Ảnh", "Time": "Q1/2026", "Link": "https://x/a.jpg"}, 1) is None


def test_cdn_host_fallbacks():
    variants = dc._host_variants("https://cafefnew.mediacdn.vn/Images/Uploaded/DuLieuDownload/BCTC/x.pdf")
    assert variants[0].startswith("https://cafefnew.") and any(v.startswith("https://cafef1.") for v in variants)
    assert dc._host_variants("https://example.com/x.pdf") == ["https://example.com/x.pdf"]


def test_select_targets_includes_and_prefers_reviewed_quarter_report():
    unreviewed = SimpleNamespace(
        category=dc.Category.FINANCIAL_STATEMENT, year=2025, quarter=2, consolidated=True, assurance=None,
    )
    reviewed = SimpleNamespace(
        category=dc.Category.FINANCIAL_STATEMENT, year=2025, quarter=2, consolidated=True, assurance="REVIEWED",
    )
    service = DocumentService.__new__(DocumentService)
    service.repo = SimpleNamespace(list_documents=lambda stock_id: [unreviewed, reviewed])

    assert service.select_targets(1) == [reviewed]


# ---------------------------------------------------------------- Tìm trang


class FakeReader:
    def __init__(self, titles: list[str]):
        self.titles = titles
        self.page_count = len(titles)

    def title(self, pno: int) -> str:
        return self.titles[pno]


def test_locate_pages_skips_toc_and_audit_body_mentions():
    reader = FakeReader([
        "CÔNG TY CỔ PHẦN X CÔNG BỐ THÔNG TIN ĐỊNH KỲ",
        # Mục lục - OCR đọc "MỤC LỤC" thành "MỴC LỴC"
        "CÔNG TY X MỴC LỴC TRANG Báo cáo kiểm toán độc lập 4 - 5 Bảng cân đối kế toán 6 - 9 "
        "Báo cáo kết quả hoạt động kinh doanh 10 Báo cáo lưu chuyển tiền tệ 11 - 12",
        # Báo cáo của Ban Giám đốc nhắc tới "kết quả hoạt động kinh doanh" trong thân bài
        "CÔNG TY X BÁO CÁO CỦA BAN TỔNG GIÁM ĐỐC Ban Tổng Giám đốc chịu trách nhiệm lập báo cáo tài chính phản ánh "
        "trung thực tình hình tài chính và kết quả hoạt động kinh doanh",
        # Báo cáo kiểm toán: tiêu đề nằm dưới letterhead dài
        "Ernst & Young Vietnam Limited 2 Hai Trieu Street Tel +84 28 3624 5252 Số tham chiếu 123 "
        "BÁO CÁO KIỂM TOÁN ĐỘC LẬP Kính gửi các cổ đông Chúng tôi đã kiểm toán bảng cân đối kế toán, báo cáo kết quả",
        # Trang 2 của báo cáo kiểm toán: OCR mất chữ "Ý", câu ý kiến có "tình hình tài chính"
        "kiến của Kiểm toán viên Theo ý kiến của chúng tôi, báo cáo tài chính đã phản ánh trung thực và hợp lý "
        "tình hình tài chính và kết quả hoạt động kinh doanh",
        "CÔNG TY X Mẫu số B 01 - DN BẢNG CÂN ĐỐI KẾ TOÁN",
        "CÔNG TY X Mẫu số B 02 - DN BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH",
    ])
    pages = fm.locate_pages(reader)
    assert pages == {"audit": [3, 4], "income": [6]}


@pytest.mark.parametrize(
    "income_title",
    [
        "NGÂN HÀNG X BÁO CÁO KẾT QUẢ HOẠT ĐỘNG HỢP NHẤT Mẫu Bo3iTCTD-HN",  # OCR: "B03/" -> "Bo3i"
        # OCR lần khác: chèn gạch giữa "hoạt - động", "B03/" -> "bojitctd"
        "NGÂN HÀNG X 198 Trần Quang Khải BÁO CÁO KẾT QUẢ HOẠT - ĐỘNG HỢP NHẤT Mẫu BOJITCTD-HN",
    ],
)
def test_locate_pages_bank_uses_b03_tctd(income_title):
    reader = FakeReader([
        "NGÂN HÀNG X BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT Mẫu B02/TCTD-HN",  # bảng cân đối của ngân hàng
        income_title,
    ])
    assert fm.locate_pages(reader)["income"] == [1]


# ---------------------------------------------------------------- Ý kiến kiểm toán


@pytest.mark.parametrize(
    "text, opinion",
    [
        ("Theo ý kiến của chúng tôi, báo cáo tài chính đã phản ánh trung thực và hợp lý...", "UNMODIFIED"),
        ("Cơ sở của ý kiến kiểm toán ngoại trừ: công ty chưa trích lập dự phòng...", "QUALIFIED"),
        ("Do tầm quan trọng của vấn đề, chúng tôi từ chối đưa ra ý kiến về báo cáo tài chính", "DISCLAIMER"),
        ("Theo ý kiến của chúng tôi, do ảnh hưởng của vấn đề trên, ý kiến kiểm toán trái ngược...", "ADVERSE"),
    ],
)
def test_audit_opinion_classification(text, opinion):
    assert fm.analyze_audit([text + " KPMG Limited"], "AUDITED")["opinion"] == opinion


def test_audit_auditor_excerpt_and_emphasis():
    page = (
        "Hai Trieu Street Tel 028 pwc.com/vn Ý kiến của Kiểm toán viên Theo ý kiến của chúng tôi, báo cáo tài chính "
        "hợp nhất đã phản ánh trung thực và hợp lý, trên các khía cạnh trọng yếu. Vấn đề cần nhấn mạnh J6-cI TY "
        "Chúng tôi lưu ý người đọc đến Thuyết minh 1 về cơ sở hợp nhất. Ý kiến kiểm toán của chúng tôi không bị "
        "ảnh hưởng bởi vấn đề này. Công ty TNHH PricewaterhouseCoopers Việt Nam"
    )
    audit = fm.analyze_audit([page], "AUDITED")
    assert audit["auditor"] == "PwC Việt Nam"
    assert audit["excerpt"].startswith("Theo ý kiến của chúng tôi")
    assert audit["emphasis_of_matter"] == "Chúng tôi lưu ý người đọc đến Thuyết minh 1 về cơ sở hợp nhất."
    assert fm.analyze_audit([], None)["opinion"] == "NOT_AUDITED"


# ---------------------------------------------------------------- Bảng KQKD


def _row(y: float, label: str, code: str | None, values: list[str], stt: str | None = None, xs=(1300, 1550)) -> list[Box]:
    boxes = [Box(280, y, 700, y + 18, label)]
    if stt:
        boxes.append(Box(240, y, 260, y + 18, stt))  # cột số thứ tự đầu dòng
    if code:
        boxes.append(Box(950, y, 975, y + 18, code))
        boxes.append(Box(1020, y, 1045, y + 18, "26"))  # cột thuyết minh, ngay sau cột mã số
    for x1, v in zip(xs, values):
        boxes.append(Box(x1 - 190, y, x1, y + 18, v))
    return boxes


def test_parse_income_statement_label_based_with_quirks():
    boxes = [
        *_row(100, "Doanh thu bán hàng và cung cấp dịch vụ", "01", ["1.000.000.000", "800.000.000"], stt="1"),
        *_row(130, "Các khoản giảm trừ doanh thu", "02", ["10.000.000", "5.000.000"], stt="2"),
        # Tên dòng xuống hàng; số ở dòng thứ hai
        *_row(160, "Doanh thu thuần về bán hàng", "10", [], stt="3"),
        *_row(180, "và cung cấp dịch vụ (10 = 01 - 02)", None, ["990.000.000", "795.000.000"]),
        # OCR gộp hai cột số thành một ô
        Box(280, 210, 600, 228, "Giá vốn hàng bán"), Box(950, 210, 975, 228, "11"),
        Box(1110, 210, 1550, 228, "600.000.000400.000.000"),
        *_row(240, "Lợi nhuận gộp", "20", ["390.000.000", "395.000.000"], stt="5"),
        # Mẫu đánh mã khác chuẩn (doanh thu tài chính = 22 thay vì 21): nhận theo TÊN, không theo mã
        *_row(270, "Doanh thu hoạt động tài chính", "22", ["50.000.000", "40.000.000"], stt="6"),
        *_row(300, "Lợi nhuận thuần từ hoạt động kinh doanh", "30", ["440.000.000", "435.000.000"], stt="7"),
        *_row(330, "Lợi nhuận khác", "40", ["(40.000.000)", "5.000.000"], stt="8"),
        *_row(360, "Tổng lợi nhuận kế toán trước thuế", "50", ["400.000.000", "440.000.000"], stt="9"),
        *_row(390, "Chi phí thuế TNDN hiện hành", "51", ["80.000.000", "88.000.000"], stt="10"),
        *_row(420, "Lợi nhuận sau thuế thu nhập doanh nghiệp", "60", ["320.000.000", "352.000.000"], stt="11"),
        *_row(450, "Lãi cơ bản trên cổ phiếu", "70", ["1.234", "1.100"], stt="12"),
    ]
    result = fm.parse_income_statement(boxes, "Đơn vị: VND")
    lines = {l["key"]: l for l in result["lines"]}
    assert lines["net_sales"]["current"] == 990_000_000 and lines["net_sales"]["previous"] == 795_000_000
    assert lines["cost_of_sales"]["current"] == 600_000_000 and lines["cost_of_sales"]["previous"] == 400_000_000
    assert lines["financial_income"]["printed_code"] == "22" and lines["financial_income"]["code"] == "21"
    assert lines["net_other_income_expenses"]["current"] == -40_000_000
    assert lines["eps_basic_vnd"]["current"] == 1234
    assert result["missing_key_lines"] == []
    assert all(c["ok"] for c in result["checks"]), result["checks"]


def test_unit_million_and_bank_sign_convention():
    boxes = [
        *_row(100, "Thu nhập lãi và các khoản thu nhập tương tự", None, ["105.216", "93.654"]),
        *_row(130, "Chi phí lãi và các chi phí tương tự", None, ["(46.445)", "(38.249)"]),
        *_row(160, "Thu nhập lãi thuần", None, ["58.771", "55.405"]),
        *_row(190, "Tổng thu nhập hoạt động", None, ["72.454", "68.578"]),
        *_row(220, "Lợi nhuận thuần từ HĐKD trước chi phí dự phòng rủi ro tín dụng", None, ["47.211", "45.551"]),
        *_row(250, "Chi phí dự phòng rủi ro tín dụng", None, ["(3.192)", "(3.314)"]),
        *_row(280, "Tổng lợi nhuận trước thuế", None, ["44.019", "42.237"]),
    ]
    result = fm.parse_income_statement(boxes, "Đơn vị: triệu đồng", template="NH")
    lines = {l["key"]: l for l in result["lines"]}
    assert result["unit_multiplier"] == 1_000_000
    assert lines["net_interest_income"]["current"] == 58_771_000_000
    # Ngân hàng ghi chi phí trong ngoặc (số âm): đẳng thức vẫn đúng theo quy ước trị tuyệt đối
    assert all(c["ok"] for c in result["checks"]), result["checks"]


def test_identity_flags_ocr_error():
    # OCR đọc LN gộp 390 tỷ thành 300 tỷ -> đẳng thức LN gộp = DT thuần − giá vốn báo sai
    bad = fm.check_identities("DN", {"net_sales": 990_000_000_000, "cost_of_sales": 600_000_000_000,
                                     "gross_profit": 300_000_000_000})
    assert [c["ok"] for c in bad] == [False]


def test_reconciliation_against_vci():
    lines = [
        {"key": "net_sales", "label": "Doanh thu thuần", "current": 70_112_825_100_710},
        {"key": "cost_of_sales", "label": "Giá vốn", "current": 44_224_295_588_297},
        {"key": "gross_profit", "label": "LN gộp", "current": 25_000_000_000_000},
    ]
    ref = {"net_sales": 70_112_825_100_710.0, "cost_of_sales": -44_224_295_588_297.0, "gross_profit": 25_888_529_512_413.0}
    rows = {r["key"]: r for r in fm.compare_with_reference(lines, ref, "DN")}
    assert rows["net_sales"]["match"] and rows["cost_of_sales"]["match"]  # VCI ghi chi phí số âm: so trị tuyệt đối
    assert not rows["gross_profit"]["match"] and rows["gross_profit"]["diff_pct"] == pytest.approx(3.431, abs=0.001)


def test_split_merged_numbers():
    parts = fm.split_merged_numbers([Box(1000, 0, 2000, 10, "55.158.902.298.90135.910.519.111.209108.059.749.601.554")])
    assert [p.text for p in parts] == ["55.158.902.298.901", "35.910.519.111.209", "108.059.749.601.554"]
    assert parts[0].x1 < parts[1].x1 < parts[2].x1


FPT_ANNUAL = Path(__file__).resolve().parents[1] / "data" / "documents" / "FPT" / "2025.pdf"


@pytest.mark.skipif(not FPT_ANNUAL.exists() or not __import__("os").environ.get("RUN_OCR_TESTS"),
                    reason="BCTC FPT 2025 scan: OCR ~3 phút, đặt RUN_OCR_TESTS=1 để chạy")
def test_fpt_2025_audited_statement_real_pdf():
    data = fm.mine_financial_statement(FPT_ANNUAL, "AUDITED", company_type="CT")
    lines = {l["key"]: l["current"] for l in data["income_statement"]["lines"]}
    # Đối chiếu tay với trang 12 BCTC hợp nhất 2025 (PwC): DT thuần 70.112.825.100.710, LNST mẹ 9.376.127.629.501
    assert lines["net_sales"] == 70_112_825_100_710
    assert lines["attributable_to_parent_company"] == 9_376_127_629_501
    assert data["audit"]["opinion"] == "UNMODIFIED" and data["audit"]["auditor"] == "PwC Việt Nam"
    assert all(c["ok"] for c in data["income_statement"]["checks"])
