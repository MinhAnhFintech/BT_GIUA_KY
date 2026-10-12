# Khả dụng dữ liệu & chỉ tiêu FA

Sinh bởi `python -m scripts.data_availability --as-of 2026-10-10` lúc 2026-10-12 14:31 UTC từ DB nghiên cứu thật (nguồn `vnstock/VCI`), config `4116f37eac8f` (sector-metrics-2.4.1).

Trạng thái **khả dụng** do chính code chấm điểm (`compute_fa_inputs`) quyết định: chỉ tiêu không khả dụng ở đây không bao giờ vào điểm. Không có chỉ tiêu nào được điền 0.

## 1. Bộ chỉ tiêu tĩnh theo ngành

* Nhóm ≥ 5 mã có giá trị: điểm = phân vị trong ngành (chỉ ngân hàng, 13 mã).
* Nhóm nhỏ hơn: 50% ngưỡng tuyệt đối (cắt hai đầu = winsorize) + 50% phân vị so với 12–20 quý trước của chính công ty; thiếu lịch sử → chỉ tiêu thiếu (không tự chuyển sang chỉ dùng ngưỡng); cờ `LOW_CONFIDENCE`.
* `vci` = tỷ số VCI tính sẵn (TTM); `tự tính` = hệ thống tính theo công thức. Bội số định giá luôn tự tính từ giá ngày as_of vì VCI định giá kỳ mới nhất theo giá ngày tải (30/30 mã: vốn hóa = giá 09/10/2026 × số CP) → dùng số VCI sẽ là look-ahead trong backtest.

### Bộ `banking` (ngành: banking)

Bộ chỉ tiêu ngân hàng theo đề bài (9 chỉ tiêu), đủ cả 9 trên nguồn VCI (13/13 mã).

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| roe | 0.15 | cao tốt | 0.05–0.25 ratio | [-1.0, 1.0] | VCI | VCI ROE TTM = LNST 4 quý / vốn chủ bình quân | ROE dưới 5% thấp hơn lãi suất tiền gửi; trên 25% thuộc nhóm cao nhất VN30 lịch sử |
| roa | 0.10 | cao tốt | 0.005–0.025 ratio | [-0.2, 0.2] | VCI | VCI ROA TTM = LNST 4 quý / tổng tài sản bình quân | ROA ngân hàng 0,5% là yếu, 2,5% là nhóm dẫn đầu |
| nim | 0.12 | cao tốt | 0.02–0.05 ratio | [0.0, 0.2] | VCI | VCI NIM TTM = thu nhập lãi thuần 4 quý / tài sản sinh lãi bình quân | NIM ngân hàng VN thường 2-5% |
| npl | 0.12 | thấp tốt | 0.01–0.04 ratio | [0.0, 0.5] | VCI | VCI NPL = nợ nhóm 3-5 / dư nợ cho vay | 3% là ngưỡng an toàn NHNN thường nhắc; trên 4% là căng thẳng |
| npl_coverage | 0.10 | cao tốt | 0.5–2 multiple | [0.0, 20.0] | VCI | |VCI dự phòng rủi ro cho vay / nợ xấu| (VCI lưu số âm) | bao phủ 100% là đủ dự phòng cho nợ xấu; 200% là đệm dày |
| casa | 0.10 | cao tốt | 0.05–0.4 ratio | [0.0, 1.0] | VCI | VCI CASA = tiền gửi không kỳ hạn / tổng tiền gửi khách hàng | CASA 40% thuộc nhóm chi phí vốn thấp nhất ngành |
| cir | 0.08 | thấp tốt | 0.25–0.55 ratio | [0.0, 2.0] | tự tính | |chi phí hoạt động 4 quý| / tổng thu nhập hoạt động 4 quý (BCTC ngân hàng; dòng chi phí mang dấu âm) | CIR 25% là hiệu quả rất cao; trên 55% là kém hiệu quả |
| loan_growth | 0.08 | cao tốt | 0–0.2 ratio | [-0.5, 2.0] | tự tính | dư nợ cho vay khách hàng (gộp nếu có) quý t / cùng quý năm trước - 1. Không dùng VCI Loans Growth (%) vì đó là tăng trưởng so với quý trước (đã kiểm trên dữ liệu thật; số liệu trong docs/EVIDENCE_VCI.md, không commit) | hạn mức tín dụng NHNN giao thường 12-16%/năm; 20% là tăng nhanh |
| pb | 0.15 | thấp tốt | 0.6–2.5 multiple | [0.0, 50.0] | tự tính | giá đóng cửa ngày as_of x số CP / (vốn chủ - lợi ích CĐ không kiểm soát) quý gần nhất | P/B dưới 0,8 là chiết khấu sâu so với sổ sách; trên 3 là định giá cao với VN30 |

