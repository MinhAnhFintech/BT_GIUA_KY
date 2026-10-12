# Nghiệm thu tiếp nối — 12/10/2026

Tiêu chí: giữ PIT/rổ theo ngày/VCI-only/thiếu dữ liệu; train chỉ dùng nhãn đã kết
thúc; chạy cả hai chế độ chặn và FA/TA/FA+TA; phí làm giảm lợi suất; fixture biết
trước có IC dương, ngẫu nhiên gần 0; 30 mã × 3 năm dưới 180 giây; API/job/PDF hoạt
động, six gates xanh. Không chốt mặc định scoring từ kết quả SYNTHETIC.

| Giai đoạn | Trạng thái hiện tại | Kiểm chứng / chạy lại |
|---|---|---|
| 4 Frontend | Giữ, sửa tương thích snapshot cũ | E2E desktop/360px, axe/XSS/offline/reload; `npm.cmd run e2e` |
| 5 Tài liệu | Giữ, chức năng thật xanh | E2E tài liệu; pytest documents; không thực hiện lại việc nhập chỉ mục |
| 6 PDF | Bổ sung backtest, bất đồng bộ | Test Unicode/chi phí/hash và E2E tải PDF backtest |
| 7 Backtest | Engine hoàn thành; dữ liệu thật chưa đủ | `python -m scripts.backtest --synthetic --pdf`; thật từ chối có lý do |
| 8 README | Viết lại theo đúng 10 mục của prompt gốc; cài từ thư mục mới đã chạy | CAI_DAT 348 s, exit 0; xem VERIFY.md (cùng máy, Python/Node có sẵn) |

Cổng chung: **326 pytest (69,12 s), Ruff check/format, OpenAPI, tsc/build xanh;
34/34 Playwright (22 thật + 12 demo); mutation 17/17**. Lượt cuối (12/10 tối): pytest 328, Playwright 34/34 sau khi cache cấu hình (bảng xếp hạng 158 ms), mutation 17/17. Thêm 28 trường hợp
test Python trong lượt này. Build 52 modules, JavaScript 396,26 kB. Mutation thử
train-label và 5 chốt bổ sung: PARTIAL, nguồn VCI, thanh khoản, chi phí, rổ theo ngày.
Sau các chốt backend cuối, E2E walk-forward/PDF chạy lại: 1/1 xanh (42,9 s).
Lệnh độc lập trong [VERIFY.md](VERIFY.md); sự cố/cách sửa trong [ISSUES_LOG.md](ISSUES_LOG.md).

Output thật của phép chạy fixture: `data/reviews/backtest-known.json` và
`backtest-random.json`: **30 mã, 23.520 thanh giá, 3 năm; 11,136 / 9,351 giây** ở phép
đo cuối có tải kiểm thử; IC FA+TA/on **0,29874 / −0,01653**; IC test tương ứng
**0,30072 / 0,00215**. Đây là kiểm tra cơ chế, không phải bằng chứng hiệu quả.
Ba ablation × hai chế độ, 36 kỳ/11 kỳ test, fold train và hash đều có trong JSON;
PDF ghi đường dẫn trong output. Test cùng dữ liệu xác nhận lợi suất sau chi phí
thấp hơn không phí. Chưa đo toàn bộ bước chuẩn bị FA/TA trên 30 mã dữ liệu thật.
JSON lưu phiên bản Python/NumPy/pandas/SQLAlchemy; hash đầu vào thật bao gồm cả
ánh xạ ngành. Thiếu adjusted_close bị từ chối dù cờ verified bật; verified trên
snapshot cũ không thay được lịch sử CSV có phạm vi xác minh.

Audit dữ liệu thật 02/01/2023 → 02/01/2026 trên bản sao DB: **UNAVAILABLE**, 62 lý
do thiếu căn cứ, metrics=null và đường vốn rỗng (`data/reviews/backtest-real.json`).
Không tự đổi thành demo hoặc suy rổ từ hiện tại. Bản sao E2E SQLite integrity=ok;
DB research không bị ghi bởi E2E. Ảnh thật ở thư mục ignore. E2E cuối: API rankings
135–258 ms, bảng 503 ms; các trang desktop/360px và axe xanh. Ghi nhận cả phép đo
idle trước đó 100–124 ms / 468 ms; không sửa cổng 1.000 ms khi phép đo chịu tải đỏ.

Việc chủ repo cần làm (không dùng fixture thay thế): cung cấp vn30_changes.csv;
đối chiếu VCB/FPT/SHB và CIR; duyệt ngưỡng/21 tin; đổi khóa và dọn lịch sử Git;
kiểm tra điều khoản nguồn và quyền lưu/phân phối. docs/validation giữ trống.

10 rủi ro theo ảnh hưởng đến độ chính xác:
1. Chưa có rổ lịch sử VERIFIED → không có bằng chứng hiệu quả thị trường.
2. Vintage/ngày công bố BCTC chưa được xác minh → strict replay từ chối.
3. Điều chỉnh giá/cổ tức/chia tách chưa xác minh; IC adjusted-price và NAV total-return có thể khác.
4. Lịch phiên/giờ T+2 thực tế chưa xác minh; lịch synthetic là nhân tạo.
5. Predictor tổng hợp có quan hệ được cài sẵn, không mô phỏng sức dự báo của FA/TA thật.
6. 11 kỳ test quá ít để suy luận thống kê chắc chắn; IC có nhiễu lấy mẫu.
7. Ngưỡng/chuẩn hóa/chặn biên là quy ước chưa được chốt từ backtest thật.
8. BCTC thay phạm vi hợp nhất/đơn vị/kỳ; CIR chỉ đối chiếu thủ công hai ngân hàng.
9. NEWS từ khóa không có archive timestamp tin cậy, không được backtest.
10. Khớp mở cửa/lô/participation/phí cố định đơn giản hóa thanh khoản và chi phí thực tế.
