"""Vẽ sơ đồ hệ thống công ty con, liên doanh, liên kết của VCB và BIDV (việc 1.3)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams["font.family"] = "DejaVu Sans"
OUT = os.path.join(os.path.dirname(__file__), "..")

# Màu theo lĩnh vực
MAU = {
    "ngân hàng": "#cfe2f3",
    "chứng khoán/quỹ": "#d9ead3",
    "bảo hiểm": "#fce5cd",
    "quản lý nợ/cho thuê": "#ead1dc",
    "bất động sản/khác": "#eeeeee",
}


def hop(ax, x, y, w, h, text, mau, net="-", vien="#333333", fs=8.2, dam=False):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h,
                                boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=mau, ec=vien, lw=1.2, ls=net))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs,
            fontweight="bold" if dam else "normal", wrap=True)


def noi(ax, x1, y1, x2, y2, net="-"):
    ym = (y1 + y2) / 2
    ax.plot([x1, x1, x2, x2], [y1, ym, ym, y2], color="#555555", lw=1, ls=net)


def ve(ten_file, tieu_de, me, co_dong, nhom_con, nhom_lk, doi_tac, ghi_chu):
    fig, ax = plt.subplots(figsize=(15, 9.2))
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 9.2)
    ax.axis("off")
    ax.text(7.5, 8.95, tieu_de, ha="center", fontsize=13, fontweight="bold")

    # Cổ đông
    hop(ax, 7.5, 8.25, 9.0, 0.55, co_dong, "#fff2cc", fs=9)
    noi(ax, 7.5, 7.97, 7.5, 7.55)
    # Ngân hàng mẹ
    hop(ax, 7.5, 7.25, 4.2, 0.6, me, "#9fc5e8", fs=10.5, dam=True)

    # Hai nhánh
    xc, xl = 4.6, 12.0
    noi(ax, 7.5, 6.95, xc, 6.55)
    noi(ax, 7.5, 6.95, xl, 6.55)
    hop(ax, xc, 6.3, 5.4, 0.45, "CÔNG TY CON (hợp nhất toàn bộ)", "#ffffff", fs=9.5, dam=True)
    hop(ax, xl, 6.3, 4.6, 0.45, "LIÊN DOANH / LIÊN KẾT (PP vốn chủ sở hữu)",
        "#ffffff", fs=9.2, dam=True)

    # Công ty con: lưới 2 cột
    cot = [xc - 2.0, xc + 2.0]
    # trục dọc nằm giữa hai cột, nhánh ngang nối vào mép hộp
    y_cuoi = 5.45 - ((len(nhom_con) - 1) // 2) * 0.95
    ax.plot([xc, xc], [6.07, y_cuoi], color="#555555", lw=1)
    for i, (txt, linh_vuc) in enumerate(nhom_con):
        x = cot[i % 2]
        y = 5.45 - (i // 2) * 0.95
        mep = x + 1.85 if i % 2 == 0 else x - 1.85
        ax.plot([xc, mep], [y, y], color="#555555", lw=1)
        hop(ax, x, y, 3.7, 0.75, txt, MAU[linh_vuc])

    # trục dọc bên trái cột liên doanh/liên kết
    xt = xl - 2.35
    y_cuoi = 5.45 - (len(nhom_lk) - 1) * 0.95
    ax.plot([xl, xl, xt, xt], [6.07, 5.95, 5.95, y_cuoi], color="#555555", lw=1)
    for i, (txt, linh_vuc) in enumerate(nhom_lk):
        y = 5.45 - i * 0.95
        ax.plot([xt, xl - 2.1], [y, y], color="#555555", lw=1)
        hop(ax, xl, y, 4.2, 0.75, txt, MAU[linh_vuc])

    # Đối tác phân phối (không sở hữu)
    if doi_tac:
        y = 5.45 - len(nhom_lk) * 0.95
        hop(ax, xl, y, 4.2, 0.75, doi_tac, "#ffffff", net="--", vien="#999999")

    # Chú giải
    lx = 0.3
    for j, (k, v) in enumerate(MAU.items()):
        ax.add_patch(FancyBboxPatch((lx + j * 2.95, 0.75), 0.35, 0.25,
                                    boxstyle="round,pad=0.01", fc=v, ec="#333333"))
        ax.text(lx + j * 2.95 + 0.45, 0.87, k, va="center", fontsize=8.5)
    ax.text(0.3, 0.1, ghi_chu, fontsize=7.6, color="#444444")

    fig.savefig(os.path.join(OUT, ten_file), dpi=180, bbox_inches="tight")
    plt.close(fig)


ve("so_do_cong_ty_con_VCB.png",
   "SƠ ĐỒ HỆ THỐNG CÔNG TY CON, LIÊN DOANH, LIÊN KẾT – VIETCOMBANK (VCB)",
   "VIETCOMBANK (VCB)\nNgân hàng mẹ",
   "Nhà nước (NHNN đại diện) 74,8%   |   Mizuho Bank (Nhật Bản) 15,0%   |   Cổ đông khác 10,2%",
   [
       ("VCBNeo – NHTM TNHH MTV Ngoại thương\nCông nghệ số (CBBank cũ) – 100%\n(nhận chuyển giao bắt buộc 10/2024)", "ngân hàng"),
       ("VCBS – Công ty TNHH Chứng khoán\nVietcombank – 100%", "chứng khoán/quỹ"),
       ("VCBL – Công ty TNHH Cho thuê\ntài chính Vietcombank – 100%", "quản lý nợ/cho thuê"),
       ("VCB Lào – Ngân hàng con tại Lào\n– 100%", "ngân hàng"),
       ("VFC – Công ty Tài chính Việt Nam\ntại Hồng Kông – 100%", "ngân hàng"),
       ("VCBM – Công ty chuyển tiền\nVietcombank (Hoa Kỳ) – 87,5%", "bất động sản/khác"),
       ("VCBR – Công ty TNHH Kiều hối\nVietcombank – 100%", "bất động sản/khác"),
       ("VCBT – Công ty TNHH Cao ốc\nVietcombank 198 – 70%", "bất động sản/khác"),
   ],
   [
       ("VCBF – Công ty Liên doanh Quản lý\nQuỹ Đầu tư Chứng khoán Vietcombank – 51%", "chứng khoán/quỹ"),
       ("VBB – Công ty Liên doanh TNHH\nVietcombank-Bonday-Bến Thành – 52%", "bất động sản/khác"),
       ("VCBB – Công ty Liên doanh TNHH\nVietcombank-Bonday – 16%", "bất động sản/khác"),
   ],
   "Đối tác bancassurance (KHÔNG sở hữu vốn):\nFWD Việt Nam – độc quyền 15 năm (từ 2020)",
   "Ghi chú: tỷ lệ là sở hữu trực tiếp của VCB theo BCTN 2024–2025 và báo cáo phân tích VDSC (10/2025). VCB không còn sở hữu công ty bảo hiểm "
   "(đã thoái vốn VCLI – Vietcombank-Cardif cho FWD, 2019–2020).\nVCBF, VBB dù tỷ lệ >50% vẫn được VCB phân loại là liên doanh (đồng kiểm soát theo hợp đồng). "
   "Tỷ lệ cổ đông tại 31/12/2025; ĐHĐCĐ 2026 đã duyệt lập thêm ngân hàng con tại VIFC (vốn 3.000 tỷ đ).")

ve("so_do_cong_ty_con_BIDV.png",
   "SƠ ĐỒ HỆ THỐNG CÔNG TY CON, LIÊN DOANH, LIÊN KẾT – BIDV",
   "BIDV\nNgân hàng mẹ",
   "Nhà nước (NHNN đại diện) 76,73%   |   KEB Hana Bank (Hàn Quốc) ~14,5%*   |   SCIC 1,77%   |   Cổ đông khác",
   [
       ("BSC (HOSE: BSI) – CTCP Chứng khoán\nBIDV – 51,97% (Hana Securities 35%)", "chứng khoán/quỹ"),
       ("BIC – Tổng CTCP Bảo hiểm BIDV\n(phi nhân thọ) – 51,0%", "bảo hiểm"),
       ("BAMC – Công ty TNHH Quản lý nợ và\nKhai thác tài sản BIDV – 100%", "quản lý nợ/cho thuê"),
       ("BIDC – Ngân hàng Đầu tư và Phát triển\nCampuchia – 98,5%", "ngân hàng"),
       ("LVB – Ngân hàng Liên doanh\nLào-Việt – 65%", "ngân hàng"),
       ("(gián tiếp qua BIC) LVI – BH Lào-Việt,\nCVI – BH Campuchia-Việt Nam – BIC 65%", "bảo hiểm"),
   ],
   [
       ("BIDV MetLife – BH nhân thọ\nBIDV ~35% trực tiếp (+5% qua BIC)", "bảo hiểm"),
       ("VRB – Ngân hàng Liên doanh Việt-Nga\n– 49,5% (đối tác VTB 49,5%)", "ngân hàng"),
       ("BSL – Công ty Cho thuê tài chính\nBIDV-SuMi TRUST – 50%", "quản lý nợ/cho thuê"),
       ("Công ty Liên doanh Tháp BIDV\n– 55%", "bất động sản/khác"),
   ],
   None,
   "Ghi chú: tỷ lệ sở hữu theo danh sách công ty con, liên doanh, liên kết của BIDV tại 31/12/2025 (Vietstock) và BCTN; cổ đông tại 30/6/2026 (sau chào bán riêng lẻ 3/2026).\n"
   "* KEB Hana: ước tính = 15% × 7.021,36 tr CP / 7.280,07 tr CP (giả định không mua thêm trong đợt 3/2026) – cần đối chiếu Báo cáo quản trị 6T/2026. "
   "BIDV MetLife: các nguồn ghi 35%–37,25%.")
print("ok")