### Bộ `securities` (ngành: securities)

Bộ chứng khoán theo đề bài trừ CIR: nguồn VCI trả 0.0 (giá trị giữ chỗ) cho CIR của công ty chứng khoán ở 2/2 mã, và chi phí hoạt động theo Thông tư 334 không tách được thành mẫu số so sánh được với ngân hàng, nên hệ thống không tự tính.
* **Loại `cir`**: Nguồn không cung cấp (0/2 mã), không tự tính được nhất quán

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| roe | 0.25 | cao tốt | 0.03–0.2 ratio | [-1.0, 1.0] | VCI | VCI ROE TTM = LNST 4 quý / vốn chủ bình quân | ROE CTCK dưới 3% là yếu; 20% thuộc nhóm cao nhất ngành |
| brokerage_revenue_yoy | 0.20 | cao tốt | -0.3–0.4 ratio | [-1.0, 20.0] | tự tính | (doanh thu môi giới quý t / cùng quý năm trước) - 1 | doanh thu môi giới theo thanh khoản thị trường, dao động mạnh nên khoảng rộng |
| margin_equity | 0.15 | thấp tốt | 0.5–2 multiple | [0.0, 10.0] | tự tính | dư nợ cho vay ký quỹ và ứng trước / vốn chủ sở hữu | quy định cho vay margin tối đa 2 lần vốn chủ; gần 2 lần là rủi ro cao |
| fvtpl_profit_yoy | 0.15 | cao tốt | -0.5–0.5 ratio | [-50.0, 50.0] | tự tính | (lãi FVTPL + lỗ FVTPL) quý t so với cùng quý năm trước | lãi đầu tư tự doanh biến động rất mạnh nên khoảng rộng (-50% đến +50%) |
| pb | 0.25 | thấp tốt | 0.8–2.5 multiple | [0.0, 50.0] | tự tính | giá đóng cửa ngày as_of x số CP / (vốn chủ - lợi ích CĐ không kiểm soát) quý gần nhất | P/B dưới 0,8 là chiết khấu sâu so với sổ sách; trên 3 là định giá cao với VN30 |

### Bộ `retail` (ngành: retail)

Bộ bán lẻ theo đề bài (6 chỉ tiêu).

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| revenue_yoy | 0.20 | cao tốt | -0.1–0.3 ratio | [-1.0, 10.0] | tự tính | (doanh thu quý t / doanh thu cùng quý năm trước) - 1 | -10% là suy giảm rõ; +30% là tăng trưởng mạnh với doanh nghiệp vốn hóa lớn |
| profit_yoy | 0.20 | cao tốt | -0.2–0.4 ratio | [-20.0, 50.0] | tự tính | (LNST quý t - LNST cùng quý năm trước) / |LNST cùng quý năm trước| | lợi nhuận biến động mạnh hơn doanh thu nên khoảng rộng hơn (-20% đến +40%) |
| gross_margin | 0.15 | cao tốt | 0.1–0.3 ratio | [-1.0, 1.0] | tự tính | 1 - |giá vốn| / doanh thu thuần, quý gần nhất | bán lẻ điện máy/thực phẩm biên gộp 10-30% |
| inventory_turnover | 0.15 | cao tốt | 2–8 multiple | [0.0, 100.0] | tự tính | giá vốn 4 quý / tồn kho bình quân (đầu và cuối 12 tháng) | quay vòng 2 lần/năm là chậm; 8 lần/năm là nhanh với bán lẻ |
| cash_cycle | 0.10 | thấp tốt | 0–90 days | [-365.0, 730.0] | VCI | VCI chu kỳ tiền mặt = DIO + DSO - DPO (ngày) | dưới 0 ngày là nhà cung cấp tài trợ vốn lưu động; 90 ngày là chậm |
| pe | 0.20 | thấp tốt | 8–25 multiple | [0.0, 500.0] | tự tính | giá đóng cửa ngày as_of x số CP / LNST cổ đông công ty mẹ 4 quý gần nhất (P/E âm = không khả dụng) | P/E 8 tương ứng lợi suất thu nhập 12,5%; 25 là vùng định giá tăng trưởng cao |

