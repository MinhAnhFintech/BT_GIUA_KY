"""Giai đoạn 5: cào tin, sentiment (luật + từ điển), từ khoá, bóc tách báo cáo thường niên.

Chạy offline: model PhoBERT được thay bằng xác suất giả lập; PDF mẫu được dựng bằng PyMuPDF.
"""

from datetime import datetime
from pathlib import Path

import pytest

from app.services import ai_service as ai
from app.services import annual_report_miner as miner
from app.services.news_client import parse_news_list

# ---------------------------------------------------------------- CafeF

CAFEF_HTML = """
<div id="divEvents"><ul class="News_Title_Link">
  <li><span class="timeTitle">10/10/2026 10:44</span>
      <a class='docnhanhTitle' href="/fpt-ky-hop-dong-188261010104436758.chn?utm_source=du-lieu.chn"
         title="FPT ký hợp đồng “tỷ USD”">FPT ký hợp đồng</a></li>
  <li><span class="timeTitle">08/10/2026 16:19</span>
      <a class='docnhanhTitle' href="/du-lieu/FPT-2993946/fpt-nghi-quyet-hdqt.chn?utm_source=du-lieu.chn"
         title="FPT: Nghị quyết HĐQT">FPT: Nghị quyết HĐQT</a></li>
  <li><span class="timeTitle">22/07/2026 08:05</span>
      <a class='docnhanhTitle' href="/nhung-chien-than-188260722080522991.chn" title="Những "
         >Những "chiến thần" kéo nguồn thu ngân sách</a></li>
  <li><span class="timeTitle">không phải ngày</span><a class='docnhanhTitle' href="/x.chn" title="Bỏ qua">x</a></li>
</ul></div>
"""


def test_parse_news_list_normalizes_url_time_and_quotes():
    items = parse_news_list(CAFEF_HTML)
    assert len(items) == 3  # dòng ngày sai định dạng bị bỏ
    article, disclosure, broken_attr = items
    # title="..." bị cắt bởi dấu ngoặc kép chưa escape -> lấy chữ trong thẻ <a>
    assert broken_attr.title == 'Những "chiến thần" kéo nguồn thu ngân sách'
    assert article.url == "https://cafef.vn/fpt-ky-hop-dong-188261010104436758.chn"  # bỏ utm -> khoá ổn định
    assert article.title == 'FPT ký hợp đồng "tỷ USD"'
    assert article.published_at.utcoffset().total_seconds() == 7 * 3600
    assert (article.published_at.day, article.published_at.hour) == (10, 10)
    assert not article.is_disclosure and disclosure.is_disclosure


# ---------------------------------------------------------------- Sentiment


@pytest.mark.parametrize(
    "title, expected",
    [
        ("HAG: Ông Đoàn Nguyên Đức - Chủ tịch HĐQT đã mua 4.000.000 cp", "POSITIVE"),
        ("MWG: Ông Đoàn Văn Hiểu Em - Thành viên HĐQT đăng ký bán 1.000.000 cp", "NEGATIVE"),
        ("SSI: Thông báo nhận được Quyết định xử phạt vi phạm hành chính về thuế", "NEGATIVE"),
        ("VCB: Thông báo thay đổi địa chỉ trụ sở 04 Chi nhánh", "NEUTRAL"),
        ("FPT: Nghị quyết HĐQT số 01.10-2026 ngày 06/10/2026", "NEUTRAL"),
    ],
)
def test_disclosures_use_rules_not_model(monkeypatch, title, expected):
    analyzer = ai.SentimentAnalyzer()
    monkeypatch.setattr(analyzer, "model_probs", lambda texts: pytest.fail("không được gọi model cho tin CBTT"))
    [result] = analyzer.analyze([(title, None)])
    assert result.method == "rule"
    assert result.label == expected


def test_is_disclosure_title():
    assert ai.is_disclosure_title("FPT: Nghị quyết HĐQT")
    assert not ai.is_disclosure_title("FPT lập kỷ lục doanh thu")
    assert not ai.is_disclosure_title("TCBS: FPT viết code bằng AI")  # tên CTCK 4 ký tự, là bài phân tích


