"""Regressions for readable parent-company PDFs being hidden or compared to consolidated figures."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.services.document_quality import for_response
from app.services import statement_sources as ss, financial_report_miner as fm
from app.services.financial_templates import match_line
from tests.test_documents import _extraction, _db_with, _row


def partial_pdf():
    data = _extraction([{"key": "sales", "current": 1000}, {"key": "sales_deductions", "current": 10},
                        {"key": "net_sales", "current": 990},
                        {"key": "net_profit_loss_after_tax", "current": 100}])
    data["income_statement"]["missing_key_lines"] = ["gross_profit", "net_accounting_profit_loss_before_tax"]
    return data


def test_partial_parent_pdf_remains_visible_and_input_is_unchanged():
    data = partial_pdf()
    data["income_statement"]["period_basis"] = "CUMULATIVE"
    before = deepcopy(data)
    shown = for_response(data, lambda *args: None, consolidated=False, quarter=2, assurance="REVIEWED")
    assert shown["figures_source"] == "PDF"
    assert shown["quality"]["needs_review"]
    values = {l["key"]: l["current"] for l in shown["income_statement"]["lines"]}
    assert values["net_sales"] == 990 and values["gross_profit"] is None
    assert shown["reference_source"] is None
    assert "công ty mẹ" in shown["reference_note"]
    assert data == before


def test_parent_never_reuses_an_old_consolidated_comparison():
    data = partial_pdf()
    data["income_statement"]["reconciliation"] = fm.compare_with_reference(
        data["income_statement"]["lines"], {"net_sales": 9000}, "DN")
    shown = for_response(data, lambda *args: None, consolidated=False)
    assert shown["income_statement"]["reconciliation"] == []


def test_pdf_disagreement_does_not_erase_pdf_or_replace_its_values():
    data = partial_pdf()
    data["income_statement"]["reconciliation"] = fm.compare_with_reference(
        data["income_statement"]["lines"], {"net_sales": 99_000_000}, "DN")
    shown = for_response(data)
    assert shown["figures_source"] == "PDF"
    assert shown["quality"]["needs_review"]
    assert next(l["current"] for l in shown["income_statement"]["lines"] if l["key"] == "net_sales") == 990
    assert not shown["income_statement"]["reconciliation"][0]["match"]


def test_comparable_source_is_used_to_compare_not_overwrite_pdf():
    data = partial_pdf()
    alt = {"source": "KBS", "income_statement": {"lines": [{"key": "net_sales", "current": 990}]}}
    shown = for_response(data, lambda *args: alt, consolidated=False)
    assert shown["figures_source"] == "PDF" and shown["reference_source"] == "KBS"
    assert shown["income_statement"]["reconciliation"][0]["match"]
    assert "khớp KBS" in shown["figures_note"]


def _alt_for(values: dict[str, float]) -> dict:
    return {"source": "KBS", "reference_source": None, "note": "Nguồn số liệu: KBS",
            "income_statement": {"lines": [{"key": k, "current": v, "previous": None} for k, v in values.items()]}}


def test_unknown_reviewed_period_does_not_guess_quarterly_fallback():
    # Không kỳ nào khớp số PDF -> không gán kỳ, không đối chiếu
    unrelated = _alt_for({"sales": 7e9, "sales_deductions": 1e9, "net_sales": 6e9, "net_profit_loss_after_tax": 3e9})
    shown = for_response(partial_pdf(), lambda *args: unrelated, quarter=2, assurance="REVIEWED")
    assert shown["figures_source"] == "PDF" and shown["reference_source"] is None
    assert "chưa đối chiếu" in shown["reference_note"]


def test_unknown_reviewed_period_is_resolved_by_matching_source():
    # BID 658 / SSB 5584: cột PDF khớp số lũy kế 6 tháng của nguồn, không khớp số riêng quý 2 -> nhận lũy kế
    cumulative = _alt_for({"sales": 1000e9, "sales_deductions": 10e9, "net_sales": 990e9, "net_profit_loss_after_tax": 100e9})
    quarter = _alt_for({"sales": 500e9, "sales_deductions": 5e9, "net_sales": 495e9, "net_profit_loss_after_tax": 50e9})
    data = partial_pdf()
    for line in data["income_statement"]["lines"]:
        line["current"] *= 1e9
    shown = for_response(data, lambda basis, template: cumulative if basis == "CUMULATIVE" else quarter,
                         quarter=2, assurance="REVIEWED")
    assert shown["figures_source"] == "PDF" and shown["reference_source"] == "KBS"
    assert shown["income_statement"]["period_basis"] == "CUMULATIVE"
    assert all(r["match"] for r in shown["income_statement"]["reconciliation"])


@pytest.mark.parametrize("parent", [True, False])
def test_new_reference_revealing_unit_error_does_not_publish_pdf_amounts(parent):
    data = partial_pdf()
    alt_income = deepcopy(data["income_statement"])
    for line in alt_income["lines"]:
        if line.get("current") is not None:
            line["current"] *= 1_000_000
    alt_income["reconciliation"] = []
    alt = {"source": "KBS", "reference_source": None, "note": "Nguồn số liệu: KBS",
           "income_statement": alt_income}
    shown = for_response(data, lambda *args: deepcopy(alt), consolidated=not parent)
    assert shown["figures_source"] == "KBS"
    assert next(l["current"] for l in shown["income_statement"]["lines"] if l["key"] == "net_sales") == 990_000_000
    assert any("hệ số" in warning for warning in shown["warnings"])


def test_salvage_preserves_verified_column_period_for_fallback():
    data = partial_pdf()
    data["income_statement"]["period_basis"] = "CUMULATIVE"
    data["income_statement"].pop("columns")
    seen = []
    def fallback(basis, template):
        seen.append(basis)
        return None
    result = for_response(data, fallback, quarter=2, assurance="REVIEWED")
    assert seen == ["CUMULATIVE"]
    assert result["figures_source"] == "UNVERIFIED"


@pytest.mark.parametrize("scope", [None, "UNKNOWN", "HN"])
def test_kbs_unknown_or_consolidated_scope_cannot_fill_parent(monkeypatch, scope):
    monkeypatch.setattr(ss, "kbs_periods", lambda *args: [{"year": 2025, "quarter": 0, "scope": scope,
                                                        "values": {"net_sales": 100}}])
    doc = SimpleNamespace(year=2025, quarter=0, consolidated=False)
    assert ss.figures_for(_db_with({}), SimpleNamespace(id=1, ticker="X", company_type="CT"), doc, "UNKNOWN", "DN") is None


def test_kbs_does_not_mix_previous_column_from_different_scope(monkeypatch):
    monkeypatch.setattr(ss, "kbs_periods", lambda *args: [
        {"year": 2025, "quarter": 0, "scope": "CTM", "values": {"net_sales": 100}},
        {"year": 2024, "quarter": 0, "scope": "HN", "values": {"net_sales": 9000}},
    ])
    doc = SimpleNamespace(year=2025, quarter=0, consolidated=False)
    result = ss.figures_for(_db_with({}), SimpleNamespace(id=1, ticker="X", company_type="CT"), doc, "UNKNOWN", "DN")
    assert result["income_statement"]["lines"][0]["previous"] is None


@pytest.mark.parametrize("label,key", [
    ("Chl phí quán ly doanh nghlep", "general_and_admin_expenses"),
    ("10 Loi nhuan thuan tu hoat dong ' kinh doanh", "operating_profit_loss"),
    ("12 Chl phi khac", "other_expenses"),
])
def test_label_recognition_preserves_ocr_input(label, key):
    assert match_line("DN", fm.unaccent(label)).key == key


def test_unmatched_bracket_is_not_silently_treated_as_digit_decoration():
    assert fm.parse_number("[40.364.218.131") is None
    assert fm.parse_number("[140.364.218.131]") == 140_364_218_131


def test_annual_or_single_quarter_reference_retains_eps():
    assert ss._sum([{"net_sales": 100, "eps_basic_vnd": 3584}])["eps_basic_vnd"] == 3584
    assert "eps_basic_vnd" not in ss._sum([{"net_sales": 100, "eps_basic_vnd": 100},
                                           {"net_sales": 200, "eps_basic_vnd": 200}])


def test_note_number_is_not_reported_as_financial_row_code():
    boxes = [fm.Box(950, 20, 980, 38, "Mã"),
             *_row(100, "Giá vốn hàng bán", "11", ["100.000", "90.000"]),
             *_row(140, "Doanh thu thuần", "10", ["150.000", "140.000"]),
             *_row(180, "Lợi nhuận gộp", "20", ["50.000", "50.000"])]
    result = fm.parse_income_statement(boxes, "Đơn vị: đồng")
    assert {l["key"]: l["printed_code"] for l in result["lines"]}["cost_of_sales"] == "11"
