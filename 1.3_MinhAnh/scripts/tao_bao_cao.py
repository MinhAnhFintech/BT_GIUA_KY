"""Tạo báo cáo Word + file Excel cho việc 1.3 (Minh Anh): cơ cấu sở hữu, hệ thống công ty con VCB – BIDV."""
import os
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

OUT = os.path.join(os.path.dirname(__file__), "..")

# ---------------------------------------------------------------- dữ liệu
# Số cổ phiếu (triệu CP) = vốn điều lệ (tỷ đ) / mệnh giá 10.000 đ
BIDV_CP = {"2024": 6897.50, "2025": 7021.36, "6T2026": 7280.07}
NN_BIDV_2024 = 80.99
HANA_BIDV_2025 = 15.00


def r2(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


cp_nn_bidv = NN_BIDV_2024 / 100 * BIDV_CP["2024"]            # 5.586,29 tr CP
nn_bidv_2025 = cp_nn_bidv / BIDV_CP["2025"] * 100              # 79,56%
nn_bidv_2026 = cp_nn_bidv / BIDV_CP["6T2026"] * 100            # 76,73%
hana_2026 = HANA_BIDV_2025 * BIDV_CP["2025"] / BIDV_CP["6T2026"]  # ~14,47%
ty_le_con_bidv_2024 = 1253 / 31985 * 100
ty_le_con_bidv_2025 = 1533 / 37788 * 100
vcb_con_2024 = 633.8 + 165 + 80.54
ty_le_con_vcb_2024 = vcb_con_2024 / 42236 * 100
noii_vcb_6t26 = 10759 / (36793 + 10759) * 100

# ---------------------------------------------------------------- tiện ích docx
doc = Document()
st = doc.styles["Normal"]
st.font.name = "Times New Roman"
st.font.size = Pt(12)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
for s in doc.sections:
    s.left_margin = s.right_margin = Cm(2)
    s.top_margin = s.bottom_margin = Cm(2)


def shade(cell, hex_):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_)
    tcPr.append(shd)


def h(text, lv=1):
    p = doc.add_heading(text, level=lv)
    for r in p.runs:
        r.font.name = "Times New Roman"
        r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    return p


def para(text, bold=False, italic=False, size=12, align=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold, r.italic = bold, italic
    r.font.size = Pt(size)
    if align:
        p.alignment = align
    p.paragraph_format.space_after = Pt(4)
    return p


def bullet(text, bold_lead=None):
    p = doc.add_paragraph(style="List Bullet")
    if bold_lead:
        p.add_run(bold_lead).bold = True
    p.add_run(text)
    p.paragraph_format.space_after = Pt(2)
    return p


def table(header, rows, widths=None, size=9.5, note=None):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, txt in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        run = c.paragraphs[0].add_run(txt)
        run.bold = True
        run.font.size = Pt(size)
        shade(c, "D9E2F3")
    for row in rows:
        cells = t.add_row().cells
        for i, txt in enumerate(row):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(txt))
            run.font.size = Pt(size)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    if note:
        para(note, italic=True, size=9)
    doc.add_paragraph()
    return t


# ---------------------------------------------------------------- nội dung
p = para("BÀI TẬP NHÓM – QUẢN TRỊ NGÂN HÀNG THƯƠNG MẠI", bold=True, size=13,
         align=WD_ALIGN_PARAGRAPH.CENTER)
