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


# ---------------------------------------------------------------- Các lỗi trong logs/db_integrity_check_20261015


def test_unknown_unit_keeps_raw_and_does_not_publish_vnd():
    boxes = [
        *_row(100, "Doanh thu thuần", "10", ["99.000.000", "90.000.000"]),
        *_row(130, "Tổng lợi nhuận kế toán trước thuế", "50", ["14.268.888", "13.000.000"]),
        *_row(160, "Lợi nhuận sau thuế", "60", ["11.000.000", "10.000.000"]),
    ]
    result = fm.parse_income_statement(boxes, "Đơn vị: tricu VND", min_lines=1)  # OCR hỏng chữ "triệu"
    pbt = {l["key"]: l for l in result["lines"]}["net_accounting_profit_loss_before_tax"]
    assert result["unit_confirmed"] is False
    assert pbt["current"] is None and pbt["raw_current"] == 14_268_888 and pbt["unit_confirmed"] is False
    assert "net_accounting_profit_loss_before_tax" in result["missing_key_lines"]


def test_wrapped_label_tail_stays_with_previous_row():
    boxes = [
        *_row(100, "Chi phí thuế TNDN", None, ["10.000.000", "9.000.000"]),
        Box(280, 120, 700, 138, "hiện hành"),
        *_row(150, "Chi phí thuế TNDN", None, ["1.000.000", "1.000.000"]),
        Box(280, 170, 700, 188, "hoãn lại"),
        *_row(200, "Lợi nhuận sau thuế", None, ["80.000.000", "81.000.000"]),
    ]
    lines = {l["key"]: l["raw_current"] for l in fm.parse_income_statement(boxes, "Đơn vị: đồng", "NH", 1)["lines"]}
    assert lines == {"business_income_tax_current": 10_000_000, "business_income_tax_deferred": 1_000_000,
                     "net_profit_loss_after_tax": 80_000_000}


def test_merge_pages_inherits_unit_and_fills_null_values():
    income = {"template": "DN", "unit_multiplier": 1_000_000, "unit_confirmed": True, "period_basis": "UNKNOWN",
              "lines": [{"key": "net_sales", "current": 100_000_000_000, "raw_current": 100_000},
                        {"key": "gross_profit", "current": None, "raw_current": None}]}
    extra = {"template": "DN", "unit_multiplier": 1, "unit_confirmed": False, "period_basis": "UNKNOWN",
             "lines": [{"key": "net_profit_loss_after_tax", "current": None, "raw_current": 10_000},
                       {"key": "gross_profit", "current": None, "raw_current": 30_000}]}
    fm.merge_income_statements(income, extra)
    values = {l["key"]: l["current"] for l in income["lines"]}
    assert values["net_profit_loss_after_tax"] == 10_000_000_000 and values["gross_profit"] == 30_000_000_000

    other = {"template": "DN", "unit_multiplier": 1_000, "unit_confirmed": True, "period_basis": "UNKNOWN",
             "lines": [{"key": "sales", "current": 5_000, "raw_current": 5}]}
    fm.merge_income_statements(income, other)  # hai trang khai báo hai đơn vị khác nhau -> không ghép
    assert "sales" not in {l["key"] for l in income["lines"]} and income["merge_warnings"]


def test_reconciliation_eps_and_profit_sign_are_strict():
    eps = fm.compare_with_reference([{"key": "eps_basic_vnd", "label": "EPS", "current": 1584}], {"eps_basic_vnd": 3584.0}, "DN")
    loss = fm.compare_with_reference([{"key": "net_profit_loss_after_tax", "label": "LNST", "current": -10**12}],
                                     {"net_profit_loss_after_tax": 1e12}, "DN")
    assert not eps[0]["match"] and not loss[0]["match"]


