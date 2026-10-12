# Nhật ký cổng đỏ và sự cố (Giai đoạn 4 điều kiện → 8)

## Bổ sung Giai đoạn 7 — 12/10/2026

- Script mutation in tiếng Việt qua pipe Windows bị UnicodeEncodeError (cp1252).
  Đặt stdout UTF-8 trong entry point; không thay test hay logic mutation.
- Khi tách test theo chốt để giảm thời gian mutation, nhóm chọn cho 3 phép phá
  chưa bắt lỗi (14/17). Sửa ánh xạ về test đọc giá/rổ đúng ngày và thêm test trực
  tiếp store.get_fundamentals: quý đã công bố nhưng bản sửa chỉ được biết sau cutoff
  phải bị loại. Giữ toàn bộ bộ test bảo vệ ở đầu/cuối lượt mutation.
- Rà soát cuối: bỏ fallback từ UniverseSnapshot.verified sang lịch sử vô hạn.
  Chỉ coverage/constituents của CSV đã xác minh hoặc observation đúng ngày được dùng.
  Fixture PIT giữ nguyên assertion, thêm căn cứ CSV tổng hợp có hai đầu mút đúng
  hợp đồng mới. Thêm test legacy verified vẫn bị từ chối khi thiếu coverage.
- Giá adjusted thiếu không được thay bằng close raw dù flag verified=True;
  thêm test từ chối, không trả lợi suất.

- E2E engine chạy được nhưng PDF báo BACKTEST_NOT_FOUND: run lưu vào DB real mặc
  định trong khi job/UI đang ở demo. Ràng buộc mọi đọc/ghi engine vào DB của
  JobControl, fallback CLI theo mode; thêm test cấm mở DB research mặc định.

- YAML hiểu `on/off` là boolean: đặt giá trị trong dấu nháy, thêm test cấu hình.
- Replay bị khóa SQLite: transaction `BEGIN IMMEDIATE` chưa đóng khi đọc rổ/cập nhật
  tiến độ. Nạp và detach toàn bộ đầu vào, đóng transaction trước vòng tính; test replay xanh.
- tsc: form thiếu `dataset` theo OpenAPI mới. Khởi tạo `real` và sinh lại kiểu; build xanh.
- PDF: thiếu section backtest; CLI đọc thuộc tính `versions` không tồn tại; phí nhỏ làm
  tròn sai đơn vị. Thêm section ReportLab/matplotlib, dùng model_dump và % hai chữ số lẻ;
  test tiếng Việt, hash, phạm vi, chi phí xanh.
- E2E dữ liệu thật: snapshot cấu hình backtest v1 thiếu trường `liquidity_window`, validator
  mới gây 500. Đọc nguyên v1, giữ hash; v2 vẫn kiểm tra đầy đủ. Thêm test tương thích.
- E2E demo: locator `status` khớp cả thông báo upload và coverage đang tải. Chọn đúng
  thông báo “Đã lưu”, giữ nguyên yêu cầu “1 trang”; không thay kỳ vọng nghiệp vụ.
- E2E tốc độ: bảng mất 1.112 ms trong lúc pytest/mutation cùng chạy. Đo lại khi hết tải
  kiểm thử nặng, giữ cổng 1.000 ms; số đo cuối lưu trong STAGE7_REVIEW.md.
- Fixture test VCI-only mới chọn top 3 trong 2 mã: sửa đầu vào fixture thành top 1;
  assertion loại nguồn KBS giữ nguyên. Fixture API dùng DB khác engine CLI: trỏ cả hai
  vào cùng DB tạm, vẫn chạy engine/PDF thật, không mock kết quả nghiệp vụ.


Quy tắc: cổng (pytest, ruff, tsc, build, Playwright, mutation_pit) đỏ → sửa gốc, chạy lại,
ghi vào đây. Không sửa test cho khớp code; test mới chỉ được thêm.