para("Việc 1.3 – Cơ cấu sở hữu và hệ thống công ty con, liên doanh, liên kết của VCB so với BIDV",
     bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
para("Phụ trách: Minh Anh  |  Chương 1 (slide 9–10) – Chương 7 (slide 28–35)  |  "
     "Đơn vị: triệu VND (trừ khi ghi khác)  |  Ngân hàng chính: Vietcombank (VCB)",
     italic=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)

# 1. Cơ sở lý thuyết
h("1. Cơ sở lý thuyết và pháp lý áp dụng")
para("Theo Chương 1, NHTM được phân loại theo hình thức sở hữu; VCB và BIDV đều là NHTM cổ phần do Nhà nước "
     "nắm giữ trên 50% vốn điều lệ, hoạt động theo mô hình “ngân hàng mẹ – công ty con”: ngân hàng mẹ trực tiếp "
     "kinh doanh ngân hàng, còn các mảng chứng khoán, bảo hiểm, quản lý nợ, cho thuê tài chính được tách thành pháp "
     "nhân riêng. Theo Chương 7, việc mở rộng sang dịch vụ phi tín dụng giúp đa dạng hóa nguồn thu (thu nhập ngoài "
     "lãi), tận dụng lợi thế phạm vi và bán chéo (cross-selling, bancassurance), nhưng đồng thời phát sinh rủi ro "
     "thị trường, rủi ro bảo hiểm, rủi ro lây nhiễm/uy tín và xung đột lợi ích trong tập đoàn.")
table(["Văn bản", "Nội dung liên quan tới việc 1.3"], [
    ["Luật Các TCTD 2024 (Luật số 32/2024/QH15), hiệu lực 01/7/2024",
     "Điều 63: giới hạn sở hữu cổ phần của cổ đông (cá nhân 5%; tổ chức 10%; cổ đông và người có liên quan 15% vốn điều lệ) – "
     "không áp dụng cho sở hữu Nhà nước và cổ đông chiến lược nước ngoài được phép theo quy định riêng. "
     "Điều 111: NHTM được góp vốn, mua cổ phần, thành lập công ty con, công ty liên kết hoạt động trong các lĩnh vực chứng khoán, "
     "bảo hiểm, quản lý nợ và khai thác tài sản, cho thuê tài chính... Điều 137: giới hạn góp vốn – tổng mức góp vốn vào doanh nghiệp, "
     "kể cả công ty con, công ty liên kết (theo các khoản 2, 3, 4, 8 Điều 111) không vượt 40% vốn điều lệ và quỹ dự trữ của ngân hàng; "
     "góp vốn vào doanh nghiệp bảo hiểm (không phải công ty con) tối đa 11% vốn điều lệ doanh nghiệp đó."],
    ["Nghị định 01/2014/NĐ-CP", "Sở hữu nước ngoài tại NHTM Việt Nam: tổng ≤ 30% vốn điều lệ; một nhà đầu tư chiến lược nước ngoài ≤ 20%; "
     "một tổ chức nước ngoài ≤ 15% (áp dụng cho Mizuho tại VCB và KEB Hana tại BIDV)."],
    ["Thông tư 41/2016/TT-NHNN (đến 14/9/2025) và Thông tư 14/2025/TT-NHNN (từ 15/9/2025)",
     "Tỷ lệ an toàn vốn tính trên cả cơ sở riêng lẻ và hợp nhất (CAR ≥ 8%; theo TT 14/2025 thêm CET1 ≥ 4,5%, Tier 1 ≥ 6% và bộ đệm bảo toàn vốn). "
     "Các khoản góp vốn vào công ty con, liên kết là yếu tố điều chỉnh khi tính vốn tự có riêng lẻ – vì vậy quy mô hệ thống "
     "công ty con ảnh hưởng trực tiếp tới CAR (sẽ dùng lại ở việc 2.5 và 6.2)."],
    ["Thông tư 52/2018/TT-NHNN", "Xếp hạng TCTD: nhóm chỉ tiêu “Quản trị – điều hành” xét tới cấu trúc sở hữu, công ty con và kiểm soát giao dịch với bên liên quan."],
], widths=[4.5, 12.5])

# 2. Cơ cấu sở hữu
h("2. Bảng cơ cấu sở hữu VCB và BIDV (2023 – 2025 và 30/6/2026)")
para("Bảng 1. Cơ cấu cổ đông lớn và vốn điều lệ qua các thời điểm", bold=True, size=11)
table(["Thời điểm", "Ngân hàng", "Vốn điều lệ (triệu VND)", "Nhà nước (NHNN đại diện)",
       "Cổ đông chiến lược nước ngoài", "Cổ đông khác", "Nguồn"], [
    ["31/12/2023", "VCB", "55.890.913", "74,80%", "Mizuho 15,00%", "10,20%", "BCTN VCB 2023, 2024"],
    ["31/12/2023", "BIDV", "57.004.000ᵃ", "80,99%", "KEB Hana 15,00%", "4,01%", "Danh sách cổ đông ≥1% BIDV (Mekong ASEAN)"],
    ["31/12/2024", "VCB", "55.890.913", "74,80%", "Mizuho 15,00%", "10,20%", "BCTN VCB 2024"],
    ["31/12/2024", "BIDV", "68.975.000ᵃ", "80,99%", "KEB Hana 15,00%", "4,01%", "Sau trả cổ tức CP 21% (tỷ lệ không đổi)"],
    ["31/12/2025", "VCB", "83.556.914ᵇ", "74,80%", "Mizuho 15,00%", "10,20% (NĐTNN khác 6,2%)", "BCTN VCB 2025; cổ tức CP 49,5%"],
    ["31/12/2025", "BIDV", "70.213.600ᵃ", "79,56%", "KEB Hana 15,00%ᶜ", "5,44%", "BIDV IR 3Q2025; chào bán riêng lẻ 2025"],
    ["30/6/2026", "VCB", "83.556.914ᵇ", "74,80%ᵈ", "Mizuho 15,00%ᵈ", "10,20%", "Đợt riêng lẻ 6,5% chưa triển khai (4/2026)"],
    ["30/6/2026", "BIDV", "72.800.700ᵃ", "76,73%", "KEB Hana ≈14,47%ᵉ", "≈8,80% (gồm SCIC 1,77%)", "Chào bán riêng lẻ 3/2026; The Investor"],
], widths=[2.0, 1.4, 2.6, 2.1, 2.6, 2.6, 3.8], size=9,
    note="ᵃ Nguồn công bố làm tròn tới tỷ đồng nên quy đổi sang triệu VND chỉ chính xác tới hàng tỷ. "
         "ᵇ = 55.890.912,62 triệu × (1 + 49,5%) – khớp với mức 83.557 tỷ đồng được công bố. "
         "ᶜ Tỷ lệ 15% theo tài liệu NĐT của BIDV tại 30/9/2025 (làm tròn). "
         "ᵈ Chưa có công bố thay đổi cổ đông lớn trong 6T/2026; đề nghị đối chiếu Báo cáo tình hình quản trị 6T/2026 của VCB. "
         "ᵉ Ước tính ở Bảng 2 (giả định KEB Hana không mua thêm trong đợt chào bán 3/2026).")

para("Bảng 2. Kiểm chứng tỷ lệ sở hữu Nhà nước tại BIDV – hiệu ứng pha loãng qua các đợt phát hành riêng lẻ",
     bold=True, size=11)
para("Công thức: Tỷ lệ sở hữu = Số CP cổ đông nắm giữ / Tổng số CP lưu hành; Số CP = Vốn điều lệ / 10.000 đ. "
     "Đợt phát hành riêng lẻ chỉ bán cho nhà đầu tư mới nên số CP của Nhà nước giữ nguyên, tỷ lệ giảm.", size=11)
table(["Bước", "Diễn giải", "Giá trị"], [
    ["(1)", "Tổng CP BIDV cuối 2024 = 68.975 tỷ / 10.000 đ", "6.897,50 triệu CP"],
    ["(2)", f"CP Nhà nước = 80,99% × (1)", f"{r2(cp_nn_bidv)} triệu CP"],
    ["(3)", "Tổng CP sau chào bán riêng lẻ 2025 (+123,8 triệu CP)", "7.021,36 triệu CP"],
    ["(4)", "Tỷ lệ Nhà nước cuối 2025 = (2)/(3)", f"{r2(nn_bidv_2025)}%  (công bố: 79,56%)"],
    ["(5)", "Tổng CP sau chào bán riêng lẻ 3/2026 (+258,7 triệu CP)", "7.280,07 triệu CP"],
    ["(6)", "Tỷ lệ Nhà nước 30/6/2026 = (2)/(5)", f"{r2(nn_bidv_2026)}%  (công bố: 76,73%)"],
    ["(7)", "KEB Hana ước tính = 15% × (3)/(5)", f"{r2(hana_2026)}%"],
], widths=[1.2, 10.3, 5.5])
para("Kết quả tính khớp số công bố, cho thấy toàn bộ mức giảm sở hữu Nhà nước tại BIDV (80,99% → 76,73%) đến từ "
     "hai đợt phát hành riêng lẻ để tăng vốn cấp 1; còn ở VCB tỷ lệ 74,8% không đổi vì VCB chỉ tăng vốn bằng cổ tức "
     "cổ phiếu (chia theo tỷ lệ, không pha loãng). Theo Vietcap (dẫn qua VietnamFinance), BIDV cho biết sở hữu Nhà nước "
     "có thể giảm dần nhưng không thấp hơn 65% – đây là “trần pha loãng” giới hạn dư địa huy động vốn cổ phần của "
     "cả hai ngân hàng.", size=11)

para("Nhận xét cơ cấu sở hữu:", bold=True)
bullet(" Cả hai đều là NHTM Nhà nước chi phối tuyệt đối (> 75%), cùng mô hình “Nhà nước + 1 đối tác chiến lược nước ngoài "
       "15%”: VCB – Mizuho (từ 2011), BIDV – KEB Hana (từ 2019). Hai cổ đông lớn nắm gần 90% (VCB) và 91–96% (BIDV) "
       "nên tỷ lệ free-float rất thấp.", "Mức độ tập trung:")
bullet(" VCB giữ nguyên 74,8% suốt 2023 – 6T/2026, chưa thực hiện được đợt riêng lẻ 6,5% đã được ĐHĐCĐ 2025 thông qua; "
       "BIDV đã phát hành riêng lẻ 2 lần (2025, 3/2026), thu khoảng 4.805 tỷ và 10.064 tỷ đồng, đổi lại tỷ lệ Nhà nước giảm 4,26 điểm %.",
       "Khác biệt:")
bullet(" Sở hữu Nhà nước mang lại “bảo lãnh ngầm”, uy tín, nguồn tiền gửi rẻ (lợi thế CASA, đặc biệt ở VCB), nhưng kèm "
       "nhiệm vụ chính sách – ví dụ VCB phải nhận chuyển giao bắt buộc Ngân hàng Xây dựng (CBBank, nay là VCBNeo) từ 10/2024 – "
       "và thủ tục tăng vốn chậm do phải được cấp có thẩm quyền phê duyệt.", "Hàm ý quản trị:")

# 3. Hệ thống công ty con
h("3. Hệ thống công ty con, liên doanh, liên kết")
para("Bảng 3. Danh sách và phân loại theo lĩnh vực (tỷ lệ sở hữu trực tiếp của ngân hàng mẹ)", bold=True, size=11)
table(["Lĩnh vực", "VCB", "BIDV"], [
    ["Ngân hàng trong nước", "VCBNeo (CBBank cũ) – 100% (nhận CGBB 10/2024, đổi tên 17/01/2025)", "—"],
    ["Ngân hàng nước ngoài", "VCB Lào – 100%; VFC Hồng Kông – 100%", "BIDC (Campuchia) – 98,5%; LVB (Lào) – 65%; VRB (Việt-Nga) – 49,5% (liên doanh)"],
    ["Chứng khoán", "VCBS – 100% (dự kiến tăng VĐL 2.500 → 12.500 tỷ đ năm 2026)", "BSC (BSI) – 51,97% (Hana Securities 35% từ 2022)"],
    ["Quản lý quỹ", "VCBF – 51% (liên doanh)", "—"],
    ["Bảo hiểm", "Không sở hữu (đã thoái vốn VCLI 2019–2020); bancassurance độc quyền 15 năm với FWD", "BIC – 51,0% (phi nhân thọ, hợp nhất); BIDV MetLife – ~35% trực tiếp (+5% qua BIC) (nhân thọ, liên doanh); gián tiếp qua BIC: LVI, CVI"],
    ["Quản lý nợ & khai thác tài sản", "— (không có AMC riêng)", "BAMC – 100%"],
    ["Cho thuê tài chính", "VCBL – 100%", "BSL (BIDV-SuMi TRUST) – 50% (liên doanh)"],
    ["Chuyển tiền/kiều hối", "VCBR – 100%; VCBM (Hoa Kỳ) – 87,5%", "—"],
    ["Bất động sản/văn phòng", "VCBT – 70% (con); VBB – 52%, VCBB – 16% (liên doanh)", "Liên doanh Tháp BIDV – 55%"],
    ["Số lượng", "8 công ty con + 3 liên doanh, liên kết (VDSC, 10/2025)", "5 công ty con nắm >50% + 4 liên doanh, liên kết"],
], widths=[3.2, 6.9, 6.9], size=9,
    note="Ghi chú: VCBF (51%) và VBB (52%), Tháp BIDV (55%) được trình bày là liên doanh vì quyền kiểm soát là đồng kiểm soát theo hợp đồng liên doanh "
         "→ ghi nhận theo phương pháp vốn chủ sở hữu, không hợp nhất. BIDV MetLife: các nguồn ghi 35%–37,25%; cần đối chiếu thuyết minh BCTC hợp nhất 2025.")

para("Hình 1. Sơ đồ hệ thống công ty con, liên doanh, liên kết – VCB", bold=True, size=11)
doc.add_picture(os.path.join(OUT, "so_do_cong_ty_con_VCB.png"), width=Cm(17))
para("Hình 2. Sơ đồ hệ thống công ty con, liên doanh, liên kết – BIDV", bold=True, size=11)
doc.add_picture(os.path.join(OUT, "so_do_cong_ty_con_BIDV.png"), width=Cm(17))

# 4. Tác động tới thu nhập ngoài lãi
h("4. Tác động tới thu nhập ngoài lãi")
para("Hệ thống công ty con tác động tới thu nhập ngoài lãi (TNNL) hợp nhất qua 3 kênh: (i) hợp nhất toàn bộ doanh thu – chi phí "
     "của công ty con (phí môi giới, lãi kinh doanh chứng khoán của VCBS/BSC; kết quả kinh doanh bảo hiểm của BIC; thu hồi nợ của BAMC); "
     "(ii) phần lãi/lỗ trong liên doanh, liên kết theo phương pháp vốn chủ sở hữu (dòng “lãi từ góp vốn, mua cổ phần”); "
     "(iii) phí hoa hồng bán chéo từ đối tác (bancassurance). Riêng cho thuê tài chính (VCBL, BSL) chủ yếu tạo thu nhập lãi, không phải TNNL.")

para("Bảng 4. Quy mô lợi nhuận khối công ty con, liên doanh, liên kết so với LNTT hợp nhất (tỷ đồng)", bold=True, size=11)
para("Công thức: Tỷ trọng đóng góp = Σ LNTT các công ty con / LNTT hợp nhất × 100%. Đây là chỉ báo quy mô (LNTT riêng của công ty con, "
     "chưa loại trừ giao dịch nội bộ và lợi ích cổ đông không kiểm soát).", size=11)
table(["Chỉ tiêu", "VCB 2024", "BIDV 2024", "BIDV 2025"], [
    ["LNTT công ty con (Σ)", "879,34 = VCBS 633,8 + VCBL ≈165 + VCBT 80,54", "1.253", "1.533 (+25,8%)"],
    ["LNTT hợp nhất", "42.236", "31.985", "37.788"],
    ["Tỷ trọng công ty con / LNTT hợp nhất",
     f"{r2(ty_le_con_vcb_2024)}%", f"{r2(ty_le_con_bidv_2024)}%", f"{r2(ty_le_con_bidv_2025)}%"],
    ["LNTT liên doanh, liên kết (LNTT của bản thân đơn vị)", "VBB 220,75; VCBF 81,35; VCBB 53,12", "1.362", "4.447 (+315%)"],
], widths=[5.0, 5.0, 3.5, 3.5], size=9.5,
    note="Nguồn: BCTN VCB 2024 (tiếng Anh/tiếng Việt); Báo cáo HĐQT BIDV trình ĐHĐCĐ 2026; Báo cáo KQKD BIDV 2025. "
         "Lưu ý: 1.533 / 1,258 ≈ 1.218 tỷ, khác số 1.253 tỷ của năm 2024 do khác phạm vi tổng hợp giữa hai tài liệu – nhóm cần đối chiếu BCTN BIDV 2024. "
         "VCB không công bố một con số tổng LNTT khối công ty con nên tổng ở đây chỉ gồm các công ty có số liệu.")

para("Bảng 5. Diễn biến các cấu phần thu nhập ngoài lãi chính (tỷ đồng) – phục vụ nhận xét, số liệu đầy đủ ở việc 7.1", bold=True, size=11)
table(["Ngân hàng / kỳ", "Lãi thuần dịch vụ", "Lãi thuần ngoại hối", "Lãi thuần hoạt động khác / CK đầu tư", "Ghi chú"], [
    ["VCB 9T/2024", "4.213", "3.706", "Khác: 1.087", ""],
    ["VCB 9T/2025", "2.605 (−38,2%)", "4.938 (+33,2%)", "Khác: 2.748 (+152,8%)", "Dịch vụ giảm do phí TTQT và cạnh tranh thẻ"],
    ["VCB 6T/2026", "Tổng TNNL: 10.759 (+47,7%)", "", "", f"TNNL/TOI = 10.759/(36.793+10.759) = {r2(noii_vcb_6t26)}%"],
    ["BIDV 2025", "6.945 (−2%)", "3.805 (−29%)", "CK đầu tư: 2.262 (−54%)", "Thu nhập lãi thuần 63.357 (+9%)"],
], widths=[2.6, 3.4, 3.0, 3.6, 4.4], size=9,
    note="% thay đổi của VCB = (9T/2025 − 9T/2024)/9T/2024. Nguồn: CafeF (11/2025) tổng hợp BCTC hợp nhất Q3/2025 VCB; Tuổi Trẻ (01/2026) cho BIDV; "
         "CafeLand (7/2026) cho VCB 6T/2026.")

para("Nhận xét:", bold=True)
bullet(" Ở cả hai ngân hàng, khối công ty con chỉ chiếm khoảng 2–4% LNTT hợp nhất → thu nhập vẫn phụ thuộc chủ yếu vào thu nhập lãi "
       "của ngân hàng mẹ; hệ thống công ty con chưa phải động lực chính của TNNL.", "Quy mô đóng góp nhỏ:")
bullet(" BIDV có hệ sinh thái tài chính đa dạng hơn (chứng khoán, bảo hiểm phi nhân thọ BIC được hợp nhất, bảo hiểm nhân thọ BIDV MetLife, "
       "AMC, 3 ngân hàng ở nước ngoài). Năm 2025, LNTT khối liên doanh, liên kết của BIDV tăng 315% lên 4.447 tỷ đồng, cho thấy kênh (ii) "
       "đang đóng góp ngày càng lớn vào lợi nhuận ngoài lãi của BIDV.", "BIDV – đa dạng hóa theo chiều rộng:")
bullet(" VCB không sở hữu công ty bảo hiểm mà khai thác bancassurance qua hợp đồng độc quyền 15 năm với FWD (phí trả trước được báo chí ước "
       "khoảng 400 triệu USD, không công bố chính thức) → nguồn phí ổn định, không gánh rủi ro bảo hiểm trên bảng cân đối. Tuy nhiên, khi "
       "thị trường bancassurance và phí TTQT suy giảm, lãi dịch vụ của VCB giảm mạnh (9T/2025 −38,2%), phải bù bằng ngoại hối và thu hồi nợ "
       "(hoạt động khác). VCB đang chủ động mở rộng: tăng vốn VCBS lên 12.500 tỷ đồng và dự kiến lập ngân hàng con tại Trung tâm tài chính quốc tế "
       "(VIFC) – có thể nâng tỷ trọng TNNL từ môi giới, ngân hàng đầu tư trong 2026–2027.", "VCB – tập trung, dựa vào đối tác:")
bullet(" Mizuho (VCB) và Hana Financial (BIDV, đồng thời là cổ đông 35% của BSC) hỗ trợ dịch vụ khách hàng FDI Nhật/Hàn, tài trợ thương mại và "
       "ngoại hối – những mảng tạo TNNL quan trọng.", "Vai trò cổ đông chiến lược:")

# 5. Tác động tới rủi ro
h("5. Tác động tới rủi ro")
table(["Loại rủi ro", "VCB", "BIDV"], [
    ["Rủi ro lây nhiễm/uy tín trong tập đoàn",
     "Thấp – công ty con quy mô nhỏ, đa số sở hữu 100% nên kiểm soát chặt. Riêng VCBNeo (nhận CGBB) là rủi ro lớn: ngân hàng yếu kém, VCB phải hỗ trợ quản trị, vốn, thanh khoản.",
     "Cao hơn – nhiều đơn vị có cổ đông thiểu số và đối tác nước ngoài (BSC, BIC, MetLife, VRB), mạng lưới ở 3 nước; sự cố ở công ty con dễ ảnh hưởng thương hiệu BIDV."],
    ["Rủi ro thị trường (chứng khoán)",
     "Tăng dần khi VCBS tăng vốn gấp 5 lần (12.500 tỷ) – lợi nhuận VCBS sẽ biến động theo thị trường.",
     "BSC (51,97%) và lãi CK đầu tư biến động mạnh (2025: −54%) → TNNL của BIDV kém ổn định hơn."],
    ["Rủi ro bảo hiểm",
     "Không gánh trực tiếp (mô hình phân phối); chỉ có rủi ro tuân thủ/uy tín khi bán bảo hiểm qua ngân hàng.",
     "Gánh rủi ro nhận bảo hiểm của BIC (hợp nhất) và phần vốn tại BIDV MetLife; rủi ro bán chéo, uy tín bancassurance."],
    ["Rủi ro quốc gia, tỷ giá",
     "VCB Lào, VFC (HK), VCBM (Mỹ) – quy mô nhỏ.",
     "BIDC (Campuchia), LVB (Lào), VRB (Nga – chịu tác động lệnh trừng phạt; Moody's rút xếp hạng VRB năm 2022)."],
    ["Rủi ro tín dụng/xử lý nợ",
     "Không có AMC riêng, xử lý nợ tại ngân hàng mẹ.",
     "BAMC (100%) hỗ trợ xử lý, khai thác tài sản bảo đảm → giảm áp lực nợ xấu của ngân hàng mẹ."],
    ["Rủi ro vốn (CAR)",
     "Góp vốn ít, phần lớn 100% → điều chỉnh vốn tự có nhỏ; tuy nhiên tăng vốn VCBS và hỗ trợ VCBNeo sẽ tiêu tốn vốn.",
     "Danh mục góp vốn lớn hơn và Nhà nước chỉ còn 76,73% → dư địa pha loãng tới ngưỡng 65% hẹp dần, phải dựa vào lợi nhuận giữ lại."],
    ["Rủi ro từ cơ cấu sở hữu Nhà nước",
     "74,8% – nhiệm vụ chính sách (CGBB, ổn định lãi suất); tăng vốn bằng phát hành riêng lẻ bị chậm.",
     "76,73% – tương tự; đã giảm dần qua phát hành riêng lẻ, linh hoạt hơn VCB trong tăng vốn."],
], widths=[3.4, 6.8, 6.8], size=9)

# 6. Kết luận
h("6. Kết luận việc 1.3")
para("VCB và BIDV có cơ cấu sở hữu gần như tương đồng (Nhà nước chi phối > 74%, một đối tác chiến lược nước ngoài ~15%) nhưng chiến lược "
     "hệ sinh thái khác nhau. VCB theo mô hình “ngân hàng lõi tập trung”: công ty con ít, sở hữu 100%, không giữ vốn bảo hiểm, khai thác thu nhập "
     "ngoài lãi qua đối tác → rủi ro tập đoàn thấp, nhưng TNNL phụ thuộc vào phí dịch vụ ngân hàng và ngoại hối; điểm rủi ro mới là VCBNeo. "
     "BIDV theo mô hình “tập đoàn tài chính đa ngành”: chứng khoán, bảo hiểm, AMC, ngân hàng ở nước ngoài → nguồn TNNL đa dạng hơn và "
     "đóng góp của liên doanh, liên kết tăng mạnh năm 2025, đổi lại rủi ro thị trường, rủi ro bảo hiểm và rủi ro quốc gia cao hơn. "
     "Kết quả này là đầu vào cho các việc 2.6 (M – Management), 6.2 (CAR hợp nhất) và 7.1 – 7.3 (thu nhập ngoài lãi).")

para("Hạn chế dữ liệu: môi trường làm bài không truy cập trực tiếp được file PDF BCTN/BCTC trên website VCB, BIDV, Vietstock; số liệu được "
     "lấy từ trích đoạn BCTN và báo chí trích BCTC (đã ghi nguồn từng bảng). Các ô có chú thích (ᵃ–ᵉ) và tỷ lệ BIDV MetLife cần nhóm đối chiếu "
     "lại với số trang trong BCTN 2025 và BCTC hợp nhất bán niên 2026 trước khi nộp.", italic=True, size=10)

# 7. Tài liệu tham khảo
h("Tài liệu tham khảo")
refs = [
    "BIDV (2025) BIDV Investor Presentation 3Q2025 Results Update. Hà Nội: Ngân hàng TMCP Đầu tư và Phát triển Việt Nam. Available at: https://bidv.com.vn (Accessed: 17 October 2026).",
    "BIDV (2026a) Báo cáo kết quả hoạt động của Hội đồng quản trị năm 2025 và kế hoạch năm 2026 (trình ĐHĐCĐ thường niên 2026). Hà Nội: BIDV. Available at: https://bidv.com.vn (Accessed: 17 October 2026).",
    "BIDV (2026b) Báo cáo thường niên 2025. Hà Nội: BIDV. Available at: https://static2.vietstock.vn/vietstock/2026/4/23/20260417___bid___annual_report_2025.pdf (Accessed: 17 October 2026).",
    "BNP Paribas (2008) Cardif forms strategic partnership in Vietnam with Vietcombank and SeABank [Press release]. Paris: BNP Paribas. Available at: https://group.bnpparibas (Accessed: 17 October 2026).",
    "CafeF (2025) ‘Hơn 33.000 tỷ đồng lợi nhuận Vietcombank đến từ đâu?’, CafeF, 13 November. Available at: https://cafef.vn (Accessed: 17 October 2026).",
    "CafeLand (2026) ‘Vietcombank lãi hơn 24.000 tỷ đồng sau 6 tháng, nợ xấu tăng nhẹ’, CafeLand.vn, July. Available at: https://cafeland.vn (Accessed: 17 October 2026).",
    "Chính phủ (2014) Nghị định số 01/2014/NĐ-CP về việc nhà đầu tư nước ngoài mua cổ phần của tổ chức tín dụng Việt Nam. Hà Nội.",
    "Ngân hàng Nhà nước Việt Nam (2016) Thông tư số 41/2016/TT-NHNN quy định tỷ lệ an toàn vốn đối với ngân hàng, chi nhánh ngân hàng nước ngoài. Hà Nội.",
    "Ngân hàng Nhà nước Việt Nam (2018) Thông tư số 52/2018/TT-NHNN quy định xếp hạng tổ chức tín dụng, chi nhánh ngân hàng nước ngoài. Hà Nội.",
    "Ngân hàng Nhà nước Việt Nam (2025) Thông tư số 14/2025/TT-NHNN quy định tỷ lệ an toàn vốn đối với ngân hàng thương mại, chi nhánh ngân hàng nước ngoài. Hà Nội.",
    "Quốc hội (2024) Luật Các tổ chức tín dụng số 32/2024/QH15. Hà Nội.",
    "The Investor (2026) ‘Vietnam’s largest bank by assets BIDV appoints new chairman, CEO’, The Investor. Available at: https://theinvestor.vn (Accessed: 17 October 2026).",
    "Tuổi Trẻ (2026) ‘BIDV lãi lớn nhưng nợ xấu khoảng 27.600 tỉ đồng, cụ thể kết quả kinh doanh ra sao?’, Tuổi Trẻ Online, 07 January. Available at: https://tuoitre.vn (Accessed: 17 October 2026).",
    "VDSC – Công ty CP Chứng khoán Rồng Việt (2025) Báo cáo cập nhật doanh nghiệp Vietcombank (VCB), tháng 10/2025. TP.HCM: VDSC. Available at: https://www.vdsc.com.vn (Accessed: 17 October 2026).",
    "Vietcombank (2024) Báo cáo thường niên 2023. Hà Nội: Ngân hàng TMCP Ngoại thương Việt Nam. Available at: https://portal.vietcombank.com.vn (Accessed: 17 October 2026).",
    "Vietcombank (2025) Báo cáo thường niên 2024 – Dấu xanh tự hào. Hà Nội: Vietcombank. Available at: https://www.vietcombank.com.vn (Accessed: 17 October 2026).",
    "Vietcombank (2026) Báo cáo thường niên 2025. Hà Nội: Vietcombank. Available at: https://static2.vietstock.vn/data/HOSE/2025/BCTN/VN/VCB_Baocaothuongnien_2025.pdf (Accessed: 17 October 2026).",
    "VietnamFinance (2026) ‘BIDV được chấp thuận tăng vốn điều lệ lên gần 78.000 tỷ đồng’, VietnamFinance. Available at: https://vietnamfinance.vn (Accessed: 17 October 2026).",
    "VietnamFinance (2025) ‘CB đổi tên thành Ngân hàng Ngoại thương Công nghệ số – VCBNeo’, VietnamFinance. Available at: https://vietnamfinance.vn (Accessed: 17 October 2026).",
    "Vietnambiz (2026) ‘BIDV hoàn tất chào bán riêng lẻ 258 triệu cổ phiếu với giá 38.900 đồng/cp’, Vietnambiz, March. Available at: https://vietnambiz.vn (Accessed: 17 October 2026).",
    "Vietnam News (2022) ‘Hana Financial acquires 35 per cent stake in BIDV Securities’, Vietnam News. Available at: https://vietnamnews.vn (Accessed: 17 October 2026).",
    "VietnamPlus (2025) ‘Vietcombank chia cổ tức 49,5% bằng cổ phiếu, vốn điều lệ tăng lên 83.557 tỷ đồng’, VietnamPlus. Available at: https://www.vietnamplus.vn (Accessed: 17 October 2026).",
    "Vietstock (2026) Danh sách công ty con, liên doanh, liên kết – BID. Available at: https://finance.vietstock.vn/BID/cong-ty-con-lien-doanh-lien-ket.htm (Accessed: 17 October 2026).",
]
for r_ in sorted(refs):
    p = doc.add_paragraph(r_)
    p.paragraph_format.left_indent = Cm(1)
    p.paragraph_format.first_line_indent = Cm(-1)
    p.paragraph_format.space_after = Pt(3)
    for run in p.runs:
        run.font.size = Pt(10.5)

doc.save(os.path.join(OUT, "1.3_MinhAnh_Co_cau_so_huu_va_cong_ty_con_VCB_BIDV.docx"))

# ---------------------------------------------------------------- Excel (có công thức để gộp vào T.1)
wb = Workbook()
bold = Font(bold=True)
fill = PatternFill("solid", fgColor="D9E2F3")
thin = Side(style="thin", color="999999")
box = Border(left=thin, right=thin, top=thin, bottom=thin)


def ghi(ws, r0, hdr, rows):
    for j, v in enumerate(hdr, 1):
        c = ws.cell(r0, j, v)
        c.font, c.fill, c.border = bold, fill, box
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i, row in enumerate(rows, r0 + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(i, j, v)
            c.border = box
            c.alignment = Alignment(wrap_text=True, vertical="top")


ws = wb.active
ws.title = "1.3_CoCauSoHuu"
ws["A1"] = "Bảng 1 – Cơ cấu sở hữu VCB và BIDV (đơn vị vốn: triệu VND)"
ws["A1"].font = Font(bold=True, size=12)
ghi(ws, 3, ["Thời điểm", "Ngân hàng", "Vốn điều lệ (triệu VND)", "Nhà nước", "CĐ chiến lược NN", "Cổ đông khác", "Nguồn/ghi chú"], [
    ["31/12/2023", "VCB", 55890913, 0.748, 0.15, "=1-D4-E4", "BCTN VCB 2023"],
    ["31/12/2023", "BIDV", 57004000, 0.8099, 0.15, "=1-D5-E5", "Làm tròn tỷ"],
    ["31/12/2024", "VCB", 55890913, 0.748, 0.15, "=1-D6-E6", "BCTN VCB 2024"],
    ["31/12/2024", "BIDV", 68975000, 0.8099, 0.15, "=1-D7-E7", "Sau cổ tức CP 21%"],
    ["31/12/2025", "VCB", "=ROUND(55890912.62*1.495,0)", 0.748, 0.15, "=1-D8-E8", "Cổ tức CP 49,5%"],
    ["31/12/2025", "BIDV", 70213600, 0.7956, 0.15, "=1-D9-E9", "IR 3Q2025"],
    ["30/6/2026", "VCB", "=C8", 0.748, 0.15, "=1-D10-E10", "Chưa có thay đổi công bố"],
    ["30/6/2026", "BIDV", 72800700, "='1.3_KiemChung'!C9", "='1.3_KiemChung'!C10", "=1-D11-E11", "Hana: ước tính"],
])
for r in range(4, 12):
    ws.cell(r, 3).number_format = "#,##0"
    for c in (4, 5, 6):
        ws.cell(r, c).number_format = "0.00%"
for col, w in zip("ABCDEFG", [12, 10, 20, 11, 14, 12, 26]):
    ws.column_dimensions[col].width = w

ws2 = wb.create_sheet("1.3_KiemChung")
ws2["A1"] = "Bảng 2 – Kiểm chứng tỷ lệ sở hữu Nhà nước tại BIDV (CP: triệu cổ phiếu)"
ws2["A1"].font = Font(bold=True, size=12)
ghi(ws2, 3, ["Bước", "Diễn giải", "Giá trị"], [
    ["(1)", "Tổng CP cuối 2024 = 68.975 tỷ / 10.000 đ", 6897.50],
    ["(2)", "CP Nhà nước = 80,99% × (1)", "=0.8099*C4"],
    ["(3)", "Tổng CP sau riêng lẻ 2025", 7021.36],
    ["(4)", "Tỷ lệ NN cuối 2025 = (2)/(3)", "=C5/C6"],
    ["(5)", "Tổng CP sau riêng lẻ 3/2026", 7280.07],
    ["(6)", "Tỷ lệ NN 30/6/2026 = (2)/(5)", "=C5/C8"],
    ["(7)", "KEB Hana ước tính = 15% × (3)/(5)", "=0.15*C6/C8"],
])
for r in (7, 9, 10):
    ws2.cell(r, 3).number_format = "0.00%"
ws2.column_dimensions["B"].width = 42
ws2.column_dimensions["C"].width = 14

ws3 = wb.create_sheet("1.3_CongTyCon")
ghi(ws3, 1, ["Ngân hàng", "Đơn vị", "Lĩnh vực", "Tỷ lệ sở hữu trực tiếp", "Phân loại", "Kênh tác động TNNL"], [
    ["VCB", "VCBNeo (CBBank cũ)", "Ngân hàng", 1.00, "Công ty con", "Hợp nhất; nhận CGBB 10/2024"],
    ["VCB", "VCBS", "Chứng khoán", 1.00, "Công ty con", "Phí môi giới, lãi CK kinh doanh"],
    ["VCB", "VCBL", "Cho thuê tài chính", 1.00, "Công ty con", "Chủ yếu thu nhập lãi"],
    ["VCB", "VCB Lào", "Ngân hàng (Lào)", 1.00, "Công ty con", "Hợp nhất"],
    ["VCB", "VFC Hồng Kông", "Tài chính", 1.00, "Công ty con", "Hợp nhất"],
    ["VCB", "VCBM (Hoa Kỳ)", "Chuyển tiền", 0.875, "Công ty con", "Phí kiều hối"],
    ["VCB", "VCBR", "Kiều hối", 1.00, "Công ty con", "Phí kiều hối"],
    ["VCB", "VCBT – Cao ốc VCB 198", "BĐS cho thuê", 0.70, "Công ty con", "Thu nhập khác"],
    ["VCB", "VCBF", "Quản lý quỹ", 0.51, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
    ["VCB", "VBB – VCB-Bonday-Bến Thành", "BĐS", 0.52, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
    ["VCB", "VCBB – VCB-Bonday", "BĐS", 0.16, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
    ["BIDV", "BSC (BSI)", "Chứng khoán", 0.5197, "Công ty con", "Phí môi giới, lãi CK"],
    ["BIDV", "BIC", "Bảo hiểm phi nhân thọ", 0.51, "Công ty con", "Kết quả KD bảo hiểm hợp nhất"],
    ["BIDV", "BAMC", "Quản lý nợ & khai thác TS", 1.00, "Công ty con", "Thu hồi nợ, dịch vụ"],
    ["BIDV", "BIDC (Campuchia)", "Ngân hàng", 0.985, "Công ty con", "Hợp nhất"],
    ["BIDV", "LVB (Lào)", "Ngân hàng", 0.65, "Công ty con", "Hợp nhất"],
    ["BIDV", "BIDV MetLife", "Bảo hiểm nhân thọ", 0.35, "Liên doanh", "Lãi góp vốn + hoa hồng bancassurance"],
    ["BIDV", "VRB (Việt-Nga)", "Ngân hàng", 0.495, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
    ["BIDV", "BSL – BIDV-SuMi TRUST", "Cho thuê tài chính", 0.50, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
    ["BIDV", "Liên doanh Tháp BIDV", "BĐS", 0.55, "Liên doanh", "Lãi góp vốn (PP VCSH)"],
])
for r in range(2, 22):
    ws3.cell(r, 4).number_format = "0.00%"
for col, w in zip("ABCDEF", [10, 30, 24, 14, 13, 36]):
    ws3.column_dimensions[col].width = w

ws4 = wb.create_sheet("1.3_DongGop")
ghi(ws4, 1, ["Chỉ tiêu (tỷ đồng)", "VCB 2024", "BIDV 2024", "BIDV 2025"], [
    ["LNTT công ty con (Σ)", "=633.8+165+80.54", 1253, 1533],
    ["LNTT hợp nhất", 42236, 31985, 37788],
    ["Tỷ trọng", "=B2/B3", "=C2/C3", "=D2/D3"],
    ["LNTT liên doanh, liên kết", "=220.75+81.35+53.12", 1362, 4447],
])
for c in "BCD":
    ws4[f"{c}4"].number_format = "0.00%"
ws4.column_dimensions["A"].width = 28

wb.save(os.path.join(OUT, "1.3_MinhAnh_Bang_co_cau_so_huu.xlsx"))
print("NN 2025:", round(nn_bidv_2025, 2), "NN 2026:", round(nn_bidv_2026, 2), "Hana:", round(hana_2026, 2),
      "VCB con:", round(ty_le_con_vcb_2024, 2), "BIDV:", round(ty_le_con_bidv_2024, 2), round(ty_le_con_bidv_2025, 2),
      "NoII:", round(noii_vcb_6t26, 2))