### Bộ `steel` (ngành: steel)

Bộ thép theo đề bài; chỉ tiêu "tồn kho" dùng số ngày tồn kho (VCI DIO) vì giá trị tồn kho tuyệt đối không so sánh được theo thời gian.

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| gross_margin | 0.25 | cao tốt | 0.05–0.25 ratio | [-1.0, 1.0] | tự tính | 1 - |giá vốn| / doanh thu thuần, quý gần nhất | biên gộp thép 5% là đáy chu kỳ, 25% là đỉnh chu kỳ |
| net_debt_ebitda | 0.25 | thấp tốt | 0–4 multiple | [-20.0, 50.0] | tự tính | (vay ngắn hạn + vay dài hạn - tiền) / EBITDA 4 quý của VCI | dưới 0 là tiền ròng; trên 4 lần là đòn bẩy cao theo thông lệ tín dụng |
| inventory_days | 0.15 | thấp tốt | 60–180 days | [0.0, 1000.0] | VCI | VCI số ngày tồn kho = tồn kho bình quân / giá vốn x 365 | thép tồn kho 60 ngày là gọn; 180 ngày là tồn kho nặng |
| ev_ebitda | 0.15 | thấp tốt | 4–12 multiple | [0.0, 200.0] | tự tính | (giá as_of x số CP + vay - tiền) / EBITDA 4 quý (EBITDA âm = không khả dụng) | EV/EBITDA 4 là rẻ với ngành chu kỳ; 12 là đắt |
| pb | 0.20 | thấp tốt | 0.8–2.5 multiple | [0.0, 50.0] | tự tính | giá đóng cửa ngày as_of x số CP / (vốn chủ - lợi ích CĐ không kiểm soát) quý gần nhất | P/B dưới 0,8 là chiết khấu sâu so với sổ sách; trên 3 là định giá cao với VN30 |

### Bộ `tech_consumer` (ngành: technology, consumer_staples)

Bộ công nghệ/tiêu dùng theo đề bài (4 chỉ tiêu).

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| eps_yoy | 0.30 | cao tốt | -0.1–0.3 ratio | [-20.0, 50.0] | tự tính | (EPS cơ bản quý t - cùng quý năm trước) / |EPS cùng quý năm trước| | EPS tăng 30%/năm là tăng trưởng mạnh; giảm 10% là suy giảm rõ |
| net_margin | 0.20 | cao tốt | 0.03–0.25 ratio | [-2.0, 1.0] | tự tính | LNST quý gần nhất / doanh thu thuần cùng quý | biên ròng 2% là mức hòa vốn kinh tế phổ biến; 20% là nhóm biên cao |
| roe | 0.25 | cao tốt | 0.05–0.3 ratio | [-1.0, 1.0] | VCI | VCI ROE TTM = LNST 4 quý / vốn chủ bình quân | ROE dưới 5% thấp hơn lãi suất tiền gửi; trên 25% thuộc nhóm cao nhất VN30 lịch sử |
| pe_relative_history | 0.25 | thấp tốt | 0.7–1.5 multiple | [0.0, 20.0] | tự tính | P/E ngày as_of / trung vị P/E tại các cuối quý trong 12-20 quý trước (cần >= 12 quý P/E dương) | thấp hơn 30% so với trung vị lịch sử là rẻ; cao hơn 50% là đắt |

### Bộ `general` (ngành: real_estate, oil_gas, general)

Bộ chung cho ngành chưa có bộ riêng trong đề bài (bất động sản, lọc dầu, khí, cao su, hàng không); gắn cờ độ tin cậy thấp.

