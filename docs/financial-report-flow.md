# Luồng đọc và đối chiếu BCTC

## Luồng áp dụng cho mọi mã

```mermaid
flowchart TD
    A[PDF gốc: mã, kỳ, phạm vi, phiên bản] --> B[Đọc lớp chữ hoặc OCR, giữ bằng chứng gốc]
    B --> C[Ghép dòng và cột, xác định đơn vị tiền tệ]
    C --> D[Kiểm tra cấu trúc và phép tính số học]
    D --> E[Lưu kết quả và cảnh báo vào Supabase, bảo vệ kết quả trước]
    E --> F[API đọc kết quả, kiểm tra lại cờ chất lượng]
    F --> G{PDF có số đọc được và xác định đơn vị?}
    G -->|Có| H[Giữ bảng PDF, chỉ rõ dòng thiếu và phép tính chưa khớp]
    G -->|Không| I[Tìm nguồn KBS hoặc VCI đúng kỳ, đúng phạm vi]
    I --> J{Có nguồn phù hợp?}
    J -->|Có| K[Hiển thị nguồn thay thế, ghi rõ KBS hoặc VCI]
    J -->|Không| L[Giữ thông tin tài liệu, báo phần chưa đọc được]
    H --> M[Tìm nguồn tham chiếu độc lập đúng kỳ, đúng phạm vi]
    M --> N[Đối chiếu chỉ tiêu có nguồn phù hợp; thiếu nguồn thì ghi chú một lần và ẩn cột]
    K --> N
    N --> O[Web hiển thị nguồn, kiểm tra số học, đối chiếu và cảnh báo riêng]
    L --> O
```

## Các quy tắc cần giữ

- BCTC công ty mẹ không được đối chiếu với số hợp nhất của VCI. KBS chỉ được dùng khi phạm vi đã xác định là công ty mẹ/đơn lẻ.
- Cột cùng kỳ năm trước cũng phải có cùng phạm vi. Không lấy cột hợp nhất ghép vào cột công ty mẹ.
- Số riêng Q2 và số lũy kế 6 tháng là hai kỳ khác nhau. Bản soát xét Q2 chưa đọc được tiêu đề cột thì chưa chọn nguồn thay thế theo kỳ.
- Chỉ cộng các chỉ tiêu có thể cộng giữa các quý. EPS giữ nguyên khi lấy một kỳ và không cộng EPS để tạo số bán niên.
- Hai nguồn chênh lệch không tự chứng minh PDF sai. Có thể khác phiên bản công bố; cần giữ số PDF, nguồn và cảnh báo để đối chiếu.
- Một chỉ tiêu còn thiếu không làm mất toàn bộ bảng PDF. Dòng chính chưa đọc được hiện dấu gạch và cảnh báo.
- Không có nguồn độc lập phù hợp thì ghi lý do một lần và ẩn cột đối chiếu. Khi có ít nhất một chỉ tiêu so sánh, giữ cột; dòng chưa có nguồn hiện dấu gạch, không mặc định bằng 0 hoặc gắn “khớp”.
- Không đọc được đơn vị không được mặc định số tiền là đồng. Không tự điền số VCI vào kết quả mang nhãn PDF.
- `COMPLETED` chỉ là tác vụ đã kết thúc. `quality`, kết quả số học và đối chiếu nguồn mới mô tả mức kiểm tra dữ liệu.
- GET tài liệu không ghi đè kết quả OCR trong Supabase. Luồng hiển thị và bản gốc được giữ riêng.

## Lỗi hiển thị đã xử lý ngày 16/10/2026

- Bộ lọc cũ ẩn toàn bộ bảng khi thiếu một chỉ tiêu hoặc lệch VCI. Bản sửa giữ các dòng PDF đã xác định đơn vị và có phép kiểm tra, đồng thời giữ cảnh báo còn thiếu/chưa khớp.
- Theo yêu cầu giao diện mới nhất: chỉ hiện cột đối chiếu khi có chỉ tiêu so sánh thực tế; không lặp “Chưa có số” trên từng dòng.
- Loại bỏ đối chiếu VCI đã lưu nhầm cho báo cáo công ty mẹ.
- Chặn nguồn KBS không rõ phạm vi và không ghép cột cùng kỳ khác phạm vi.
- Không bỏ EPS khi lấy đúng một kỳ từ VCI.
- Chuẩn hóa khóa nhận diện nhãn OCR, giữ nguyên văn bản nguồn; không biến ký tự `[` không có dấu đóng thành chữ số bị mất.
- Đọc lại mã chỉ tiêu theo vị trí cột “Mã”, tránh lấy số thuyết minh làm mã chỉ tiêu.

## Trường hợp FPT trong ảnh

- Tài liệu 1629: công ty mẹ Q2/2026, 28 trang, bảng KQKD ở trang PDF 6; có 17 chỉ tiêu. Không có số đối chiếu độc lập đúng phạm vi tại lúc kiểm tra.
- Tài liệu 1631: công ty mẹ soát xét, 42 trang, bảng KQKD ở trang PDF 10; hai cột là lũy kế 6 tháng 2026 và 2025. Đã đối chiếu trực quan với PDF và khôi phục 18 chỉ tiêu.
- Bản 1631 qua 5 phép tính kỳ này, 5 phép tính cùng kỳ và công thức lợi nhuận hoạt động ở cả hai kỳ. Những phép tính này không thay thế đối chiếu một nguồn dữ liệu độc lập.
- Bản sao trước khi ghi nằm trong `backend/logs/document_attempts/1631/`. Bằng chứng đối chiếu và kết quả rà các mã nằm trong `backend/logs/response_flow_audit_20261016/`.