def test_lexicon_word_boundaries_and_longest_match():
    pos, neg = ai.lexicon_hits("Doanh nghiệp thua lỗ, lỗi hệ thống được khắc phục")
    assert neg == ["thua lỗ"]  # không đếm thêm "lỗ"; "lỗi" không khớp "lỗ"
    pos, neg = ai.lexicon_hits("Doanh nghiệp tăng trưởng kỷ lục, khối ngoại mua ròng mạnh")
    assert pos == ["tăng trưởng", "kỷ lục", "mua ròng"] and not neg


def test_lexicon_skips_negated_terms():
    assert ai.lexicon_hits("Không sa thải, vì sao doanh nghiệp đồng loạt cắt giảm nhân sự?") == ([], [])
    assert ai.lexicon_hits("Novaland bác bỏ tin đồn phá sản") == ([], [])
    assert ai.lexicon_hits("Công ty chưa có lãi, tiếp tục thua lỗ") == ([], ["thua lỗ"])


def test_article_combines_model_and_lexicon(monkeypatch):
    analyzer = ai.SentimentAnalyzer()
    # Model review thương mại điện tử: tin lãi kỷ lục bị coi là trung lập, tin vô thưởng vô phạt bị coi là tích cực
    fake = {
        "Vinamilk lãi kỷ lục, tăng trưởng ba chữ số": {"POSITIVE": 0.2, "NEGATIVE": 0.1, "NEUTRAL": 0.7},
        "Bầu Đức tặng quà đặc biệt cho cổ đông": {"POSITIVE": 0.9, "NEGATIVE": 0.05, "NEUTRAL": 0.05},
        "Mexico áp thuế chống bán phá giá thép": {"POSITIVE": 0.1, "NEGATIVE": 0.2, "NEUTRAL": 0.7},
    }
    monkeypatch.setattr(analyzer, "model_probs", lambda texts: [fake[t] for t in texts])
    results = analyzer.analyze([(t, None) for t in fake])
    assert [r.label for r in results] == ["POSITIVE", "NEUTRAL", "NEGATIVE"]
    for r in results:
        assert -1 <= r.score <= 1
        assert abs(sum(r.probs.values()) - 1) < 1e-9


def test_summary_is_used_as_context(monkeypatch):
    analyzer = ai.SentimentAnalyzer()
    seen = []
    probs = {"POSITIVE": 0.3, "NEGATIVE": 0.1, "NEUTRAL": 0.6}  # model phân vân, nghiêng trung lập
    monkeypatch.setattr(analyzer, "model_probs", lambda texts: seen.extend(texts) or [probs] * len(texts))
    [result] = analyzer.analyze([("Masan công bố kết quả 8 tháng", "Lợi nhuận tăng gấp 2,2 lần, vượt kế hoạch")])
    assert seen == ["Masan công bố kết quả 8 tháng. Lợi nhuận tăng gấp 2,2 lần, vượt kế hoạch"]
    assert result.label == "POSITIVE"


def test_extract_keywords_counts_compounds_once_per_doc():
    pytest.importorskip("pyvi")
    docs = [
        ("Lợi nhuận Hòa Phát tăng mạnh, lợi nhuận quý cao nhất", 0.8),
        ("Lợi nhuận Hòa Phát giảm do giá thép", -0.4),
        ("Thị trường chứng khoán đi ngang", 0.0),
    ]
    keywords = {k["term"].lower(): k for k in ai.extract_keywords(docs, exclude={"hòa", "phát"})}
    assert keywords["lợi nhuận"]["count"] == 2  # 2 tin, dù tin đầu nhắc 2 lần
    assert keywords["lợi nhuận"]["score"] == pytest.approx(0.2)
    assert "hòa phát" not in keywords  # tên công ty bị loại
    assert "thị trường" not in keywords  # từ dừng
    assert all(k["count"] >= 2 for k in keywords.values())