| Chỉ tiêu | Trọng số | Chiều | Ngưỡng (thấp–cao) | Khoảng hợp lý | Nguồn | Công thức | Căn cứ ngưỡng |
|---|---|---|---|---|---|---|---|
| revenue_yoy | 0.20 | cao tốt | -0.1–0.3 ratio | [-1.0, 10.0] | tự tính | (doanh thu quý t / doanh thu cùng quý năm trước) - 1 | -10% là suy giảm rõ; +30% là tăng trưởng mạnh với doanh nghiệp vốn hóa lớn |
| profit_yoy | 0.20 | cao tốt | -0.2–0.4 ratio | [-20.0, 50.0] | tự tính | (LNST quý t - LNST cùng quý năm trước) / |LNST cùng quý năm trước| | lợi nhuận biến động mạnh hơn doanh thu nên khoảng rộng hơn (-20% đến +40%) |
| roe | 0.25 | cao tốt | 0.05–0.25 ratio | [-1.0, 1.0] | VCI | VCI ROE TTM = LNST 4 quý / vốn chủ bình quân | ROE dưới 5% thấp hơn lãi suất tiền gửi; trên 25% thuộc nhóm cao nhất VN30 lịch sử |
| net_margin | 0.15 | cao tốt | 0.02–0.2 ratio | [-2.0, 1.0] | tự tính | LNST quý gần nhất / doanh thu thuần cùng quý | biên ròng 2% là mức hòa vốn kinh tế phổ biến; 20% là nhóm biên cao |
| pb | 0.20 | thấp tốt | 0.8–3 multiple | [0.0, 50.0] | tự tính | giá đóng cửa ngày as_of x số CP / (vốn chủ - lợi ích CĐ không kiểm soát) quý gần nhất | P/B dưới 0,8 là chiết khấu sâu so với sổ sách; trên 3 là định giá cao với VN30 |

## 2. Khả dụng theo ngành và độ sâu lịch sử

Ô do `score_fa_group` quyết định: `✓ pv/k` = chấm phân vị trong k mã cùng ngành; `✓ n` = khả dụng với n quý lịch sử riêng của công ty; `✗` = thiếu (lý do bên dưới).

### `banking`

| Mã | Quý BCTC | roe | roa | nim | npl | npl_coverage | casa | cir | loan_growth | pb |
|---|---|---|---|---|---|---|---|---|---|---|
| ACB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| BID | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| CTG | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| HDB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| LPB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| MBB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| SHB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| SSB | 21 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| STB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| TCB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| VCB | 28 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| VIB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |
| VPB | 24 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 | ✓ pv/13 |

### `general`

| Mã | Quý BCTC | revenue_yoy | profit_yoy | roe | net_margin | pb |
|---|---|---|---|---|---|---|
| BSR | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ 15 |
| GAS | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ 15 |
| GVR | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ 15 |
| VHM | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ 15 |
| VIC | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ 15 |
| VJC | 24 | ✓ 19 | ✓ 16 | ✓ 20 | ✓ 20 | ✓ 15 |
| VPL | 4 | ✗ [VPL.revenue_yoy] | ✗ [VPL.profit_yoy] | ✗ [VPL.roe] | ✗ [VPL.net_margin] | ✗ [VPL.pb] |
| VRE | 24 | ✓ 19 | ✓ 19 | ✓ 20 | ✓ 19 | ✓ 15 |

### `tech_consumer`

| Mã | Quý BCTC | eps_yoy | net_margin | roe | pe_relative_history |
|---|---|---|---|---|---|
| FPT | 28 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ (so lịch sử P/E ≥ 12 quý) |
| MCH | 24 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ (so lịch sử P/E ≥ 12 quý) |
| MSN | 24 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ (so lịch sử P/E ≥ 12 quý) |
| SAB | 24 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ (so lịch sử P/E ≥ 12 quý) |
| VNM | 28 | ✓ 19 | ✓ 20 | ✓ 20 | ✓ (so lịch sử P/E ≥ 12 quý) |

### `steel`

| Mã | Quý BCTC | gross_margin | net_debt_ebitda | inventory_days | ev_ebitda | pb |
|---|---|---|---|---|---|---|
| HPG | 28 | ✓ 20 | ✓ 20 | ✓ 20 | ✓ 15 | ✓ 15 |

### `retail`

| Mã | Quý BCTC | revenue_yoy | profit_yoy | gross_margin | inventory_turnover | cash_cycle | pe |
|---|---|---|---|---|---|---|---|
| MWG | 28 | ✓ 19 | ✓ 18 | ✓ 20 | ✓ 19 | ✓ 20 | ✓ 15 |

### `securities`

| Mã | Quý BCTC | roe | brokerage_revenue_yoy | margin_equity | fvtpl_profit_yoy | pb |
|---|---|---|---|---|---|---|
| SSI | 28 | ✓ 20 | ✓ 19 | ✓ 20 | ✓ 19 | ✓ 15 |
| TCX | 3 | ✗ [TCX.roe] | ✗ [TCX.brokerage_revenue_yoy] | ✗ [TCX.margin_equity] | ✗ [TCX.fvtpl_profit_yoy] | ✗ [TCX.pb] |

