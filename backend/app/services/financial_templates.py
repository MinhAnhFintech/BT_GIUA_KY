"""Mẫu Báo cáo kết quả hoạt động kinh doanh theo chế độ kế toán Việt Nam.

- DN: doanh nghiệp (B02-DN, Thông tư 200)
- NH: tổ chức tín dụng (B03/TCTD)
- CK: công ty chứng khoán (B02-CTCK, Thông tư 210/334)
- BH: doanh nghiệp bảo hiểm - chỉ các chỉ tiêu chung (LNTT, LNST...)

Mỗi chỉ tiêu nhận diện theo TÊN dòng (không dấu, regex) vì mã số in trên báo cáo không thống nhất giữa các mẫu
(vd BCTC quý FPT đánh "Doanh thu hoạt động tài chính" là mã 22, chuẩn B02-DN là 21). Thứ tự trong danh sách là
thứ tự ưu tiên khớp: cụm cụ thể đứng trước cụm chung ("chi phí hoạt động dịch vụ" trước "chi phí hoạt động").
`key` trùng tên trường income_statement của VCI để đối chiếu; `reference=False` khi VCI không có / gán nhãn sai.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LineSpec:
    key: str
    label: str
    pattern: re.Pattern[str]
    code: str | None = None  # mã số chuẩn (chỉ mẫu DN)
    reference: bool = True  # có đối chiếu với VCI không
    per_share: bool = False  # EPS: tính bằng đồng, không nhân đơn vị báo cáo


def _l(key: str, label: str, pattern: str, code: str | None = None, **kw) -> LineSpec:
    return LineSpec(key, label, re.compile(pattern), code, **kw)


DN = [
    _l("sales_deductions", "Các khoản giảm trừ doanh thu", r"giam tru", "02"),
    _l("net_sales", "Doanh thu thuần", r"doanh thu thuan", "10"),
    _l("sales", "Doanh thu bán hàng và cung cấp dịch vụ", r"doanh thu ban hang|^\W*doanh thu\W*$", "01"),
    _l("cost_of_sales", "Giá vốn hàng bán", r"gia von", "11"),
    _l("gross_profit", "Lợi nhuận gộp", r"loi nhuan gop", "20"),
    _l("financial_income", "Doanh thu hoạt động tài chính", r"doanh thu (hoat dong )?tai chinh", "21"),
    _l("interest_expenses", "Trong đó: chi phí lãi vay", r"chi phi (lai|di) vay|trong do", "23"),
    _l("financial_expenses", "Chi phí tài chính", r"chi phi tai chinh", "22"),
    _l("gain_loss_from_joint_ventures_from_2015", "Lãi/lỗ trong công ty liên doanh, liên kết", r"lien doanh|lien ket", "24"),
    _l("selling_expenses", "Chi phí bán hàng", r"chi phi ban hang", "25"),
    _l("general_and_admin_expenses", "Chi phí quản lý doanh nghiệp", r"quan ly doanh nghiep", "26"),
    _l("operating_profit_loss", "Lợi nhuận thuần từ hoạt động kinh doanh", r"loi nhuan (thuan )?tu hoat dong kinh doanh", "30"),
    _l("other_incomes", "Thu nhập khác", r"^\W*thu nhap khac", "31"),
    _l("other_expenses", "Chi phí khác", r"^\W*chi phi khac", "32"),
    _l("net_other_income_expenses", "Lợi nhuận khác", r"^\W*loi nhuan khac", "40"),
    _l("net_accounting_profit_loss_before_tax", "Tổng lợi nhuận kế toán trước thuế", r"truoc thue", "50"),
    _l("business_income_tax_deferred", "Chi phí (thu nhập) thuế TNDN hoãn lại", r"hoan lai", "52"),
    _l("business_income_tax_current", "Chi phí thuế TNDN hiện hành", r"hien hanh", "51"),
    _l("attributable_to_parent_company", "LNST của cổ đông công ty mẹ", r"cong ty me", "61"),
    _l("minority_interests", "LNST của cổ đông không kiểm soát", r"khong kiem soat|thieu so", "62"),
    _l("eps_diluted_vnd", "Lãi suy giảm trên cổ phiếu (đồng)", r"suy giam", "71", per_share=True),
    _l("eps_basic_vnd", "Lãi cơ bản trên cổ phiếu (đồng)", r"lai co ban", "70", per_share=True),
    _l("net_profit_loss_after_tax", "Lợi nhuận sau thuế TNDN", r"loi nhuan sau thue", "60"),
]

NH = [
    _l("interest_and_similar_income", "Thu nhập lãi và các khoản thu nhập tương tự", r"thu nhap lai va"),
    _l("interest_and_similar_expenses", "Chi phí lãi và các chi phí tương tự", r"chi phi lai va"),
    _l("net_interest_income", "Thu nhập lãi thuần", r"thu nhap lai thuan"),
    _l("net_fee_and_commission_income", "Lãi thuần từ hoạt động dịch vụ", r"(lai|lo)\W*(lo\W*)?thuan tu hoat dong dich vu"),
    _l("fees_and_commission_income", "Thu nhập từ hoạt động dịch vụ", r"thu nhap tu hoat dong dich vu"),
    _l("fees_and_commission_expenses", "Chi phí hoạt động dịch vụ", r"chi phi (cho )?hoat dong dich vu"),
    _l("net_gain_loss_from_foreign_currency_and_gold_dealings", "Lãi thuần từ kinh doanh ngoại hối", r"ngoai hoi"),
    _l("net_gain_loss_from_trading_of_trading_securities", "Lãi thuần từ mua bán chứng khoán kinh doanh", r"chung khoan kinh doanh"),
    _l("net_gain_loss_from_disposal_of_investment_securities", "Lãi thuần từ mua bán chứng khoán đầu tư", r"chung khoan dau tu"),
    _l("net_other_income_expenses", "Lãi thuần từ hoạt động khác", r"(lai|lo)\W*(lo\W*)?thuan tu hoat dong khac"),
    _l("other_income", "Thu nhập từ hoạt động khác", r"thu nhap (tu )?hoat dong khac"),
    _l("other_expenses", "Chi phí hoạt động khác", r"chi phi (cho )?hoat dong khac"),
    _l("dividends_income", "Thu nhập từ góp vốn, mua cổ phần", r"gop von|mua co phan"),
    _l("total_operating_income", "Tổng thu nhập hoạt động", r"tong thu nhap (tu )?hoat dong"),
    _l("net_operating_profit_before_allowance_for_credit_loss", "LN thuần từ HĐKD trước chi phí dự phòng", r"truoc chi phi du phong"),
    _l("provision_for_credit_losses", "Chi phí dự phòng rủi ro tín dụng", r"du phong rui ro"),
    _l("general_and_admin_expenses", "Chi phí hoạt động", r"^\W*(tong )?chi phi hoat dong\b"),
    _l("net_accounting_profit_loss_before_tax", "Tổng lợi nhuận trước thuế", r"truoc thue"),
    _l("business_income_tax_current", "Chi phí thuế TNDN hiện hành", r"hien hanh"),
    _l("business_income_tax_deferred", "Chi phí thuế TNDN hoãn lại", r"hoan lai"),
    _l("business_income_tax_expenses", "Chi phí thuế TNDN", r"chi phi thue"),
    _l("minority_interest", "Lợi ích của cổ đông không kiểm soát", r"khong kiem soat|thieu so"),
    _l("attributable_to_parent_company", "LNST của cổ đông Ngân hàng mẹ", r"ngan hang me|chu so huu|co dong cua ngan hang"),
    _l("eps_basic_vnd", "Lãi cơ bản trên cổ phiếu (đồng)", r"lai co ban", per_share=True),
    _l("net_profit_loss_after_tax", "Lợi nhuận sau thuế", r"loi nhuan sau thue"),
]

CK = [
    _l("revenue_from_financial_activities", "Cộng doanh thu hoạt động tài chính", r"cong doanh thu hoat dong tai chinh"),
    _l("operating_sales", "Cộng doanh thu hoạt động", r"cong doanh thu hoat dong"),
    _l("expense_from_financial_activities", "Cộng chi phí tài chính", r"cong chi phi tai chinh"),
    _l("operating_expense", "Cộng chi phí hoạt động", r"cong chi phi hoat dong"),
    _l("general_and_administrative_expenses", "Chi phí quản lý công ty chứng khoán", r"quan ly cong ty chung khoan"),
    _l("operating_profit_loss", "Kết quả hoạt động", r"^\W*ket qua hoat dong"),
    # VCI lưu LNTT của CTCK nhầm vào khoá business_income_tax_expenses -> không đối chiếu dòng này
    _l("net_accounting_profit_loss_before_tax", "Tổng lợi nhuận kế toán trước thuế", r"truoc thue", reference=False),
    _l("business_income_tax_current", "Chi phí thuế TNDN hiện hành", r"hien hanh"),
    _l("business_income_tax_deferred", "Chi phí thuế TNDN hoãn lại", r"hoan lai", reference=False),
    _l("attributable_to_parent_company", "LNST phân bổ cho chủ sở hữu", r"chu so huu|cong ty me"),
    _l("eps_basic_vnd", "Lãi cơ bản trên cổ phiếu (đồng)", r"lai co ban", per_share=True, reference=False),
    _l("net_profit_loss_after_tax", "Lợi nhuận kế toán sau thuế", r"loi nhuan (ke toan )?sau thue"),
]

BH = [
    _l("net_insurance_revenue", "Doanh thu thuần hoạt động kinh doanh bảo hiểm", r"doanh thu thuan hoat dong kinh doanh bao hiem", reference=False),
    _l("net_accounting_profit_loss_before_tax", "Tổng lợi nhuận kế toán trước thuế", r"truoc thue"),
    _l("business_income_tax_current", "Chi phí thuế TNDN hiện hành", r"hien hanh"),
    _l("business_income_tax_deferred", "Chi phí thuế TNDN hoãn lại", r"hoan lai"),
    _l("attributable_to_parent_company", "LNST của cổ đông công ty mẹ", r"cong ty me|chu so huu"),
    _l("minority_interests", "LNST của cổ đông không kiểm soát", r"khong kiem soat|thieu so"),
    _l("eps_basic_vnd", "Lãi cơ bản trên cổ phiếu (đồng)", r"lai co ban", per_share=True),
    _l("net_profit_loss_after_tax", "Lợi nhuận sau thuế", r"loi nhuan sau thue"),
]

TEMPLATES: dict[str, list[LineSpec]] = {"DN": DN, "NH": NH, "CK": CK, "BH": BH}
TEMPLATE_NAMES = {"DN": "B02-DN (doanh nghiệp)", "NH": "B03/TCTD (ngân hàng)", "CK": "B02-CTCK (chứng khoán)",
                  "BH": "B02-DNBH (bảo hiểm)"}

# Chỉ tiêu bắt buộc đọc được để coi là thành công
KEY_LINES: dict[str, tuple[str, ...]] = {
    "DN": ("net_sales", "gross_profit", "net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"),
    "NH": ("net_interest_income", "total_operating_income", "net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"),
    "CK": ("operating_sales", "net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"),
    "BH": ("net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"),
}

# Đẳng thức kiểm tra lỗi đọc số: (mô tả, khoá kết quả, [(hệ số, khoá)], các khoá có thể vắng = 0)
Identity = tuple[str, str, list[tuple[int, str]], tuple[str, ...]]
_PBT, _PAT = "net_accounting_profit_loss_before_tax", "net_profit_loss_after_tax"
IDENTITIES: dict[str, list[Identity]] = {
    "DN": [
        ("DT thuần = DT bán hàng − giảm trừ", "net_sales", [(1, "sales"), (-1, "sales_deductions")], ("sales_deductions",)),
        ("LN gộp = DT thuần − giá vốn", "gross_profit", [(1, "net_sales"), (-1, "cost_of_sales")], ()),
        ("LN khác = thu nhập khác − chi phí khác", "net_other_income_expenses", [(1, "other_incomes"), (-1, "other_expenses")], ()),
        ("LNTT = LN thuần HĐKD + LN khác", _PBT, [(1, "operating_profit_loss"), (1, "net_other_income_expenses")], ()),
        ("LNST = LNTT − thuế hiện hành − thuế hoãn lại", _PAT,
         [(1, _PBT), (-1, "business_income_tax_current"), (-1, "business_income_tax_deferred")], ("business_income_tax_deferred",)),
        ("LNST = cổ đông mẹ + không kiểm soát", _PAT,
         [(1, "attributable_to_parent_company"), (1, "minority_interests")], ("minority_interests",)),
    ],
    "NH": [
        ("Thu nhập lãi thuần = thu nhập lãi − chi phí lãi", "net_interest_income",
         [(1, "interest_and_similar_income"), (-1, "interest_and_similar_expenses")], ()),
        ("LNTT = LN trước dự phòng − dự phòng", _PBT,
         [(1, "net_operating_profit_before_allowance_for_credit_loss"), (-1, "provision_for_credit_losses")], ()),
        ("LNST = LNTT − thuế TNDN", _PAT, [(1, _PBT), (-1, "business_income_tax_expenses")], ()),
        ("LNST = cổ đông mẹ + không kiểm soát", _PAT,
         [(1, "attributable_to_parent_company"), (1, "minority_interest")], ("minority_interest",)),
    ],
    "CK": [
        ("LNST = LNTT − thuế hiện hành − thuế hoãn lại", _PAT,
         [(1, _PBT), (-1, "business_income_tax_current"), (-1, "business_income_tax_deferred")], ("business_income_tax_deferred",)),
    ],
    "BH": [
        ("LNST = LNTT − thuế hiện hành − thuế hoãn lại", _PAT,
         [(1, _PBT), (-1, "business_income_tax_current"), (-1, "business_income_tax_deferred")], ("business_income_tax_deferred",)),
    ],
}


def detect_template(company_type: str | None, page_text_plain: str) -> str:
    """company_type của VCI (CT / NH / CK / BH); mẫu in trên trang (TCTD / CTCK) được ưu tiên nếu có."""
    if "tctd" in page_text_plain:
        return "NH"
    if "ctck" in page_text_plain or "cong ty chung khoan" in page_text_plain:
        return "CK"
    if "dnbh" in page_text_plain or "kinh doanh bao hiem" in page_text_plain:
        return "BH"
    return company_type if company_type in TEMPLATES else "DN"


def match_line(template: str, label_plain: str) -> LineSpec | None:
    # Normalize recognition keys only; preserve source_label and OCR evidence verbatim.
    label_plain = re.sub(r"^\W*\d+\s*[.)]?\s*", "", label_plain)
    label_plain = re.sub(r"[\"'‘’]", " ", label_plain)
    for wrong, correct in ((r"\bchl\b", "chi"), (r"\bphl\b", "phi"),
                           (r"\bnghlep\b", "nghiep"), (r"\b1al chinh\b", "tai chinh")):
        label_plain = re.sub(wrong, correct, label_plain)
    label_plain = re.sub(r"\s+", " ", label_plain).strip()
    for spec in TEMPLATES[template]:
        if spec.pattern.search(label_plain):
            return spec
    return None