# ---------------------------------------------------------------- Báo cáo thường niên


@pytest.fixture(scope="module")
def sample_pdf(tmp_path_factory) -> Path:
    """PDF 3 trang mô phỏng bố cục BCTN Việt Nam: tầm nhìn, bảng kế hoạch, bảng rủi ro 3 cột."""
    pymupdf = pytest.importorskip("pymupdf")
    font = Path("C:/Windows/Fonts/arial.ttf")
    if not font.exists():
        pytest.skip("cần font Unicode để ghi tiếng Việt vào PDF mẫu")
    doc = pymupdf.open()

    def text(page, x, y, value, size=10):
        page.insert_text((x, y), value, fontsize=size, fontname="arial", fontfile=str(font))

    # Trang 1: tầm nhìn
    page = doc.new_page(width=842, height=595)
    text(page, 40, 60, "TẦM NHÌN VÀ SỨ MỆNH", 20)
    text(page, 40, 100, "Công ty Mẫu mong muốn trở thành tập đoàn công nghệ hàng đầu khu vực,")
    text(page, 40, 113, "mang lại giá trị bền vững cho cổ đông và khách hàng đến năm 2030.")
    text(page, 40, 160, "Ông NGUYỄN VĂN A có tầm nhìn chiến lược và nhiều năm kinh nghiệm quản lý doanh nghiệp.")

    # Trang 2: kế hoạch năm sau dạng bảng có dòng Tổng
    page = doc.new_page(width=842, height=595)
    text(page, 40, 60, "KẾ HOẠCH NĂM 2025", 20)
    text(page, 40, 100, "Khối kinh doanh")
    text(page, 260, 100, "Doanh thu")
    text(page, 520, 100, "Lợi nhuận trước thuế")
    for x, v in zip((200, 280, 360, 460, 540, 620), ("Năm 2024", "Năm 2025", "Thay đổi") * 2):
        text(page, x, 115, v, 8)
    text(page, 40, 140, "Tổng")
    for x, v in zip((200, 280, 360, 460, 540, 620), ("1.000", "1.200", "20,0%", "200", "250", "25,0%")):
        text(page, x, 140, v)

    # Trang 3: bảng rủi ro, tên rủi ro xuống dòng, hàng ngăn bằng đường kẻ
    page = doc.new_page(width=842, height=595)
    text(page, 40, 60, "QUẢN TRỊ RỦI RO", 20)
    text(page, 40, 100, "Tên rủi ro")
    text(page, 200, 100, "Nội dung")
    text(page, 480, 100, "Biện pháp quản trị")
    for y in (106, 180, 260):
        page.draw_line((40, y), (800, y), width=0.5)
    text(page, 40, 125, "Rủi ro về chiến lược,")
    text(page, 40, 138, "tầm nhìn")
    text(page, 200, 125, "Xác định sai hướng phát triển dẫn tới")
    text(page, 200, 138, "phân bổ nguồn lực không hợp lý.")
    text(page, 480, 125, "• Tổ chức hội nghị chiến lược hằng năm;")
    text(page, 480, 150, "• Theo dõi xu hướng công nghệ mới.")
    text(page, 40, 200, "Rủi ro tỷ giá")
    text(page, 200, 200, "Biến động tỷ giá tại thị trường trọng điểm.")
    text(page, 480, 200, "• Phòng ngừa bằng hợp đồng hoán đổi.")

    path = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    doc.save(path)
    return path