## Kết quả kiểm tra cuối

- Đã kiểm tra HTTP cho toàn bộ 31 mã đang có kết quả BCTC trong hệ thống: 31/31 trả thành công, tổng cộng 98 báo cáo, không có lỗi cấu trúc phản hồi.
- Nguồn đang hiển thị: 47 bảng PDF, 38 bảng KBS, 13 bảng VCI. Không còn bảng trong tập kiểm tra bị ẩn toàn bộ ở trạng thái UNVERIFIED.
- Đã kiểm tra không có báo cáo công ty mẹ nào được gắn đối chiếu VCI hợp nhất.
- Đã khôi phục FPT 1631 từ PDF: 18 chỉ tiêu; HDB 2513 từ PDF: 22 chỉ tiêu. HDB qua 8 phép tính ở mỗi kỳ; chỉ tiêu tổng thu nhập hoạt động được ghi rõ là tính từ các dòng PDF.
- Đã bổ sung thông tin kỳ theo tiêu đề/cột trên PDF cho 11 báo cáo cũ, có bản sao trước khi cập nhật và không sửa số tiền OCR. Một báo cáo khác trong nhóm đã được tác vụ đang chạy bổ sung kỳ đúng trước đó.
- Kiểm thử tự động mới nhất: 68 ca đạt, 1 ca OCR nặng được bỏ qua. TypeScript và ESLint của các phần giao diện/API liên quan đã qua.
- Render HTML mới xác nhận bảng không có nguồn đối chiếu chỉ còn 4 cột; bảng có nguồn đối chiếu giữ 5 cột. Không có trình duyệt kết nối trong phiên để chụp ảnh giao diện.

Các số đếm trên là kết quả kiểm tra luồng và khả năng hiển thị, không phải cam kết rằng 98 báo cáo đã đọc đúng mọi chỉ tiêu. Cần đọc cảnh báo chất lượng và phân biệt nguồn PDF với nguồn thay thế.

## Các điểm triển khai

| Công việc | Tệp |
|---|---|
| OCR và ghép bảng | `backend/app/services/financial_report_miner.py` |
| Nhận diện chỉ tiêu | `backend/app/services/financial_templates.py` |
| Chất lượng và lựa chọn dữ liệu trả ra | `backend/app/services/document_quality.py` |
| Kỳ và phạm vi nguồn KBS/VCI | `backend/app/services/statement_sources.py` |
| Lưu kết quả, nhận việc, bảo vệ bản trước | `backend/app/services/document_service.py` |
| API và cô lập tài liệu lỗi | `backend/app/api/documents.py` |
| Bảng trên web | `frontend/src/components/documents/FinancialAnalysisCard.tsx` |

Luồng này áp dụng chung cho mọi mã; không khẳng định toàn bộ PDF trong kho đã được OCR đúng từng chữ. Báo cáo còn thiếu đơn vị, số liệu hoặc nguồn đối chiếu vẫn phải giữ cảnh báo.

## Thùng rác bảng phân tích

- Bấm **Thùng rác** trên bảng để ẩn; bấm **Hoàn tác** hoặc mở mục **Thùng rác → Khôi phục** để lấy lại ngay. Kho PDF cũng có nút khôi phục cho tài liệu đang ẩn.
- Trạng thái dùng chung cho nhóm, lưu tại `company_documents.analysis_deleted_at` trong Supabase; tải lại trang vẫn giữ. Không dùng bộ nhớ trình duyệt làm nguồn lưu trữ chính.
- Chỉ thay đổi cột thời điểm ẩn. Không xóa `extracted_data`, file PDF, trạng thái OCR hoặc token nhận việc của máy khác. Khôi phục không gọi miner.
- Đồng bộ danh mục chỉ cập nhật metadata; miner chỉ cập nhật kết quả/trạng thái. Hai luồng đều không đặt lại cột thùng rác.
- API nhận tài liệu theo cả mã cổ phiếu và ID, khóa dòng khi đổi trạng thái; xóa mềm nhiều lần vẫn cùng trạng thái. API phân tích trả 409 cho bảng đang trong thùng rác để hướng dẫn khôi phục kết quả đã lưu.
- Migration cộng thêm `e28a6f20c113`, nối tiếp `d147f32ff490`; các máy cùng nhóm cần lấy phiên bản backend mới. Backend cũ không có API khôi phục nên không dùng được tính năng mới dù dữ liệu OCR vẫn còn.
- Đã thử trực tiếp FPT 1629: xóa mềm, đọc lại API/DB, chặn OCR, chặn khôi phục bằng mã cổ phiếu khác, khôi phục lại. SHA-256 JSON, trạng thái và đường dẫn PDF trước/sau giống nhau. Bảng thử đã được trả về trạng thái hiển thị ban đầu.
- Kiểm thử mới nhất: 68 ca đạt, 1 ca OCR nặng bỏ qua; TypeScript và ESLint qua. Kiểm tra thêm trường hợp nguồn đối chiếu mới phát hiện lệch đơn vị một triệu lần: không tiếp tục công bố số đó dưới nhãn PDF.
