# Rà soát dữ liệu, code và thùng rác — 16/10/2026

## Vì sao sửa cả DB và code?

Vấn đề đã xác định là dữ liệu bóc tách sai/thiếu và logic sử dụng kết quả đó. Chưa có bằng chứng Supabase bị hỏng vật lý. Sửa số đã lưu chỉ xử lý báo cáo hiện có; cần sửa bộ đọc/kiểm tra để lần OCR sau không lặp lại lỗi và API không dùng sai kỳ, đơn vị hoặc phạm vi.

## Những thay đổi đã thực hiện

| Phần | Thay đổi | Ảnh hưởng |
|---|---|---|
| Dữ liệu ở lượt xử lý trước | Khôi phục kết quả FPT 1631 và HDB 2513; bổ sung thông tin kỳ đã xác minh cho 11 tài liệu, giữ số tiền của 11 tài liệu này | Sửa các bản ghi cụ thể; có bản sao trước khi ghi tại `backend/logs/document_attempts/` |
| Đọc PDF/OCR | Nhận diện nhãn bị lỗi OCR; đọc mã theo đúng cột; không tự bỏ dấu ngoặc vuông lỗi để tạo số khác | Áp dụng khi chạy bộ đọc mới; không tự viết lại tất cả bản ghi cũ |
| Nguồn tham chiếu | Kiểm tra quý/lũy kế, công ty mẹ/hợp nhất, phạm vi cột cùng kỳ; giữ EPS khi chỉ lấy một kỳ | Chặn so sánh khác kỳ/phạm vi; có thể ít số đối chiếu hơn nhưng có lý do |
| Kiểm tra/hiển thị | Giữ những dòng PDF đọc được khi đơn vị đã xác định, kèm cảnh báo; ghi rõ nguồn thay thế KBS/VCI; cô lập báo cáo lỗi để không làm hỏng cả API | GET tạo bản hiển thị riêng, không ghi lại JSON OCR |
| Rà logic lần này | Sau khi bổ sung nguồn đối chiếu, kiểm tra lại dấu hiệu lệch hệ số tiền tệ trước khi trả số PDF; thông báo chênh lệch gọi đúng nguồn | Tránh tiếp tục hiển thị số PDF có dấu hiệu sai đơn vị |
| Giao diện đối chiếu | Không có chỉ tiêu đối chiếu thì ẩn cột và ghi lý do một lần; có chỉ tiêu đối chiếu thì giữ cột, dòng chưa có nguồn hiện `—` | Áp dụng chung mọi mã; không xóa chỉ tiêu hay số liệu trong DB |
| Thùng rác mới | Nút trên từng bảng, mục thùng rác thu gọn, hoàn tác và khôi phục trong kho PDF | Giữ kết quả phân tích để lấy lại ngay |

Trong cây làm việc còn có thay đổi `scheduler.py` về đồng bộ bù giá lúc khởi động. Thay đổi này đã tồn tại trước lượt sửa giao diện/thùng rác, được giữ nguyên; nó là luồng đồng bộ giá, tách khỏi lưu kết quả OCR. Không thể xác định người sửa chỉ từ trạng thái Git hiện tại.

## Flow thùng rác và Supabase

1. **Thùng rác** trên bảng → API kiểm tra đúng mã và ID tài liệu → khóa dòng → đặt `analysis_deleted_at`.
2. GET bỏ bảng đó khỏi danh sách đang hiển thị, đưa vào `trashed_analyses`. Tài liệu vẫn có trong kho PDF.
3. **Khôi phục** → đặt lại trường thời điểm ẩn thành NULL → bảng trở lại với kết quả đã lưu. Không gọi OCR.

Migration `e28a6f20c113` chỉ thêm một cột nullable, đã áp dụng vào Supabase dùng bởi backend hiện tại. Không sửa cấu trúc JSON kết quả. Không có chức năng xóa vĩnh viễn/tự dọn thùng rác trong thay đổi này.

Thùng rác dùng chung cho nhóm theo cách dữ liệu hiện tại được chia sẻ. Các máy cần cập nhật backend/frontend mới để có nút và API tương ứng. Backend cũ vẫn đọc được dữ liệu OCR vì chỉ thêm cột, nhưng không phục vụ tính năng thùng rác mới.

## Kiểm tra xung đột và kết quả

- Không có file Git đang unmerged hoặc dấu conflict trong phần mã được rà; `git diff --check` qua. Chưa tạo commit/merge trong lượt này.
- Model, schema phản hồi, API, kiểu TypeScript và giao diện đã cập nhật cùng nhau. Migration có một nhánh nối tiếp revision hiện hành.
- Luồng đồng bộ danh mục không cập nhật `analysis_deleted_at`; miner/import không đặt lại trường này. Đổi trạng thái thùng rác chỉ ghi cột riêng, giữ kết quả và token tác vụ OCR.
- 68 kiểm thử đạt; 1 kiểm thử OCR nặng bỏ qua. TypeScript và ESLint qua.
- Thử trực tiếp FPT 1629: xóa mềm hai lần, đọc lại DB/API, chặn yêu cầu phân tích khi đang ẩn, từ chối khôi phục qua mã cổ phiếu khác, khôi phục thành công. SHA-256 JSON OCR, trạng thái và đường dẫn PDF trước/sau giống nhau. Tài liệu đã được khôi phục về trạng thái ban đầu.
- Rà HTTP sau sửa: 31 mã, 98 bảng phân tích, không có lỗi cấu trúc; không có đối chiếu VCI hợp nhất cho tài liệu công ty mẹ, không có bảng mang nhãn PDF nhưng cờ đơn vị không đạt.
- Trang `/stocks/FPT` trên web đang chạy trả HTTP 200. Render thành phần React: bảng không có nguồn đối chiếu còn 4 cột; bảng có nguồn vẫn 5 cột; nút thùng rác hiện. Chưa kiểm tra thao tác bằng trình duyệt tương tác vì phiên này không có trình duyệt kết nối.

Các kiểm tra trên xác nhận luồng code và tính bảo toàn khi xóa/khôi phục. Chúng không xác nhận mọi chữ OCR và mọi số trong 98 báo cáo đều đúng; các cảnh báo chất lượng còn nguyên. Xung đột khi ghép các nhánh chưa lấy về từ máy khác cần kiểm tra tại thời điểm merge, không thể kết luận trước bằng cây mã hiện tại.