def test_mine_sample_report(sample_pdf):
    data = miner.mine(sample_pdf, 2024)
    assert data["warnings"] == []

    [vision] = data["vision"]
    assert vision["text"].startswith("Công ty Mẫu mong muốn trở thành")
    assert "Ông" not in vision["text"]  # đoạn tiểu sử lãnh đạo có chữ "tầm nhìn" bị loại

    plan = data["revenue_plan"]
    assert (plan["year"], plan["revenue"], plan["revenue_prev"]) == (2025, 1200, 1000)
    assert (plan["profit_before_tax"], plan["profit_before_tax_prev"]) == (250, 200)
    assert plan["revenue_growth_pct"] == 20.0 and plan["verified"] is True

    risks = {r["name"]: r for r in data["risks"]}
    assert list(risks) == ["Rủi ro về chiến lược, tầm nhìn", "Rủi ro tỷ giá"]
    strategy = risks["Rủi ro về chiến lược, tầm nhìn"]
    assert strategy["description"] == "Xác định sai hướng phát triển dẫn tới phân bổ nguồn lực không hợp lý."
    assert strategy["mitigations"] == ["Tổ chức hội nghị chiến lược hằng năm", "Theo dõi xu hướng công nghệ mới."]
    assert risks["Rủi ro tỷ giá"]["mitigations"] == ["Phòng ngừa bằng hợp đồng hoán đổi."]


def test_number_parsing_vietnamese_format():
    assert miner._to_number("61.850") == 61850
    assert miner._to_number("17,5%") == 17.5
    assert miner._to_number("Năm 2024") is None


FPT_2023 = Path(__file__).resolve().parents[1] / "data" / "annual_reports" / "FPT_2023.pdf"


@pytest.mark.skipif(not FPT_2023.exists(), reason="chưa tải PDF mẫu (scripts/mine_annual_report.py --samples)")
def test_fpt_2023_real_report():
    data = miner.mine(FPT_2023, 2023, ocr=False)  # bỏ OCR trang bìa cho nhanh
    plan = data["revenue_plan"]
    # Đối chiếu tay với trang 47 BCTN FPT 2023: DT 61.850 tỷ (+17,5%), LNTT 10.875 tỷ (+18,2%)
    assert (plan["revenue"], plan["profit_before_tax"]) == (61850, 10875)
    assert plan["verified"] is True
    names = [r["name"] for r in data["risks"]]
    assert len(names) == 9 and "Rủi ro tỷ giá" in names
    assert data["vision"][0]["text"].startswith("FPT mong muốn trở thành")
    themes = {t["key"]: t for t in data["themes"]}
    assert themes["ai"]["per_10k_words"] > 10  # FPT: doanh nghiệp công nghệ, AI là trọng tâm chiến lược
    # "khách hàng" (nhóm context_outcomes của từ điển AI) không được tính là đề cập AI
    assert all(k["keyword"] != "fine-tuning" for k in themes["ai"]["top_keywords"])
    assert {b["label"] for b in themes["esg"]["breakdown"]} == {"Môi trường", "Xã hội", "Quản trị"}


# ---------------------------------------------------------------- arminer (vendored)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("hoà bình", "hòa bình"), ("hoá đơn", "hóa đơn"), ("thuỷ sản", "thủy sản"), ("Khánh Hoà.", "Khánh Hòa."),
        # Lỗi của bản gốc: thay cả giữa từ -> "tòan", "họat", "sóat"; "quý" -> "qúy"
        ("toàn cầu", "toàn cầu"), ("hoạt động", "hoạt động"), ("kiểm soát", "kiểm soát"), ("quý", "quý"),
    ],
)
def test_vendored_tone_mark_fix(raw, expected):
    from app.vendor.arminer.mining.matcher import normalize_vn_term

    assert normalize_vn_term(raw) == expected