Lý do thiếu:

* `TCX.brokerage_revenue_yoy`: HISTORY_SHORT: 2/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `TCX.fvtpl_profit_yoy`: HISTORY_SHORT: 2/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `TCX.margin_equity`: HISTORY_SHORT: 2/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `TCX.pb`: HISTORY_SHORT: 2/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `TCX.roe`: HISTORY_SHORT: 2/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `VPL.net_margin`: HISTORY_SHORT: 3/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `VPL.pb`: HISTORY_SHORT: 3/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `VPL.profit_yoy`: HISTORY_SHORT: 3/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `VPL.revenue_yoy`: HISTORY_SHORT: 3/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)
* `VPL.roe`: HISTORY_SHORT: 3/12 quý lịch sử (nhóm ngành < 5 mã cần so với lịch sử công ty)

## 3–4. Đối chiếu NIM/CIR ngân hàng và định giá với VCI

Bảng số liệu (giá trị VCI và giá trị tự tính) nằm ở `docs/DATA_AVAILABILITY_VALUES.md`, không commit vì chưa xác nhận quyền phân phối lại dữ liệu VCI. Tái tạo: `python -m scripts.data_availability --as-of 2026-10-10`.


## 5. Kiểm tra giá (giai đoạn 1, A1–A2)

* (a) Đơn vị: giá lưu × {1, 1000} phải nằm trong 0,5–2 lần vốn hóa/số CP → bắt lỗi ~1000 lần. (b) Nhất quán: giá đóng cửa đúng phiên VCI định giá vốn hóa (phiên cuối trước lần tải) phải khớp vốn hóa/số CP trong ±2% → bắt chuỗi giá chưa điều chỉnh cổ tức/chia tách hoặc số CP đổi.
* Kết quả 7 mã lệch 0,77–1,37 lần ở giai đoạn 1 (BID, BSR, HPG, LPB, SHB, TCX, VRE): VCI định giá theo giá 09/10/2026, không theo giá 30/06/2026; tỷ lệ chính là biến động giá 30/06→09/10, đối chiếu KBS khớp (lệch giá đóng cửa ≤ 0,25% trên 75 phiên, cùng mức biến động, không phiên nào nhảy > 7,5%).
* Phiên thiếu: BSR 8 phiên 07–16/01/2025, MCH 5 phiên 18–24/12/2025. KBS cũng không có các phiên này; giá/khối lượng quanh khoảng thiếu khớp giữa hai nguồn; phiên ngay sau có khối lượng tăng vọt → phù hợp tạm ngừng giao dịch khi chuyển sàn UPCoM → HOSE (cần đối chiếu thông báo HOSE bằng tay). Không điền giá; quy tắc TA: chỉ báo tính trên phiên thực của mã, khoảng thiếu > 10% cửa sổ → chỉ báo thiếu, có thiếu → cờ `TA_GAP_IN_WINDOW`.

| Mã | Đơn vị | Phiên định giá vốn hóa | Lệch | Phiên thiếu | Phiên giá đầu tiên |
|---|---|---|---|---|---|
| ACB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| BID | ×1000 | 2026-10-08 | 0.00% | 0 | 2022-09-05 |
| BSR | ×1000 | 2026-10-09 | 0.00% | 8 | 2022-09-05 |
| CTG | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| FPT | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| GAS | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| GVR | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| HDB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| HPG | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| LPB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| MBB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| MCH | ×1000 | 2026-10-09 | 0.00% | 5 | 2022-09-05 |
| MSN | ×1000 | 2026-10-08 | 0.00% | 0 | 2022-09-05 |
| MWG | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| SAB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| SHB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| SSB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| SSI | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| STB | ×1000 | 2026-10-08 | 0.00% | 0 | 2022-09-05 |
| TCB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| TCX | ×1000 | 2026-10-09 | 0.00% | 0 | 2025-10-21 |
| VCB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VHM | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VIB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VIC | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VJC | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VNM | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VPB | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
| VPL | ×1000 | 2026-10-09 | 0.00% | 0 | 2025-05-13 |
| VRE | ×1000 | 2026-10-09 | 0.00% | 0 | 2022-09-05 |
