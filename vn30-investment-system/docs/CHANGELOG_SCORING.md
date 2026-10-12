# Changelog phiên bản chấm điểm

- **Phạm vi:** mỗi thay đổi làm đổi kết quả đều tăng phiên bản trong file cấu hình tương ứng.
  Đổi phiên bản cũng đổi `config_hash`.
- **Kết quả cũ** vẫn đọc được theo `run_id`: mỗi lần chạy lưu ảnh chụp cấu hình
  (`analysis_runs.config_snapshot`).
- **Tác động** đo trên snapshot `vn30-2026-10-09`, as_of 10/10/2026.
- Test `test_scoring_changelog_lists_every_version_in_force` bắt buộc mọi phiên bản đang
  dùng phải có mục ở đây.

## scoring (`config/scoring.yaml`)

### scoring-2.3.0 (12/10/2026)
- **NEWS `rule_based_v4`**: chuẩn hóa tiêu đề trước khi so khớp từ khóa: Unicode NFC, chữ
  thường, mở rộng viết tắt theo `news.abbreviations` (TGĐ, PTGĐ, HĐQT, TV/CT HĐQT, BKS,
  ĐHĐCĐ, HĐTV, KTT, BCTC, KQKD, LNST/LNTT; cả dạng không dấu TGD, HDQT…), nguyên từ, cụm dài
  trước. Không mở rộng viết tắt mơ hồ (GĐ, CP, NH).
  - Từ khóa config viết dạng đầy đủ: `governance` dùng "hội đồng quản trị" thay "hđqt";
    `senior_personnel.requires_any` bỏ "thành viên hđqt" (đã được mở rộng).
  - Breakdown tin có thêm `normalized_title` khi có viết tắt được mở rộng; API/UI hiển thị.
  - Không thêm quy tắc "bên liên quan" dựa trên tên doanh nghiệp trong tiêu đề (giới hạn ghi
    trong METHODOLOGY).
- Tác động: 0 tin đổi nhãn trên snapshot 10/10 và trên DB thật 12/10; điểm NEWS không đổi.

### scoring-2.2.0 (12/10/2026)
- **NEWS `rule_based_v3`**: hai loại sự kiện mới, điểm theo quy tắc hiện hành.
  - `senior_personnel` (impact 0,6): thay đổi nhân sự **và** chức danh HĐQT/Tổng giám đốc
    trong cùng tiêu đề (cấu hình `requires_any`).
  - `related_party` (impact 0,5): giao dịch với bên có liên quan.
  - Không thêm từ khóa cho nghiệp vụ thường kỳ.
- Tác động: tin không đủ điều kiện giảm 2; 4 tin đổi nhãn; điểm NEWS và xếp hạng không
  đổi (Spearman 1,000).

### scoring-2.1.0 (12/10/2026)
- **ATR14:** dùng làm mượt Wilder (`ta.atr_method: wilder`) thay cho trung bình giản đơn
  của TR.
  - Lý do: ATR cũ lệch TA-Lib tới 42,8%; ATR mới khớp tới 1e-13.
  - Tác động: lệch tối đa 1 hạng (SHB), Spearman 0,999.
- **NEWS breakdown** có thêm:
  - `matched_terms`, `reason`, `record_id`, `source_url` cho từng tin;
  - `counts` đếm trên toàn bộ tin, không chỉ 20 tin hiển thị.
  - Điểm không đổi.

### scoring-2.0.0 (11/10/2026)
- Thang phân vị theo S thực tế (`percentile_tiers`), không dùng ngôn ngữ Mua/Bán.
- Có độ nhạy trọng số (`sensitivity_weights`).
- TA:
  - mỗi chỉ báo có số phiên tối thiểu riêng;
  - quy tắc phiên thiếu (`max_gap_fraction` 0,10);
  - thanh khoản chỉ gắn cờ, không chấm điểm.
- NEWS phân biệt ba trường hợp: `NO_NEWS` (đã kiểm tra, không có tin), `NO_RELEVANT_NEWS`,
  và thiếu dữ liệu (lần kiểm tra nguồn tin lỗi hoặc quá 7 ngày).

### scoring-1.1.0
- NEWS `rule_based_v2`:
  - từ khóa so khớp nguyên từ;
  - tiêu đề gắn với sự kiện doanh nghiệp được tính là tin trung lập hợp lệ.

### scoring-1.0.0
- Công thức gốc S = 0,45·FA + 0,35·TA + 0,20·NEWS.
- Thiếu dữ liệu không bị tính là 0 và không phân bổ lại trọng số.

## sector_metrics (`config/sector_metrics.yaml`)

### sector-metrics-2.4.1 (12/10/2026)
- Chỉ đổi mô tả công thức `loan_growth`: bỏ số liệu VCI theo mã khỏi file cấu hình được commit
  (số liệu chuyển vào `docs/EVIDENCE_VCI.md`, gitignore). Điểm không đổi; `config_hash` đổi.

### sector-metrics-2.4.0 (12/10/2026)
- **Biên biến động theo bỏ phiếu 2/3** (`measure: vote`, `min_votes: 2`): gắn
  `VOLATILE_MARGIN` khi ít nhất 2 trong 3 thước đo (CV, Std, MAD) cùng đạt ngưỡng. Ngưỡng
  giữ nguyên (0,25; 4 điểm %; 3 điểm %), phân vị đỉnh 80.
  - Breakdown có thêm `votes` (số phiếu) và `min_votes`.
  - Vẫn chọn được một thước đo duy nhất (`measure: cv | std_pp | mad_pp`) để giai đoạn 7
    so sánh; bật/tắt và thước đo quyết định chốt theo backtest đó.