def test_mine_themes_counts_and_cites_pages():
    pytest.importorskip("Levenshtein")
    pages = [
        "Giới thiệu chung về công ty và lịch sử hình thành qua nhiều giai đoạn phát triển khác nhau.",
        "Năm 2025, công ty đẩy mạnh ứng dụng trí tuệ nhân tạo vào vận hành và chăm sóc khách hàng trên toàn quốc. "
        "Công ty cũng đầu tư hệ thống xử lý chất thải đạt chuẩn tại các nhà máy mới.",
        "Hội đồng quản trị giám sát việc tuân thủ quy chế quản trị công ty theo thông lệ tốt nhất hiện nay.",
    ]
    themes = {t["key"]: t for t in miner.mine_themes(pages, [])}
    ai = themes["ai"]
    assert ai["hits"] == 1 and ai["pages"] == 1
    assert ai["examples"][0]["page"] == 2 and "trí tuệ nhân tạo" in ai["examples"][0]["text"]
    words = len(" ".join(pages).split())
    assert ai["per_10k_words"] == round(1 / words * 10000, 1)
    esg = {b["key"]: b["hits"] for b in themes["esg"]["breakdown"]}
    assert esg["environment"] >= 1 and esg["governance"] >= 1
    # Mỗi câu chỉ làm ví dụ cho một chủ đề (AI cũng thuộc từ điển Chuyển đổi số)
    examples = [e["text"] for t in themes.values() for e in t["examples"]]
    assert len(examples) == len(set(examples))


def test_ocr_text_feeds_vision_and_plan(tmp_path, monkeypatch):
    """Trang scan: chữ OCR (không toạ độ) vẫn tìm được sứ mệnh và kế hoạch doanh thu."""
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    doc.new_page(width=842, height=595)  # trang trắng = bản scan không có lớp chữ
    doc.new_page(width=842, height=595)
    pdf = tmp_path / "scan.pdf"
    doc.save(pdf)
    ocr = [
        "SỨ MỆNH, GIÁ TRỊ CỐT LÕI Công ty Mẫu mong muốn trở thành tập đoàn hàng đầu khu vực, "
        "mang lại giá trị bền vững cho cổ đông.\nTổng quan Sứ mệnh, giá trị cốt lõi Giới thiệu chung",
        "KẾ HOẠCH NĂM 2025 CÁC MỤC TIÊU CHỦ YẾU Đơn vị: Tỷ VNĐ Khối kinh doanh Doanh thu Năm 2024 Năm 2025 "
        "Tổng 1.000 1.200\n17,59",  # OCR đọc "20,0%" thành rác -> không được coi là kiểm tra chéo
    ]
    monkeypatch.setattr(miner, "extract_page_texts", lambda path, ocr=True: (ocr_texts, [1, 2]))
    ocr_texts = ocr
    data = miner.mine(pdf, 2024)
    assert data["ocr_pages"] == [1, 2]
    [vision] = data["vision"]  # dòng menu chứa chữ "Sứ mệnh" bị loại
    assert vision["text"].startswith("Công ty Mẫu mong muốn trở thành") and vision["heading"] == "SỨ MỆNH, GIÁ TRỊ CỐT LÕI"
    plan = data["revenue_plan"]
    assert (plan["revenue_prev"], plan["revenue"], plan["revenue_growth_pct"]) == (1000, 1200, 20.0)
    assert plan["verified"] is None and plan["method"] == "chữ OCR, dòng Tổng"
    assert any("OCR" in w for w in data["warnings"])


@pytest.mark.skipif(
    not (FPT_2023.exists() and __import__("os").environ.get("RUN_OCR_TESTS")),
    reason="OCR thật bằng EasyOCR mất ~1 phút: đặt RUN_OCR_TESTS=1 để chạy",
)
def test_easyocr_reads_rasterized_page(tmp_path):
    import pymupdf

    src = pymupdf.open(FPT_2023)
    doc = pymupdf.open()
    page = doc.new_page(width=src[46].rect.width, height=src[46].rect.height)
    page.insert_image(page.rect, pixmap=src[46].get_pixmap(dpi=150))  # trang 47 dạng ảnh
    doc.save(tmp_path / "scan.pdf")
    data = miner.mine(tmp_path / "scan.pdf", 2023)
    assert data["ocr_pages"] == [1]
    assert data["revenue_plan"]["revenue"] == 61850


def test_published_at_is_aware():
    assert parse_news_list(CAFEF_HTML)[0].published_at.tzinfo is not None
    assert isinstance(parse_news_list(CAFEF_HTML)[0].published_at, datetime)