def test_small_numbers_and_identity_tolerance_follow_unit():
    assert [fm.parse_number(s) for s in ("0", "75", "999", "(5)")] == [0, 75, 999, -5]
    values = {"net_sales": 1_000_000_000, "cost_of_sales": 600_000_000, "gross_profit": 398_500_000}
    assert [c["ok"] for c in fm.check_identities("DN", values)] == [False]  # lệch 1,5 triệu đồng trong bảng VND
    assert [c["ok"] for c in fm.check_identities("DN", {k: v // 1_000_000 * 1_000_000 for k, v in values.items()},
                                                 unit=1_000_000)] == [True]  # làm tròn 1-2 đơn vị triệu


def test_audit_heading_alone_is_not_unmodified():
    assert fm.analyze_audit(["Ý kiến của kiểm toán viên"], "AUDITED")["opinion"] == "UNKNOWN"


@pytest.mark.parametrize("text, cols, basis", [
    ("Quý 2 năm 2025 Lũy kế từ đầu năm", 4, "QUARTER"),
    ("Cho kỳ kế toán sáu tháng kết thúc ngày 30/6/2025", 2, "CUMULATIVE"),
    ("Quý II năm 2025", 2, "QUARTER"),
    ("Năm 2025 Năm 2024", 2, "UNKNOWN"),
])
def test_period_basis(text, cols, basis):
    assert fm.detect_period_basis(text, cols) == basis


def test_reference_requires_known_period_for_reviewed_q2():
    service = DocumentService.__new__(DocumentService)
    q2 = SimpleNamespace(consolidated=True, year=2025, quarter=2, assurance="REVIEWED")
    q3 = SimpleNamespace(consolidated=True, year=2025, quarter=3, assurance=None)
    assert service._reference(1, q2, period_basis="UNKNOWN")[0] is None
    assert service._reference(1, q3, period_basis="CUMULATIVE")[0] is None


def _extraction(lines: list[dict], *, unit_confirmed: bool = True, version: str = fm.MINER_VERSION) -> dict:
    return {
        "miner_version": version, "page_count": 10, "ocr_pages": [], "warnings": [],
        "audit": {"opinion": "UNMODIFIED", "opinion_label": "x", "auditor": None, "excerpt": None,
                  "emphasis_of_matter": None, "pages": []},
        "income_statement": {
            "template": "DN", "template_name": "B02-DN", "unit_multiplier": 1, "unit_confirmed": unit_confirmed,
            "columns": 2, "page": 5, "standard_codes": True, "missing_key_lines": [], "checks": [],
            "lines": [{"code": None, "label": l["key"], "source_label": l["key"], "printed_code": None, "previous": None, **l}
                      for l in lines],
        },
    }


def test_empty_or_unverified_result_never_replaces_good_one():
    from app.services.document_quality import prefer_candidate, version_tuple

    good = _extraction([{"key": "net_profit_loss_after_tax", "current": 10}])
    empty = {**good, "income_statement": None}
    assert not prefer_candidate(good, empty)
    assert not prefer_candidate(good, _extraction([{"key": "net_profit_loss_after_tax", "current": 10}], unit_confirmed=False))
    assert not prefer_candidate(_extraction([{"key": "net_profit_loss_after_tax", "current": 10}], version="9.0"), good)
    assert version_tuple("1.10") > version_tuple("1.9") and version_tuple(None) == ()


def test_is_current_accepts_newer_miner_but_not_incomplete():
    newer = SimpleNamespace(category=dc.Category.FINANCIAL_STATEMENT,
                            extracted_data=_extraction([{"key": "net_sales", "current": 1}], version="99.0"))
    assert not DocumentService._is_current(newer)  # còn thiếu chỉ tiêu chính -> cần xử lý lại
    annual = SimpleNamespace(category=dc.Category.ANNUAL_REPORT, extracted_data={"miner_version": "99.0"})
    assert DocumentService._is_current(annual)


def _db_with(statements: dict[tuple[int, int], dict]):
    """DB giả: financial_ratios theo (năm, quý) -> income_statement của VCI."""
    class Result:
        def __init__(self, row):
            self.row = row

        def first(self):
            return self.row

    class DB:
        def scalars(self, stmt):
            params = stmt.compile().params
            year = next(v for k, v in params.items() if k.startswith("year"))
            quarter = next(v for k, v in params.items() if k.startswith("quarter"))
            data = statements.get((year, quarter))
            return Result(SimpleNamespace(raw_data={"statements": {"income_statement": data}}) if data else None)
    return DB()


def test_untrusted_ocr_figures_come_from_structured_sources(monkeypatch):
    from app.services import statement_sources as ss
    from app.services.document_quality import for_response
    from app.schemas.document import FinancialExtraction

    data = _extraction([{"key": "net_profit_loss_after_tax", "current": 10}])  # không có phép kiểm tra -> chưa đạt
    vci = {(2025, 0): {"net_sales": 1_000e9, "cost_of_sales": -600e9, "gross_profit": 400e9,
                       "net_profit_loss_after_tax": 90e9, "attributable_to_parent_company": 90e9},
           (2024, 0): {"net_sales": 900e9, "net_profit_loss_after_tax": 70e9}}
    kbs = [{"year": 2025, "quarter": 0, "scope": "HN", "values": {"net_sales": 1_000e9,
            "cost_of_sales": 600e9, "gross_profit": 400e9, "net_profit_loss_after_tax": 90e9}}]
    monkeypatch.setattr(ss, "kbs_periods", lambda ticker, template, term: kbs)
    stock = SimpleNamespace(id=1, ticker="X", company_type="CT")
    doc = SimpleNamespace(year=2025, quarter=0, consolidated=True)

    shown = for_response(data, lambda basis, template: ss.figures_for(_db_with(vci), stock, doc, basis, template))
    lines = {l["key"]: l for l in shown["income_statement"]["lines"]}
    # KBS là nguồn chính (khớp PDF ở các kỳ hai nguồn lệch); KBS không có năm trước -> cột cùng kỳ lấy từ VCI
    assert shown["figures_source"] == "KBS" and shown["reference_source"] == "VCI"
    assert lines["net_profit_loss_after_tax"]["current"] == 90e9 and lines["net_profit_loss_after_tax"]["previous"] == 70e9
    assert shown["figures_note"].startswith("Nguồn số liệu: KBS (KB Securities), năm 2025 (hợp nhất, cột cùng kỳ từ VCI")
    assert "khớp 4/4" in shown["figures_note"]
    assert all(c["ok"] for c in shown["income_statement"]["checks"])
    assert data["income_statement"]["lines"][0]["current"] == 10  # không sửa dữ liệu gốc
    FinancialExtraction.model_validate(shown)

    # BCTC công ty mẹ: VCI là số hợp nhất -> không dùng; KBS cũng là hợp nhất -> ẩn số
    parent = SimpleNamespace(year=2025, quarter=0, consolidated=False)
    hidden = for_response(data, lambda basis, template: ss.figures_for(_db_with(vci), stock, parent, basis, template))
    assert hidden["figures_source"] == "UNVERIFIED" and hidden["income_statement"]["lines"] == []


def test_unbalanced_primary_source_falls_back_to_balanced_one(monkeypatch):
    from app.services import statement_sources as ss

    # MCH 2025: KBS ghi dòng LNST trùng số cổ đông mẹ -> LNST ≠ mẹ + không kiểm soát; VCI cân -> dùng VCI
    vci = {(2025, 0): {"net_profit_loss_after_tax": 6_861e9, "attributable_to_parent_company": 6_764e9,
                       "minority_interests": 97e9}}
    kbs = [{"year": 2025, "quarter": 0, "scope": "HN", "values": {
        "net_profit_loss_after_tax": 6_764e9, "attributable_to_parent_company": 6_764e9, "minority_interests": 97e9}}]
    monkeypatch.setattr(ss, "kbs_periods", lambda ticker, template, term: kbs)
    result = ss.figures_for(_db_with(vci), SimpleNamespace(id=1, ticker="MCH", company_type="CT"),
                            SimpleNamespace(year=2025, quarter=0, consolidated=True), "UNKNOWN", "DN")
    assert result["source"] == "VCI" and all(c["ok"] for c in result["income_statement"]["checks"])


def test_signed_identity_for_loss_quarter_with_tax_credit():
    # STB quý 4/2025 (số VCI): lỗ trước thuế 3.360 tỷ, thuế TNDN được giảm 607,7 tỷ -> LNST = LNTT + thuế
    values = {"net_accounting_profit_loss_before_tax": -3_360.14e9, "business_income_tax_expenses": 607.68e9,
              "net_profit_loss_after_tax": -2_752.46e9}
    assert all(c["ok"] for c in fm.check_identities("NH", values, signed=True))


def test_vci_minority_sign_follows_statement_presentation():
    from app.services import statement_sources as ss

    db = _db_with({(2025, 0): {"net_profit_loss_after_tax": 100.0, "attributable_to_parent_company": 90.0,
                               "minority_interest": -10.0}})
    values = ss.vci_statement(db, 1, 2025, 0)
    assert values["minority_interest"] == 10.0
    assert all(c["ok"] for c in fm.check_identities("NH", values))


def test_parse_kbs_stops_at_duplicated_period_and_scales_units():
    from app.services.statement_sources import parse_kbs

    head = [(2026, "Q2"), (2026, "Q1"), (2025, "Q4"), (2025, "Q4")]
    response = {
        "Head": [{"ID": i % 2 + 1, "YearPeriod": y, "TermCode": t, "United": "HN", "AuditedStatus": "CKT"}
                 for i, (y, t) in enumerate(head)],
        "Content": {"Kết quả kinh doanh": [
            {"Name": "XI. Tổng lợi nhuận trước thuế (IX-X)", "Value1": 3_000, "Value2": 2_000, "Value3": 9, "Value4": 9},
            {"Name": "VIII. Chi phí hoạt động", "Value1": 500, "Value2": 400, "Value3": 9, "Value4": 9},
            {"Name": "XIII. Lợi nhuận sau thuế (XI-XII)", "Value1": 2_400, "Value2": 1_600, "Value3": 9, "Value4": 9},
            {"Name": "Lãi cơ bản trên cổ phiếu (BCTC) (VNÐ)", "Value1": 844, "Value2": 763, "Value3": 9, "Value4": 9},
        ]},
    }
    periods = parse_kbs(response, "NH")
    # cột 3 có ID quay lại 1 (khối mới, số không khớp nhãn "2025 Q4") -> chỉ nhận khối đầu
    assert [(p["year"], p["quarter"]) for p in periods] == [(2026, 2), (2026, 1)]
    assert periods[0]["values"] == {"net_accounting_profit_loss_before_tax": 3_000_000, "general_and_admin_expenses": 500_000,
                                    "net_profit_loss_after_tax": 2_400_000, "eps_basic_vnd": 844}


def test_trusted_ocr_figures_stay_pdf():
    from app.services.document_quality import for_response

    data = _extraction([{"key": "net_sales", "current": 1_000}, {"key": "cost_of_sales", "current": 600},
                        {"key": "gross_profit", "current": 400}])
    data["income_statement"]["unit_multiplier"] = 1_000_000
    for l in data["income_statement"]["lines"]:
        l["current"] *= 1_000_000_000
    data["income_statement"]["checks"] = [{"formula": "x", "ok": True, "expected": 1, "actual": 1}]
    # đủ chỉ tiêu chính để qua kiểm tra cơ bản
    for key in ("net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"):
        data["income_statement"]["lines"].append({"code": None, "label": key, "source_label": key, "printed_code": None,
                                                  "previous": None, "key": key, "current": 1})
    result = for_response(data, lambda basis, template: None)  # nguồn khác chưa có; giữ PDF và báo rõ thiếu đối chiếu
    assert result["figures_source"] == "PDF"
    assert result["figures_note"].startswith("Nguồn số liệu: PDF BCTC gốc (CafeF), trang 5")


def test_documents_api_shows_broken_stored_result_with_other_source(monkeypatch):
    from app.api import documents as api

    good = _extraction([{"key": "net_profit_loss_after_tax", "current": 10}])
    broken = _extraction([{"key": "net_profit_loss_after_tax", "current": 10}])
    for field in ("unit_multiplier", "columns", "standard_codes"):  # dạng bản ghi MBB/SAB/VHM trong snapshot
        broken["income_statement"].pop(field)

    def doc(i, data):
        return SimpleNamespace(id=i, stock_id=1, category=dc.Category.FINANCIAL_STATEMENT, title=f"BCTC {i}",
                               url="https://x/a.pdf", period="2025", year=2025, quarter=0, consolidated=True,
                               assurance="AUDITED", published_on=None, status=None, error_message=None,
                               extracted_data=data, analysis_deleted_at=None)

    docs = [doc(1, good), doc(2, broken)]
    stock = SimpleNamespace(id=1, ticker="MBB", company_type="NH")
    monkeypatch.setattr(api, "StockAnalysisService", lambda db: SimpleNamespace(get_stock=lambda t: stock))
    monkeypatch.setattr(api, "InsightRepository", lambda db: SimpleNamespace(list_documents=lambda stock_id: docs))
    monkeypatch.setattr(api, "figures_for", lambda db, stock, doc, basis, template: None)
    data = api.documents("MBB", None, db=object()).data
    assert [a.document.id for a in data.analyses] == [1, 2] and data.analysis_errors == []
    broken_view = data.analyses[1]
    assert broken_view.audit.opinion == "UNMODIFIED"  # ý kiến kiểm toán vẫn giữ
    assert broken_view.figures_source == "UNVERIFIED" and broken_view.income_statement is None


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


def test_misread_labels_are_inferred_by_position_and_broken_separators_parse():
    # FPT mẹ 6 tháng 2026: mã số lệch chuẩn (DT tài chính = 22) và OCR đọc sai chữ ở nhãn
    rows = [
        ("Doanh thu bán hàng và cung cấp dịch vụ", "01", "354.589.335.568"),
        ("Doanh thu thuần về bán hàng", "10", "353.635.237.146"),
        ("Giá vốn hàng bán", "11", "73.524.905.574"),
        ("Lợi nhuận Bộp về bán hàng", "20", "280.110.331.572"),          # "gộp" -> "Bộp"
        ("Doanh thu hoạt động tài chính", "22", "3.387.470.251.952"),
        ("Chl phỉ 1al chính", "23", "203.577.426.557"),                  # "Chi phí tài chính"
        ("Trong đó: chi phí đi vay", "24", "203.558.742.695"),
        ("Chi phí bán hàng", "25", "218.166.887"),
        ("Chl phí quán lỷ doanh nghlệp", "26", "354.650.836.960"),
        ("Lợi nhuận thuần từ hoạt động kinh doanh", "30", "3.109.134.153.120"),
    ]
    boxes = [b for i, (label, code, value) in enumerate(rows) for b in _row(100 + 40 * i, label, code, [value, "1.000.000"])]
    result = fm.parse_income_statement(boxes, "Đơn vị: VND", min_lines=1)
    lines = {l["key"]: l["current"] for l in result["lines"]}
    assert lines["gross_profit"] == 280_110_331_572
    assert lines["financial_expenses"] == 203_577_426_557
    assert lines["general_and_admin_expenses"] == 354_650_836_960
    assert [fm.parse_number(s) for s in ("1016.967.578", "400.471.612.,217", "[40.364.218.131")] == [
        1_016_967_578, 400_471_612_217, None]  # unmatched '[' may be a misread leading 1; do not publish 40 instead of 140


def test_vci_expense_signs_follow_statement_convention():
    from app.services import statement_sources as ss

    # VCI ghi chi phí số âm, KBS / BCTC số dương -> chuẩn hoá để cột cùng kỳ (VCI) ghép được với kỳ này (KBS)
    db = _db_with({(2025, 0): {"net_sales": 1_000e9, "cost_of_sales": -600e9, "gross_profit": 400e9,
                               "business_income_tax_current": -20e9}})
    values = ss.vci_statement(db, 1, 2025, 0)
    assert values["cost_of_sales"] == 600e9 and values["business_income_tax_current"] == 20e9
    assert all(c["ok"] for c in fm.check_identities("DN", values))


def test_kbs_junk_diluted_eps_is_dropped():
    from app.services.statement_sources import parse_kbs

    response = {"Head": [{"ID": 1, "YearPeriod": 2026, "TermCode": "Q2", "United": "HN"}],
                "Content": {"Kết quả kinh doanh": [
                    {"Name": "19. Lãi cơ bản trên cổ phiếu (VNÐ)", "Value1": 1507},
                    {"Name": "20. Lãi suy giảm trên cổ phiếu (*)", "Value1": 2},  # FPT: KBS điền 2 đồng
                    {"Name": "18. Lợi nhuận sau thuế thu nhập doanh nghiệp", "Value1": 2_570_406_122}]}}
    values = parse_kbs(response, "DN")[0]["values"]
    assert values["eps_basic_vnd"] == 1507 and "eps_diluted_vnd" not in values


def test_implausible_eps_from_ocr_is_not_shown():
    from app.services.document_quality import for_response

    data = _extraction([{"key": "eps_basic_vnd", "current": 301_752_241_467}])  # ACB 356: số tiền lọt vào dòng EPS
    shown = for_response(data)
    assert all(l["current"] is None for l in shown["income_statement"]["lines"] if l["key"] == "eps_basic_vnd")


def test_review_conclusion_excerpt_survives_ocr_typos():
    # FPT 1632: OCR đọc "có vấn đề" thành "cá vẩn đề", không có dấu chấm sau tiêu đề "Kết luận của Kiểm toán viên"
    page = ("Theo đó, chúng tôi không đưa ra ý kiến kiểm toán. Kết luận cúa Kiểm toán viên Căn cứ trên kết quá soát xét "
            "cùa chúng tôi, chúng tôi không thấy cá vẩn đề gì khiển chúng tôi cho răng báo cào tài chinh hợp nhẩt giữa "
            "niên dộ không phản ánh trung thực và hợp lý, trên các khía cạnh trọng yếu. Công ty TNHH PwC Việt Nam")
    audit = fm.analyze_audit([page], "REVIEWED")
    assert audit["opinion"] == "UNMODIFIED"
    assert audit["excerpt"].startswith("Căn cứ trên kết quá soát xét")