- Tác động so với 2.3.0 (CV một mình): chỉ **một mã** đổi trạng thái (1/3 phiếu → không còn
  biến động, không bị chặn). Spearman 0,985, top 5 trùng 5/5. Điểm từng mã:
  `docs/MARGIN_REVIEW.md` (không commit).

### sector-metrics-2.3.0 (12/10/2026)
- **Đổi tên quy tắc** thành "biên lợi nhuận biến động" (khối config `volatile_margin`).
  - Lý do: CV cao có thể do chu kỳ hàng hóa, nhưng cũng có thể do ghi nhận doanh thu theo
    dự án, lãi bất thường hoặc thay đổi phạm vi hợp nhất.
  - Cờ mới: `VOLATILE_MARGIN`, `MARGIN_PEAK_CAP`, `MARGIN_CHECK_UNAVAILABLE`.
  - Trường mới: `fa_score_before_margin_cap`, `total_score_before_margin_cap`,
    `rank_before_margin_cap`.
- **Ba thước đo độ biến động**, chọn bằng `measure` (mặc định `cv`, như 2.2.0):
  - CV ≥ 0,25;
  - độ lệch chuẩn ≥ 4 điểm %;
  - MAD ≥ 3 điểm %.
  - Breakdown luôn ghi cả ba thước đo.
  - Mã đổi trạng thái giữa các thước đo: GAS, VIC, VJC, MCH.
- **Cờ `CYCLICAL_SECTOR`** chỉ gắn khi danh sách ngành chu kỳ được duyệt
  (`approved: true`). Danh sách đề xuất: dầu khí, thép, hóa chất, vật liệu.
- Ghi `validation`: "Chưa kiểm chứng bằng backtest". Công tắc giữ `enabled: true`
  đến khi có kết quả giai đoạn 7.
- Không đổi điểm so với 2.2.0, cùng thước đo CV.

### sector-metrics-2.2.0 (12/10/2026)
- **Quy tắc lợi nhuận chu kỳ** dùng một tiêu chí chung, thay cho danh sách ngành:
  - CV biên lợi nhuận ≥ 0,25, hoặc trung bình biên ≤ 0;
  - đỉnh = biên hiện tại ≥ phân vị 80 so với lịch sử 12–20 quý của chính mã;
  - có công tắc `enabled`;
  - ghi điểm FA/S trước khi chặn;
  - chặn thêm chỉ tiêu `pe_relative_history`.
  - Tác động: 9 mã có lợi nhuận chu kỳ, 8 mã bị chặn. Bật so với tắt: Spearman 0,848,
    top 5 trùng 2/5.
- **CIR ngân hàng** tự tính TTM từ BCTC: |chi phí hoạt động 4 quý| / tổng thu nhập hoạt
  động 4 quý.
  - Lý do: tỷ số VCI là CIR của riêng quý gần nhất.
  - Đối chiếu số ngân hàng công bố, **chỉ 2/13 ngân hàng**:
    - TCB: CIR công bố trực tiếp trong thông cáo.
    - ACB: CIR suy ra từ tổng thu nhập hoạt động và lợi nhuận trước dự phòng do ACB công bố.
    - Lệch ≤ 0,03 điểm %.
  - Tác động: không mã nào đổi hạng.

### sector-metrics-2.1.0 (12/10/2026, đã thay thế)
- Chặn đỉnh chu kỳ áp cho danh sách ngành `steel`, `oil_gas`.
- Thêm ngành `oil_gas` (BSR, GAS) dùng bộ chỉ tiêu chung.

### sector-metrics-2.0.0 (11/10/2026)
- Bộ chỉ tiêu tĩnh theo ngành, có lý do và căn cứ ngưỡng.
- Nhóm ≥ 5 mã chấm theo phân vị trong ngành.
- Nhóm < 5 mã: 50% ngưỡng tuyệt đối + 50% so với lịch sử 12–20 quý của chính công ty,
  gắn cờ độ tin cậy thấp.
- Bội số định giá tự tính theo giá ngày as_of, không dùng số VCI tính sẵn.
- Tăng trưởng tín dụng tính YoY.

## universe (`config/universe.yaml`)

### universe-2.3.0 (12/10/2026)
- Cho chọn từ 1 đến 30 mã (`min_symbols: 1`), theo đặc tả.
- FA luôn so với cả rổ VN30.

### universe-2.2.0 (12/10/2026)
- BSR và GAS chuyển sang ngành `oil_gas`.

## data_requirements (`config/data_requirements.yaml`)

### data-requirements-1.0.0
- Ngưỡng dữ liệu tối thiểu:
  - 250 phiên giá; 4 quý BCTC;
  - BCTC cũ tối đa 180 ngày; độ trễ công bố;
  - tin trong cửa sổ 30 ngày;
  - dung sai giá khi kiểm tra vốn hóa.

## sources (`config/sources.yaml`)

### sources-1.6.0 (12/10/2026)
- `financial_full_check_hours` (mặc định `0` = kiểm tra đủ 8 bảng mỗi lần làm mới, như 1.5.0):
  khi > 0, trong số giờ đó sau một lần kiểm tra đủ, mỗi mã chỉ kiểm tra bảng tỷ số (1 request);
  bảng tỷ số đổi thì kiểm tra đủ. Không đổi điểm; chỉ đổi số request.
  - Đo 12/10/2026 với 12 giờ: 121,7 s so với ~224 s khi kiểm tra đủ.

### sources-1.5.0 (12/10/2026)
- Giới hạn tốc độ theo thời điểm *bắt đầu* request (`request_interval_seconds: 1.2`, tối đa
  50/phút), thay cho khoảng nghỉ cố định cộng thêm sau mỗi request.