| # | Ngày | Giai đoạn | Cổng | Hiện tượng | Nguyên nhân gốc | Cách sửa | Chạy lại |
|---|---|---|---|---|---|---|---|
| 1 | 12/10/2026 | 4 (điều kiện) | pytest (test mới) | `test_sentinel_change_runs_the_full_check…` lỗi `Invalid SHA256 digest` | Dữ liệu test dùng chuỗi "r"*64, "i"*64 (không phải hex) | Đổi thành "e"*64, "d"*64; mã sản phẩm không đổi | 8/8 xanh |
| 2 | 12/10/2026 | 4 (điều kiện) | ruff | E501 + 3 file chưa format (`news_stats.py`, `refresh_profile.py`, `test_api_workflow.py`) | Dòng dài khi thêm code | `ruff format`; không tắt luật | `All checks passed` |
| 3 | 12/10/2026 | 4 (điều kiện) | (thiết kế) | Yêu cầu "gom kiểm tra kỳ báo cáo 1 lần cho cả rổ" xung đột với test `test_same_day_balance_revision_refreshes_only_changed_statement` | VCI không có endpoint nhiều mã (GraphQL trả rỗng); cách duy nhất để bớt request là bỏ qua 3 bảng → làm yếu đảm bảo phát hiện sửa đổi trong ngày | Thêm chế độ lính canh **tùy chọn, mặc định tắt** (`financial_full_check_hours: 0`); test cũ giữ nguyên, thêm 4 test mới | 271 xanh |
| 4 | 12/10/2026 | 5 | (dữ liệu thật) | Tìm "cổ tức" trên BCTN FPT 2025 thật: tóm tắt "không tìm thấy" dù tài liệu có | pypdf trả tên glyph `/uni1EEF` cho font không có ToUnicode (53.920 tên trong 233 trang); test tổng hợp không tái hiện | Giải mã tên glyph theo quy ước Adobe (`decode_glyph_names`), trích xuất lại (`scripts.documents reextract --all`); không dùng PyMuPDF (AGPL). Đối chiếu PyMuPDF: 98%/93% từ trùng mỗi trang | test mới `test_glyph_names_from_fonts_without_tounicode_are_decoded`, `test_reextract_…`; 17 xanh |
| 5 | 12/10/2026 | 5 | (chất lượng) | Gõ "cổ tức" khớp cả "cơ … tục" (FTS5 bỏ dấu); câu tóm tắt bị cắt ở ngắt dòng PDF | `remove_diacritics` gộp dấu thanh; tách câu theo `\n` | Gõ có dấu → lọc khớp đúng dấu (147 → 36 trang); ghép dòng trong đoạn trước khi tách câu | test `test_accented_query…`, `test_summary_sentences…` |
| 6 | 12/10/2026 | 5 | Playwright | Test demo "tài liệu chưa triển khai hiển thị envelope 501" mô tả trạng thái tạm của GĐ4 | GĐ5 thay endpoint 501 bằng tính năng thật theo đặc tả | Thay bằng test chức năng tài liệu (độ phủ "chưa có", DEMO_MODE_OFFLINE, tải lên, tìm có trang, "không tìm thấy", XSS); thêm test tài liệu thật. Cùng lý do: dòng `_error(api.get("/api/documents"), 501, …)` trong `test_errors_use_one_envelope_with_stable_codes` thay bằng 2 lỗi thật của endpoint (422 EMPTY_QUERY, 404 DOCUMENT_NOT_FOUND), giữ ý định "một envelope, mã ổn định". Trong lúc sửa: race chọn card cũ trước khi danh sách mới hiện (chờ tiêu đề danh sách) | demo 11/11, thật 22/22, pytest 288 |
| 7 | 12/10/2026 | 6 | (PDF thật) | Biểu đồ giá trong PDF từng mã có phiên 12/10 chưa đóng cửa (không được chấm) | `make_report` lấy giá tới mốc cắt của lần chạy, khác API biểu đồ (cắt ở phiên đã chấm) | Cắt ở `last_price.session` như dashboard | test `test_fake_clock_stock_pdf_chart_stops_at_the_scored_session…` + đột biến #11 trong mutation_pit |
| 8 | 12/10/2026 | 6 | (PDF thật) | Chú thích biểu đồ giá "Đơn vị: Chưa xác minh; nguồn: Chưa có nguồn"; cột "Giá trị gốc" FA in "—"; footer "Scoring: Chưa có" trên lần chạy thật | Thanh giá không mang đơn vị/nguồn; FA lưu `value` (TA lưu `raw`); payload thật chỉ có `config_versions.scoring` | Gắn đơn vị/nguồn vào từng thanh; đọc `raw` hoặc `value`, định dạng theo đơn vị (%/x); lấy phiên bản từ `config_versions` | `test_fa_raw_value_is_printed…`, `test_summary_pdf_carries_every_mandatory_item` |
| 9 | 12/10/2026 | 6 | (PDF thật) | Bảng xếp hạng bẻ "Hạng" thành từng chữ, số "54.087" bị cắt dòng; ngành in mã tiếng Anh; bảng phụ rỗng trong PDF từng mã | Font DejaVu rộng hơn Arial, cột hẹp; chưa ánh xạ nhãn | Bảng gọn (7,5pt, padding 3), cột cân lại, số kiểu Việt (54,09); nhãn ngành/chỉ tiêu/sự kiện/cờ mirror từ dashboard có test đồng nhất | `test_missing_scores_are_dashes_not_zero`, 3 test đồng nhất nhãn |
| 10 | 12/10/2026 | 8 | Playwright (thật) | "Xếp hạng dưới 1 giây" đỏ khi chạy cả bộ: bảng 1.027 ms rồi 1.268 ms (chạy riêng 564–566 ms, xanh) | `load_settings()` parse 6 file YAML bằng Python thuần ở mọi request (87 ms); dashboard gọi /api/health, /api/config mỗi 1,5–5 s nên các request tranh nhau CPU/GIL | Cache kết quả parse theo bytes của file (sửa file có hiệu lực ngay), dùng CSafeLoader, trả bản sao sâu; config_hash không đổi (đã so) | test `test_settings_cache_follows_file_edits…`; load_settings 5,7 ms; /api/rankings 8 ms, bảng 158 ms; Playwright 34/34; ngưỡng 1.000 ms giữ nguyên |
| 11 | 12/10/2026 | 8 | (UI) | Trang Xuất PDF: link "Xếp hạng" trỏ về `/` (Tổng quan) | Sai đường dẫn | Đổi thành `/rankings` | build xanh, E2E 34/34 |
| 12 | 12/10/2026 | 8 | (môi trường) | Không khởi động được server ở cổng 8000 (Errno 10048) | Một tiến trình khác của người dùng (`python server.py`, 21:08) đang giữ cổng 8000; không phải server dự án | Không tắt tiến trình của người dùng; chạy server dự án ở 8010 và E2E thật với `VN30_E2E_REAL_URL` | 34/34 |
